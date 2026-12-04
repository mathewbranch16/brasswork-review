"""Entry point so the pipeline runs with: python -m brasswork --input data --output output [--offline]

Input:  command-line arguments (handled by cli.py)
Output: the process exit code returned by cli.main()
"""
import sys

from brasswork.cli import main

if __name__ == "__main__":
    sys.exit(main())
