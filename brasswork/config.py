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
