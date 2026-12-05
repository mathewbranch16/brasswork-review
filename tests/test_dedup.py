"""Tests for brasswork/dedup.py and superseded.csv (rules-spec section 3).

Input:  small hand-made applications, tests/fixtures/nasty.jsonl and data/applications.jsonl
Output: pytest results
"""
import csv
import shutil
from datetime import date
from pathlib import Path

import pytest

from brasswork.cli import main
from brasswork.dedup import normalise_name, parse_submitted_at, remove_superseded
from brasswork.load import Application, load_applications, parse_date

ROOT = Path(__file__).resolve().parent.parent
NASTY = ROOT / "tests" / "fixtures" / "nasty.jsonl"
CMT_APPLICATIONS = ROOT / "data" / "applications.jsonl"


def make_application(line_number: int, application_id: str, name: str = "Zoya Menon",
                     date_of_birth: object = "1995-03-07",
                     submitted_at: object = "2026-11-05T10:00:00+05:30",
                     email: str = "zoya@example.com") -> Application:
    """Build an Application the way load.py would, with only the fields dedup reads."""
    data = {
        "application_id": application_id,
        "submitted_at": submitted_at,
        "applicant": {"name": name, "email": email, "date_of_birth": date_of_birth},
        "requested_areas": ["WOOD"],
    }
    return Application(line_number=line_number, data=data)


def ids(applications: list[Application]) -> list[str]:
    """The application_ids of a list of applications, in order."""
    return [application.data["application_id"] for application in applications]


# ---------- the helpers ----------

@pytest.mark.parametrize("raw, expected", [
    ("Zoya Menon", "zoya menon"),
    ("ZOYA MENON", "zoya menon"),
    ("  Zoya    Menon  ", "zoya menon"),
    ("Zo​ya Menon", "zoya menon"),           # zero-width space inside the name
    ("Ｚｏｙａ Menon", "zoya menon"),  # full-width letters (NFKC)
    ("Δήμητρα", "δήμητρα"),                      # non-English names still work
])
def test_normalise_name(raw: str, expected: str) -> None:
    assert normalise_name(raw) == expected


@pytest.mark.parametrize("raw, expected", [
    ("1995-03-07", date(1995, 3, 7)),
    ("2012-02-29", date(2012, 2, 29)),  # a real leap day
    ("2010-02-30", None),               # impossible day
    ("1995/03/07", None),
    ("19950307", None),
    ("", None),
    (None, None),
    (19950307, None),
])
def test_parse_date(raw: object, expected: date | None) -> None:
    assert parse_date(raw) == expected


def test_parse_submitted_at_needs_a_time_zone_offset() -> None:
    assert parse_submitted_at("2026-11-05T10:00:00+05:30") is not None
    assert parse_submitted_at("2026-11-05T10:00:00") is None  # no offset: cannot compare safely
    assert parse_submitted_at("yesterday") is None
    assert parse_submitted_at(None) is None


# ---------- remove_superseded ----------

def test_latest_submitted_at_wins_even_when_it_comes_first_in_the_file() -> None:
    newer = make_application(53, "APP-NEW", submitted_at="2026-11-20T18:00:00+05:30")
    older = make_application(92, "APP-OLD", submitted_at="2026-11-05T10:00:00+05:30")
    current, superseded = remove_superseded([newer, older])
    assert ids(current) == ["APP-NEW"]
    assert superseded == [{"application_id": "APP-OLD", "replaced_by": "APP-NEW"}]


def test_name_differences_in_case_spacing_and_invisible_characters_still_match() -> None:
    first = make_application(1, "APP-1", name="zoya menon")
    second = make_application(2, "APP-2", name=" ZOYA​  MENON", submitted_at="2026-11-06T10:00:00+05:30")
    _, superseded = remove_superseded([first, second])
    assert superseded == [{"application_id": "APP-1", "replaced_by": "APP-2"}]


def test_times_in_different_offsets_are_compared_as_real_moments() -> None:
    """10:00 IST is 04:30 UTC, so 05:00 UTC on the same day is the later submission."""
    india = make_application(1, "APP-IST", submitted_at="2026-11-20T10:00:00+05:30")
    london = make_application(2, "APP-UTC", submitted_at="2026-11-20T05:00:00+00:00")
    current, _ = remove_superseded([london, india])
    assert ids(current) == ["APP-UTC"]


