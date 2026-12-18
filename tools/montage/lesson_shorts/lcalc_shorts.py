"""Shorts of "Mathématiques 5e 05" (calcul littéral, partie 1; égalités et équations, partie 2), français et anglais.

The moments are not typed in: each one is a line of the script (scene, number), and its time in the film is read from
the creation-lumina project (life.json for the lines, video_godot.txt for where each scene starts in the film).

    python lcalc_shorts.py [name...]      (every Short by default)
"""
import json
import re
import subprocess
import sys
from pathlib import Path

import lesson_shorts as ls
from lesson_shorts import CB, CG, CR, CY, figure, hooked, story, tx
from quizzes import ROOT, ek, seg, title

import quiz as _quiz  # noqa: E402

_subtitles = _quiz.subtitles


def _subtitles_until_loop(path, tl, **kw):
    """No subtitle over the closing question: the subtitles stop where the picture goes back to the first one."""
    found = _subtitles(path, tl, **kw)
    try:
        stop = tl.start("back")
    except Exception:
        return found
    kept = []
    for o in found:
        if o["s"] >= stop:
            continue
        kept.append(dict(o, e=min(o["e"], stop)))
    return kept


_quiz.subtitles = _subtitles_until_loop

PROJECT = ROOT.parent / "creation-lumina" / "instances" / "maths-5e-05" / "videos"
FILMS = {                     # key -> (project folder, name of the film in video-studio\videos)
    "p1fr": ("partie-1/fr", "2026-12-18_edu-maths-5e-05-p1"),
    "p1en": ("partie-1/en", "2026-12-18_edu-maths-5e-05-p1-en"),
    "p2fr": ("partie-2/fr", "2026-12-18_edu-maths-5e-05-p2"),
    "p2en": ("partie-2/en", "2026-12-18_edu-maths-5e-05-p2-en"),
}
GEN = "g002"
_CACHE = {}


def _dur(f):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                          "csv=p=0", str(f)], text=True))


def lines(key):
    """{(scene, number): (start, end, speaker, text)} in seconds of the film."""
    if key in _CACHE:
        return _CACHE[key]
    vdir = PROJECT / FILMS[key][0]
    fab = vdir / "_fabrication"
    files = [x.split("'")[1] for x in (vdir / "6_videos" / "godot" / GEN / "video_godot.txt").read_text("utf-8").splitlines()
             if x.startswith("file")]
    starts, acc = {}, 0.0
    for f in files:
        m = re.match(r"\d+_(\w+?)_\d+m", Path(f).name)
        if m:
            starts.setdefault(m[1], acc)
        acc += _dur(f)
    script = json.loads((fab / "script.json").read_text("utf-8"))["scenes"]
    life = json.loads((fab / "life.json").read_text("utf-8"))["scenes"]
    out = {}
    for s, x in zip(script, life):
        t = starts[s["id"]]
        for item in x["lines"]:
            out[(s["id"], item["i"])] = (t + item["t0"], t + item["t1"], item["who"], s["repliques"][item["i"]]["texte"])
    _CACHE[key] = out
    return out


def film_seg(key, name, first, last=None, x=420, lead=0.12, tail=0.08):
    """A segment from the start of a line to the end of another one (the voice is cut in the pauses)."""
    a = lines(key)[first]
    b = lines(key)[last or first]
    return seg(name, round(a[0] - lead, 2), round(b[1] + tail, 2), x)


def at(key, line, k=0.0):
    return lines(key)[line][0] + k


# ------------------------------------------------------------------------------------------ figures
def fig_lines(spec, size=(960, 700)):
    """spec: [(text, y, size, colour, appears at u)] -> a function (hold=None) -> Anim."""
    def make(hold=None):
        def draw(d, u):
            for text, y, sz, fill, u0 in spec:
                tx(d, (size[0] / 2, y), text, u, u0, size=sz, fill=fill)
        return figure(draw, size=size, hold=hold)
    return make


def fig_number(lang):
    w = {"fr": ["Pense à un nombre", "+ 5", "× 2", "− 10", "Résultat : 14"],
         "en": ["Think of a number", "+ 5", "× 2", "− 10", "Result: 14"]}[lang]
    return fig_lines([(w[0], 90, 70, "white", -1), (w[1], 220, 110, CY, -1), (w[2], 350, 110, CB, 0.2),
                      (w[3], 480, 110, CG, 0.28), (w[4], 620, 84, CR, 0.4)])


def fig_expr(top, bottom=None, third=None):
    spec = [(top, 250, 150, "white", -1), ("= ?", 470, 130, CR, 0.2)]
    if bottom:
        spec = [(top, 250, 150, "white", -1), (bottom, 470, 100, CY, 0.15)]
    if third:
        spec.append((third, 600, 70, CG, 0.3))
    return fig_lines(spec)


