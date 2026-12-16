"""Global push-to-talk hotkey: pure gesture state machine + WH_KEYBOARD_LL service."""
from __future__ import annotations

import ctypes
import logging
import queue
import threading
import time
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass

from .paste import INJECT_MARKER, send_key_events

log = logging.getLogger(__name__)

VK_ESCAPE = 0x1B
VK_DUMMY = 0xE8  # unassigned; injected to stop the Start menu from opening
_WIN_VKS = frozenset({0x5B, 0x5C})
_MODIFIER_VKS = frozenset({0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C})

_NAMED: dict[str, frozenset[int]] = {
    "ctrl": frozenset({0xA2, 0xA3}), "control": frozenset({0xA2, 0xA3}),
    "lctrl": frozenset({0xA2}), "rctrl": frozenset({0xA3}),
    "shift": frozenset({0xA0, 0xA1}), "lshift": frozenset({0xA0}), "rshift": frozenset({0xA1}),
    "alt": frozenset({0xA4, 0xA5}), "lalt": frozenset({0xA4}), "ralt": frozenset({0xA5}),
    "win": frozenset({0x5B, 0x5C}), "lwin": frozenset({0x5B}), "rwin": frozenset({0x5C}),
    "space": frozenset({0x20}), "tab": frozenset({0x09}), "enter": frozenset({0x0D}),
}


def parse_hotkey(spec: str) -> list[frozenset[int]]:
    """'ctrl+win' -> one set of acceptable virtual keys per token. Raises ValueError."""
    slots: list[frozenset[int]] = []
    for tok in (t.strip().lower() for t in spec.split("+")):
        if tok in _NAMED:
            slots.append(_NAMED[tok])
        elif len(tok) == 1 and tok.isascii() and tok.isalnum():
            slots.append(frozenset({ord(tok.upper())}))
        elif tok[:1] == "f" and tok[1:].isdigit() and 1 <= int(tok[1:]) <= 24:
            slots.append(frozenset({0x6F + int(tok[1:])}))
        else:
            raise ValueError(f"unknown hotkey token {tok!r} in {spec!r}")
    if not slots:
        raise ValueError("empty hotkey")
    return slots


@dataclass(frozen=True)
class GestureResult:
    swallow: bool = False
    actions: tuple[str, ...] = ()  # "start" | "hands_free" | "stop" | "cancel"
    mask_win: bool = False  # inject a dummy key before this Win key-up goes through


_NO_RESULT = GestureResult()
_IDLE, _HOLDING, _HANDS_FREE, _WAIT_CLEAR = range(4)


class Gesture:
    """Time-injectable hotkey gesture recognizer (no Win32)."""

    def __init__(
        self,
        hotkey: str,
        hold_threshold_ms: int,
        is_busy: Callable[[], bool],
        is_down: Callable[[int], bool] | None = None,
    ) -> None:
        self._is_busy = is_busy
        self._is_down = is_down  # used to drop keys whose release we never saw
        self.configure(hotkey, hold_threshold_ms)

    def configure(self, hotkey: str, hold_threshold_ms: int) -> None:
        self._slots = parse_hotkey(hotkey)
        self._keys = frozenset().union(*self._slots)
        self._has_win = bool(self._keys & _WIN_VKS)
        self._threshold = hold_threshold_ms / 1000.0
        self._held: set[int] = set()
        self._swallowed: set[int] = set()
        self._phase = _IDLE
        self._t0 = 0.0
        self._mask_pending = False

    def _chord_down(self) -> bool:
        return all(self._held & s for s in self._slots) and self._held <= self._keys

    def on_key(self, vk: int, down: bool, t: float) -> GestureResult:
        return self._down(vk, t) if down else self._up(vk, t)

    def _fire(self, vk: int, *actions: str) -> GestureResult:
        swallow = vk not in _MODIFIER_VKS
        if swallow:
            self._swallowed.add(vk)
        if self._has_win:
            self._mask_pending = True
        return GestureResult(swallow=swallow, actions=actions)

    def _down(self, vk: int, t: float) -> GestureResult:
        repeat = vk in self._held
        if not repeat and self._is_down is not None:
            self._held = {k for k in self._held if self._is_down(k)}
        self._held.add(vk)

        if vk == VK_ESCAPE:
            if repeat and vk in self._swallowed:
                return GestureResult(swallow=True)
            if self._is_busy() or self._phase in (_HOLDING, _HANDS_FREE):
                self._swallowed.add(vk)
                self._phase = _WAIT_CLEAR if self._held & self._keys else _IDLE
                return GestureResult(swallow=True, actions=("cancel",))
            return _NO_RESULT

        in_chord = vk in self._keys
        swallow = vk in self._swallowed
        if self._phase == _IDLE:
            if in_chord and not repeat and self._chord_down():
                self._phase, self._t0 = _HOLDING, t
                return self._fire(vk, "start")
        elif self._phase == _HOLDING:
            if not in_chord:
                self._phase = _WAIT_CLEAR
                return GestureResult(actions=("cancel",))
        elif self._phase == _HANDS_FREE:
            if in_chord and not repeat and self._chord_down():
                if self._is_busy():
                    self._phase = _WAIT_CLEAR
                    return self._fire(vk, "stop")
                self._phase, self._t0 = _HOLDING, t  # engine no longer recording: start anew
                return self._fire(vk, "start")
        return GestureResult(swallow=swallow) if swallow else _NO_RESULT

    def _up(self, vk: int, t: float) -> GestureResult:
        self._held.discard(vk)
        swallow = vk in self._swallowed
        self._swallowed.discard(vk)
        mask = False
        if vk in _WIN_VKS and self._mask_pending:
            self._mask_pending = False
            mask = True
        actions: tuple[str, ...] = ()
        if self._phase == _HOLDING and vk in self._keys:
            if t - self._t0 < self._threshold:
                self._phase = _HANDS_FREE
                actions = ("hands_free",)
            else:
                self._phase = _WAIT_CLEAR
                actions = ("stop",)
        if self._phase == _WAIT_CLEAR and not self._held & self._keys:
            self._phase = _IDLE
        if not (swallow or mask or actions):
            return _NO_RESULT
        return GestureResult(swallow=swallow, actions=actions, mask_win=mask)


