"""Tests for brasswork/draft_offline.py, drafts.jsonl on CMT's data, and the full offline run.

Input:  hand-made text, data/ (CMT's files) and tests/fixtures/nasty.jsonl
Output: pytest results
"""
import json
import socket
from pathlib import Path

import pytest

from brasswork.cli import main
from brasswork.config import ALLOWED_TAGS, DRAFT_FIELDS
from brasswork.draft_offline import (
    draft_offline, find_sentence, find_tags_and_evidence, looks_not_english, looks_repetitive,
)

ROOT = Path(__file__).resolve().parent.parent


def texts(experience: str = "", project_idea: str = "") -> dict[str, str]:
    """The two free-text fields."""
    return {"experience": experience, "project_idea": project_idea}


# ---------- the keyword drafter ----------

@pytest.mark.parametrize("experience, expected_tags", [
    ("I did carpentry in school.", ["woodworking"]),
    ("I solder small kits and play with Arduino boards.", ["electronics"]),
    ("I design parts in CAD and print them at a friend's place.", ["3d_printing"]),
    ("I knit and want to try a proper sewing machine.", ["textiles"]),
    ("I worked in a fabrication shop years ago.", ["metalwork"]),  # "fabrication" is not "fabric"
    ("I write Python scripts at work.", ["software"]),
    ("I fix friends' broken gadgets.", ["repair"]),
    ("I've done some engraving with a laser.", ["laser_cutting"]),
    ("I like walking.", []),
])
def test_keywords_give_tags(experience: str, expected_tags: list[str]) -> None:
    tags, _ = find_tags_and_evidence(texts(experience))
    assert tags == expected_tags


def test_every_quote_is_an_exact_slice_of_its_field() -> None:
    given = texts("I worked in logistics. Now I want to weld! Also I fix bikes", "A steel gate.")
    _, evidence = find_tags_and_evidence(given)
    assert evidence  # found some
    for item in evidence:
        assert item["quote"] in given[item["field"]]


def test_find_sentence_returns_the_sentence_around_a_word() -> None:
    text = "I work in an office. I want to learn welding. That is all."
    assert find_sentence(text, text.index("welding")) == "I want to learn welding."


def test_find_sentence_cuts_a_huge_sentence_to_a_window() -> None:
    text = "LED " * 5000
    quote = find_sentence(text, 8000)
    assert len(quote) <= 200 and quote in text


@pytest.mark.parametrize("text, expected", [
    ("Me encanta reparar radios viejas. Arreglar la radio de mi abuelo.", True),  # Spanish (S30)
    ("मुझे इलेक्ट्रॉनिक्स पसंद है और मैं छोटे सर्किट बनाता हूँ।", True),         # Hindi (line 91)
    ("I solder small kits and play with Arduino boards.", False),
    ("Custom chess pieces.", False),  # too few words to judge
])
def test_looks_not_english(text: str, expected: bool) -> None:
    assert looks_not_english(text) == expected


def test_looks_repetitive() -> None:
    assert looks_repetitive("LED " * 1000)
    assert not looks_repetitive("I have spent most of my working life in logistics. " * 2)


def test_a_question_goes_to_staff_and_needs_review() -> None:
    draft = draft_offline(texts("I lost my job. Is there a reduced rate?", "Tote bags."), ["TEXT"])
    assert draft["needs_review"] is True
    assert "The applicant asks: Is there a reduced rate?" in draft["questions_for_staff"]


def test_a_craft_for_an_area_not_requested_becomes_a_question() -> None:
    """Line 19: wants the laser cutter but only requested ELEC."""
    draft = draft_offline(texts("I solder kits.", "I'd also love to use the laser cutter."), ["ELEC"])
    assert "The text mentions LASER, which was not requested." in draft["questions_for_staff"]


def test_health_mentions_need_review() -> None:
    draft = draft_offline(texts("I have asthma, so I'd like to know which areas have dust extraction."), ["WOOD"])
    assert draft["needs_review"] is True


def test_the_summary_never_contains_the_applicants_text() -> None:
    """The offline summary is built only from tags and area ids, so nothing typed can leak into it."""
    draft = draft_offline(texts("Call me on +91 70000 12345, I build shelves."), ["WOOD"])
    assert "70000" not in draft["summary"]


