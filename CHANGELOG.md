# Changelog

All notable changes to this project are written here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.0.0] - 2026-12-07
Final version: model drafting, evaluation, review app and docs.

### Changed
- `output/` now holds a run with `gemini-3.5-flash-lite` and prompt v2 (205 of 205 drafts from the model), plus `eval.md`.
- The pipeline now uses prompt v2: in the eval it matched the staff tags better and changed less between runs than v1.

### Fixed
- The fallback warning in `eval.md` no longer says a row "does not measure the model" when only a few drafts fell back, and it no longer blames the quota for a server error.
- `eval.md` now warns under the summary (and on screen) when a model row includes offline fallbacks, because that row then measures the offline drafter, not the model.
- Free-tier rate limits: after a 429 the model drafter now waits 15, 30 and 60 seconds before falling back, and `LLM_MIN_INTERVAL` can space out requests. A first full run had 83 of 205 drafts fall back because of 429s.

### Added
- Screen recording of the review app: `docs/demo.mov`, linked from the README.
- `DESIGN.md`: how it works, what the model receives and why, what is left to a person, and what the tool does not handle. README says which model was used.
- Review app (`python -m app`): list with filters, one application with its rule checks and a clearly labelled DRAFT, three staff decisions (decline needs a reason), an append-only history in SQLite, and the `decisions.csv` export.
- Evaluation script `python -m brasswork.eval` writes `output/eval.md`: per-tag precision/recall/F1 (n/a where a tag has no labels), needs_review confusion matrix, wrong cases, consistency over repeated runs, latency mean and p95, offline vs model, prompt v1 vs v2.
- Model drafter (`draft_llm.py`): any OpenAI-compatible endpoint set by `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` (optional `LLM_TIMEOUT`). Prompt v1 and v2 in `brasswork/prompts/`. One repair retry for an unusable reply; if the model still fails, that application gets an offline draft marked `offline_fallback` and `needs_review`.
- The model only receives `experience`, `project_idea` (each cut to 1,500 characters) and the requested areas.

## [0.1.0] - 2026-12-05
The pipeline works end to end in offline mode.

### Added
- Offline drafter: keyword tags, exact-quote evidence and review flags, written to `drafts.jsonl` with `--offline` (no network, no key).
- Draft checks (`verify.py`) for every draft: allowed tags only, known areas only, exact-substring evidence, contact details removed from summaries, and forced review for empty, very long or injection text. Code can raise `needs_review`, never lower it.
- Availability check: windows and slots are converted to minutes since Monday in the slot time zone; at least 60 minutes of overlap passes.
- Rule checks for area_open, age and induction, written to `rule_checks.csv`. "Today" comes from `areas.json`'s `as_of`.
- Repeat applicants: same normalised name and date of birth; the latest `submitted_at` wins and earlier ones go to `superseded.csv`.
- Reading and validating `applications.jsonl`: unusable lines go to `rejected.csv` with every reason (`python -m brasswork --input data --output output --offline`).
- Project scaffold: package layout, pinned requirements, `.env.example`, CMT's data files in `data/`, smoke tests, PR template.
