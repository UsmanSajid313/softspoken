"""Small Win32 helpers (ctypes only): DPI, single instance, work area, overlay window styles."""
from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes

log = logging.getLogger(__name__)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
shcore = ctypes.WinDLL("shcore", use_last_error=True)

LONG_PTR = ctypes.c_ssize_t

GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
HWND_TOPMOST = -1

MONITOR_DEFAULTTONEAREST = 2
MONITOR_DEFAULTTOPRIMARY = 1
SPI_GETWORKAREA = 0x0030
ERROR_ALREADY_EXISTS = 183
MB_OK = 0x0
MB_ICONINFORMATION = 0x40

DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWCP_ROUND = 2


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
shcore.SetProcessDpiAwareness.restype = ctypes.c_long
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HANDLE
user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
user32.GetMonitorInfoW.restype = wintypes.BOOL
user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
user32.SystemParametersInfoW.restype = wintypes.BOOL
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = LONG_PTR
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, LONG_PTR]
user32.SetWindowLongPtrW.restype = LONG_PTR
user32.SetWindowPos.argtypes = [
    wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT,
]
user32.SetWindowPos.restype = wintypes.BOOL
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.GetParent.argtypes = [wintypes.HWND]
user32.GetParent.restype = wintypes.HWND
user32.GetDpiForWindow.argtypes = [wintypes.HWND]
user32.GetDpiForWindow.restype = wintypes.UINT
user32.GetDpiForSystem.argtypes = []
user32.GetDpiForSystem.restype = wintypes.UINT
user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
user32.MessageBoxW.restype = ctypes.c_int
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
dwmapi.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long


def set_dpi_awareness() -> None:
    """Per-monitor v2 DPI awareness; must run before any window is created."""
    if user32.SetProcessDpiAwarenessContext(-4):
        return
    try:
        shcore.SetProcessDpiAwareness(2)
    except OSError:
        log.debug("DPI awareness could not be set", exc_info=True)


class SingleInstance:
    """Named mutex held for the process lifetime; a second instance shows a message and exits."""

    NAME = "Local\\Softspoken.SingleInstance"

    def __init__(self) -> None:
        ctypes.set_last_error(0)
        self._handle = kernel32.CreateMutexW(None, False, self.NAME)
        if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
            user32.MessageBoxW(None, "Softspoken is already running.", "Softspoken", MB_OK | MB_ICONINFORMATION)
            sys.exit(0)

    def release(self) -> None:
        if self._handle:
            kernel32.CloseHandle(self._handle)
            self._handle = None


def foreground_work_area() -> tuple[int, int, int, int]:
    """Work area (left, top, right, bottom) of the monitor holding the foreground window."""
    hwnd = user32.GetForegroundWindow()
    flag = MONITOR_DEFAULTTONEAREST if hwnd else MONITOR_DEFAULTTOPRIMARY
    monitor = user32.MonitorFromWindow(hwnd, flag)
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        r = info.rcWork
        return r.left, r.top, r.right, r.bottom
    rect = wintypes.RECT()
    if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
        return rect.left, rect.top, rect.right, rect.bottom
    return 0, 0, 1920, 1040


def dpi_scale(hwnd: int | None = None) -> float:
    """DPI scale factor (1.0 = 96 dpi) of ``hwnd``; None = foreground window; falls back to system DPI."""
    if hwnd is None:
        hwnd = user32.GetForegroundWindow()
    dpi = user32.GetDpiForWindow(hwnd) if hwnd else 0
    if not dpi:
        dpi = user32.GetDpiForSystem() or 96
    return dpi / 96.0


def toplevel_hwnd(winfo_id: int) -> int:
    """Tk's winfo_id() is the inner client window; the real toplevel is its parent."""
    return user32.GetParent(winfo_id) or winfo_id


def apply_overlay_style(hwnd: int, rounded: bool = False) -> None:
    """Make a window click-through, topmost, non-activating and hidden from Alt-Tab / taskbar."""
    add = WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST | WS_EX_TRANSPARENT | WS_EX_LAYERED
    style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    if style & add != add:
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style | add)
    if rounded:
        pref = ctypes.c_int(DWMWCP_ROUND)
        dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(pref), ctypes.sizeof(pref)
        )


def show_topmost_noactivate(hwnd: int) -> None:
    """Show the window above everything without activating it."""
    user32.SetWindowPos(
        hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW
    )


def foreground_window() -> int:
    return user32.GetForegroundWindow() or 0


def restore_foreground(hwnd: int) -> None:
    """Give the foreground back to ``hwnd`` if our own window grabbed it (e.g. at first Tk realization)."""
    if hwnd and user32.GetForegroundWindow() != hwnd:
        user32.SetForegroundWindow(hwnd)
