"""Shared pytest fixtures: pytest loads this file automatically before the tests.

Input:  tests/fixtures/nasty.jsonl and CMT's data/areas.json
Output: fixtures that test functions ask for by naming them as arguments
"""
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def input_folder(tmp_path: Path) -> Path:
    """A temporary input folder laid out like data/: our nasty lines plus CMT's areas.json."""
    folder = tmp_path / "input"
    folder.mkdir()
    shutil.copy(ROOT / "tests" / "fixtures" / "nasty.jsonl", folder / "applications.jsonl")
    shutil.copy(ROOT / "data" / "areas.json", folder / "areas.json")
    return folder
