import json
import shutil
import subprocess
import sys
import wave
from array import array
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "montage"))

import editkit as ek  # noqa: E402
import effects as fx  # noqa: E402
from base import FONT_CANDIDATES  # noqa: E402

needs_font = pytest.mark.skipif(not any(Path(f).is_file() for f in FONT_CANDIDATES), reason="no bold font")
needs_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="no ffmpeg")
BASE = (140, 0, 360)


def timeline(*segs):
    return ek.Timeline(list(segs), default_crop=BASE)


def test_lerp_is_constant_outside_the_keys():
    keys = [(1.0, 10.0), (3.0, 30.0)]
    assert [fx.lerp(keys, t) for t in (0, 1, 2, 3, 9)] == [10, 10, 20, 30, 30]


def test_transition_overlaps_the_two_segments():
    tl = timeline(dict(name="a", s=0, e=2), dict(name="b", s=2, e=4, transition=("fade", 0.5)))
    assert (tl.start("b"), tl.total) == (1.5, 3.5)


@pytest.mark.parametrize("segs", [
    [dict(name="a", s=0, e=2, transition="fade")],
    [dict(name="a", s=0, e=2), dict(name="b", s=2, e=2.2, transition=("fade", 0.5))],
])
def test_impossible_transition(segs):
    with pytest.raises(SystemExit):
        timeline(*segs)


def test_speed_ramp_has_whole_frames_and_a_group_name():
    tl = timeline(dict(name="a", s=0, e=1), *ek.speed_ramp("r", 10, 11, start=1.0, end=0.25, steps=5))
    parts = tl.by["r"]["parts"]
    assert len(parts) == 5
    assert all(p["dur"] * ek.FPS == pytest.approx(p["frames"]) for p in parts)
    assert [p["speed"] for p in parts] == sorted((p["speed"] for p in parts), reverse=True)
    assert (tl.start("r"), tl.end("r")) == (1.0, tl.total)
    assert tl.at("r", 10) == pytest.approx(1.0)
    assert tl.at("r", 11) == pytest.approx(tl.total)


def test_timeline_export_names_a_speed_ramp_once(tmp_path):
    tl = timeline(dict(name="a", s=0, e=1), *ek.speed_ramp("r", 10, 11, start=1.0, end=0.5, steps=3),
                  dict(name="end", s=12, e=13))
    tl.export(tmp_path / "out.timeline.json")
    data = json.loads((tmp_path / "out.timeline.json").read_text(encoding="utf-8"))
    assert [s["name"] for s in data["segments"]] == ["a", "r", "end"] and data["total"] == tl.total
    assert (data["segments"][1]["start"], data["segments"][1]["end"]) == (1.0, round(tl.end("r"), 3))


def test_point_follows_crop_and_zoom():
    tl = timeline(dict(name="a", s=10, e=12, zoom=ek.push(10, 11, 2.0), zoom_center=(0.5, 0.5)))
    assert tl.point("a", 10, 140, 0) == pytest.approx((0.0, 0, ek.FG_Y))
    assert tl.point("a", 11.5, 320, 180) == pytest.approx((1.5, 540, ek.FG_Y + 540))   # centre stays


def test_zoom_below_one_is_refused():
    with pytest.raises(SystemExit):
        fx.zoom_filter(dict(name="a", s=0, e=1, speed=1.0, zoom=[(0, 0.5)]))


def test_audio_presets_and_raw_filters():
    assert fx.audio_filters(["muffled", "volume=2"]) == [ek.AUDIO_FX["muffled"], "volume=2"]
    with pytest.raises(SystemExit):
        fx.audio_filters("underwatre")


@pytest.mark.parametrize("kind", ["scratch", "trombone", "tinnitus", "bubbles"])
def test_new_sound_effects_are_audible(tmp_path, kind):
    ek.synth_sfx(tmp_path / "s.wav", 3.0, [(0.0, kind, 0.8, {})])
    with wave.open(str(tmp_path / "s.wav"), "rb") as wf:
        pcm = array("h", wf.readframes(wf.getnframes()))
    assert max(pcm) > 3000


