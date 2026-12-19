"""Publication folders and times of the Shorts of "Mathématiques 5e 05" (see lcalc_shorts.py).

    python lcalc_folders.py            writes videos/2026-12-18_<slug>/ (publish.json + output/) and schedule.tsv
"""
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parents[1] / "output"
LESSON = {"p1fr": "https://youtu.be/455VsY_Yjk4", "p1en": "https://youtu.be/QUihx4qW_1k",
          "p2fr": "https://youtu.be/0_1BPvTwegM", "p2en": "https://youtu.be/PxKPN-Kbf4o"}
# folder of the full lesson each Short points to (publish.json "related_to")
LESSON_FOLDER = {"p1fr": "2026-12-18_edu-maths-5e-05-p1", "p1en": "2026-12-18_edu-maths-5e-05-p1-en",
                 "p2fr": "2026-12-18_edu-maths-5e-05-p2", "p2en": "2026-12-18_edu-maths-5e-05-p2-en"}
ACCOUNT = {"fr": "LuminaAcademie3D", "en": "LuminaAcademy3D"}
TAGS = {
    "p1fr": "#maths #calcullittéral #algèbre #5e #collège #quiz", "p2fr": "#maths #équations #algèbre #5e #collège #quiz",
    "p1en": "#math #algebra #expressions #middleschool #quiz", "p2en": "#math #equations #algebra #middleschool #quiz",
}
KEYWORDS = {
    "p1fr": ["5e", "maths", "calcul littéral", "algèbre", "Calcul littéral · Maths 5e"],
    "p2fr": ["5e", "maths", "équations", "algèbre", "Égalités et équations · Maths 5e"],
    "p1en": ["math", "algebra", "algebraic expressions", "middle school math", "Algebraic expressions · Math"],
    "p2en": ["math", "equations", "algebra", "middle school math", "Equalities and equations · Math"],
}
# (file suffix, title, description)
SHORTS = {
    "p1fr": [
        ("1_number", "Calcul littéral : pense à un nombre, je le devine 🔮",
         "Calcul littéral : ajoute 5, double, enlève 10 : M. Haddad connaît ton nombre sans que tu le dises. Quel est le secret ?"),
        ("2_simplify", "Expression littérale 5 × y × 2 : simplifie en 3 secondes ⏱️",
         "Expression littérale : simplifie 5 × y × 2. Trois réponses possibles, une seule est juste : laquelle ?"),
        ("3_expand", "Développer 4(x + 7) : Gaspard se trompe, et toi ? 😬",
         "Développe 4(x + 7). Gaspard répond vite, mais Aïcha le corrige : où est l'erreur ?"),
        ("4_factor", "Factoriser 6x + 18 : trouve le facteur commun 🧩",
         "Factorise 6x + 18 : trouve le facteur commun, puis vérifie ton résultat."),
        ("5_square", "Calcul littéral : a² n'est pas 2a, le piège de la 5e ❌",
         "Avec a = 3, que vaut a² ? Le piège classique du calcul littéral, expliqué en quelques secondes."),
    ],
    "p2fr": [
        ("1_minus", "Équation 20 − x = 8 : attention au piège du moins ⚠️",
         "Que vaut x dans 20 − x = 8 ? Zoé trouve la réponse et la vérifie."),
        ("2_test", "Équation : 3 est-il solution de 2x + 5 = 4x − 1 ? 🤔",
         "Pour savoir si 3 est solution, on teste les deux côtés de l'égalité. Que trouve-t-on ?"),
        ("3_divide", "Équation 7x = 42 : Gaspard trouve 35, c'est faux ❌",
         "Gaspard soustrait, Aïcha divise. Qui a raison, et pourquoi ?"),
        ("4_plus", "Équation x − 9 = 16 : pourquoi on additionne ? ➕",
         "Dans x − 9 = 16, on ajoute 9 des deux côtés. Pourquoi cette opération-là ?"),
        ("5_mystery", "Équation mystère : j'ajoute 8 à mon nombre, 21. Lequel ? 🤯",
         "Un nombre mystère, une équation à une inconnue : comment le trouver en deux lignes ?"),
    ],
    "p1en": [
        ("1_number", "Algebra Trick: Think of a Number, I Guess It Every Time 🔮",
         "Algebra trick: add 5, double it, take away 10: Mr. Haddad knows your number without you saying it. What's the secret?"),
        ("2_simplify", "Algebra: Simplify 5 × y × 2 in 3 Seconds ⏱️",
         "Simplify 5 × y × 2. Three possible answers, only one is right: which one?"),
        ("3_expand", "Expand 4(x + 7): Gaspard Got the Algebra Wrong. Do You? 😬",
         "Expand 4(x + 7). Gaspard answers fast, but Aicha corrects him: where is the mistake?"),
        ("4_factor", "Factor 6x + 18: Can You Find the Common Factor? 🧩",
         "Factor 6x + 18: find the common factor, then check your result."),
        ("5_square", "Algebra: a² Is NOT 2a, the Classic Trap ❌",
         "With a = 3, what is a²? The classic trap of algebra, explained in seconds."),
    ],
    "p2en": [
        ("1_minus", "Equation 20 − x = 8: Watch Out for the Minus Trap ⚠️",
         "What is x in 20 − x = 8? Zoé finds the answer and checks it."),
        ("2_test", "Equation Test: Is 3 a Solution of 2x + 5 = 4x − 1? 🤔",
         "To know if 3 is a solution, test both sides of the equality. What do you get?"),
        ("3_divide", "Equation 7x = 42: Gaspard Says 35. He's Wrong ❌",
         "Gaspard subtracts, Aicha divides. Who is right, and why?"),
        ("4_plus", "Equation x − 9 = 16: Why Do We ADD? ➕",
         "In x − 9 = 16, we add 9 to both sides. Why that operation?"),
        ("5_mystery", "Mystery Number Equation: I Add 8 and Get 21 🤯",
         "A mystery number, one equation: how do you find it in two lines?"),
    ],
}
# when each one goes public, Paris time (weekend 12h, weekday 17h in French; English: 18h and 22h, 12h and 16h in New York)
DAYS = {"p1": ["2026-12-19", "2026-12-20", "2026-12-21", "2026-12-22", "2026-12-23"],
        "p2": ["2026-12-24", "2026-12-25", "2026-12-26", "2026-12-27", "2026-12-28"]}
