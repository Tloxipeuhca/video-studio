"""Video and audio effects: FFmpeg filter builders and segment helpers (see docs/editing.md).

Nothing here runs FFmpeg, except `normalize_loudness`.
"""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from pathlib import Path

from base import FPS, SR, W, die

# =========================================================== Keyframes


def lerp_expr(keys: list[tuple[float, float]], var: str = "t") -> str:
    """FFmpeg expression interpolating linearly between (time, value) keys, constant outside."""
    keys = sorted(keys, key=lambda k: k[0])
    expr = f"{keys[-1][1]:.5f}"
    for (t0, v0), (t1, v1) in reversed(list(zip(keys, keys[1:]))):
        if t1 - t0 < 1e-6:
            continue
        ramp = f"{v0:.5f}+({v1 - v0:.5f})*(({var})-({t0:.5f}))/{t1 - t0:.5f}"
        expr = f"if(lt({var},{t1:.5f}),{ramp},{expr})"
    if len(keys) > 1:
        expr = f"if(lt({var},{keys[0][0]:.5f}),{keys[0][1]:.5f},{expr})"
    return expr


def lerp(keys: list[tuple[float, float]], t: float) -> float:
    """Same interpolation as lerp_expr, computed in Python."""
    keys = sorted(keys, key=lambda k: k[0])
    if t < keys[0][0]:
        return keys[0][1]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if t < t1:
            return v0 + (v1 - v0) * (t - t0) / (t1 - t0)
    return keys[-1][1]


# =========================================================== Zoom
def local_time(sg: dict, src_t: float) -> float:
    """Time inside the rendered segment for a source time.

    On a freeze frame the source does not move: the value is already a time since the freeze start.
    """
    if sg.get("freeze"):
        return src_t
    off = (sg["e"] - src_t) if sg.get("reverse") else (src_t - sg["s"])
    return off / sg["speed"]


def punch(at: float, factor: float = 1.35, ramp: float = 0.12) -> list[tuple]:
    """Zoom keys of a sudden punch-in starting at source time `at`, `ramp` source seconds long."""
    return [(at, 1.0), (at + ramp, factor)]


def push(s: float, e: float, factor: float = 1.25) -> list[tuple]:
    """Zoom keys of a slow, continuous approach between two source times."""
    return [(s, 1.0), (e, factor)]


def zoom_keys(sg: dict) -> list[tuple[float, float, float, float]]:
    """(local time, factor, centre x, centre y) of a segment, centre as fractions of the picture.

    A key is (time, factor) or (time, factor, x, y); the former uses the segment's zoom_center.
    """
    cx, cy = sg.get("zoom_center", (0.5, 0.5))
    keys = []
    for k in sg.get("zoom") or []:
        t, z = k[0], k[1]
        x, y = (k[2], k[3]) if len(k) > 2 else (cx, cy)
        if z < 1:
            die(f"Segment {sg.get('name')}: zoom factor {z} below 1")
        keys.append((local_time(sg, t), float(z), float(x), float(y)))
    return sorted(keys, key=lambda k: k[0])


def zoom_window(sg: dict, t: float) -> tuple[float, float, float]:
    """(factor, left, top) of the visible window at local time `t`, left/top as fractions."""
    keys = zoom_keys(sg)
    if not keys:
        return 1.0, 0.0, 0.0
    z, cx, cy = (lerp([(k[0], k[i]) for k in keys], t) for i in (1, 2, 3))
    clip = lambda v: min(max(v, 0.0), 1 - 1 / z)  # noqa: E731
    return z, clip(cx - 0.5 / z), clip(cy - 0.5 / z)


