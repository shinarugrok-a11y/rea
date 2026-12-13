"""Read staged changes from git with plain subprocess calls (no network, no LLM)."""

from __future__ import annotations

import subprocess
from pathlib import Path

from scope_diff.models import FileStatus, StagedFile

GIT_EXECUTABLE = "git"
GIT_SUCCESS_CODE = 0
PYTHON_SUFFIX = ".py"
EMPTY_TREE_OBJECT = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
NUL_SEPARATOR = "\0"
INDEX_REVISION_PREFIX = ":"
TOKENS_PER_ENTRY = 2
STATUS_LETTER_TO_FILE_STATUS = {
    "A": FileStatus.ADDED,
    "D": FileStatus.DELETED,
}


class GitCommandError(Exception):
    """Raised when a git command exits with a failure code."""


def run_git(arguments: list[str], repo_root: Path) -> str:
    """Run one git command inside repo_root and return its standard output as text."""
    command = [GIT_EXECUTABLE, *arguments]
    completed = subprocess.run(  # fixed argument list, never a shell
        command,
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if completed.returncode != GIT_SUCCESS_CODE:
        message = f"git {' '.join(arguments)} failed: {completed.stderr.strip()}"
        raise GitCommandError(message)
    return completed.stdout


def find_repo_root(start_directory: Path) -> Path:
    """Return the top-level directory of the git work tree that contains start_directory."""
    top_level = run_git(["rev-parse", "--show-toplevel"], start_directory)
    return Path(top_level.strip())


def resolve_base_tree(repo_root: Path, base_ref: str) -> str:
    """Return base_ref when it names a commit, or git's empty tree before the first commit."""
    try:
        run_git(["rev-parse", "--verify", "--quiet", f"{base_ref}^{{commit}}"], repo_root)
    except GitCommandError:
        return EMPTY_TREE_OBJECT
    return base_ref


def list_staged_changes(repo_root: Path, base_tree: str) -> list[tuple[str, FileStatus]]:
    """Return (path, status) for every file staged relative to base_tree, renames split."""
    raw_output = run_git(
        ["diff", "--cached", "--name-status", "--no-renames", "-z", base_tree],
        repo_root,
    )
    tokens = []
    for token in raw_output.split(NUL_SEPARATOR):
        if token:
            tokens.append(token)
    changes = []
    status_tokens = tokens[0::TOKENS_PER_ENTRY]
    path_tokens = tokens[1::TOKENS_PER_ENTRY]
    for status_letter, path in zip(status_tokens, path_tokens, strict=True):
        file_status = STATUS_LETTER_TO_FILE_STATUS.get(status_letter, FileStatus.MODIFIED)
        changes.append((path, file_status))
    return changes


def read_blob(repo_root: Path, revision_and_path: str) -> str:
    """Return the text of one blob, for example 'HEAD:pkg/mod.py' or ':pkg/mod.py'."""
    return run_git(["show", revision_and_path], repo_root)


def read_old_source(repo_root: Path, base_tree: str, path: str, status: FileStatus) -> str | None:
    """Return the base version of a staged Python file, or None when it did not exist."""
    if status == FileStatus.ADDED:
        return None
    return read_blob(repo_root, f"{base_tree}:{path}")


def read_new_source(repo_root: Path, path: str, status: FileStatus) -> str | None:
    """Return the staged (index) version of a Python file, or None when it was deleted."""
    if status == FileStatus.DELETED:
        return None
    return read_blob(repo_root, f"{INDEX_REVISION_PREFIX}{path}")


def load_staged_files(repo_root: Path, base_ref: str) -> list[StagedFile]:
    """Collect every staged file, reading old and new source only for Python files."""
    base_tree = resolve_base_tree(repo_root, base_ref)
    staged_files = []
    for path, status in list_staged_changes(repo_root, base_tree):
        old_source = None
        new_source = None
        if path.endswith(PYTHON_SUFFIX):
            old_source = read_old_source(repo_root, base_tree, path, status)
            new_source = read_new_source(repo_root, path, status)
        staged_files.append(
            StagedFile(path=path, status=status, old_source=old_source, new_source=new_source)
        )
    return staged_files
