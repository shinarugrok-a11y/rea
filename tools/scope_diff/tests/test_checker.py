"""Unit tests for the AST scope checker, using in-memory sources (no git needed)."""

from __future__ import annotations

from scope_diff.checker import check_staged_files
from scope_diff.models import ChangeKind, FileStatus, StagedFile, Violation
from scope_diff.scope_file import SymbolGrant, TaskScope
from scope_diff.symbols import MODULE_LEVEL_NAME

TARGET_FILE = "pkg/service.py"
SCOPE_FILE = ".scope.toml"
ORIGINAL_SOURCE = '''"""Service module."""

import os

RETRY_LIMIT = 3


def fetch(url: str) -> str:
    """Fetch a URL."""
    return url


class Client:
    """A tiny client."""

    def connect(self) -> None:
        """Connect."""
        os.getcwd()

    def close(self) -> None:
        """Close."""
'''


def make_scope(
    symbols: tuple[str, ...] = (),
    files: tuple[str, ...] = (),
    module_level: tuple[str, ...] = (),
) -> TaskScope:
    """Build a TaskScope whose symbol grants all point at TARGET_FILE."""
    grants = []
    for qualified_name in symbols:
        grants.append(SymbolGrant(file_path=TARGET_FILE, qualified_name=qualified_name))
    return TaskScope(
        task_description="test task",
        file_patterns=files,
        symbol_grants=tuple(grants),
        module_level_files=module_level,
    )


def modified_file(new_source: str, path: str = TARGET_FILE) -> StagedFile:
    """Return a staged modification of path from ORIGINAL_SOURCE to new_source."""
    return StagedFile(
        path=path,
        status=FileStatus.MODIFIED,
        old_source=ORIGINAL_SOURCE,
        new_source=new_source,
    )


def run_checker(staged_file: StagedFile, scope: TaskScope) -> list[Violation]:
    """Check one staged file against scope, with the default scope-file path."""
    return check_staged_files([staged_file], scope, SCOPE_FILE)


def test_in_scope_function_edit_passes() -> None:
    """Editing only the granted function produces no violations."""
    new_source = ORIGINAL_SOURCE.replace("return url", "return url.strip()")
    violations = run_checker(modified_file(new_source), make_scope(symbols=("fetch",)))
    assert violations == []


def test_out_of_scope_function_edit_is_reported() -> None:
    """Editing a method that was not granted is reported by its qualified name."""
    new_source = ORIGINAL_SOURCE.replace('"""Close."""', '"""Close."""\n        os.remove("x")')
    violations = run_checker(modified_file(new_source), make_scope(symbols=("fetch",)))
    assert violations == [Violation(TARGET_FILE, ChangeKind.SYMBOL_MODIFIED, "Client.close")]


def test_deleted_symbol_is_reported() -> None:
    """Deleting a method that was not granted is reported as a deletion."""
    close_method = '''
    def close(self) -> None:
        """Close."""
'''
    new_source = ORIGINAL_SOURCE.replace(close_method, "")
    violations = run_checker(modified_file(new_source), make_scope(symbols=("fetch",)))
    assert violations == [Violation(TARGET_FILE, ChangeKind.SYMBOL_DELETED, "Client.close")]


def test_signature_change_is_reported_separately() -> None:
    """Changing a function's parameters is reported as a signature change."""
    new_source = ORIGINAL_SOURCE.replace("def fetch(url: str)", "def fetch(url: str, timeout: int)")
    violations = run_checker(modified_file(new_source), make_scope(symbols=("Client",)))
    assert violations == [Violation(TARGET_FILE, ChangeKind.SIGNATURE_CHANGED, "fetch")]


def test_added_symbol_outside_scope_is_reported() -> None:
    """Adding a new function that the scope does not name is reported."""
    new_source = ORIGINAL_SOURCE + '\n\ndef helper() -> None:\n    """Help."""\n'
    violations = run_checker(modified_file(new_source), make_scope(symbols=("fetch",)))
    assert violations == [Violation(TARGET_FILE, ChangeKind.SYMBOL_ADDED, "helper")]


