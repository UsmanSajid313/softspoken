"""Record docs/demo.gif: the real overlay over a neutral backdrop with a mock text field.

Only the backdrop window is captured, never the rest of your screen.
Run: scripts\\uv.cmd run python docs\\make_demo_gif.py
"""
import math
import random
import time
import tkinter as tk
from pathlib import Path

from PIL import Image, ImageGrab

from softspoken import winutil
from softspoken.overlay import Overlay

OUT = Path(__file__).with_name("demo.gif")
W, H = 680, 280
FPS = 15
SENTENCE = "Please send the quarterly report to the marketing team by Friday afternoon. "

winutil.set_dpi_awareness()
root = tk.Tk()
root.withdraw()
left, top, right, bottom = winutil.foreground_work_area()
x0, y0 = (left + right - W) // 2, bottom - H

backdrop = tk.Toplevel(root)
backdrop.overrideredirect(True)
backdrop.attributes("-topmost", True)
backdrop.geometry(f"{W}x{H}+{x0}+{y0}")
backdrop.configure(bg="#3B4252")  # dark "desktop": the pill's anti-aliased edges are blended for dark backgrounds
card = tk.Frame(backdrop, bg="#FFFFFF", highlightthickness=0)
card.place(x=28, y=24, width=W - 56, height=150)
field = tk.Text(card, font=("Segoe UI", 13), bd=0, wrap="word", fg="#1C1C1E", padx=14, pady=10,
                insertwidth=2, insertbackground="#1C1C1E")
field.pack(fill="both", expand=True)
field.insert("end", "Hi Sarah,\n\n")
field.focus_force()

overlay = Overlay(root)
frames: list[Image.Image] = []


def pump(seconds: float, each=None) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if each:
            each()
        root.update()
        frames.append(ImageGrab.grab(bbox=(x0, y0, x0 + W, y0 + H), all_screens=True))
        time.sleep(1 / FPS)


phase = [0.0]


def speak() -> None:
    phase[0] += 0.35
    envelope = 0.55 + 0.35 * math.sin(phase[0]) * math.sin(phase[0] * 0.37)
    overlay.set_level(max(0.05, min(1.0, envelope + random.uniform(-0.15, 0.15))))


pump(0.8)
overlay.show_recording()
pump(3.2, speak)
overlay.show_transcribing()
pump(0.8)
overlay.hide()
field.insert("end", SENTENCE)
pump(2.2)

frames = [f.convert("RGB").quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE) for f in frames]
frames[0].save(OUT, save_all=True, append_images=frames[1:], duration=1000 // FPS, loop=0, optimize=True)
print(f"wrote {OUT} ({len(frames)} frames, {OUT.stat().st_size // 1024} KB)")
root.destroy()
