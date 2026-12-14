"""Animated overlays and pointers drawn with Pillow (see docs/editing.md).

An animation is a sequence of pictures of constant size, computed frame by frame.
"""
from __future__ import annotations

import math
import re
from typing import Callable

from PIL import Image, ImageDraw

from base import ACCENT, RED, W, YELLOW, die, font, shadow
from effects import lerp


class Anim:
    """Animated overlay.

    size: (width, height) of every frame. frame(t): RGBA picture, t in seconds since the overlay start.
    duration: length of the movement, the last picture is then held; None = animated until the end.
    pad: margin of the frames around the nominal picture, removed from the overlay position.
    anchor: point of the nominal picture placed on the `path` of the overlay (default: its centre).
    """

    def __init__(self, size: tuple[int, int], frame: Callable[[float], Image.Image],
                 duration: float | None = None, pad: tuple[int, int] = (0, 0), anchor=None):
        self.size, self.frame, self.duration, self.pad = size, frame, duration, pad
        self.anchor = anchor or ((size[0] - 2 * pad[0]) / 2, (size[1] - 2 * pad[1]) / 2)

    @property
    def width(self):
        return self.size[0] - 2 * self.pad[0]

    @property
    def height(self):
        return self.size[1] - 2 * self.pad[1]


def _scaled(img, max_scale, scale_at, duration, alpha_at=None):
    """Anim resizing `img` around its centre over time."""
    cw = img.width + 2 * math.ceil(img.width * (max_scale - 1) / 2)
    ch = img.height + 2 * math.ceil(img.height * (max_scale - 1) / 2)

    def frame(t):
        k = scale_at(t)
        pic = img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), Image.LANCZOS)
        alpha = alpha_at(t) if alpha_at else 1.0
        if alpha < 1:
            pic.putalpha(pic.getchannel("A").point(lambda v: int(v * alpha)))
        canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        canvas.paste(pic, ((cw - pic.width) // 2, (ch - pic.height) // 2))
        return canvas

    return Anim((cw, ch), frame, duration, ((cw - img.width) // 2, (ch - img.height) // 2),
                img.info.get("anchor"))


def pop(img, duration: float = 0.3) -> Anim:
    """The picture grows from small, overshoots slightly and settles."""
    def scale(t):
        p = min(1.0, t / duration) - 1
        return 0.25 + 0.75 * (1 + 2.7 * p ** 3 + 1.7 * p ** 2)
    return _scaled(img, 1.15, scale, duration, lambda t: min(1.0, 0.3 + t / (duration * 0.35)))


def stamp(img, angle: float = -7.0, duration: float = 0.28) -> Anim:
    """The picture falls from very large like a rubber stamp, tilted, with a small rebound."""
    img = img.rotate(-angle, resample=Image.BICUBIC, expand=True)
    hit = duration / 2

    def scale(t):
        if t < hit:
            return 2.4 - 1.4 * (t / hit) ** 2
        q = min(1.0, (t - hit) / (duration - hit))
        return 1 - 0.08 * math.sin(math.pi * q)
    return _scaled(img, 2.4, scale, duration, lambda t: min(1.0, 0.2 + t / hit))


def pulse(img, amount: float = 0.08, rate: float = 2.5) -> Anim:
    """The picture beats continuously (`rate` times per second)."""
    return _scaled(img, 1 + amount, lambda t: 1 + amount * math.sin(2 * math.pi * rate * t), None)


ANIMS = {"pop": pop, "stamp": stamp, "pulse": pulse}


# =========================================================== Pointers
def ring(radius: int = 120, color: str = RED, width: int = 16):
    """Circle around something to look at."""
    m, k = 24, 3                                                    # k: antialiasing factor
    side = 2 * (radius + m)
    big = Image.new("RGBA", (side * k, side * k), (0, 0, 0, 0))
    ImageDraw.Draw(big).ellipse((m * k, m * k, (side - m) * k, (side - m) * k), outline=color, width=width * k)
    return shadow(big.resize((side, side), Image.LANCZOS), blur=6, offset=(0, 4))


def arrow(length: int = 240, angle: float = 45.0, color: str = YELLOW):
    """Arrow pointing in the direction `angle` (0 = right, 90 = down); its tip is the anchor."""
    side, k = length + 80, 3
    big = Image.new("RGBA", (side * k, side * k), (0, 0, 0, 0))
    c, half = side * k / 2, length * k / 2
    head, wide, thick = length * k * 0.42, length * k * 0.22, length * k * 0.09
    pts = [(c + half, c), (c + half - head, c - wide), (c + half - head, c - thick),
           (c - half, c - thick), (c - half, c + thick), (c + half - head, c + thick),
           (c + half - head, c + wide)]
    d = ImageDraw.Draw(big)
    d.polygon(pts, fill=color)
    d.line(pts + pts[:2], fill="black", width=7 * k, joint="curve")
    big = big.rotate(-angle, resample=Image.BICUBIC)
    img = shadow(big.resize((side, side), Image.LANCZOS), blur=8, offset=(0, 5))
    a = math.radians(angle)
    img.info["anchor"] = (side / 2 + length / 2 * math.cos(a), side / 2 + length / 2 * math.sin(a))
    return img


# =========================================================== Gauge
def gauge(label: str, keys: list[tuple[float, float]], width: int = 640, danger: bool = False,
          alert: float = 0.25) -> Anim:
    """Labelled bar following (seconds since the overlay start, value 0-1) keys.

    The bar turns red and blinks near the bad end: low values, or high ones with danger=True.
    """
    if not keys:
        die(f"Gauge {label}: no value")
    height, m, bar_h = 150, 20, 44
    size = (width + 2 * m, height + 2 * m)
    title, number = font(40), font(40)

    def frame(t):
        v = min(1.0, max(0.0, lerp(keys, t)))
        left = 1 - v if danger else v                       # margin before the bad end
        colour = RED if left <= alert else YELLOW if left <= 0.5 else "#34C759"
        blink = left <= alert and int(t * 6) % 2 == 1
        img = Image.new("RGBA", size, (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((m, m, m + width, m + height), radius=32, fill=(15, 15, 15, 215))
        d.text((m + 32, m + 42), label, font=title, fill=ACCENT if blink else "white", anchor="lm")
        d.text((m + width - 32, m + 42), f"{round(v * 100)}%", font=number, fill=colour, anchor="rm")
        x0, y0, x1 = m + 32, m + height - bar_h - 32, m + width - 32
        d.rounded_rectangle((x0, y0, x1, y0 + bar_h), radius=bar_h // 2, fill=(70, 70, 70, 255))
        if v > 0.001 and not blink:
            d.rounded_rectangle((x0, y0, x0 + max(bar_h, (x1 - x0) * v), y0 + bar_h),
                                radius=bar_h // 2, fill=colour)
        return img

    return Anim(size, frame, None, (m, m))


# =========================================================== Word by word
def words(text: str, times: list[float] | None = None, per_word: float = 0.28, size: int = 76,
          max_w: int = W - 120, color: str = "white", active: str = YELLOW) -> Anim:
    """Sentence appearing word by word, the latest one highlighted.

    times: start of each word in seconds since the overlay start (default: one every `per_word`).
    """
    items = [w for w in re.split(r"[ \t\r\n]+", text) if w]   # a no-break space keeps two words together
    if not items:
        die("words(): empty text")
    times = times or [i * per_word for i in range(len(items))]
    if len(times) != len(items):
        die(f"words(): {len(times)} times for {len(items)} words")
    fnt = font(size)
    space, lh, stroke = fnt.getlength(" "), int(size * 1.25), max(5, size // 11)
    lines, cur, cur_w = [], [], 0.0
    for i, word in enumerate(items):
        ww = fnt.getlength(word)
        if cur and cur_w + space + ww > max_w:
            lines.append((cur, cur_w))
            cur, cur_w = [], 0.0
        cur_w += (space if cur else 0) + ww
        cur.append((i, word, ww))
    lines.append((cur, cur_w))
    pad = 30
    size_px = (int(max(w for _, w in lines)) + 2 * pad, lh * len(lines) + 2 * pad)

    def frame(t):
        latest = max((i for i, start in enumerate(times) if start <= t + 1e-6), default=-1)
        img = Image.new("RGBA", size_px, (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        for n, (line, line_w) in enumerate(lines):
            x = (size_px[0] - line_w) / 2
            for i, word, ww in line:
                if i <= latest:
                    d.text((x, pad + n * lh + lh / 2), word, font=fnt, fill=active if i == latest else color,
                           anchor="lm", stroke_width=stroke, stroke_fill="black")
                x += ww + space
        return shadow(img, blur=10)

    return Anim(size_px, frame, max(times) + 0.05)
