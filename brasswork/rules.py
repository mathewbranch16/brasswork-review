"""The rule checks (area_open, age, induction) as pure functions, and the runner that builds rule_checks.csv rows.

Input:  current applications, and the AreasFile read from areas.json (as_of date, areas and their rules)
Output: rows with the rule_checks.csv columns: application_id, area_id, check, result, detail
        result is "pass", "fail" or "unclear"

Every check takes plain data and returns (result, detail). No file reading, no printing,
no date.today(): "today" is always areas.json's as_of. The model is never involved here.
"""
from datetime import date, timedelta

from brasswork.load import Application, AreasFile, has_text, parse_date

PASS, FAIL, UNCLEAR = "pass", "fail", "unclear"


def check_area_open(area: dict | None) -> tuple[str, str]:
    """Pass if the area exists and is open. area is None when the id is not in areas.json."""
    if area is None:
        return FAIL, "unknown area"
    status = area.get("status")
    if status == "open":
        return PASS, "open"
    detail = f"status is {status}"
    if area.get("closed_until"):
        detail += f"; closed until {area['closed_until']}"
    if area.get("note"):
        detail += f"; {area['note']}"
    return FAIL, detail


def age_on(date_of_birth: date, on: date) -> int:
    """Age in whole years on a given day. The birthday counts on the day itself.

    >>> age_on(date(2010, 12, 1), date(2026, 12, 1)), age_on(date(2010, 12, 2), date(2026, 12, 1))
    (16, 15)
    """
    birthday_not_reached = (on.month, on.day) < (date_of_birth.month, date_of_birth.day)
    return on.year - date_of_birth.year - int(birthday_not_reached)  # int(True) is 1


def read_stated_age(value: object) -> int | None:
    """Read stated_age as a whole number (20 or "20"), or None if it can't be read.

    >>> read_stated_age(20), read_stated_age(" 20 "), read_stated_age("twenty"), read_stated_age(True)
    (20, 20, None, None)
    """
    if isinstance(value, bool):  # True/False are ints in Python, but not ages
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def guardian_is_named(guardian: object) -> bool:
    """True if guardian is an object with a non-blank name."""
    return isinstance(guardian, dict) and has_text(guardian.get("name"))


def check_age(applicant: dict, guardian: object, area: dict, as_of: date) -> tuple[str, str]:
    """Is the applicant old enough for the area, with a named guardian when young enough to need one?"""
    min_age, guardian_below = area.get("min_age"), area.get("guardian_below")
    if not isinstance(min_age, int) or not isinstance(guardian_below, int):
        return UNCLEAR, "the area has no readable min_age or guardian_below"

    date_of_birth = parse_date(applicant.get("date_of_birth"))
    if date_of_birth is None:
        return UNCLEAR, "date_of_birth missing or not a valid YYYY-MM-DD date"
    age = age_on(date_of_birth, as_of)
    detail = f"age {age} on {as_of}"

    if "stated_age" in applicant and applicant["stated_age"] is not None:
        stated = read_stated_age(applicant["stated_age"])
        if stated != age:  # also true when stated_age can't be read
            return UNCLEAR, f"{detail}, but stated_age says {applicant['stated_age']}; a person must check"

    if age < min_age:
        return FAIL, f"{detail}; minimum age is {min_age}"
    if age < guardian_below:
        if not guardian_is_named(guardian):
            return FAIL, f"{detail}; under {guardian_below} needs a named guardian; none given"
        return PASS, f"{detail}; under {guardian_below}, guardian named"
    return PASS, detail


def induction_anniversary(completed_on: date) -> date:
    """The same day one year later. A 29 February completion has its anniversary on 28 February.

    >>> induction_anniversary(date(2024, 2, 29))
    datetime.date(2025, 2, 28)
    """
    try:
        return completed_on.replace(year=completed_on.year + 1)
    except ValueError:  # 29 February in a year that has none
        return date(completed_on.year + 1, 2, 28)


def check_induction(inductions: object, required: object, as_of: date) -> tuple[str, str]:
    """Pass if the area's induction is on record and still valid on as_of.

    Valid means as_of is before the 12-month anniversary of the most recent completion.
    Fail here is not bad news: it means the person still needs the induction.
    """
    if not has_text(required):
        return UNCLEAR, "the area names no induction"
    if inductions is None:
        inductions = []
    if not isinstance(inductions, list):
        return UNCLEAR, "inductions is not a list"

    records = [record for record in inductions
               if isinstance(record, dict) and record.get("induction") == required]
    if not records:
        return FAIL, f"no {required} on record"

    completed_dates = [parse_date(record.get("completed_on")) for record in records]
    if any(completed is None or completed > as_of for completed in completed_dates):
        return UNCLEAR, f"{required} has a completed_on that is unreadable or after {as_of}"

    latest = max(completed_dates)
    anniversary = induction_anniversary(latest)
    if as_of < anniversary:
        valid_until = anniversary - timedelta(days=1)  # the day before the anniversary
        return PASS, f"{required} completed {latest}, valid until {valid_until}"
    return FAIL, f"{required} completed {latest} expired on {anniversary}"


def check_area(data: dict, area_id: str, areas_file: AreasFile) -> list[tuple[str, str, str]]:
    """All checks for one requested area, as (check, result, detail).

    An unknown or closed area gets only its area_open row; an open area gets every check.
    """
    area = areas_file.areas.get(area_id)
    open_result, open_detail = check_area_open(area)
    results = [("area_open", open_result, open_detail)]
    if open_result != PASS:
        return results

    as_of = areas_file.as_of
    results.append(("age", *check_age(data["applicant"], data.get("guardian"), area, as_of)))
    results.append(("induction", *check_induction(data.get("inductions"), area.get("induction"), as_of)))
    return results


def run_rule_checks(applications: list[Application], areas_file: AreasFile) -> list[dict]:
    """Rule-check rows for every application and every area it requested.

    Rows are sorted by application_id, then the order the areas were requested
    (repeats removed), then the fixed check order, so every run gives the same file.
    """
    rows = []
    for application in sorted(applications, key=lambda a: a.data["application_id"]):
        application_id = application.data["application_id"]
        requested = list(dict.fromkeys(application.data["requested_areas"]))  # drop repeats, keep order
        for area_id in requested:
            for check, result, detail in check_area(application.data, area_id, areas_file):
                rows.append({"application_id": application_id, "area_id": area_id,
                             "check": check, "result": result, "detail": detail})
    return rows