# ------------------------------------------------------------------------------------------ the Shorts
T = {                                   # words that change with the language
    "fr": dict(turn="", full="LA LEÇON COMPLÈTE"),
    "en": dict(turn="", full="THE FULL LESSON"),
}


def quiz_short(key, out, q, wait, answers, hook, labels, correct, reveal, why, fig, end_q):
    """q: list of line ids of the question (one segment each), wait: seconds after the last one is said,
    answers: [(name, first line, last line or None)], reveal: (answer name, seconds after its start)."""
    lang = key[-2:]
    qsegs = [film_seg(key, f"q{i}", ln) for i, ln in enumerate(q)]
    last = lines(key)[q[-1]]
    asegs = [film_seg(key, name, a, b) for name, a, b in answers]
    hooked(out, FILMS[key][1], qsegs, (round(last[1] - 0.2, 2), 420), asegs, hook, labels, correct, reveal, why, fig,
           end_q, lang=lang)


def short_number(key):
    lang = key[-2:]
    L = lambda i: (("S01", i))
    segs = [film_seg(key, "question", ("S01", 0), ("S01", 1), x=520), film_seg(key, "gaspard", ("S01", 2), None, x=520),
            film_seg(key, "reveal", ("S01", 3), None, x=520), film_seg(key, "oh", ("S01", 4), ("S01", 5), x=520)]
    hook = {"fr": ["PENSE À UN NOMBRE", "JE LE DEVINE"], "en": ["THINK OF A NUMBER", "I WILL GUESS IT"]}[lang]
    end_q = {"fr": ["COMMENT IL A", "DEVINÉ ?"], "en": ["HOW DID HE", "GUESS IT?"]}[lang]
    story(f"lc_p1_{lang}_1_number", FILMS[key][1], segs, "reveal", hook, fig_number(lang), end_q, lang=lang)


def short_simplify(key):
    lang = key[-2:]
    quiz_short(
        key, f"lc_p1_{lang}_2_simplify", [("S16", 0)], 0, [("ines", ("S16", 1), ("S16", 2))],
        {"fr": ["SIMPLIFIE", "5 × y × 2"], "en": ["SIMPLIFY", "5 × y × 2"]}[lang],
        ["7y", "10y", "52y"], 1, ("ines", 0.3), ["10y", "5 × 2 = 10"], fig_expr("5 × y × 2"),
        {"fr": ["ET 5y + 2y,", "ÇA FAIT QUOI ?"], "en": ["AND 5y + 2y,", "WHAT IS THAT?"]}[lang])


def short_expand(key):
    lang = key[-2:]
    quiz_short(
        key, f"lc_p1_{lang}_3_expand", [("S17", 0)], 0,
        [("gaspard", ("S17", 1), None), ("aicha", ("S17", 2), None)],
        {"fr": ["DÉVELOPPE", "4 × (x + 7)"], "en": ["EXPAND", "4 × (x + 7)"]}[lang],
        ["4x + 7", "11x", "4x + 28"], 2, ("aicha", 3.2), ["4x + 28", "4 × 7 = 28"], fig_expr("4(x + 7)"),
        {"fr": ["POURQUOI LE 4", "TOUCHE LE 7 ?"], "en": ["WHY DOES THE 4", "TOUCH THE 7?"]}[lang])


def short_factor(key):
    lang = key[-2:]
    quiz_short(
        key, f"lc_p1_{lang}_4_factor", [("S18", 0)], 0, [("louis", ("S18", 1), ("S18", 2))],
        {"fr": ["FACTORISE", "6x + 18"], "en": ["FACTOR", "6x + 18"]}[lang],
        ["6(x + 3)", "6(x + 18)", "x(6 + 18)"], 0, ("louis", 4.2), ["6(x + 3)", "18 = 6 × 3"], fig_expr("6x + 18"),
        {"fr": ["COMMENT VÉRIFIER", "SON RÉSULTAT ?"], "en": ["HOW DO YOU CHECK", "YOUR ANSWER?"]}[lang])


def short_square(key):
    lang = key[-2:]
    quiz_short(
        key, f"lc_p1_{lang}_5_square", [("S15", 0)], 0, [("teacher", ("S15", 1), ("S15", 2))],
        {"fr": ["a = 3", "a² vaut combien ?"], "en": ["a = 3", "WHAT IS a² ?"]}[lang],
        ["6", "9", "3"], 1, ("teacher", 3.6), ["a² = 3 × 3", "= 9, pas 6"], fig_expr("a = 3", "a² = ?"),
        {"fr": ["ET « 3a »,", "ÇA VEUT DIRE QUOI ?"], "en": ["AND “3a”,", "WHAT DOES IT MEAN?"]}[lang])


