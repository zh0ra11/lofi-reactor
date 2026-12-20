"""Headless UI probe: render, change parameters, generate, auto-evolve, stop."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

from lofi.theory import STYLE_NAMES  # noqa: E402
from lofi.ui import MainWindow, STYLE_HINTS  # noqa: E402
from lofi.win_exit import hard_exit, suppress_windows_error_dialogs  # noqa: E402


def wait(app: QApplication, seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)


def main() -> int:
    suppress_windows_error_dialogs()
    if set(STYLE_HINTS) != set(STYLE_NAMES):
        print("FAIL: STYLE_HINTS out of sync with STYLE_NAMES")
        return 1
    app = QApplication.instance() or QApplication([])
    window = MainWindow(no_audio=True, smoke=True, mode="micro")
    window._settings.path = None   # never write settings during a probe
    window.show()
    wait(app, 6.0)
    track = window.engine.track
    if track is None:
        print("FAIL: no track after startup")
        return 1
    print("startup :", track.spec.title, track.spec.bpm, track.spec.style)

    if window._full_ready:
        print("FAIL: full deck was built while starting in micro")
        return 1
    if window._mode != "micro" or not window.micro.isVisible():
        print("FAIL: micro mode not applied")
        return 1
    window._on_mini_volume(64)
    print("lazy    : micro starts without the full deck")

    window._apply_mode("full")
    wait(app, 0.8)
    if not window._full_ready or not window.stage.isVisible():
        print("FAIL: full deck was not built on demand")
        return 1
    if abs(window.volume_slider.value() - 64) > 0.5:
        print("FAIL: micro volume not carried into the full deck")
        return 1
    print("lazy    : full deck built on demand; volume carried over")

    if window._mode != "full":
        print("FAIL: full mode not applied")
        return 1
    window._apply_mode("mini")
    if window._mode != "mini" or not window.mini.isVisible():
        print("FAIL: mini mode not applied")
        return 1
    window._apply_mode("micro")
    if window._mode != "micro" or not window.micro.isVisible():
        print("FAIL: micro mode not applied")
        return 1
    window.resize(520, 110)
    wait(app, 0.3)
    window._apply_mode("full")
    window._apply_mode("micro")
    wait(app, 0.3)
    if window.size().width() != 520 or window.size().height() != 110:
        print("FAIL: micro size not preserved", window.size())
        return 1
    window._apply_mode("full")
    if window._mode != "full" or not window.stage.isVisible():
        print("FAIL: full mode not restored")
        return 1
    print("mode    : micro/mini/full OK")

    window.engine._playing = True
    window._update_timers()
    if not window._ui_timer.isActive():
        print("FAIL: full animation timer should run while playing")
        return 1
    window._toggle_animations()
    if window._ui_timer.isActive() or window.stage._timer.isActive():
        print("FAIL: animation timers still run when animations are disabled")
        return 1
    window._toggle_animations()
    if not window._ui_timer.isActive():
        print("FAIL: animation timer did not resume")
        return 1
    window.engine._playing = False
    window._update_timers()
    print("anim    : on/off OK")

    window.tempo_slider.setValue(92)
    wait(app, 6.0)
    track = window.engine.track
    if track is None or track.spec.bpm != 92:
        print("FAIL: tempo regeneration", None if track is None else track.spec.bpm)
        return 1
    print("tempo   :", track.spec.title, track.spec.bpm)

    window.randomness_slider.setValue(90)
    wait(app, 6.0)
    track = window.engine.track
    if track is None or abs(track.spec.randomness - 0.9) > 1e-6:
        print("FAIL: randomness regeneration")
        return 1
    print("random  :", track.spec.randomness)

    window._set_style("Jazz")
    wait(app, 6.0)
    track = window.engine.track
    if track is None or track.spec.style != "Jazz":
        print("FAIL: style regeneration", None if track is None else track.spec.style)
        return 1
    if window.mini.style_button.text() != "JAZZ":
        print("FAIL: mini style not synced")
        return 1
    print("style   :", track.spec.style, track.spec.key_label)

    window._set_style("Soul")
    wait(app, 6.0)
    track = window.engine.track
    if track is None or track.spec.style != "Soul":
        print("FAIL: Soul style regeneration", None if track is None else track.spec.style)
        return 1
    if window.mini.style_button.text() != "SOUL" or window.micro.style_button.text() != "SOUL":
        print("FAIL: Soul style not synced to compact decks")
        return 1
    if window.style_picker.style() != "Soul" or window.style_state.text() != "SOUL":
        print("FAIL: full style picker not synced for Soul")
        return 1
    if list(window.style_picker._buttons) != list(STYLE_NAMES):
        print("FAIL: style picker buttons do not match STYLE_NAMES")
        return 1
    print("soul    :", track.spec.style, track.spec.key_label, track.spec.title)

    old_seed = track.spec.seed
    window._new_track()
    wait(app, 6.0)
    track = window.engine.track
    if track is None or track.spec.seed == old_seed:
        print("FAIL: new track did not change seed")
        return 1
    print("new     :", track.spec.title, track.spec.seed_hex)

    old_seed = track.spec.seed
    window.engine._playing = True
    window._set_auto(True)
    window.interval_slider.setValue(1)
    window._auto_remaining = 1
    window._auto_tick()
    wait(app, 6.0)
    window.engine._playing = False
    track = window.engine.track
    if track is None or track.spec.seed == old_seed:
        print("FAIL: auto evolve did not change seed")
        return 1
    print("auto    :", track.spec.title, track.spec.seed_hex)

    window.engine._pos = 1234.0
    window._pause_playback()
    if window.engine.position_seconds() <= 0.0:
        print("FAIL: pause should keep the position")
        return 1
    window._stop_playback()
    if abs(window.engine.position_fraction()) > 1e-9:
        print("FAIL: stop should rewind the loop")
        return 1
    print("stop    : pause keeps position, stop rewinds OK")

    window.close()
    wait(app, 0.2)
    print("UI PROBE OK")
    return 0


if __name__ == "__main__":
    hard_exit(main())
