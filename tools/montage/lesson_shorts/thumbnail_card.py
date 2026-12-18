"""Thumbnail of a lesson: a frame of the film, the channel's emblem, the subject, the course name and the grade.

    python thumbnail_card.py <film.mp4> <seconds> <out.jpg> --lang fr --subject MATHÉMATIQUES --title "CALCUL LITTÉRAL" \
        --part "PARTIE 1" --grade 5e

1280x720. The frame is darkened from the left, where the text sits; emblem and colours are the channel's
(creation-studio animation/sets/logo.py, screenplay/channel_cards.py).
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

W, H = 1280, 720
NAVY, GOLD, CREAM = (10, 23, 56), (232, 191, 74), (250, 245, 230)
STUDIO = Path(r"C:\Workspace\creation-studio")


def font(size: int, bold: bool = True):
    from PIL import ImageFont
    for name in ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf") if bold else ("segoeui.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def fit(draw, text: str, max_w: int, size: int, floor: int = 40):
    while size > floor and draw.textlength(text, font=font(size)) > max_w:
        size -= 4
    return font(size)


def emblem(size: int, tmp: Path):
    sys.path.insert(0, str(STUDIO / "core"))
    import chemins
    chemins.install()
    import logo
    from PIL import Image
    return Image.open(logo.make(tmp / "logo.png", size)).convert("RGBA")


def card(film: Path, at: float, out: Path, *, subject: str, title: str, part: str, grade: str, channel: str) -> Path:
    from PIL import Image, ImageDraw
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        frame = tmp / "frame.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", str(film), "-frames:v", "1",
                        "-vf", f"scale={W}:{H}", str(frame)], check=True)
        img = Image.open(frame).convert("RGB")
        shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(shade)
        for x in range(W):                                     # navy veil, opaque on the left, clear on the right
            a = int(240 * max(0.0, 1 - max(0, x - 80) / (W * 0.62)))
            d.line([(x, 0), (x, H)], fill=NAVY + (a,))
        img = Image.alpha_composite(img.convert("RGBA"), shade)
        logo = emblem(220, tmp)
        img.paste(logo, (48, 36), logo)
        d = ImageDraw.Draw(img)
        d.text((290, 78), channel, font=font(40), fill=CREAM)
        d.rectangle((290, 130, 560, 136), fill=GOLD)
        d.text((290, 150), subject, font=font(36), fill=GOLD)
        maxw = 760                                              # the course name, as large as the width allows
        words = title.split()
        lines, cur = [], ""
        for w in words:
            trial = f"{cur} {w}".strip()
            if cur and d.textlength(trial, font=font(112)) > maxw:
                lines.append(cur)
                cur = w
            else:
                cur = trial
        lines.append(cur)
        size = 112
        while size > 56 and any(d.textlength(l, font=font(size)) > maxw for l in lines):
            size -= 4
        y = 290
        for l in lines:
            d.text((58, y), l, font=font(size), fill=CREAM, stroke_width=3, stroke_fill=NAVY)
            y += size + 8
        y += 20
        d.text((62, y), part, font=font(54), fill=GOLD)
        gw = int(d.textlength(grade, font=font(76))) + 64          # the grade, in a gold badge
        d.rounded_rectangle((W - gw - 48, 44, W - 48, 150), radius=26, fill=GOLD, outline=CREAM, width=4)
        d.text((W - gw - 16, 52), grade, font=font(76), fill=NAVY)
        img.convert("RGB").save(out, quality=92)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("film", type=Path)
    ap.add_argument("at", type=float, help="seconds of the frame used as background")
    ap.add_argument("out", type=Path)
    ap.add_argument("--lang", choices=("fr", "en"), default="fr")
    ap.add_argument("--subject", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--part", default="")
    ap.add_argument("--grade", required=True)
    a = ap.parse_args()
    channel = {"fr": "Lumina Académie 3D", "en": "Lumina Academy 3D"}[a.lang]
    card(a.film, a.at, a.out, subject=a.subject, title=a.title, part=a.part, grade=a.grade, channel=channel)
    print(a.out)


if __name__ == "__main__":
    main()
