from __future__ import annotations

import sys
import wave
from pathlib import Path

import numpy as np


def analyze(path: Path) -> None:
    with wave.open(str(path), "rb") as handle:
        channels = handle.getnchannels()
        frames = handle.getnframes()
        rate = handle.getframerate()
        raw = handle.readframes(frames)
    data = np.frombuffer(raw, dtype="<i2").reshape(-1, channels).astype(np.float64) / 32768.0
    mono = data.mean(axis=1)
    print(f"file       : {path}")
    print(f"frames     : {frames} ({frames / rate:.3f}s) @ {rate} Hz x{channels}")
    print(f"peak/rms   : {np.max(np.abs(data)):.3f} / {np.sqrt(np.mean(mono ** 2)):.3f}")
    print(f"dc         : {mono.mean():.5f}")
    print(f"seam jump  : {np.max(np.abs(data[-1] - data[0])):.4f}")
    print(f"clipped    : {np.sum(np.abs(data) >= 0.999)}")
    spec = np.abs(np.fft.rfft(mono * np.hanning(mono.size)))
    freqs = np.fft.rfftfreq(mono.size, 1.0 / rate)
    total = np.sum(spec ** 2) + 1e-12
    for lo, hi, name in (
        (20, 60, "sub"),
        (60, 250, "bass"),
        (250, 2000, "low-mid"),
        (2000, 6000, "mid-high"),
        (6000, 12000, "air"),
        (12000, 22050, "top"),
    ):
        mask = (freqs >= lo) & (freqs < hi)
        share = 100.0 * np.sum(spec[mask] ** 2) / total
        print(f"{name:9s}: {share:5.1f}%")
    # crude transient estimate: energy in 20 ms blocks above 2x median
    block = int(0.02 * rate)
    usable = mono[: (mono.size // block) * block].reshape(-1, block)
    energy = np.sqrt(np.mean(usable ** 2, axis=1))
    print(f"active blocks >2x median: {np.mean(energy > 2 * np.median(energy)) * 100:.1f}%")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python tools/analyze.py path\\to\\file.wav", file=sys.stderr)
        raise SystemExit(2)
    analyze(Path(sys.argv[1]))
