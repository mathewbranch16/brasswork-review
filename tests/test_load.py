"""Tests for brasswork/load.py and the rejected.csv it leads to (rules-spec section 2).

Input:  tests/fixtures/nasty.jsonl (our own bad lines) and data/applications.jsonl (CMT's file)
Output: pytest results
"""
import csv
from pathlib import Path

import pytest

from brasswork.cli import main
from brasswork.load import find_missing_fields, load_applications, load_areas, parse_line, recover_application_id

ROOT = Path(__file__).resolve().parent.parent
NASTY = ROOT / "tests" / "fixtures" / "nasty.jsonl"
CMT_APPLICATIONS = ROOT / "data" / "applications.jsonl"


def valid_object() -> dict:
    """A minimal object that passes every required-field check."""
    return {
        "application_id": "APP-1",
        "applicant": {"name": "Asha Rao", "email": "asha@example.com", "phone": ""},
        "requested_areas": ["WOOD"],
    }


# ---------- parse_line: one raw line -> object or one reason ----------

@pytest.mark.parametrize("raw, expected_reason", [
    (b"", "empty line"),
    (b"  \t \r\n", "empty line"),
    (b'{"name": "\xff"}', "not valid UTF-8"),
    (b'["a", "list"]', "not a JSON object"),
    (b"null", "not a JSON object"),
    (b"42", "not a JSON object"),
])
def test_parse_line_rejects_unusable_lines(raw: bytes, expected_reason: str) -> None:
    data, _, reasons = parse_line(raw)
    assert data is None
    assert reasons == [expected_reason]


def test_parse_line_reports_invalid_json_and_recovers_the_id() -> None:
    data, application_id, reasons = parse_line(b'{"application_id": "APP-9", "applicant": {\n')
    assert data is None
    assert application_id == "APP-9"
    assert reasons[0].startswith("invalid JSON: ")
    assert "line 1" in reasons[0]  # the line ending is removed before parsing


def test_parse_line_ignores_a_byte_order_mark() -> None:
    data, application_id, reasons = parse_line('﻿{"application_id": "APP-1"}\n'.encode("utf-8"))
    assert data == {"application_id": "APP-1"}
    assert application_id == "APP-1"
    assert reasons == []


def test_recover_application_id_returns_empty_when_there_is_none() -> None:
    assert recover_application_id("{not json") == ""


# ---------- find_missing_fields: the four required things ----------

def test_a_complete_object_has_no_problems() -> None:
    assert find_missing_fields(valid_object()) == []


@pytest.mark.parametrize("change, expected_reason", [
    ({"application_id": ""}, "missing application_id"),
    ({"application_id": 123}, "missing application_id"),
    ({"applicant": {"name": "  ", "email": "a@b.c"}}, "missing applicant name"),
    ({"applicant": {"name": "Asha", "email": " ", "phone": None}}, "no contact details: email and phone are both empty"),
    ({"requested_areas": []}, "no requested areas"),
    ({"requested_areas": "WOOD"}, "no requested areas"),
    ({"requested_areas": ["WOOD", 5]}, "no requested areas"),
    ({"requested_areas": None}, "no requested areas"),
])
def test_each_missing_required_field_gives_its_reason(change: dict, expected_reason: str) -> None:
    data = {**valid_object(), **change}
    assert find_missing_fields(data) == [expected_reason]


def test_a_phone_alone_is_enough_contact() -> None:
    data = {**valid_object(), "applicant": {"name": "Asha", "email": "", "phone": "+91 70000 00000"}}
    assert find_missing_fields(data) == []


def test_an_applicant_that_is_not_an_object_counts_as_empty() -> None:
    data = {**valid_object(), "applicant": "Just A String"}
    assert find_missing_fields(data) == [
        "missing applicant name",
        "no contact details: email and phone are both empty",
    ]


def test_other_odd_fields_are_not_rejections() -> None:
    """Bad date of birth, unknown area, no time zone: kept here, judged by the rule checks later."""
    data = {**valid_object(), "requested_areas": ["ROBOTICS"], "availability": {"timezone": None}}
    data["applicant"]["date_of_birth"] = "2010-02-30"
    assert find_missing_fields(data) == []


# ---------- load_applications on our nasty fixture ----------

def test_nasty_fixture_keeps_exactly_the_valid_lines() -> None:
    applications, _ = load_applications(NASTY)
    assert [application.line_number for application in applications] == [1, 17, 18, 19, 20, 22]


