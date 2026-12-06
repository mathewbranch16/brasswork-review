"""Read the command-line arguments and run the pipeline steps in order.

Input:  --input <data folder>, --output <output folder>, optional --offline
Output: files in the output folder, a one-line summary printed at the end, and an exit code
"""
import argparse
import json
import logging
import sys
from collections import Counter
from pathlib import Path

from brasswork import draft_offline
from brasswork.config import PROMPT_VERSION, REJECTED_COLUMNS, RULE_CHECK_COLUMNS, SUPERSEDED_COLUMNS
from brasswork.dedup import remove_superseded
from brasswork.load import load_applications, load_areas
from brasswork.rules import run_rule_checks
from brasswork.write import write_csv, write_jsonl


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Turn command-line words into an object with .input, .output and .offline.

    argv=None means "use the real command line" (sys.argv); tests pass a list instead.
    """
    parser = argparse.ArgumentParser(
        prog="python -m brasswork",
        description="Check makerspace applications and draft notes for staff.",
    )
    parser.add_argument("--input", type=Path, required=True, help="folder with applications.jsonl and areas.json")
    parser.add_argument("--output", type=Path, required=True, help="folder to write the result files into")
    parser.add_argument("--offline", action="store_true", help="draft without a model: no network, no key")
    return parser.parse_args(argv)


def read_model_settings() -> object | None:
    """Load .env and read the model settings. Returns None (after printing why) if they're missing.

    draft_llm (and with it the openai library) is imported here, not at the top of the file,
    so an --offline run never loads anything that talks to the network.
    """
    from dotenv import load_dotenv

    from brasswork import draft_llm

    load_dotenv()  # reads .env if there is one; variables already set in the environment win
    try:
        return draft_llm.read_settings()
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return None


def count_drafted_by(drafts: list[dict]) -> str:
    """e.g. "198 llm, 7 offline_fallback" for the summary line."""
    counts = Counter(draft["drafted_by"] for draft in drafts)
    return ", ".join(f"{number} {name}" for name, number in sorted(counts.items()))


def main(argv: list[str] | None = None) -> int:
    """Run the pipeline and return an exit code (0 means success, 1 means it could not start)."""
    args = parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    # Check everything that could stop the run BEFORE writing any file.
    applications_path = args.input / "applications.jsonl"
    areas_path = args.input / "areas.json"
    for path in (applications_path, areas_path):
        if not path.is_file():
            print(f"error: {path} not found", file=sys.stderr)
            return 1
    try:
        areas_file = load_areas(areas_path)
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as error:  # can't check rules without it
        print(f"error: could not read {areas_path}: {error}", file=sys.stderr)
        return 1
    model_settings = None
    if not args.offline:
        model_settings = read_model_settings()
        if model_settings is None:
            return 1
    args.output.mkdir(parents=True, exist_ok=True)

    applications, rejections = load_applications(applications_path)
    write_csv(args.output / "rejected.csv", REJECTED_COLUMNS, rejections)

    current, superseded = remove_superseded(applications)
    write_csv(args.output / "superseded.csv", SUPERSEDED_COLUMNS, superseded)

    rule_rows = run_rule_checks(current, areas_file)
    write_csv(args.output / "rule_checks.csv", RULE_CHECK_COLUMNS, rule_rows)

    if args.offline:
        drafts = draft_offline.draft_applications(current, areas_file)
    else:
        from brasswork import draft_llm  # already loaded by read_model_settings
        drafts = draft_llm.draft_applications(current, areas_file, model_settings, PROMPT_VERSION)
    write_jsonl(args.output / "drafts.jsonl", drafts)

    lines_read = len(applications) + len(rejections)
    print(f"{lines_read} lines read · {len(rejections)} rejected · "
          f"{len(superseded)} superseded · {len(current)} current · {len(rule_rows)} rule checks · "
          f"{len(drafts)} drafts ({count_drafted_by(drafts)})")
    return 0
