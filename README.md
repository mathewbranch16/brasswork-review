# brasswork-review

A tool that helps Brasswork Makerspace staff review applications. **The model drafts; a person decides.**

1. A command-line pipeline reads `applications.jsonl`, rejects unusable lines, handles repeat applicants, checks every requested area against the rules in `areas.json`, and drafts a note for each application.
2. A small local web app where staff read the draft and record their own decision.

> Work in progress. Sections marked _TODO_ are filled in as features land.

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
_TODO: output files, model mode and the three environment variables._

## Run the tests
```bash
python -m pytest
```

## Review app
_TODO_

## Model used
_TODO_

## Project files
- `data/`: the files CMT sent, unchanged
- `brasswork/`: the pipeline
- `app/`: the review web app
- `tests/`: pytest tests
- `CHANGELOG.md`, `AI_LOG.md`, `DESIGN.md`
