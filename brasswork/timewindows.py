"""Week-minute maths: put weekday time windows from any time zone onto one weekly clock.

Input:  windows like {"day": "Sun", "from": "20:00", "to": "23:00"} with their IANA time zone,
        the area's open slots, the slot time zone, and the as_of date
Output: spans of "minutes since Monday 00:00 in the slot time zone", and overlaps between them

Why minutes since Monday: once every window and slot is a pair of numbers on the same
weekly clock, the overlap is plain subtraction. Example (rules-spec line 187):
London Sun 20:00 is Mon 01:30 in Kolkata, so the window lands at the very START of the
week (minute 90), not the end. Checking each slot shifted by -1 week, 0 and +1 week
handles windows that wrap around Sunday night into Monday.

To convert a weekday time we need a real date (offsets change with daylight saving),
so we use the week that contains as_of.
"""
import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MINUTES_PER_DAY = 24 * 60
MINUTES_PER_WEEK = 7 * MINUTES_PER_DAY
CLOCK_PATTERN = re.compile(r"^(\d{2}):(\d{2})$")  # exactly HH:MM


def get_zone(name: object) -> ZoneInfo:
    """Look up an IANA time zone such as "Europe/London". Raises ValueError if unknown."""
    if not isinstance(name, str) or name.strip() == "":
        raise ValueError("time zone missing")
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):  # ValueError: a malformed name like "../x"
        raise ValueError(f"unknown time zone {name!r}") from None


def parse_clock(text: object) -> time:
    """Read "HH:MM" (24-hour clock) as a time. Raises ValueError if unreadable.

    >>> parse_clock("05:30")
    datetime.time(5, 30)
    """
    match = CLOCK_PATTERN.match(text) if isinstance(text, str) else None
    if match is None:
        raise ValueError(f"unreadable time {text!r}")
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        raise ValueError(f"unreadable time {text!r}")
    return time(hour, minute)


def week_monday(as_of: date) -> date:
    """The Monday of the week that contains as_of.

    >>> week_monday(date(2026, 12, 1))  # a Tuesday
    datetime.date(2026, 11, 30)
    """
    return as_of - timedelta(days=as_of.weekday())  # weekday(): Monday is 0


def to_week_minutes(day_offset: int, clock: time, zone: ZoneInfo, slot_zone: ZoneInfo, monday: date) -> int:
    """Minutes since Monday 00:00 (slot time zone) for a clock time on a given day of the week.

    day_offset: 0 for Monday ... 6 for Sunday (7 means the next Monday, for windows past midnight).
    The result can be below 0 or above one week; the ±1 week shift in best_overlap handles that.
    """
    local = datetime.combine(monday + timedelta(days=day_offset), clock, tzinfo=zone)
    converted = local.astimezone(slot_zone)  # the same moment, on the slot time zone's clock
    days_from_monday = (converted.date() - monday).days
    return days_from_monday * MINUTES_PER_DAY + converted.hour * 60 + converted.minute


def window_span(window: object, zone: ZoneInfo, slot_zone: ZoneInfo, monday: date) -> tuple[int, int]:
    """Turn {"day", "from", "to"} into (start, end) week minutes. Raises ValueError if unreadable.

    If "to" is not after "from" the window crosses midnight, so it ends on the next day
    (line 169: Wed 21:00-00:00 ends at midnight going into Thursday).
    """
    if not isinstance(window, dict) or window.get("day") not in DAYS:
        raise ValueError(f"unreadable window {window!r}")
    day_offset = DAYS.index(window["day"])
    start_clock, end_clock = parse_clock(window.get("from")), parse_clock(window.get("to"))
    end_day_offset = day_offset + 1 if end_clock <= start_clock else day_offset
    start = to_week_minutes(day_offset, start_clock, zone, slot_zone, monday)
    end = to_week_minutes(end_day_offset, end_clock, zone, slot_zone, monday)
    return start, end


def overlap_minutes(first: tuple[int, int], second: tuple[int, int]) -> int:
    """How many minutes two (start, end) spans share; 0 if they don't touch.

    >>> overlap_minutes((60, 180), (120, 300)), overlap_minutes((0, 60), (60, 120))
    (60, 0)
    """
    return max(0, min(first[1], second[1]) - max(first[0], second[0]))


def best_overlap(window: tuple[int, int], slot: tuple[int, int]) -> int:
    """The overlap of a window and a weekly slot, trying the slot in last, this and next week.

    Needed because the week wraps: a window late on Sunday can meet a slot early on Monday.
    """
    return max(
        overlap_minutes(window, (slot[0] + shift, slot[1] + shift))
        for shift in (-MINUTES_PER_WEEK, 0, MINUTES_PER_WEEK)
    )


def format_week_minute(minutes: int) -> str:
    """Week minutes as "Mon 01:30" (wrapping into the week, so -30 is "Sun 23:30").

    >>> format_week_minute(90), format_week_minute(-30)
    ('Mon 01:30', 'Sun 23:30')
    """
    minutes = minutes % MINUTES_PER_WEEK  # % always gives 0..week-1 in Python, even for negatives
    day, minute_of_day = divmod(minutes, MINUTES_PER_DAY)
    return f"{DAYS[day]} {minute_of_day // 60:02d}:{minute_of_day % 60:02d}"


def format_span(span: tuple[int, int]) -> str:
    """A span as "Wed 18:30-21:30", or "Sun 22:00-Mon 01:00" when it ends on another day."""
    start, end = format_week_minute(span[0]), format_week_minute(span[1])
    if start[:3] == end[:3]:  # same weekday: show the day once
        end = end[4:]
    return f"{start}-{end}"
