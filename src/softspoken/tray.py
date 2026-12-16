"""System tray icon (pystray, own thread). Menu actions are posted to the app's UI queue."""
from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable, Iterator

import pystray
from PIL import Image, ImageDraw

from softspoken.audio import list_input_devices
from softspoken.config import Config
from softspoken.engine import State
from softspoken.paths import DATA_DIR

log = logging.getLogger(__name__)

HOTKEY_PRESETS = (
    ("ctrl+win", "Ctrl+Win"),
    ("ctrl+shift+space", "Ctrl+Shift+Space"),
    ("rctrl", "Right Ctrl"),
    ("f9", "F9"),
)

_STATUS = {
    State.LOADING: "Loading model…",
    State.IDLE: "Ready",
    State.RECORDING: "Recording…",
    State.TRANSCRIBING: "Transcribing…",
}
_COLORS = {
    State.LOADING: (140, 140, 140, 255),
    State.IDLE: (245, 245, 245, 255),
    State.RECORDING: (255, 69, 58, 255),
    State.TRANSCRIBING: (245, 245, 245, 255),
}


def make_icon(color: tuple[int, int, int, int], size: int = 64) -> Image.Image:
    """Microphone glyph, drawn at 4x and downsampled for clean edges."""
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    u = s / 64
    d.rounded_rectangle((22 * u, 6 * u, 42 * u, 38 * u), radius=10 * u, fill=color)
    d.arc((14 * u, 18 * u, 50 * u, 50 * u), start=0, end=180, fill=color, width=round(4 * u))
    d.line((32 * u, 50 * u, 32 * u, 57 * u), fill=color, width=round(4 * u))
    d.line((22 * u, 58 * u, 42 * u, 58 * u), fill=color, width=round(4 * u))
    return img.resize((size, size), Image.LANCZOS)


class Tray:
    def __init__(
        self,
        cfg: Config,
        post: Callable[[Callable[[], None]], None],
        on_hotkey: Callable[[str], None],
        on_device: Callable[[str | None], None],
        on_sounds: Callable[[bool], None],
        on_autostart: Callable[[bool], None],
        on_quit: Callable[[], None],
    ) -> None:
        self._cfg = cfg
        self._post = post
        self._on_hotkey = on_hotkey
        self._on_device = on_device
        self._on_sounds = on_sounds
        self._on_autostart = on_autostart
        self._on_quit = on_quit
        self._state = State.LOADING
        self._devices = self._query_devices()
        self._icons = {s: make_icon(c) for s, c in _COLORS.items()}
        self._icon = pystray.Icon(
            "Softspoken", self._icons[self._state], self._title(), menu=self._build_menu()
        )
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._icon.run, name="tray", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        try:
            self._icon.stop()
        except Exception:  # tray may already be gone during shutdown
            log.debug("tray stop failed", exc_info=True)

    def set_status(self, state: State) -> None:
        self._state = state
        self._icon.icon = self._icons[state]
        self._icon.title = self._title()
        if self._thread is not None:
            self._icon.update_menu()

    def refresh(self) -> None:
        """Re-evaluate checked states / device list after a config change."""
        self._devices = self._query_devices()
        self._icon.update_menu()

    # ---- menu -------------------------------------------------------------------------------

    def _title(self) -> str:
        return f"Softspoken — {_STATUS[self._state]}"

    def _build_menu(self) -> pystray.Menu:
        Item, Menu = pystray.MenuItem, pystray.Menu
        return Menu(
            Item(lambda item: self._title(), None, enabled=False),
            Menu.SEPARATOR,
            Item("Hotkey", Menu(*(self._hotkey_item(k, label) for k, label in HOTKEY_PRESETS))),
            Item("Microphone", Menu(self._device_items)),
            Item("Sounds", self._toggle_sounds, checked=lambda item: self._cfg.sounds),
            Item("Start with Windows", self._toggle_autostart, checked=lambda item: self._cfg.autostart),
            Menu.SEPARATOR,
            Item("Open data folder", lambda: os.startfile(DATA_DIR)),
            Item("Quit", lambda: self._post(self._on_quit)),
        )

    def _hotkey_item(self, key: str, label: str) -> pystray.MenuItem:
        return pystray.MenuItem(
            label,
            lambda: self._post(lambda: self._on_hotkey(key)),
            checked=lambda item: self._cfg.hotkey == key,
            radio=True,
        )

    def _device_items(self) -> Iterator[pystray.MenuItem]:
        yield self._device_item("System default", None)
        for name in self._devices:
            yield self._device_item(name, name)

    @staticmethod
    def _query_devices() -> list[str]:
        try:
            return list_input_devices()
        except Exception:
            log.warning("could not list input devices", exc_info=True)
            return []

    def _device_item(self, label: str, name: str | None) -> pystray.MenuItem:
        return pystray.MenuItem(
            label.replace("&", "&&"),
            lambda: self._post(lambda: self._on_device(name)),
            checked=lambda item: self._cfg.input_device == name,
            radio=True,
        )

    def _toggle_sounds(self) -> None:
        self._post(lambda: self._on_sounds(not self._cfg.sounds))

    def _toggle_autostart(self) -> None:
        self._post(lambda: self._on_autostart(not self._cfg.autostart))
