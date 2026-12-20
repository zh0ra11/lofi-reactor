"""Music theory and pattern generation for Lofi Reactor.

The generator is deliberately deterministic for a given seed: the same seed,
tempo, swing and randomness values always produce the same track.  This makes
"new track" reproducible and lets the UI regenerate a track after a parameter
change without losing its identity.
"""

from __future__ import annotations

from dataclasses import dataclass
import random

import numpy as np

NOTE_NAMES = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")

SCALES: dict[str, tuple[int, ...]] = {
    "Dorian": (0, 2, 3, 5, 7, 9, 10),
    "Aeolian": (0, 2, 3, 5, 7, 8, 10),
    "Major": (0, 2, 4, 5, 7, 9, 11),
    "Mixolydian": (0, 2, 4, 5, 7, 9, 10),
    "Lydian": (0, 2, 4, 6, 7, 9, 11),
}

# Scale-degree progressions that sit comfortably in a lo-fi context.
PROGRESSIONS: tuple[tuple[int, ...], ...] = (
    (0, 5, 3, 4),   # i  VI iv v
    (1, 4, 0, 5),   # ii V  i  vi
    (0, 3, 5, 4),   # i  iv VI v
    (0, 6, 3, 4),   # i  VII iv v
    (3, 4, 0, 5),   # iv v  i  vi
    (0, 2, 5, 4),   # i  III VI v
)

STYLE_NAMES: tuple[str, ...] = ("Standard", "Jazz", "Rainy", "Neon", "Soul")

STYLE_SCALES: dict[str, tuple[tuple[str, int], ...]] = {
    "Standard": (
        ("Dorian", 38), ("Aeolian", 24), ("Major", 20),
        ("Mixolydian", 14), ("Lydian", 4),
    ),
    "Jazz": (
        ("Dorian", 30), ("Mixolydian", 26), ("Major", 24),
        ("Aeolian", 12), ("Lydian", 8),
    ),
    "Rainy": (
        ("Aeolian", 42), ("Dorian", 30), ("Mixolydian", 18), ("Major", 10),
    ),
    "Neon": (
        ("Major", 32), ("Lydian", 30), ("Mixolydian", 24), ("Dorian", 14),
    ),
    "Soul": (
        ("Dorian", 32), ("Major", 24), ("Mixolydian", 24), ("Aeolian", 20),
    ),
}

STYLE_PROGRESSIONS: dict[str, tuple[tuple[int, ...], ...]] = {
    "Standard": PROGRESSIONS,
    "Jazz": (
        (1, 4, 0, 5),   # ii V  i  vi
        (1, 4, 0, 0),   # ii V  i  i
        (3, 4, 0, 5),   # iv v  i  vi
        (0, 5, 1, 4),   # i  VI ii V
        (1, 4, 3, 4),   # ii V  iv v
        (2, 5, 1, 4),   # iii VI ii V
    ),
    "Rainy": (
        (0, 5, 3, 4),   # i  VI iv v
        (0, 3, 5, 4),   # i  iv VI v
        (0, 6, 3, 4),   # i  VII iv v
        (5, 3, 0, 4),   # vi iv i  v
        (0, 2, 5, 4),   # i  III VI v
    ),
    "Neon": (
        (0, 4, 5, 3),   # I  V  vi IV
        (0, 5, 3, 4),   # I  vi IV V
        (3, 0, 4, 5),   # IV I  V  vi
        (0, 2, 4, 5),   # I  iii V  vi
        (5, 3, 0, 4),   # vi IV I  V
    ),
    "Soul": (
        (0, 3, 4, 3),   # I  IV V  IV   / i iv v  iv
        (0, 5, 3, 4),   # I  vi IV V    / i VI iv v
        (0, 2, 5, 4),   # I  iii vi V   / i III VI v
        (5, 3, 0, 4),   # vi IV I  V    / VI iv i  v
        (3, 4, 0, 5),   # IV V  I  vi   / iv v  i  VI
        (0, 4, 3, 4),   # I  V  IV V    / i v  iv v
    ),
}

DRUM_ROWS = ("kick", "snare", "hat", "open", "perc")

STYLE_EXTENSION: dict[str, float] = {
    "Standard": 0.48, "Jazz": 0.86, "Rainy": 0.62, "Neon": 0.4, "Soul": 0.66,
}

