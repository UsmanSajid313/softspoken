"""The "pill": a click-through, non-activating status overlay drawn on a Tk canvas.

The rounded pill is rendered once per width with PIL (4x supersampled) onto a near-black key color
that Tk makes transparent, so no per-frame image work is needed. A single ``after`` loop (~30 fps)
runs only while the pill is visible.
"""
from __future__ import annotations

import base64
import io
import math
import time
import tkinter as tk
from collections import deque
from tkinter import font as tkfont

from PIL import Image, ImageDraw

from softspoken import winutil

BG = (28, 28, 30)               # #1C1C1E
KEY = (1, 1, 1)
KEY_HEX = "#010101"
RED = (255, 69, 58)             # #FF453A
WHITE = "#FFFFFF"

BASE_W, H = 200, 44
MARGIN = 24
ALPHA = 0.94
FADE_S = 0.12
FRAME_MS = 33
N_BARS = 14
BAR_W, BAR_STEP, BAR_X0 = 3, 7, 38
BAR_MIN, BAR_MAX = 3, 24

_KIND_COLORS = {
    "no_speech": "#C7C7CC",
    "paste_blocked": "#FFD60A",
    "mic_error": "#FF6961",
    "model_error": "#FF6961",
    "model_loading": "#FFFFFF",
}


def _hex(rgb: tuple[float, float, float]) -> str:
    return "#%02x%02x%02x" % tuple(int(round(c)) for c in rgb)


def _render_pill(w: int, h: int) -> tk.PhotoImage:
    ss = 4
    mask = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * ss - 1, h * ss - 1), radius=h * ss // 2, fill=255)
    big = Image.new("RGB", mask.size, KEY)
    big.paste(Image.new("RGB", mask.size, BG), (0, 0), mask)
    buf = io.BytesIO()
    big.resize((w, h), Image.LANCZOS).save(buf, "PNG")
    return tk.PhotoImage(data=base64.b64encode(buf.getvalue()))


