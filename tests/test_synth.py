from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lofi.synth import RenderedTrack, render_track  # noqa: E402
from lofi.theory import make_spec  # noqa: E402


class SynthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.spec = make_spec(424242, bpm=82, swing=0.2, randomness=0.45, bars=1)
        cls.track = render_track(cls.spec)

    def test_shape_and_dtype(self) -> None:
        self.assertIsInstance(self.track, RenderedTrack)
        self.assertEqual(self.track.audio.shape, (self.track.loop_frames, 2))
        self.assertEqual(self.track.audio.dtype, np.float32)
        self.assertEqual(self.track.audio.shape[0],
                         int(round(self.spec.loop_seconds * 44100)))

    def test_finite_and_normalised(self) -> None:
        audio = self.track.audio
        self.assertTrue(np.isfinite(audio).all())
        peak = float(np.max(np.abs(audio)))
        self.assertGreater(peak, 0.5)
        self.assertLessEqual(peak, 0.87)
        rms = float(np.sqrt(np.mean(audio ** 2)))
        self.assertGreater(rms, 0.01)

    def test_stereo_information(self) -> None:
        audio = self.track.audio
        self.assertGreater(float(np.mean(np.abs(audio[:, 0] - audio[:, 1]))), 0.001)

    def test_seam_is_not_a_click(self) -> None:
        audio = self.track.audio
        jump = float(np.max(np.abs(audio[-1] - audio[0])))
        self.assertLess(jump, 0.25, f"loop seam jump is {jump:.3f}")

    def test_deterministic(self) -> None:
        again = render_track(self.spec)
        np.testing.assert_array_equal(self.track.audio, again.audio)

    def test_different_seed_differs(self) -> None:
        other = render_track(make_spec(987654, bpm=82, bars=1))
        self.assertGreater(
            float(np.mean(np.abs(self.track.audio - other.audio))), 0.0
        )

    def test_peaks_shape(self) -> None:
        self.assertEqual(self.track.peaks.shape, (512,))
        self.assertGreaterEqual(float(self.track.peaks.min()), 0.0)
        self.assertLessEqual(float(self.track.peaks.max()), 1.0)

    def test_all_styles_render_cleanly(self) -> None:
        from lofi.theory import STYLE_NAMES

        for style in STYLE_NAMES:
            spec = make_spec(5150, bpm=108, randomness=0.6, bars=1, style=style)
            track = render_track(spec)
            audio = track.audio
            self.assertEqual(audio.shape, (track.loop_frames, 2))
            self.assertTrue(np.isfinite(audio).all(), style)
            peak = float(np.max(np.abs(audio)))
            self.assertGreater(peak, 0.5, style)
            self.assertLessEqual(peak, 0.87, style)
            jump = float(np.max(np.abs(audio[-1] - audio[0])))
            self.assertLess(jump, 0.25, f"{style} seam jump {jump:.3f}")


if __name__ == "__main__":
    unittest.main()