# ---------------------------------------------------------------- Win32 service

WH_KEYBOARD_LL = 13
WM_QUIT = 0x0012
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x0100, 0x0101, 0x0104, 0x0105
HC_ACTION = 0
LLKHF_INJECTED = 0x10

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t),
    ]


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL
user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
user32.CallNextHookEx.restype = LRESULT
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.GetMessageW.restype = wintypes.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.PostThreadMessageW.restype = wintypes.BOOL
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
kernel32.GetCurrentThreadId.argtypes = []


def _physically_down(vk: int) -> bool:
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


class HotkeyService:
    def __init__(
        self,
        hotkey: str,
        hold_threshold_ms: int,
        on_start: Callable[[], None],
        on_hands_free: Callable[[], None],
        on_stop: Callable[[], None],
        on_cancel: Callable[[], None],
        is_busy: Callable[[], bool],
    ) -> None:
        self._gesture = Gesture(hotkey, hold_threshold_ms, is_busy, _physically_down)
        self._threshold_ms = hold_threshold_ms
        self._callbacks = {
            "start": on_start, "hands_free": on_hands_free, "stop": on_stop, "cancel": on_cancel,
        }
        self._glock = threading.Lock()
        self._events: queue.SimpleQueue[str | None] = queue.SimpleQueue()
        self._dispatcher: threading.Thread | None = None
        self._thread: threading.Thread | None = None
        self._tid = 0
        self._hook: int | None = None
        self._proc: HOOKPROC | None = None
        self._ready = threading.Event()

    # -- lifecycle
    def start(self) -> None:
        if self._thread is not None:
            return
        self._ready.clear()
        self._dispatcher = threading.Thread(target=self._dispatch, name="hotkey-dispatch", daemon=True)
        self._dispatcher.start()
        self._thread = threading.Thread(target=self._run, name="hotkey-hook", daemon=True)
        self._thread.start()
        if not self._ready.wait(5) or self._hook is None:
            self.stop()
            raise OSError("could not install keyboard hook")

    def stop(self) -> None:
        t, self._thread = self._thread, None
        if t is not None:
            if self._tid:
                user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
            t.join(timeout=2)
        d, self._dispatcher = self._dispatcher, None
        if d is not None:
            self._events.put(None)
            d.join(timeout=2)

    def set_hotkey(self, hotkey: str) -> None:
        with self._glock:
            self._gesture.configure(hotkey, self._threshold_ms)

    # -- internals
    def _dispatch(self) -> None:
        while (action := self._events.get()) is not None:
            try:
                self._callbacks[action]()
            except Exception:
                log.exception("hotkey callback %s failed", action)

    def _run(self) -> None:
        self._tid = kernel32.GetCurrentThreadId()
        self._proc = HOOKPROC(self._hook_proc)
        hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, kernel32.GetModuleHandleW(None), 0)
        if not hook:
            log.error("SetWindowsHookExW failed: %s", ctypes.get_last_error())
            self._ready.set()
            return
        self._hook = hook
        self._ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        user32.UnhookWindowsHookEx(hook)
        self._hook = None

    def _hook_proc(self, n_code: int, w_param: int, l_param: int) -> int:
        try:
            if n_code == HC_ACTION:
                kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if not (kb.flags & LLKHF_INJECTED and kb.dwExtraInfo == INJECT_MARKER):
                    down = w_param in (WM_KEYDOWN, WM_SYSKEYDOWN)
                    with self._glock:
                        res = self._gesture.on_key(kb.vkCode, down, time.monotonic())
                    if res.mask_win:
                        send_key_events([(VK_DUMMY, False), (VK_DUMMY, True)])
                    for action in res.actions:
                        self._events.put(action)
                    if res.swallow:
                        return 1
        except Exception:
            log.exception("keyboard hook error")
        return user32.CallNextHookEx(None, n_code, w_param, l_param)
