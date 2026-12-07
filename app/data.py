"""Load what the review app shows, and build and filter the rows of the list page.

Input:  the data folder (applications.jsonl, areas.json) and the pipeline's output folder
        (rule_checks.csv, drafts.jsonl, superseded.csv)
Output: a ReviewData object, and list rows filtered the way the staff member asked

The app never checks rules or drafts anything itself: it shows the pipeline's results.
The applications are read with the pipeline's own load and dedup code, so the app lists
exactly the current applications the pipeline checked.
"""
import csv
import json
from dataclasses import dataclass
from pathlib import Path

from brasswork.dedup import remove_superseded
from brasswork.load import load_applications, load_areas

# The files the pipeline must have written before the app can start.
NEEDED_OUTPUT_FILES = ("rule_checks.csv", "drafts.jsonl", "superseded.csv")

# Left out of the list page's "worst result": a failed induction check only means the person
# still needs the induction staff are about to book, so it would mark almost every row "fail".
CHECKS_NOT_IN_OUTCOME = ("induction",)


@dataclass
class ReviewData:
    """Everything the pages need, keyed by application_id."""

    applications: dict[str, dict]          # the application as it was submitted
    line_numbers: dict[str, int]           # which line of applications.jsonl it came from
    rule_rows: dict[str, list[dict]]       # rows of rule_checks.csv
    drafts: dict[str, dict]                # lines of drafts.jsonl
    replaced: dict[str, list[str]]         # new id -> the older ids it replaced
    area_names: dict[str, str]             # area_id -> name, e.g. ELEC -> Electronics bench


def read_csv(path: Path) -> list[dict]:
    """All rows of a CSV file with a header line, as dicts."""
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def load_review_data(input_folder: Path, output_folder: Path) -> ReviewData:
    """Read the input data and the pipeline's output. Raises FileNotFoundError if something is missing."""
    needed = [input_folder / "applications.jsonl", input_folder / "areas.json"]
    needed += [output_folder / name for name in NEEDED_OUTPUT_FILES]
    for path in needed:
        if not path.is_file():
            raise FileNotFoundError(f"{path} not found: run the pipeline first "
                                    f"(python -m brasswork --input {input_folder} --output {output_folder})")

    applications, _ = load_applications(input_folder / "applications.jsonl")
    current, _ = remove_superseded(applications)
    areas_file = load_areas(input_folder / "areas.json")

    rule_rows: dict[str, list[dict]] = {}
    for row in read_csv(output_folder / "rule_checks.csv"):
        rule_rows.setdefault(row["application_id"], []).append(row)
    replaced: dict[str, list[str]] = {}
    for row in read_csv(output_folder / "superseded.csv"):
        replaced.setdefault(row["replaced_by"], []).append(row["application_id"])
    with (output_folder / "drafts.jsonl").open(encoding="utf-8") as file:
        drafts = [json.loads(line) for line in file if line.strip()]

    return ReviewData(
        applications={a.data["application_id"]: a.data for a in current},
        line_numbers={a.data["application_id"]: a.line_number for a in current},
        rule_rows=rule_rows,
        drafts={draft["application_id"]: draft for draft in drafts},
        replaced=replaced,
        area_names={area_id: area.get("name", area_id) for area_id, area in areas_file.areas.items()},
    )


def rule_outcome(rows: list[dict]) -> str:
    """One word for an application's rule checks: "fail" beats "unclear" beats "pass". Induction is left out.

    >>> rule_outcome([{"check": "age", "result": "pass"}, {"check": "availability", "result": "unclear"}])
    'unclear'
    >>> rule_outcome([{"check": "age", "result": "pass"}, {"check": "induction", "result": "fail"}])
    'pass'
    """
    results = {row["result"] for row in rows if row["check"] not in CHECKS_NOT_IN_OUTCOME}
    for outcome in ("fail", "unclear"):
        if outcome in results:
            return outcome
    return "pass" if results else "none"


def build_rows(data: ReviewData, latest: dict[str, dict]) -> list[dict]:
    """One row per current application for the list page, sorted by application_id.

    latest maps application_id -> the staff member's latest decision (from db.latest_decisions).
    """
    rows = []
    for application_id in sorted(data.applications):
        application = data.applications[application_id]
        draft = data.drafts.get(application_id, {})
        rows.append({
            "application_id": application_id,
            "name": application["applicant"]["name"],
            "areas": list(dict.fromkeys(application["requested_areas"])),
            "rules": rule_outcome(data.rule_rows.get(application_id, [])),
            "needs_review": draft.get("needs_review"),  # None when there is no draft
            "decision": latest.get(application_id, {}).get("decision", ""),
        })
    return rows


def filter_rows(rows: list[dict], search: str = "", area: str = "", rules: str = "",
                review: str = "", decision: str = "") -> list[dict]:
    """Keep the rows that match every filter that was given. An empty filter keeps everything.

    search:   part of the application_id or the name (case doesn't matter)
    area:     an area_id the person asked for
    rules:    pass / fail / unclear (the worst rule result, induction left out)
    review:   "yes" or "no" (the draft's needs_review flag)
    decision: a decision value, or "none" for applications with no decision yet
    """
    search = search.strip().casefold()
    kept = []
    for row in rows:
        if search and search not in row["application_id"].casefold() and search not in row["name"].casefold():
            continue
        if area and area not in row["areas"]:
            continue
        if rules and row["rules"] != rules:
            continue
        if review and row["needs_review"] is not (review == "yes"):
            continue
        if decision and row["decision"] != ("" if decision == "none" else decision):
            continue
        kept.append(row)
    return kept
