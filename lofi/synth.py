"""Offline lo-fi synthesis.

The engine renders one complete, seamless loop into a NumPy buffer.  Playback
then only has to stream that buffer, which keeps the audio callback tiny and
lets the UI cross-fade between freshly generated tracks.
"""

from __future__ import annotations

from dataclasses import dataclass
import time

import numpy as np

from .theory import DRUM_ROWS, TrackSpec, degree_to_midi

SR = 44100
TAIL_SECONDS = 6.0

# Full-length mix buses stay in single precision.  Voices are still rendered
# in double precision; only the accumulators are float32, which halves the
# render working set while staying far below the audible noise floor.
BUS_DTYPE = np.float32
REVERB_BLOCK = 1 << 17   # 2.97 s at 44.1 kHz


@dataclass(frozen=True, slots=True)
class StyleMix:
    """Per-style mix and FX settings collected in one place."""

    drum_gains: dict[str, float]
    pad_gain: float
    hiss_gain: float
    pops_scale: float
    echo_beat: float
    echo_gain: float
    melody_gain: float
    reverb_seconds: float
    wet_mix: float
    drive: float
    lowpass: float


# Every table-driven style parameter lives here, so adding a style cannot
# silently fall back to Standard's mix in one of a dozen scattered dicts.
STYLE_MIX: dict[str, StyleMix] = {
    "Standard": StyleMix(
        drum_gains={"kick": 0.72, "snare": 0.75, "hat": 0.62,
                    "open": 0.58, "perc": 0.55},
        pad_gain=0.085, hiss_gain=0.0055, pops_scale=1.0,
        echo_beat=0.75, echo_gain=0.3, melody_gain=0.95,
        reverb_seconds=1.9, wet_mix=0.55, drive=1.12, lowpass=9500.0,
    ),
    "Jazz": StyleMix(
        drum_gains={"kick": 0.44, "snare": 0.48, "hat": 0.38,
                    "open": 0.3, "perc": 0.34},
        pad_gain=0.062, hiss_gain=0.0042, pops_scale=0.75,
        echo_beat=0.5, echo_gain=0.24, melody_gain=0.85,
        reverb_seconds=2.2, wet_mix=0.6, drive=1.05, lowpass=8200.0,
    ),
    "Rainy": StyleMix(
        drum_gains={"kick": 0.4, "snare": 0.28, "hat": 0.24,
                    "open": 0.2, "perc": 0.26},
        pad_gain=0.135, hiss_gain=0.0072, pops_scale=0.4,
        echo_beat=1.0, echo_gain=0.36, melody_gain=0.85,
        reverb_seconds=2.6, wet_mix=0.72, drive=1.0, lowpass=6200.0,
    ),
    "Neon": StyleMix(
        drum_gains={"kick": 0.8, "snare": 0.72, "hat": 0.58,
                    "open": 0.52, "perc": 0.46},
        pad_gain=0.1, hiss_gain=0.0032, pops_scale=0.35,
        echo_beat=0.5, echo_gain=0.32, melody_gain=1.0,
        reverb_seconds=1.6, wet_mix=0.42, drive=1.16, lowpass=12500.0,
    ),
    "Soul": StyleMix(
        drum_gains={"kick": 0.74, "snare": 0.74, "hat": 0.58,
                    "open": 0.5, "perc": 0.42},
        pad_gain=0.07, hiss_gain=0.0048, pops_scale=1.1,
        echo_beat=0.75, echo_gain=0.28, melody_gain=0.95,
        reverb_seconds=2.0, wet_mix=0.52, drive=1.08, lowpass=9200.0,
    ),
}


@dataclass(slots=True)
class RenderedTrack:
    audio: np.ndarray          # shape (loop_frames, 2), float32
    spec: TrackSpec
    loop_frames: int
    sample_rate: int
    peaks: np.ndarray          # 512 normalised peak buckets for the UI
    render_seconds: float

    @property
    def duration(self) -> float:
        return self.loop_frames / self.sample_rate


def _midi_hz(note: float) -> float:
    return 440.0 * (2.0 ** ((note - 69.0) / 12.0))


def _fft_filter(x: np.ndarray, sr: int, lo: float | None = None,
                hi: float | None = None, order: int = 2) -> np.ndarray:
    """Zero-phase high/low-pass with soft Butterworth-ish edges."""
    if x.size == 0:
        return x
    spectrum = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(x.size, 1.0 / sr)
    mask = np.ones_like(freqs)
    if lo is not None:
        mask *= (freqs ** order) / (freqs ** order + lo ** order + 1e-12)
    if hi is not None:
        mask *= 1.0 / (1.0 + (freqs / max(hi, 1.0)) ** order)
    return np.fft.irfft(spectrum * mask, x.size)


