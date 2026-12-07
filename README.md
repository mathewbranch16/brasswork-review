# brasswork-review

A tool that helps Brasswork Makerspace staff review applications. **The model drafts; a person decides.**

1. A command-line pipeline reads `applications.jsonl`, rejects unusable lines, handles repeat applicants, checks every requested area against the rules in `areas.json`, and drafts a note for each application.
2. A small local web app where staff read the draft and record their own decision.

## Requirements
- Python **3.12**
- Git

## Setup

macOS / Linux:
```bash
git clone https://github.com/mathewbranch16/brasswork-review.git
cd brasswork-review
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Windows (PowerShell):
```powershell
git clone https://github.com/mathewbranch16/brasswork-review.git
cd brasswork-review
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Run the pipeline
```bash
python -m brasswork --input data --output output --offline
```
It prints a one-line summary, e.g.
`210 lines read · 4 rejected · 1 superseded · 205 current · 962 rule checks · 205 drafts`,
and writes four files to the output folder:

| File | What it holds |
|---|---|
| `rejected.csv` | Lines that could not be used, with every reason (`line_number` counts from 1) |
| `superseded.csv` | Earlier submissions replaced by the same person's latest one |
| `rule_checks.csv` | `area_open`, `age`, `induction`, `availability` for every requested area: `pass`, `fail` or `unclear` |
| `drafts.jsonl` | One draft note per current application, for a person to read |

`--offline` makes no network calls and needs no key.

### With a model
The drafter talks to any OpenAI-compatible chat completions endpoint. Set three environment variables,
either in your shell or in a `.env` file in the project folder (copy `.env.example`; `.env` is git-ignored):

| Variable | Example |
|---|---|
| `LLM_BASE_URL` | `https://generativelanguage.googleapis.com/v1beta/openai/` |
| `LLM_MODEL` | the model name your provider uses |
| `LLM_API_KEY` | your key (can be empty for a local model such as Ollama) |
| `LLM_TIMEOUT` | optional, seconds per request (default 60) |
| `LLM_MIN_INTERVAL` | optional, seconds to pause between applications, to stay under a free tier's per-minute limit (default 0) |

Then run without `--offline`:
```bash
python -m brasswork --input data --output output
```
Variables already set in your shell take priority over `.env`.
If the model fails for one application (a bad reply twice, a timeout, the API down), that application
gets an offline draft marked `"drafted_by": "offline_fallback"` and `needs_review: true`; the run continues.
When the provider answers 429 (too many requests), the drafter waits 15, 30 and then 60 seconds before giving up on that application.

## Measure the drafter
```bash
python -m brasswork.eval --input data --output output             # offline + model (prompt v1 and v2, 3 runs each)
python -m brasswork.eval --input data --output output --offline   # offline drafter only, no network
```
Writes `output/eval.md`: tag precision/recall/F1 per tag, the needs_review confusion matrix, the cases that go
wrong, how often the answer changes between runs, and seconds per draft (mean and p95). Every number comes from
the script. Options: `--runs N` (default 3), `--prompts v1 v2`.

## Run the tests
```bash
python -m pytest
```

## Review app
Run the pipeline first (offline or with a model), then start the app with one command:

```bash
python -m app
```

Open http://127.0.0.1:5050 in your browser. Stop it with Ctrl+C.
By default it reads `data/` and `output/`. To use other folders, run `python -m app --input <data folder> --output <output folder>`, and add `--port 8080` if 5050 is taken.

- **List:** every current application, filtered by id or name, area, worst rule result (induction not counted), whether the draft says a person should read it, and decision.
- **One application:** what was submitted, the rule checks, and the model's draft in a box labelled **DRAFT · NOT A DECISION**.
- **Decision:** book an induction, ask for more information, or decline (a reason is required). Each save adds a new row; earlier decisions stay in the history on the same page.
- **Export:** the "Export decisions.csv" link downloads every decision ever recorded, oldest first.

Decisions are stored in `<output folder>/decisions.db` (SQLite, git-ignored). Delete that file to start again with no decisions.

## Screen recording
[`docs/demo.mov`](docs/demo.mov) (2 min 49 s): the review app in use. It shows the list and filters, one application with its rule checks and the DRAFT, a decline refused without a reason and then saved with one, applicant HTML shown as plain text, the decision history, and the `decisions.csv` export.

## Model used
- **Model:** `gemini-3.5-flash-lite`, a hosted model from Google AI Studio (free tier), called through its OpenAI-compatible endpoint:
  ```
  LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
  LLM_MODEL=gemini-3.5-flash-lite
  ```
- **Settings:** temperature 0, at most 700 output tokens, prompt `brasswork/prompts/draft_v2.txt` (v1 plus two invented examples), chosen because it scored higher than v1 in `output/eval.md`.
- **Output:** the files in `output/` come from a run with this model: all 205 drafts have `"drafted_by": "llm"`.
- **Measured:** see `output/eval.md` for how its tags and needs_review flags compare with the staff labels and with the offline drafter, and for how long a draft takes.
- No local model was used, so the bonus section on local models does not apply.

## Project files
- `data/`: the files CMT sent, unchanged
- `brasswork/`: the pipeline
- `app/`: the review web app
- `tests/`: pytest tests
- `CHANGELOG.md`, `AI_LOG.md`, `DESIGN.md`
