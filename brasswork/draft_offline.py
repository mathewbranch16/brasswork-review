"""Draft a reviewer note with simple keyword rules, without any network call.

Input:  one application's experience and project_idea text, and the areas it requested
Output: a raw draft dict with the drafts.jsonl fields (verify.py then checks and cleans it)

This is the --offline drafter and the fallback when the model fails. It is deliberately
simple: it finds craft keywords, quotes the sentence they appear in, and flags text a
person should read. It cannot understand negation ("I don't want to do woodwork"), which
the eval shows.
"""
import re

from brasswork.load import Application, AreasFile
from brasswork.verify import is_empty_text, read_free_text, verify_draft

# Word starts that suggest each tag. \b means "at the start of a word", so "fix" matches "fixing".
TAG_KEYWORDS = {
    "woodworking": r"\b(wood|carpent|furniture|shelf|shelves|bookshel|joiner|chisel|birdhouse)",
    "electronics": r"\b(electronic|solder|arduino|circuit|radio|raspberry pi)",
    "3d_printing": r"\b(3d|3-d|printer|printing|print them|cad\b|filament)",
    "laser_cutting": r"\b(laser|engrav)",
    "textiles": r"\b(sew|knit|embroider|quilt|fabrics?\b|textile|crochet|pattern cutting)",  # not "fabrication"
    "metalwork": r"\b(weld|metal|fabrication|steel|forge|forging|blacksmith|knife|knives|fitter)",
    "software": r"\b(python|programm|coding|code\b|software|script)",
    "repair": r"\b(repair|fix|mend|broken)",
}

# Which work area each tag points to. Tags with no area (software, repair) suggest nothing.
TAG_TO_AREA = {"woodworking": "WOOD", "electronics": "ELEC", "3d_printing": "PRINT3D",
               "laser_cutting": "LASER", "textiles": "TEXT", "metalwork": "METAL"}

# Text a person should read: health, disability, legal or money circumstances.
PERSONAL_PATTERN = (r"\b(asthma|epilep|seizure|disab|wheelchair|deaf|blind|autis|adhd|anxiety|"
                    r"depress|medical|medication|allerg|pregnan|criminal|conviction|prison|"
                    r"lost my job|unemploy|afford|fee\b|fees\b|reduced rate)")

# Very common English words. Text where almost none of the words are these is probably not English.
ENGLISH_WORDS = {"the", "a", "an", "and", "or", "but", "i", "my", "me", "to", "of", "in", "on",
                 "for", "with", "at", "from", "is", "am", "are", "was", "have", "it", "this",
                 "that", "want", "would", "like", "some", "so", "do", "not", "as", "be", "can"}
MIN_ENGLISH_SHARE = 0.15  # below 15% common English words -> flag as not English
MIN_WORDS_FOR_REPEAT_CHECK = 50
MIN_UNIQUE_SHARE = 0.2   # fewer than 20% different words -> flag as repetitive
MAX_QUOTE_CHARS = 200     # long sentences are cut to a window around the keyword


def find_sentence(text: str, position: int) -> str:
    """The sentence of text around position, as an exact slice of text (so it always verifies)."""
    start = max(text.rfind(mark, 0, position) for mark in ".!?\n") + 1  # -1 + 1 = 0 when none found
    ends = [index for index in (text.find(mark, position) for mark in ".!?\n") if index != -1]
    end = min(ends) + 1 if ends else len(text)
    if end - start > MAX_QUOTE_CHARS:  # e.g. "LED LED LED ..." with no full stop
        start = max(start, position - MAX_QUOTE_CHARS // 2)
        end = start + MAX_QUOTE_CHARS
    return text[start:end].strip()


def find_tags_and_evidence(texts: dict[str, str]) -> tuple[list[str], list[dict]]:
    """Tags whose keywords appear in the text, and one quote (the sentence) for each."""
    tags, evidence = [], []
    for tag, pattern in TAG_KEYWORDS.items():
        for field, text in texts.items():
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if match:
                tags.append(tag)
                evidence.append({"field": field, "quote": find_sentence(text, match.start())})
                break  # one quote per tag is enough
    return tags, evidence


def looks_repetitive(text: str) -> bool:
    """True for long text made of a few words repeated (line 59: "LED" about 10,000 times).

    >>> looks_repetitive("LED " * 100), looks_repetitive("I sew.")
    (True, False)
    """
    words = text.casefold().split()
    if len(words) < MIN_WORDS_FOR_REPEAT_CHECK:
        return False
    return len(set(words)) / len(words) < MIN_UNIQUE_SHARE


def looks_not_english(text: str) -> bool:
    """True if there are several words but almost none are common English words.

    >>> looks_not_english("Me encanta reparar radios viejas. Arreglar la radio de mi abuelo.")
    True
    >>> looks_not_english("I solder small kits and play with Arduino boards.")
    False
    """
    words = re.findall(r"[^\W\d_]+", text.casefold())  # runs of letters, in any alphabet
    if len(words) < 4:
        return False
    english = sum(1 for word in words if word in ENGLISH_WORDS)
    return english / len(words) < MIN_ENGLISH_SHARE


def find_questions(text: str) -> list[str]:
    """Sentences that end in a question mark: things the applicant asks staff."""
    sentences = re.split(r"(?<=[.!?])\s+", text)
    return [sentence.strip()[:MAX_QUOTE_CHARS] for sentence in sentences if sentence.strip().endswith("?")]


def draft_offline(texts: dict[str, str], requested_areas: list[str]) -> dict:
    """Build a raw draft from keywords. verify.py adds application_id, drafted_by and model."""
    tags, evidence = find_tags_and_evidence(texts)
    all_text = " ".join(texts.values())
    review_reasons, questions = [], []

    suggested = [{"area_id": TAG_TO_AREA[tag], "reason": f"The text mentions {tag.replace('_', ' ')}."}
                 for tag in tags if tag in TAG_TO_AREA]
    for item in suggested:
        if item["area_id"] not in requested_areas:  # line 19: wants the laser cutter, didn't ask for it
            questions.append(f"The text mentions {item['area_id']}, which was not requested.")

    if looks_repetitive(all_text):
        review_reasons.append("The text is very repetitive.")
    elif not all(is_empty_text(text) for text in texts.values()) and looks_not_english(all_text):
        review_reasons.append("The text does not appear to be in English.")
    if re.search(PERSONAL_PATTERN, all_text, flags=re.IGNORECASE):
        review_reasons.append("The text mentions health, legal, money or other personal circumstances.")
    asked = find_questions(all_text)
    if asked:
        review_reasons.append("The applicant asks staff a question.")
        questions.extend(f"The applicant asks: {question}" for question in asked)

    found = ", ".join(tag.replace("_", " ") for tag in tags) if tags else "no craft keywords"
    summary = f"Keyword draft (no model): mentions {found}. Requested areas: {', '.join(requested_areas)}."
    return {"tags": tags, "summary": summary, "suggested_areas": suggested, "evidence": evidence,
            "questions_for_staff": questions, "needs_review": bool(review_reasons),
            "review_reasons": review_reasons}


def draft_applications(applications: list[Application], areas_file: AreasFile) -> list[dict]:
    """Offline drafts for every application, checked by verify.py and sorted by application_id."""
    drafts = []
    for application in sorted(applications, key=lambda a: a.data["application_id"]):
        texts = read_free_text(application.data)
        requested = list(dict.fromkeys(application.data["requested_areas"]))
        raw = draft_offline(texts, requested)
        drafts.append(verify_draft(raw, application.data["application_id"], texts,
                                   set(areas_file.areas), drafted_by="offline", model=""))
    return drafts
