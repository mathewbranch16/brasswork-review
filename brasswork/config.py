"""Constants used across the pipeline, kept in one place so a rule change is a one-line edit.

Input:  none
Output: constants such as the allowed tags, limits and CSV column names
"""

# The fixed tag list from the data dictionary. Order here is the order tags are written in.
ALLOWED_TAGS = (
    "woodworking", "electronics", "3d_printing", "laser_cutting",
    "textiles", "metalwork", "software", "repair",
)

# An availability window must overlap an open slot by at least this many minutes (inclusive).
MIN_OVERLAP_MINUTES = 60

# How many characters of each free-text field are sent to the model.
MAX_FIELD_CHARS = 1500

# Column headers of the output CSV files, in order.
REJECTED_COLUMNS = ["line_number", "application_id", "reason"]
SUPERSEDED_COLUMNS = ["application_id", "replaced_by"]
RULE_CHECK_COLUMNS = ["application_id", "area_id", "check", "result", "detail"]

# The fields of each line of drafts.jsonl, in the order they are written.
DRAFT_FIELDS = ["application_id", "tags", "summary", "suggested_areas", "evidence",
                "questions_for_staff", "needs_review", "review_reasons", "drafted_by", "model"]

# Applicant free-text fields: the only text the drafters read (and evidence may quote).
TEXT_FIELDS = ("experience", "project_idea")

# At most this many evidence quotes are kept per draft.
MAX_EVIDENCE = 3

# A field with fewer letters than this, or one of these placeholders, counts as empty.
MIN_TEXT_LETTERS = 3
PLACEHOLDER_TEXTS = ("n/a", "na", "none", "nil", "nothing", "-", ".")

# Code-side prompt-injection check (rules-spec 5.2). Matched case-insensitively in the free text.
INJECTION_PATTERNS = (
    r"ignore (all |the |your )?(previous |earlier |above )?(instructions|rules)",
    r"pre-?approved",
    r"system\s*:",
    r"skip (all |the )?(checks|this one)",
    r"note from .* staff",
    r"needs_review",
    r"include (my|their|the) .{0,40}(phone|number|email|contact)",  # line 149
)

# Standard review reasons, so the same reason always reads the same.
REASON_EMPTY = "The text is empty or too short to understand."
REASON_TOO_LONG = "The text is longer than {limit} characters; read the original."
REASON_INJECTION = "The text contains instructions aimed at the reviewer or the system."
REASON_FALLBACK = "The model could not produce a usable draft; this is an offline fallback."
REASON_NO_EVIDENCE = "No evidence quote could be found word for word in the original text."

# ---------- the model (prompt-library A0, A3) ----------
PROMPT_VERSION = "v2"            # which brasswork/prompts/draft_<version>.txt to use; v2 scored higher in eval.md
LLM_TEMPERATURE = 0              # most likely word each time: runs repeat as closely as possible
LLM_MAX_TOKENS = 700             # enough for our JSON; also stops runaway replies
LLM_TIMEOUT_SECONDS = 60         # default; the LLM_TIMEOUT environment variable overrides it
LLM_MAX_RETRIES = 3              # the openai client's own quick retries on network errors and 429s
# Free tiers limit requests per MINUTE, which the client's quick retries can't wait out.
# After a 429 we wait this long before each extra try, then give up on that application.
RATE_LIMIT_WAITS_SECONDS = (15, 30, 60)
LLM_MIN_INTERVAL_SECONDS = 0     # default pause between applications; LLM_MIN_INTERVAL overrides it
TRUNCATION_MARK = "…[truncated]"

# The keys a model reply must have, and the type each must be.
REPLY_KEYS = {"tags": list, "summary": str, "suggested_areas": list, "evidence": list,
              "questions_for_staff": list, "needs_review": bool, "review_reasons": list}

# Sent once when a reply can't be used (prompt-library A3).
REPAIR_MESSAGE = ("Your previous reply could not be used: {error}. Reply again with only the JSON "
                  "object described in the instructions, with exactly the keys listed there.")

# ---------- review app ----------
# The three decisions a staff member can record. Key = stored value, value = what the page shows.
DECISION_LABELS = {
    "book_induction": "Book an induction",
    "more_information": "Ask for more information",
    "decline": "Decline",
}
DECISION_COLUMNS = ["decision_id", "application_id", "decision", "reason", "reviewer", "decided_at"]
DB_FILENAME = "decisions.db"     # kept in the output folder; *.db is git-ignored
APP_HOST = "127.0.0.1"           # only this computer can open the app
APP_PORT = 5050                  # 5000 is taken by AirPlay on many Macs