def _convolve(x: np.ndarray, ir: np.ndarray,
              block: int = REVERB_BLOCK) -> np.ndarray:
    """Linear FFT convolution via overlap-add.

    Mathematically the same as one huge FFT, but the transient working set is
    ``block + len(ir)`` samples instead of the whole loop.  Keeping the FFT
    under a few hundred thousand points avoids the 300+ MB peak of a single
    multi-million-point transform.
    """
    if x.size == 0 or ir.size == 0:
        return np.zeros(x.size, dtype=BUS_DTYPE)
    out = np.zeros(x.size, dtype=BUS_DTYPE)
    fft_size = 1 << (block + ir.size - 2).bit_length()
    ir_spec = np.fft.rfft(ir, fft_size)
    pos = 0
    while pos < x.size:
        chunk = x[pos:pos + block]
        take = chunk.size
        spec = np.fft.rfft(chunk, fft_size)
        spec *= ir_spec
        wet = np.fft.irfft(spec, fft_size)
        out[pos:pos + take] += wet[:take].astype(BUS_DTYPE)
        tail = min(ir.size - 1, x.size - pos - take)
        if tail > 0:
            out[pos + take:pos + take + tail] += wet[take:take + tail].astype(BUS_DTYPE)
        pos += take
    return out


def _pan(pan: float) -> tuple[float, float]:
    angle = (float(np.clip(pan, -1.0, 1.0)) + 1.0) * np.pi / 4.0
    return float(np.cos(angle)), float(np.sin(angle))


def _env_ar(t: np.ndarray, attack: float, release: float,
            duration: float) -> np.ndarray:
    a = np.clip(t / max(attack, 1e-4), 0.0, 1.0)
    r = np.clip((duration - t) / max(release, 1e-4), 0.0, 1.0)
    return a * r


def _keys_voice(freq: float, duration: float, velocity: float,
                rng: np.random.Generator) -> np.ndarray:
    n = max(1, int(duration * SR))
    t = np.arange(n, dtype=np.float64) / SR
    attack = 1.0 - np.exp(-t * 180.0)
    body = np.exp(-t * 2.1)
    release = np.clip((duration - t) / 0.09, 0.0, 1.0)
    env = attack * body * release

    phase = rng.uniform(0.0, 2.0 * np.pi)
    mod_index = 1.15 * np.exp(-t * 2.8)
    mod = np.sin(2.0 * np.pi * freq * 2.0 * t + phase * 0.3)
    carrier = np.sin(2.0 * np.pi * freq * t + mod_index * mod)
    detuned = np.sin(2.0 * np.pi * freq * 1.0017 * t + phase * 1.7)
    tine = np.sin(2.0 * np.pi * freq * 3.01 * t + phase * 0.7) * np.exp(-t * 6.5)
    tremolo = 1.0 + 0.035 * np.sin(2.0 * np.pi * 4.3 * t + phase)

    sig = (carrier * 0.62 + detuned * 0.2 + tine * 0.18) * env * tremolo
    return sig * velocity


def _pad_voice(freq: float, duration: float, velocity: float,
               rng: np.random.Generator) -> np.ndarray:
    n = max(1, int(duration * SR))
    t = np.arange(n, dtype=np.float64) / SR
    env = _env_ar(t, attack=1.1, release=1.4, duration=duration)
    env *= np.exp(-t * 0.06)
    phase = rng.uniform(0.0, 2.0 * np.pi)
    wobble = 1.0 + 0.0016 * np.sin(2.0 * np.pi * 0.13 * t + phase)
    a = np.sin(2.0 * np.pi * freq * wobble * t + phase)
    b = np.sin(2.0 * np.pi * freq * 1.0032 * t + phase * 1.9)
    c = np.sin(2.0 * np.pi * freq * 0.9971 * t + phase * 0.4)
    chorus = 1.0 + 0.08 * np.sin(2.0 * np.pi * 0.21 * t + phase)
    return (a * 0.6 + b * 0.3 + c * 0.24) * env * chorus * velocity


def _bass_voice(freq: float, duration: float, velocity: float) -> np.ndarray:
    n = max(1, int(duration * SR))
    t = np.arange(n, dtype=np.float64) / SR
    attack = 1.0 - np.exp(-t * 220.0)
    env = attack * np.exp(-t * 2.2) * np.clip((duration - t) / 0.07, 0.0, 1.0)
    sig = (
        np.sin(2.0 * np.pi * freq * t) * 0.92
        + np.sin(2.0 * np.pi * freq * 2.0 * t) * 0.2
        + np.sin(2.0 * np.pi * freq * 3.0 * t) * 0.05
    )
    return np.tanh(sig * 1.35) * env * velocity


def _kick_voice(velocity: float, rng: np.random.Generator) -> np.ndarray:
    n = int(0.62 * SR)
    t = np.arange(n, dtype=np.float64) / SR
    freq = 47.0 + 112.0 * np.exp(-t * 26.0)
    phase = 2.0 * np.pi * np.cumsum(freq) / SR
    body = np.sin(phase) * np.exp(-t * 7.2)
    click = _fft_filter(rng.normal(size=n), SR, lo=2200.0, hi=12000.0)
    click *= np.exp(-t * 95.0) * 0.32
    return np.tanh((body + click) * 1.8) * velocity


