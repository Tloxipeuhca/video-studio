#!/usr/bin/env python3
"""editkit - small toolkit shared by the per-video editing scripts.

A video script describes its edit as data (segments of the source, text overlays, sound effects)
and calls `render()`. The toolkit takes care of the FFmpeg graph:

  - segments: trim, speed change, reverse (VHS "rewind" look), freeze frame, shake, crop
  - automatic HDR (PQ / HLG) to SDR tone mapping when the source is HDR
  - vertical 1080x1920 layout: square picture over a blurred copy of itself
  - text overlays (series banner, headline, speech bubbles, tags) drawn with Pillow, emoji included
  - white flashes, synthesized sound effects mixed with the source audio
  - zoom, speed ramp, smooth slow motion, replay, motion blur and trails (effects.py)
  - transitions, glitches, per-segment sound effects, loudness normalization (effects.py)
  - animated overlays: pop, stamp, pulse, ring, arrow, gauge, word-by-word text (animations.py)
  - final check of the output (codec, size, duration)

Every effect is optional and described in docs/editing.md.

Requirements: ffmpeg/ffprobe in PATH (with zscale for HDR sources), Pillow.
"""
from __future__ import annotations

import json
import math
import random
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from array import array
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import effects as fx  # noqa: E402
from animations import ANIMS, Anim, arrow, gauge, pop, pulse, ring, stamp, words  # noqa: E402,F401
from base import ACCENT, FG, FG_Y, FPS, H, INK, RED, SR, W, YELLOW, die, font  # noqa: E402,F401
from base import shadow as _shadow  # noqa: E402
from effects import AUDIO_FX, normalize_loudness, punch, push, replay, speed_ramp  # noqa: E402,F401

ROOT = Path(__file__).resolve().parents[2]
EMOJI_DIR = ROOT / "assets" / "emoji"

