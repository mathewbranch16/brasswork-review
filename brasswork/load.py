"""Read applications.jsonl line by line and sort lines into valid applications and rejections.

Input:  path to applications.jsonl
Output: (applications, rejections)
        applications - a list of Application (the parsed object plus its line number)
        rejections   - a list of dicts with the rejected.csv columns:
                       line_number, application_id, reason

One bad line never stops the run: every line is handled on its own, and every problem
on a line is recorded (joined with "; ").
"""
import json
import logging
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

logger = logging.getLogger(__name__)

# Finds the id in text that is not valid JSON, so staff can see which application it was.
APPLICATION_ID_PATTERN = re.compile(r'"application_id"\s*:\s*"([^"]+)"')

# Exactly YYYY-MM-DD. date.fromisoformat alone would also accept forms like "20100101".
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass
class Application:
    """One valid application: the JSON object from the file and the line it came from."""

    line_number: int
    data: dict


def has_text(value: object) -> bool:
    """True if value is a string with at least one non-space character.

    >>> has_text("  a "), has_text("   "), has_text(None), has_text(5)
    (True, False, False, False)
    """
    return isinstance(value, str) and value.strip() != ""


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


def recover_application_id(text: str) -> str:
    """Pull the application_id out of broken JSON text, or return "" if there is none."""
    match = APPLICATION_ID_PATTERN.search(text)
    return match.group(1) if match else ""


def parse_line(raw: bytes) -> tuple[dict | None, str, list[str]]:
    """Turn the raw bytes of one line into a JSON object.

    Returns (data, application_id, reasons):
      - on success: (the object, its id or "", [])
      - on failure: (None, an id recovered from the text or "", [one reason])
    """
    if raw.strip() == b"":
        return None, "", ["empty line"]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None, "", ["not valid UTF-8"]
    # Drop the line ending, so JSON error messages say "line 1" (the line itself).
    # Also drop the invisible "byte order mark" that some Windows editors put at the start of a file.
    text = text.rstrip("\r\n").lstrip("﻿")
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, RecursionError) as error:  # RecursionError: absurdly deep nesting
        return None, recover_application_id(text), [f"invalid JSON: {error}"]
    if not isinstance(data, dict):
        return None, "", ["not a JSON object"]
    application_id = data.get("application_id")
    return data, application_id if has_text(application_id) else "", []


def find_missing_fields(data: dict) -> list[str]:
    """List the reasons a parsed object is not a usable application.

    Required (from the data dictionary): an application_id, an applicant name,
    an email or a phone, and at least one requested area. Nothing else is required.
    """
    reasons = []
    applicant = data.get("applicant")
    if not isinstance(applicant, dict):  # missing or the wrong type: treat as an empty applicant
        applicant = {}

    if not has_text(data.get("application_id")):
        reasons.append("missing application_id")
    if not has_text(applicant.get("name")):
        reasons.append("missing applicant name")
    if not has_text(applicant.get("email")) and not has_text(applicant.get("phone")):
        reasons.append("no contact details: email and phone are both empty")

    areas = data.get("requested_areas")
    areas_ok = isinstance(areas, list) and len(areas) > 0 and all(has_text(area) for area in areas)
    if not areas_ok:
        reasons.append("no requested areas")
    return reasons


def load_applications(path: Path) -> tuple[list[Application], list[dict]]:
    """Read every line of the file and split them into valid applications and rejections.

    The file is read as bytes so a line with bad UTF-8 becomes a rejection, not a crash.
    The newline at the very end of the file does not create an extra empty line.
    """
    applications = []
    rejections = []
    first_line_by_id = {}  # application_id -> line number of the first VALID line with it

    with path.open("rb") as file:
        for line_number, raw in enumerate(file, start=1):  # line numbers count from 1
            data, application_id, reasons = parse_line(raw)
            if data is not None:
                reasons = find_missing_fields(data)
                if application_id in first_line_by_id:
                    first_line = first_line_by_id[application_id]
                    reasons.append(f"duplicate application_id (first seen on line {first_line})")

            if reasons:
                rejections.append({
                    "line_number": line_number,
                    "application_id": application_id,
                    "reason": "; ".join(reasons),
                })
                logger.info("line %d rejected: %s", line_number, "; ".join(reasons))
            else:
                applications.append(Application(line_number=line_number, data=data))
                first_line_by_id[application_id] = line_number

    return applications, rejections


@dataclass
class AreasFile:
    """What areas.json holds: the reference date, the slot time zone and each area's rules."""

    as_of: date            # "today" for ages and inductions; never use date.today()
    slot_timezone: str     # the time zone the open_slots are written in
    areas: dict[str, dict]  # area_id -> that area's object from the file, in file order


def load_areas(path: Path) -> AreasFile:
    """Read areas.json. Unlike an application line, a broken areas file stops the run.

    Raises ValueError with a readable message if a needed value is missing or unreadable.
    """
    data = json.loads(path.read_text(encoding="utf-8"))
    as_of = parse_date(data.get("as_of"))
    if as_of is None:
        raise ValueError(f"{path}: as_of is missing or not a YYYY-MM-DD date")
    if not has_text(data.get("slot_timezone")):
        raise ValueError(f"{path}: slot_timezone is missing")
    if not isinstance(data.get("areas"), list):
        raise ValueError(f"{path}: areas is missing or not a list")

    areas = {area["area_id"]: area for area in data["areas"]
             if isinstance(area, dict) and has_text(area.get("area_id"))}
    return AreasFile(as_of=as_of, slot_timezone=data["slot_timezone"], areas=areas)
