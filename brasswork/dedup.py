"""Find people who applied more than once and keep only their latest submission.

Input:  the valid applications from load.py (rejected lines never take part)
Output: (current, superseded)
        current    - the applications to check and draft, in file order
        superseded - rows for superseded.csv: application_id, replaced_by

Same person = same normalised name AND same date of birth. Not email: the Kulkarni
siblings (lines 58 and 135) share one family email but are two different children.
It is better to miss a duplicate (staff see it twice) than to hide a real applicant.
"""
import re
import unicodedata
from datetime import date, datetime

from brasswork.load import Application

# Exactly YYYY-MM-DD. date.fromisoformat alone would also accept forms like "20100101".
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def normalise_name(name: str) -> str:
    """Make two spellings of the same name compare equal.

    NFKC turns look-alike characters into one form, invisible characters (category "Cf",
    e.g. a zero-width space) are removed, casefold() is a stronger lower(), and runs
    of spaces become one space.

    >>> normalise_name("  ZOYA\\u200b   Menon ")
    'zoya menon'
    """
    text = unicodedata.normalize("NFKC", name)
    text = "".join(char for char in text if unicodedata.category(char) != "Cf")
    return " ".join(text.casefold().split())  # split() with no argument splits on any whitespace


def parse_date(value: object) -> date | None:
    """Read a YYYY-MM-DD string as a date, or return None if it is missing or not a real date.

    >>> parse_date("2010-02-28"), parse_date("2010-02-30"), parse_date(None)
    (datetime.date(2010, 2, 28), None, None)
    """
    if not isinstance(value, str) or not DATE_PATTERN.match(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:  # the right shape but an impossible day, e.g. 30 February
        return None


def parse_submitted_at(value: object) -> datetime | None:
    """Read submitted_at as a time-zone-aware datetime, or None if that is not possible.

    A time with no offset is treated as unreadable: it cannot be compared safely with
    times from other time zones.
    """
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


def person_key(application: Application) -> tuple[str, date] | None:
    """The (normalised name, date of birth) that identifies a person, or None if it can't be built.

    An application without both a valid date of birth and a readable submitted_at is never merged.
    """
    applicant = application.data["applicant"]  # load.py guarantees an applicant with a name
    date_of_birth = parse_date(applicant.get("date_of_birth"))
    if date_of_birth is None or parse_submitted_at(application.data.get("submitted_at")) is None:
        return None
    return normalise_name(applicant["name"]), date_of_birth


def submission_order(application: Application) -> tuple[datetime, int]:
    """Sort key: latest submitted_at wins; if two times are equal, the later line wins."""
    return parse_submitted_at(application.data["submitted_at"]), application.line_number


def remove_superseded(applications: list[Application]) -> tuple[list[Application], list[dict]]:
    """Keep each person's latest submission and list the earlier ones as superseded."""
    groups: dict[tuple[str, date], list[Application]] = {}
    for application in applications:
        key = person_key(application)
        if key is not None:
            groups.setdefault(key, []).append(application)

    superseded_rows = []
    superseded_ids = set()
    for group in groups.values():
        if len(group) < 2:
            continue
        latest = max(group, key=submission_order)
        for application in group:
            if application is not latest:
                superseded_ids.add(application.data["application_id"])
                superseded_rows.append({
                    "application_id": application.data["application_id"],
                    "replaced_by": latest.data["application_id"],
                })

    current = [a for a in applications if a.data["application_id"] not in superseded_ids]
    superseded_rows.sort(key=lambda row: row["application_id"])  # same output order every run
    return current, superseded_rows
