"""Constants and small helpers shared by the editing modules (see editkit.py)."""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageFilter, ImageFont

W, H, FPS, SR = 1080, 1920, 60, 48000
FG, FG_Y = 1080, 400                # square picture, top edge

YELLOW, ACCENT, INK, RED = "#FFD60A", "#FF2D55", "#111111", "#E5202E"

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]
_FONT = None


def die(msg: str):
    sys.exit(f"[ERROR] {msg}")


def font(size: int) -> ImageFont.FreeTypeFont:
    global _FONT
    if _FONT is None:
        _FONT = next((f for f in FONT_CANDIDATES if Path(f).is_file()), None) or die("No bold font found")
    return ImageFont.truetype(_FONT, size)


def shadow(layer, blur=10, offset=(0, 6), opacity=170):
    """Drop shadow under the opaque parts of an RGBA layer."""
    a = layer.getchannel("A").point(lambda v: v * opacity // 255)
    sh = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    sh.putalpha(a)
    out = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    out.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)), offset)
    out.alpha_composite(layer)
    return out
