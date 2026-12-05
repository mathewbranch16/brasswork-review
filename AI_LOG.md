# AI log

## AI tools used
- Claude Code (Claude Opus 5.5): planning, writing code in small steps, tests, reviewing changes.
- _TODO: the LLM provider and model used for drafting inside the product._

## Where the AI was wrong or I changed its output

_Entries are added as they happen. Each one says what the AI gave me, what was wrong, how I noticed, and what I changed._

### 1. Made areas.json required without updating the end-to-end tests
- **What the AI gave me:** a change to `cli.py` (branch `feat/rules`) that stops with exit code 1 when `areas.json` is missing from the input folder.
- **What was wrong:** the two existing end-to-end tests built an input folder with only `applications.jsonl`, so the CLI now refused to run in them.
- **How I noticed:** a failing test: `pytest` showed `test_cli_writes_rejected_csv_in_utf8` and `test_cli_writes_superseded_csv` failing with `assert 1 == 0`.
- **What I changed:** added a shared `input_folder` fixture in `tests/conftest.py` that copies both files, used it in both tests, and added tests for a missing and a broken `areas.json`.
