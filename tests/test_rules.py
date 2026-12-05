"""Tests for brasswork/rules.py: area_open, age, induction and the row runner (rules-spec section 4).

Input:  small hand-made values, and CMT's data/applications.jsonl with data/areas.json
Output: pytest results
"""
from datetime import date
from pathlib import Path

import pytest

from brasswork.dedup import remove_superseded
from brasswork.load import Application, load_applications, load_areas
from brasswork.rules import (
    age_on, check_age, check_area_open, check_induction, induction_anniversary,
    read_stated_age, run_rule_checks,
)

ROOT = Path(__file__).resolve().parent.parent
AS_OF = date(2026, 12, 1)
WOOD = {"area_id": "WOOD", "status": "open", "min_age": 16, "guardian_below": 18, "induction": "IND-WOOD"}
GUARDIAN = {"name": "Girish Kulkarni", "relationship": "parent"}


# ---------- area_open ----------

def test_an_open_area_passes() -> None:
    assert check_area_open(WOOD) == ("pass", "open")


def test_a_closed_area_fails_and_says_why() -> None:
    laser = {"status": "closed", "closed_until": "2027-02-15", "note": "Closed for renovation."}
    assert check_area_open(laser) == (
        "fail", "status is closed; closed until 2027-02-15; Closed for renovation.")


def test_an_unknown_area_fails() -> None:
    assert check_area_open(None) == ("fail", "unknown area")


# ---------- age ----------

@pytest.mark.parametrize("born, expected_age", [
    (date(2010, 12, 1), 16),   # birthday today counts
    (date(2010, 12, 2), 15),   # birthday tomorrow
    (date(2010, 11, 30), 16),
    (date(2008, 2, 29), 18),   # leap-day birthday
])
def test_age_on(born: date, expected_age: int) -> None:
    assert age_on(born, AS_OF) == expected_age


@pytest.mark.parametrize("raw, expected", [(20, 20), ("20", 20), (" 20 ", 20), ("twenty", None),
                                           ("", None), (True, None), (20.5, None)])
def test_read_stated_age(raw: object, expected: int | None) -> None:
    assert read_stated_age(raw) == expected


@pytest.mark.parametrize("applicant, guardian, expected_result", [
    ({"date_of_birth": "1990-01-01"}, None, "pass"),
    ({"date_of_birth": "2010-12-01"}, GUARDIAN, "pass"),      # exactly 16 today, guardian named
    ({"date_of_birth": "2010-12-02"}, GUARDIAN, "fail"),      # 15: under min_age even with a guardian
    ({"date_of_birth": "2009-06-28"}, None, "fail"),          # 17, no guardian
    ({"date_of_birth": "2009-06-28"}, {"name": "  "}, "fail"),  # a blank guardian name doesn't count
    ({"date_of_birth": "2009-06-28"}, "Mum", "fail"),         # a guardian that isn't an object doesn't count
    ({"date_of_birth": "2008-12-01"}, None, "pass"),          # exactly 18 today: no guardian needed
    ({}, None, "unclear"),                                    # no date of birth
    ({"date_of_birth": "2010-02-30"}, None, "unclear"),       # impossible date
    ({"date_of_birth": "1990-01-01", "stated_age": 36}, None, "pass"),     # stated age agrees
    ({"date_of_birth": "1990-01-01", "stated_age": "36"}, None, "pass"),
    ({"date_of_birth": "1990-01-01", "stated_age": 40}, None, "unclear"),  # contradicts the date
    ({"date_of_birth": "1990-01-01", "stated_age": "old"}, None, "unclear"),
    ({"date_of_birth": "1990-01-01", "stated_age": None}, None, "pass"),   # null means not stated
])
def test_check_age_for_the_woodshop(applicant: dict, guardian: object, expected_result: str) -> None:
    result, _ = check_age(applicant, guardian, WOOD, AS_OF)
    assert result == expected_result


def test_age_detail_is_readable_for_staff() -> None:
    _, detail = check_age({"date_of_birth": "2011-06-28"}, None, {**WOOD, "min_age": 12, "guardian_below": 16}, AS_OF)
    assert detail == "age 15 on 2026-12-01; under 16 needs a named guardian; none given"


def test_an_area_without_age_rules_is_unclear_not_a_crash() -> None:
    result, _ = check_age({"date_of_birth": "1990-01-01"}, None, {"status": "open"}, AS_OF)
    assert result == "unclear"


# ---------- induction ----------

def test_induction_anniversary_of_a_leap_day_is_28_february() -> None:
    assert induction_anniversary(date(2024, 2, 29)) == date(2025, 2, 28)


@pytest.mark.parametrize("completed_on, expected_result", [
    ("2026-03-19", "pass"),
    ("2025-12-10", "pass"),   # anniversary 2026-12-10, still valid on 2026-12-01
    ("2025-12-02", "pass"),   # last valid day is 2026-12-01 itself
    ("2025-12-01", "fail"),   # anniversary is as_of: expired that day
    ("2025-11-28", "fail"),
    ("2026-12-01", "pass"),   # done on as_of itself
    ("2026-12-02", "unclear"),  # after as_of: impossible
    ("not a date", "unclear"),
    (None, "unclear"),
])
def test_check_induction_validity(completed_on: object, expected_result: str) -> None:
    inductions = [{"induction": "IND-ELEC", "completed_on": completed_on}]
    result, _ = check_induction(inductions, "IND-ELEC", AS_OF)
    assert result == expected_result


