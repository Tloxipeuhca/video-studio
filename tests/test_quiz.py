import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "montage"))

import editkit as ek  # noqa: E402
import quiz  # noqa: E402
from base import FONT_CANDIDATES  # noqa: E402

needs_font = pytest.mark.skipif(not any(Path(f).is_file() for f in FONT_CANDIDATES), reason="no bold font")

SRT = """1
00:00:10,000 --> 00:00:12,000
Combien ça vaut ?

2
00:00:12,500 --> 00:00:14,000
Une ligne : droite.
"""


def test_word_times_fill_the_cue_and_keep_punctuation_with_its_word():
    times = quiz.word_times((1.0, 3.0, "bout : ça"))
    assert [w for _, _, w in times] == ["bout :", "ça"]
    assert times[0][0] == 1.0 and times[-1][1] == pytest.approx(3.0)


@needs_font
def test_subtitles_follow_the_segments_and_skip_a_freeze(tmp_path):
    (tmp_path / "s.srt").write_text(SRT, encoding="utf-8")
    tl = ek.Timeline([dict(name="a", s=10, e=12), dict(name="stop", s=12, freeze=True, dur=3),
                      dict(name="b", s=12.5, e=14)], default_crop=(0, 0, 100))
    subs = quiz.subtitles(tmp_path / "s.srt", tl)
    assert [round(o["s"], 2) for o in subs][:1] == [0.0]
    assert all(o["e"] <= tl.end("a") + 0.36 or o["s"] >= tl.start("b") for o in subs)
    assert subs[-1]["e"] <= tl.total + 0.36


@needs_font
def test_countdown_and_cards_keep_a_constant_size():
    for anim in (quiz.countdown(5), quiz.choices(["1", "2", "3"], correct=1, reveal=1.0)):
        assert {anim.frame(t).size for t in (0, 0.5, 1.5, 9)} == {anim.size}


def test_cards_need_an_existing_correct_answer():
    with pytest.raises(SystemExit):
        quiz.choices(["1", "2"], correct=4, reveal=1.0)


def test_set_fps_changes_the_length_of_counted_frames():
    ek.set_fps(25)
    try:
        assert ek.Timeline([dict(name="a", s=0, e=1, frames=50)], default_crop=(0, 0, 9)).total == 2.0
    finally:
        ek.set_fps(60)
