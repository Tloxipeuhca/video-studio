"""Quiz Shorts cut from the films "Les triangles" (maths) and "La croissance démographique" (geography).

    python quizzes.py [name...]      (every Short by default)
"""
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "montage"))
import editkit as ek  # noqa: E402
import quiz  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "output"
MATHS, GEO = "2026-12-11_edu-maths-5e-10", "2026-11-30_edu-geo-5e-01"
BOARD = "crop=470:230:725:335,scale=900:-1:flags=lanczos"          # blackboard of the maths film


PARA = "parallelogrammes"                     # not exported yet: the film is read in creation-lumina
PARA_EN = "parallelograms"                  # the same lesson in English, read in creation-lumina
TEXTS = {
    "fr": {"turn": "À toi !", "outro": ["LA LEÇON COMPLÈTE", "est sur la chaîne"]},
    "en": {"turn": "Your turn!", "outro": ["THE FULL LESSON", "is on the channel"]},
}


def film(name, suffix):
    if name == PARA:
        if suffix == ".srt":
            return Path(__file__).resolve().parent / "parallelogrammes_g006.srt"
        return (ROOT.parent / "creation-lumina" / "instances" / "maths-5e-11" / "videos" / "cours" / "fr" / "6_videos" / "godot"
                / "g006" / "video_godot.mp4")
    if name == PARA_EN:
        if suffix == ".srt":
            return Path(__file__).resolve().parent / "parallelogrammes_en_g005.srt"
        return (ROOT.parent / "creation-lumina" / "instances" / "maths-5e-11" / "videos" / "cours" / "en" / "6_videos" / "godot"
                / "g005" / "video_godot.mp4")
    return ROOT / "videos" / name / "output" / (name + suffix)


def board(name, at):
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "board.png"
        subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{at}", "-i", str(film(name, ".mp4")), "-frames:v", "1",
                        "-vf", BOARD, str(png)], check=True)
        return Image.open(png).convert("RGBA")


def seg(name, s, e, x):
    return dict(name=name, s=s, e=e, crop=(x, 0, 1080))


def still(name, s, dur, x, **kw):
    return dict(name=name, s=s, freeze=True, dur=dur, plain=True, crop=(x, 0, 1080), **kw)


def title(lines, s, e, y=110, **kw):
    return dict(img=ek.headline(lines, size=84), y=y, s=s, e=e, **kw)


def build(out, source, question, wait, answer, hook, labels, correct, reveal, why, inset=None, zoom=True, lang="fr",
          wait_extra=None):
    """question and answer are lists of segments, wait is (source time of the still, crop x).

    reveal: (name of an answer segment, seconds after its start).
    """
    sx = dict(zoom=[(0.0, 1.8), (3.0, 1.9)], zoom_center=(0.5, 0.42)) if zoom else {}
    last = answer[-1]
    if wait_extra:                                                  # something of the picture to hide
        sx["extra"] = wait_extra
    tail = still("end", last["e"] - 0.05, 2.0, last["crop"][0])
    tl = ek.Timeline(question + [still("your turn", wait[0], 3.0, wait[1], **sx)] + answer + [tail],
                     default_crop=(420, 0, 1080))
    stop, first, end = tl.start("your turn"), tl.start(answer[0]["name"]), tl.start("end")
    shown = tl.start(reveal[0]) + reveal[1]
    overlays = [
        title(hook, 0.0, stop, dy=0),
        dict(img=quiz.countdown(3), y=115, s=stop, e=first),
        dict(img=ek.pill(TEXTS[lang]["turn"], size=60, height=110), y=430, s=stop, e=first, anim="pop"),
        dict(img=quiz.choices(labels), y=1520, s=stop, e=first),
        dict(img=quiz.choices(labels, correct=correct, reveal=shown - first), y=170, s=first, e=end),
        dict(img=ek.headline(why, size=80), y=1500, s=shown, e=tl.total, anim="pop"),
        title(TEXTS[lang]["outro"], end, tl.total, anim="stamp"),
    ]
    if inset is not None:
        overlays.append(dict(img=board(source, inset), y=425, s=0.0, e=stop, dy=0))
    sfx = [(stop + i, "click", 0.7, {}) for i in range(3)] + [(shown, "ding", 0.35, {"f": 1320})]
    render(out, source, tl, overlays, sfx)


