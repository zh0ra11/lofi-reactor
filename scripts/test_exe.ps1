$ErrorActionPreference = "Stop"
$project = Split-Path -Parent $PSScriptRoot
$tempRoot = Join-Path $env:TEMP "lofi_reactor_exe_test"
$testDir = Join-Path $tempRoot "app"
$exe = "$testDir\LofiReactor.exe"
$settings = "$testDir\LofiReactor.settings.json"
$out = Join-Path $tempRoot "render.wav"
$outSoul = Join-Path $tempRoot "render_soul.wav"
foreach ($file in $out, ($out + ".json"), $outSoul, ($outSoul + ".json")) {
    Remove-Item -LiteralPath $file -ErrorAction SilentlyContinue
}

New-Item -ItemType Directory -Force -Path $testDir | Out-Null
Copy-Item -LiteralPath "$project\dist\LofiReactor.exe" -Destination $exe -Force
Remove-Item -LiteralPath $settings -ErrorAction SilentlyContinue

$proc = Start-Process -FilePath $exe -ArgumentList @("--render-test", $out, "--seed", "777", "--bpm", "84", "--style", "Jazz") -Wait -PassThru -WindowStyle Hidden
"render exit=" + $proc.ExitCode
if ($proc.ExitCode -ne 0) { throw "EXE render failed" }
if (-not (Test-Path -LiteralPath $out)) { throw "WAV not created by EXE" }
if (-not (Test-Path -LiteralPath ($out + ".json"))) { throw "JSON not created by EXE" }
Get-Content -LiteralPath ($out + ".json")

$proc = Start-Process -FilePath $exe -ArgumentList @("--render-test", $outSoul, "--seed", "777", "--bpm", "84", "--style", "Soul") -Wait -PassThru -WindowStyle Hidden
"soul render exit=" + $proc.ExitCode
if ($proc.ExitCode -ne 0) { throw "EXE Soul render failed" }
if (-not (Test-Path -LiteralPath $outSoul)) { throw "Soul WAV not created by EXE" }
if (-not (Test-Path -LiteralPath ($outSoul + ".json"))) { throw "Soul JSON not created by EXE" }
$soulReport = Get-Content -LiteralPath ($outSoul + ".json") -Raw | ConvertFrom-Json
if ($soulReport.style -ne "Soul") { throw "Soul report has wrong style" }

$proc = Start-Process -FilePath $exe -ArgumentList @("--audio-test") -Wait -PassThru -WindowStyle Hidden
"audio exit=" + $proc.ExitCode
if ($proc.ExitCode -ne 0) { throw "EXE audio test failed" }

$proc = Start-Process -FilePath $exe -ArgumentList @("--transport-test") -Wait -PassThru -WindowStyle Hidden
"transport exit=" + $proc.ExitCode
if ($proc.ExitCode -ne 0) { throw "EXE transport test failed" }

$full = Join-Path $tempRoot "full.png"
$mini = Join-Path $tempRoot "mini.png"
$micro = Join-Path $tempRoot "micro.png"
Remove-Item -LiteralPath $settings -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $full -ErrorAction SilentlyContinue
$proc = Start-Process -FilePath $exe -ArgumentList @("--autoplay", "--mute", "--mode", "full", "--screenshot", $full) -Wait -PassThru -WindowStyle Hidden
"full screenshot exit=" + $proc.ExitCode
if ($proc.ExitCode -ne 0) { throw "EXE full screenshot run failed" }
if (-not (Test-Path -LiteralPath $full)) { throw "EXE full screenshot not created" }

Remove-Item -LiteralPath $settings -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $mini -ErrorAction SilentlyContinue
$proc = Start-Process -FilePath $exe -ArgumentList @("--autoplay", "--mute", "--mode", "mini", "--screenshot", $mini) -Wait -PassThru -WindowStyle Hidden
"mini screenshot exit=" + $proc.ExitCode
if ($proc.ExitCode -ne 0) { throw "EXE mini screenshot run failed" }
if (-not (Test-Path -LiteralPath $mini)) { throw "EXE mini screenshot not created" }

Remove-Item -LiteralPath $settings -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $micro -ErrorAction SilentlyContinue
$proc = Start-Process -FilePath $exe -ArgumentList @("--autoplay", "--mute", "--mode", "micro", "--screenshot", $micro) -Wait -PassThru -WindowStyle Hidden
"micro screenshot exit=" + $proc.ExitCode
if ($proc.ExitCode -ne 0) { throw "EXE micro screenshot run failed" }
if (-not (Test-Path -LiteralPath $micro)) { throw "EXE micro screenshot not created" }

Get-Item -LiteralPath $full, $mini, $micro | Select-Object FullName, Length
Remove-Item -LiteralPath $tempRoot -Recurse -Force -ErrorAction SilentlyContinue
exit 0