class Overlay:
    def __init__(self, root: tk.Tk) -> None:
        self._root = root
        top = self._top = tk.Toplevel(root)
        top.withdraw()
        top.overrideredirect(True)
        top.configure(bg=KEY_HEX)
        top.attributes("-topmost", True)
        top.attributes("-transparentcolor", KEY_HEX)
        top.attributes("-alpha", 0.0)
        self._canvas = tk.Canvas(top, bg=KEY_HEX, highlightthickness=0, bd=0)
        self._canvas.pack()
        prev_fg = winutil.foreground_window()
        top.update_idletasks()  # realizes the (withdrawn) wrapper window so styles precede the first show
        winutil.restore_foreground(prev_fg)  # Tk's first realization may activate it
        winutil.apply_overlay_style(self._hwnd())

        self._scale = 0.0
        self._width = BASE_W          # logical
        self._font: tkfont.Font | None = None
        self._bgs: dict[tuple[int, int], tk.PhotoImage] = {}
        self._geom = ""
        self._work = (0, 0, 0, 0)

        self._mode = "hidden"         # hidden | recording | transcribing | message
        self._closing = False
        self._hands_free = False
        self._alpha = 0.0
        self._job: str | None = None
        self._last_tick = 0.0
        self._t0 = 0.0
        self._deadline = 0.0
        self._level_in = 0.0
        self._level = 0.0
        self._history: deque[float] = deque([0.0] * N_BARS, maxlen=N_BARS)
        self._timer_secs = -1
        self._dot_color = ""
        self._msg_text = ""

        c = self._canvas
        self._bg_item = c.create_image(0, 0, anchor="nw")
        self._dot = c.create_oval(0, 0, 0, 0, fill=_hex(RED), outline="", tags="rec")
        self._bars = [c.create_rectangle(0, 0, 0, 0, fill=WHITE, outline="", tags="rec") for _ in range(N_BARS)]
        self._timer = c.create_text(0, 0, text="0:00", fill=WHITE, anchor="e", tags="rec")
        self._lock_body = c.create_rectangle(0, 0, 0, 0, fill=WHITE, outline="", tags="lock")
        self._lock_arc = c.create_arc(0, 0, 0, 0, start=0, extent=180, style="arc", outline=WHITE, tags="lock")
        self._tx = [c.create_oval(0, 0, 0, 0, fill=WHITE, outline="", tags="tx") for _ in range(3)]
        self._msg = c.create_text(0, 0, text="", fill=WHITE, anchor="center", tags="msg")
        self._set_groups()

    # ---- public API -------------------------------------------------------------------------

    @property
    def visible(self) -> bool:
        return self._top.state() != "withdrawn"

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def message_active(self) -> bool:
        return self._mode == "message" and not self._closing

    def show_recording(self) -> None:
        self._hands_free = False
        self._level = self._level_in = 0.0
        self._history.extend([0.0] * N_BARS)
        self._t0 = time.monotonic()
        self._timer_secs = -1
        self._enter("recording", BASE_W)

    def set_hands_free(self, on: bool) -> None:
        self._hands_free = on
        if self._mode == "recording":
            self._set_groups()

    def set_level(self, level: float) -> None:
        self._level_in = min(1.0, max(0.0, level))

    def show_transcribing(self) -> None:
        self._enter("transcribing", BASE_W)

    def show_message(self, text: str, kind: str = "", ms: int = 1800) -> None:
        self._msg_text = text
        self._canvas.itemconfigure(self._msg, text=text, fill=_KIND_COLORS.get(kind, WHITE))
        self._deadline = time.monotonic() + ms / 1000
        self._current_scale()
        width = math.ceil(self._font.measure(text) / self._scale) + 44  # type: ignore[union-attr]
        self._enter("message", max(120, width))

    def hide(self) -> None:
        if self._mode != "hidden":
            self._closing = True
            self._start_loop()

    # ---- internals --------------------------------------------------------------------------

    def _hwnd(self) -> int:
        return winutil.toplevel_hwnd(self._top.winfo_id())

    def _current_scale(self) -> float:
        scale = winutil.dpi_scale(None)
        if scale != self._scale:
            self._scale = scale
            self._font = tkfont.Font(family="Segoe UI", size=-round(13 * scale))
            self._canvas.itemconfigure(self._timer, font=self._font)
            self._canvas.itemconfigure(self._msg, font=self._font)
            self._bgs.clear()
            self._width = 0  # force re-layout
        return scale

    def _enter(self, mode: str, width: int) -> None:
        scale = self._current_scale()
        was_visible = self._mode != "hidden"
        self._mode = mode
        self._closing = False
        self._set_groups()
        if width != self._width:
            self._layout(width, scale)
        if not was_visible:
            self._work = winutil.foreground_work_area()
        self._place(scale)
        if not was_visible:
            self._alpha = 0.0
            self._top.attributes("-alpha", 0.0)
            self._top.deiconify()
            winutil.show_topmost_noactivate(self._hwnd())
        self._start_loop()

    def _set_groups(self) -> None:
        c, m = self._canvas, self._mode
        show = lambda tag, on: c.itemconfigure(tag, state="normal" if on else "hidden")  # noqa: E731
        show("rec", m == "recording")
        show("lock", m == "recording" and self._hands_free)
        show("tx", m == "transcribing")
        show("msg", m == "message")

    def _layout(self, width: int, scale: float) -> None:
        self._width = width
        px = lambda v: round(v * scale)  # noqa: E731
        wp, hp = px(width), px(H)
        c = self._canvas
        c.configure(width=wp, height=hp)
        img = self._bgs.get((wp, hp))
        if img is None:
            if len(self._bgs) > 3:
                self._bgs.clear()
            img = self._bgs[(wp, hp)] = _render_pill(wp, hp)
        c.itemconfigure(self._bg_item, image=img)
        cy = H / 2
        r = 5
        c.coords(self._dot, px(20 - r), px(cy - r), px(20 + r), px(cy + r))
        c.coords(self._timer, px(width - 14), px(cy))
        c.coords(self._msg, wp / 2, hp / 2)
        # lock glyph between bars and timer
        c.coords(self._lock_body, px(139), px(cy), px(149), px(cy + 9))
        c.coords(self._lock_arc, px(140.5), px(cy - 8), px(147.5), px(cy + 4))
        c.itemconfigure(self._lock_arc, width=max(1, px(1.6)))
        # transcribing dots are positioned per frame (radius pulses)
        self._geom = ""

    def _place(self, scale: float) -> None:
        wp, hp = round(self._width * scale), round(H * scale)
        left, _top, right, bottom = self._work
        x = left + (right - left - wp) // 2
        y = bottom - round(MARGIN * scale) - hp
        geom = f"{wp}x{hp}+{x}+{y}"
        if geom != self._geom:
            self._geom = geom
            self._top.geometry(geom)

    def _start_loop(self) -> None:
        if self._job is None:
            self._last_tick = time.monotonic()
            self._tick()

    def _tick(self) -> None:
        self._job = None
        now = time.monotonic()
        dt = now - self._last_tick
        self._last_tick = now

        if self._mode == "message" and not self._closing and now >= self._deadline:
            self._closing = True

        target = 0.0 if self._closing else ALPHA
        if self._alpha != target:
            step = dt / FADE_S * ALPHA
            self._alpha = min(target, self._alpha + step) if target > self._alpha else max(target, self._alpha - step)
            self._top.attributes("-alpha", self._alpha)
        if self._closing and self._alpha <= 0.0:
            self._top.withdraw()
            self._mode = "hidden"
            self._closing = False
            return

        c, scale = self._canvas, self._scale
        if self._mode == "recording":
            self._tick_recording(now, scale)
        elif self._mode == "transcribing":
            for i, item in enumerate(self._tx):
                phase = 0.5 + 0.5 * math.sin(2 * math.pi * (now * 1.1 - i / 3))
                r = (2.6 + 2.0 * phase) * scale
                cx, cy = (self._width / 2 + (i - 1) * 14) * scale, H / 2 * scale
                c.coords(item, cx - r, cy - r, cx + r, cy + r)
        self._job = self._root.after(FRAME_MS, self._tick)

    def _tick_recording(self, now: float, scale: float) -> None:
        c = self._canvas
        target = min(1.0, self._level_in * 1.3)
        self._level += (target - self._level) * (0.6 if target > self._level else 0.15)
        self._history.append(self._level)
        cy = H / 2 * scale
        for i, (item, lvl) in enumerate(zip(self._bars, self._history)):
            h = (BAR_MIN + (BAR_MAX - BAR_MIN) * lvl) * scale
            x0 = (BAR_X0 + i * BAR_STEP) * scale
            c.coords(item, x0, cy - h / 2, x0 + BAR_W * scale, cy + h / 2)
        pulse = 0.5 + 0.5 * math.sin(now * 2 * math.pi / 1.2)
        color = _hex(tuple(BG[k] + (RED[k] - BG[k]) * (0.45 + 0.55 * pulse) for k in range(3)))
        if color != self._dot_color:
            self._dot_color = color
            c.itemconfigure(self._dot, fill=color)
        secs = int(now - self._t0)
        if secs != self._timer_secs:
            self._timer_secs = secs
            c.itemconfigure(self._timer, text=f"{secs // 60}:{secs % 60:02d}")