def short_minus(key):
    lang = key[-2:]
    quiz_short(
        key, f"lc_p2_{lang}_1_minus", [("S12", 0)], 0, [("zoe", ("S12", 1), ("S12", 2))],
        {"fr": ["20 − x = 8", "x vaut combien ?"], "en": ["20 − x = 8", "WHAT IS x ?"]}[lang],
        ["x = 28", "x = 8", "x = 12"], 2, ("zoe", 0.3), ["x = 12", "20 − 12 = 8"], fig_expr("20 − x = 8"),
        {"fr": ["ET SI C'ÉTAIT", "x − 9 = 16 ?"], "en": ["WHAT IF IT WERE", "x − 9 = 16?"]}[lang])


def short_test(key):
    lang = key[-2:]
    quiz_short(
        key, f"lc_p2_{lang}_2_test", [("S13", 0)], 0,
        [("left", ("S13", 1), None), ("right", ("S13", 3), None), ("done", ("S13", 5), None)],
        {"fr": ["x = 3 EST-IL", "SOLUTION ?"], "en": ["IS x = 3", "A SOLUTION?"]}[lang],
        {"fr": ["Oui", "Non"], "en": ["Yes", "No"]}[lang], 0, ("done", 1.0), {"fr": ["11 = 11", "3 est solution"], "en": ["11 = 11", "3 is a solution"]}[lang],
        fig_expr("2x + 5 = 4x − 1", "x = 3 ?"),
        {"fr": ["ET SI LES DEUX CÔTÉS", "SONT DIFFÉRENTS ?"], "en": ["WHAT IF THE TWO SIDES", "DIFFER?"]}[lang])


def short_divide(key):
    lang = key[-2:]
    quiz_short(
        key, f"lc_p2_{lang}_3_divide", [("S14", 0)], 0,
        [("gaspard", ("S14", 1), None), ("aicha", ("S14", 2), None), ("teacher", ("S14", 4), ("S14", 5))],
        {"fr": ["7x = 42", "x vaut combien ?"], "en": ["7x = 42", "WHAT IS x ?"]}[lang],
        ["x = 35", "x = 6", "x = 49"], 1, ("teacher", 2.3), ["x = 42 ÷ 7", "= 6"], fig_expr("7x = 42"),
        {"fr": ["QUELLE OPÉRATION", "ANNULE UN « × » ?"], "en": ["WHICH OPERATION", "UNDOES A “×”?"]}[lang])


def short_plus(key):
    lang = key[-2:]
    quiz_short(
        key, f"lc_p2_{lang}_4_plus", [("S15", 0)], 0, [("kenzo", ("S15", 1), None), ("teacher", ("S15", 2), ("S15", 3))],
        {"fr": ["x − 9 = 16", "x vaut combien ?"], "en": ["x − 9 = 16", "WHAT IS x ?"]}[lang],
        ["x = 25", "x = 7", "x = 16"], 0, ("teacher", 1.8), ["x = 16 + 9", "= 25"], fig_expr("x − 9 = 16"),
        {"fr": ["ET AVEC", "x + 9 = 16 ?"], "en": ["AND WITH", "x + 9 = 16?"]}[lang])


def short_mystery(key):
    lang = key[-2:]
    quiz_short(
        key, f"lc_p2_{lang}_5_mystery", [("S16", 0), ("S16", 1)], 0,
        [("lila", ("S16", 2), None), ("lila2", ("S16", 4), None), ("teacher", ("S16", 7), None)],
        {"fr": ["+ 8 = 21", "QUEL EST CE NOMBRE ?"], "en": ["+ 8 = 21", "WHICH NUMBER?"]}[lang],
        ["29", "21", "13"], 2, ("lila2", 2.5), ["x + 8 = 21", "x = 13"], fig_expr("? + 8 = 21"),
        {"fr": ["UNE ÉQUATION,", "C'EST QUOI ?"], "en": ["WHAT EXACTLY IS", "AN EQUATION?"]}[lang])


SHORTS = {}
for _k, _fs in (("p1", (short_number, short_simplify, short_expand, short_factor, short_square)),
                ("p2", (short_minus, short_test, short_divide, short_plus, short_mystery))):
    for _l in ("fr", "en"):
        for _f in _fs:
            SHORTS[f"{_k}{_l}_{_f.__name__[6:]}"] = (lambda f=_f, k=_k + _l: f(k))

if __name__ == "__main__":
    ek.set_fps(25)
    for name in sys.argv[1:] or SHORTS:
        SHORTS[name]()
