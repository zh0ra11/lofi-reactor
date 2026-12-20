from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lofi.theory import (  # noqa: E402
    DRUM_ROWS,
    PROGRESSIONS,
    SCALES,
    STYLE_NAMES,
    STYLE_PROGRESSIONS,
    STYLE_SCALES,
    TrackSpec,
    degree_to_midi,
    make_spec,
)


class TheoryTests(unittest.TestCase):
    def test_spec_is_deterministic(self) -> None:
        a = make_spec(123456, bpm=74, swing=0.18, randomness=0.55)
        b = make_spec(123456, bpm=74, swing=0.18, randomness=0.55)
        self.assertEqual(a.title, b.title)
        self.assertEqual(a.key_label, b.key_label)
        self.assertEqual(a.chord_names, b.chord_names)
        self.assertEqual(a.progression, b.progression)
        for row in DRUM_ROWS:
            np.testing.assert_array_equal(a.drums[row], b.drums[row])

    def test_spec_ranges(self) -> None:
        for seed in range(30):
            spec = make_spec(seed, bpm=1000, swing=-1, randomness=5)
            self.assertEqual(spec.bpm, 110)
            self.assertEqual(spec.swing, 0.0)
            self.assertEqual(spec.randomness, 1.0)
            self.assertIn(spec.scale_name, SCALES)
            self.assertIn(spec.progression, PROGRESSIONS)
            self.assertEqual(len(spec.chords), len(spec.progression))
            self.assertEqual(len(spec.chord_names), len(spec.progression))
            for row in DRUM_ROWS:
                self.assertEqual(spec.drums[row].shape, (spec.total_steps,))
                self.assertGreaterEqual(float(spec.drums[row].min()), 0.0)
                self.assertLessEqual(float(spec.drums[row].max()), 1.0)
            self.assertTrue(spec.title)

    def test_chords_are_audible_and_sane(self) -> None:
        spec = make_spec(7, bpm=80)
        for chord in spec.chords:
            self.assertGreaterEqual(len(chord), 3)
            for note in chord:
                self.assertGreater(note, 35)
                self.assertLess(note, 90)
        for degree in range(-7, 15):
            note = degree_to_midi(spec, degree)
            self.assertGreater(note, 20)
            self.assertLess(note, 110)

    def test_spec_fields(self) -> None:
        spec = make_spec(1, bpm=74)
        self.assertIsInstance(spec, TrackSpec)
        self.assertAlmostEqual(spec.loop_seconds, spec.bars * 4 * 60 / spec.bpm)
        self.assertAlmostEqual(spec.step_seconds, spec.beat_seconds / 4)
        self.assertEqual(len(spec.seed_hex), 8)

    def test_all_styles_are_valid(self) -> None:
        for style in STYLE_NAMES:
            spec = make_spec(2026, bpm=80, style=style)
            self.assertEqual(spec.style, style)
            self.assertIn(spec.progression, STYLE_PROGRESSIONS[style])
            self.assertIn(spec.scale_name, SCALES)
            self.assertEqual(len(spec.chords), len(spec.progression))
            for row in DRUM_ROWS:
                self.assertEqual(spec.drums[row].shape, (spec.total_steps,))
            again = make_spec(2026, bpm=80, style=style)
            self.assertEqual(spec.title, again.title)
            self.assertEqual(spec.progression, again.progression)
            self.assertEqual(spec.chord_names, again.chord_names)

    def test_unknown_style_falls_back(self) -> None:
        spec = make_spec(4, style="Polka")
        self.assertEqual(spec.style, "Standard")
        self.assertIn(spec.progression, PROGRESSIONS)

    def test_style_tables_cover_every_style(self) -> None:
        from lofi.synth import STYLE_MIX
        from lofi.theory import STYLE_EXTENSION

        self.assertEqual(set(STYLE_SCALES), set(STYLE_NAMES))
        self.assertEqual(set(STYLE_PROGRESSIONS), set(STYLE_NAMES))
        self.assertEqual(set(STYLE_EXTENSION), set(STYLE_NAMES))
        self.assertEqual(set(STYLE_MIX), set(STYLE_NAMES))
        for style in STYLE_NAMES:
            self.assertEqual(set(STYLE_MIX[style].drum_gains), set(DRUM_ROWS))
            self.assertTrue(STYLE_PROGRESSIONS[style])
            for name, weight in STYLE_SCALES[style]:
                self.assertIn(name, SCALES)
                self.assertGreater(weight, 0)

    def test_version_matches_windows_resource(self) -> None:
        from lofi import __version__

        text = (ROOT / "version_info.txt").read_text(encoding="utf-8")
        self.assertIn(f'StringStruct("FileVersion", "{__version__}.0")', text)
        self.assertIn(f'StringStruct("ProductVersion", "{__version__}.0")', text)


if __name__ == "__main__":
    unittest.main()