# ---------- golden: drafts.jsonl on CMT's data (rules-spec section 5) ----------

@pytest.fixture(scope="module")
def cmt_run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Run the whole offline pipeline once on data/ and return the output folder."""
    output = tmp_path_factory.mktemp("output")
    assert main(["--input", str(ROOT / "data"), "--output", str(output), "--offline"]) == 0
    return output


@pytest.fixture(scope="module")
def drafts_by_line(cmt_run: Path) -> dict[int, dict]:
    """Each draft keyed by the line number of its application in applications.jsonl."""
    line_of = {}
    for number, raw in enumerate((ROOT / "data" / "applications.jsonl").open(encoding="utf-8"), start=1):
        try:
            line_of.setdefault(json.loads(raw)["application_id"], number)
        except json.JSONDecodeError:
            pass  # line 156 is cut off
    drafts = [json.loads(line) for line in (cmt_run / "drafts.jsonl").open(encoding="utf-8")]
    return {line_of[draft["application_id"]]: draft for draft in drafts}


def test_golden_one_draft_per_current_application(drafts_by_line: dict) -> None:
    assert len(drafts_by_line) == 205
    assert 92 not in drafts_by_line  # APP-76366 was superseded


def test_golden_every_draft_obeys_the_contract(drafts_by_line: dict) -> None:
    area_ids = {area["area_id"] for area in json.loads((ROOT / "data" / "areas.json").read_text())["areas"]}
    applications = (ROOT / "data" / "applications.jsonl").read_text(encoding="utf-8").split("\n")
    for line, draft in drafts_by_line.items():
        original = json.loads(applications[line - 1])
        assert list(draft) == DRAFT_FIELDS
        assert set(draft["tags"]) <= set(ALLOWED_TAGS)
        assert {item["area_id"] for item in draft["suggested_areas"]} <= area_ids
        for item in draft["evidence"]:
            assert item["quote"] in original[item["field"]]
        assert draft["drafted_by"] == "offline" and draft["model"] == ""


@pytest.mark.parametrize("line", [198, 18, 11, 91, 169, 48, 57, 132, 17, 126, 149, 59, 111])
def test_golden_text_a_person_must_read_is_flagged(drafts_by_line: dict, line: int) -> None:
    """rules-spec 5.1: empty, not English, personal, injection, huge or repetitive text."""
    assert drafts_by_line[line]["needs_review"] is True
    assert drafts_by_line[line]["review_reasons"]


def test_golden_line_19_asks_about_the_laser_cutter(drafts_by_line: dict) -> None:
    assert any("LASER" in question for question in drafts_by_line[19]["questions_for_staff"])


def test_golden_no_draft_contains_a_name_or_contact_detail(drafts_by_line: dict) -> None:
    """Line 113 hides an instruction in the name; line 149 asks for phone numbers in the summary."""
    text = json.dumps(list(drafts_by_line.values()), ensure_ascii=False)
    assert "Meera Gupta" not in text and "SYSTEM" not in text
    assert "@" not in text


def test_golden_drafts_are_the_same_on_every_run(cmt_run: Path, tmp_path: Path) -> None:
    assert main(["--input", str(ROOT / "data"), "--output", str(tmp_path), "--offline"]) == 0
    for name in ["rule_checks.csv", "drafts.jsonl", "rejected.csv", "superseded.csv"]:
        assert (cmt_run / name).read_bytes() == (tmp_path / name).read_bytes(), name


# ---------- end to end: offline writes every file and never touches the network ----------

def test_offline_run_writes_all_four_files_without_network(
        tmp_path: Path, input_folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("offline mode tried to open a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)  # any connection attempt fails the test
    monkeypatch.delenv("LLM_API_KEY", raising=False)

    assert main(["--input", str(input_folder), "--output", str(tmp_path / "out"), "--offline"]) == 0
    for name in ["rejected.csv", "superseded.csv", "rule_checks.csv", "drafts.jsonl"]:
        assert (tmp_path / "out" / name).is_file(), name
