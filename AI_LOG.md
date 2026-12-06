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

### 2. A keyword that matched the wrong word ("fabric" in "fabrication")
- **What the AI gave me:** the offline drafter's textiles keyword pattern `\b(...|fabric|...)`, which matches any word *starting* with "fabric".
- **What was wrong:** "I worked in a fabrication shop" (a metalwork sentence) was also tagged `textiles`.
- **How I noticed:** running the offline drafter over `labelled_sample.jsonl` and reading the differences: S12 and S19 both had an unexpected `textiles` tag, and both contain "fabrication".
- **What I changed:** the pattern is now `fabrics?\b` (only "fabric" or "fabrics"), with a test that "fabrication" gives `metalwork` only. Other differences (negation in S25/S26, Spanish in S30) were left alone: they are real limits of a keyword drafter, and tuning to the labels would spoil the eval.

### 3. A docstring example that was wrong
- **What the AI gave me:** the example `looks_not_english("Me encanta reparar radios viejas.")` → `True` in `draft_offline.py`.
- **What was wrong:** with only 5 words, "me" counts as an English word (1 in 5 = 20%, above the 15% limit), so the function really returns `False`.
- **How I noticed:** a failing test: `python -m doctest` reported the example failed.
- **What I changed:** the example now uses the full S30 text, and `pyproject.toml` runs every docstring example as part of `pytest` (`--doctest-modules`) so examples can't silently go wrong again.

### 4. Fake API errors built the way an older openai library wanted
- **What the AI gave me:** test cases that created `openai.APIConnectionError(request=None)` to pretend the API was down.
- **What was wrong:** the installed openai 3.63 reads `request.headers` when it builds the error, so `None` crashed before any test ran. Its first fix tried `import httpx`, but this openai version uses a library called `httpx2`, and `httpx` isn't installed.
- **How I noticed:** failing tests: pytest stopped at collection with `AttributeError: 'NoneType' object has no attribute 'headers'`, then `ModuleNotFoundError: No module named 'httpx'`.
- **What I changed:** read the library's `_exceptions.py` to see what it needs, and pass a tiny stand-in object with empty `headers`, so the tests don't depend on the HTTP library at all.