_TITLE_ADJECTIVES = (
    "Velvet", "Midnight", "Amber", "Paper", "Neon", "Quiet", "Dusty",
    "Slow", "Golden", "Faded", "Rainy", "Soft", "Static", "Hollow",
    "Mellow", "Crimson", "Lunar", "Warm", "Silver", "Sunday",
)
_TITLE_NOUNS = (
    "Tape", "Rain", "Static", "Window", "Fog", "Street", "Room", "Moon",
    "Dust", "Coffee", "Signal", "Vinyl", "Dream", "Corner", "Haze",
    "Letters", "Polaroid", "Sidewalk", "Cassette", "Afterglow",
)

_KEYS = (0, 2, 3, 5, 7, 8, 10)  # C D Eb F G Ab Bb


@dataclass(slots=True)
class TrackSpec:
    """Everything the synth and the UI need to know about one track."""

    seed: int
    bpm: int
    swing: float           # 0..1
    randomness: float      # 0..1
    style: str             # Standard / Jazz / Rainy / Neon / Soul
    bars: int
    root_pc: int
    root_midi: int
    scale_name: str
    scale: tuple[int, ...]
    progression: tuple[int, ...]
    chords: list[list[int]]
    chord_roots: list[int]
    chord_names: list[str]
    drums: dict[str, np.ndarray]
    title: str

    @property
    def steps_per_bar(self) -> int:
        return 16

    @property
    def total_steps(self) -> int:
        return self.bars * self.steps_per_bar

    @property
    def beat_seconds(self) -> float:
        return 60.0 / self.bpm

    @property
    def step_seconds(self) -> float:
        return self.beat_seconds / 4.0

    @property
    def loop_seconds(self) -> float:
        return self.bars * 4.0 * self.beat_seconds

    @property
    def key_name(self) -> str:
        return NOTE_NAMES[self.root_pc]

    @property
    def key_label(self) -> str:
        return f"{self.key_name} {self.scale_name}"

    @property
    def seed_hex(self) -> str:
        return f"{self.seed & 0xFFFFFFFF:08X}"


def degree_to_midi(spec: TrackSpec, degree: int) -> int:
    """Map a (possibly negative / >6) scale degree to a MIDI note."""
    octave, index = divmod(degree, 7)
    return spec.root_midi + 12 * octave + spec.scale[index]


def _chord_notes(spec: TrackSpec, degree: int) -> list[int]:
    return [degree_to_midi(spec, degree + 2 * i) for i in range(4)]


def _chord_name(tones: list[int]) -> str:
    root = tones[0]
    intervals = [(t - root) % 12 for t in tones]
    third, fifth, seventh = intervals[1], intervals[2], intervals[3]
    if third == 4 and fifth == 7:
        base = ""
    elif third == 3 and fifth == 7:
        base = "m"
    elif third == 3 and fifth == 6:
        base = "dim"
    elif third == 4 and fifth == 8:
        base = "aug"
    else:
        base = "sus"

    if seventh == 11:
        suffix = "maj7" if base == "" else f"{base}maj7"
    elif seventh == 10:
        suffix = f"{base}7"
    elif seventh == 9:
        suffix = f"{base}6"
    else:
        suffix = base
    return f"{NOTE_NAMES[root % 12]}{suffix}"


def _voice(tones: list[int], previous_center: float, rng: random.Random) -> list[int]:
    """Move a chord into a warm mid register with smooth voice leading."""
    notes = list(tones)
    while min(notes) < 55:
        notes = [n + 12 for n in notes]
    while max(notes) > 82:
        notes = [n - 12 for n in notes]

    candidates: list[list[int]] = []
    for shift in (-12, 0, 12):
        moved = [n + shift for n in notes]
        if 52 <= min(moved) and max(moved) <= 84:
            candidates.append(moved)
    if candidates:
        notes = min(
            candidates,
            key=lambda c: abs((sum(c) / len(c)) - previous_center),
        )

    # Drop a note occasionally to avoid identical block voicings.
    if len(notes) > 3 and rng.random() < 0.35:
        notes = notes[:3]

    if rng.random() < 0.35:
        notes = sorted(n + 12 if n == min(notes) else n for n in notes)
    return sorted(notes)


