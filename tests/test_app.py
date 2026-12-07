"""Tests for the review app: list and filters, the detail page, decisions, history and the export.

Input:  CMT's data/ and an offline pipeline run into a temporary folder
Output: pytest results

The golden lines from rules-spec §6: line 72 (an <img onerror> in project_idea), line 181
(<script> in the name) and line 43 ("Robert'); DROP TABLE applications;--").
"""
import csv
import io
import sqlite3
from pathlib import Path

import pytest

from app import db
from app.__main__ import main as app_main
from app.data import build_rows, filter_rows, load_review_data
from app.routes import create_app
from brasswork.cli import main as pipeline_main

ROOT = Path(__file__).resolve().parent.parent
IMG_APP = "APP-61534"     # line 72
SCRIPT_APP = "APP-43224"  # line 181
SQL_APP = "APP-85552"     # line 43


@pytest.fixture(scope="module")
def output_folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The pipeline's output for CMT's data, made once for all tests in this file (offline, so no network)."""
    folder = tmp_path_factory.mktemp("output")
    assert pipeline_main(["--input", str(ROOT / "data"), "--output", str(folder), "--offline"]) == 0
    return folder


@pytest.fixture
def client(output_folder: Path, tmp_path: Path):
    """A test browser for the app, with a new empty decisions database for every test."""
    app = create_app(load_review_data(ROOT / "data", output_folder), tmp_path / "decisions.db")
    return app.test_client()


def decide(client, application_id: str, decision: str, reason: str = "", reviewer: str = "Asha"):
    """Post the decision form like a browser would."""
    return client.post(f"/applications/{application_id}/decisions",
                       data={"decision": decision, "reason": reason, "reviewer": reviewer})


# ---------- the list ----------

def test_the_list_shows_every_current_application(client) -> None:
    page = client.get("/").get_data(as_text=True)
    assert "Showing 205 of 205 current applications" in page
    assert "APP-76366" not in page  # superseded: replaced by APP-24485
    assert "APP-24485" in page


def test_filters_narrow_the_list(client) -> None:
    page = client.get("/?search=app-6153").get_data(as_text=True)
    assert "Showing 1 of 205" in page and IMG_APP in page
    decide(client, IMG_APP, "book_induction")
    assert "Showing 1 of 205" in client.get("/?decision=book_induction").get_data(as_text=True)
    assert "Showing 204 of 205" in client.get("/?decision=none").get_data(as_text=True)


def test_filter_rows_by_hand() -> None:
    rows = [
        {"application_id": "APP-1", "name": "Asha Rao", "areas": ["ELEC"], "rules": "fail",
         "needs_review": True, "decision": ""},
        {"application_id": "APP-2", "name": "Ben Ong", "areas": ["WOOD", "ELEC"], "rules": "pass",
         "needs_review": False, "decision": "decline"},
    ]
    ids = lambda kept: [row["application_id"] for row in kept]  # noqa: E731 - tiny helper for this test
    assert ids(filter_rows(rows)) == ["APP-1", "APP-2"]          # no filters keeps everything
    assert ids(filter_rows(rows, search="  ASHA ")) == ["APP-1"]  # case and spaces don't matter
    assert ids(filter_rows(rows, area="WOOD")) == ["APP-2"]
    assert ids(filter_rows(rows, rules="fail")) == ["APP-1"]
    assert ids(filter_rows(rows, review="no")) == ["APP-2"]
    assert ids(filter_rows(rows, decision="none")) == ["APP-1"]
    assert ids(filter_rows(rows, area="ELEC", decision="decline")) == ["APP-2"]


def test_the_list_counts_the_worst_rule_result(output_folder: Path) -> None:
    rows = {row["application_id"]: row for row in build_rows(load_review_data(ROOT / "data", output_folder), {})}
    assert rows["APP-12325"]["rules"] == "fail"  # age 14 for WOOD (rules-spec §4.2)


# ---------- the detail page ----------

def test_the_detail_page_shows_the_application_the_rules_and_a_labelled_draft(client) -> None:
    page = client.get("/applications/APP-12325").get_data(as_text=True)
    assert "age 14 on 2026-12-01; minimum age is 16" in page   # a rule result from rule_checks.csv
    assert "DRAFT · NOT A DECISION" in page
    assert "No decision yet." in page
    assert 'checked' not in page  # the draft never pre-selects a decision


def test_the_newer_submission_says_what_it_replaced(client) -> None:
    assert "replaced the earlier APP-76366" in client.get("/applications/APP-24485").get_data(as_text=True)


def test_html_in_applicant_text_is_shown_as_text_not_run(client) -> None:
    """Lines 72 and 181: the browser must receive escaped text, never a live tag."""
    page = client.get(f"/applications/{IMG_APP}").get_data(as_text=True)
    assert "&lt;img src=x onerror=" in page and "<img src=x" not in page
    page = client.get(f"/applications/{SCRIPT_APP}").get_data(as_text=True)
    assert "&lt;script&gt;alert(" in page and "<script>alert(" not in page
    page = client.get("/?search=hema").get_data(as_text=True)  # the name is in the list too
    assert "<script>alert(" not in page


def test_an_unknown_application_is_404(client) -> None:
    assert client.get("/applications/APP-00000").status_code == 404
    assert decide(client, "APP-00000", "book_induction").status_code == 404


# ---------- decisions ----------

def test_sql_in_the_data_is_stored_as_text(client) -> None:
    """Line 43: the name and a reason that look like SQL change nothing in the database."""
    reason = "Robert'); DROP TABLE decisions;--"
    assert decide(client, SQL_APP, "decline", reason=reason).status_code == 302
    page = client.get(f"/applications/{SQL_APP}").get_data(as_text=True)
    assert "Robert&#39;); DROP TABLE decisions;--" in page  # saved and shown, table still there
    assert reason in client.get("/decisions.csv").get_data(as_text=True)


@pytest.mark.parametrize("decision, reason, reviewer, message", [
    ("decline", "   ", "Asha", "A decline needs a reason."),
    ("approve", "", "Asha", "Choose one of the three decisions."),
    ("", "", "Asha", "Choose one of the three decisions."),
    ("book_induction", "", " ", "Enter your name"),
])
def test_a_bad_decision_is_refused_and_nothing_is_saved(client, decision, reason, reviewer, message) -> None:
    response = decide(client, IMG_APP, decision, reason=reason, reviewer=reviewer)
    assert response.status_code == 400
    assert message in response.get_data(as_text=True)
    assert client.get("/decisions.csv").get_data(as_text=True).count("\n") == 1  # header only


def test_a_new_decision_is_added_and_the_old_one_stays_in_the_history(client) -> None:
    decide(client, IMG_APP, "more_information", reason="Which weekend suits you?")
    decide(client, IMG_APP, "book_induction")
    page = client.get(f"/applications/{IMG_APP}?saved=1").get_data(as_text=True)
    assert "Decision saved." in page
    assert page.index("Book an induction") < page.index("Which weekend suits you?")  # newest first
    rows = list(csv.DictReader(io.StringIO(client.get("/decisions.csv").get_data(as_text=True))))
    assert [row["decision"] for row in rows] == ["more_information", "book_induction"]  # oldest first


def test_the_export_is_a_utf8_csv_download(client) -> None:
    decide(client, "APP-41164", "decline", reason="المساحة ممتلئة")  # line 131: Arabic text survives
    response = client.get("/decisions.csv")
    assert response.headers["Content-Disposition"] == "attachment; filename=decisions.csv"
    text = response.data.decode("utf-8")
    assert text.splitlines()[0] == "decision_id,application_id,decision,reason,reviewer,decided_at"
    assert "APP-41164,decline,المساحة ممتلئة,Asha," in text


def test_the_database_refuses_to_change_or_delete_a_decision(tmp_path: Path) -> None:
    connection = db.connect(tmp_path / "decisions.db")
    db.add_decision(connection, "APP-1", "decline", "Too young", "Asha")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        connection.execute("UPDATE decisions SET decision = 'book_induction'")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        connection.execute("DELETE FROM decisions")
    with pytest.raises(sqlite3.IntegrityError):  # the table's own CHECK, even without check_decision
        connection.execute("INSERT INTO decisions (application_id, decision, reason, reviewer, decided_at) "
                           "VALUES ('APP-1', 'decline', '', 'Asha', 'now')")
    assert db.latest_decisions(connection)["APP-1"]["reason"] == "Too young"


# ---------- starting the app ----------

def test_the_app_will_not_start_before_the_pipeline_has_run(tmp_path: Path, capsys) -> None:
    assert app_main(["--input", str(ROOT / "data"), "--output", str(tmp_path / "empty")]) == 1
    assert "run the pipeline first" in capsys.readouterr().err
