"""Safe process exit on Windows for Qt applications.

Qt 6.12 can crash inside ``DllMain(DLL_PROCESS_DETACH)`` while unloading its
DLLs, after all work and output are already done.  Both ``sys.exit()`` and
``os._exit()`` reach that stage (the latter through ``ExitProcess``).
``TerminateProcess(GetCurrentProcess(), code)`` stops the process immediately
and preserves the exit code; data must be saved and streams flushed first.
"""

from __future__ import annotations

import sys

# SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX
_ERROR_MODE = 0x0001 | 0x0002 | 0x8000


def suppress_windows_error_dialogs() -> None:
    """Keep Windows from showing a crash dialog if something fails early."""
    if sys.platform != "win32":
        return
    import ctypes

    ctypes.windll.kernel32.SetErrorMode(_ERROR_MODE)


def hard_exit(code: int = 0) -> None:
    """Exit with ``code`` without Python finalisation or Qt DLL detach."""
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:
        pass

    if sys.platform == "win32":
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        kernel32.TerminateProcess.restype = ctypes.c_int
        kernel32.TerminateProcess(kernel32.GetCurrentProcess(), int(code) & 0xFFFFFFFF)
        return

    raise SystemExit(code)
