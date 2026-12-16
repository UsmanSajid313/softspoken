"""Softspoken entry point: wires engine, hotkeys, overlay, tray and sounds together.

All background-thread callbacks enqueue a callable; a waker thread turns that into a Tk virtual event
so the Tk main thread drains the queue. Nothing runs while idle.
"""
from __future__ import annotations

import logging
import logging.handlers
import os
import queue
import sys
import threading
import time
import tkinter as tk
from collections.abc import Callable

from softspoken import autostart, sounds, winutil
from softspoken.config import Config, load_config, save_config
from softspoken.engine import DictationEngine, Notice, State
from softspoken.hotkey import HotkeyService
from softspoken.overlay import Overlay
from softspoken.paths import LOGS_DIR
from softspoken.tray import Tray

log = logging.getLogger("softspoken.app")

_BUSY = (State.RECORDING, State.TRANSCRIBING)
_NOTICE_MS = {"model_error": 5000, "paste_blocked": 2500, "mic_error": 2500}


def _setup_logging() -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if os.environ.get("SOFTSPOKEN_DEBUG") else logging.INFO)
    file_handler = logging.handlers.RotatingFileHandler(
        LOGS_DIR / "softspoken.log", maxBytes=1_000_000, backupCount=1, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)
    if sys.stderr is not None:
        stream = logging.StreamHandler(sys.stderr)
        stream.setFormatter(fmt)
        root.addHandler(stream)

    def thread_hook(args: threading.ExceptHookArgs) -> None:
        log.error(
            "unhandled exception in thread %s", args.thread.name if args.thread else "?",
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )

    def main_hook(exc_type, exc, tb) -> None:  # type: ignore[no-untyped-def]
        log.critical("unhandled exception", exc_info=(exc_type, exc, tb))

    threading.excepthook = thread_hook
    sys.excepthook = main_hook


class App:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self._queue: queue.SimpleQueue[Callable[[], None]] = queue.SimpleQueue()
        self._latest_level: float | None = None
        self._wake = threading.Event()
        self._closing = False
        self._state = State.LOADING
        self._cancel_pending = False

        self.root = tk.Tk()
        self.root.withdraw()
        self.root.report_callback_exception = lambda et, ev, tb: log.error("Tk callback failed", exc_info=(et, ev, tb))
        self.root.bind("<<SoftspokenWake>>", self._drain)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        threading.Thread(target=self._waker, name="ui-waker", daemon=True).start()

        self.overlay = Overlay(self.root)
        self.tray = Tray(
            cfg, self.post, self._set_hotkey, self._set_device, self._set_sounds, self._set_autostart, self.quit
        )
        self.engine = DictationEngine(cfg, self._on_state_bg, self._on_level_bg, self._on_notice_bg)
        self.hotkeys = HotkeyService(
            cfg.hotkey,
            cfg.hold_threshold_ms,
            on_start=self.engine.begin_recording,
            on_hands_free=lambda: self.post(lambda: self.overlay.set_hands_free(True)),
            on_stop=self.engine.finish_recording,
            on_cancel=self._cancel,
            is_busy=lambda: self.engine.state in _BUSY,
        )

    # ---- cross-thread plumbing --------------------------------------------------------------

    def post(self, fn: Callable[[], None]) -> None:
        self._queue.put(fn)
        self._wake.set()

    def _waker(self) -> None:
        while True:
            self._wake.wait()
            self._wake.clear()
            if self._closing:
                return
            try:
                self.root.event_generate("<<SoftspokenWake>>", when="tail")
            except (RuntimeError, tk.TclError):
                if self._closing:
                    return
                time.sleep(0.05)  # mainloop not running yet; retry
                self._wake.set()

    def _drain(self, _event: object = None) -> None:
        while True:
            try:
                fn = self._queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception:
                log.exception("UI callback failed")
        level, self._latest_level = self._latest_level, None
        if level is not None:
            self.overlay.set_level(level)

    # ---- engine callbacks (background threads) ----------------------------------------------

    def _on_state_bg(self, state: State) -> None:
        self.post(lambda: self._on_state(state))

    def _on_level_bg(self, level: float) -> None:
        self._latest_level = level
        self._wake.set()

    def _on_notice_bg(self, notice: Notice) -> None:
        self.post(lambda: self.overlay.show_message(notice.text, notice.kind, _NOTICE_MS.get(notice.kind, 1800)))

    def _cancel(self) -> None:
        if self.engine.state in _BUSY:
            self._cancel_pending = True
        self.engine.cancel()

    # ---- Tk thread --------------------------------------------------------------------------

    def _on_state(self, state: State) -> None:
        prev, self._state = self._state, state
        self.tray.set_status(state)
        if state is State.RECORDING:
            self._cancel_pending = False
            self.overlay.show_recording()
            sounds.play("start")
        elif state is State.TRANSCRIBING:
            self.overlay.show_transcribing()
            sounds.play("stop")
        elif state is State.IDLE:
            if self._cancel_pending and prev in _BUSY:
                sounds.play("cancel")
            self._cancel_pending = False
            if not self.overlay.message_active:
                self.overlay.hide()

    def _set_hotkey(self, hotkey: str) -> None:
        self.cfg.hotkey = hotkey
        save_config(self.cfg)
        self.hotkeys.set_hotkey(hotkey)
        self.tray.refresh()

    def _set_device(self, name: str | None) -> None:
        self.cfg.input_device = name
        save_config(self.cfg)
        self.engine.set_input_device(name)
        self.tray.refresh()

    def _set_sounds(self, on: bool) -> None:
        self.cfg.sounds = on
        sounds.set_enabled(on)
        save_config(self.cfg)
        self.tray.refresh()

    def _set_autostart(self, on: bool) -> None:
        self.cfg.autostart = on
        try:
            autostart.enable() if on else autostart.disable()
        except OSError:
            log.exception("could not update autostart")
        save_config(self.cfg)
        self.tray.refresh()

    def quit(self) -> None:
        if self._closing:
            return
        self._closing = True
        self._wake.set()
        for step in (self.hotkeys.stop, self.engine.shutdown, self.tray.stop):
            try:
                step()
            except Exception:
                log.exception("shutdown step %s failed", getattr(step, "__qualname__", step))
        self.root.destroy()

    def run(self) -> None:
        self.engine.start()
        self.hotkeys.start()
        log.info("Softspoken started (hotkey %s)", self.cfg.hotkey)
        try:
            self.root.mainloop()
        except KeyboardInterrupt:
            self.quit()


def main() -> None:
    winutil.set_dpi_awareness()
    instance = winutil.SingleInstance()
    _setup_logging()
    cfg = load_config()
    try:
        if cfg.autostart != autostart.is_enabled():
            autostart.enable() if cfg.autostart else autostart.disable()
    except OSError:
        log.exception("could not sync autostart")
    sounds.ensure_sounds()
    sounds.set_enabled(cfg.sounds)
    try:
        app = App(cfg)
        app.tray.start()
        app.run()
    except Exception:
        log.exception("fatal error")
        raise
    finally:
        instance.release()
