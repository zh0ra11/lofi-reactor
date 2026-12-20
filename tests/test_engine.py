from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lofi.engine import LofiEngine  # noqa: E402
from lofi.synth import RenderedTrack  # noqa: E402
from lofi.theory import make_spec  # noqa: E402


def track(seed: int = 1, frames: int = 32) -> RenderedTrack:
    spec = make_spec(seed, bpm=80, bars=1)
    audio = np.zeros((frames, 2), dtype=np.float32)
    audio[:, 0] = np.linspace(0.0, 1.0, frames, dtype=np.float32)
    audio[:, 1] = 0.5
    return RenderedTrack(
        audio=audio,
        spec=spec,
        loop_frames=frames,
        sample_rate=44100,
        peaks=np.zeros(512, dtype=np.float32),
        render_seconds=0.1,
    )


def constant_track(value: float, frames: int, seed: int = 1) -> RenderedTrack:
    spec = make_spec(seed, bpm=80, bars=1)
    audio = np.full((frames, 2), value, dtype=np.float32)
    return RenderedTrack(
        audio=audio,
        spec=spec,
        loop_frames=frames,
        sample_rate=44100,
        peaks=np.zeros(512, dtype=np.float32),
        render_seconds=0.1,
    )


class EngineTests(unittest.TestCase):
    def test_read_interpolates(self) -> None:
        buf = np.zeros((8, 2), dtype=np.float32)
        buf[:, 0] = np.arange(8, dtype=np.float32)
        out, pos = LofiEngine._read(buf, 0.0, 4, 0.5)
        self.assertEqual(out.shape, (4, 2))
        self.assertAlmostEqual(float(out[0, 0]), 0.0)
        self.assertAlmostEqual(float(out[2, 0]), 1.0)
        self.assertAlmostEqual(pos, 2.0)

    def test_read_wraps(self) -> None:
        buf = np.ones((4, 2), dtype=np.float32)
        out, pos = LofiEngine._read(buf, 2.0, 4, 1.0)
        self.assertTrue(np.allclose(out, 1.0))
        self.assertAlmostEqual(pos, 2.0)

    def test_set_track_without_stream(self) -> None:
        engine = LofiEngine()
        first = track(1, 64)
        engine.set_track(first)
        self.assertIs(engine.track, first)
        self.assertAlmostEqual(engine.position_fraction(), 0.0)
        second = track(2, 32)
        engine.set_track(second)
        self.assertIs(engine.track, second)

    def test_snapshot_shape(self) -> None:
        engine = LofiEngine()
        engine.set_track(track(3, 128))
        sample = engine.snapshot(64)
        self.assertEqual(sample.shape, (64,))
        self.assertEqual(sample.dtype, np.float32)

    def test_volume_and_speed_clamp(self) -> None:
        engine = LofiEngine()
        engine.set_volume(5.0)
        self.assertEqual(engine.volume, 1.0)
        engine.set_volume(-1.0)
        self.assertEqual(engine.volume, 0.0)
        engine.set_speed(9.0)
        self.assertAlmostEqual(engine.speed, 1.4)
        engine.set_speed(0.1)
        self.assertAlmostEqual(engine.speed, 0.6)

    def test_pause_keeps_position_and_stop_rewinds(self) -> None:
        engine = LofiEngine()
        engine.set_track(track(4, 128))
        engine._pos = 37.0
        engine._playing = True
        engine.pause()
        self.assertFalse(engine.playing)
        self.assertAlmostEqual(engine._pos, 37.0)

        engine._playing = True
        engine._pos = 37.0
        engine.stop()
        self.assertFalse(engine.playing)
        self.assertEqual(engine._pos, 0.0)
        self.assertEqual(engine.position_fraction(), 0.0)

    def test_retarget_during_crossfade_queues_without_jump(self) -> None:
        engine = LofiEngine()
        frames = 44100 * 5
        first = constant_track(0.6, frames, 1)
        second = constant_track(0.2, frames, 2)
        third = constant_track(-0.4, frames, 3)
        engine._current = first
        engine._playing = True
        engine._stream = object()
        engine.set_volume(1.0)
        engine._gain = 1.0
        block = np.zeros((2048, 2), dtype=np.float32)

        engine.set_track(second)
        for _ in range(10):
            engine._callback(block, 2048, None, None)
        self.assertIs(engine._next, second)
        self.assertGreater(engine._fade_pos, 0)
        before = float(block[0, 0])

        engine.set_track(third)
        engine._callback(block, 2048, None, None)
        after = float(block[0, 0])
        self.assertIs(engine._next, second, "active fade must finish first")
        self.assertIs(engine._pending, third)
        self.assertLess(abs(after - before), 0.01, "retarget jumped the mix")

        for _ in range(220):
            engine._callback(block, 2048, None, None)
        self.assertIs(engine._current, third)
        self.assertIsNone(engine._next)
        self.assertIsNone(engine._pending)


if __name__ == "__main__":
    unittest.main()
