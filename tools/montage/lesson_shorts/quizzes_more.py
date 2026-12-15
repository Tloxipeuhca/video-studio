"""Quiz Shorts of the English triangles film and of the French parallelograms film.

    python quizzes_more.py [name...]      (every Short by default)
"""
from quizzes import MATHS, PARA, PARA_EN, board, build, ek, main, render, seg, still, title

EN = MATHS + "-en"


def angle_en(name, out, answer, hook, labels_shown):
    build(out, EN, [seg("question", 403.10, 406.74, 420),
                    dict(seg("board", 406.74, 410.31, 420), zoom=[(406.74, 1.0), (407.74, 1.8)],
                         zoom_center=(0.5, 0.42))],
          (410.2, 420), answer, hook, ["45°", "55°", "65°"], 1, labels_shown, ["55°", "180 − 90 − 35"],
          lang="en")


def gaspard_en():
    tl = ek.Timeline([
        seg("question", 403.10, 406.74, 420),
        dict(seg("board", 406.74, 410.31, 420), zoom=[(406.74, 1.0), (407.74, 1.8)], zoom_center=(0.5, 0.42)),
        seg("gaspard", 410.56, 411.10, 420),
        seg("forty two", 411.10, 413.58, 270),
        seg("birds", 413.82, 415.02, 390),
        seg("scream", 415.02, 416.60, 330),
        seg("missed", 424.60, 426.85, 500),
        still("end", 426.75, 1.5, 500),
    ], default_crop=(420, 0, 1080))
    answer, wrong, end = tl.start("gaspard"), tl.start("missed"), tl.start("end")
    overlays = [
        title(["ONE ANGLE IS MISSING", "Can you find it?"], 0.0, answer, dy=0),
        dict(img=board(EN, 410.2), y=425, s=0.0, e=tl.start("board"), dy=0),
        title(["Gaspard", "has the answer!"], answer, wrong, anim="pop"),
        title(["It was 55°", "180 − 90 − 35"], wrong, end, anim="pop"),
        title(["THE FULL LESSON", "is on the channel"], end, tl.total, anim="stamp"),
    ]
    render("en_2_gaspard", EN, tl, overlays, [(tl.start("birds"), "scratch", 0.3, {})])