def test_nasty_fixture_records_every_reason_for_every_bad_line() -> None:
    _, rejections = load_applications(NASTY)
    by_line = {row["line_number"]: row for row in rejections}

    assert sorted(by_line) == [2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 21]
    assert by_line[2]["reason"] == "empty line"  # a blank line in the middle is rejected
    assert by_line[3]["application_id"] == "APP-T003"  # id recovered from broken JSON
    assert by_line[6]["reason"] == "not valid UTF-8"
    assert by_line[15]["reason"] == "duplicate application_id (first seen on line 1)"
    assert by_line[16]["reason"] == (
        "missing applicant name; no contact details: email and phone are both empty; no requested areas"
    )


def test_an_id_first_seen_on_a_rejected_line_is_not_a_duplicate() -> None:
    """Line 3 (broken JSON) has APP-T003; line 20 reuses it and is valid."""
    applications, _ = load_applications(NASTY)
    ids = [application.data["application_id"] for application in applications]
    assert "APP-T003" in ids


def test_non_english_text_survives_loading() -> None:
    applications, _ = load_applications(NASTY)
    names = [application.data["applicant"]["name"] for application in applications]
    assert "Δήμητρα Παπαδοπούλου" in names


def test_the_newline_at_the_end_of_the_file_is_not_a_rejection(tmp_path: Path) -> None:
    path = tmp_path / "applications.jsonl"
    path.write_text('{"application_id": "APP-1", "applicant": {"name": "A", "email": "a@b.c"}, '
                    '"requested_areas": ["WOOD"]}\n', encoding="utf-8")
    applications, rejections = load_applications(path)
    assert len(applications) == 1
    assert rejections == []


# ---------- golden cases: CMT's real file (rules-spec section 2) ----------

def test_golden_cmt_file_has_exactly_four_rejections() -> None:
    applications, rejections = load_applications(CMT_APPLICATIONS)
    summary = [(row["line_number"], row["application_id"], row["reason"].split(":")[0]) for row in rejections]
    assert summary == [
        (38, "APP-99744", "no contact details"),
        (70, "APP-41327", "duplicate application_id (first seen on line 32)"),
        (116, "APP-99745", "no requested areas"),
        (156, "APP-40318", "invalid JSON"),
    ]
    assert len(applications) == 206


# ---------- end to end through the command line ----------

def test_cli_writes_rejected_csv_in_utf8(tmp_path: Path, input_folder: Path) -> None:
    output_folder = tmp_path / "output"  # does not exist yet: the CLI creates it

    exit_code = main(["--input", str(input_folder), "--output", str(output_folder), "--offline"])

    assert exit_code == 0
    with (output_folder / "rejected.csv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert list(rows[0].keys()) == ["line_number", "application_id", "reason"]
    assert len(rows) == 16


def test_cli_returns_1_when_the_input_file_is_missing(tmp_path: Path) -> None:
    exit_code = main(["--input", str(tmp_path), "--output", str(tmp_path / "out"), "--offline"])
    assert exit_code == 1


def test_cli_returns_1_when_areas_json_is_missing(tmp_path: Path, input_folder: Path) -> None:
    (input_folder / "areas.json").unlink()
    exit_code = main(["--input", str(input_folder), "--output", str(tmp_path / "out"), "--offline"])
    assert exit_code == 1


def test_cli_returns_1_when_areas_json_is_broken(tmp_path: Path, input_folder: Path) -> None:
    (input_folder / "areas.json").write_text('{"as_of": "not a date", "areas": []}', encoding="utf-8")
    exit_code = main(["--input", str(input_folder), "--output", str(tmp_path / "out"), "--offline"])
    assert exit_code == 1


# ---------- load_areas ----------

def test_load_areas_reads_the_reference_values_from_the_file() -> None:
    areas_file = load_areas(ROOT / "data" / "areas.json")
    assert str(areas_file.as_of) == "2026-12-01"
    assert areas_file.slot_timezone == "Asia/Kolkata"
    assert list(areas_file.areas) == ["WOOD", "ELEC", "PRINT3D", "LASER", "TEXT", "METAL"]


def test_load_areas_refuses_a_file_without_a_readable_as_of(tmp_path: Path) -> None:
    path = tmp_path / "areas.json"
    path.write_text('{"as_of": "1 Dec", "slot_timezone": "Asia/Kolkata", "areas": []}', encoding="utf-8")
    with pytest.raises(ValueError, match="as_of"):
        load_areas(path)