def _snare_voice(velocity: float, rng: np.random.Generator) -> np.ndarray:
    n = int(0.36 * SR)
    t = np.arange(n, dtype=np.float64) / SR
    noise = rng.normal(size=n)
    noise = _fft_filter(noise, SR, lo=1300.0, hi=9500.0)
    noise *= np.exp(-t * 17.0) * 0.72
    tone = np.sin(2.0 * np.pi * 184.0 * t) * np.exp(-t * 21.0) * 0.36
    return np.tanh((noise + tone) * 1.2) * velocity


def _hat_voice(velocity: float, rng: np.random.Generator,
               open_hat: bool = False) -> np.ndarray:
    duration = 0.42 if open_hat else 0.09
    n = int(duration * SR)
    t = np.arange(n, dtype=np.float64) / SR
    noise = _fft_filter(rng.normal(size=n), SR, lo=6800.0, hi=15500.0)
    decay = 10.0 if open_hat else 58.0
    noise *= np.exp(-t * decay) * 0.95
    return noise * velocity


def _perc_voice(velocity: float, rng: np.random.Generator) -> np.ndarray:
    n = int(0.17 * SR)
    t = np.arange(n, dtype=np.float64) / SR
    tone = np.sin(2.0 * np.pi * 830.0 * t) * np.exp(-t * 36.0) * 0.4
    noise = _fft_filter(rng.normal(size=n), SR, lo=1900.0, hi=7000.0)
    noise *= np.exp(-t * 42.0) * 0.5
    return (tone + noise) * velocity


def _bell_voice(freq: float, duration: float, velocity: float,
                rng: np.random.Generator) -> np.ndarray:
    """Glass/FM bell used by the Neon and Rainy styles."""
    n = max(1, int(duration * SR))
    t = np.arange(n, dtype=np.float64) / SR
    env = (1.0 - np.exp(-t * 90.0)) * np.exp(-t * 2.0)
    env *= np.clip((duration - t) / 0.16, 0.0, 1.0)
    phase = rng.uniform(0.0, 2.0 * np.pi)
    mod = np.sin(2.0 * np.pi * freq * 3.5 * t + phase) * 0.7 * np.exp(-t * 3.4)
    sig = np.sin(2.0 * np.pi * freq * t + mod + phase * 0.2)
    sig += 0.34 * np.sin(2.0 * np.pi * freq * 2.01 * t + phase * 1.3)
    sig += 0.16 * np.sin(2.0 * np.pi * freq * 4.99 * t)
    return sig * env * velocity


def _synth_pad_voice(freq: float, duration: float, velocity: float,
                     rng: np.random.Generator) -> np.ndarray:
    """Soft detuned saw stack for the Neon style."""
    n = max(1, int(duration * SR))
    t = np.arange(n, dtype=np.float64) / SR
    env = _env_ar(t, attack=0.55, release=1.1, duration=duration)
    env *= np.exp(-t * 0.05)
    phase = rng.uniform(0.0, 2.0 * np.pi)
    sig = np.zeros(n, dtype=np.float64)
    for harmonic in range(1, 7):
        detune = 1.0 + 0.0018 * ((harmonic % 3) - 1)
        sig += np.sin(2.0 * np.pi * freq * harmonic * detune * t + phase * harmonic) / harmonic
    sig += 0.4 * np.sin(2.0 * np.pi * freq * 1.004 * t + phase * 1.7)
    chorus = 1.0 + 0.06 * np.sin(2.0 * np.pi * 0.18 * t + phase)
    return sig * env * chorus * velocity * 0.7


def _reed_keys_voice(freq: float, duration: float, velocity: float,
                     rng: np.random.Generator) -> np.ndarray:
    """Wurlitzer-like reed keys for Soul: a short bark into warm sustain."""
    n = max(1, int(duration * SR))
    t = np.arange(n, dtype=np.float64) / SR
    phase = rng.uniform(0.0, 2.0 * np.pi)
    vib = 1.0 + 0.0024 * np.sin(2.0 * np.pi * 5.1 * t + phase)
    body = np.zeros(n, dtype=np.float64)
    for k, amp, decay in ((1, 1.0, 0.0), (2, 0.42, 2.0), (3, 0.26, 3.6),
                          (4, 0.15, 6.0), (5, 0.08, 8.5), (6, 0.04, 11.0)):
        body += amp * np.exp(-t * decay) * np.sin(
            2.0 * np.pi * freq * k * vib * t + phase * k
        )
    env = (1.0 - np.exp(-t * 260.0)) * np.exp(-t * 1.45)
    env *= np.clip((duration - t) / 0.085, 0.0, 1.0)
    tremolo = 1.0 + 0.075 * np.sin(2.0 * np.pi * 5.6 * t + phase * 0.7)
    return np.tanh(body * env * 1.3) * tremolo * velocity