SHORTS = {
    "en_angle": lambda: angle_en(
        "angle", "en_1_angle",
        [seg("starts", 419.45, 419.98, 420), seg("answer", 419.98, 423.00, 300)],
        ["3 SECONDS", "One angle is missing"], ("answer", 0.4)),
    "en_gaspard": gaspard_en,
    "en_sides": lambda: build(
        "en_3_sides", EN,
        [seg("question", 428.86, 433.68, 420)], (433.0, 420),
        [seg("kenzo", 433.89, 438.30, 435), seg("teacher", 438.38, 443.70, 500)],
        ["4, 5 AND 10 CM", "A triangle?"], ["Possible", "Impossible"], 1, ("teacher", 0.0),
        ["Impossible", "10 > 4 + 5"], inset=433.0, lang="en"),
    "en_median": lambda: build(
        "en_4_median", EN,
        [seg("question", 449.98, 454.45, 420)], (459.0, 420),
        [seg("zoe starts", 454.62, 455.18, 420), seg("altitude", 455.18, 456.34, 510),
         seg("hint", 456.57, 461.25, 420)],
        ["SAME AREA", "Which line?"], ["Altitude", "Median", "Bisector"], 1, ("hint", 2.8),
        ["The median!"], inset=459.0, lang="en"),
    "en_area": lambda: build(
        "en_5_area", EN,
        [seg("question", 471.30, 476.10, 420)], (481.5, 420),
        [seg("wrong", 476.30, 479.34, 420), seg("half", 479.55, 480.10, 420), seg("teacher", 480.10, 483.14, 500)],
        ["BASE 6, HEIGHT 4", "What area?"], ["24 cm²", "12 cm²", "10 cm²"], 1, ("teacher", 1.3),
        ["12 cm²", "6 × 4 ÷ 2"], inset=481.5, lang="en"),
    "para_diagonals": lambda: build(
        "para_1_diagonales", PARA,
        [seg("question", 498.86, 506.34, 420)], (505.0, 420),
        [seg("gaspard starts", 506.55, 507.10, 420), seg("gaspard", 507.10, 509.28, 405),
         seg("aicha starts", 509.50, 510.06, 420), seg("aicha", 510.06, 514.08, 420)],
        ["MÊME MILIEU", "Quelle figure ?"], ["Losange", "Parallélogramme", "Rectangle"], 1, ("aicha", 0.4),
        ["Parallélogramme"], inset=505.0),
    "para_angles": lambda: build(
        "para_2_angles", PARA,
        [seg("question", 520.66, 527.70, 420)], (526.0, 420),
        [seg("louis", 527.82, 532.70, 435), seg("teacher", 532.82, 538.45, 500)],
        ["UN ANGLE DE 70°", "Et les autres ?"], ["70° et 110°", "110° et 70°", "70° et 70°"], 0, ("louis", 4.0),
        ["C = 70°", "B = 110°"], inset=526.0),
    "para_square": lambda: build(
        "para_3_carre", PARA,
        [seg("question", 539.50, 544.85, 420)], (543.5, 420),
        [seg("kenzo", 545.02, 549.90, 465), seg("teacher", 550.02, 553.65, 500)],
        ["DIAGONALES ÉGALES", "et perpendiculaires ?"], ["Rectangle", "Losange", "Carré"], 2, ("kenzo", 3.8),
        ["Les deux :", "le carré"], inset=543.5),
    "para_trap": lambda: build(
        "para_4_aire", PARA,
        [seg("question", 555.62, 561.66, 420)], (569.0, 420),
        [seg("zoe starts", 561.89, 562.42, 420), seg("zoe", 562.42, 567.00, 510),
         seg("teacher", 567.22, 571.15, 500)],
        ["BASE 6, HAUTEUR 3", "côté 5 : l'aire ?"], ["30 cm²", "18 cm²", "15 cm²"], 1, ("zoe", 1.5),
        ["6 × 3", "= 18 cm²"], inset=569.0),
    "para_units": lambda: build(
        "para_5_unites", PARA,
        [seg("question", 572.22, 577.65, 420)], (576.0, 420),
        [seg("heat", 577.78, 580.40, 540), seg("gaspard", 582.46, 585.95, 405), seg("teacher", 585.98, 590.05, 500)],
        ["3 m²", "Combien de dm² ?"], ["30 dm²", "300 dm²", "3 000 dm²"], 1, ("teacher", 0.0),
        ["3 m²", "= 300 dm²"], inset=576.0),
    "en_para_diagonals": lambda: build(
        "en_para_1_diagonals", PARA_EN,
        [seg("question", 484.38, 491.36, 420)], (490.0, 420),
        [seg("gaspard starts", 491.57, 492.12, 420), seg("gaspard", 492.12, 493.95, 405),
         seg("aicha starts", 494.15, 494.70, 420), seg("aicha", 494.70, 498.76, 420)],
        ["SAME MIDPOINT", "Which shape?"], ["Rhombus", "Parallelogram", "Rectangle"], 1, ("aicha", 0.0),
        ["Parallelogram"], inset=490.0, lang="en"),
    "en_para_angles": lambda: build(
        "en_para_2_angles", PARA_EN,
        [seg("question", 504.22, 510.52, 420)], (509.0, 420),
        [seg("louis", 510.73, 516.62, 435), seg("teacher", 516.84, 521.56, 500)],
        ["A 70° ANGLE", "And the others?"], ["70° and 110°", "110° and 70°", "70° and 70°"], 0, ("louis", 4.5),
        ["C = 70°", "B = 110°"], inset=509.0, lang="en"),
    "en_para_square": lambda: build(
        "en_para_3_square", PARA_EN,
        [seg("question", 522.58, 528.70, 420)], (527.3, 420),
        [seg("kenzo", 528.91, 534.45, 465), seg("teacher", 534.67, 538.08, 500)],
        ["EQUAL DIAGONALS", "and perpendicular?"], ["Rectangle", "Rhombus", "Square"], 2, ("kenzo", 4.4),
        ["Both:", "a square"], inset=527.3, lang="en"),
    "en_para_trap": lambda: build(
        "en_para_4_area", PARA_EN,
        [seg("question", 540.06, 546.03, 420)], (553.5, 420),
        [seg("zoe starts", 546.24, 546.78, 420), seg("zoe", 546.78, 551.10, 510),
         seg("teacher", 551.32, 555.08, 500)],
        ["BASE 6, HEIGHT 3", "side 5: the area?"], ["30 cm²", "18 cm²", "15 cm²"], 1, ("zoe", 1.3),
        ["6 × 3", "= 18 cm²"], inset=553.5, lang="en"),
    "en_para_units": lambda: build(
        "en_para_5_units", PARA_EN,
        [seg("question", 556.10, 560.82, 420)], (559.5, 420),
        [seg("heat", 561.04, 563.66, 540), seg("gaspard", 565.72, 568.55, 405), seg("teacher", 568.59, 572.02, 500)],
        ["3 m²", "How many dm²?"], ["30 dm²", "300 dm²", "3,000 dm²"], 1, ("teacher", 0.0),
        ["3 m²", "= 300 dm²"], inset=559.5, lang="en"),
}

if __name__ == "__main__":
    main(SHORTS)
