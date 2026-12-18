"""The quiz.md of a video before it is typed in YouTube Studio (tools/publish/quizcheck.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "publish"))
import quizcheck  # noqa: E402

HEAD = "# Quiz\n\n| Placer à | Question | Réponses |\n|---|---|---|\n"
TAIL = "\n# Commentaire à épingler\n\nÀ toi !\n"


def write(tmp_path, rows, tail=TAIL):
    path = tmp_path / "quiz.md"
    path.write_text(HEAD + "".join(rows) + tail, encoding="utf-8")
    return path


ANSWERS = ["**a** · b · c", "a · **b** · c", "a · b · **c**"]


def row(at, answers="**a** · b · c"):
    return f"| {at} | Question ? | {answers} |\n"


def test_a_valid_quiz(tmp_path):
    assert quizcheck.check(write(tmp_path, [row("0:51"), row("2:04", "a · **b** · c")])) == []


def test_missing_file_and_no_question(tmp_path):
    assert "missing" in quizcheck.check(tmp_path / "quiz.md")[0]
    assert quizcheck.check(write(tmp_path, [])) == ["quiz.md: no question"]


def test_more_than_ten_questions(tmp_path):
    rows = [row(f"{n}:00", ANSWERS[n % 3]) for n in range(1, 12)]
    assert any("11 questions" in p for p in quizcheck.check(write(tmp_path, rows)))


def test_answers_and_the_right_one(tmp_path):
    problems = quizcheck.check(write(tmp_path, [row("1:00", "**a** · b"), row("2:00", "a · b · c"),
                                                row("3:00", "**a** · **b** · c")]))
    assert any("2 answers instead of 3" in p for p in problems)
    assert sum("0 answers in bold" in p for p in problems) == 1
    assert sum("2 answers in bold" in p for p in problems) == 1


def test_times_must_grow_by_ten_seconds(tmp_path):
    problems = quizcheck.check(write(tmp_path, [row("1:00"), row("1:05")]))
    assert any("less than 10 s" in p for p in problems)
    assert any("less than 10 s" in p for p in quizcheck.check(write(tmp_path, [row("2:00"), row("1:00")])))


def test_a_comment_is_expected_and_the_end_of_the_video(tmp_path):
    assert any("no comment" in p for p in quizcheck.check(write(tmp_path, [row("1:00")], tail="")))
    assert any("after the end" in p for p in quizcheck.check(write(tmp_path, [row("1:00")]), duration=50))


def test_the_right_answer_moves(tmp_path):
    first = [row(f"{n}:00") for n in range(1, 6)]  # always the first one
    problems = quizcheck.check(write(tmp_path, first))
    assert any("more than 2 questions in a row" in p for p in problems)
    assert any("place 1 for 5 questions of 5" in p for p in problems)
    # twice in a row is allowed, three times is not; and no place for more than half of the questions
    ok = [row("1:00", ANSWERS[0]), row("2:00", ANSWERS[0]), row("3:00", ANSWERS[1]), row("4:00", ANSWERS[2])]
    assert quizcheck.check(write(tmp_path, ok)) == []


def test_the_limits_come_from_the_configuration(tmp_path):
    import json
    cfg = tmp_path / "rules.json"
    cfg.write_text(json.dumps({"quiz": {"max_questions": 1, "answers": 3, "min_gap_seconds": 10,
                                        "max_same_position_in_a_row": 2, "max_share_per_position": 0.5,
                                        "min_questions_for_share": 4}}))
    path = write(tmp_path, [row("1:00", ANSWERS[0]), row("2:00", ANSWERS[1])])
    assert any("2 questions" in p for p in quizcheck.check(path, config=cfg))
    assert quizcheck.check(path) == []


def test_the_films_of_2026_12_18_when_present():
    root = Path(__file__).resolve().parents[1] / "videos"
    for folder in root.glob("2026-12-18_edu-maths-5e-05*"):
        if (folder / "quiz.md").is_file():
            assert quizcheck.check(folder / "quiz.md") == [], folder.name
