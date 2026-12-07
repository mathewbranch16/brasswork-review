# AI log

## AI tools used
- Claude Code (Claude Opus 5.5): planning, writing code in small steps, tests, reviewing changes.
- Google `gemini-3.5-flash-lite` (AI Studio free tier): the model inside the product that drafts reviewer notes. It is not a coding assistant; it is listed here because it is an AI tool the project uses.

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

### 5. The model drafter gave up too quickly on free-tier rate limits
- **What the AI gave me:** a drafter that relied on the openai library's built-in retries (3 quick retries with short back-off) for HTTP 429 "too many requests".
- **What was wrong:** Gemini's free tier limits requests per *minute*. The quick retries were over within seconds, so the application fell back to the offline drafter even though waiting half a minute would have worked.
- **How I noticed:** running the pipeline on the real data with the model: the summary said `205 drafts (122 llm, 83 offline_fallback)` and the log showed `Error code: 429` for every fallback. A test call a few minutes later worked, which showed the limit was per minute, not per day.
- **What I changed:** on a 429 the drafter now waits 15, 30 and then 60 seconds before giving up, and `LLM_MIN_INTERVAL` can space out requests. Two tests use a fake 429 to check the waits and the final fallback.

### 6. An eval report that hid that the model wasn't used
- **What the AI gave me:** a plan to run the full model pipeline (205 requests) and then the full eval (180 requests) back to back on the free tier, and an `eval.md` that showed the fallback count only as one column.
- **What was wrong:** the free tier's daily quota ran out partway through. 46 of 90 prompt-v1 drafts and all 90 prompt-v2 drafts were offline fallbacks. The v2 row then reported needs_review precision 0.13 (every fallback is forced to needs_review), which looks like a finding about the prompt but is really about the quota.
- **How I noticed:** reading `eval.md` after the run: the Fallbacks column said 90, and v2's mean time per draft was about 120 seconds (the rate-limit waits).
- **What I changed:** `eval.md` now puts a warning under the summary table for any model row with fallbacks, and prints it on screen too, with a test. The eval must be rerun on a day when the pipeline hasn't already used up the quota.
