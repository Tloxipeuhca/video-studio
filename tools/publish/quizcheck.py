"""Checks the quiz.md of a video (docs/publication-rules.md, "Quizzes").

    python tools/publish/quizcheck.py videos/<folder> [videos/<other> ...]

The file is typed by hand in YouTube Studio, so it is checked before: 1 to 10 questions, 3 answers each with exactly
one in bold, times that grow by at least 10 seconds, a comment to pin, and no time past the end of the video when
it is known. The right answer must move: not always the first one, never more than twice in a row at the same place,
and no place for more than half of the questions. The limits are in config/publication_rules.json. Prints the problems; exit code 1 when there is one.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import rules

ROW = re.compile(r"\|\s*(\d+(?::\d\d){1,2})\s*\|([^|]+)\|(.+)\|\s*$")


def seconds(text: str) -> int:
    n = 0
    for part in text.split(":"):
        n = n * 60 + int(part)
    return n


def check(path: Path, duration: float | None = None, config: Path | None = None) -> list[str]:
    """The problems of a quiz.md (empty list: valid)."""
    cfg = rules.section("quiz", config)
    MAX_QUESTIONS, MIN_GAP, ANSWERS = cfg["max_questions"], cfg["min_gap_seconds"], cfg["answers"]
    if not path.is_file():
        return [f"{path}: missing"]
    problems, rows, titles, comment = [], [], 0, []
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        m = ROW.match(line)
        if m:
            rows.append((number, m[1], m[2].strip(), [a.strip() for a in m[3].split(" · ") if a.strip()]))
        elif line.startswith("# "):
            titles += 1
        elif titles >= 2 and line.strip():
            comment.append(line)
    if not rows:
        return [f"{path.name}: no question"]
    if len(rows) > MAX_QUESTIONS:
        problems.append(f"{len(rows)} questions: YouTube accepts {MAX_QUESTIONS} at most")
    previous, places = None, []
    for number, at, question, answers in rows:
        where = f"line {number} ({at})"
        if len(answers) != ANSWERS:
            problems.append(f"{where}: {len(answers)} answers instead of {ANSWERS}")
        right = [a for a in answers if a.startswith("**") and a.endswith("**") and len(a) > 4]
        if len(right) != 1:
            problems.append(f"{where}: {len(right)} answers in bold, exactly one expected")
        else:
            places.append(answers.index(right[0]))
        if not question:
            problems.append(f"{where}: empty question")
        t = seconds(at)
        if previous is not None and t < previous + MIN_GAP:
            problems.append(f"{where}: less than {MIN_GAP} s after the previous question")
        if duration and t >= duration:
            problems.append(f"{where}: after the end of the video ({duration:.0f} s)")
        previous = t
    problems += _positions(places, cfg)
    if not comment:
        problems.append("no comment to pin (second \"# \" title and its text)")
    return problems


def _positions(places: list[int], cfg: dict) -> list[str]:
    """The place (0 = first) of the right answer of each question must vary."""
    problems, run = [], 1
    limit = cfg["max_same_position_in_a_row"]
    for i in range(1, len(places)):
        run = run + 1 if places[i] == places[i - 1] else 1
        if run == limit + 1:
            problems.append(f"the right answer is in place {places[i] + 1} for more than {limit} questions in a row (from question {i + 2 - run})")
    if len(places) >= cfg["min_questions_for_share"]:
        most = max(places.count(k) for k in set(places))
        if most > cfg["max_share_per_position"] * len(places):
            place = max(set(places), key=places.count) + 1
            problems.append(f"the right answer is in place {place} for {most} questions of {len(places)}: alternate it")
    return problems


def main() -> None:
    folders = [Path(a) for a in sys.argv[1:]]
    if not folders:
        raise SystemExit(__doc__)
    bad = 0
    for folder in folders:
        problems = check(folder / "quiz.md")
        for p in problems:
            print(f"{folder.name}: {p}")
        bad += bool(problems)
        if not problems:
            print(f"{folder.name}: quiz.md valid")
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    main()
