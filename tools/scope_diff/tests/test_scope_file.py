"""Tests for loading and validating the TOML task-scope file."""

from __future__ import annotations

from pathlib import Path

import pytest

from scope_diff.scope_file import (
    ScopeFileError,
    ScopeFileMissingError,
    SymbolGrant,
    load_task_scope,
)

VALID_SCOPE = """
[scope]
task = "Fix the parser"
files = ["docs/*.md"]
symbols = ["pkg/parser.py::Parser.parse"]
module_level = ["pkg/parser.py"]
"""


def write_scope(tmp_path: Path, text: str) -> Path:
    """Write text to a scope file under tmp_path and return its path."""
    scope_path = tmp_path / ".scope.toml"
    scope_path.write_text(text, encoding="utf-8")
    return scope_path


def test_valid_scope_file_loads(tmp_path: Path) -> None:
    """A well-formed scope file produces the expected patterns and grants."""
    scope = load_task_scope(write_scope(tmp_path, VALID_SCOPE))
    assert scope.task_description == "Fix the parser"
    assert scope.file_patterns == ("docs/*.md",)
    assert scope.symbol_grants == (SymbolGrant("pkg/parser.py", "Parser.parse"),)
    assert scope.module_level_files == ("pkg/parser.py",)


def test_missing_scope_file_raises(tmp_path: Path) -> None:
    """A missing scope file raises the dedicated missing-file error."""
    with pytest.raises(ScopeFileMissingError):
        load_task_scope(tmp_path / "absent.toml")


def test_symbol_without_separator_is_rejected(tmp_path: Path) -> None:
    """A symbol entry without the '::' separator is rejected."""
    bad_scope = '[scope]\nsymbols = ["pkg/parser.py:Parser.parse"]\n'
    with pytest.raises(ScopeFileError, match="symbol entry"):
        load_task_scope(write_scope(tmp_path, bad_scope))


def test_missing_scope_table_is_rejected(tmp_path: Path) -> None:
    """A file without a [scope] table is rejected."""
    with pytest.raises(ScopeFileError, match=r"\[scope\]"):
        load_task_scope(write_scope(tmp_path, 'files = ["a.py"]\n'))


def test_invalid_toml_is_rejected(tmp_path: Path) -> None:
    """Broken TOML is reported as a scope-file error, not a crash."""
    with pytest.raises(ScopeFileError, match="not valid TOML"):
        load_task_scope(write_scope(tmp_path, "[scope\n"))