@needs_font
def test_animations_keep_a_constant_size():
    img = ek.pill("Boom")
    for anim in (ek.pop(img), ek.stamp(img), ek.pulse(img), ek.gauge("AIR", [(0, 1), (1, 0)]),
                 ek.words("one two three")):
        assert {anim.frame(t).size for t in (0, 0.1, 0.5, 2)} == {anim.size}


@needs_font
def test_pop_keeps_the_nominal_picture_centred():
    img = ek.pill("Boom")
    anim = ek.pop(img)
    assert (anim.width, anim.height) == (img.width, img.height)


def test_arrow_anchor_is_its_tip():
    img = ek.arrow(200, angle=0)
    assert img.info["anchor"] == pytest.approx((img.width / 2 + 100, img.height / 2))


def red_centre(picture):
    """Centre of the saturated red area of the square picture of an output frame."""
    square = picture.convert("RGB").crop((0, ek.FG_Y, ek.FG, ek.FG_Y + ek.FG))
    r, g, b = (c.point(lambda v, high=high: 255 if (v > 150) == high else 0)
               for c, high in zip(square.split(), (True, False, False)))
    mask = Image.composite(r, Image.new("L", square.size), g)
    mask = Image.composite(mask, Image.new("L", square.size), b)
    left, top, right, bottom = mask.getbbox()
    return (left + right) / 2, (top + bottom) / 2 + ek.FG_Y


def duration(video, stream):
    return float(subprocess.run(["ffprobe", "-v", "error", "-select_streams", stream, "-show_entries",
                                 "stream=duration", "-of", "csv=p=0", str(video)],
                                capture_output=True, text=True, check=True).stdout)


@needs_font
@needs_ffmpeg
def test_render_with_every_effect(tmp_path):
    """Full render of a synthetic source: a red square on grey, with a tone."""
    src, out = tmp_path / "src.mp4", tmp_path / "out.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=gray:s=640x360:r=60:d=3",
                    "-f", "lavfi", "-i", "sine=f=440:d=3", "-vf", "drawbox=x=380:y=90:w=40:h=40:color=red:t=fill",
                    "-pix_fmt", "yuv420p", "-shortest", str(src)], check=True)
    tl = timeline(
        dict(name="zoom", s=0.0, e=1.0, zoom=ek.push(0.2, 0.8, 1.8), zoom_center=(0.65, 0.35)),
        *ek.speed_ramp("ramp", 1.0, 1.4, steps=3, shake_at=1.2, audio="echo"),
        ek.replay("replay", 1.0, 1.2, smooth=True, audio="deep", transition=("fade", 0.2)),
        dict(name="rev", s=1.0, e=1.5, reverse=True, motion_blur=3, trail=0.9, audio="underwater"),
        dict(name="end", s=2.0, freeze=True, dur=0.6, zoom=[(0.0, 1.0), (0.4, 1.5)],
             transition=("wipeleft", 0.2)),
    )
    overlays = [
        dict(img=ek.pill("pop"), y=100, s=0.1, e=0.9, anim="pop"),
        dict(img=ek.ring(60, color="#00FF00"), s=0.0, e=1.0, path=[(0.0, 100, 100), (1.0, 900, 300)]),
        dict(img=ek.gauge("AIR", [(0, 1), (0.5, 0)]), y=1520, s=tl.start("replay"), e=tl.total),
        dict(img=ek.words("a b c", per_word=0.1), y=200, s=tl.start("rev"), e=tl.end("rev")),
        dict(img=ek.headline(["END"]), y=1500, s=tl.start("end"), e=tl.total, anim="stamp"),
    ]
    assert ek.render(src, out, tl, overlays, [(0.1, "scratch", 0.3, {})], glitches=[(1.1, 0.1)],
                     loudness=-16, cover_at=tl.total - 0.1)
    assert (tmp_path / "out.timeline.json").is_file()
    assert duration(out, "v:0") == pytest.approx(tl.total, abs=0.05)
    assert duration(out, "a:0") == pytest.approx(tl.total, abs=0.05)

    # the zoomed square is where Timeline.point() says (after the cover frames)
    for src_t in (0.55, 0.95):
        ek.cover(out, src_t, tmp_path / "f.png")
        _, x, y = tl.point("zoom", src_t, 400, 110)
        assert red_centre(Image.open(tmp_path / "f.png")) == pytest.approx((x, y), abs=8)