def test_equal_times_are_won_by_the_later_line() -> None:
    first = make_application(10, "APP-A")
    second = make_application(20, "APP-B")
    current, _ = remove_superseded([first, second])
    assert ids(current) == ["APP-B"]


def test_siblings_sharing_an_email_are_not_merged() -> None:
    """The Kulkarni case: same family email, different names and birthdays."""
    kiran = make_application(58, "APP-62677", name="Kiran Kulkarni", date_of_birth="2011-03-23",
                             email="kulkarni.family@example.net")
    divya = make_application(135, "APP-92817", name="Divya Kulkarni", date_of_birth="2013-09-29",
                             email="kulkarni.family@example.net")
    current, superseded = remove_superseded([kiran, divya])
    assert ids(current) == ["APP-62677", "APP-92817"]
    assert superseded == []


def test_same_name_with_a_different_birthday_is_not_merged() -> None:
    first = make_application(1, "APP-1", date_of_birth="1995-03-07")
    second = make_application(2, "APP-2", date_of_birth="1996-03-07")
    _, superseded = remove_superseded([first, second])
    assert superseded == []


@pytest.mark.parametrize("bad_date_of_birth", [None, "", "2010-02-30", "unknown"])
def test_a_record_without_a_valid_birthday_is_never_merged(bad_date_of_birth: object) -> None:
    first = make_application(1, "APP-1", date_of_birth=bad_date_of_birth)
    second = make_application(2, "APP-2", date_of_birth=bad_date_of_birth)
    _, superseded = remove_superseded([first, second])
    assert superseded == []


def test_a_record_without_a_readable_submitted_at_is_never_merged() -> None:
    first = make_application(1, "APP-1", submitted_at="2026-11-05T10:00:00")  # no offset
    second = make_application(2, "APP-2")
    _, superseded = remove_superseded([first, second])
    assert superseded == []


def test_three_submissions_all_point_to_the_latest() -> None:
    applications = [
        make_application(1, "APP-C", submitted_at="2026-11-01T10:00:00+05:30"),
        make_application(2, "APP-A", submitted_at="2026-11-09T10:00:00+05:30"),
        make_application(3, "APP-B", submitted_at="2026-11-05T10:00:00+05:30"),
    ]
    current, superseded = remove_superseded(applications)
    assert ids(current) == ["APP-A"]
    assert superseded == [  # sorted by application_id
        {"application_id": "APP-B", "replaced_by": "APP-A"},
        {"application_id": "APP-C", "replaced_by": "APP-A"},
    ]


def test_current_applications_keep_file_order() -> None:
    applications = [make_application(i, f"APP-{i}", name=f"Person {i}") for i in range(1, 6)]
    current, _ = remove_superseded(applications)
    assert ids(current) == ["APP-1", "APP-2", "APP-3", "APP-4", "APP-5"]


# ---------- golden cases: CMT's real file (rules-spec section 3) ----------

def test_golden_cmt_file_supersedes_exactly_one_application() -> None:
    applications, _ = load_applications(CMT_APPLICATIONS)
    current, superseded = remove_superseded(applications)
    assert superseded == [{"application_id": "APP-76366", "replaced_by": "APP-24485"}]
    assert len(current) == 205


def test_golden_kulkarni_siblings_both_stay_current() -> None:
    applications, _ = load_applications(CMT_APPLICATIONS)
    current, _ = remove_superseded(applications)
    assert {"APP-62677", "APP-92817"} <= set(ids(current))


# ---------- end to end through the command line ----------

def test_cli_writes_superseded_csv(tmp_path: Path) -> None:
    input_folder = tmp_path / "input"
    input_folder.mkdir()
    shutil.copy(NASTY, input_folder / "applications.jsonl")

    exit_code = main(["--input", str(input_folder), "--output", str(tmp_path / "out"), "--offline"])

    assert exit_code == 0
    with (tmp_path / "out" / "superseded.csv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert rows == [{"application_id": "APP-T001", "replaced_by": "APP-T019"}]
