"""Run the drafting step on labelled_sample.jsonl and measure it against the staff member's labels.

Input:  <input>/labelled_sample.jsonl and <input>/areas.json; the model settings from the
        environment (or .env) unless --offline
Output: <output>/eval.md - every number in it is computed here, none typed in

Run:    python -m brasswork.eval --input data --output output            (offline + model v1 and v2)
        python -m brasswork.eval --input data --output output --offline  (offline drafter only)

It measures the drafts AFTER verify.py, because that is what staff actually see.
"""
import argparse
import json
import math
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from brasswork.config import ALLOWED_TAGS
from brasswork.draft_offline import draft_offline
from brasswork.load import AreasFile, load_areas
from brasswork.verify import verify_draft

DEFAULT_RUNS = 3
DEFAULT_PROMPTS = ["v1", "v2"]


# ---------- running a drafter over the samples ----------

def load_samples(path: Path) -> list[dict]:
    """Read the labelled samples (one JSON object per line)."""
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


def sample_texts(sample: dict) -> dict[str, str]:
    """The two free-text fields of a sample, as the drafters expect them."""
    return {"experience": sample.get("experience") or "", "project_idea": sample.get("project_idea") or ""}


def run_offline(samples: list[dict], areas_file: AreasFile) -> list[dict]:
    """Offline drafts for every sample, each with the seconds it took under "seconds"."""
    results = []
    for sample in samples:
        texts = sample_texts(sample)
        started = time.perf_counter()
        raw = draft_offline(texts, [])  # the samples have no requested areas
        seconds = time.perf_counter() - started
        draft = verify_draft(raw, sample["sample_id"], texts, set(areas_file.areas), "offline", "")
        results.append({**draft, "seconds": seconds})
    return results


def run_model(samples: list[dict], areas_file: AreasFile, settings: object, prompt_version: str) -> list[dict]:
    """Model drafts for every sample, each with the seconds it took under "seconds"."""
    from brasswork import draft_llm  # only imported when the model is used

    client = draft_llm.make_client(settings)
    system_prompt = draft_llm.load_system_prompt(prompt_version, areas_file)
    results = []
    for sample in samples:
        texts = sample_texts(sample)
        raw, drafted_by, seconds = draft_llm.draft_one(client, settings, system_prompt, texts, [], areas_file)
        time.sleep(settings.min_interval)  # optional pause for a free tier's per-minute limit (not timed)
        model_name = settings.model if drafted_by == "llm" else ""
        draft = verify_draft(raw, sample["sample_id"], texts, set(areas_file.areas), drafted_by, model_name)
        results.append({**draft, "seconds": seconds})
    return results


# ---------- the measurements ----------

def divide(top: int, bottom: int) -> float | None:
    """top / bottom, or None when bottom is 0 (the measure can't be computed)."""
    return top / bottom if bottom else None


def f1_score(precision: float | None, recall: float | None) -> float | None:
    """The harmonic mean of precision and recall; None if either is missing."""
    if precision is None or recall is None:
        return None
    return 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)


def tag_counts(samples: list[dict], drafts: list[dict], tag: str) -> tuple[int, int, int]:
    """(true positives, false positives, false negatives) for one tag across all samples."""
    tp = fp = fn = 0
    for sample, draft in zip(samples, drafts):
        expected, got = tag in sample["expected_tags"], tag in draft["tags"]
        tp += expected and got
        fp += got and not expected
        fn += expected and not got
    return tp, fp, fn


def tag_scores(samples: list[dict], drafts: list[dict]) -> dict:
    """Per-tag precision/recall/F1, plus micro (all tags pooled) and macro (average of tags) F1."""
    per_tag, total_tp, total_fp, total_fn = {}, 0, 0, 0
    for tag in ALLOWED_TAGS:
        tp, fp, fn = tag_counts(samples, drafts, tag)
        precision, recall = divide(tp, tp + fp), divide(tp, tp + fn)
        per_tag[tag] = {"support": tp + fn, "tp": tp, "fp": fp, "fn": fn,
                        "precision": precision, "recall": recall, "f1": f1_score(precision, recall)}
        total_tp, total_fp, total_fn = total_tp + tp, total_fp + fp, total_fn + fn
    micro_precision, micro_recall = divide(total_tp, total_tp + total_fp), divide(total_tp, total_tp + total_fn)
    defined = [scores["f1"] for scores in per_tag.values() if scores["f1"] is not None]
    exact = sum(set(s["expected_tags"]) == set(d["tags"]) for s, d in zip(samples, drafts))
    return {"per_tag": per_tag, "micro_f1": f1_score(micro_precision, micro_recall),
            "micro_precision": micro_precision, "micro_recall": micro_recall,
            "macro_f1": statistics.mean(defined) if defined else None,
            "exact_match": exact / len(samples)}


