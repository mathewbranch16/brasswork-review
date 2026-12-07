# Design

**The model drafts. A person decides.** The code checks the rules, the model only writes a note, and a staff member makes every decision in the review app.

## How it works

```
applications.jsonl ─► load.py ─► dedup.py ─► rules.py ─────────────► rule_checks.csv
                        │           │            (timewindows.py)
                        ▼           ▼
                 rejected.csv  superseded.csv
                                    │
                                    └─► draft_llm.py / draft_offline.py ─► verify.py ─► drafts.jsonl
                                                                                          │
                       review app (python -m app) ◄── rule_checks.csv + drafts.jsonl ◄───┘
                                │
                                └─► decisions.db (append-only) ─► decisions.csv
```

1. **Read and validate** (`load.py`). Each line is handled on its own, so one bad line never stops the run. A line is rejected only for what the data dictionary calls required: an id, a name, one way to contact the person, and at least one area. It is also rejected if it isn't JSON or repeats an `application_id` exactly. Every reason goes in `rejected.csv`. Anything else odd stays in, and its rule check comes out `unclear` or `fail`.
2. **Repeat applicants** (`dedup.py`). The same person means the same normalised name (Unicode NFKC, hidden characters removed, case and spaces ignored) and the same date of birth. Email is not used because two siblings in the data share one. The latest `submitted_at` wins, comparing the real times with their offsets, not the order in the file. Older submissions go in `superseded.csv`.
3. **Rule checks** (`rules.py`, `timewindows.py`) are plain Python functions. "Today" is `as_of` from `areas.json`, never the computer's clock.
   - **area_open:** a closed or unknown area gets only this row.
   - **age:** the age is worked out from the date of birth. If a `stated_age` disagrees with it, the result is `unclear`.
   - **induction:** valid until the day before the 12-month anniversary.
   - **availability:** every window and opening slot becomes "minutes since Monday 00:00" in the slot time zone. Real dates from the week containing `as_of` are used for the conversion, so daylight saving is right for that week. Windows that cross midnight are handled, and the slot is also tried one week earlier and later. At least 60 minutes of overlap passes, so exactly 60 counts.
4. **Drafting.** `draft_llm.py` calls any OpenAI-compatible chat completions API, using `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY`. It sets temperature 0 and allows one "repair" retry if the reply isn't the JSON asked for. If the model still fails, that one application gets an offline draft marked `offline_fallback`. `--offline` uses a keyword drafter and never imports the network code.
5. **Every draft is checked by code** (`verify.py`), whichever drafter wrote it:
   - only allowed tags and known area ids are kept
   - an evidence quote is kept only if it appears word for word in the original field
   - any summary sentence that looks like an email or phone number is dropped
   - `needs_review` is forced on for empty text, text over 1,500 characters, injection phrases, a fallback, or a draft with no surviving evidence

   Code can raise `needs_review` but never lower it.
6. **The review app** (`app/`, Flask and SQLite) shows the application, the rule results and the draft. The draft is in a box labelled **DRAFT · NOT A DECISION**, with no decision pre-selected. It records the staff member's decision.
7. **The eval** (`python -m brasswork.eval`) runs the drafters on `labelled_sample.jsonl` and writes `output/eval.md`. Every number in it comes from the script.

## What we send to the model, and why

**Sent:** `experience` and `project_idea`, each cut to 1,500 characters at a word boundary, and the requested areas as `id (name)`.
**Never sent:** the name, email, phone, date of birth, stated age, guardian, emergency contact, availability, inductions or rule results.

- **It doesn't need them.** Tags, a summary and evidence all come from the free text.
- **Data minimisation.** Personal data, including children's, never goes to a third-party provider.
- **Safety.** One line hides an instruction in the *name*, and another asks the model to copy phone numbers into the summary. Neither can work if the model never sees those fields.
- **No decisions.** Without age, inductions or rule results, the model has nothing to decide with.

Applicant text goes in as JSON inside `<application>` tags, and `</` is escaped so the text can't close the tag. The prompt says that text is data, not instructions. That alone is not trusted, so the code-side checks in step 5 are the real guard.

## What the tool leaves to a person

- **Every decision**: book an induction, ask for more information, or decline (with a reason). Nothing is decided automatically, even when every check passes.
- **Every `unclear` rule result**: a contradictory age, a missing time zone, availability given only as notes ("weekday evenings"), an unreadable induction date.
- **Reading the original** whenever the draft says `needs_review`: non-English, spam-like or very long text, injection attempts, personal circumstances, questions to staff.

Decisions are stored **separately from the drafts**, in an append-only SQLite table. A new decision is a new row; triggers make the database refuse `UPDATE` and `DELETE`. The newest row is the current decision, and the older rows are the history. `decisions.csv` exports every row. SQL uses `?` placeholders, and Jinja's HTML escaping stays on (no `|safe`), so `<script>` in a name and `'); DROP TABLE` stay plain text.

## What it does not handle

- **Identity is approximate.** A person whose name or date of birth changes between submissions isn't merged. Two different people with the same name and date of birth would be merged. A submission without a valid date of birth or time offset is never merged.
- **`capacity` in `areas.json` is ignored.** There is no booking, so we don't know how many places are left.
- **Availability notes are not read.** Free text like "weekday evenings" is shown to staff as `unclear`. Daylight saving is right only for the week containing `as_of`.
- **The offline drafter is a keyword list.** It misses negation ("I don't want to do woodwork") and understands only English. Its eval scores are optimistic, because the keywords were written after reading the sample.
- **The model can still be wrong** within what `verify.py` enforces (a debatable tag, a lopsided summary): that's why it is labelled a draft.
- **The eval is small**: 30 samples, only 4 of which need review, with some noisy labels. `eval.md` lists these limits.
- **Free tiers are slow.** The drafter waits out rate limits (15/30/60 s), and a provider's daily quota can still run out. Drafts that fall back are marked, and `eval.md` warns when a model row includes fallbacks.
- **The app is for one trusted computer.** It has no logins (the reviewer types their name), no CSRF protection, and listens only on 127.0.0.1. Rejected lines are not shown in the app (see `rejected.csv`). `decisions.csv` does not guard against spreadsheet formulas in typed reasons.
- **Decisions are tied to an `application_id`.** If the person applies again, the new submission has a new id and starts with no decision.
