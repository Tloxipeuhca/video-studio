"""More Shorts of the geography film: babies, mayor, two quizzes, the bathtub.

    python geo_more.py [name...]      (every Short by default)
"""
from quizzes import GEO, build, ek, main, render, seg, still, title
import quiz

OUTRO = ["LA LEÇON COMPLÈTE", "est sur la chaîne"]
# the two halves of the written answer on the blackboard, left and right of the teacher (crop x = 690)
HIDE = ("split=3[a][b][c];[b]crop=290:110:0:585,boxblur=16:4[l];[c]crop=360:125:720:520,boxblur=16:4[r];"
        "[a][l]overlay=0:585[d];[d][r]overlay=720:520")


def outro(tl):
    return title(OUTRO, tl.start("end"), tl.total, anim="stamp")


def babies():
    tl = ek.Timeline([
        seg("class", 11.78, 15.30, 420), seg("maelys", 15.30, 18.78, 610), seg("class 2", 18.78, 19.54, 420),
        seg("teacher", 19.54, 20.06, 636), seg("class 3", 20.06, 20.82, 420), seg("eight more", 20.82, 22.46, 610),
        seg("class 4", 22.46, 23.78, 420), seg("noe", 23.78, 25.98, 420), still("end", 25.90, 2.0, 420),
    ], default_crop=(420, 0, 1080))
    end = tl.start("end")
    overlays = [
        title(["BÉBÉS NÉS DEPUIS", "le début de ce Short"], 0.0, end, y=100, dy=0),
        dict(img=quiz.counter(4), y=300, s=0.0, e=end),
        outro(tl),
    ]
    render("short_7_bebes", GEO, tl, overlays, [(end, "ding", 0.3, {"f": 1320})])


def mayor():
    wide = 200
    tl = ek.Timeline([
        seg("school", 379.49, 380.28, wide), seg("school 2", 380.28, 382.00, 500), seg("build", 382.00, 382.76, wide),
        seg("noe 1", 382.76, 383.80, 610), seg("homes", 383.80, 384.56, wide), seg("gaspard", 384.56, 385.64, 300),
        seg("too", 385.64, 386.40, wide), seg("noe 2", 386.40, 386.96, 610), seg("aicha starts", 386.96, 388.28, wide),
        seg("aicha", 388.28, 392.68, 490), seg("silence", 392.68, 393.68, wide), seg("second mayor", 393.68, 395.08, 610),
        seg("lesson", 395.84, 399.75, 690), still("end", 399.70, 1.8, 690),
    ], default_crop=(420, 0, 1080))
    lesson, end = tl.start("lesson"), tl.start("end")
    overlays = [
        title(["TU ES LE MAIRE", "Tu fais quoi ?"], 0.0, tl.start("second mayor"), dy=0),
        title(["Tout doit grandir", "avec la population"], lesson, end, anim="pop"),
        outro(tl),
    ]
    render("short_8_maire", GEO, tl, overlays, [(tl.end("second mayor") - 0.2, "trombone", 0.25, {})])


def trap():
    hidden = lambda name, s, e: dict(seg(name, s, e, 690), extra=HIDE)
    build("short_9_piege", GEO, [hidden("question", 401.80, 405.05)], (404.6, 690),
          [seg("noe", 405.28, 407.60, 470), seg("correction", 407.76, 411.70, 690), seg("ouch", 411.76, 412.40, 230)],
          ["ÇA RALENTIT", "Moins nombreux bientôt ?"], ["Oui", "Non"], 1, ("correction", 0.0),
          ["Le rythme ralentit,", "le nombre augmente"], zoom=False, wait_extra=HIDE)


SHORTS = {
    "babies": babies,
    "mayor": mayor,
    "trap": trap,
    "growth": lambda: build(
        "short_10_accroissement", GEO,
        [seg("question", 428.76, 431.80, 690)], (431.0, 690),
        [seg("kenzo", 431.96, 437.35, 470), seg("teacher", 437.48, 439.80, 690)],
        ["ACCROISSEMENT", "naturel : c'est quoi ?"],
        ["Naissances\n+ décès", "Naissances\n− décès", "Habitants\npar km²"], 1, ("kenzo", 3.6),
        ["Naissances", "− décès"], zoom=False),
}


def bathtub():
    tl = ek.Timeline([
        seg("question", 486.12, 489.30, 690), seg("lila", 489.44, 495.40, 160), seg("noe", 495.48, 496.60, 660),
        seg("teacher", 496.68, 498.55, 690), still("end", 498.50, 1.8, 690),
    ], default_crop=(420, 0, 1080))
    overlays = [title(["TOUTE LA LEÇON", "en une seule phrase"], 0.0, tl.start("end"), dy=0), outro(tl)]
    render("short_11_baignoire", GEO, tl, overlays, [(tl.start("noe"), "ding", 0.3, {"f": 1320})])


SHORTS["bathtub"] = bathtub

if __name__ == "__main__":
    main(SHORTS)