def review_matrix(samples: list[dict], drafts: list[dict]) -> dict:
    """Confusion matrix for needs_review (positive = "a person must read it")."""
    pairs = [(s["expected_needs_review"], d["needs_review"]) for s, d in zip(samples, drafts)]
    tp = sum(expected and got for expected, got in pairs)
    fp = sum(got and not expected for expected, got in pairs)
    fn = sum(expected and not got for expected, got in pairs)
    tn = sum(not expected and not got for expected, got in pairs)
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": divide(tp, tp + fp),
            "recall": divide(tp, tp + fn), "accuracy": (tp + tn) / len(pairs)}


def consistency(runs: list[list[dict]]) -> tuple[float, list[str]]:
    """Share of samples that got the same tags and needs_review in every run, and the ones that changed."""
    changed = []
    for position, first in enumerate(runs[0]):
        answers = {(tuple(run[position]["tags"]), run[position]["needs_review"]) for run in runs}
        if len(answers) > 1:
            changed.append(first["application_id"])  # verify.py stores the sample_id here
    return 1 - len(changed) / len(runs[0]), changed


def percentile(values: list[float], percent: float) -> float:
    """Nearest-rank percentile: the smallest value with at least `percent`% of values at or below it.

    >>> percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 95)
    10
    """
    ordered = sorted(values)
    rank = math.ceil(percent / 100 * len(ordered))  # 1-based position
    return ordered[max(rank, 1) - 1]


def summarise(samples: list[dict], runs: list[list[dict]]) -> dict:
    """All measurements for one drafter configuration (one or more runs)."""
    per_run = [{"tags": tag_scores(samples, run), "review": review_matrix(samples, run)} for run in runs]
    seconds = [draft["seconds"] for run in runs for draft in run]
    stable, changed = consistency(runs)
    return {"runs": runs, "per_run": per_run, "stable": stable, "changed": changed,
            "latency_mean": statistics.mean(seconds), "latency_p95": percentile(seconds, 95),
            "fallbacks": sum(draft["drafted_by"] == "offline_fallback" for run in runs for draft in run)}


# ---------- writing eval.md ----------

def show(value: float | None, as_percent: bool = False) -> str:
    """Format a measure for the report: n/a when it couldn't be computed."""
    if value is None:
        return "n/a"
    return f"{value:.0%}" if as_percent else f"{value:.2f}"


def mean_of(per_run: list[dict], group: str, key: str) -> float | None:
    """The mean of one measure over runs, or None if any run couldn't compute it."""
    values = [run[group][key] for run in per_run]
    return None if any(value is None for value in values) else statistics.mean(values)