def _make_drums(rng: random.Random, bars: int, randomness: float,
                style: str) -> dict[str, np.ndarray]:
    steps = bars * 16
    drums = {name: np.zeros(steps, dtype=np.float32) for name in DRUM_ROWS}
    r = randomness

    def put(row: str, step: int, velocity: float) -> None:
        if 0 <= step < steps:
            drums[row][step] = max(drums[row][step], float(np.clip(velocity, 0.05, 1.0)))

    for bar in range(bars):
        base = bar * 16

        if style == "Jazz":
            # Feathery kick, brushed backbeat and a ride-like hat pattern.
            put("kick", base + 0, rng.uniform(0.34, 0.5))
            if rng.random() < 0.55 + 0.25 * r:
                put("kick", base + 10, rng.uniform(0.16, 0.3))
            put("snare", base + 4, rng.uniform(0.26, 0.42))
            put("snare", base + 12, rng.uniform(0.3, 0.48))
            for step in range(0, 16, 2):
                if step % 4 == 0 or rng.random() < 0.75 + 0.15 * r:
                    put("hat", base + step, rng.uniform(0.2, 0.34))
            for step in (3, 7, 11, 15):
                if rng.random() < 0.12 + 0.28 * r:
                    put("hat", base + step, rng.uniform(0.06, 0.14))
            for step in (2, 6, 10, 14):
                if rng.random() < 0.1 + 0.2 * r:
                    put("snare", base + step, rng.uniform(0.06, 0.15))
            if rng.random() < 0.2 + 0.3 * r:
                put("open", base + rng.choice((6, 14)), rng.uniform(0.1, 0.22))
            if rng.random() < 0.2 + 0.3 * r:
                put("perc", base + rng.choice((3, 7, 11)), rng.uniform(0.08, 0.18))

        elif style == "Rainy":
            # Very soft, wide-spaced drums; the rain and pads carry the track.
            put("kick", base + 0, rng.uniform(0.3, 0.44))
            if rng.random() < 0.35 + 0.25 * r:
                put("kick", base + 10, rng.uniform(0.12, 0.24))
            put("snare", base + 4, rng.uniform(0.16, 0.28))
            put("snare", base + 12, rng.uniform(0.18, 0.3))
            for step in range(0, 16, 4):
                put("hat", base + step, rng.uniform(0.1, 0.2))
            if rng.random() < 0.3 + 0.3 * r:
                put("open", base + 14, rng.uniform(0.08, 0.16))
            for step in range(16):
                if rng.random() < 0.03 + 0.07 * r:
                    put("perc", base + step, rng.uniform(0.04, 0.12))

        elif style == "Neon":
            # Four-on-the-floor with offbeat hats and a 16th-note shaker.
            for step in (0, 4, 8, 12):
                put("kick", base + step, rng.uniform(0.86, 1.0))
            if rng.random() < 0.22 + 0.2 * r:
                put("kick", base + 14, rng.uniform(0.3, 0.5))
            put("snare", base + 4, rng.uniform(0.68, 0.86))
            put("snare", base + 12, rng.uniform(0.72, 0.9))
            for step in (2, 6, 10, 14):
                put("hat", base + step, rng.uniform(0.32, 0.5))
            for step in range(16):
                if rng.random() < 0.35 + 0.25 * r:
                    put("hat", base + step, rng.uniform(0.05, 0.14))
            if rng.random() < 0.45 + 0.25 * r:
                put("open", base + rng.choice((6, 14)), rng.uniform(0.18, 0.32))
            for step in (3, 7, 11, 15):
                if rng.random() < 0.2 + 0.25 * r:
                    put("perc", base + step, rng.uniform(0.08, 0.18))

        elif style == "Soul":
            # Dusty boom-bap with a syncopated kick and tambourine backbeat.
            put("kick", base + 0, rng.uniform(0.86, 1.0))
            put("kick", base + 10, rng.uniform(0.42, 0.62))
            if rng.random() < 0.5 + 0.3 * r:
                put("kick", base + 7, rng.uniform(0.3, 0.52))
            if rng.random() < 0.16 + 0.3 * r:
                put("kick", base + 14, rng.uniform(0.22, 0.42))
            if rng.random() < 0.12 + 0.25 * r:
                put("kick", base + 3, rng.uniform(0.18, 0.34))

            put("snare", base + 4, rng.uniform(0.7, 0.88))
            put("snare", base + 12, rng.uniform(0.76, 0.94))
            if rng.random() < 0.2 + 0.4 * r:
                put("snare", base + 9, rng.uniform(0.1, 0.24))
            if rng.random() < 0.2 + 0.35 * r:
                put("snare", base + 15, rng.uniform(0.12, 0.28))

            for step in range(0, 16, 2):
                accent = 0.42 if step % 4 == 0 else 0.26
                put("hat", base + step, accent * rng.uniform(0.8, 1.15))
            for step in range(1, 16, 2):
                if rng.random() < 0.22 + 0.5 * r:
                    put("hat", base + step, rng.uniform(0.08, 0.22))

            for step in (2, 6, 10, 14):
                if rng.random() < 0.72 + 0.22 * r:
                    put("perc", base + step, rng.uniform(0.3, 0.48))
            for step in (3, 7, 11, 15):
                if rng.random() < 0.1 + 0.25 * r:
                    put("perc", base + step, rng.uniform(0.1, 0.22))

            if rng.random() < 0.2 + 0.35 * r:
                put("open", base + rng.choice((6, 14)), rng.uniform(0.12, 0.26))

        else:
            # Classic dusty boom-bap.
            put("kick", base + 0, rng.uniform(0.88, 1.0))
            put("kick", base + 10, rng.uniform(0.42, 0.62))
            if rng.random() < 0.45 + 0.35 * r:
                put("kick", base + 7, rng.uniform(0.28, 0.55))
            if rng.random() < 0.12 + 0.30 * r:
                put("kick", base + 14, rng.uniform(0.22, 0.45))

            put("snare", base + 4, rng.uniform(0.72, 0.9))
            put("snare", base + 12, rng.uniform(0.78, 0.96))
            if rng.random() < 0.12 + 0.35 * r:
                put("snare", base + rng.choice((7, 11, 15)), rng.uniform(0.12, 0.3))

            for step in range(0, 16, 2):
                accent = 0.46 if step % 4 == 0 else 0.28
                put("hat", base + step, accent * rng.uniform(0.8, 1.15))
            for step in range(1, 16, 2):
                if rng.random() < 0.18 + 0.48 * r:
                    put("hat", base + step, rng.uniform(0.08, 0.2))

            if rng.random() < 0.22 + 0.33 * r:
                put("open", base + rng.choice((6, 14)), rng.uniform(0.14, 0.3))

            for step in (3, 11):
                if rng.random() < 0.1 + 0.25 * r:
                    put("perc", base + step, rng.uniform(0.1, 0.28))

        # Fill at the end of every fourth bar.
        if bar % 4 == 3 and rng.random() < 0.45 + 0.3 * r:
            for step in (13, 14, 15):
                if rng.random() < 0.5:
                    put("snare", base + step, rng.uniform(0.1, 0.3))
            put("open", base + 15, rng.uniform(0.12, 0.28))

    return drums


