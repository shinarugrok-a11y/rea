#!/usr/bin/env python3
"""Launcher so git and pre-commit can run the scope-diff hook without installing it."""

from __future__ import annotations

import sys
from pathlib import Path

TOOL_DIRECTORY = Path(__file__).resolve().parent


def launch() -> int:
    """Make the scope_diff package importable from this directory and run its CLI."""
    sys.path.insert(0, str(TOOL_DIRECTORY))
    from scope_diff.cli import main  # noqa: PLC0415 - import needs the path set first

    return main()


if __name__ == "__main__":
    sys.exit(launch())