def comparison_table(results: dict[str, dict]) -> list[str]:
    """One row per configuration: offline, model v1, model v2 (means over runs)."""
    lines = ["| Drafter | Runs | Tag micro F1 | Tag macro F1 | Exact tag match | needs_review precision | "
             "needs_review recall | Same answer every run | Mean seconds per draft | p95 seconds | Fallbacks |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, result in results.items():
        per_run = result["per_run"]
        lines.append(
            f"| {name} | {len(per_run)} | {show(mean_of(per_run, 'tags', 'micro_f1'))} | "
            f"{show(mean_of(per_run, 'tags', 'macro_f1'))} | {show(mean_of(per_run, 'tags', 'exact_match'), True)} | "
            f"{show(mean_of(per_run, 'review', 'precision'))} | {show(mean_of(per_run, 'review', 'recall'))} | "
            f"{show(result['stable'], True)} | {result['latency_mean']:.3f} | {result['latency_p95']:.3f} | "
            f"{result['fallbacks']} |")
    return lines


def fallback_warnings(results: dict[str, dict]) -> list[str]:
    """A warning line for every model configuration where some drafts came from the offline fallback.

    Those drafts measure the offline drafter, not the model (and are always needs_review),
    so the more fallbacks a row has, the less it says about the model. Causes: rate limits, server errors.
    """
    lines = []
    for name, result in results.items():
        total = sum(len(run) for run in result["runs"])
        if result["fallbacks"]:
            lines.append(f"- **Warning: {name}**: {result['fallbacks']} of {total} drafts were offline fallbacks "
                         "(the model failed, e.g. a rate limit or a server error). Those drafts come from the offline "
                         "drafter and always need review, so this row only partly measures the model.")
    return lines + [""] if lines else []


def detail_section(name: str, samples: list[dict], result: dict) -> list[str]:
    """Per-tag table, needs_review matrix and wrong cases for the first run of one configuration."""
    first, scores, matrix = result["runs"][0], result["per_run"][0]["tags"], result["per_run"][0]["review"]
    lines = [f"## {name}: details (run 1)", "", "### Tags", "",
             "| Tag | In labels | Correct | Extra | Missed | Precision | Recall | F1 |", "|---|---|---|---|---|---|---|---|"]
    for tag, s in scores["per_tag"].items():
        lines.append(f"| {tag} | {s['support']} | {s['tp']} | {s['fp']} | {s['fn']} | "
                     f"{show(s['precision'])} | {show(s['recall'])} | {show(s['f1'])} |")
    lines += ["", "### needs_review", "",
              "| | Draft says needs review | Draft says no |", "|---|---|---|",
              f"| **Label says needs review** | {matrix['tp']} | {matrix['fn']} |",
              f"| **Label says no** | {matrix['fp']} | {matrix['tn']} |", "",
              f"Precision {show(matrix['precision'])} · recall {show(matrix['recall'])} · "
              f"accuracy {show(matrix['accuracy'], True)}", "", "### Cases that go wrong", ""]
    wrong = [(s, d) for s, d in zip(samples, first)
             if set(s["expected_tags"]) != set(d["tags"]) or s["expected_needs_review"] != d["needs_review"]]
    if not wrong:
        lines.append("None.")
    else:
        lines += ["| Sample | Text (experience / project idea) | Expected tags | Draft tags | "
                  "Expected review | Draft review |", "|---|---|---|---|---|---|"]
        for sample, draft in wrong:
            text = f"{sample['experience']} / {sample['project_idea']}".replace("|", "\\|")
            lines.append(f"| {sample['sample_id']} | {text[:120]} | {', '.join(sample['expected_tags']) or '-'} | "
                         f"{', '.join(draft['tags']) or '-'} | {sample['expected_needs_review']} | "
                         f"{draft['needs_review']} |")
    if result["changed"]:
        lines += ["", f"Samples whose answer changed between runs: {', '.join(result['changed'])}"]
    return lines + [""]


def limits_section(samples: list[dict]) -> list[str]:
    """What these numbers can and can't support. The counts are computed, not typed."""
    positives = sum(sample["expected_needs_review"] for sample in samples)
    laser = sum("laser_cutting" in sample["expected_tags"] for sample in samples)
    return ["## Limits of this evaluation", "",
            f"- Only {len(samples)} samples. One sample is {1 / len(samples):.0%} of the data, "
            "so small differences between drafters are not meaningful.",
            f"- Only {positives} samples need review. One mistake there moves needs_review recall by "
            f"{1 / positives:.0%}." if positives else "- No sample needs review, so recall can't be measured.",
            f"- laser_cutting appears in {laser} labels, so its recall (and F1) is n/a.",
            "- The labels are noisy: S12 (\"I repair old radios\") is tagged electronics only, while S30 "
            "(the same idea in Spanish) is tagged electronics and repair. Neither drafter is tuned to fit one of them.",
            "- The samples were never used to write the prompts (a test checks that no sample text is in a prompt).",
            "- The offline keyword list WAS written by people who had read these samples, so the offline scores "
            "here are optimistic (a form of data leakage). On new text it would likely do worse.",
            "- Speed depends on the provider's load and network at the time of the run.", ""]


def render(samples: list[dict], results: dict[str, dict], model_name: str) -> str:
    """The whole eval.md as text."""
    created = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = ["# Evaluation of the drafting step", "",
             f"Generated by `python -m brasswork.eval` on {created}. Every number below comes from that script.",
             f"Data: `labelled_sample.jsonl` ({len(samples)} samples). Model: `{model_name or 'none (offline only)'}`.",
             "Drafts are measured after `verify.py`, i.e. exactly what staff would see.", "",
             "## Summary", ""] + comparison_table(results) + [
             "", "- **Tag micro F1** pools every tag decision; **macro F1** averages the tags that can be scored.",
             "- **Same answer every run**: share of samples whose tags and needs_review were identical in every run.",
             "- **Fallbacks**: drafts where the model failed and the offline drafter stepped in.", ""]
    lines += fallback_warnings(results)
    for name, result in results.items():
        lines += detail_section(name, samples, result)
    return "\n".join(lines + limits_section(samples))


# ---------- command line ----------

def parse_args(argv: list[str] | None) -> argparse.Namespace:
    """--input, --output, --offline, --runs, --prompts."""
    parser = argparse.ArgumentParser(prog="python -m brasswork.eval", description="Measure the drafter.")
    parser.add_argument("--input", type=Path, required=True, help="folder with labelled_sample.jsonl and areas.json")
    parser.add_argument("--output", type=Path, required=True, help="folder to write eval.md into")
    parser.add_argument("--offline", action="store_true", help="measure only the offline drafter (no network)")
    parser.add_argument("--runs", type=int, default=DEFAULT_RUNS, help="model runs per prompt version (default 3)")
    parser.add_argument("--prompts", nargs="+", default=DEFAULT_PROMPTS, help="prompt versions to compare")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run every configuration and write eval.md. Returns an exit code."""
    args = parse_args(argv)
    samples = load_samples(args.input / "labelled_sample.jsonl")
    areas_file = load_areas(args.input / "areas.json")

    results = {"offline (keywords)": summarise(samples, [run_offline(samples, areas_file)])}
    model_name = ""
    if not args.offline:
        from brasswork.cli import read_model_settings  # loads .env; imports the network code only now
        settings = read_model_settings()
        if settings is None:
            return 1
        model_name = settings.model
        for version in args.prompts:
            runs = [run_model(samples, areas_file, settings, version) for _ in range(args.runs)]
            results[f"model, prompt {version}"] = summarise(samples, runs)

    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "eval.md").write_text(render(samples, results, model_name), encoding="utf-8")
    print(f"wrote {args.output / 'eval.md'}")
    for warning in fallback_warnings(results)[:-1]:  # the last item is a blank line
        print(warning.replace("**", ""), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
