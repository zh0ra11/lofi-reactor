param(
    [string]$OutFile = "docs\screenshots\app.png",
    [int]$WaitSeconds = 7
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing

$project = Split-Path -Parent $PSScriptRoot
$pythonw = "$project\.venv-win\Scripts\pythonw.exe"
$outPath = Join-Path $project $OutFile
$outDir = Split-Path -Parent $outPath
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
using System.Collections.Generic;
public class Win32Shot {
    [StructLayout(LayoutKind.Sequential)]
    public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
    public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc cb, IntPtr lParam);
    [DllImport("user32.dll")] public static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
    public static IntPtr FindByTitle(string title) {
        IntPtr found = IntPtr.Zero;
        EnumWindows((h,l) => {
            if (!IsWindowVisible(h)) return true;
            var sb = new StringBuilder(512);
            GetWindowText(h, sb, 512);
            if (sb.ToString() == title) { found = h; return false; }
            return true;
        }, IntPtr.Zero);
        return found;
    }
    public static long PidOf(IntPtr hWnd) {
        uint pid; GetWindowThreadProcessId(hWnd, out pid); return (long)pid;
    }
}
"@

$proc = Start-Process -FilePath $pythonw `
    -ArgumentList @("main.py", "--autoplay", "--mute") `
    -WorkingDirectory $project -PassThru
try {
    $handle = [IntPtr]::Zero
    for ($i = 0; $i -lt 50; $i++) {
        Start-Sleep -Milliseconds 400
        $handle = [Win32Shot]::FindByTitle("Lofi Reactor")
        if ($handle -ne [IntPtr]::Zero) { break }
        if ($proc.HasExited) { throw "Process exited early with code $($proc.ExitCode)" }
    }
    if ($handle -eq [IntPtr]::Zero) { throw "Lofi Reactor window did not appear" }

    [Win32Shot]::ShowWindow($handle, 9) | Out-Null
    [Win32Shot]::SetForegroundWindow($handle) | Out-Null
    Start-Sleep -Seconds $WaitSeconds

    $rect = New-Object Win32Shot+RECT
    if (-not [Win32Shot]::GetWindowRect($handle, [ref]$rect)) { throw "GetWindowRect failed" }
    $width = $rect.Right - $rect.Left
    $height = $rect.Bottom - $rect.Top
    if ($width -le 0 -or $height -le 0) { throw "Bad window rect $width x $height" }

    $bmp = New-Object System.Drawing.Bitmap($width, $height)
    $graphics = [System.Drawing.Graphics]::FromImage($bmp)
    try {
        $graphics.CopyFromScreen($rect.Left, $rect.Top, 0, 0, $bmp.Size)
    } finally {
        $graphics.Dispose()
    }
    $bmp.Save($outPath, [System.Drawing.Imaging.ImageFormat]::Png)
    $bmp.Dispose()
    "screenshot: $outPath ($width x $height)"
} finally {
    Get-CimInstance Win32_Process |
        Where-Object { $_.Name -match "python" -and $_.CommandLine -match "LofiReactor.*main\.py" } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    if (-not $proc.HasExited) {
        Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
    }
}