def zoom_filter(sg: dict) -> str | None:
    """Sub-pixel zoom of the square picture, frame by frame (no jitter, unlike zoompan)."""
    keys = zoom_keys(sg)
    if not keys:
        return None
    t = f"(on/{FPS})"
    z, cx, cy = (lerp_expr([(k[0], k[i]) for k in keys], t) for i in (1, 2, 3))
    left = f"clip(({cx})-0.5/({z}),0,1-1/({z}))*W"
    top = f"clip(({cy})-0.5/({z}),0,1-1/({z}))*H"
    right, bottom = f"{left}+W/({z})", f"{top}+H/({z})"
    corners = [(left, top), (right, top), (left, bottom), (right, bottom)]
    args = ":".join(f"x{i}='{x}':y{i}='{y}'" for i, (x, y) in enumerate(corners))
    return f"perspective={args}:interpolation=cubic:sense=source:eval=frame"


# =========================================================== Motion
def motion_filters(sg: dict) -> list[str]:
    """motion_blur: number of frames mixed together. trail: persistence (0-1) of the bright areas."""
    out = []
    if sg.get("motion_blur"):
        out.append(f"tmix=frames={int(sg['motion_blur'])}")
    if sg.get("trail"):
        out.append(f"lagfun=decay={sg['trail']}:planes=1")
    return out


def retime_filter(sg: dict) -> str:
    """Back to a constant frame rate after the speed change.

    smooth=True computes the missing frames of a slow motion from the movement (slow to render,
    may distort fast moving objects).
    """
    if sg.get("smooth") and sg["speed"] < 1:
        return f"minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
    return f"fps={FPS}"


def speed_ramp(name: str, s: float, e: float, start: float = 1.0, end: float = 0.3, steps: int = 6,
               **keys) -> list[dict]:
    """Segments whose speed goes progressively from `start` to `end` between source times s and e.

    Use as `*ek.speed_ramp(...)` in the timeline; `name` then designates the whole ramp.
    The other keys (crop, zoom, audio...) apply to every part.
    """
    if steps < 2:
        die(f"Speed ramp {name}: at least 2 steps")
    transition = keys.pop("transition", None)
    parts, chunk = [], (e - s) / steps
    for i in range(steps):
        speed = start * (end / start) ** (i / (steps - 1))
        frames = max(1, round(chunk / speed * FPS))     # whole frames: no audio/video drift
        a, b = s + i * chunk, s + (i + 1) * chunk
        parts.append(dict(keys, name=f"{name}.{i}", group=name, s=a, e=b, frames=frames,
                          speed=chunk * FPS / frames))
    if transition:
        parts[0]["transition"] = transition
    return parts


def replay(name: str, s: float, e: float, speed: float = 0.4, factor: float = 1.5,
           center: tuple[float, float] = (0.5, 0.5), **keys) -> dict:
    """Segment showing a moment again: slower and slowly zooming on `center`."""
    seg = dict(name=name, s=s, e=e, speed=speed, zoom=push(s, e, factor), zoom_center=center)
    seg.update(keys)
    return seg


# =========================================================== Audio
AUDIO_FX = {
    "underwater": "lowpass=f=450,lowpass=f=450,aecho=0.8:0.7:40:0.3,volume=1.6",
    "muffled": "lowpass=f=900,volume=1.2",
    "echo": "aecho=0.8:0.8:180|360:0.45|0.25",
    "phone": "highpass=f=400,lowpass=f=3000,volume=1.4",
    "deep": f"asetrate={int(SR * 0.72)},aresample={SR},atempo={1 / 0.72:.5f}",   # lower voice, same length
}


def audio_filters(spec) -> list[str]:
    """spec: preset name, raw FFmpeg audio filter, or a list of both."""
    if not spec:
        return []
    out = []
    for item in [spec] if isinstance(spec, str) else spec:
        if item in AUDIO_FX:
            out.append(AUDIO_FX[item])
        elif "=" in item:
            out.append(item)
        else:
            die(f"Unknown audio effect '{item}' (presets: {', '.join(AUDIO_FX)})")
    return out


# =========================================================== Glitch
_BANDS = [(560, 50, 60), (860, 90, -45), (1220, 40, 35)]     # (top, height, horizontal shift)


