"""Compare staged changes against a task scope and list every out-of-scope change."""

from __future__ import annotations

from scope_diff.models import ChangeKind, FileStatus, StagedFile, Violation
from scope_diff.scope_file import TaskScope
from scope_diff.symbols import (
    MODULE_LEVEL_NAME,
    SymbolFingerprint,
    base_qualified_name,
    collect_fingerprints,
)

PYTHON_SUFFIX = ".py"
EMPTY_SOURCE = ""
FILE_STATUS_TO_CHANGE_KIND = {
    FileStatus.ADDED: ChangeKind.FILE_ADDED,
    FileStatus.DELETED: ChangeKind.FILE_DELETED,
    FileStatus.MODIFIED: ChangeKind.FILE_MODIFIED,
}


def check_staged_files(
    staged_files: list[StagedFile],
    scope: TaskScope,
    scope_file_path: str | None,
) -> list[Violation]:
    """Return every violation across all staged files, in a stable order."""
    violations: list[Violation] = []
    for staged_file in staged_files:
        violations.extend(check_one_file(staged_file, scope, scope_file_path))
    return violations


def check_one_file(
    staged_file: StagedFile,
    scope: TaskScope,
    scope_file_path: str | None,
) -> list[Violation]:
    """Return the violations for a single staged file."""
    if staged_file.path == scope_file_path:
        return [Violation(staged_file.path, ChangeKind.SCOPE_FILE_STAGED)]
    if scope.allows_whole_file(staged_file.path):
        return []
    if should_diff_symbols(staged_file, scope):
        return compare_python_sources(staged_file, scope)
    change_kind = FILE_STATUS_TO_CHANGE_KIND[staged_file.status]
    return [Violation(staged_file.path, change_kind)]


def should_diff_symbols(staged_file: StagedFile, scope: TaskScope) -> bool:
    """Decide whether a file gets a symbol-level AST diff instead of a file-level verdict.

    Modified Python files are always AST-diffed, so formatting-only edits pass and real
    edits are named symbol by symbol. Added or deleted Python files are AST-diffed only
    when the scope grants symbols in them; otherwise one file-level line is clearer.
    """
    if not staged_file.path.endswith(PYTHON_SUFFIX):
        return False
    if staged_file.status == FileStatus.MODIFIED:
        return True
    return scope.has_symbol_grants_for(staged_file.path)


def compare_python_sources(staged_file: StagedFile, scope: TaskScope) -> list[Violation]:
    """AST-diff the old and new source of one Python file, symbol by symbol."""
    old_source = staged_file.old_source or EMPTY_SOURCE
    new_source = staged_file.new_source or EMPTY_SOURCE
    try:
        old_fingerprints = collect_fingerprints(old_source)
        new_fingerprints = collect_fingerprints(new_source)
    except SyntaxError:
        return [Violation(staged_file.path, ChangeKind.UNPARSEABLE)]
    violations = []
    all_names = sorted(set(old_fingerprints) | set(new_fingerprints))
    for symbol_name in all_names:
        old_fingerprint = old_fingerprints.get(symbol_name)
        new_fingerprint = new_fingerprints.get(symbol_name)
        change_kind = classify_change(symbol_name, old_fingerprint, new_fingerprint)
        if change_kind is None:
            continue
        if is_change_allowed(staged_file.path, symbol_name, scope):
            continue
        violations.append(Violation(staged_file.path, change_kind, symbol_name))
    return violations


def classify_change(
    symbol_name: str,
    old_fingerprint: SymbolFingerprint | None,
    new_fingerprint: SymbolFingerprint | None,
) -> ChangeKind | None:
    """Return how one symbol changed between versions, or None when it is unchanged."""
    if old_fingerprint == new_fingerprint:
        return None
    if symbol_name == MODULE_LEVEL_NAME:
        return ChangeKind.MODULE_LEVEL_CHANGED
    return classify_symbol_change(old_fingerprint, new_fingerprint)


def classify_symbol_change(
    old_fingerprint: SymbolFingerprint | None,
    new_fingerprint: SymbolFingerprint | None,
) -> ChangeKind:
    """Name the change for a function or class whose fingerprints are known to differ."""
    if old_fingerprint is None:
        return ChangeKind.SYMBOL_ADDED
    if new_fingerprint is None:
        return ChangeKind.SYMBOL_DELETED
    if old_fingerprint.signature_dump != new_fingerprint.signature_dump:
        return ChangeKind.SIGNATURE_CHANGED
    return ChangeKind.SYMBOL_MODIFIED


def is_change_allowed(file_path: str, symbol_name: str, scope: TaskScope) -> bool:
    """Return True when the scope grants a change to this symbol or to module-level code."""
    if symbol_name == MODULE_LEVEL_NAME:
        return scope.allows_module_level(file_path)
    return scope.allows_symbol(file_path, base_qualified_name(symbol_name))
