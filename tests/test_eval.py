"""Tests for brasswork/eval.py: the measures, the n/a cases, and eval.md from an offline run.

Input:  hand-made samples and drafts, and CMT's data/
Output: pytest results
"""
import json
from pathlib import Path

import pytest

from brasswork import draft_llm, eval as evaluation
from brasswork.eval import (
    consistency, divide, f1_score, fallback_warnings, main, percentile, review_matrix, tag_scores,
)

ROOT = Path(__file__).resolve().parent.parent


def sample(sample_id: str, tags: list[str], review: bool = False) -> dict:
    """A labelled sample with the given expected answers."""
    return {"sample_id": sample_id, "experience": "", "project_idea": "",
            "expected_tags": tags, "expected_needs_review": review}


def draft(sample_id: str, tags: list[str], review: bool = False) -> dict:
    """A drafted answer for a sample (verify.py puts the sample_id in application_id)."""
    return {"application_id": sample_id, "tags": tags, "needs_review": review,
            "drafted_by": "offline", "seconds": 0.1}


# ---------- small measures ----------

def test_divide_by_zero_is_none_not_a_crash() -> None:
    assert divide(3, 4) == 0.75
    assert divide(0, 0) is None


@pytest.mark.parametrize("precision, recall, expected", [(1.0, 1.0, 1.0), (0.5, 1.0, 2 / 3), (0.0, 0.0, 0.0)])
def test_f1_score(precision: float, recall: float, expected: float) -> None:
    assert f1_score(precision, recall) == pytest.approx(expected)


def test_f1_score_is_none_when_precision_or_recall_is_missing() -> None:
    assert f1_score(None, 1.0) is None
    assert f1_score(1.0, None) is None


@pytest.mark.parametrize("values, percent, expected", [
    ([5], 95, 5),
    (list(range(1, 21)), 95, 19),   # 95% of 20 = 19th value
    (list(range(1, 101)), 95, 95),
    ([3, 1, 2], 50, 2),             # sorts first
])
def test_percentile_uses_the_nearest_rank(values: list, percent: float, expected: float) -> None:
    assert percentile(values, percent) == expected


# ---------- tag scores ----------

def test_tag_scores_by_hand() -> None:
    """Worked example: two samples, one correct tag, one extra, one missed."""
    samples = [sample("S1", ["woodworking", "repair"]), sample("S2", ["textiles"])]
    drafts = [draft("S1", ["woodworking", "software"]), draft("S2", ["textiles"])]
    scores = tag_scores(samples, drafts)
    wood, repair, software = (scores["per_tag"][tag] for tag in ("woodworking", "repair", "software"))
    assert (wood["tp"], wood["precision"], wood["recall"]) == (1, 1.0, 1.0)
    assert (repair["fn"], repair["recall"], repair["precision"]) == (1, 0.0, None)  # never predicted
    assert (software["fp"], software["precision"], software["recall"]) == (1, 0.0, None)  # never labelled
    assert scores["micro_precision"] == pytest.approx(2 / 3)  # 2 correct of 3 predicted
    assert scores["micro_recall"] == pytest.approx(2 / 3)     # 2 found of 3 labelled
    assert scores["exact_match"] == 0.5


def test_a_tag_nobody_has_gives_n_a_not_a_crash() -> None:
    """laser_cutting has 0 labels in the sample: recall and F1 are undefined."""
    scores = tag_scores([sample("S1", ["repair"])], [draft("S1", ["repair"])])
    laser = scores["per_tag"]["laser_cutting"]
    assert (laser["support"], laser["recall"], laser["f1"]) == (0, None, None)


# ---------- needs_review and consistency ----------

def test_review_matrix_by_hand() -> None:
    samples = [sample("S1", [], True), sample("S2", [], True), sample("S3", [], False), sample("S4", [], False)]
    drafts = [draft("S1", [], True), draft("S2", [], False), draft("S3", [], True), draft("S4", [], False)]
    matrix = review_matrix(samples, drafts)
    assert (matrix["tp"], matrix["fn"], matrix["fp"], matrix["tn"]) == (1, 1, 1, 1)
    assert (matrix["precision"], matrix["recall"], matrix["accuracy"]) == (0.5, 0.5, 0.5)


def test_consistency_lists_samples_that_changed_between_runs() -> None:
    run_one = [draft("S1", ["repair"]), draft("S2", ["textiles"])]
    run_two = [draft("S1", ["repair"]), draft("S2", ["textiles", "software"])]
    assert consistency([run_one, run_two]) == (0.5, ["S2"])
    assert consistency([run_one, run_one]) == (1.0, [])


# ---------- the report ----------

def test_offline_eval_writes_a_report_from_the_real_samples(tmp_path: Path) -> None:
    assert main(["--input", str(ROOT / "data"), "--output", str(tmp_path), "--offline"]) == 0
    report = (tmp_path / "eval.md").read_text(encoding="utf-8")
    assert "| offline (keywords) | 1 |" in report
    assert "| laser_cutting | 0 | 0 | 0 | 0 | n/a | n/a | n/a |" in report
    assert "Only 4 samples need review" in report      # counted by the script
    assert "S25" in report and "S26" in report          # the negation traps appear as wrong cases


def test_model_eval_runs_each_prompt_the_given_number_of_times(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A fake model that always answers 'repair': checks the plumbing, not the model."""
    calls = []

    def fake_draft_one(client, settings, system_prompt, texts, requested, areas_file):
        calls.append(system_prompt[:20])
        return ({"tags": ["repair"], "summary": "", "suggested_areas": [], "evidence": [],
                 "questions_for_staff": [], "needs_review": False, "review_reasons": []}, "llm", 0.5)

    monkeypatch.setattr(draft_llm, "draft_one", fake_draft_one)
    monkeypatch.setattr(draft_llm, "make_client", lambda settings: None)
    monkeypatch.setenv("LLM_BASE_URL", "http://fake")
    monkeypatch.setenv("LLM_MODEL", "fake-model")
    monkeypatch.setenv("LLM_MIN_INTERVAL", "0")

    assert main(["--input", str(ROOT / "data"), "--output", str(tmp_path), "--runs", "2"]) == 0
    assert len(calls) == 30 * 2 * 2  # 30 samples x 2 runs x 2 prompt versions
    report = (tmp_path / "eval.md").read_text(encoding="utf-8")
    assert "| model, prompt v1 | 2 |" in report and "| model, prompt v2 | 2 |" in report
    assert "Model: `fake-model`" in report
    assert "| 0.500 | 0.500 |" in report  # mean and p95 latency come from the measured seconds


def test_a_row_with_fallbacks_gets_a_warning_and_a_clean_row_does_not() -> None:
    """Real case: the free-tier daily limit ran out mid-eval and every v2 draft was a fallback."""
    clean = {"runs": [[draft("S1", [])]], "fallbacks": 0}
    hit = {"runs": [[draft("S1", []), draft("S2", [])]], "fallbacks": 2}
    warnings = fallback_warnings({"offline (keywords)": clean, "model, prompt v2": hit})
    assert len(warnings) == 2  # one warning, then a blank line
    assert "model, prompt v2" in warnings[0] and "2 of 2 drafts" in warnings[0] and "partly" in warnings[0]
    assert fallback_warnings({"offline (keywords)": clean}) == []