def render(out, source, tl, overlays, sfx):
    overlays += quiz.subtitles(film(source, ".srt"), tl, y=1300)
    ek.render(film(source, ".mp4"), OUT / f"{out}.mp4", tl, overlays, sfx, grade="null", game_volume=1.0,
              loudness=-14, crf=18)


def gaspard():
    tl = ek.Timeline([
        seg("question", 412.85, 416.30, 420),
        dict(seg("board", 416.30, 420.20, 420), zoom=[(416.30, 1.0), (417.30, 1.8)], zoom_center=(0.5, 0.42)),
        seg("gaspard", 420.69, 421.22, 420),
        seg("forty two", 421.22, 423.66, 330),
        seg("birds", 423.92, 426.40, 400),
        seg("missed", 436.20, 438.60, 500),
        still("end", 438.50, 1.5, 500),
    ], default_crop=(420, 0, 1080))
    answer, wrong, end = tl.start("gaspard"), tl.start("missed"), tl.start("end")
    overlays = [
        title(["IL MANQUE UN ANGLE", "Tu le trouves ?"], 0.0, answer, dy=0),
        dict(img=board(MATHS, 420.2), y=425, s=0.0, e=tl.start("board"), dy=0),
        title(["Gaspard", "a la réponse !"], answer, wrong, anim="pop"),
        title(["C'était 55°", "180 − 90 − 35"], wrong, end, anim="pop"),
        title(["LA LEÇON COMPLÈTE", "est sur la chaîne"], end, tl.total, anim="stamp"),
    ]
    render("short_2_gaspard", MATHS, tl, overlays, [(tl.start("birds"), "scratch", 0.3, {})])


SHORTS = {
    "gaspard": gaspard,
    "sides": lambda: build(
        "short_3_cotes", MATHS,
        [seg("question", 440.62, 445.45, 420)], (444.5, 420),
        [seg("kenzo", 445.62, 450.40, 435), seg("teacher", 450.46, 455.85, 500)],
        ["4, 5 ET 10 CM", "Un triangle ?"], ["Possible", "Impossible"], 1, ("teacher", 0.0),
        ["Impossible", "10 > 4 + 5"], inset=444.5),
    "median": lambda: build(
        "short_4_mediane", MATHS,
        [seg("question", 462.30, 466.95, 420)], (471.0, 420),
        [seg("zoe starts", 467.05, 467.62, 420), seg("height", 467.62, 469.10, 510),
         seg("hint", 469.29, 473.30, 420)],
        ["MÊME AIRE", "Quelle droite ?"], ["Hauteur", "Médiane", "Médiatrice"], 1, ("hint", 2.8),
        ["La médiane !"], inset=471.0),
    "area": lambda: build(
        "short_5_aire", MATHS,
        [seg("question", 485.34, 490.55, 420)], (495.0, 420),
        [seg("wrong", 490.70, 493.38, 420), seg("half", 493.60, 494.14, 420), seg("teacher", 494.14, 497.00, 500)],
        ["BASE 6, HAUTEUR 4", "Quelle aire ?"], ["24 cm²", "12 cm²", "10 cm²"], 1, ("teacher", 1.3),
        ["12 cm²", "6 × 4 ÷ 2"], inset=495.0),
    "humans": lambda: build(
        "short_6_humains", GEO,
        [seg("class", 414.36, 417.52, 420), seg("question", 417.52, 420.62, 690)], (419.5, 690),
        [seg("hand", 420.70, 421.40, 840), seg("gaspard", 421.40, 421.80, 510), seg("millions", 421.80, 422.56, 600),
         seg("billions", 422.56, 424.16, 690), seg("others", 424.16, 424.92, 420), seg("aicha", 424.92, 426.72, 330)],
        ["COMBIEN D'HUMAINS", "sur Terre ?"], ["8 millions", "800 millions", "8 milliards"], 2, ("billions", 0.0),
        ["Plus de", "8 milliards"], zoom=False),
}


def main(shorts):
    ek.set_fps(25)
    for key in sys.argv[1:] or shorts:
        shorts[key]()


if __name__ == "__main__":
    main(SHORTS)
