"""Hook-first versions of the English Shorts (standard of 2026-12-15, see the notes of the channel).

The first image already shows the figure and the stake, drawn sharp over a dimmed classroom; the spoken
question starts at 0.0; the end opens a question the full lesson answers.

    python hooks.py [name...]
"""
import math
import sys

from PIL import Image, ImageDraw

import quizzes as q
from quizzes import ek, quiz, seg, still, title
from quizzes_more import EN
from animations import Anim
from base import RED, W, YELLOW, font, shadow

H = 1920
K = 3                                                               # antialiasing factor


def fixed(img):
    """A still picture shown from the very first frame (an ordinary overlay fades in, so frame 0 would lack it)."""
    return Anim(img.size, lambda t: img, 0.04)


def dim(alpha=150):
    """The classroom goes dark so that the figure is what the eye sees."""
    return Image.new("RGBA", (W, H), (0, 0, 0, alpha))


def triangle_angle(size=(960, 700), hold=None):
    """Right triangle drawn stroke by stroke: right angle, 35°, a pulsing « ? » on the third angle."""
    w, h = size
    pad = 70
    a, b, c = (pad, h - pad), (w - pad, h - pad), (pad, pad + 40)   # right angle at a, 35° at b, ? at c
    f_lab, f_big = font(64 * K), font(130 * K)

    def frame(t):
        if hold is not None:                                        # closing: whole for `hold` s, then erased
            t = 1.0 - max(0.0, t - hold)
        img = Image.new("RGBA", (w * K, h * K), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        p = max(0.0, min(1.0, t / 0.55))                                      # the outline draws itself
        pts = [a, b, c, a]
        total = sum(math.dist(pts[i], pts[i + 1]) for i in range(3))
        run = p * total
        for i in range(3):
            seg_len = math.dist(pts[i], pts[i + 1])
            part = max(0.0, min(1.0, run / seg_len))
            run -= seg_len
            if part > 0:
                x0, y0 = pts[i]
                x1, y1 = pts[i + 1]
                d.line([(x0 * K, y0 * K), ((x0 + (x1 - x0) * part) * K, (y0 + (y1 - y0) * part) * K)],
                       fill="white", width=14 * K)
        if t > 0.45:
            m = 62                                                  # right-angle mark
            d.rectangle([a[0] * K, (a[1] - m) * K, (a[0] + m) * K, a[1] * K], outline=YELLOW, width=8 * K)
            d.text(((a[0] + 150) * K, (a[1] - 70) * K), "90°", font=f_lab, fill="white", anchor="mm",
                   stroke_width=5 * K, stroke_fill="black")
        if t > 0.6:
            d.arc([(b[0] - 120) * K, (b[1] - 120) * K, (b[0] + 120) * K, (b[1] + 120) * K], 180, 180 + 35,
                  fill=YELLOW, width=9 * K)
            d.text(((b[0] - 215) * K, (b[1] - 42) * K), "35°", font=f_lab, fill="white", anchor="mm",
                   stroke_width=5 * K, stroke_fill="black")
        if t > 0.75:
            k = 1.0 + 0.10 * math.sin((t - 0.75) * 7.0)             # the unknown angle pulses
            fnt = font(int(130 * K * k))
            d.text(((c[0] + 70) * K, (c[1] + 135) * K), "?", font=fnt, fill=RED, anchor="mm",
                   stroke_width=8 * K, stroke_fill="white")
        return shadow(img.resize((w, h), Image.LANCZOS), blur=10)

    return Anim((w, h), frame, None)


def angle_v2():
    """Loops by itself: the last image is the first one (same classroom, same dimming, same hook text, figure erased)."""
    ek.set_fps(25)
    question = [seg("question", 403.10, 407.87, 420), seg("and you", 407.87, 410.31, 420)]
    answer = [seg("starts", 419.45, 419.98, 420), seg("answer", 419.98, 423.00, 300)]
    back = dict(still("back", 403.10, 3.0, 420), transition=("fade", 0.4))     # the opening picture again
    tl = ek.Timeline(question + [still("your turn", 410.2, 3.0, 420)] + answer + [back],
                     default_crop=(420, 0, 1080))
    stop, first, end = tl.start("your turn"), tl.start("starts"), tl.start("back")
    shown = tl.start("answer") + 0.4
    hook = ["YOU HAVE 3 SECONDS", "Find the missing angle"]
    labels = ["45°", "55°", "65°"]
    still_hook = dict(img=ek.headline(hook, size=84), y=120, dy=0)
    overlays = [
        dict(img=fixed(dim()), y=0, s=0.0, e=first, dy=0),            # already there on frame 0
        dict(img=triangle_angle(), y=520, s=0.0, e=first, dy=0),
        dict(img=fixed(still_hook['img']), y=120, s=0.0, e=first, dy=0),                  # no animation: frame 0 = last frame
        dict(img=quiz.countdown(3), y=1180, s=stop, e=first),
        dict(img=ek.pill("Your turn!", size=60, height=110), y=1400, s=stop, e=first, anim="pop"),
        dict(img=quiz.choices(labels, correct=1, reveal=shown - first), y=170, s=first, e=end),
        dict(img=ek.headline(["55°", "180 − 90 − 35"], size=80), y=1500, s=shown, e=end, anim="pop"),
        # the end brings the opening picture back
        dict(img=dim(), y=0, s=end, e=tl.total, fade=0.4, dy=0),
        dict(img=triangle_angle(hold=1.2), y=520, s=end, e=tl.total, fade=0.4, dy=0),
        dict(img=ek.headline(["WHAT IF TWO ANGLES", "ARE EQUAL?"], size=84), y=1250, s=end + 0.2, e=end + 1.5,
             anim="stamp"),
        dict(still_hook, s=end + 1.7, e=tl.total, fade=0.25),
    ]
    sfx = ([(0.0, "boom", 0.55, {})] + [(stop + i, "click", 0.7, {}) for i in range(3)]
           + [(shown, "ding", 0.35, {"f": 1320}), (end + 1.3, "whoosh", 0.45, {})])
    q.render("en_1_angle_v2", EN, tl, overlays, sfx)


# ============================================================ figures (all drawn stroke by stroke, then erased for the loop)
LANG = ["en"]
WORDS = {"en": {"area": "Area?", "cells": "how many cells?"}, "fr": {"area": "Aire ?", "cells": "combien de cases ?"}}
CY, CR, CG, CB, CO = "#FFD60A", "#FF3B4E", "#2FD36B", "#4FA3FF", "#FF9F1C"


def figure(draw_fn, size=(960, 700), hold=None):
    """Anim of a figure: draw_fn(d, u) draws what is visible at u seconds after the start (the picture is K times
    bigger). hold: closing version, whole for `hold` seconds, then erased backwards."""
    w, h = size

    def frame(t):
        u = t if hold is None else 1.0 - max(0.0, t - hold)
        img = Image.new("RGBA", (w * K, h * K), (0, 0, 0, 0))
        draw_fn(ImageDraw.Draw(img), u)
        return shadow(img.resize((w, h), Image.LANCZOS), blur=10)

    return Anim((w, h), frame, None)


def ln(d, a, b, u, u0, u1, fill="white", width=14):
    f = max(0.0, min(1.0, (u - u0) / (u1 - u0)))
    if f > 0:
        d.line([(a[0] * K, a[1] * K), ((a[0] + (b[0] - a[0]) * f) * K, (a[1] + (b[1] - a[1]) * f) * K)],
               fill=fill, width=width * K)


def tx(d, xy, text, u, u0, size=64, fill="white", pulse=0.0):
    if u > u0:
        k = 1.0 + pulse * math.sin((u - u0) * 7.0)
        d.text((xy[0] * K, xy[1] * K), text, font=font(int(size * K * k)), fill=fill, anchor="mm",
               stroke_width=max(4, size // 12) * K, stroke_fill="black")


def dashed(d, a, b, u, u0, u1, fill=CY, width=8, n=14):
    f = max(0.0, min(1.0, (u - u0) / (u1 - u0)))
    for i in range(n):
        if (i + 0.5) / n > f:
            break
        p, q = i / n, (i + 0.55) / n
        d.line([((a[0] + (b[0] - a[0]) * p) * K, (a[1] + (b[1] - a[1]) * p) * K),
                ((a[0] + (b[0] - a[0]) * q) * K, (a[1] + (b[1] - a[1]) * q) * K)], fill=fill, width=width * K)


def right_mark(d, corner, dx, dy, m=52, fill=CY):
    x, y = corner
    d.line([((x + dx * m) * K, y * K), ((x + dx * m) * K, (y + dy * m) * K), (x * K, (y + dy * m) * K)],
           fill=fill, width=8 * K)


def tick(d, a, b, n=1, fill=CY):
    """n small strokes across the middle of segment ab (equal-length mark)."""
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    L = math.dist(a, b)
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    for i in range(n):
        o = (i - (n - 1) / 2) * 16
        cx, cy = mx + ux * o, my + uy * o
        d.line([((cx - uy * 20) * K, (cy + ux * 20) * K), ((cx + uy * 20) * K, (cy - ux * 20) * K)], fill=fill,
               width=8 * K)


def fig_angle(hold=None):
    a, b, c = (70, 630), (890, 630), (70, 110)

    def draw(d, u):
        for p, q, u0, u1 in ((a, b, 0.0, 0.25), (b, c, 0.2, 0.45), (c, a, 0.4, 0.55)):
            ln(d, p, q, u, u0, u1)
        if u > 0.45:
            right_mark(d, a, 1, -1)
            tx(d, (a[0] + 150, a[1] - 70), "90°", u, 0.45)
        if u > 0.6:
            d.arc([(b[0] - 120) * K, (b[1] - 120) * K, (b[0] + 120) * K, (b[1] + 120) * K], 180, 215, fill=CY,
                  width=9 * K)
            tx(d, (b[0] - 215, b[1] - 42), "35°", u, 0.6)
        tx(d, (c[0] + 70, c[1] + 135), "?", u, 0.75, size=130, fill=CR, pulse=0.10)
    return figure(draw, hold=hold)


def fig_sides(hold=None):
    p0, p1, pk, pq = (80, 600), (880, 600), (286, 355), (574, 343)

    def draw(d, u):
        ln(d, p0, p1, u, 0.0, 0.3, width=16)
        ln(d, p0, pk, u, 0.3, 0.55, fill=CO, width=16)
        ln(d, p1, pq, u, 0.4, 0.65, fill=CY, width=16)
        tx(d, (480, 655), "10 cm", u, 0.5, size=56)
        tx(d, (150, 440), "4", u, 0.6, size=60, fill=CO)
        tx(d, (770, 440), "5", u, 0.65, size=60, fill=CY)
        if u > 0.75:
            dashed(d, pk, pq, u, 0.75, 0.95, fill=CR)
            tx(d, (430, 300), "?", u, 0.9, size=120, fill=CR, pulse=0.10)
    return figure(draw, hold=hold)


def fig_median(hold=None):
    A, B, C = (200, 90), (80, 630), (880, 630)
    foot_alt, foot_med, foot_bis = (200, 630), (480, 630), (393, 630)

    def draw(d, u):
        ln(d, B, C, u, 0.0, 0.2)
        ln(d, A, B, u, 0.1, 0.3)
        ln(d, A, C, u, 0.2, 0.4)
        ln(d, A, foot_alt, u, 0.4, 0.6, fill=CR, width=11)
        ln(d, A, foot_med, u, 0.5, 0.7, fill=CG, width=11)
        ln(d, A, foot_bis, u, 0.6, 0.8, fill=CB, width=11)
        tx(d, (620, 330), "?", u, 0.8, size=130, fill=CY, pulse=0.10)
    return figure(draw, hold=hold)


def fig_area(hold=None):
    b, c, a = (200, 600), (740, 600), (470, 220)

    def draw(d, u):
        ln(d, b, c, u, 0.0, 0.25)
        ln(d, c, a, u, 0.2, 0.4)
        ln(d, a, b, u, 0.35, 0.55)
        dashed(d, a, (470, 600), u, 0.5, 0.7)
        if u > 0.65:
            right_mark(d, (470, 600), 1, -1, m=44)
        tx(d, (470, 655), "6 cm", u, 0.6, size=56)
        tx(d, (548, 430), "4 cm", u, 0.7, size=52, fill=CY)
        tx(d, (860, 330), "24?", u, 0.8, size=100, fill=CR, pulse=0.10)
    return figure(draw, hold=hold)


PARA_A = ((160, 580), (700, 580), (860, 180), (320, 180))          # A B C D


def fig_diagonals(hold=None):
    A, B, C, D = PARA_A
    O = (510, 380)

    def draw(d, u):
        for p, q, u0, u1 in ((A, B, 0.0, 0.2), (B, C, 0.15, 0.35), (C, D, 0.3, 0.5), (D, A, 0.45, 0.6)):
            ln(d, p, q, u, u0, u1)
        ln(d, A, C, u, 0.6, 0.8, fill=CY, width=10)
        ln(d, B, D, u, 0.7, 0.9, fill=CO, width=10)
        if u > 0.9:
            for p, q in ((A, O), (O, C)):
                tick(d, p, q, 1, fill=CY)
            for p, q in ((B, O), (O, D)):
                tick(d, p, q, 2, fill=CO)
            d.ellipse([(O[0] - 14) * K, (O[1] - 14) * K, (O[0] + 14) * K, (O[1] + 14) * K], fill="white")
            tx(d, (474, 505), "?", u, 0.95, size=100, fill=CR, pulse=0.10)
    return figure(draw, hold=hold)


def fig_angles(hold=None):
    A, B, C, D = (160, 600), (700, 600), (850, 187), (310, 187)

    def draw(d, u):
        for p, q, u0, u1 in ((A, B, 0.0, 0.2), (B, C, 0.15, 0.35), (C, D, 0.3, 0.5), (D, A, 0.45, 0.6)):
            ln(d, p, q, u, u0, u1)
        if u > 0.6:
            d.arc([(A[0] - 100) * K, (A[1] - 100) * K, (A[0] + 100) * K, (A[1] + 100) * K], -70, 0, fill=CY,
                  width=9 * K)
            tx(d, (A[0] + 140, A[1] - 52), "70°", u, 0.6, size=58, fill=CY)
        for pos, u0 in (((B[0] - 80, B[1] - 50), 0.75), ((C[0] - 110, C[1] + 75), 0.85), ((D[0] + 60, D[1] + 62), 0.95)):
            tx(d, pos, "?", u, u0, size=84, fill=CR, pulse=0.10)
    return figure(draw, hold=hold)


def fig_square(hold=None):
    p, q, r, s_ = (260, 150), (700, 150), (700, 590), (260, 590)
    O = (480, 370)

    def draw(d, u):
        for a, b, u0, u1 in ((p, q, 0.0, 0.15), (q, r, 0.1, 0.25), (r, s_, 0.2, 0.35), (s_, p, 0.3, 0.45)):
            ln(d, a, b, u, u0, u1)
        ln(d, p, r, u, 0.45, 0.65, fill=CY, width=10)
        ln(d, q, s_, u, 0.55, 0.75, fill=CO, width=10)
        if u > 0.75:
            for a, b in ((p, O), (O, r), (q, O), (O, s_)):
                tick(d, a, b, 1, fill="white")
            right_mark(d, O, 1, -1, m=40, fill=CG)
            tx(d, (860, 370), "?", u, 0.85, size=120, fill=CR, pulse=0.10)
    return figure(draw, hold=hold)


def fig_para_area(hold=None):
    A, B, C, D = (100, 580), (520, 580), (800, 370), (380, 370)
    foot = (380, 580)

    def draw(d, u):
        for p, q, u0, u1 in ((A, B, 0.0, 0.2), (B, C, 0.15, 0.35), (C, D, 0.3, 0.5), (D, A, 0.45, 0.6)):
            ln(d, p, q, u, u0, u1)
        dashed(d, D, foot, u, 0.55, 0.7)
        if u > 0.7:
            right_mark(d, foot, 1, -1, m=36)
        tx(d, (310, 640), "6", u, 0.6, size=64)
        tx(d, (340, 480), "3", u, 0.7, size=64, fill=CY)
        tx(d, (190, 470), "5", u, 0.8, size=64, fill=CR, pulse=0.12)
        tx(d, (610, 480), WORDS[LANG[0]]["area"], u, 0.9, size=70, fill=CR)
    return figure(draw, hold=hold)


def fig_units(hold=None):
    x0, y0, side = 270, 90, 420
    cell = side / 10

    def draw(d, u):
        f = max(0.0, min(1.0, u / 0.5))
        for i in range(11 if f > 0 else 0):
            if i / 10 > f:
                break
            ln(d, (x0 + i * cell, y0), (x0 + i * cell, y0 + side), 1, 0, 1, fill="white", width=6 if 0 < i < 10 else 12)
            ln(d, (x0, y0 + i * cell), (x0 + side, y0 + i * cell), 1, 0, 1, fill="white", width=6 if 0 < i < 10 else 12)
        if u > 0.55:
            d.rectangle([x0 * K, y0 * K, (x0 + cell) * K, (y0 + cell) * K], fill=CY)
            tx(d, (x0 + 2.4 * cell, y0 - 40), "1 dm²", u, 0.55, size=52, fill=CY)
        tx(d, (x0 + side / 2, y0 + side + 60), "1 m  =  10 dm", u, 0.65, size=54)
        tx(d, (x0 + side + 150, y0 + side / 2), "1 m²", u, 0.75, size=72, fill=CG)
        tx(d, (x0 + side / 2, y0 + side + 150), WORDS[LANG[0]]["cells"], u, 0.9, size=56, fill=CR, pulse=0.06)
    return figure(draw, hold=hold)



def fig_globe(hold=None):
    cx, cy, r = 480, 350, 290

    def draw(d, u):
        f = max(0.0, min(1.0, u / 0.5))
        if f > 0:
            d.arc([(cx - r) * K, (cy - r) * K, (cx + r) * K, (cy + r) * K], -90, -90 + 360 * f, fill="white", width=14 * K)
        if u > 0.4:
            for dy in (-150, 0, 150):                                  # parallels
                half = math.sqrt(r * r - dy * dy)
                ln(d, (cx - half, cy + dy), (cx + half, cy + dy), u, 0.4, 0.6, fill=CB, width=7)
        if u > 0.55:
            for rx in (95, 200):                                       # meridians
                d.ellipse([(cx - rx) * K, (cy - r) * K, (cx + rx) * K, (cy + r) * K], outline=CB, width=7 * K)
            ln(d, (cx, cy - r), (cx, cy + r), u, 0.55, 0.7, fill=CB, width=7)
        tx(d, (cx, cy), "?", u, 0.75, size=260, fill=CR, pulse=0.08)
    return figure(draw, hold=hold)


def fig_curve(hold=None):
    ox, oy = 110, 610
    pts = [(ox + 740 * i / 40, oy - 440 * (1 - math.exp(-3.0 * i / 40)) / (1 - math.exp(-3.0))) for i in range(41)]

    def draw(d, u):
        ln(d, (ox, oy), (ox, 90), u, 0.0, 0.2)
        ln(d, (ox, oy), (900, oy), u, 0.1, 0.3)
        f = max(0.0, min(1.0, (u - 0.3) / 0.5))
        n = int(f * 40)
        if n >= 1:
            d.line([(x * K, y * K) for x, y in pts[:n + 1]], fill=CY, width=14 * K, joint="curve")
        tx(d, (ox + 60, 70), "population", u, 0.3, size=50, fill=CB)
        tx(d, (830, oy + 50), "temps", u, 0.3, size=50, fill=CB)
        tx(d, (pts[-1][0] - 40, pts[-1][1] + 110), "?", u, 0.85, size=130, fill=CR, pulse=0.10)
    return figure(draw, hold=hold)


def fig_bars(hold=None):
    base = 600

    def draw(d, u):
        ln(d, (120, base), (860, base), u, 0.0, 0.2)
        for x0, h, col, u0, name in ((230, 400, CG, 0.2, "naissances"), (540, 230, CR, 0.4, "décès")):
            f = max(0.0, min(1.0, (u - u0) / 0.3))
            if f > 0:
                d.rectangle([x0 * K, (base - h * f) * K, (x0 + 150) * K, base * K], fill=col)
            tx(d, (x0 + 75, base + 50), name, u, u0 + 0.2, size=52)
        if u > 0.75:
            dashed(d, (690, 370), (870, 370), u, 0.75, 0.85, fill="white", width=6, n=8)
            ln(d, (850, 370), (850, 200), u, 0.8, 0.95, fill=CY, width=10)
            ln(d, (690, 200), (870, 200), u, 0.8, 0.9, fill="white", width=6)
            tx(d, (850, 285), "?", u, 0.95, size=110, fill=CY, pulse=0.10)
    return figure(draw, hold=hold)


def fig_town(hold=None):
    def house(d, x, u, u0):
        f = max(0.0, min(1.0, (u - u0) / 0.25))
        if f <= 0:
            return
        top = 600 - 150 * f
        d.rectangle([x * K, top * K, (x + 190) * K, 600 * K], outline="white", width=12 * K)
        d.line([((x - 15) * K, top * K), ((x + 95) * K, (top - 90 * f) * K), ((x + 205) * K, top * K)], fill="white",
               width=12 * K)

    def draw(d, u):
        for x, u0 in ((80, 0.0), (385, 0.2), (690, 0.4)):
            house(d, x, u, u0)
        for x, u0 in ((175, 0.7), (480, 0.8), (785, 0.9)):
            tx(d, (x, 300), "?", u, u0, size=120, fill=CR, pulse=0.10)
        if u > 0.5:
            ln(d, (480, 150), (480, 60), u, 0.5, 0.7, fill=CG, width=14)
            ln(d, (480, 60), (440, 105), u, 0.65, 0.75, fill=CG, width=14)
            ln(d, (480, 60), (520, 105), u, 0.65, 0.75, fill=CG, width=14)
            tx(d, (480, 190), "toujours plus d'habitants", u, 0.7, size=46, fill=CG)
    return figure(draw, hold=hold)


def fig_tub(hold=None):
    def draw(d, u):
        a, b, c, e = (180, 330), (780, 330), (730, 600), (230, 600)
        lvl = 590 - 200 * max(0.0, min(1.0, (u - 0.45) / 0.55))
        if u > 0.45:                                                   # water, rising
            left = 180 + 50 * (lvl - 330) / 270
            right = 780 - 50 * (lvl - 330) / 270
            d.polygon([(left * K, lvl * K), (right * K, lvl * K), (730 * K, 590 * K), (230 * K, 590 * K)],
                      fill=(79, 163, 255, 170))
        ln(d, a, e, u, 0.0, 0.2)
        ln(d, e, c, u, 0.15, 0.3)
        ln(d, c, b, u, 0.25, 0.4)
        ln(d, (480, 110), (480, 215), u, 0.2, 0.35, fill=CG, width=18)
        ln(d, (380, 110), (480, 110), u, 0.2, 0.3, fill=CG, width=18)
        if u > 0.4:
            for i, y in enumerate((250, 285, 320)):
                d.ellipse([472 * K, (y + 10 * math.sin(u * 8 + i)) * K, 488 * K, (y + 28 + 10 * math.sin(u * 8 + i)) * K],
                          fill=CB)
        tx(d, (680, 150), "naissances", u, 0.5, size=50, fill=CG)
        ln(d, (480, 600), (480, 665), u, 0.5, 0.65, fill=CR, width=14)
        tx(d, (610, 660), "décès", u, 0.6, size=50, fill=CR)
        tx(d, (480, 465), "?", u, 0.8, size=130, fill="white", pulse=0.10)
    return figure(draw, hold=hold)


def story(out, source, segs, until, hook, fig, end_q, extra_overlays=(), extra_sfx=(), lang="fr"):
    """Same principle for a Short that tells a story (no quiz): the figure and the hook open it over the first
    segments (until the segment named `until`), the end comes back to the first picture."""
    ek.set_fps(25)
    LANG[0] = lang
    x0 = segs[0]["crop"][0]
    back = dict(still("back", segs[0]["s"], 3.0, x0), transition=("fade", 0.4))
    tl = ek.Timeline(segs + [back], default_crop=(420, 0, 1080))
    stop, end = tl.start(until), tl.start("back")
    still_hook = ek.headline(hook, size=84)
    overlays = [
        dict(img=fixed(dim()), y=0, s=0.0, e=stop, dy=0),
        dict(img=fig(), y=520, s=0.0, e=stop, dy=0),
        dict(img=fixed(still_hook), y=120, s=0.0, e=stop, dy=0),
    ] + [o(tl) for o in extra_overlays] + [
        dict(img=dim(), y=0, s=end, e=tl.total, fade=0.4, dy=0),
        dict(img=fig(hold=1.2), y=520, s=end, e=tl.total, fade=0.4, dy=0),
        dict(img=ek.headline(end_q, size=84), y=1250, s=end + 0.2, e=end + 1.5, anim="stamp"),
        dict(img=still_hook, y=120, s=end + 1.7, e=tl.total, fade=0.25, dy=0),
    ]
    sfx = [(0.0, "boom", 0.55, {}), (end + 1.3, "whoosh", 0.45, {})] + [(f(tl), k, g, kw) for f, k, g, kw in extra_sfx]
    q.render(out, source, tl, overlays, sfx)


def hooked(out, source, question, wait, answer, hook, labels, correct, reveal, why, fig, end_q, lang="en",
           wait_extra=None):
    """A Short that opens on its figure and loops by itself (see angle_v2 for the reasoning)."""
    ek.set_fps(25)
    LANG[0] = lang
    x0 = question[0]["crop"][0]
    back = dict(still("back", question[0]["s"], 3.0, x0), transition=("fade", 0.4))
    tl = ek.Timeline(question + [still("your turn", wait[0], 3.0, wait[1], **({"extra": wait_extra} if wait_extra else {}))] + answer
                     + [back], default_crop=(420, 0, 1080))
    stop, first, end = tl.start("your turn"), tl.start(answer[0]["name"]), tl.start("back")
    shown = tl.start(reveal[0]) + reveal[1]
    still_hook = ek.headline(hook, size=84)
    overlays = [
        dict(img=fixed(dim()), y=0, s=0.0, e=first, dy=0),
        dict(img=fig(), y=520, s=0.0, e=first, dy=0),
        dict(img=fixed(still_hook), y=120, s=0.0, e=first, dy=0),
        dict(img=quiz.countdown(3), y=1180, s=stop, e=first),
        dict(img=ek.pill(q.TEXTS[lang]["turn"], size=60, height=110), y=1400, s=stop, e=first, anim="pop"),
        dict(img=quiz.choices(labels, correct=correct, reveal=shown - first), y=170, s=first, e=end),
        dict(img=ek.headline(why, size=80), y=1500, s=shown, e=end, anim="pop"),
        dict(img=dim(), y=0, s=end, e=tl.total, fade=0.4, dy=0),
        dict(img=fig(hold=1.2), y=520, s=end, e=tl.total, fade=0.4, dy=0),
        dict(img=ek.headline(end_q, size=84), y=1250, s=end + 0.2, e=end + 1.5, anim="stamp"),
        dict(img=still_hook, y=120, s=end + 1.7, e=tl.total, fade=0.25, dy=0),
    ]
    sfx = ([(0.0, "boom", 0.55, {})] + [(stop + i, "click", 0.7, {}) for i in range(3)]
           + [(shown, "ding", 0.35, {"f": 1320}), (end + 1.3, "whoosh", 0.45, {})])
    q.render(out, source, tl, overlays, sfx)


def gaspard_v2():
    ek.set_fps(25)
    question = [seg("question", 403.10, 407.87, 420), seg("and you", 407.87, 410.31, 420)]
    middle = [seg("gaspard", 410.56, 411.10, 420), seg("forty two", 411.10, 413.58, 270),
              seg("birds", 413.82, 415.02, 390), seg("scream", 415.02, 416.60, 330)]
    answer = [seg("answer", 419.45, 423.00, 300)]
    back = dict(still("back", 403.10, 3.0, 420), transition=("fade", 0.4))
    tl = ek.Timeline(question + middle + answer + [back], default_crop=(420, 0, 1080))
    g, a, end = tl.start("gaspard"), tl.start("answer"), tl.start("back")
    hook = ["GASPARD IS SURE", "Is he right?"]
    still_hook = ek.headline(hook, size=84)
    overlays = [
        dict(img=fixed(dim()), y=0, s=0.0, e=g, dy=0),
        dict(img=fig_angle(), y=520, s=0.0, e=g, dy=0),
        dict(img=fixed(still_hook), y=120, s=0.0, e=g, dy=0),
        dict(img=ek.headline(["Gaspard:", "« 42°! »"], size=96), y=260, s=g, e=a, anim="pop"),
        dict(img=ek.headline(["It was 55°", "180 − 90 − 35"], size=84), y=1500, s=a, e=end, anim="pop"),
        dict(img=dim(), y=0, s=end, e=tl.total, fade=0.4, dy=0),
        dict(img=fig_angle(hold=1.2), y=520, s=end, e=tl.total, fade=0.4, dy=0),
        dict(img=ek.headline(["WHAT IF THERE'S", "NO RIGHT ANGLE?"], size=84), y=1250, s=end + 0.2, e=end + 1.5,
             anim="stamp"),
        dict(img=still_hook, y=120, s=end + 1.7, e=tl.total, fade=0.25, dy=0),
    ]
    sfx = [(0.0, "boom", 0.55, {}), (tl.start("birds"), "scratch", 0.3, {}), (end + 1.3, "whoosh", 0.45, {})]
    q.render("en_2_gaspard_v2", EN, tl, overlays, sfx)


def _go(out, source, question, wait, answer, hook, labels, correct, reveal, why, fig, end_q):
    return lambda: hooked(out, source, question, wait, answer, hook, labels, correct, reveal, why, fig, end_q)


from quizzes import PARA_EN  # noqa: E402

SHORTS = {
    "en_angle_v2": angle_v2,
    "en_gaspard_v2": gaspard_v2,
    "en_sides_v2": _go(
        "en_3_sides_v2", EN, [seg("question", 429.85, 433.68, 420)], (433.0, 420),
        [seg("kenzo", 433.89, 438.30, 435), seg("teacher", 438.38, 443.70, 500)],
        ["THIS TRIANGLE", "IS IMPOSSIBLE"], ["Possible", "Impossible"], 1, ("teacher", 0.0),
        ["Impossible", "10 > 4 + 5"], fig_sides, ["WHICH SIDE DO YOU", "CHECK FIRST?"]),
    "en_median_v2": _go(
        "en_4_median_v2", EN, [seg("question", 451.00, 454.45, 420)], (459.0, 420),
        [seg("zoe starts", 454.62, 455.18, 420), seg("altitude", 455.18, 456.34, 510),
         seg("hint", 456.57, 461.25, 420)],
        ["2 OF THESE 3 LINES", "ARE TRAPS"], ["Altitude", "Median", "Bisector"], 1, ("hint", 2.8),
        ["The median!"], fig_median, ["WHAT DO THE OTHER", "TWO LINES DO?"]),
    "en_area_v2": _go(
        "en_5_area_v2", EN, [seg("question", 472.44, 476.10, 420)], (481.5, 420),
        [seg("wrong", 476.30, 479.34, 420), seg("half", 479.55, 480.10, 420), seg("teacher", 480.10, 483.14, 500)],
        ["6 × 4 = 24?", "NOT QUITE"], ["24 cm²", "12 cm²", "10 cm²"], 1, ("teacher", 1.3),
        ["12 cm²", "6 × 4 ÷ 2"], fig_area, ["WHY DIVIDE", "BY TWO?"]),
    "en_para_diagonals_v2": _go(
        "en_para_1_diagonals_v2", PARA_EN, [seg("question", 484.38, 491.36, 420)], (490.0, 420),
        [seg("gaspard starts", 491.57, 492.12, 420), seg("gaspard", 492.12, 493.95, 405),
         seg("aicha starts", 494.15, 494.70, 420), seg("aicha", 494.70, 498.76, 420)],
        ["TWO LINES,", "THREE SUSPECTS"], ["Rhombus", "Parallelogram", "Rectangle"], 1, ("aicha", 0.0),
        ["Parallelogram"], fig_diagonals, ["WHAT IF THE DIAGONALS", "ARE ALSO EQUAL?"]),
    "en_para_angles_v2": _go(
        "en_para_2_angles_v2", PARA_EN, [seg("question", 505.08, 510.52, 420)], (509.0, 420),
        [seg("louis", 510.73, 516.62, 435), seg("teacher", 516.84, 521.56, 500)],
        ["ONE 70° ANGLE", "FIND THE OTHER 3"], ["70° and 110°", "110° and 70°", "70° and 70°"], 0, ("louis", 4.5),
        ["C = 70°", "B = 110°"], fig_angles, ["ALL FOUR ANGLES:", "WHAT'S THE SUM?"]),
    "en_para_square_v2": _go(
        "en_para_3_square_v2", PARA_EN, [seg("question", 523.58, 528.70, 420)], (527.3, 420),
        [seg("kenzo", 528.91, 534.45, 465), seg("teacher", 534.67, 538.08, 500)],
        ["THE SHAPE THAT'S", "SECRETLY 3 SHAPES"], ["Rectangle", "Rhombus", "Square"], 2, ("kenzo", 4.4),
        ["Both:", "a square"], fig_square, ["WHAT TURNS A RECTANGLE", "INTO A SQUARE?"]),
    "en_para_area_v2": _go(
        "en_para_4_area_v2", PARA_EN, [seg("question", 540.06, 546.03, 420)], (553.5, 420),
        [seg("zoe starts", 546.24, 546.78, 420), seg("zoe", 546.78, 551.10, 510),
         seg("teacher", 551.32, 555.08, 500)],
        ["ONE OF THESE 3", "NUMBERS IS A LIE"], ["30 cm²", "18 cm²", "15 cm²"], 1, ("zoe", 1.3),
        ["6 × 3", "= 18 cm²"], fig_para_area, ["EACH BASE HAS", "ITS OWN HEIGHT"]),
    "en_para_units_v2": _go(
        "en_para_5_units_v2", PARA_EN, [seg("question", 557.08, 560.82, 420)], (559.5, 420),
        [seg("heat", 561.04, 563.66, 540), seg("gaspard", 565.72, 568.55, 405), seg("teacher", 568.59, 572.02, 500)],
        ["3 m² ≠ 30 dm²", "SPOT THE MISTAKE"], ["30 dm²", "300 dm²", "3,000 dm²"], 1, ("teacher", 0.0),
        ["3 m²", "= 300 dm²"], fig_units, ["AND 2.5 m²", "IN dm²?"]),
}

# ============================================================ French Shorts (not yet published)
from quizzes import MATHS, GEO, PARA  # noqa: E402
from geo_more import HIDE  # noqa: E402


def _fr(out, source, question, wait, answer, hook, labels, correct, reveal, why, fig, end_q, **kw):
    return lambda: hooked(out, source, question, wait, answer, hook, labels, correct, reveal, why, fig, end_q,
                          lang="fr", **kw)


def _maire():
    story("short_8_maire_v2", GEO,
          [seg("school", 379.49, 380.28, 200), seg("school 2", 380.28, 382.00, 500), seg("build", 382.00, 382.76, 200),
           seg("noe 1", 382.76, 383.80, 610), seg("homes", 383.80, 384.56, 200), seg("gaspard", 384.56, 385.64, 300),
           seg("too", 385.64, 386.40, 200), seg("noe 2", 386.40, 386.96, 610), seg("aicha starts", 386.96, 388.28, 200),
           seg("aicha", 388.28, 392.68, 490), seg("silence", 392.68, 393.68, 200),
           seg("second mayor", 393.68, 395.08, 610), seg("lesson", 395.84, 399.75, 690)],
          "gaspard", ["TU ES LE MAIRE", "Tu fais quoi ?"], fig_town, ["IL MANQUE QUOI", "D'AUTRE EN VILLE ?"],
          extra_overlays=[lambda tl: title(["Tout doit grandir", "avec la population"], tl.start("lesson"),
                                           tl.start("back"), anim="pop")],
          extra_sfx=[(lambda tl: tl.end("second mayor") - 0.2, "trombone", 0.25, {})])


def _baignoire():
    story("short_11_baignoire_v2", GEO,
          [seg("question", 486.12, 489.30, 690), seg("lila", 489.44, 495.40, 160), seg("noe", 495.48, 496.60, 660),
           seg("teacher", 496.68, 498.55, 690)],
          "noe", ["TOUTE LA LEÇON", "EN UNE SEULE PHRASE"], fig_tub, ["ET LE ROBINET", "QUI SE FERME ?"],
          extra_sfx=[(lambda tl: tl.start("noe"), "ding", 0.3, {"f": 1320})])


SHORTS.update({
    "fr_angle_v2": _fr("short_1_quiz_v2", MATHS, [seg("question", 412.10, 416.30, 420), seg("tableau", 416.30, 420.44, 420)],
                       (420.20, 420), [seg("reponse", 430.10, 434.22, 300)], ["TU AS 3 SECONDES", "Trouve l'angle manquant"],
                       ["45°", "55°", "65°"], 1, ("reponse", 0.9), ["55°", "180 − 90 − 35"], fig_angle,
                       ["ET SI DEUX ANGLES", "SONT ÉGAUX ?"]),
    "fr_cotes_v2": _fr("short_3_cotes_v2", MATHS, [seg("question", 441.81, 445.45, 420)], (444.5, 420),
                       [seg("kenzo", 445.62, 450.40, 435), seg("teacher", 450.46, 455.85, 500)],
                       ["CE TRIANGLE", "EST IMPOSSIBLE"], ["Possible", "Impossible"], 1, ("teacher", 0.0),
                       ["Impossible", "10 > 4 + 5"], fig_sides, ["QUEL CÔTÉ VÉRIFIER", "EN PREMIER ?"]),
    "fr_mediane_v2": _fr("short_4_mediane_v2", MATHS, [seg("question", 463.57, 466.95, 420)], (471.0, 420),
                         [seg("zoe starts", 467.05, 467.62, 420), seg("height", 467.62, 469.10, 510),
                          seg("hint", 469.29, 473.30, 420)],
                         ["2 DROITES SUR 3", "SONT DES PIÈGES"], ["Hauteur", "Médiane", "Médiatrice"], 1, ("hint", 2.8),
                         ["La médiane !"], fig_median, ["ET LES DEUX", "AUTRES DROITES ?"]),
    "fr_aire_v2": _fr("short_5_aire_v2", MATHS, [seg("question", 486.45, 490.55, 420)], (495.0, 420),
                      [seg("wrong", 490.70, 493.38, 420), seg("half", 493.60, 494.14, 420),
                       seg("teacher", 494.14, 497.00, 500)],
                      ["6 × 4 = 24 ?", "PAS TOUT À FAIT"], ["24 cm²", "12 cm²", "10 cm²"], 1, ("teacher", 1.3),
                      ["12 cm²", "6 × 4 ÷ 2"], fig_area, ["POURQUOI", "DIVISER PAR 2 ?"]),
    "fr_para1_v2": _fr("para_1_diagonales_v2", PARA, [seg("question", 498.86, 506.34, 420)], (505.0, 420),
                       [seg("gaspard starts", 506.55, 507.10, 420), seg("gaspard", 507.10, 509.28, 405),
                        seg("aicha starts", 509.50, 510.06, 420), seg("aicha", 510.06, 514.08, 420)],
                       ["DEUX DROITES,", "TROIS SUSPECTS"], ["Losange", "Parallélogramme", "Rectangle"], 1, ("aicha", 0.4),
                       ["Parallélogramme"], fig_diagonals, ["ET SI LES DIAGONALES", "SONT AUSSI ÉGALES ?"]),
    "fr_para2_v2": _fr("para_2_angles_v2", PARA, [seg("question", 522.00, 527.70, 420)], (526.0, 420),
                       [seg("louis", 527.82, 532.70, 435), seg("teacher", 532.82, 538.45, 500)],
                       ["UN ANGLE DE 70°", "TROUVE LES 3 AUTRES"], ["70° et 110°", "110° et 70°", "70° et 70°"], 0,
                       ("louis", 4.0), ["C = 70°", "B = 110°"], fig_angles, ["LES 4 ANGLES :", "QUELLE SOMME ?"]),
    "fr_para3_v2": _fr("para_3_carre_v2", PARA, [seg("question", 540.49, 544.85, 420)], (543.5, 420),
                       [seg("kenzo", 545.02, 549.90, 465), seg("teacher", 550.02, 553.65, 500)],
                       ["LA FIGURE", "QUI EN CACHE 3"], ["Rectangle", "Losange", "Carré"], 2, ("kenzo", 3.8),
                       ["Les deux :", "le carré"], fig_square, ["RECTANGLE → CARRÉ :", "QUE MANQUE-T-IL ?"]),
    "fr_para4_v2": _fr("para_4_aire_v2", PARA, [seg("question", 555.62, 561.66, 420)], (569.0, 420),
                       [seg("zoe starts", 561.89, 562.42, 420), seg("zoe", 562.42, 567.00, 510),
                        seg("teacher", 567.22, 571.15, 500)],
                       ["UN DE CES 3 NOMBRES", "EST UN MENTEUR"], ["30 cm²", "18 cm²", "15 cm²"], 1, ("zoe", 1.5),
                       ["6 × 3", "= 18 cm²"], fig_para_area, ["CHAQUE BASE A", "SA HAUTEUR"]),
    "fr_para5_v2": _fr("para_5_unites_v2", PARA, [seg("question", 573.30, 577.65, 420)], (576.0, 420),
                       [seg("heat", 577.78, 580.40, 540), seg("gaspard", 582.46, 585.95, 405),
                        seg("teacher", 585.98, 590.05, 500)],
                       ["3 m² ≠ 30 dm²", "TROUVE L'ERREUR"], ["30 dm²", "300 dm²", "3 000 dm²"], 1, ("teacher", 0.0),
                       ["3 m²", "= 300 dm²"], fig_units, ["ET 2,5 m²", "EN dm² ?"]),
    "fr_humains_v2": _fr("short_6_humains_v2", GEO,
                         [seg("class", 414.36, 417.52, 420), seg("question", 417.52, 420.62, 690)], (419.5, 690),
                         [seg("hand", 420.70, 421.40, 840), seg("gaspard", 421.40, 421.80, 510),
                          seg("millions", 421.80, 422.56, 600), seg("billions", 422.56, 424.16, 690),
                          seg("others", 424.16, 424.92, 420), seg("aicha", 424.92, 426.72, 330)],
                         ["COMBIEN D'HUMAINS", "SUR TERRE ?"], ["8 millions", "800 millions", "8 milliards"], 2,
                         ("billions", 0.0), ["Plus de", "8 milliards"], fig_globe,
                         ["ET EN 1950,", "COMBIEN ÉTIONS-NOUS ?"]),
    "fr_piege_v2": _fr("short_9_piege_v2", GEO, [dict(seg("question", 403.22, 405.05, 690), extra=HIDE)], (404.6, 690),
                       [seg("noe", 405.28, 407.60, 470), seg("correction", 407.76, 411.70, 690),
                        seg("ouch", 411.76, 412.40, 230)],
                       ["ÇA RALENTIT…", "MOINS NOMBREUX ?"], ["Oui", "Non"], 1, ("correction", 0.0),
                       ["Le rythme ralentit,", "le nombre augmente"], fig_curve, ["ET LA BAIGNOIRE", "DANS TOUT ÇA ?"],
                       wait_extra=HIDE),
    "fr_accroissement_v2": _fr("short_10_accroissement_v2", GEO, [seg("question", 428.76, 431.80, 690)], (431.0, 690),
                               [seg("kenzo", 431.96, 437.35, 470), seg("teacher", 437.48, 439.80, 690)],
                               ["ACCROISSEMENT", "NATUREL : C'EST QUOI ?"],
                               ["Naissances\n+ décès", "Naissances\n− décès", "Habitants\npar km²"], 1, ("kenzo", 3.6),
                               ["Naissances", "− décès"], fig_bars, ["ET LE SOLDE", "MIGRATOIRE ?"]),
    "fr_maire_v2": _maire,
    "fr_baignoire_v2": _baignoire,
})


if __name__ == "__main__":
    for key in sys.argv[1:] or SHORTS:
        SHORTS[key]()
