"""Read the command-line arguments and run the pipeline steps in order.

Input:  --input <data folder>, --output <output folder>, optional --offline
Output: files in the output folder, a one-line summary printed at the end, and an exit code
"""
import argparse
from pathlib import Path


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


def main(argv: list[str] | None = None) -> int:
    """Run the pipeline and return an exit code (0 means success).

    The steps (load, dedup, rules, drafts) are added feature by feature.
    """
    parse_args(argv)
    return 0