SAFE_BOTTOM = int(H * 0.80)         # keep text above the platforms' buttons
COVER_TOP = (H - W * 4 // 3) // 2   # profile grids keep only the centred 3:4 area of a cover frame
COVER_FRAMES = FPS // 2             # cover held 0.5 s at the start: with 50 ms TikTok skipped past it


def set_fps(fps: int) -> None:
    """Frame rate of the output (60 by default). Call it before building the Timeline.

    Use the rate of the source when it does not divide 60, so that no picture is shown longer than another.
    """
    global FPS, COVER_FRAMES
    FPS = fx.FPS = fps
    COVER_FRAMES = fps // 2


# =========================================================== Timeline
class Timeline:
    """Ordered list of source segments, placed one after the other on the output.

    Segment keys: name, s, e (source seconds), speed (default 1), crop (x, y, side) in source pixels,
    reverse, freeze (with dur), shake_at (source second), mute, extra (video filter), and the effects
    zoom, zoom_center, smooth, motion_blur, trail, audio, transition (see docs/editing.md).
    """

    def __init__(self, segs: list[dict], default_crop: tuple[int, int, int]):
        t = 0.0
        self.segs = []
        self.by = {}
        for sg in segs:
            sg = dict(sg)
            sg.setdefault("speed", 1.0)
            sg.setdefault("crop", default_crop)
            if sg.get("frames"):
                sg["dur"] = sg["frames"] / FPS
            elif not sg.get("freeze"):
                sg["dur"] = (sg["e"] - sg["s"]) / sg["speed"]
            tr = fx.transition_of(sg)
            if tr:
                if not self.segs:
                    die(f"Segment {sg['name']}: no transition possible on the first segment")
                if not 0 < tr[1] < min(sg["dur"], self.segs[-1]["dur"]):
                    die(f"Segment {sg['name']}: transition longer than the segments it joins")
                t -= tr[1]                          # both segments are visible during the transition
            sg["t0"], sg["t1"] = t, t + sg["dur"]
            t = sg["t1"]
            self.segs.append(sg)
            self.by[sg["name"]] = sg
            if sg.get("group"):                     # speed ramp: the group name covers all its parts
                g = self.by.setdefault(sg["group"], dict(name=sg["group"], t0=sg["t0"], parts=[]))
                g["parts"].append(sg)
                g["t1"] = sg["t1"]
        self.total = round(t, 4)

    def start(self, name): return self.by[name]["t0"]
    def end(self, name): return self.by[name]["t1"]

    def _segment(self, name: str, src_t: float) -> dict:
        sg = self.by[name]
        if "parts" in sg:
            return next((p for p in sg["parts"] if src_t < p["e"]), sg["parts"][-1])
        return sg

    def at(self, name: str, src_t: float) -> float:
        """Output time of a source time inside a segment."""
        sg = self._segment(name, src_t)
        if sg.get("freeze"):
            return sg["t0"]
        return sg["t0"] + fx.local_time(sg, src_t)

    def point(self, name: str, src_t: float, x: float, y: float) -> tuple[float, float, float]:
        """(output time, X, Y) on the output video of the source pixel (x, y) at source time src_t.

        Takes the crop and the zoom into account (not the shake). The result is a key of the `path`
        of an overlay. On a freeze frame, src_t is the time since the freeze start.
        """
        sg = self._segment(name, src_t)
        cx, cy, side = sg["crop"]
        local = fx.local_time(sg, src_t)
        z, left, top = fx.zoom_window(sg, local)
        return (sg["t0"] + local, ((x - cx) / side - left) * z * FG, ((y - cy) / side - top) * z * FG + FG_Y)

    def describe(self):
        for s in self.segs:
            kind = "freeze" if s.get("freeze") else f"x{s['speed']:g}" + (" rev" if s.get("reverse") else "")
            used = [k for k in ("zoom", "smooth", "motion_blur", "trail", "audio", "transition") if s.get(k)]
            src = f"{s['s']:.2f}" + ("" if s.get("freeze") else f"-{s['e']:.2f}")
            print(f"  {s['name']:10s} {s['t0']:6.2f} -> {s['t1']:6.2f} s   source {src:>15s}  {kind}"
                  + (f"  [{', '.join(used)}]" if used else ""))
        print(f"  total {self.total:.2f} s")

    def export(self, path: Path) -> None:
        """Names and output times of the segments, read by the statistics to say where viewers leave.

        The parts of a speed ramp count as one segment, under the name of the ramp.
        """
        spans: dict[str, tuple[float, float]] = {}
        for sg in self.segs:
            name = sg.get("group") or sg["name"]
            start, _ = spans.get(name, (sg["t0"], None))
            spans[name] = (start, sg["t1"])
        segments = [{"name": n, "start": round(s, 3), "end": round(e, 3)} for n, (s, e) in spans.items()]
        path.write_text(json.dumps({"total": self.total, "segments": segments}, ensure_ascii=False, indent=1),
                        encoding="utf-8")


# =========================================================== Pictures (Pillow)
def _emoji(name, size):
    p = EMOJI_DIR / f"{name}.png"
    return Image.open(p).convert("RGBA").resize((size, size), Image.LANCZOS) if p.is_file() else None


def _parse(line):
    """A line is a list of ("t", text, colour) or ("e", emoji_name). A plain string is white text."""
    return [("t", line, "white")] if isinstance(line, str) else line


def _line_w(line, fnt, esz):
    return sum((esz if (EMOJI_DIR / f"{it[1]}.png").is_file() else 0) if it[0] == "e"
               else fnt.getlength(it[1]) for it in line)


def _draw_lines(img, lines, fnt, esz, cx, y0, lh, stroke=0):
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        x = cx - _line_w(line, fnt, esz) / 2
        ym = y0 + i * lh + lh / 2
        for it in line:
            if it[0] == "e":
                em = _emoji(it[1], esz)
                if em:
                    img.alpha_composite(em, (int(x), int(ym - esz / 2)))
                    x += esz
            else:
                d.text((x, ym), it[1], font=fnt, fill=it[2], anchor="lm",
                       stroke_width=stroke, stroke_fill="black")
                x += fnt.getlength(it[1])


def headline(lines, size=92, max_w=W - 60):
    """Big outlined text (hook, punchline). Shrinks itself to fit max_w."""
    lines = [_parse(l) for l in lines]
    while True:
        fnt, esz, lh = font(size), int(size * 1.08), int(size * 1.2)
        tw = max(_line_w(l, fnt, esz) for l in lines)
        if tw + 60 <= max_w or size < 40:
            break
        size -= 4
    pad = 30
    img = Image.new("RGBA", (int(tw) + 2 * pad + 20, lh * len(lines) + 2 * pad), (0, 0, 0, 0))
    _draw_lines(img, lines, fnt, esz, img.width / 2, pad, lh, stroke=max(6, size // 11))
    return _shadow(img, blur=12)


def pill(text, size=46, fill=(229, 32, 46, 235), fg="white", pad_x=34, height=None):
    """Rounded label: series banner, tags, call to action."""
    fnt = font(size)
    h = height or int(size * 1.9)
    w = int(fnt.getlength(text)) + 2 * pad_x
    img = Image.new("RGBA", (w + 30, h + 30), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((15, 15, 15 + w, 15 + h), radius=h // 2 - 4, fill=fill)
    d.text((15 + w / 2, 15 + h / 2), text, font=fnt, fill=fg, anchor="mm")
    return _shadow(img, blur=8, offset=(0, 4), opacity=140)


def bubble(lines, size=56):
    """White speech bubble with a tail on top."""
    lines = [_parse(l) if not isinstance(l, str) else [("t", l, INK)] for l in lines]
    fnt, esz, lh = font(size), int(size * 1.15), int(size * 1.32)
    padx, pady, r, tail, m = 40, 24, 38, 28, 24
    bw = int(max(_line_w(l, fnt, esz) for l in lines)) + 2 * padx
    bh = lh * len(lines) + 2 * pady
    img = Image.new("RGBA", (bw + 2 * m, bh + tail + 2 * m), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    top = m + tail
    d.rounded_rectangle((m, top, m + bw, top + bh), radius=r, fill="white")
    cx = m + bw / 2
    d.polygon([(cx - 26, top + 2), (cx + 26, top + 2), (cx, m)], fill="white")
    _draw_lines(img, lines, fnt, esz, cx, top + pady, lh)
    return _shadow(img, blur=10, opacity=150)


def _arrows(wide, narrow):
    """The large triangle when the font has it (DejaVu), otherwise the one Arial also has."""
    return wide if "DejaVu" in font(54).getname()[0] else narrow


def rewind_tag():
    return pill(_arrows("◀", "◄") * 2 + " REWIND", size=54, fill=(220, 20, 40, 230), height=96)


def replay_tag():
    return pill(_arrows("▶", "►") * 2 + " REPLAY", size=54, fill=(20, 20, 20, 225), height=96)


def end_card(banner, punch, cta, s, e):
    """Overlays of the closing screen, used as the cover: all text inside the 3:4 area."""
    return [dict(img=banner, y=COVER_TOP, s=s, e=e, dy=0),
            dict(img=punch, y=COVER_TOP + banner.height - 20, s=s, e=e, dy=-40),
            dict(img=cta, y=SAFE_BOTTOM - 150, s=s + 0.25, e=e, dy=30)]


# =========================================================== Sound effects
def synth_sfx(path, total, events, seed=42):
    """events: (time, kind, gain, kwargs).

    Kinds: ding, boom, whoosh, click, pop, thump, splash, drone, scratch, trombone, tinnitus, bubbles.
    """
    n = int(total * SR)
    buf = [0.0] * n
    rnd = random.Random(seed)

    def add(t0, samples, gain):
        i0 = int(t0 * SR)
        for k, v in enumerate(samples):
            j = i0 + k
            if 0 <= j < n:
                buf[j] += v * gain

    def ding(f, dur=0.45):
        return [min(1, k / SR / 0.004) * math.exp(-7 * k / SR) *
                (math.sin(2 * math.pi * f * k / SR) + 0.35 * math.sin(4 * math.pi * f * k / SR))
                for k in range(int(dur * SR))]

    def boom(dur=1.3):
        out, ph, y = [], 0.0, 0.0
        for k in range(int(dur * SR)):
            t = k / SR
            ph += 2 * math.pi * (42 + 85 * math.exp(-5 * t)) / SR
            nz = 0.0
            if t < 0.09:
                y += 0.25 * (rnd.uniform(-1, 1) - y)
                nz = y * 2.2 * (1 - t / 0.09)
            out.append(math.tanh(1.8 * (min(1, t / 0.003) * math.exp(-3.2 * t) * math.sin(ph) + nz)))
        return out

    def whoosh(dur=0.5, f0=300, f1=4000):
        out, y = [], 0.0
        for k in range(int(dur * SR)):
            p = k / SR / dur
            fc = f0 + (f1 - f0) * math.sin(math.pi * p)
            y += (1 - math.exp(-2 * math.pi * fc / SR)) * (rnd.uniform(-1, 1) - y)
            out.append(y * math.sin(math.pi * p) ** 2 * 2.0)
        return out

    def click():
        out, prev = [], 0.0
        for k in range(int(0.12 * SR)):
            t, x = k / SR, rnd.uniform(-1, 1)
            hp, prev = x - prev, x
            out.append(hp * (math.exp(-120 * t) + (math.exp(-120 * (t - 0.06)) if t > 0.06 else 0)) * 0.8)
        return out

    def pop():
        out, ph = [], 0.0
        for k in range(int(0.09 * SR)):
            t = k / SR
            ph += 2 * math.pi * (500 + 9000 * t) / SR
            out.append(math.sin(ph) * math.exp(-35 * t))
        return out

    def thump(f=55, dur=0.35):
        """Heartbeat-like low thump."""
        out, ph = [], 0.0
        for k in range(int(dur * SR)):
            t = k / SR
            ph += 2 * math.pi * f * (1 + 0.6 * math.exp(-20 * t)) / SR
            out.append(math.sin(ph) * min(1, t / 0.005) * math.exp(-12 * t))
        return out

    def splash(dur=0.7):
        out, y = [], 0.0
        for k in range(int(dur * SR)):
            t = k / SR
            y += 0.35 * (rnd.uniform(-1, 1) - y)
            out.append(y * 2.5 * min(1, t / 0.01) * math.exp(-5 * t))
        return out

    def drone(f=46, dur=2.0):
        """Low rising tension tone."""
        out, ph = [], 0.0
        for k in range(int(dur * SR)):
            t = k / SR
            ph += 2 * math.pi * f * (1 + 0.15 * t / dur) / SR
            env = min(1, t / (dur * 0.6)) * min(1, (dur - t) / 0.05)
            out.append(env * (math.sin(ph) + 0.4 * math.sin(2 * ph)) * 0.7)
        return out

    def scratch(dur=0.5):
        """Record scratch: the needle goes back and forth."""
        out, ph, y = [], 0.0, 0.0
        for k in range(int(dur * SR)):
            p = k / SR / dur
            sweep = abs(math.sin(math.pi * 3 * p))
            ph += (120 + 1100 * sweep) / SR
            y += 0.3 * (rnd.uniform(-1, 1) - y)
            out.append(((ph % 1.0 - 0.5) * 0.9 + y) * sweep ** 0.5 * (1 - p ** 4))
        return out

    def trombone(f=233.0, note=0.34, last=0.95):
        """Sad trombone: four falling notes, the last one long and trembling."""
        out = []
        for i in range(4):
            dur, ph, y = last if i == 3 else note, 0.0, 0.0
            base = f * 2 ** (-i / 12)
            for k in range(int(dur * SR)):
                t = k / SR
                wobble = 0.025 * math.sin(2 * math.pi * 6 * t) * min(1, t / 0.3) if i == 3 else 0.0
                ph = (ph + base * (1 + wobble) / SR) % 1.0
                cut = 350 + 1500 * min(1, t / 0.09) * math.exp(-2.5 * t)    # "wah" opening
                y += (1 - math.exp(-2 * math.pi * cut / SR)) * ((2 * ph - 1) - y)
                out.append(y * min(1, t / 0.03) * min(1, (dur - t) / 0.06))
        return out

    def tinnitus(f=6200, dur=2.0):
        """Ringing ears after a blow."""
        return [min(1, k / SR / 0.02) * math.exp(-2.2 * k / SR) * min(1, (dur - k / SR) / 0.1) * 0.5 *
                (math.sin(2 * math.pi * f * k / SR) + math.sin(2 * math.pi * (f + 27) * k / SR))
                for k in range(int(dur * SR))]

    def bubbles(dur=1.5, rate=11):
        """Air bubbles rising under water."""
        out = [0.0] * int(dur * SR)
        for _ in range(max(1, int(dur * rate))):
            i0, f0 = int(rnd.uniform(0, dur) * SR), rnd.uniform(250, 900)
            length, level, ph = int(rnd.uniform(0.03, 0.09) * SR), rnd.uniform(0.3, 0.8), 0.0
            for k in range(min(length, len(out) - i0)):
                p = k / length
                ph += 2 * math.pi * f0 * (1 + 0.8 * p) / SR
                out[i0 + k] += math.sin(ph) * math.sin(math.pi * p) * level
        return out

    gen = dict(ding=ding, boom=boom, whoosh=whoosh, click=click, pop=pop, thump=thump,
               splash=splash, drone=drone, scratch=scratch, trombone=trombone, tinnitus=tinnitus,
               bubbles=bubbles)
    for t0, kind, gain, kw in events:
        add(t0, gen[kind](**kw), gain)

    pcm = array("h", (int(max(-1.0, min(1.0, v)) * 32000) for v in buf for _ in (0, 1)))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


# =========================================================== FFmpeg
def _probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json",
                          str(path)], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def _filter_script_opt():
    """-filter_complex_script was removed in FFmpeg 8; -/filter_complex exists since FFmpeg 7."""
    out = subprocess.run(["ffmpeg", "-hide_banner", "-version"], capture_output=True, text=True).stdout
    m = re.search(r"ffmpeg version n?(\d+)", out)
    return "-/filter_complex" if m and int(m.group(1)) >= 7 else "-filter_complex_script"


TONEMAP = ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
           "tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p")


def _crop(crop, shake_t=None):
    x, y, s = crop
    if shake_t is None:
        return f"crop={s}:{s}:{x}:{y}"
    dx = f"{x}+if(gte(t,{shake_t:.3f}),24*sin(2*PI*21*t)*exp(-5*(t-{shake_t:.3f})),0)"
    dy = f"{y}+if(gte(t,{shake_t:.3f}),18*cos(2*PI*17*t)*exp(-5*(t-{shake_t:.3f})),0)"
    return f"crop=w={s}:h={s}:x='{dx}':y='{dy}'"


def _atempo(speed):
    out, sp = [], speed
    while sp > 2.0:
        out.append("atempo=2.0"); sp /= 2.0
    while sp < 0.5:
        out.append("atempo=0.5"); sp /= 0.5
    if abs(sp - 1.0) > 1e-6:
        out.append(f"atempo={sp:.5f}")
    return out


def _render_segment(src, sg, hdr, has_audio, path):
    """Render one segment to an intermediate 1080x1080 file (fast, near-lossless)."""
    tm = f",{TONEMAP}" if hdr else ""
    scale = f"scale={FG}:{FG}:flags=lanczos,setsar=1"
    pre = 0.5 if sg["s"] >= 0.5 else sg["s"]          # seek a little before for an exact trim
    s0 = pre
    if sg.get("freeze"):
        span = pre + 0.2
        vf = (f"fps={FPS},trim=start={s0:.4f}:end={s0 + 0.04:.4f},setpts=PTS-STARTPTS,fps={FPS},"
              f"{_crop(sg['crop'])}{tm},{scale},tpad=stop_mode=clone:stop_duration={sg['dur'] + 0.2},"
              f"trim=end={sg['dur']:.4f},setpts=PTS-STARTPTS")
        if not sg.get("plain"):                       # the frozen picture is marked, unless plain=True
            vf += ",eq=contrast=1.12:saturation=1.35,vignette=PI/4"
        vf += "".join(f",{f}" for f in [fx.zoom_filter(sg), *fx.motion_filters(sg)] if f)
        if sg.get("extra"):
            vf += "," + sg["extra"]
        af = None
    else:
        span = pre + (sg["e"] - sg["s"]) + 0.2
        e0 = s0 + sg["e"] - sg["s"]
        shake = (sg["shake_at"] - sg["s"]) if "shake_at" in sg else None
        vf = (f"fps={FPS},trim=start={s0:.4f}:end={e0:.4f},setpts=PTS-STARTPTS,"
              f"{_crop(sg['crop'], shake)}{tm},{scale},setpts=PTS/{sg['speed']},{fx.retime_filter(sg)}")
        if sg.get("reverse"):
            vf += ",reverse,setpts=PTS-STARTPTS,hue=s=0.25,eq=contrast=1.2,rgbashift=rh=-8:bh=8,noise=alls=28:allf=t"
        vf += "".join(f",{f}" for f in [fx.zoom_filter(sg), *fx.motion_filters(sg)] if f)
        if sg.get("extra"):
            vf += "," + sg["extra"]
        af = None
        if has_audio and not sg.get("mute"):
            af = ",".join([f"aresample={SR}", f"atrim=start={s0:.4f}:end={e0:.4f}", "asetpts=PTS-STARTPTS"]
                          + (["areverse"] if sg.get("reverse") else []) + _atempo(sg["speed"])
                          + fx.audio_filters(sg.get("audio")))
    limit = f"end_frame={sg['frames']}" if sg.get("frames") else f"end={sg['dur']:.4f}"
    vf += f",tpad=stop_mode=clone:stop_duration=0.5,trim={limit}"
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
           "-ss", f"{sg['s'] - pre:.4f}", "-t", f"{span:.4f}", "-i", str(src)]
    if af is None:
        cmd += ["-f", "lavfi", "-t", f"{sg['dur']:.4f}", "-i", f"anullsrc=r={SR}:cl=stereo"]
        amap, af = "1:a", "anull"
    else:
        amap = "0:a"
    af += f",apad=whole_dur={sg['dur']:.4f},atrim=end={sg['dur']:.4f}"
    cmd += ["-vf", vf, "-af", af, "-map", "0:v", "-map", amap,
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10", "-pix_fmt", "yuv420p",
            "-c:a", "pcm_s16le", "-ar", str(SR), "-ac", "2", str(path)]
    subprocess.run(cmd, check=True)


def cover_first(video: Path, t: float, out: Path, crf: int = 20):
    """Re-encode `video` with its frame at time `t` also shown as the very first frames.

    Platforms propose the first frame as cover, so no image has to be uploaded separately.
    The duration does not change and the audio is copied.
    """
    graph = (f"[1:v]trim=end_frame=1,setpts=PTS-STARTPTS[c];"
             f"[0:v][c]overlay=0:0:format=yuv420:enable='lt(n,{COVER_FRAMES})'[v]")
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(video),
                    "-ss", f"{t:.3f}", "-i", str(video), "-filter_complex", graph, "-map", "[v]", "-map", "0:a",
                    "-c:v", "libx264", "-profile:v", "high", "-preset", "veryfast", "-crf", str(crf),
                    "-pix_fmt", "yuv420p", "-r", str(FPS), "-g", str(FPS * 2),
                    "-c:a", "copy", "-movflags", "+faststart", str(out)], check=True)


def _overlay_chain(k, index, ov, total, tmp):
    """Prepare the pictures of overlay `k`, FFmpeg input `index`.

    Returns (input arguments, filter chain of the input, x expression, y expression, start, end).
    """
    s, e, fd = ov["s"], min(ov["e"], total), ov.get("fade", 0.10)
    img = ov["img"]
    if ov.get("anim"):
        if ov["anim"] not in ANIMS:
            die(f"Unknown overlay animation '{ov['anim']}' ({', '.join(ANIMS)})")
        img = ANIMS[ov["anim"]](img)
    chain = f"[{index}:v]format=rgba"
    if isinstance(img, Anim):
        folder = tmp / f"ov{k}"
        folder.mkdir()
        span = e - s if img.duration is None else min(img.duration, e - s)
        count = max(1, math.ceil(span * FPS - 1e-6) + (0 if img.duration is None else 1))
        for i in range(count):
            img.frame(i / FPS).save(folder / f"{i:05d}.png", compress_level=1)
        args = ["-framerate", str(FPS), "-i", str(folder / "%05d.png")]
        hold = max(0.0, e - s - count / FPS) + 0.1             # the last picture stays until the end
        chain += f",tpad=stop_mode=clone:stop_duration={hold:.4f},setpts=PTS+{round(s * FPS) / FPS:.6f}/TB"
        if "fade" in ov:                                       # no fade-in unless asked: it moves already
            chain += f",fade=t=in:st={s:.3f}:d={fd}:alpha=1"
        pad, anchor, dy = img.pad, img.anchor, ov.get("dy", 0)
    else:
        img.save(tmp / f"ov{k}.png")
        args = ["-loop", "1", "-framerate", str(FPS), "-t", f"{total}", "-i", str(tmp / f"ov{k}.png")]
        chain += f",fade=t=in:st={s:.3f}:d={fd}:alpha=1"
        pad, dy = (0, 0), ov.get("dy", 50)
        anchor = img.info.get("anchor") or (img.width / 2, img.height / 2)
    if e < total - 0.01:
        chain += f",fade=t=out:st={e - fd:.3f}:d={fd}:alpha=1"

    if ov.get("path"):                      # the anchor follows the (time, X, Y) keys
        px, py = (fx.lerp_expr([(key[0], key[i]) for key in ov["path"]]) for i in (1, 2))
        x = f"({px})-{anchor[0] + pad[0]:.1f}"
        y = f"({py})-{anchor[1] + pad[1]:.1f}"
    else:
        x = ov.get("x", "(W-w)/2")
        if pad[0] and "x" in ov:
            x = f"({x})-{pad[0]}"
        y = f"({ov['y']})-{pad[1]}" if pad[1] else str(ov["y"])
        if dy:
            y += f"+{dy}*pow(max(0,1-(t-{s:.3f})/0.18),2)"
    return args, chain, x, y, s, e


def render(src: Path, out: Path, tl: Timeline, overlays: list[dict], sfx: list[tuple],
           flashes: list[tuple] = (), grade: str = "eq=contrast=1.06:saturation=1.15",
           game_volume: float = 1.4, crf: int = 20, cover_at: float | None = None,
           glitches: list[tuple] = (), loudness: float | None = None):
    """overlays: dict(img=PIL.Image or Anim, s, e, y, x="(W-w)/2", dy=50 slide-in, fade=0.10,
    anim="pop"|"stamp"|"pulse", path=[(t, X, Y), ...] instead of x/y)
    flashes: (time, opacity, duration). glitches: (time, duration).
    cover_at: output time of the frame to repeat as first frame (see cover_first).
    The segment times are written next to the video (<name>.timeline.json, see Timeline.export).
    loudness: target in LUFS (-14 suits the platforms); None keeps the mix as it is.
    Each segment is rendered on its own first (low memory), then assembled with the overlays."""
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            die(f"{tool} not found in PATH")
    if not src.is_file():
        die(f"Source not found: {src}")
    info = _probe(src)
    vs = next(s for s in info["streams"] if s["codec_type"] == "video")
    hdr = vs.get("color_transfer") in ("smpte2084", "arib-std-b67")
    has_audio = any(s["codec_type"] == "audio" for s in info["streams"])
    print(f"Source: {src.name}  {vs['width']}x{vs['height']}  HDR={'yes' if hdr else 'no'}")
    tl.describe()
    total, segs, n = tl.total, tl.segs, len(tl.segs)

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for i, sg in enumerate(segs):
            print(f"  rendering segment {i + 1}/{n} ({sg['name']})", flush=True)
            _render_segment(src, sg, hdr, has_audio, tmp / f"seg{i}.mkv")

        no = 1 + n                       # first overlay input index (0..n-1 segments, n = sfx)
        v, a = [], []
        if any(fx.transition_of(sg) for sg in segs):
            v_join, a_join = fx.join_chains(segs)
            v += v_join
            a += a_join
            vhead, ahead = "[vjoin]", "[ajoin]"
        else:
            vhead = "".join(f"[{i}:v]" for i in range(n)) + f"concat=n={n}:v=1:a=0,"
            ahead = "".join(f"[{i}:a]" for i in range(n)) + f"concat=n={n}:v=0:a=1,"
        v.append(f"{vhead}fps={FPS},{grade},"
                 f"tpad=stop_mode=clone:stop_duration=0.3,trim=end={total},split=2[fga][fgb]")
        v.append("[fgb]scale=480:480,crop=270:480,boxblur=10:2,scale=1080:1920,"
                 "eq=brightness=-0.18:saturation=1.15,setsar=1[bg]")
        v.append(f"[bg][fga]overlay=0:{FG_Y}[base0]")
        fl = ",".join(f"drawbox=x=0:y=0:w=iw:h=ih:color=white@{op}:t=fill:enable='between(t,{t:.3f},{t + d:.3f})'"
                      for t, op, d in flashes) or "null"
        if glitches:
            v.append(f"[base0]{fl}[flashed]")
            v += fx.glitch_chains(glitches, "[flashed]", "[base]")
        else:
            v.append(f"[base0]{fl}[base]")

        cur, inputs = "[base]", []
        for k, ov in enumerate(overlays):
            args, chain, x, y, s, e = _overlay_chain(k, no + k, ov, total, tmp)
            inputs += args
            v.append(f"{chain}[o{k}]")
            nxt = f"[c{k}]" if k < len(overlays) - 1 else "[vout]"
            v.append(f"{cur}[o{k}]overlay=x='{x}':y='{y}':enable='between(t,{s:.3f},{e:.3f})'{nxt}")
            cur = nxt
        if not overlays:
            v.append("[base]null[vout]")

        a.append(f"{ahead}apad,atrim=end={total},volume={game_volume}[game]")
        a.append(f"[game][{n}:a]amix=inputs=2:duration=first:dropout_transition=0,volume=2,"
                 f"alimiter=limit=0.85:level=false,afade=t=in:d=0.02,"
                 f"afade=t=out:st={total - 0.15:.3f}:d=0.15[aout]")

        synth_sfx(tmp / "sfx.wav", total, sfx)
        graph = tmp / "graph.txt"
        graph.write_text(";\n".join(v + a), encoding="utf-8")
        out.parent.mkdir(parents=True, exist_ok=True)
        if "--keep-graph" in sys.argv:
            shutil.copy(graph, out.with_suffix(".graph.txt"))

        post = cover_at is not None or loudness is not None
        assembled = tmp / "assembled.mp4" if post else out
        cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning", "-stats"]
        for i in range(n):
            cmd += ["-i", str(tmp / f"seg{i}.mkv")]
        cmd += ["-i", str(tmp / "sfx.wav")] + inputs
        cmd += [_filter_script_opt(), str(graph), "-map", "[vout]", "-map", "[aout]",
                "-c:v", "libx264", "-profile:v", "high", "-preset", "veryfast",
                "-crf", str(crf if cover_at is None else 12),      # near-lossless if encoded again
                "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
                "-color_trc", "bt709", "-r", str(FPS), "-g", str(FPS * 2),
                "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "2",
                "-t", f"{total}", "-movflags", "+faststart", str(assembled)]
        print("  assembling", flush=True)
        subprocess.run(cmd, check=True)
        if loudness is not None:
            print(f"  normalizing the sound to {loudness:g} LUFS", flush=True)
            normalized = tmp / "normalized.mp4" if cover_at is not None else out
            fx.normalize_loudness(assembled, normalized, loudness)
            assembled = normalized
        if cover_at is not None:
            print("  adding the cover as first frame", flush=True)
            cover_first(assembled, cover_at, out, crf)

    info = _probe(out)
    vo = next(s for s in info["streams"] if s["codec_type"] == "video")
    au = [s for s in info["streams"] if s["codec_type"] == "audio"]
    dur = float(info["format"]["duration"])
    ok = (vo["codec_name"] == "h264" and (vo["width"], vo["height"]) == (W, H) and au
          and abs(dur - total) < 0.05)
    print(f"\nCheck: {vo['codec_name']} {vo['width']}x{vo['height']} {vo['r_frame_rate']} | "
          f"audio={[x['codec_name'] for x in au]} | {dur:.2f} s | "
          f"{out.stat().st_size / 1e6:.1f} MB -> {'OK' if ok else 'FAILED'}")
    tl.export(out.with_suffix(".timeline.json"))
    return ok


def cover(video: Path, t: float, out: Path):
    """Extract one frame as the reference cover image."""
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video),
                    "-frames:v", "1", "-q:v", "2", str(out)], check=True)