def glitch_chains(glitches: list[tuple], src: str, dst: str) -> list[str]:
    """Graph chains distorting the picture during each (time, duration): colours, noise, torn bands."""
    on = "+".join(f"between(t,{t:.3f},{t + d:.3f})" for t, d in glitches)
    en = f"enable='{on}'"
    n = len(_BANDS)
    chains = [f"{src}chromashift=cbh=-24:crh=24:crv=6:{en},noise=alls=36:allf=t:{en},"
              f"split={n + 1}[gl0]" + "".join(f"[gs{i}]" for i in range(n))]
    for i, (top, height, shift) in enumerate(_BANDS):
        chains.append(f"[gs{i}]crop={W}:{height}:0:{top}[gb{i}]")
        out = dst if i == n - 1 else f"[gl{i + 1}]"
        chains.append(f"[gl{i}][gb{i}]overlay=x={shift}:y={top}:{en}{out}")
    return chains


# =========================================================== Transitions
def transition_of(sg: dict) -> tuple[str, float] | None:
    """transition: xfade name (0.3 s) or (name, duration), between the previous segment and this one."""
    tr = sg.get("transition")
    if not tr:
        return None
    return (tr, 0.3) if isinstance(tr, str) else (tr[0], float(tr[1]))


def join_chains(segs: list[dict]) -> tuple[list[str], list[str]]:
    """Chains assembling the segments when some have a transition; outputs [vjoin] and [ajoin].

    Consecutive segments without transition are cut together, then the blocks are cross-faded.
    """
    blocks: list[list[int]] = []
    for i, sg in enumerate(segs):
        if i == 0 or transition_of(sg):
            blocks.append([])
        blocks[-1].append(i)
    v, a = [], []
    for b, idx in enumerate(blocks):
        vin = "".join(f"[{i}:v]" for i in idx)
        ain = "".join(f"[{i}:a]" for i in idx)
        last = len(blocks) == 1
        vcat = f"concat=n={len(idx)}:v=1:a=0," if len(idx) > 1 else ""
        acat = f"concat=n={len(idx)}:v=0:a=1" if len(idx) > 1 else "anull"
        v.append(f"{vin}{vcat}fps={FPS},settb=AVTB{'[vjoin]' if last else f'[vb{b}]'}")
        a.append(f"{ain}{acat}{'[ajoin]' if last else f'[ab{b}]'}")
    vcur, acur = "[vb0]", "[ab0]"
    for b in range(1, len(blocks)):
        first = segs[blocks[b][0]]
        name, d = transition_of(first) or ("fade", 0.0)
        last = b == len(blocks) - 1
        vnext, anext = ("[vjoin]", "[ajoin]") if last else (f"[vx{b}]", f"[ax{b}]")
        v.append(f"{vcur}[vb{b}]xfade=transition={name}:duration={d:.4f}:offset={first['t0']:.4f}{vnext}")
        a.append(f"{acur}[ab{b}]acrossfade=d={d:.4f}{anext}")
        vcur, acur = vnext, anext
    return v, a


# =========================================================== Loudness
def normalize_loudness(video: Path, out: Path, target: float = -14.0):
    """Two-pass EBU R128 normalization of the sound to `target` LUFS; the picture is copied."""
    base = f"loudnorm=I={target}:TP=-1.5:LRA=11"
    log = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(video), "-vn",
                          "-af", f"{base}:print_format=json", "-f", "null", "-"],
                         capture_output=True, text=True, check=True).stderr
    m = json.loads(re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", log)[-1])
    if not math.isfinite(float(m["input_i"])):                    # silent track: nothing to adjust
        shutil.copy(video, out)
        return
    length = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                             "stream=duration", "-of", "csv=p=0", str(video)],
                            capture_output=True, text=True, check=True).stdout.strip()
    af = (f"{base}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:"
          f"measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,aresample={SR},"
          f"atrim=end={length}")                             # loudnorm pads the end of the track
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(video),
                    "-map", "0:v", "-map", "0:a", "-c:v", "copy", "-af", af,
                    "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "2",
                    "-movflags", "+faststart", str(out)], check=True)