def make_spec(
    seed: int,
    bpm: int = 74,
    swing: float = 0.18,
    randomness: float = 0.55,
    bars: int = 8,
    style: str = "Standard",
) -> TrackSpec:
    """Build a complete, deterministic track specification."""
    rng = random.Random(int(seed) & 0xFFFFFFFF)
    bpm = int(np.clip(round(bpm), 50, 110))
    swing = float(np.clip(swing, 0.0, 0.6))
    randomness = float(np.clip(randomness, 0.0, 1.0))
    if style not in STYLE_NAMES:
        style = "Standard"

    root_pc = rng.choice(_KEYS)
    root_midi = 48 + root_pc  # C3..B3
    scale_choices = STYLE_SCALES[style]
    scale_name = rng.choices(
        tuple(name for name, _ in scale_choices),
        weights=tuple(weight for _, weight in scale_choices),
        k=1,
    )[0]
    scale = SCALES[scale_name]
    progression = rng.choice(STYLE_PROGRESSIONS[style])

    spec = TrackSpec(
        seed=int(seed) & 0xFFFFFFFF,
        bpm=bpm,
        swing=swing,
        randomness=randomness,
        style=style,
        bars=bars,
        root_pc=root_pc,
        root_midi=root_midi,
        scale_name=scale_name,
        scale=scale,
        progression=progression,
        chords=[],
        chord_roots=[],
        chord_names=[],
        drums={},
        title=f"{rng.choice(_TITLE_ADJECTIVES)} {rng.choice(_TITLE_NOUNS)}",
    )

    extension_probability = STYLE_EXTENSION[style]
    previous_center = 64.0
    for degree in progression:
        raw = _chord_notes(spec, degree)
        voiced = _voice(raw, previous_center, rng)
        if rng.random() < extension_probability:
            extra = degree_to_midi(spec, degree + 8)
            while extra < 58:
                extra += 12
            while extra > 84:
                extra -= 12
            if extra not in voiced:
                voiced = sorted(voiced + [extra])
        if style == "Jazz" and rng.random() < 0.45:
            color = degree_to_midi(spec, degree + 12)
            while color < 62:
                color += 12
            while color > 86:
                color -= 12
            if color not in voiced:
                voiced = sorted(voiced + [color])
        spec.chords.append(voiced)
        spec.chord_roots.append(min(raw))
        spec.chord_names.append(_chord_name(raw))
        previous_center = sum(voiced) / len(voiced)

    spec.drums = _make_drums(rng, bars, randomness, style)
    return spec
