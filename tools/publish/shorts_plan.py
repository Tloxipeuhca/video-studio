"""Dates of the Shorts of a lesson (docs/publication-rules.md, "Shorts").

    python tools/publish/shorts_plan.py --lang fr --first 2026-12-19 --count 10 [--film 2026-12-22]

One Short a day and per channel, at the hours of config/publication_rules.json (agreed 2026-12-18: French channel 12:00
weekend and 17:00 weekdays in Paris; English channel 12:00 and 16:00 on the east coast of the United States, i.e. 18:00
and 22:00 in Paris in winter; the weekend is the zone's own). A day with a long film of the channel
(--film YYYY-MM-DD, repeatable) puts its Short at the weekend hour, before the film. Prints the time in Paris,
the one `schedule_youtube.ps1 -At` reads on the workstation.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone

import rules

ZONES = ("Europe/Paris", "America/New_York")  # the zones whose summer time is written out below


def channel(lang: str, path=None) -> tuple[str, int, int]:
    """(zone, weekend hour, weekday hour) of a channel, from config/publication_rules.json."""
    shorts = rules.section("shorts", path)
    c = shorts.get(lang)
    if not isinstance(c, dict):
        raise KeyError(f"no Shorts rule for the channel language {lang!r}")
    if c["zone"] not in ZONES:
        raise ValueError(f"zone {c['zone']!r} not supported (summer time known for {', '.join(ZONES)})")
    return c["zone"], int(c["weekend_hour"]), int(c["weekday_hour"])


def _sunday(year: int, month: int, n: int) -> date:
    """The n-th Sunday of a month (n=-1: the last one)."""
    if n > 0:
        d = date(year, month, 1)
        d += timedelta(days=(6 - d.weekday()) % 7)
        return d + timedelta(weeks=n - 1)
    d = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() + 1) % 7)


def offset(zone: str, at_utc: datetime) -> timedelta:
    """UTC offset of Paris or New York at a UTC instant (rules written out: no time zone database needed)."""
    y = at_utc.year
    if zone == "Europe/Paris":  # last Sunday of March to last Sunday of October, 01:00 UTC
        start = datetime.combine(_sunday(y, 3, -1), datetime.min.time(), timezone.utc) + timedelta(hours=1)
        end = datetime.combine(_sunday(y, 10, -1), datetime.min.time(), timezone.utc) + timedelta(hours=1)
        return timedelta(hours=2 if start <= at_utc < end else 1)
    # second Sunday of March 07:00 UTC to first Sunday of November 06:00 UTC
    start = datetime.combine(_sunday(y, 3, 2), datetime.min.time(), timezone.utc) + timedelta(hours=7)
    end = datetime.combine(_sunday(y, 11, 1), datetime.min.time(), timezone.utc) + timedelta(hours=6)
    return timedelta(hours=-4 if start <= at_utc < end else -5)


def local_to_utc(zone: str, day: date, hour: int) -> datetime:
    naive = datetime.combine(day, datetime.min.time()).replace(hour=hour)
    guess = naive.replace(tzinfo=timezone.utc) - offset(zone, naive.replace(tzinfo=timezone.utc))
    return naive.replace(tzinfo=timezone.utc) - offset(zone, guess)


def hour_of(lang: str, day: date, film: bool = False) -> int:
    _, weekend, weekday = channel(lang)
    return weekend if film or day.weekday() >= 5 else weekday


def plan(lang: str, first: date, count: int, films: list[date] | tuple[date, ...] = ()) -> list[datetime]:
    """UTC instants of `count` consecutive daily Shorts starting on `first` (a date of the channel's zone)."""
    zone = channel(lang)[0]
    return [local_to_utc(zone, first + timedelta(days=i), hour_of(lang, first + timedelta(days=i), (first + timedelta(days=i)) in films))
            for i in range(count)]


def paris(at_utc: datetime) -> datetime:
    return (at_utc + offset("Europe/Paris", at_utc)).replace(tzinfo=None)


def main() -> None:
    ap = argparse.ArgumentParser(description="Dates of the Shorts of a lesson")
    ap.add_argument("--lang", choices=sorted(k for k in rules.section("shorts") if k != "_"), required=True)
    ap.add_argument("--first", type=date.fromisoformat, required=True, help="day of the first Short (channel's date)")
    ap.add_argument("--count", type=int, default=5)
    ap.add_argument("--film", type=date.fromisoformat, action="append", default=[], help="day of a long film")
    a = ap.parse_args()
    for n, at in enumerate(plan(a.lang, a.first, a.count, a.film), 1):
        print(f"{n}\t{paris(at):%Y-%m-%dT%H:%M}")


if __name__ == "__main__":
    main()
