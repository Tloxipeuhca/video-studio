"""Dates of the Shorts of a lesson (tools/publish/shorts_plan.py)."""
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "publish"))
import shorts_plan as sp  # noqa: E402

FILM = [date(2026, 12, 22)]


def paris(lang, first, count, films=()):
    return [f"{sp.paris(t):%a %d %H:%M}" for t in sp.plan(lang, first, count, films)]


def test_french_channel_of_the_agreed_matrix():
    assert paris("fr", date(2026, 12, 19), 10, FILM) == [
        "Sat 19 12:00", "Sun 20 12:00", "Mon 21 17:00", "Tue 22 12:00", "Wed 23 17:00",
        "Thu 24 17:00", "Fri 25 17:00", "Sat 26 12:00", "Sun 27 12:00", "Mon 28 17:00"]


def test_english_channel_is_the_american_east_coast():
    assert paris("en", date(2026, 12, 19), 10, FILM) == [
        "Sat 19 18:00", "Sun 20 18:00", "Mon 21 22:00", "Tue 22 18:00", "Wed 23 22:00",
        "Thu 24 22:00", "Fri 25 22:00", "Sat 26 18:00", "Sun 27 18:00", "Mon 28 22:00"]


def test_a_film_day_puts_the_short_at_the_weekend_hour():
    assert paris("fr", date(2026, 12, 22), 1) == ["Tue 22 17:00"]
    assert paris("fr", date(2026, 12, 22), 1, FILM) == ["Tue 22 12:00"]


def test_summer_time_moves_the_paris_hour_of_the_english_channel():
    # 16:00 in New York is 22:00 in Paris in winter, and 22:00 as well in July (both zones are on summer time)...
    assert paris("en", date(2026, 7, 14), 1) == ["Tue 14 22:00"]
    # ...but between the two changes (mid March) the gap is only 5 hours
    assert paris("en", date(2026, 3, 16), 1) == ["Mon 16 21:00"]


def test_instants_are_utc():
    first = sp.plan("fr", date(2026, 12, 19), 1)[0]
    assert first == datetime(2026, 12, 19, 11, 0, tzinfo=timezone.utc)
