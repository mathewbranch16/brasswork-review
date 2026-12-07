"""The SQLite database for staff decisions, kept as an append-only history.

Input:  decisions recorded in the app
Output: rows in the decisions table, and the text of decisions.csv

A new decision is always a new row; nothing is ever changed or deleted (the triggers below
make the database itself refuse UPDATE and DELETE). An application's current decision is
simply its newest row, and the older rows are its history.
Every query uses ? placeholders, never f-strings, so text like "Robert'); DROP TABLE ...;--"
is stored as plain text and can't change the SQL.
"""
import csv
import io
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from brasswork.config import DECISION_COLUMNS, DECISION_LABELS

SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    decision_id    INTEGER PRIMARY KEY AUTOINCREMENT,  -- grows by one with every decision
    application_id TEXT NOT NULL,
    decision       TEXT NOT NULL CHECK (decision IN ('book_induction', 'more_information', 'decline')),
    reason         TEXT NOT NULL DEFAULT '',
    reviewer       TEXT NOT NULL CHECK (trim(reviewer) != ''),
    decided_at     TEXT NOT NULL,                      -- UTC, e.g. 2026-12-07T10:15:00+00:00
    CHECK (decision != 'decline' OR trim(reason) != '')  -- a decline always has a reason
);
CREATE TRIGGER IF NOT EXISTS decisions_no_update BEFORE UPDATE ON decisions
BEGIN SELECT RAISE(ABORT, 'decisions are append-only'); END;
CREATE TRIGGER IF NOT EXISTS decisions_no_delete BEFORE DELETE ON decisions
BEGIN SELECT RAISE(ABORT, 'decisions are append-only'); END;
"""


def connect(path: Path) -> sqlite3.Connection:
    """Open (or create) the database and make sure the table and triggers exist."""
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row  # rows can be read by column name: row["decision"]
    connection.executescript(SCHEMA)
    return connection


def check_decision(decision: str, reason: str, reviewer: str) -> list[str]:
    """What is wrong with a decision before it is saved (an empty list means it's fine).

    The table's CHECK rules say the same thing; this gives the staff member readable messages.
    """
    problems = []
    if decision not in DECISION_LABELS:
        problems.append("Choose one of the three decisions.")
    if decision == "decline" and not reason.strip():
        problems.append("A decline needs a reason.")
    if not reviewer.strip():
        problems.append("Enter your name, so the history shows who decided.")
    return problems


def add_decision(connection: sqlite3.Connection, application_id: str, decision: str,
                 reason: str, reviewer: str) -> int:
    """Save one decision as a new row and return its decision_id. Raises ValueError if it's not valid."""
    problems = check_decision(decision, reason, reviewer)
    if problems:
        raise ValueError(" ".join(problems))
    decided_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with connection:  # commits if everything worked, rolls back if not
        cursor = connection.execute(
            "INSERT INTO decisions (application_id, decision, reason, reviewer, decided_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (application_id, decision, reason.strip(), reviewer.strip(), decided_at),
        )
    return cursor.lastrowid


def history(connection: sqlite3.Connection, application_id: str) -> list[dict]:
    """Every decision for one application, newest first."""
    rows = connection.execute(
        "SELECT * FROM decisions WHERE application_id = ? ORDER BY decision_id DESC", (application_id,))
    return [dict(row) for row in rows]


def latest_decisions(connection: sqlite3.Connection) -> dict[str, dict]:
    """The newest decision of every application that has one: application_id -> row."""
    rows = connection.execute(
        "SELECT * FROM decisions WHERE decision_id IN "
        "(SELECT MAX(decision_id) FROM decisions GROUP BY application_id)")
    return {row["application_id"]: dict(row) for row in rows}


def decisions_csv(connection: sqlite3.Connection) -> str:
    """decisions.csv as text: every decision ever recorded, oldest first, history included."""
    rows = connection.execute("SELECT * FROM decisions ORDER BY decision_id")
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=DECISION_COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(dict(row) for row in rows)
    return buffer.getvalue()
