"""Clipboard + SendInput paste with clipboard restore (ctypes, no pywin32)."""
from __future__ import annotations

import contextlib
import ctypes
import logging
import threading
import time
from collections.abc import Iterator, Sequence
from ctypes import wintypes
from typing import Literal

log = logging.getLogger(__name__)

INJECT_MARKER = 0x4C46  # "LF": dwExtraInfo on every key event we inject

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
KEYEVENTF_KEYUP = 0x0002
INPUT_KEYBOARD = 1
VK_CONTROL, VK_SHIFT, VK_MENU, VK_LWIN, VK_RWIN, VK_V = 0x11, 0x10, 0x12, 0x5B, 0x5C, 0x56
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x0008
TOKEN_ELEVATION = 20
ERROR_ACCESS_DENIED = 5
HWND_MESSAGE = -3

# Formats whose handles are not HGLOBAL (or must not be copied).
_SKIP_FORMATS = {2, 3, 9, 14, 0x80}  # BITMAP, METAFILEPICT, PALETTE, ENHMETAFILE, OWNERDISPLAY
_SKIP_RANGES = ((0x81, 0x8F), (0x200, 0x3FF))  # DSPxxx, GDIOBJ and PRIVATE ranges

PasteResult = Literal["ok", "blocked", "failed"]
Snapshot = list[tuple[int, bytes]]

ULONG_PTR = ctypes.c_size_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)


def _sig(fn: object, restype: object, *argtypes: object) -> None:
    fn.restype = restype  # type: ignore[attr-defined]
    fn.argtypes = list(argtypes)  # type: ignore[attr-defined]


