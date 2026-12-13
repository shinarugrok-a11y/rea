"""Tests for the custom readability checker, including a self-check of this tool."""

from __future__ import annotations

from pathlib import Path

from scope_diff.readability_check import (
    COMPREHENSION_MESSAGE,
    EXIT_CLEAN,
    NESTED_TERNARY_MESSAGE,
    check_source,
    main,
)

TOOL_DIRECTORY = Path(__file__).resolve().parent.parent
SAMPLE_FILE = "sample.py"


def finding_messages(source: str) -> list[str]:
    """Return just the messages the checker reports for source."""
    messages = []
    for finding in check_source(SAMPLE_FILE, source):
        messages.append(finding.message)
    return messages


def test_tool_directory_is_clean() -> None:
    """Every Python file in this tool passes its own readability rules."""
    assert main([str(TOOL_DIRECTORY)]) == EXIT_CLEAN


def test_nested_ternary_is_reported() -> None:
    """A conditional expression inside another one is reported."""
    source = "LABEL = 'a' if FLAG else ('b' if OTHER else 'c')\n"
    assert finding_messages(source) == [NESTED_TERNARY_MESSAGE]


def test_multi_loop_comprehension_is_reported() -> None:
    """A comprehension with two 'for' clauses is reported."""
    source = "PAIRS = [(row, col) for row in ROWS for col in COLS]\n"
    assert finding_messages(source) == [COMPREHENSION_MESSAGE]


def test_bare_number_is_reported_but_named_constant_is_not() -> None:
    """Numbers inside code are reported; UPPER_CASE constant definitions are allowed."""
    source = "TIMEOUT_SECONDS = 30\n\ndef wait() -> int:\n    return 30\n"
    findings = check_source(SAMPLE_FILE, source)
    line_numbers = []
    for finding in findings:
        line_numbers.append(finding.line_number)
    assert line_numbers == [len(source.splitlines())]


def test_zero_one_and_booleans_are_allowed() -> None:
    """The literals 0, 1, True, and False are never treated as magic numbers."""
    source = "def first(items: list[int]) -> int:\n    return items[0] + 1 if True else False\n"
    assert finding_messages(source) == []