def test_induction_details_match_the_spec() -> None:
    assert check_induction([{"induction": "IND-ELEC", "completed_on": "2026-03-19"}], "IND-ELEC", AS_OF) == (
        "pass", "IND-ELEC completed 2026-03-19, valid until 2027-03-18")
    assert check_induction([{"induction": "IND-ELEC", "completed_on": "2025-11-28"}], "IND-ELEC", AS_OF) == (
        "fail", "IND-ELEC completed 2025-11-28 expired on 2026-11-28")
    assert check_induction([], "IND-WOOD", AS_OF) == ("fail", "no IND-WOOD on record")


def test_only_the_areas_own_induction_counts() -> None:
    inductions = [{"induction": "IND-ELEC", "completed_on": "2026-06-01"}]
    assert check_induction(inductions, "IND-WOOD", AS_OF)[0] == "fail"


def test_the_most_recent_of_several_records_is_used() -> None:
    inductions = [
        {"induction": "IND-ELEC", "completed_on": "2024-01-01"},  # expired
        {"induction": "IND-ELEC", "completed_on": "2026-05-01"},  # valid
    ]
    assert check_induction(inductions, "IND-ELEC", AS_OF) == (
        "pass", "IND-ELEC completed 2026-05-01, valid until 2027-04-30")


@pytest.mark.parametrize("inductions, expected_result", [
    (None, "fail"),             # missing means none on record
    ("IND-ELEC", "unclear"),    # not a list
    (["IND-ELEC"], "fail"),     # entries that aren't objects are ignored
])
def test_odd_induction_data_never_crashes(inductions: object, expected_result: str) -> None:
    assert check_induction(inductions, "IND-ELEC", AS_OF)[0] == expected_result


# ---------- the runner ----------

def make_application(application_id: str, areas: list[str]) -> Application:
    """A complete adult application asking for the given areas."""
    data = {"application_id": application_id,
            "applicant": {"name": "Asha Rao", "email": "a@b.c", "date_of_birth": "1990-01-01"},
            "guardian": None, "requested_areas": areas, "inductions": []}
    return Application(line_number=1, data=data)


def test_open_areas_get_every_check_and_closed_or_unknown_get_one_row() -> None:
    areas_file = load_areas(ROOT / "data" / "areas.json")
    rows = run_rule_checks([make_application("APP-1", ["LASER", "WOOD", "ROBOTICS", "WOOD"])], areas_file)
    assert [(row["area_id"], row["check"]) for row in rows] == [
        ("LASER", "area_open"),
        ("WOOD", "area_open"), ("WOOD", "age"), ("WOOD", "induction"),
        ("ROBOTICS", "area_open"),   # the repeated WOOD is checked only once
    ]


def test_rows_are_sorted_by_application_id() -> None:
    areas_file = load_areas(ROOT / "data" / "areas.json")
    rows = run_rule_checks([make_application("APP-2", ["ELEC"]), make_application("APP-1", ["ELEC"])], areas_file)
    assert [row["application_id"] for row in rows] == ["APP-1"] * 3 + ["APP-2"] * 3


# ---------- golden cases: CMT's real data (rules-spec section 4) ----------

@pytest.fixture(scope="module")
def cmt_rows() -> dict[tuple[int, str, str], tuple[str, str]]:
    """Rule results on CMT's data, keyed by (file line number, area_id, check)."""
    applications, _ = load_applications(ROOT / "data" / "applications.jsonl")
    current, _ = remove_superseded(applications)
    line_of = {a.data["application_id"]: a.line_number for a in current}
    rows = run_rule_checks(current, load_areas(ROOT / "data" / "areas.json"))
    return {(line_of[r["application_id"]], r["area_id"], r["check"]): (r["result"], r["detail"]) for r in rows}


@pytest.mark.parametrize("line, area_id, check, expected_result", [
    (124, "LASER", "area_open", "fail"),     # closed until 2027-02-15
    (34, "ROBOTICS", "area_open", "fail"),   # unknown area
    (7, "ELEC", "age", "unclear"),           # stated_age 19, date of birth says 15
    (180, "WOOD", "age", "fail"),            # 14, under min_age 16
    (153, "WOOD", "age", "fail"),            # 17, no guardian
    (39, "WOOD", "age", "pass"),             # 17, guardian named
    (58, "PRINT3D", "age", "pass"),          # 15, guardian named
    (135, "ELEC", "age", "pass"),            # 13, min 12, guardian named
    (61, "ELEC", "induction", "fail"),       # expired 2026-11-28
    (66, "ELEC", "induction", "pass"),       # 2025-12-10, valid until 2026-12-09
    (24, "WOOD", "induction", "pass"),       # done after submitting, before as_of
    (65, "ELEC", "induction", "pass"),
])
def test_golden_rule_results(cmt_rows: dict, line: int, area_id: str, check: str, expected_result: str) -> None:
    assert cmt_rows[(line, area_id, check)][0] == expected_result


def test_golden_closed_and_unknown_areas_get_only_their_area_open_row(cmt_rows: dict) -> None:
    assert (124, "LASER", "age") not in cmt_rows
    assert (34, "ROBOTICS", "age") not in cmt_rows
    assert cmt_rows[(34, "ROBOTICS", "area_open")] == ("fail", "unknown area")
