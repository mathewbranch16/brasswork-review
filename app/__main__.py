"""Start the review app with one command: python -m app

Input:  --input <data folder> (default data), --output <pipeline output folder> (default output),
        optional --port
Output: a web server on this computer only, at http://127.0.0.1:5050

Run the pipeline first; the app shows its results. Decisions are saved in <output>/decisions.db.
"""
import argparse
import sys
from pathlib import Path

from app.data import load_review_data
from app.routes import create_app
from brasswork.config import APP_HOST, APP_PORT, DB_FILENAME


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """--input, --output and --port, all with defaults so `python -m app` works on its own."""
    parser = argparse.ArgumentParser(prog="python -m app", description="Review applications and record decisions.")
    parser.add_argument("--input", type=Path, default=Path("data"), help="folder with applications.jsonl and areas.json")
    parser.add_argument("--output", type=Path, default=Path("output"), help="folder the pipeline wrote its files to")
    parser.add_argument("--port", type=int, default=APP_PORT, help=f"port to listen on (default {APP_PORT})")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Load the data, then run the web server until Ctrl+C. Returns 1 if the data isn't there."""
    args = parse_args(argv)
    try:
        data = load_review_data(args.input, args.output)
    except FileNotFoundError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    app = create_app(data, args.output / DB_FILENAME)
    print(f"Review app: http://{APP_HOST}:{args.port}  (Ctrl+C to stop)")
    app.run(host=APP_HOST, port=args.port, debug=False)  # debug stays off: its console can run code
    return 0


if __name__ == "__main__":
    sys.exit(main())
