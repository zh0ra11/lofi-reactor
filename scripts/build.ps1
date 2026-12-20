$ErrorActionPreference = "Stop"
$project = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $project
$py = "$project\.venv-win\Scripts\python.exe"
$spec = "$project\LofiReactor.spec"

Write-Host "Building LofiReactor.exe ..."
& $py -m PyInstaller --noconfirm --clean --distpath "$project\dist" --workpath "$project\build" $spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed: $LASTEXITCODE" }

$exe = "$project\dist\LofiReactor.exe"
if (-not (Test-Path -LiteralPath $exe)) { throw "EXE not produced" }
$item = Get-Item -LiteralPath $exe
$hash = Get-FileHash -LiteralPath $exe -Algorithm SHA256
"EXE       : $exe"
"SIZE      : " + [math]::Round($item.Length / 1MB, 1) + " MB"
"SHA256    : " + $hash.Hash
exit 0
