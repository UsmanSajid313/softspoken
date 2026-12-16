"""Regenerate assets/softspoken.ico (app/installer icon): white microphone on a dark rounded square.

Run: scripts\\uv.cmd run python packaging\\make_icon.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

from softspoken.tray import make_icon

ROOT = Path(__file__).resolve().parents[1]
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def render(size: int) -> Image.Image:
    ss = 4
    s = size * ss
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle((0, 0, s - 1, s - 1), radius=s * 0.24, fill=(28, 28, 30, 255))
    glyph = make_icon((245, 245, 245, 255), size=round(s * 0.72))
    off = (s - glyph.width) // 2
    img.alpha_composite(glyph, (off, off + round(s * 0.01)))
    dot = s * 0.085
    cx, cy = s * 0.78, s * 0.22
    ImageDraw.Draw(img).ellipse((cx - dot, cy - dot, cx + dot, cy + dot), fill=(255, 69, 58, 255))
    return img.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    out = ROOT / "assets" / "softspoken.ico"
    out.parent.mkdir(exist_ok=True)
    big = render(256)
    big.save(out, sizes=[(n, n) for n in SIZES], append_images=[render(n) for n in SIZES[:-1]])
    big.save(ROOT / "assets" / "softspoken.png")
    print(f"wrote {out}")
