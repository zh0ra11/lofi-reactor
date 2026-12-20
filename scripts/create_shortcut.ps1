param(
    [string]$ShortcutName = "Lofi Reactor.lnk"
)

$ErrorActionPreference = "Stop"
$project = Split-Path -Parent $PSScriptRoot
$exe = "$project\dist\LofiReactor.exe"
if (-not (Test-Path -LiteralPath $exe)) {
    throw "EXE not found: $exe. Run scripts\build.ps1 first."
}

$desktop = [Environment]::GetFolderPath("Desktop")
if (-not (Test-Path -LiteralPath $desktop)) {
    throw "Desktop folder not found: $desktop"
}
$linkPath = Join-Path $desktop $ShortcutName

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($linkPath)
$shortcut.TargetPath = $exe
$shortcut.WorkingDirectory = $project
$shortcut.IconLocation = "$exe,0"
$shortcut.Description = "Lofi Reactor - generative lo-fi music machine"
$shortcut.WindowStyle = 1
$shortcut.Save()

if (-not (Test-Path -LiteralPath $linkPath)) {
    throw "Shortcut was not created: $linkPath"
}
$check = $shell.CreateShortcut($linkPath)
"SHORTCUT  : $linkPath"
"TARGET    : " + $check.TargetPath
"ICON      : " + $check.IconLocation
exit 0
