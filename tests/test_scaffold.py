"""Smoke tests for the project skeleton: the package runs and every module explains itself.

Input:  the brasswork and app packages, and the data folder
Output: pytest results
"""
import ast
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_cli_help_runs_and_exits_cleanly() -> None:
    """python -m brasswork --help prints usage and exits with code 0."""
    completed = subprocess.run(
        [sys.executable, "-m", "brasswork", "--help"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert completed.returncode == 0
    assert "--offline" in completed.stdout


def test_every_python_file_has_a_module_docstring() -> None:
    """Each .py file in brasswork/ and app/ starts with a docstring."""
    python_files = sorted((ROOT / "brasswork").glob("*.py")) + sorted((ROOT / "app").glob("*.py"))
    missing = [path.name for path in python_files
               if ast.get_docstring(ast.parse(path.read_text(encoding="utf-8"))) is None]
    assert missing == []


def test_cmt_data_files_are_present() -> None:
    """The four files CMT sent are in data/."""
    for name in ["applications.jsonl", "areas.json", "labelled_sample.jsonl", "DATA_DICTIONARY.pdf"]:
        assert (ROOT / "data" / name).is_file(), name
