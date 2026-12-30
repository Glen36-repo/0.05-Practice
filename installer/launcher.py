"""Entry point for both programs: `0.05 PRACTICE.exe` (the window) and `practice.exe` (Claude's tools, set-up)."""

import sys

from practice.cli import main

if __name__ == "__main__":
    sys.exit(main())
