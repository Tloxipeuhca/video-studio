"""Quiz effects: countdown, answer cards and subtitles timed from an .srt (see docs/editing.md)."""
from __future__ import annotations

import math
import re
from pathlib import Path

from PIL import Image, ImageDraw

from animations import Anim, words
from base import INK, W, YELLOW, die, font, shadow

GREEN = "#1FA64A"


# =========================================================== Countdown
def countdown(seconds: int = 5, radius: int = 120) -> Anim:
    """Ring emptying around the number of seconds left."""
    m, k = 24, 3                                                    # k: antialiasing factor
    side = 2 * (radius + m)
    fnt = font(int(radius * 1.15) * k)

    def frame(t):
        left = max(0.0, seconds - t)
        img = Image.new("RGBA", (side * k, side * k), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        box = (m * k, m * k, (side - m) * k, (side - m) * k)
        d.ellipse(box, fill=(15, 15, 15, 225))
        if left > 0:
            d.arc(box, -90, -90 + 360 * left / seconds, fill=YELLOW, width=18 * k)
        d.text((side * k / 2, side * k / 2), str(math.ceil(left - 1e-6)), font=fnt, fill="white", anchor="mm")
        return shadow(img.resize((side, side), Image.LANCZOS), blur=8)

    return Anim((side, side), frame, None, (m, m))


# =========================================================== Counter
def counter(rate: float, size: int = 130) -> Anim:
    """A number growing by `rate` per second since the overlay start ("4 births every second")."""
    m, fnt = 30, font(size)
    wide = int(fnt.getlength("0000")) + 2 * m

    def frame(t):
        img = Image.new("RGBA", (wide, int(size * 1.3)), (0, 0, 0, 0))
        ImageDraw.Draw(img).text((wide / 2, img.height / 2), str(int(t * rate + 1e-6)), font=fnt, fill=YELLOW,
                                 anchor="mm", stroke_width=size // 14, stroke_fill="black")
        return shadow(img, blur=10)

    return Anim((wide, int(size * 1.3)), frame, None)


# =========================================================== Answer cards
def choices(labels: list[str], correct: int | None = None, reveal: float | None = None,
            width: int = W - 80, height: int = 150, size: int = 64) -> Anim:
    """Cards A, B, C... side by side. From `reveal` seconds, card `correct` turns green, the others fade."""
    if not labels:
        die("choices(): no answer")
    if reveal is not None and correct not in range(len(labels)):
        die(f"choices(): no card {correct}")
    gap, m = 24, 20
    cw = (width - gap * (len(labels) - 1)) // len(labels)
    letter = font(int(size * 0.55))
    if any("\n" in label for label in labels):                     # two lines: room under the letter
        height += 40
    total = (width + 2 * m, height + 2 * m)
    fitted = []                                                     # a long answer is written smaller
    for label in labels:
        k = size
        while k > 24 and max(font(k).getlength(line) for line in label.split("\n")) > cw - 24:
            k -= 2
        fitted.append(font(k))

    def frame(t):
        shown = reveal is not None and t >= reveal - 1e-6
        img = Image.new("RGBA", total, (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        for i, label in enumerate(labels):
            x = m + i * (cw + gap)
            good = shown and i == correct
            fill = GREEN if good else (255, 255, 255, 120 if shown else 245)
            ink = "white" if good else INK
            d.rounded_rectangle((x, m, x + cw, m + height), radius=28, fill=fill)
            d.text((x + 24, m + 12), chr(ord("A") + i), font=letter, fill=ink, anchor="la")
            d.multiline_text((x + cw / 2, m + height / 2 + 12), label, font=fitted[i], fill=ink, anchor="mm",
                             align="center")
        return shadow(img, blur=10)

    return Anim(total, frame, None if reveal is None else reveal + 0.05, (m, m))


# =========================================================== Subtitles
def read_srt(path: Path) -> list[tuple[float, float, str]]:
    """(start, end, text) of every cue."""
    cues = []
    stamp = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+) --> (\d+):(\d+):(\d+)[,.](\d+)")
    for block in re.split(r"\n\s*\n", Path(path).read_text(encoding="utf-8-sig").replace("\r", "")):
        lines = block.strip().split("\n")
        for n, line in enumerate(lines):
            if found := stamp.search(line):
                v = [int(x) for x in found.groups()]
                start, end = (v[i] * 3600 + v[i + 1] * 60 + v[i + 2] + v[i + 3] / 1000 for i in (0, 4))
                cues.append((start, end, " ".join(lines[n + 1:])))
                break
    return cues


def word_times(cue: tuple[float, float, str]) -> list[tuple[float, float, str]]:
    """(start, end, word): the time of the cue shared between its words according to their length.

    A punctuation mark standing alone (French "bout : ça") stays with the word before it.
    """
    start, end, text = cue
    items: list[str] = []
    for word in text.split():
        if items and not any(c.isalnum() for c in word):
            items[-1] += " " + word
        else:
            items.append(word)
    total = sum(len(w) + 1 for w in items)
    out, t = [], start
    for word in items:
        nxt = t + (end - start) * (len(word) + 1) / total
        out.append((t, nxt, word))
        t = nxt
    return out


def subtitles(srt: Path, tl, y: int = 1250, size: int = 68, max_words: int = 4, hold: float = 0.35) -> list[dict]:
    """Overlays showing what is said, word by word, for every segment of the timeline.

    `srt` follows the source video. A new group starts after `max_words` words, at the end of a
    sentence or after a silence. Frozen and muted segments have no subtitles.
    """
    cues = read_srt(srt)
    said = []                                                       # (output start, output end, word)
    for sg in tl.segs:
        if sg.get("freeze") or sg.get("mute") or sg.get("reverse"):
            continue
        for cue in cues:
            if cue[1] <= sg["s"] or cue[0] >= sg["e"]:
                continue
            for start, end, word in word_times(cue):
                if sg["s"] <= start < sg["e"]:
                    said.append((tl.at(sg["name"], start), tl.at(sg["name"], min(end, sg["e"])), word))
    said.sort()
    groups: list[list] = []
    for item in said:
        last = groups[-1] if groups else None
        if (last is None or len(last) >= max_words or last[-1][2].endswith((".", "!", "?", "…"))
                or item[0] - last[-1][1] > 0.5):
            groups.append([item])
        else:
            last.append(item)
    overlays = []
    for i, group in enumerate(groups):
        s = group[0][0]
        e = group[-1][1] + hold
        if i + 1 < len(groups):
            e = min(e, groups[i + 1][0][0])
        start = group[0][0]
        anim = words(" ".join(w for _, _, w in group), times=[t - start for t, _, _ in group], size=size)
        overlays.append(dict(img=anim, y=y, s=s, e=e))
    return overlays
