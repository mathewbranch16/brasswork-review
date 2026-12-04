"""Write the pipeline's output files (CSV and JSONL) in UTF-8.

Input:  a file path, and the rows or objects to write
Output: files on disk
"""
import csv
from pathlib import Path


def write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    """Write rows (dicts) to a CSV file with a header line, in the given column order.

    The file is always written, even with no rows, so every run produces every file.
    """
    # newline="" stops Windows from adding a blank line between rows.
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
