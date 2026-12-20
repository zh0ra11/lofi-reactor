"""Portable settings storage.

The preferred location is a JSON file next to the executable, so the whole
application can travel on a USB stick.  If that directory is read-only, the
file falls back to %APPDATA%\\LofiReactor.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile

from .theory import STYLE_NAMES

APP_NAME = "LofiReactor"

DEFAULTS: dict[str, object] = {
    "tempo": 74,
    "swing": 18,
    "randomness": 55,
    "speed": 1.0,
    "volume": 72,
    "auto": True,
    "interval": 3,
    "style": "Standard",
    "mode": "micro",
    "animations": True,
    "micro_w": 444,
    "micro_h": 81,
}


def _app_directory() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _candidate_paths() -> list[Path]:
    paths = [_app_directory() / "LofiReactor.settings.json"]
    appdata = os.environ.get("APPDATA")
    if appdata:
        paths.append(Path(appdata) / APP_NAME / "settings.json")
    paths.append(Path(tempfile.gettempdir()) / APP_NAME / "settings.json")
    return paths


def _writable(path: Path) -> bool:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        probe = path.parent / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except Exception:
        return False


class SettingsStore:
    def __init__(self) -> None:
        self.path = next((p for p in _candidate_paths() if _writable(p)), None)
        self.values = dict(DEFAULTS)

    def load(self) -> dict[str, object]:
        # Read the first readable, valid settings file in priority order, even
        # if the preferred write location is currently missing or unwritable.
        raw: dict[str, object] | None = None
        for path in _candidate_paths():
            try:
                if not path.is_file():
                    continue
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(data, dict):
                raw = data
                break
        if raw is None:
            return dict(self.values)
        for key, default in DEFAULTS.items():
            value = raw.get(key, default)
            if isinstance(default, bool):
                self.values[key] = bool(value)
            elif isinstance(default, int):
                try:
                    self.values[key] = int(value)
                except Exception:
                    self.values[key] = default
            elif isinstance(default, float):
                try:
                    self.values[key] = float(value)
                except Exception:
                    self.values[key] = default
            elif isinstance(default, str):
                self.values[key] = str(value)
        # sanitise ranges
        self.values["tempo"] = max(50, min(110, int(self.values["tempo"])))
        self.values["swing"] = max(0, min(60, int(self.values["swing"])))
        self.values["randomness"] = max(0, min(100, int(self.values["randomness"])))
        self.values["speed"] = max(0.85, min(1.15, float(self.values["speed"])))
        self.values["volume"] = max(0, min(100, int(self.values["volume"])))
        self.values["interval"] = max(1, min(30, int(self.values["interval"])))
        if self.values["style"] not in STYLE_NAMES:
            self.values["style"] = DEFAULTS["style"]
        if self.values["mode"] not in ("micro", "mini", "full"):
            self.values["mode"] = DEFAULTS["mode"]
        self.values["micro_w"] = max(400, min(1400, int(self.values["micro_w"])))
        self.values["micro_h"] = max(78, min(500, int(self.values["micro_h"])))
        return dict(self.values)

    def save(self, values: dict[str, object]) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            text = json.dumps(values, ensure_ascii=False, indent=2)
            temp = self.path.with_suffix(".tmp")
            temp.write_text(text, encoding="utf-8")
            temp.replace(self.path)
        except Exception:
            pass