def test_module_level_edit_is_reported_unless_granted() -> None:
    """Changing a module constant is a module-level change; granting module_level allows it."""
    new_source = ORIGINAL_SOURCE.replace("RETRY_LIMIT = 3", "RETRY_LIMIT = 30")
    staged_file = modified_file(new_source)
    strict_violations = run_checker(staged_file, make_scope(symbols=("fetch",)))
    expected = Violation(TARGET_FILE, ChangeKind.MODULE_LEVEL_CHANGED, MODULE_LEVEL_NAME)
    assert strict_violations == [expected]
    relaxed_scope = make_scope(symbols=("fetch",), module_level=(TARGET_FILE,))
    assert run_checker(staged_file, relaxed_scope) == []


def test_new_file_outside_scope_is_reported() -> None:
    """A brand-new file that no pattern or grant covers is reported as an added file."""
    new_file = StagedFile(
        path="pkg/backdoor.py",
        status=FileStatus.ADDED,
        old_source=None,
        new_source="VALUE = 1\n",
    )
    violations = run_checker(new_file, make_scope(symbols=("fetch",)))
    assert violations == [Violation("pkg/backdoor.py", ChangeKind.FILE_ADDED)]


def test_ungranted_python_file_edit_names_the_symbol() -> None:
    """Editing a Python file the scope never mentions is reported symbol by symbol."""
    new_source = ORIGINAL_SOURCE.replace("return url", "return url.upper()")
    violations = run_checker(modified_file(new_source), make_scope())
    assert violations == [Violation(TARGET_FILE, ChangeKind.SYMBOL_MODIFIED, "fetch")]


def test_non_python_file_needs_a_whole_file_pattern() -> None:
    """Non-Python files cannot be symbol-diffed, so only a files pattern allows them."""
    readme_change = StagedFile("docs/notes.md", FileStatus.MODIFIED, None, None)
    violations = run_checker(readme_change, make_scope(symbols=("fetch",)))
    assert violations == [Violation("docs/notes.md", ChangeKind.FILE_MODIFIED)]
    assert run_checker(readme_change, make_scope(files=("docs/*.md",))) == []


def test_formatting_and_comment_changes_are_ignored() -> None:
    """Whitespace and comments do not change the AST, so they are never violations."""
    new_source = ORIGINAL_SOURCE.replace("return url", "return url  # unchanged behavior")
    new_source = new_source.replace("import os", "import os\n\n")
    violations = run_checker(modified_file(new_source), make_scope())
    assert violations == []


def test_class_grant_covers_methods_but_method_grant_does_not_cover_siblings() -> None:
    """Granting a class allows its methods; granting one method leaves siblings frozen."""
    new_source = ORIGINAL_SOURCE.replace("os.getcwd()", "os.getpid()")
    new_source = new_source.replace('"""Close."""', '"""Close the client."""')
    staged_file = modified_file(new_source)
    assert run_checker(staged_file, make_scope(symbols=("Client",))) == []
    method_only = run_checker(staged_file, make_scope(symbols=("Client.connect",)))
    assert method_only == [Violation(TARGET_FILE, ChangeKind.SYMBOL_MODIFIED, "Client.close")]


def test_staged_scope_file_is_reported() -> None:
    """Staging the scope file itself is flagged so an agent cannot widen its own scope."""
    scope_change = StagedFile(SCOPE_FILE, FileStatus.MODIFIED, None, None)
    violations = run_checker(scope_change, make_scope(files=("*",)))
    assert violations == [Violation(SCOPE_FILE, ChangeKind.SCOPE_FILE_STAGED)]


def test_unparseable_python_is_reported() -> None:
    """A syntax error in a symbol-scoped file is reported instead of crashing."""
    violations = run_checker(modified_file("def broken(:\n"), make_scope(symbols=("fetch",)))
    assert violations == [Violation(TARGET_FILE, ChangeKind.UNPARSEABLE)]


def test_whole_file_pattern_allows_any_change() -> None:
    """A files glob allows every change in a matching file, symbols included."""
    violations = run_checker(modified_file("VALUE = 2\n"), make_scope(files=("pkg/*.py",)))
    assert violations == []
