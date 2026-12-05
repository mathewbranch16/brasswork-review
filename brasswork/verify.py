"""Check and clean every draft (from the model or offline) before it is written to drafts.jsonl.

Input:  a raw draft dict (possibly wrong in any way), the application's original free text,
        and the area ids that exist in areas.json
Output: a clean draft dict with exactly the drafts.jsonl fields, in order

The drafter suggests; this code checks. Code may set needs_review to true, never back to false.
application_id, drafted_by and model are always set here, never taken from the draft.
"""
import re

from brasswork.config import (
    ALLOWED_TAGS, INJECTION_PATTERNS, MAX_EVIDENCE, MAX_FIELD_CHARS, MIN_TEXT_LETTERS,
    PLACEHOLDER_TEXTS, REASON_EMPTY, REASON_FALLBACK, REASON_INJECTION, REASON_NO_EVIDENCE,
    REASON_TOO_LONG, TEXT_FIELDS,
)

EMAIL_PATTERN = re.compile(r"\S+@\S+\.\S+")
PHONE_PATTERN = re.compile(r"\+?\d[\d\s().-]{6,}\d")  # 8 or more digits, maybe with spaces or dashes
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")             # split after . ! or ? followed by space


def read_free_text(data: dict) -> dict[str, str]:
    """The applicant's free-text fields as strings ("" when missing or not a string)."""
    return {field: data.get(field) if isinstance(data.get(field), str) else "" for field in TEXT_FIELDS}


def is_empty_text(text: str) -> bool:
    """True if a field says nothing: blank, a placeholder like "N/A", or almost no letters.

    >>> is_empty_text("N/A"), is_empty_text("🔨🪚🔧"), is_empty_text("I sew.")
    (True, True, False)
    """
    if text.strip().casefold() in PLACEHOLDER_TEXTS:
        return True
    letters = sum(1 for char in text if char.isalpha())
    return letters < MIN_TEXT_LETTERS


def as_list(value: object) -> list:
    """value if it is a list, otherwise an empty list (a drafter may return anything)."""
    return value if isinstance(value, list) else []


def clean_tags(tags: object) -> list[str]:
    """Lowercase, keep only allowed tags, drop repeats, and use the fixed ALLOWED_TAGS order."""
    wanted = {tag.strip().lower() for tag in as_list(tags) if isinstance(tag, str)}
    return [tag for tag in ALLOWED_TAGS if tag in wanted]


def clean_strings(items: object) -> list[str]:
    """Keep the non-blank strings of a list, stripped, without repeats."""
    cleaned = [item.strip() for item in as_list(items) if isinstance(item, str) and item.strip()]
    return list(dict.fromkeys(cleaned))  # dict keys keep order and drop repeats


def clean_suggested_areas(items: object, area_ids: set[str]) -> list[dict]:
    """Keep {"area_id", "reason"} items whose area_id exists in areas.json, once per area."""
    cleaned, seen = [], set()
    for item in as_list(items):
        if not isinstance(item, dict) or item.get("area_id") not in area_ids or item["area_id"] in seen:
            continue
        reason = item.get("reason") if isinstance(item.get("reason"), str) else ""
        cleaned.append({"area_id": item["area_id"], "reason": reason.strip()})
        seen.add(item["area_id"])
    return cleaned


def clean_evidence(items: object, texts: dict[str, str]) -> list[dict]:
    """Keep quotes that are an exact substring of the ORIGINAL field they name (at most MAX_EVIDENCE)."""
    cleaned = []
    for item in as_list(items):
        if not isinstance(item, dict):
            continue
        field, quote = item.get("field"), item.get("quote")
        if field in texts and isinstance(quote, str) and quote.strip() and quote in texts[field]:
            cleaned.append({"field": field, "quote": quote})
    return cleaned[:MAX_EVIDENCE]


def remove_contact_sentences(summary: object) -> str:
    """Drop any sentence that looks like it holds an email address or phone number (second guard)."""
    if not isinstance(summary, str):
        return ""
    sentences = SENTENCE_END.split(summary.strip())
    kept = [s for s in sentences if not EMAIL_PATTERN.search(s) and not PHONE_PATTERN.search(s)]
    return " ".join(kept)


def find_injection(texts: dict[str, str]) -> bool:
    """True if any free-text field matches a known prompt-injection pattern."""
    return any(re.search(pattern, text, flags=re.IGNORECASE)
               for text in texts.values() for pattern in INJECTION_PATTERNS)


def forced_review_reasons(texts: dict[str, str], drafted_by: str) -> list[str]:
    """Reasons the code itself demands a person reads the original, whatever the draft says."""
    reasons = []
    if all(is_empty_text(text) for text in texts.values()):
        reasons.append(REASON_EMPTY)
    if any(len(text) > MAX_FIELD_CHARS for text in texts.values()):
        reasons.append(REASON_TOO_LONG.format(limit=MAX_FIELD_CHARS))
    if find_injection(texts):
        reasons.append(REASON_INJECTION)
    if drafted_by == "offline_fallback":
        reasons.append(REASON_FALLBACK)
    return reasons


def verify_draft(raw: object, application_id: str, texts: dict[str, str], area_ids: set[str],
                 drafted_by: str, model: str) -> dict:
    """Return a clean draft. needs_review starts from the draft's value and can only be raised."""
    raw = raw if isinstance(raw, dict) else {}
    evidence = clean_evidence(raw.get("evidence"), texts)
    review_reasons = clean_strings(raw.get("review_reasons")) + forced_review_reasons(texts, drafted_by)
    has_text = not all(is_empty_text(text) for text in texts.values())
    if has_text and not evidence:
        review_reasons.append(REASON_NO_EVIDENCE)

    # Anything but a real False counts as True: an unclear answer means a person should look.
    needs_review = raw.get("needs_review") is not False or bool(review_reasons)
    return {
        "application_id": application_id,
        "tags": clean_tags(raw.get("tags")),
        "summary": remove_contact_sentences(raw.get("summary")),
        "suggested_areas": clean_suggested_areas(raw.get("suggested_areas"), area_ids),
        "evidence": evidence,
        "questions_for_staff": clean_strings(raw.get("questions_for_staff")),
        "needs_review": needs_review,
        "review_reasons": list(dict.fromkeys(review_reasons)),  # drop repeats, keep order
        "drafted_by": drafted_by,
        "model": model,
    }
