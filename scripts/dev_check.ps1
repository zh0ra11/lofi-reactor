$ErrorActionPreference = "Stop"
$project = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $project
$py = "$project\.venv-win\Scripts\python.exe"

& $py -m py_compile main.py lofi\__init__.py lofi\theory.py lofi\synth.py lofi\engine.py lofi\settings.py lofi\ui.py lofi\win_exit.py
if ($LASTEXITCODE -ne 0) { throw "py_compile failed: $LASTEXITCODE" }

& $py -c "import PySide6, numpy, sounddevice; print('PySide6', PySide6.__version__); print('numpy', numpy.__version__); print('sounddevice', sounddevice.__version__)"
if ($LASTEXITCODE -ne 0) { throw "import check failed: $LASTEXITCODE" }

$tmp = Join-Path $env:TEMP "lofi_reactor_dev_check"
New-Item -ItemType Directory -Force -Path $tmp | Out-Null
$wav = Join-Path $tmp "lofi_test.wav"
Remove-Item -LiteralPath $wav, ($wav + ".json") -ErrorAction SilentlyContinue
& $py main.py --render-test $wav --seed 12345
if ($LASTEXITCODE -ne 0) { throw "render test failed: $LASTEXITCODE" }

& $py main.py --list-audio
if ($LASTEXITCODE -ne 0) { throw "audio list failed: $LASTEXITCODE" }

Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
exit 0
