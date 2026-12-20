from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lofi import settings as settings_mod  # noqa: E402
from lofi.settings import SettingsStore  # noqa: E402


class SettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.original = settings_mod._candidate_paths

    def tearDown(self) -> None:
        settings_mod._candidate_paths = self.original
        self.tmp.cleanup()

    def test_load_falls_back_to_existing_later_candidate(self) -> None:
        first = self.dir / "portable" / "LofiReactor.settings.json"
        second = self.dir / "appdata" / "settings.json"
        first.parent.mkdir(parents=True)
        second.parent.mkdir(parents=True)
        second.write_text(
            json.dumps({"style": "Soul", "speed": 0.9, "volume": 33}),
            encoding="utf-8",
        )
        settings_mod._candidate_paths = lambda: [first, second]
        values = SettingsStore().load()
        self.assertEqual(values["style"], "Soul")
        self.assertAlmostEqual(values["speed"], 0.9)
        self.assertEqual(values["volume"], 33)

    def test_load_skips_invalid_file(self) -> None:
        first = self.dir / "a" / "LofiReactor.settings.json"
        second = self.dir / "b" / "settings.json"
        first.parent.mkdir(parents=True)
        second.parent.mkdir(parents=True)
        first.write_text("{not json", encoding="utf-8")
        second.write_text(json.dumps({"style": "Jazz", "tempo": 99}), encoding="utf-8")
        settings_mod._candidate_paths = lambda: [first, second]
        values = SettingsStore().load()
        self.assertEqual(values["style"], "Jazz")
        self.assertEqual(values["tempo"], 99)

    def test_invalid_values_are_sanitised(self) -> None:
        path = self.dir / "settings.json"
        path.write_text(
            json.dumps({"style": "Polka", "tempo": 500, "micro_w": 10}),
            encoding="utf-8",
        )
        settings_mod._candidate_paths = lambda: [path]
        values = SettingsStore().load()
        self.assertEqual(values["style"], "Standard")
        self.assertEqual(values["tempo"], 110)
        self.assertEqual(values["micro_w"], 400)


if __name__ == "__main__":
    unittest.main()
