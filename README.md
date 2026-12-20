# Lofi Reactor

**English** | [Русский](README.ru.md)

Lightweight generative lo-fi music player for Windows: a single portable EXE
with a native Qt interface and NumPy synthesis. No browser, no WebView, no
Python installation, no external audio files or services.

![Lofi Reactor](docs/screenshots/lofi-reactor.png)

**Download:** [GitHub Releases](https://github.com/zh0ra11/lofi-reactor/releases/latest) — `LofiReactor.exe` (59.4 MB, Windows 10/11 x64)  
**Version:** 1.4.0 — new **Soul** style (reed keys, plucked guitar, tambourine),
reliable Qt shutdown on Windows, crossfade and settings fixes.  
**SHA-256 (v1.4.0):** `820363CF18CD2F105D66A2727409C2E7C635279C7E4E7E9DB9C0A2C42272CC70`  
**Desktop shortcut:** `scripts\create_shortcut.ps1` creates a “Lofi Reactor” shortcut.

## What it is

Lofi Reactor generates endless lo-fi: warm chords, bass, dusty drums, vinyl
noise and light reverb. Every track is an 8-bar loop rendered into memory in
about 2–2.5 seconds and played back without delay. A new track enters with a
smooth crossfade, so the music never stops.

Under the hood are a native Qt interface and NumPy synthesis. No WebView,
Chrome, HTML or external audio service. In MICRO mode the heavy FULL interface
is not created at all: it is built the first time you switch to FULL.

## Window modes

MICRO is the default and contains only transport and volume. The two other
modes:

![Lofi Reactor micro](docs/screenshots/lofi-reactor-micro.png)

![Lofi Reactor mini](docs/screenshots/lofi-reactor-mini.png)

- **MICRO** — 460×120 window (444×81 client area): only play/pause, stop, new
  track, style, AUTO, volume and switches to MINI/FULL. No track title and no
  graphics. The window can be resized from the edge; the size is remembered.
- **MINI** — 690×154 window: the same controls plus track title, status, BPM
  and AUTO countdown. No animation, spectrum or vinyl: while music plays only
  the audio callback and the once-per-second AUTO countdown remain (if AUTO is
  enabled).
- **FULL** — full visualizer, pattern grid and all settings. The
  **ANIM: ON/OFF** button (or `A`) disables aurora, spectrum and step-grid
  animation while keeping the music; the state is persisted. This also happens
  automatically when the window is minimized.
- PowerToys FancyZones may remember a zone for the EXE and resize a new window.
  MICRO restores the saved size on startup within fractions of a second; music
  is not interrupted.
- When music is stopped or paused, animation timers are off and the audio
  stream is closed. Idle CPU is zero.
- AUTO EVOLVE counts down only while music is playing; the timer freezes on
  pause and after STOP.

## Controls

| Element | What it does |
|---|---|
| **PLAY / PAUSE** | Start and pause while keeping the position. `Space`. |
| **STOP** | Full stop: closes the audio stream, stops timers and animation, rewinds the loop to the start. `S`. |
| **NEW TRACK** | New random track. `N`. |
| **MICRO / MINI / FULL** | Three window modes: 460×120 transport and volume only, a compact panel with the track title, or the full interface. `M` cycles through them. |
| **ANIMATION** | `ANIM: ON/OFF` button in FULL: turns off aurora, vinyl, spectrum and step-grid animation while music keeps playing. `A`. |
| **TEMPO** | 50–110 BPM. |
| **SWING** | 0–60% — shifts off-beat notes. |
| **RANDOMNESS** | 0–100% — amount of variation, ghost notes, fills and melody. |
| **TAPE SPEED** | 0.85–1.15× — tape-style speed and pitch of the whole loop. |
| **VOLUME** | Master volume. |
| **MUSIC STYLE** | Standard / Jazz / Rainy / Neon / Soul — different scales, progressions, drums, instruments and processing. |
| **AUTO EVOLVE** | Automatically generate a new track while playing. |
| **NEW TRACK EVERY** | Auto-change interval: 1–30 minutes. The timer runs only while music is playing. |

Hotkeys: `Space` — play/pause, `S` — stop, `N` — new track, `M` — micro → mini
→ full, `A` — animation on/off, `Esc` — quit.

Settings are stored next to the EXE (`LofiReactor.settings.json`); if the
folder is read-only, in `%APPDATA%\LofiReactor\settings.json`. The app
remembers the last mode, style, volume, MICRO size and animation state; the
first launch opens MICRO.

## Performance and memory

Measured on Windows 11 with a Ryzen 7 8845H:

- Idle: 0.00 s CPU over 10 s.
- MICRO/MINI while playing: about 0.2 s CPU over 10 s.
- FULL with animation: about 4.4–4.8 s CPU over 10 s (roughly half of one
  core). FULL is intentionally a heavy visual mode; MICRO is the music-only
  mode.
- FULL with animation off or minimized: about 0.2 s CPU over 10 s.

Memory of the 1.4.0 EXE:

| Mode | Private working set | Commit / private bytes | Working set |
|---|---:|---:|---:|
| MICRO, idle | **69 MB** | **75 MB** | 160 MB |
| MICRO, playing | **70 MB** | **78 MB** | 165 MB |
| FULL, playing | **80 MB** | **87 MB** | 177 MB |
| Peak while rendering a track | ~166 MB | ~187 MB | — |

- Task Manager’s “Memory” column is closest to private working set, i.e.
  **69–80 MB**. Commit is memory that is reserved but not necessarily used.
- Before 1.3.0 commit was ~560 MB and the render peak was ~331 MB private WS.
  The commit cost came from the OpenBLAS pool on 24 threads. Synthesis uses
  FFT and elementwise NumPy operations but no BLAS, so
  `OPENBLAS_NUM_THREADS=1` and `OMP_NUM_THREADS=1` are set before NumPy is
  imported. Render speed stayed the same: 2.28–2.39 s vs 2.34–2.39 s.
- The render peak was reduced with float32 buses, in-place accumulation and
  block overlap-add reverb convolution. The sound did not change: comparing
  v1.2.0 and v1.3.0 WAVs across all four styles gave a maximum difference of
  `3.05e-5` (exactly 1 LSB of 16-bit PCM), RMS difference `4–6e-7`, correlation
  `1.000000000`. Synthesis of the existing styles did not change in 1.4.0:
  Standard/Jazz/Rainy/Neon are byte-identical to 1.3.0.
- FULL is built lazily: MICRO only creates the compact panels, so startup does
  not allocate the aurora, vinyl, pattern grid or settings panel.

## Sound

- 44.1 kHz stereo, 8 bars per track.
- Styles:
  - **Standard** — warm dusty boom-bap, Dorian/Aeolian/Major/Mixolydian.
  - **Jazz** — seventh chords and extensions, walking bass, brushed drums.
  - **Rainy** — slow pad waves, soft drums, rain and boosted hiss.
  - **Neon** — bright synth arpeggios, four-on-the-floor kick, bell melody.
  - **Soul** — dusty boom-bap with tambourine, Wurlitzer-like reed keys,
    plucked guitar arpeggios and more syncopated bass; 9th chords.
- Warm Rhodes-like synthesis, pad, bass, kick/snare/hats/perc. Soul adds
  `_reed_keys_voice`, `_pluck_voice` and `_tamb_voice`; Standard/Jazz/Rainy/Neon
  are byte-identical to 1.3.0.
- Vinyl hiss and crackle, tape saturation, low-pass, reverb, dotted echo.
- Randomness affects the pattern, melody, fills, density and human feel of
  timing; the seed fixes the track, so changing tempo or style re-renders the
  same composition in a new form.
- Smooth 2.2 s crossfade between tracks, no clicks at the loop seam.

## Portability

`LofiReactor.exe` is a self-contained one-file build. The target machine does
not need Python, PySide6, NumPy or PortAudio — only Windows 10/11 x64 and a
standard audio output device.

Put the file in any folder and run it from there. Settings are written next to
the EXE; moving the folder moves them with the app.

## Build from source

Requirements: Windows x64, Python 3.15 x64 (tested with 3.15.2), PowerShell.

```powershell
cd C:\path\to\lofi-reactor
python -m venv .venv-win
.venv-win\Scripts\python.exe -m pip install -r requirements.txt -r requirements-build.txt
.venv-win\Scripts\python.exe tools\make_icon.py
.venv-win\Scripts\python.exe -m unittest discover -s tests -v
scripts\build.ps1
scripts\create_shortcut.ps1
```

The build script uses `LofiReactor.spec`, writes the result to `dist\` and
prints the size and SHA-256.

## Checks

From the project root, with the project venv Python (`python` below means
`.venv-win\Scripts\python.exe`):

- 26 unit tests (`tests/`): theory and all 5 styles, determinism, audio shape
  and level, stereo, loop seam, engine interpolation, pause/stop, jump-free
  crossfade queue, settings (fallback and sanitizing) and version.
- `python main.py --render-test out.wav [--style Soul]` — renders a WAV and a
  JSON report (the report includes `version`).
- `python main.py --audio-test` — opens a real output stream (silent test).
- `python main.py --transport-test` — real play/pause/stop: pause keeps the
  position, stop closes the stream and rewinds the loop.
- `python main.py --smoke-test [--mode micro|mini|full]` — opens the window for
  8 seconds.
- `python tools/ui_probe.py` — headless probe: lazy FULL (starts in MICRO
  without the heavy interface, builds it on switch), render, tempo/randomness/
  style (including Soul and all 5 picker buttons), new track, auto evolve,
  micro/mini/full, MICRO size persistence, animation on/off, pause/stop.
- `python tools/analyze.py out.wav` — WAV analysis: peak/RMS, DC, seam jump,
  clipping and spectral balance.
- GUI is covered by micro, mini and full screenshots. The EXE build is verified
  by running: it renders WAVs (Jazz and Soul, exit 0), opens an audio stream
  (exit 0), takes screenshots of all three modes and exits with no leftover
  processes. Shutdown goes through `hard_exit` (`TerminateProcess`), which keeps
  exit codes on Qt 6.12. Settings persistence was checked with a custom
  settings file (MICRO 407×98, `animations=false`, `volume=50`).
- Standard/Jazz/Rainy/Neon in 1.4.0 are byte-identical to 1.3.0; Soul was
  tested with 30 renders across seed/BPM/randomness without errors (peak 0.86,
  RMS 0.123 vs 0.128 for Standard). A separate listening evaluation of every
  style has not been performed; objective comparison is in the “Performance and
  memory” section.

## Limitations

- The EXE is unsigned. Kaspersky/Defender sometimes flag PyInstaller builds as
  suspicious — this is a false positive, not an infection. Add the folder to
  exclusions if needed.
- The system default audio output device is used; there is no ASIO/WASAPI
  device selection in this version.
- The sound is synthesized mathematically; it is not a sampler or a streaming
  service.
- Windows x64 build only.

## Project layout

```
main.py                 entry point, CLI and WAV render
lofi/theory.py          scales, chords, patterns, seed
lofi/synth.py           offline synthesis and FX
lofi/engine.py          PortAudio stream and crossfade
lofi/ui.py              Qt interface and custom drawing
lofi/settings.py        portable settings
lofi/win_exit.py        TerminateProcess exit for the Qt app on Windows
assets/icon.ico         application icon
scripts/build.ps1       one-file EXE build
scripts/create_shortcut.ps1  desktop shortcut
tests/                  unit tests
tools/                  icon generator, UI probe, WAV analysis
```

## License

MIT — see [LICENSE](LICENSE).
