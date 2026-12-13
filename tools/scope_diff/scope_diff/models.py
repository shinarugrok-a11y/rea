"""Plain data types shared by the scope-diff loader, git reader, and checker."""

from __future__ import annotations

import enum
from dataclasses import dataclass


class FileStatus(enum.StrEnum):
    """How git says a staged file changed."""

    ADDED = "added"
    DELETED = "deleted"
    MODIFIED = "modified"


class ChangeKind(enum.StrEnum):
    """The kind of out-of-scope change the checker found."""

    SYMBOL_ADDED = "symbol added"
    SYMBOL_DELETED = "symbol deleted"
    SYMBOL_MODIFIED = "symbol body changed"
    SIGNATURE_CHANGED = "signature changed"
    MODULE_LEVEL_CHANGED = "module-level code changed"
    FILE_ADDED = "file added"
    FILE_DELETED = "file deleted"
    FILE_MODIFIED = "file modified"
    UNPARSEABLE = "python source could not be parsed"
    SCOPE_FILE_STAGED = "the task-scope file itself is staged"


@dataclass(frozen=True)
class StagedFile:
    """One staged path with its old (base) and new (index) Python source, when relevant."""

    path: str
    status: FileStatus
    old_source: str | None
    new_source: str | None


@dataclass(frozen=True)
class Violation:
    """One change that falls outside the declared task scope."""

    file_path: str
    change_kind: ChangeKind
    symbol_name: str | None = None

    def describe(self) -> str:
        """Return a single human-readable line describing this violation."""
        if self.symbol_name is None:
            return f"{self.file_path}: {self.change_kind}"
        return f"{self.file_path}::{self.symbol_name}: {self.change_kind}"
