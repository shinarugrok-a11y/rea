"""Load and query the task-scope file that lists what an agent was allowed to change."""

from __future__ import annotations

import fnmatch
import tomllib
from dataclasses import dataclass
from pathlib import Path

SCOPE_TABLE_NAME = "scope"
TASK_KEY = "task"
FILES_KEY = "files"
SYMBOLS_KEY = "symbols"
MODULE_LEVEL_KEY = "module_level"
SYMBOL_SEPARATOR = "::"
QUALIFIED_NAME_SEPARATOR = "."
EXPECTED_SYMBOL_PARTS = 2


class ScopeFileError(Exception):
    """Raised when the task-scope file cannot be read or is malformed."""


class ScopeFileMissingError(ScopeFileError):
    """Raised when the task-scope file does not exist."""


@dataclass(frozen=True)
class SymbolGrant:
    """One allowed symbol: a repository-relative file path plus a dotted qualified name."""

    file_path: str
    qualified_name: str


@dataclass(frozen=True)
class TaskScope:
    """The declared scope of one agent task."""

    task_description: str
    file_patterns: tuple[str, ...]
    symbol_grants: tuple[SymbolGrant, ...]
    module_level_files: tuple[str, ...]

    def allows_whole_file(self, file_path: str) -> bool:
        """Return True when the file matches one of the whole-file glob patterns."""
        return any(fnmatch.fnmatchcase(file_path, pattern) for pattern in self.file_patterns)

    def has_symbol_grants_for(self, file_path: str) -> bool:
        """Return True when at least one symbol or module-level grant names this file."""
        if file_path in self.module_level_files:
            return True
        return any(grant.file_path == file_path for grant in self.symbol_grants)

    def allows_symbol(self, file_path: str, qualified_name: str) -> bool:
        """Return True when the symbol, or a class or function that encloses it, is granted."""
        for grant in self.symbol_grants:
            if grant.file_path != file_path:
                continue
            if qualified_name == grant.qualified_name:
                return True
            enclosing_prefix = grant.qualified_name + QUALIFIED_NAME_SEPARATOR
            if qualified_name.startswith(enclosing_prefix):
                return True
        return False

    def allows_module_level(self, file_path: str) -> bool:
        """Return True when module-level code in this file may change."""
        return file_path in self.module_level_files


def load_task_scope(scope_path: Path) -> TaskScope:
    """Read and validate a TOML task-scope file from disk."""
    if not scope_path.is_file():
        message = f"task-scope file not found: {scope_path}"
        raise ScopeFileMissingError(message)
    try:
        with scope_path.open("rb") as scope_stream:
            document = tomllib.load(scope_stream)
    except tomllib.TOMLDecodeError as error:
        message = f"task-scope file is not valid TOML: {scope_path}: {error}"
        raise ScopeFileError(message) from error
    return parse_task_scope(document)


def parse_task_scope(document: dict[str, object]) -> TaskScope:
    """Turn an already-parsed TOML document into a validated TaskScope."""
    scope_table = document.get(SCOPE_TABLE_NAME)
    if not isinstance(scope_table, dict):
        message = f"task-scope file needs a [{SCOPE_TABLE_NAME}] table"
        raise ScopeFileError(message)
    task_description = scope_table.get(TASK_KEY, "")
    if not isinstance(task_description, str):
        message = f"'{TASK_KEY}' must be a string"
        raise ScopeFileError(message)
    symbol_entries = read_string_list(scope_table, SYMBOLS_KEY)
    symbol_grants = []
    for entry in symbol_entries:
        symbol_grants.append(parse_symbol_grant(entry))
    return TaskScope(
        task_description=task_description,
        file_patterns=read_string_list(scope_table, FILES_KEY),
        symbol_grants=tuple(symbol_grants),
        module_level_files=read_string_list(scope_table, MODULE_LEVEL_KEY),
    )


def read_string_list(scope_table: dict[str, object], key: str) -> tuple[str, ...]:
    """Return the list of strings stored under key, or an empty tuple when absent."""
    raw_value = scope_table.get(key, [])
    if not isinstance(raw_value, list):
        message = f"'{key}' must be a list of strings"
        raise ScopeFileError(message)
    values = []
    for item in raw_value:
        if not isinstance(item, str) or not item:
            message = f"'{key}' must contain only non-empty strings"
            raise ScopeFileError(message)
        values.append(item)
    return tuple(values)


def parse_symbol_grant(entry: str) -> SymbolGrant:
    """Split a 'path/to/file.py::Qualified.name' entry into a SymbolGrant."""
    parts = entry.split(SYMBOL_SEPARATOR)
    if len(parts) != EXPECTED_SYMBOL_PARTS:
        message = f"symbol entry must look like 'path.py{SYMBOL_SEPARATOR}Name': {entry!r}"
        raise ScopeFileError(message)
    file_path, qualified_name = parts
    if not file_path or not qualified_name:
        message = f"symbol entry has an empty path or name: {entry!r}"
        raise ScopeFileError(message)
    return SymbolGrant(file_path=file_path, qualified_name=qualified_name)