def _pluck_voice(freq: float, duration: float, velocity: float,
                 rng: np.random.Generator) -> np.ndarray:
    """Clean plucked-string voice (nylon/electric guitar) for Soul."""
    n = max(1, int(duration * SR))
    t = np.arange(n, dtype=np.float64) / SR
    phase = rng.uniform(0.0, 0.4)
    sig = np.zeros(n, dtype=np.float64)
    for k in range(1, 9):
        inharmonic = np.sqrt(1.0 + 0.00035 * k * k)
        amp = (1.0 / (k ** 1.12)) * (0.92 if k % 2 else 0.7)
        decay = 2.6 + 1.15 * k
        sig += amp * np.exp(-t * decay) * np.sin(
            2.0 * np.pi * freq * inharmonic * k * t + phase * k
        )
    attack = 1.0 - np.exp(-t * 700.0)
    pick = _fft_filter(rng.normal(size=n), SR, lo=1800.0, hi=6500.0)
    pick *= np.exp(-t * 150.0) * 0.12
    release = np.clip((duration - t) / 0.07, 0.0, 1.0)
    return (sig * attack + pick) * release * velocity


def _tamb_voice(velocity: float, rng: np.random.Generator) -> np.ndarray:
    """Jingly tambourine shake for the Soul style."""
    n = int(0.2 * SR)
    t = np.arange(n, dtype=np.float64) / SR
    noise = _fft_filter(rng.normal(size=n), SR, lo=5200.0, hi=14500.0)
    wobble = 0.72 + 0.28 * np.sin(
        2.0 * np.pi * 43.0 * t + rng.uniform(0.0, 2.0 * np.pi)
    )
    sizzle = np.exp(-t * 26.0) * wobble
    ring = np.exp(-t * 38.0) * (
        0.35 * np.sin(2.0 * np.pi * 7300.0 * t)
        + 0.22 * np.sin(2.0 * np.pi * 9800.0 * t + 1.1)
    )
    return (noise * sizzle + ring) * velocity


def _add(bus: np.ndarray, sig: np.ndarray, start_sec: float, gain: float,
         pan: float, send: np.ndarray | None = None,
         send_amount: float = 0.0) -> None:
    if start_sec < 0.0:
        sig = sig[int(-start_sec * SR):]
        start_sec = 0.0
    start = int(start_sec * SR)
    if start >= bus.shape[0] or sig.size == 0:
        return
    n = min(sig.size, bus.shape[0] - start)
    left, right = _pan(pan)
    piece = (sig[:n] * gain).astype(BUS_DTYPE)
    bus[start:start + n, 0] += piece * left
    bus[start:start + n, 1] += piece * right
    if send is not None and send_amount > 0.0:
        spaced = piece * send_amount
        send[start:start + n, 0] += spaced * left
        send[start:start + n, 1] += spaced * right


def _make_ir(rng: np.random.Generator, seconds: float = 1.9) -> tuple[np.ndarray, np.ndarray]:
    n = int(seconds * SR)
    t = np.arange(n, dtype=np.float64) / SR
    left = rng.normal(size=n) * np.exp(-t * 3.4)
    right = rng.normal(size=n) * np.exp(-t * 3.4)
    left = _fft_filter(left, SR, lo=180.0, hi=5200.0)
    right = _fft_filter(right, SR, lo=180.0, hi=5200.0)
    fade = int(0.012 * SR)
    left[:fade] *= np.linspace(0.0, 1.0, fade)
    right[:fade] *= np.linspace(0.0, 1.0, fade)
    left /= max(1e-9, np.sqrt(np.sum(left ** 2)))
    right /= max(1e-9, np.sqrt(np.sum(right ** 2)))
    return left.astype(np.float64), right.astype(np.float64)