_sig(user32.OpenClipboard, wintypes.BOOL, wintypes.HWND)
_sig(user32.CloseClipboard, wintypes.BOOL)
_sig(user32.EmptyClipboard, wintypes.BOOL)
_sig(user32.EnumClipboardFormats, wintypes.UINT, wintypes.UINT)
_sig(user32.GetClipboardData, wintypes.HANDLE, wintypes.UINT)
_sig(user32.SetClipboardData, wintypes.HANDLE, wintypes.UINT, wintypes.HANDLE)
_sig(user32.RegisterClipboardFormatW, wintypes.UINT, wintypes.LPCWSTR)
_sig(user32.GetClipboardSequenceNumber, wintypes.DWORD)
_sig(user32.GetAsyncKeyState, ctypes.c_short, ctypes.c_int)
_sig(user32.GetForegroundWindow, wintypes.HWND)
_sig(user32.GetWindowThreadProcessId, wintypes.DWORD, wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
_sig(user32.SendInput, wintypes.UINT, wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
_sig(
    user32.CreateWindowExW, wintypes.HWND,
    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
)
_sig(kernel32.GlobalAlloc, wintypes.HGLOBAL, wintypes.UINT, ctypes.c_size_t)
_sig(kernel32.GlobalLock, wintypes.LPVOID, wintypes.HGLOBAL)
_sig(kernel32.GlobalUnlock, wintypes.BOOL, wintypes.HGLOBAL)
_sig(kernel32.GlobalSize, ctypes.c_size_t, wintypes.HGLOBAL)
_sig(kernel32.GlobalFree, wintypes.HGLOBAL, wintypes.HGLOBAL)
_sig(kernel32.OpenProcess, wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_sig(kernel32.CloseHandle, wintypes.BOOL, wintypes.HANDLE)
_sig(kernel32.GetCurrentProcess, wintypes.HANDLE)
_sig(advapi32.OpenProcessToken, wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE))
_sig(
    advapi32.GetTokenInformation, wintypes.BOOL,
    wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
)


class ClipboardError(OSError):
    pass


_owner_lock = threading.Lock()
_owner: int | None = None
_owner_thread: threading.Thread | None = None

_sig(user32.GetMessageW, wintypes.BOOL, ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT)
_sig(user32.TranslateMessage, wintypes.BOOL, ctypes.POINTER(wintypes.MSG))
_sig(user32.DispatchMessageW, ctypes.c_ssize_t, ctypes.POINTER(wintypes.MSG))


def _owner_loop(ready: threading.Event) -> None:
    """Own the clipboard-owner window and pump its messages for the life of the process.

    EmptyClipboard() from any thread/process sends WM_DESTROYCLIPBOARD synchronously to the
    owner, so the owner's thread must keep dispatching messages.
    """
    global _owner
    hwnd = user32.CreateWindowExW(
        0, "STATIC", "SoftspokenClipboard", 0, 0, 0, 0, 0, HWND_MESSAGE, None, None, None
    )
    if not hwnd:
        log.warning("clipboard owner window not created: %s", ctypes.get_last_error())
    _owner = hwnd or None
    ready.set()
    if not hwnd:
        return
    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


def _owner_window() -> int | None:
    global _owner_thread
    with _owner_lock:
        if _owner_thread is None:
            ready = threading.Event()
            _owner_thread = threading.Thread(
                target=_owner_loop, args=(ready,), name="clipboard-owner", daemon=True
            )
            _owner_thread.start()
            ready.wait(5)
        return _owner


@contextlib.contextmanager
def _clipboard() -> Iterator[None]:
    owner = _owner_window()
    for _ in range(10):
        if user32.OpenClipboard(owner):
            break
        time.sleep(0.02)
    else:
        raise ClipboardError(f"OpenClipboard failed ({ctypes.get_last_error()})")
    try:
        yield
    finally:
        user32.CloseClipboard()


def _skip(fmt: int) -> bool:
    return fmt in _SKIP_FORMATS or any(lo <= fmt <= hi for lo, hi in _SKIP_RANGES)


def _read_hglobal(handle: int) -> bytes | None:
    size = kernel32.GlobalSize(handle)
    if not size:
        return None
    ptr = kernel32.GlobalLock(handle)
    if not ptr:
        return None
    try:
        return ctypes.string_at(ptr, size)
    finally:
        kernel32.GlobalUnlock(handle)


def _put(fmt: int, data: bytes) -> bool:
    """SetClipboardData with a fresh HGLOBAL copy (clipboard must be open)."""
    h = kernel32.GlobalAlloc(GMEM_MOVEABLE, max(len(data), 1))
    if not h:
        return False
    ptr = kernel32.GlobalLock(h)
    if not ptr:
        kernel32.GlobalFree(h)
        return False
    ctypes.memmove(ptr, data, len(data))
    kernel32.GlobalUnlock(h)
    if not user32.SetClipboardData(fmt, h):
        kernel32.GlobalFree(h)
        return False
    return True  # clipboard owns the handle now


def snapshot_clipboard() -> Snapshot:
    """Copy every HGLOBAL-backed clipboard format. Raises ClipboardError if it cannot be opened."""
    snap: Snapshot = []
    with _clipboard():
        fmt = 0
        while True:
            fmt = user32.EnumClipboardFormats(fmt)
            if not fmt:
                break
            if _skip(fmt):
                continue
            h = user32.GetClipboardData(fmt)
            data = _read_hglobal(h) if h else None
            if data is not None:
                snap.append((fmt, data))
    return snap


def restore_clipboard(snapshot: Snapshot) -> None:
    with _clipboard():
        user32.EmptyClipboard()
        for fmt, data in snapshot:
            if not _put(fmt, data):
                log.debug("could not restore clipboard format %d", fmt)


def set_clipboard_text(text: str, exclude_history: bool = True) -> bool:
    try:
        with _clipboard():
            user32.EmptyClipboard()
            ok = _put(CF_UNICODETEXT, text.encode("utf-16-le") + b"\0\0")
            if ok and exclude_history:
                zero = (0).to_bytes(4, "little")
                _put(user32.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing"), zero)
                _put(user32.RegisterClipboardFormatW("CanIncludeInClipboardHistory"), zero)
                _put(user32.RegisterClipboardFormatW("CanUploadToCloudClipboard"), zero)
            return ok
    except ClipboardError:
        log.exception("set_clipboard_text failed")
        return False


def get_clipboard_text() -> str | None:
    try:
        with _clipboard():
            h = user32.GetClipboardData(CF_UNICODETEXT)
            data = _read_hglobal(h) if h else None
    except ClipboardError:
        return None
    if data is None:
        return None
    return data.decode("utf-16-le", errors="replace").split("\0", 1)[0]


def send_key_events(events: Sequence[tuple[int, bool]]) -> bool:
    """Inject (vk, is_up) key events marked with INJECT_MARKER."""
    arr = (INPUT * len(events))()
    for inp, (vk, up) in zip(arr, events):
        inp.type = INPUT_KEYBOARD
        inp.ki.wVk = vk
        inp.ki.dwFlags = KEYEVENTF_KEYUP if up else 0
        inp.ki.dwExtraInfo = INJECT_MARKER
    return user32.SendInput(len(events), arr, ctypes.sizeof(INPUT)) == len(events)


def _is_elevated(process: int) -> bool | None:
    """True/False, or None if the token cannot be queried."""
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(process, TOKEN_QUERY, ctypes.byref(token)):
        return None
    try:
        elev = wintypes.DWORD()
        ret = wintypes.DWORD()
        if not advapi32.GetTokenInformation(
            token, TOKEN_ELEVATION, ctypes.byref(elev), ctypes.sizeof(elev), ctypes.byref(ret)
        ):
            return None
        return bool(elev.value)
    finally:
        kernel32.CloseHandle(token)


def _foreground_blocked() -> bool:
    """True if the foreground process is elevated and we are not (UIPI blocks our input)."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return False
    if _is_elevated(kernel32.GetCurrentProcess()):
        return False
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return False
    proc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not proc:
        return ctypes.get_last_error() == ERROR_ACCESS_DENIED
    try:
        elevated = _is_elevated(proc)
    finally:
        kernel32.CloseHandle(proc)
    # An elevated token that we cannot even open is the usual UIPI case.
    return True if elevated is None else elevated


def _wait_modifiers_up(timeout: float = 1.0) -> None:
    deadline = time.monotonic() + timeout
    keys = (VK_CONTROL, VK_SHIFT, VK_MENU, VK_LWIN, VK_RWIN)
    while time.monotonic() < deadline:
        if not any(user32.GetAsyncKeyState(k) & 0x8000 for k in keys):
            return
        time.sleep(0.01)


def _delayed_restore(snapshot: Snapshot, seq: int, delay: float = 0.45) -> None:
    def run() -> None:
        time.sleep(delay)
        try:
            if user32.GetClipboardSequenceNumber() == seq:
                restore_clipboard(snapshot)
            else:
                log.debug("clipboard changed meanwhile; not restoring")
        except Exception:
            log.exception("clipboard restore failed")

    threading.Thread(target=run, name="clipboard-restore", daemon=False).start()


def paste_text(text: str, restore_clipboard: bool = True) -> PasteResult:
    """Paste text at the cursor via the clipboard. 'blocked': text left on the clipboard."""
    blocked = _foreground_blocked()
    snapshot: Snapshot | None = None
    if restore_clipboard and not blocked:
        try:
            snapshot = snapshot_clipboard()
        except ClipboardError:
            log.warning("clipboard snapshot failed; previous clipboard will not be restored")
    if not set_clipboard_text(text):
        return "failed"
    if blocked:
        return "blocked"
    seq = user32.GetClipboardSequenceNumber()
    _wait_modifiers_up()
    sent = send_key_events(
        [(VK_CONTROL, False), (VK_V, False), (VK_V, True), (VK_CONTROL, True)]
    )
    if snapshot is not None:
        _delayed_restore(snapshot, seq)
    return "ok" if sent else "failed"
