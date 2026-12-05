"""Tests for brasswork/timewindows.py: week minutes, time zones, midnight and the week wrap.

Input:  hand-made windows and slots
Output: pytest results
"""
from datetime import date, time

import pytest

from brasswork.timewindows import (
    MINUTES_PER_WEEK, best_overlap, format_span, format_week_minute, get_zone,
    overlap_minutes, parse_clock, to_week_minutes, week_monday, window_span,
)

MONDAY = date(2026, 11, 30)  # the Monday of the week containing as_of 2026-12-01
IST = get_zone("Asia/Kolkata")


def span(day: str, start: str, end: str, zone_name: str = "Asia/Kolkata") -> tuple[int, int]:
    """Shortcut: a window in some time zone as week minutes on the Kolkata clock."""
    return window_span({"day": day, "from": start, "to": end}, get_zone(zone_name), IST, MONDAY)


# ---------- reading values ----------

@pytest.mark.parametrize("text", ["5:30", "24:00", "12:60", "noon", "", None, 1730])
def test_parse_clock_rejects_unreadable_times(text: object) -> None:
    with pytest.raises(ValueError):
        parse_clock(text)


def test_parse_clock_reads_midnight() -> None:
    assert parse_clock("00:00") == time(0, 0)


@pytest.mark.parametrize("name", [None, "", "  ", "Mars/Olympus", "../etc/passwd"])
def test_get_zone_rejects_missing_or_unknown_zones(name: object) -> None:
    with pytest.raises(ValueError):
        get_zone(name)


@pytest.mark.parametrize("as_of, expected_monday", [
    (date(2026, 12, 1), date(2026, 11, 30)),   # Tuesday
    (date(2026, 11, 30), date(2026, 11, 30)),  # Monday itself
    (date(2026, 12, 6), date(2026, 11, 30)),   # Sunday
])
def test_week_monday(as_of: date, expected_monday: date) -> None:
    assert week_monday(as_of) == expected_monday


@pytest.mark.parametrize("window", [
    {"day": "Funday", "from": "10:00", "to": "12:00"},
    {"day": "Mon", "from": "10am", "to": "12:00"},
    {"day": "Mon", "from": "10:00"},
    "Mon 10:00-12:00",
])
def test_window_span_rejects_unreadable_windows(window: object) -> None:
    with pytest.raises(ValueError):
        window_span(window, IST, IST, MONDAY)


# ---------- converting to week minutes ----------

def test_monday_midnight_in_the_slot_zone_is_minute_zero() -> None:
    assert to_week_minutes(0, time(0, 0), IST, IST, MONDAY) == 0


def test_a_kolkata_window_is_not_moved() -> None:
    assert span("Thu", "15:00", "17:00") == (3 * 1440 + 900, 3 * 1440 + 1020)


def test_london_morning_moves_five_and_a_half_hours_later() -> None:
    """Line 3: London Sat 05:00-07:00 (GMT in December) is Sat 10:30-12:30 in Kolkata."""
    assert format_span(span("Sat", "05:00", "07:00", "Europe/London")) == "Sat 10:30-12:30"


def test_dubai_evening_moves_one_and_a_half_hours_later() -> None:
    """Line 110: Dubai Thu 18:30-20:30 is Thu 20:00-22:00 in Kolkata."""
    assert format_span(span("Thu", "18:30", "20:30", "Asia/Dubai")) == "Thu 20:00-22:00"


def test_london_sunday_night_becomes_monday_morning() -> None:
    """Line 187: the day changes. Sun 20:00 London is Mon 01:30 Kolkata."""
    start, end = span("Sun", "20:00", "23:00", "Europe/London")
    assert format_span((start, end)) == "Mon 01:30-04:30"
    assert start > 6 * 1440  # it sits after Sunday on this week's clock...
    assert start - MINUTES_PER_WEEK == 90  # ...which is minute 90 of the week once wrapped


def test_a_window_ending_at_midnight_crosses_into_the_next_day() -> None:
    """Line 169: Singapore Wed 21:00-00:00 is Wed 18:30-21:30 in Kolkata, three hours long."""
    start, end = span("Wed", "21:00", "00:00", "Asia/Singapore")
    assert end - start == 180
    assert format_span((start, end)) == "Wed 18:30-21:30"


def test_a_kolkata_window_crossing_midnight_ends_the_next_day() -> None:
    assert format_span(span("Sat", "22:00", "01:00")) == "Sat 22:00-Sun 01:00"


def test_daylight_saving_uses_the_week_of_as_of() -> None:
    """London is GMT+1 in June, so the same window converts differently in a summer week."""
    june_monday = date(2026, 6, 15)
    summer = window_span({"day": "Sat", "from": "05:00", "to": "07:00"}, get_zone("Europe/London"), IST, june_monday)
    assert format_span(summer) == "Sat 09:30-11:30"


# ---------- overlaps ----------

@pytest.mark.parametrize("first, second, expected", [
    ((0, 120), (60, 180), 60),
    ((0, 60), (60, 120), 0),      # touching ends share nothing
    ((0, 300), (60, 120), 60),    # one inside the other
    ((0, 60), (200, 300), 0),
])
def test_overlap_minutes(first: tuple[int, int], second: tuple[int, int], expected: int) -> None:
    assert overlap_minutes(first, second) == expected


def test_best_overlap_wraps_from_sunday_night_into_monday() -> None:
    sunday_night = span("Sun", "23:00", "02:00")  # ends Monday 02:00 of the NEXT week
    monday_slot = span("Mon", "00:00", "03:00")    # this week's Monday
    assert overlap_minutes(sunday_night, monday_slot) == 0  # without the shift they miss
    assert best_overlap(sunday_night, monday_slot) == 120


def test_best_overlap_wraps_a_window_that_lands_before_monday() -> None:
    """Tokyo Mon 01:00 is Sun 21:30 in Kolkata of the PREVIOUS week: negative week minutes."""
    window = span("Mon", "01:00", "03:00", "Asia/Tokyo")
    assert window[0] < 0
    assert best_overlap(window, span("Sun", "21:00", "23:00")) == 90


@pytest.mark.parametrize("minutes, expected", [(0, "Mon 00:00"), (90, "Mon 01:30"), (-30, "Sun 23:30"),
                                               (MINUTES_PER_WEEK + 60, "Mon 01:00")])
def test_format_week_minute(minutes: int, expected: str) -> None:
    assert format_week_minute(minutes) == expected