def render_track(spec: TrackSpec, sr: int = SR) -> RenderedTrack:
    """Render a seamless stereo loop and return it with UI metadata."""
    started = time.perf_counter()
    rng = np.random.default_rng((spec.seed * 2654435761 + 12345) & 0xFFFFFFFF)
    beat = spec.beat_seconds
    step = spec.step_seconds
    loop_seconds = spec.loop_seconds
    loop_frames = int(round(loop_seconds * sr))
    tail_frames = int(TAIL_SECONDS * sr)
    total = loop_frames + tail_frames
    style = getattr(spec, "style", "Standard")
    mix = STYLE_MIX.get(style, STYLE_MIX["Standard"])

    music = np.zeros((total, 2), dtype=BUS_DTYPE)
    drums = np.zeros((total, 2), dtype=BUS_DTYPE)
    melody = np.zeros((total, 2), dtype=BUS_DTYPE)
    send = np.zeros((total, 2), dtype=BUS_DTYPE)

    chord_span_bars = max(1, spec.bars // max(1, len(spec.chords)))
    chord_span_beats = chord_span_bars * 4

    # ---- drums ---------------------------------------------------------
    drum_pans = {"kick": 0.0, "snare": -0.08, "hat": 0.22,
                 "open": 0.28, "perc": -0.32}
    drum_gains = mix.drum_gains
    for row in DRUM_ROWS:
        for index, velocity in enumerate(spec.drums[row]):
            if velocity <= 0.0:
                continue
            when = index * step
            if index % 2 == 1:
                when += spec.swing * step * 0.5
            when += rng.normal(0.0, 0.0035 * (0.3 + spec.randomness))
            when = max(0.0, when)
            if row == "kick":
                voice = _kick_voice(float(velocity), rng)
            elif row == "snare":
                voice = _snare_voice(float(velocity), rng)
            elif row == "hat":
                voice = _hat_voice(float(velocity), rng, open_hat=False)
            elif row == "open":
                voice = _hat_voice(float(velocity), rng, open_hat=True)
            elif style == "Soul":
                voice = _tamb_voice(float(velocity), rng)
            else:
                voice = _perc_voice(float(velocity), rng)
            _add(drums, voice, when, drum_gains[row], drum_pans[row], send, 0.06)

    # ---- keys / chords -------------------------------------------------
    for ci, chord in enumerate(spec.chords):
        chord_start = ci * chord_span_beats * beat

        if style == "Rainy":
            # One or two long, soft chord washes per chord.
            hits = [(0.0, 1.0)]
            if rng.random() < 0.35 + 0.2 * spec.randomness:
                hits.append((4.0, 0.55))
            for beat_offset, probability in hits:
                if beat_offset > 0.0 and rng.random() > probability:
                    continue
                for ni, note in enumerate(chord):
                    when = chord_start + beat_offset * beat + rng.normal(0.0, 0.03)
                    duration = rng.uniform(2.4, 3.8)
                    velocity = rng.uniform(0.3, 0.5)
                    voice = _keys_voice(_midi_hz(note), duration, velocity, rng)
                    pan = -0.45 + 0.9 * (ni / max(1, len(chord) - 1))
                    _add(music, voice, max(0.0, when), 0.16, pan, send, 0.5)
            if rng.random() < 0.3 + 0.3 * spec.randomness:
                for k in range(2):
                    note = chord[k % len(chord)] + 12
                    when = chord_start + (1.5 + 2.5 * k) * beat
                    voice = _bell_voice(_midi_hz(note), 1.6, rng.uniform(0.14, 0.26), rng)
                    _add(melody, voice, when, 0.1, rng.uniform(-0.5, 0.5), send, 0.55)

        elif style == "Neon":
            # Short chord stabs under a 16th-note bell arpeggio.
            for ni, note in enumerate(chord):
                when = chord_start + ni * rng.uniform(0.004, 0.012)
                duration = rng.uniform(0.5, 1.0)
                voice = _keys_voice(_midi_hz(note), duration,
                                    rng.uniform(0.22, 0.4), rng)
                _add(music, voice, when, 0.09,
                     -0.4 + 0.8 * (ni / max(1, len(chord) - 1)), send, 0.3)
            pattern = list(range(len(chord))) + list(range(len(chord) - 2, 0, -1))
            for k in range(chord_span_beats * 4):
                if rng.random() > 0.62 + 0.16 * spec.randomness:
                    continue
                note = chord[pattern[k % len(pattern)]] + 12
                if note > 88:
                    note -= 12
                when = chord_start + k * beat / 4.0
                when += rng.normal(0.0, 0.004)
                voice = _bell_voice(_midi_hz(note), rng.uniform(0.35, 0.8),
                                    rng.uniform(0.1, 0.22), rng)
                _add(melody, voice, when, 0.075,
                     rng.uniform(-0.55, 0.55), send, 0.4)

        elif style == "Soul":
            # Percussive reed-key stabs over a plucked guitar arpeggio.
            hits = [(0.0, 1.0), (2.5, 0.66)]
            if rng.random() < 0.45 + 0.3 * spec.randomness:
                hits.append((3.5, 0.5))
            if rng.random() < 0.35 + 0.3 * spec.randomness:
                hits.append((4.0, 0.58))
            if rng.random() < 0.34 + 0.3 * spec.randomness:
                hits.append((6.5, 0.42))
            for beat_offset, probability in hits:
                if beat_offset > 0.0 and rng.random() > probability:
                    continue
                for ni, note in enumerate(chord):
                    when = (
                        chord_start
                        + beat_offset * beat
                        + ni * rng.uniform(0.006, 0.02)
                        + rng.normal(0.0, 0.005 * (0.2 + spec.randomness))
                    )
                    duration = rng.uniform(0.38, 0.9)
                    if beat_offset == 0.0:
                        duration *= 1.25
                    velocity = rng.uniform(0.4, 0.72)
                    voice = _reed_keys_voice(_midi_hz(note), duration, velocity, rng)
                    pan = -0.3 + 0.6 * (ni / max(1, len(chord) - 1))
                    _add(music, voice, when, 0.16, pan, send, 0.3)

            # Broken-chord guitar: 8th notes with rests and a few color notes.
            density = 0.64 + 0.16 * spec.randomness
            for k in range(chord_span_beats * 2):
                if rng.random() > density:
                    continue
                note = chord[k % len(chord)]
                if rng.random() < 0.18:
                    note = degree_to_midi(spec, (ci * 5 + k * 2) % 7 + 7)
                while note < 55:
                    note += 12
                while note > 84:
                    note -= 12
                when = chord_start + k * beat / 2.0
                when += rng.normal(0.0, 0.007 * spec.randomness)
                voice = _pluck_voice(_midi_hz(note), rng.uniform(0.9, 1.7),
                                     rng.uniform(0.26, 0.46), rng)
                _add(music, voice, when, 0.17, rng.uniform(-0.5, 0.5), send, 0.28)

            # Sparse guitar answer phrase.
            if rng.random() < 0.55 + 0.22 * spec.randomness:
                for _ in range(rng.choice((1, 1, 2))):
                    degree = spec.progression[ci] + 7 + int(rng.integers(0, 7))
                    note = degree_to_midi(spec, degree)
                    while note < 67:
                        note += 12
                    while note > 84:
                        note -= 12
                    when = chord_start + rng.uniform(0.0, chord_span_beats * beat * 0.85)
                    voice = _pluck_voice(_midi_hz(note), rng.uniform(1.0, 1.8),
                                         rng.uniform(0.24, 0.4), rng)
                    _add(melody, voice, when, 0.14, rng.uniform(-0.35, 0.35),
                         send, 0.25)

        else:
            # Standard / Jazz: block chords with optional broken-chord arps.
            jazz = style == "Jazz"
            style_pick = "block" if rng.random() < (0.78 if jazz else 0.62) else "arp"

            if style_pick == "block":
                hits = [(0.0, 1.0)]
                hits.append((2.5, 0.72))
                if rng.random() < (0.4 if jazz else 0.32) + 0.3 * spec.randomness:
                    hits.append((4.0, 0.6))
                if rng.random() < (0.3 if jazz else 0.15) + 0.35 * spec.randomness:
                    hits.append((6.5, 0.46))
                if jazz and rng.random() < 0.45:
                    hits.append((3.5, 0.42))
                for beat_offset, probability in hits:
                    if beat_offset > 0.0 and rng.random() > probability:
                        continue
                    for ni, note in enumerate(chord):
                        when = (
                            chord_start
                            + beat_offset * beat
                            + ni * rng.uniform(0.008, 0.024)
                            + rng.normal(0.0, 0.006 * (0.2 + spec.randomness))
                        )
                        duration = rng.uniform(1.15, 2.2) * (1.3 if beat_offset == 0.0 else 1.0)
                        velocity = rng.uniform(0.42, 0.8)
                        voice = _keys_voice(_midi_hz(note), duration, velocity, rng)
                        pan = -0.35 + 0.7 * (ni / max(1, len(chord) - 1))
                        _add(music, voice, when, 0.2, pan, send, 0.32)
            else:
                # Broken-chord arpeggio, loosely following the chord tones.
                density = 0.66 if jazz else 0.58
                for k in range(chord_span_beats * 2):
                    if rng.random() > density + 0.18 * spec.randomness:
                        continue
                    note = chord[k % len(chord)]
                    if rng.random() < 0.22:
                        note = degree_to_midi(spec, (ci * 3 + k) % 7 + 7)
                    when = chord_start + k * beat / 2.0
                    when += rng.normal(0.0, 0.008 * spec.randomness)
                    duration = rng.uniform(0.7, 1.4)
                    velocity = rng.uniform(0.3, 0.58)
                    voice = _keys_voice(_midi_hz(note), duration, velocity, rng)
                    _add(music, voice, when, 0.16, rng.uniform(-0.45, 0.45),
                         send, 0.38)

            # Sparse lead line in the upper register.
            lead_probability = {"Standard": 0.5, "Jazz": 0.78}.get(style, 0.5)
            if rng.random() < lead_probability + 0.2 * spec.randomness:
                lead_count = rng.choice((1, 2, 3)) if jazz else rng.choice((1, 1, 2))
                for _ in range(lead_count):
                    degree = spec.progression[ci] + 7 + int(rng.integers(0, 7))
                    note = degree_to_midi(spec, degree)
                    while note < 70:
                        note += 12
                    while note > 86:
                        note -= 12
                    when = chord_start + rng.uniform(0.0, chord_span_beats * beat * 0.9)
                    duration = rng.uniform(0.8, 1.8) if jazz else rng.uniform(1.2, 2.4)
                    velocity = rng.uniform(0.28, 0.5) if jazz else rng.uniform(0.22, 0.44)
                    voice = _keys_voice(_midi_hz(note), duration, velocity, rng)
                    _add(melody, voice, when, 0.14 if not jazz else 0.12,
                         rng.uniform(-0.3, 0.3), send, 0.22)

    # ---- pad -----------------------------------------------------------
    pad_gain = mix.pad_gain
    for ci, chord in enumerate(spec.chords):
        chord_start = ci * chord_span_beats * beat
        duration = chord_span_beats * beat + (2.0 if style == "Rainy" else 1.4)
        pad_notes = chord[:3]
        for ni, note in enumerate(pad_notes):
            if style == "Neon":
                voice = _synth_pad_voice(
                    _midi_hz(note), duration, rng.uniform(0.26, 0.42), rng
                )
            else:
                voice = _pad_voice(
                    _midi_hz(note), duration, rng.uniform(0.3, 0.48), rng
                )
            _add(music, voice, chord_start, pad_gain,
                 -0.55 + 0.55 * ni, send, 0.32 if style == "Rainy" else 0.25)

    # ---- bass ----------------------------------------------------------
    for bar in range(spec.bars):
        ci = min(len(spec.chords) - 1, bar // chord_span_bars)
        root = spec.chord_roots[ci]
        bass_note = 36 + ((root - 36) % 12)

        if style == "Jazz":
            # Walking quarter-note line built from scale tones.
            walk = (0, 2, 4, 6)
            for index in range(4):
                degree = spec.progression[ci] + walk[(bar + index) % 4]
                note = degree_to_midi(spec, degree)
                while note < 33:
                    note += 12
                while note > 48:
                    note -= 12
                when = bar * 4 * beat + index * beat
                duration = beat * rng.uniform(0.72, 0.95)
                voice = _bass_voice(_midi_hz(note), duration,
                                    rng.uniform(0.42, 0.62))
                _add(music, voice, when, 0.22, 0.05, send, 0.05)

        elif style == "Rainy":
            when = bar * 4 * beat
            duration = beat * rng.uniform(2.4, 3.2)
            voice = _bass_voice(_midi_hz(bass_note), duration,
                                rng.uniform(0.46, 0.62))
            _add(music, voice, when, 0.2, 0.0)

        elif style == "Neon":
            for half in range(8):
                note = bass_note + (7 if half % 4 == 2 else 0)
                when = bar * 4 * beat + half * beat / 2.0
                duration = beat * 0.42
                voice = _bass_voice(_midi_hz(note), duration,
                                    rng.uniform(0.4, 0.58))
                _add(music, voice, when, 0.18, 0.0)

        elif style == "Soul":
            when = bar * 4 * beat
            duration = beat * rng.uniform(1.05, 1.5)
            voice = _bass_voice(_midi_hz(bass_note), duration,
                                rng.uniform(0.64, 0.86))
            _add(music, voice, when, 0.26, 0.0)

            if rng.random() < 0.34 + 0.34 * spec.randomness:
                when = bar * 4 * beat + rng.choice((2.5, 3.5)) * beat
                note = bass_note + (7 if rng.random() < 0.55 else 0)
                if note > 47:
                    note -= 12
                duration = beat * rng.uniform(0.5, 0.9)
                voice = _bass_voice(_midi_hz(note), duration,
                                    rng.uniform(0.38, 0.62))
                _add(music, voice, when, 0.18, 0.0)

            if rng.random() < 0.16 + 0.22 * spec.randomness:
                when = bar * 4 * beat + rng.choice((1.5, 2.0)) * beat
                voice = _bass_voice(
                    _midi_hz(bass_note), beat * rng.uniform(0.35, 0.6),
                    rng.uniform(0.3, 0.5),
                )
                _add(music, voice, when, 0.15, 0.0)

        else:
            when = bar * 4 * beat
            duration = beat * rng.uniform(1.15, 1.65)
            voice = _bass_voice(_midi_hz(bass_note), duration,
                                rng.uniform(0.62, 0.84))
            _add(music, voice, when, 0.26, 0.0)

            if rng.random() < 0.22 + 0.3 * spec.randomness:
                when = bar * 4 * beat + rng.choice((2.5, 3.5)) * beat
                note = bass_note + (7 if rng.random() < 0.45 else 0)
                if note > 47:
                    note -= 12
                duration = beat * rng.uniform(0.55, 0.95)
                voice = _bass_voice(_midi_hz(note), duration,
                                    rng.uniform(0.35, 0.6))
                _add(music, voice, when, 0.18, 0.0)

    # ---- tape / vinyl / rain ambience ----------------------------------
    loop_len = loop_frames
    hiss_l = _fft_filter(rng.normal(size=loop_len), sr, lo=350.0, hi=6800.0)
    hiss_r = _fft_filter(rng.normal(size=loop_len), sr, lo=350.0, hi=6800.0)
    slow = 1.0 + 0.28 * np.sin(
        np.linspace(0.0, 2.0 * np.pi * 3.0, loop_len, endpoint=False)
    )
    hiss_gain = mix.hiss_gain
    hiss_l *= slow * hiss_gain
    hiss_r *= slow * hiss_gain
    ambient = np.stack((hiss_l, hiss_r), axis=1).astype(BUS_DTYPE)

    if style == "Rainy":
        # A slow-breathing rain bed; the drums stay almost out of its way.
        rain_l = _fft_filter(rng.normal(size=loop_len), sr, lo=400.0, hi=7200.0)
        rain_r = _fft_filter(rng.normal(size=loop_len), sr, lo=400.0, hi=7200.0)
        rain_t = np.linspace(0.0, loop_seconds, loop_len, endpoint=False)
        rain_mod = 0.62 + 0.24 * np.sin(2.0 * np.pi * 0.07 * rain_t)
        rain_mod += 0.14 * np.sin(2.0 * np.pi * 0.031 * rain_t + 1.4)
        rain_l *= rain_mod * 0.02
        rain_r *= rain_mod * 0.019
        ambient += np.stack((rain_l, rain_r), axis=1).astype(BUS_DTYPE)
        # Occasional water droplets in the high register.
        for _ in range(int(6 + 14 * spec.randomness)):
            when = float(rng.uniform(0.0, loop_seconds))
            freq = float(rng.uniform(1400.0, 3400.0))
            voice = _bell_voice(freq, 0.7, rng.uniform(0.04, 0.1), rng)
            _add(ambient, voice, when, 0.5, rng.uniform(-0.75, 0.75))

    pops = int(loop_seconds * (1.8 + 7.0 * spec.randomness))
    pops = int(pops * mix.pops_scale)
    crackle = np.zeros((total, 2), dtype=BUS_DTYPE)
    for _ in range(pops):
        start = int(rng.uniform(0.0, loop_seconds) * sr)
        length = int(rng.uniform(0.002, 0.018) * sr)
        if length < 4:
            continue
        t = np.arange(length, dtype=np.float64) / sr
        pop = rng.normal(size=length) * np.exp(-t * rng.uniform(65.0, 260.0))
        pop = _fft_filter(pop, sr, lo=900.0, hi=9500.0)
        pop *= rng.uniform(0.012, 0.06) * (0.55 + 0.7 * spec.randomness)
        _add(crackle, pop, start / sr, 1.0, rng.uniform(-0.65, 0.65))

    # ---- echo send -----------------------------------------------------
    echo_beat = mix.echo_beat
    delay_seconds = beat * echo_beat
    shift = int(delay_seconds * sr)
    echo_gain = mix.echo_gain
    echo = np.zeros_like(melody)
    for tap in range(1, 4):
        offset = shift * tap
        if offset >= total:
            break
        gain = echo_gain * (0.48 ** (tap - 1))
        echo[offset:, 0] += melody[:-offset, 1] * gain
        echo[offset:, 1] += melody[:-offset, 0] * gain
    echo[:, 0] = _fft_filter(echo[:, 0], sr, lo=220.0, hi=3800.0)
    echo[:, 1] = _fft_filter(echo[:, 1], sr, lo=220.0, hi=3800.0)

    # ---- dry bus fold --------------------------------------------------
    # Sum the dry rhythm/melody buses in place before the reverb pass, so the
    # two largest buffers can be released before the convolution starts.
    melody_gain = mix.melody_gain
    np.add(music, drums, out=music)
    np.multiply(melody, melody_gain, out=melody)
    np.add(music, melody, out=music)
    drums = None
    melody = None

    # ---- reverb --------------------------------------------------------
    ir_seconds = mix.reverb_seconds
    wet_mix = mix.wet_mix
    ir_l, ir_r = _make_ir(rng, ir_seconds)
    wet_l = _convolve(send[:, 0], ir_l)
    wet_r = _convolve(send[:, 1], ir_r)
    send = None
    np.multiply(wet_l, wet_mix, out=wet_l)
    np.multiply(wet_r, wet_mix, out=wet_r)
    np.add(music[:, 0], wet_l, out=music[:, 0])
    np.add(music[:, 1], wet_r, out=music[:, 1])
    wet_l = None
    wet_r = None

    # ---- sum, tape colour, loop ---------------------------------------
    np.add(music, echo, out=music)
    echo = None
    music[:loop_len] += ambient
    ambient = None
    music += crackle
    crackle = None

    # Saturation and gentle band limiting.
    music *= mix.drive
    np.tanh(music, out=music)
    music[:, 0] = _fft_filter(music[:, 0], sr, lo=32.0, hi=mix.lowpass)
    music[:, 1] = _fft_filter(music[:, 1], sr, lo=32.0, hi=mix.lowpass)

    loop = music[:loop_len].copy()
    tail = music[loop_len:loop_len + min(tail_frames, loop_len)]
    loop[:tail.shape[0]] += tail

    # Remove DC and normalise with a little headroom.
    loop -= loop.mean(axis=0, keepdims=True)
    peak = float(np.max(np.abs(loop)))
    if peak > 1e-8:
        loop *= 0.86 / peak

    # A very short edge fade removes any sample-level click at the loop seam
    # without touching the groove.
    edge = max(2, min(int(0.006 * sr), loop.shape[0] // 8))
    ramp = np.linspace(0.0, 1.0, edge, dtype=BUS_DTYPE)[:, None]
    loop[:edge] *= ramp
    loop[-edge:] *= ramp[::-1]

    np.clip(loop, -1.0, 1.0, out=loop)

    mono = np.max(np.abs(loop), axis=1)
    buckets = 512
    edges = np.linspace(0, loop.shape[0], buckets + 1).astype(np.int64)
    peaks = np.array(
        [float(mono[edges[i]:max(edges[i] + 1, edges[i + 1])].max())
         for i in range(buckets)],
        dtype=np.float32,
    )
    duration = time.perf_counter() - started
    return RenderedTrack(
        audio=loop,
        spec=spec,
        loop_frames=loop_frames,
        sample_rate=sr,
        peaks=peaks,
        render_seconds=duration,
    )
