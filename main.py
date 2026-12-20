"""Lofi Reactor - portable generative lo-fi machine.

Build a single file with PyInstaller (see scripts/build.ps1).  The resulting
EXE is self-contained: Qt UI, NumPy synth engine and the PortAudio backend are
inside.  No browser, no Python installation, no external assets.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import random
import sys
import tempfile
import time

from lofi import __version__
from lofi.synth import render_track
from lofi.theory import STYLE_NAMES, make_spec
from lofi.win_exit import hard_exit, suppress_windows_error_dialogs


def _log_path() -> Path:
    return Path(tempfile.gettempdir()) / "LofiReactor.log"


def out(message: str) -> None:
    """print() without crashing in a --windowed PyInstaller build."""
    try:
        if sys.stdout is not None:
            print(message, flush=True)
    except Exception:
        pass
    try:
        with _log_path().open("a", encoding="utf-8") as handle:
            handle.write(message + "\n")
    except Exception:
        pass


def resource_path(relative: str) -> str:
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    else:
        base = Path(__file__).resolve().parent
    return str(base / relative)


def write_wav(path: Path, audio, sample_rate: int) -> None:
    import wave

    import numpy as np

    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(audio, -1.0, 1.0)
    pcm = (pcm * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(pcm.tobytes())


def render_test(args: argparse.Namespace) -> int:
    seed = args.seed if args.seed is not None else random.SystemRandom().randint(1, 0xFFFFFFFF)
    started = time.perf_counter()
    spec = make_spec(
        seed=seed,
        bpm=args.bpm,
        swing=args.swing,
        randomness=args.randomness,
        style=args.style,
    )
    track = render_track(spec)
    path = Path(args.render_test).resolve()
    write_wav(path, track.audio, track.sample_rate)
    elapsed = time.perf_counter() - started

    import numpy as np

    mono = track.audio.mean(axis=1)
    report = {
        "version": __version__,
        "path": str(path),
        "title": spec.title,
        "style": spec.style,
        "key": spec.key_label,
        "bpm": spec.bpm,
        "seed": spec.seed_hex,
        "loop_seconds": round(track.duration, 3),
        "render_seconds": round(elapsed, 3),
        "engine_render_seconds": round(track.render_seconds, 3),
        "frames": int(track.loop_frames),
        "peak": round(float(np.max(np.abs(track.audio))), 5),
        "rms": round(float(np.sqrt(np.mean(mono ** 2))), 5),
        "chords": spec.chord_names,
        "bytes": path.stat().st_size,
    }
    report_path = path.with_suffix(path.suffix + ".json")
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    out(json.dumps(report, indent=2, ensure_ascii=False))
    out(f"report: {report_path}")
    return 0


def audio_test(args: argparse.Namespace) -> int:
    try:
        import numpy as np
        import sounddevice as sd
    except Exception as exc:
        out(f"audio backend error: {exc}")
        return 2

    lines = [f"sounddevice {sd.__version__}", f"default: {sd.default.device}"]
    try:
        devices = sd.query_devices()
        for index, device in enumerate(devices):
            out_name = device.get("name", "?")
            out_channels = device.get("max_output_channels", 0)
            lines.append(f"{index:2d}  out={out_channels}  {out_name}")
    except Exception as exc:
        lines.append(f"query error: {exc}")
    for line in lines:
        out(line)

    if args.list_audio:
        return 0

    called = {"frames": 0}

    def callback(outdata, frames, time_info, status):  # noqa: ANN001
        outdata.fill(0.0)
        called["frames"] += frames

    try:
        with sd.OutputStream(
            samplerate=44100,
            channels=2,
            dtype="float32",
            blocksize=1024,
            latency="high",
            callback=callback,
        ):
            sd.sleep(700)
    except Exception as exc:
        out(f"stream error: {exc}")
        return 3
    out(f"stream ok, callback frames: {called['frames']}")
    return 0


def transport_test(args: argparse.Namespace) -> int:
    """Open the real audio stream, verify pause keeps position, stop rewinds."""
    from lofi.engine import LofiEngine

    spec = make_spec(seed=4242, bpm=84, bars=1)
    track = render_track(spec)
    engine = LofiEngine()
    engine.set_track(track)
    try:
        engine.play()
    except Exception as exc:
        out(f"transport error: {exc}")
        return 3
    time.sleep(0.6)
    if not engine.stream_open or not engine.playing:
        out("transport error: stream did not open")
        engine.close()
        return 4
    during = engine.position_seconds()
    engine.pause()
    if engine.stream_open or engine.playing:
        out("transport error: pause left the stream open")
        engine.close()
        return 5
    kept = engine.position_seconds()
    if abs(kept - during) > 0.2:
        out(f"transport error: pause moved position {during:.3f} -> {kept:.3f}")
        engine.close()
        return 6
    engine.play()
    time.sleep(0.4)
    engine.stop()
    if engine.stream_open or engine.playing or engine.position_seconds() > 0.05:
        out("transport error: stop did not close/rewind")
        engine.close()
        return 7
    engine.close()
    out(
        f"transport ok: stream opens, pause keeps {kept:.2f}s, stop rewinds"
    )
    return 0


def gui(args: argparse.Namespace) -> int:
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LofiReactor")
        except Exception:
            pass

    from lofi.ui import run_window

    icon = resource_path("assets/icon.ico")
    return run_window(
        autoplay=args.autoplay,
        mute=args.mute,
        no_audio=args.no_audio or args.smoke_test,
        smoke=args.smoke_test,
        screenshot=args.screenshot,
        icon_path=icon if Path(icon).exists() else None,
        mode=args.mode,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Lofi Reactor - generative lo-fi music machine"
    )
    parser.add_argument("--render-test", metavar="WAV",
                        help="render one loop to WAV and exit")
    parser.add_argument("--seed", type=int, default=None,
                        help="seed for --render-test")
    parser.add_argument("--bpm", type=float, default=74.0,
                        help="tempo for --render-test")
    parser.add_argument("--swing", type=float, default=0.18,
                        help="swing 0..0.6 for --render-test")
    parser.add_argument("--randomness", type=float, default=0.55,
                        help="randomness 0..1 for --render-test")
    parser.add_argument("--style", choices=STYLE_NAMES, default="Standard",
                        help="music style for --render-test")
    parser.add_argument("--mode", choices=("micro", "mini", "full"), default=None,
                        help="start in micro, mini or full mode (default: last used)")
    parser.add_argument("--audio-test", action="store_true",
                        help="open the default audio output for a short silent test")
    parser.add_argument("--transport-test", action="store_true",
                        help="verify real play/pause/stop stream behaviour")
    parser.add_argument("--list-audio", action="store_true",
                        help="list audio devices and exit")
    parser.add_argument("--smoke-test", action="store_true",
                        help="open the UI for 8 seconds and exit")
    parser.add_argument("--screenshot", metavar="PNG", default=None,
                        help="save a window grab after a few seconds and exit")
    parser.add_argument("--autoplay", action="store_true",
                        help="start playback after the first track is rendered")
    parser.add_argument("--mute", action="store_true",
                        help="keep the audio output silent (developer option)")
    parser.add_argument("--no-audio", action="store_true",
                        help="do not open an audio device")
    return parser


def _fatal(exc: Exception, *, show_dialog: bool) -> int:
    import traceback

    text = traceback.format_exc()
    out(text)
    if show_dialog and sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                0,
                f"Lofi Reactor could not start.\n\n{exc}\n\nLog: {_log_path()}",
                "Lofi Reactor",
                0x10,
            )
        except Exception:
            pass
    return 1


def main(argv: list[str] | None = None) -> int:
    suppress_windows_error_dialogs()
    args = build_parser().parse_args(argv)
    cli = bool(args.render_test or args.audio_test or args.list_audio or args.transport_test)
    try:
        if args.render_test:
            return render_test(args)
        if args.audio_test or args.list_audio:
            return audio_test(args)
        if args.transport_test:
            return transport_test(args)
        return gui(args)
    except Exception as exc:
        return _fatal(exc, show_dialog=not cli)


if __name__ == "__main__":
    hard_exit(main())
