# Changelog

All notable changes to this project are written here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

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