WEEKEND = {"2026-12-19", "2026-12-20", "2026-12-26", "2026-12-27"}
TIMES = {"fr": ("12:00", "17:00"), "en": ("18:00", "22:00")}
# 22 December: the lesson of part 2 goes public at 17h (fr) and 22h (en), so that day's Short of part 1 goes before it
EARLY = {"2026-12-22": {"fr": "12:00", "en": "18:00"}}


def when(key, day):
    lang = key[-2:]
    if day in EARLY:
        return f"{day}T{EARLY[day][lang]}"
    return f"{day}T{TIMES[lang][0] if day in WEEKEND else TIMES[lang][1]}"


def main():
    rows = []
    for key, items in SHORTS.items():
        lang, part = key[-2:], key[:2]
        for n, (suffix, title, text) in enumerate(items):
            name = f"lc_{part}_{lang}_{suffix}"
            folder = ROOT / "videos" / f"2026-12-18_{name.replace('_', '-')}"
            (folder / "output").mkdir(parents=True, exist_ok=True)
            src = OUT / f"{name}.mp4"
            if not src.exists():
                print("MISSING", src)
                continue
            shutil.copy2(src, folder / "output" / f"{name}.mp4")
            label = {"fr": "La leçon complète", "en": "The full lesson"}[lang]
            meta = {
                "video": f"output/{name}.mp4", "title": title,
                "description": f"{text}\n\n{label} : {LESSON[key]}\n\n{TAGS[key]}" if lang == "fr"
                else f"{text}\n\n{label}: {LESSON[key]}\n\n{TAGS[key]}",
                "tags": KEYWORDS[key], "language": lang, "kind": "short", "related_to": LESSON_FOLDER[key],
                "cover_time_ms": 1000,
                "youtube": {"categoryId": "27", "privacy": "private"}, "accounts": {"youtube": ACCOUNT[lang]},
            }
            (folder / "publish.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            rows.append(f"{folder.name}\t{when(key, DAYS[part][n])}")
    (Path(__file__).resolve().parent / "lcalc_schedule.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print("\n".join(rows))


if __name__ == "__main__":
    main()
