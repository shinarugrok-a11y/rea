"""Command-line entry point for the scope-diff pre-commit hook."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import TextIO

from scope_diff.checker import check_staged_files
from scope_diff.git_staged import GitCommandError, find_repo_root, load_staged_files
from scope_diff.models import Violation
from scope_diff.scope_file import (
    ScopeFileError,
    ScopeFileMissingError,
    TaskScope,
    load_task_scope,
)

EXIT_OK = 0
EXIT_SCOPE_VIOLATION = 1
EXIT_USAGE_ERROR = 2
EXIT_SCOPE_MISSING = 3
EXIT_SCOPE_INVALID = 4
EXIT_GIT_ERROR = 5

DEFAULT_SCOPE_FILE_NAME = ".scope.toml"
SCOPE_FILE_ENV_VAR = "SCOPE_DIFF_FILE"
DEFAULT_BASE_REF = "HEAD"
HOOK_NAME = "scope-diff"


def build_argument_parser() -> argparse.ArgumentParser:
    """Describe the hook's command-line options."""
    parser = argparse.ArgumentParser(
        prog=HOOK_NAME,
        description="Fail the commit when staged changes fall outside the declared task scope.",
    )
    parser.add_argument(
        "--scope",
        default=None,
        help=(
            f"task-scope TOML file (default: env {SCOPE_FILE_ENV_VAR}, "
            f"else {DEFAULT_SCOPE_FILE_NAME})"
        ),
    )
    parser.add_argument(
        "--base",
        default=DEFAULT_BASE_REF,
        help=f"commit to diff the index against (default: {DEFAULT_BASE_REF})",
    )
    parser.add_argument(
        "--allow-missing-scope",
        action="store_true",
        help="exit successfully when no task-scope file exists (default: fail closed)",
    )
    return parser


def resolve_scope_path(repo_root: Path, cli_scope: str | None) -> Path:
    """Pick the scope file from the CLI flag, then the environment, then the default name."""
    chosen_scope = cli_scope
    if chosen_scope is None:
        chosen_scope = os.environ.get(SCOPE_FILE_ENV_VAR)
    if chosen_scope is None:
        chosen_scope = DEFAULT_SCOPE_FILE_NAME
    scope_path = Path(chosen_scope)
    if not scope_path.is_absolute():
        scope_path = repo_root / scope_path
    return scope_path


def repo_relative_path(repo_root: Path, file_path: Path) -> str | None:
    """Return file_path relative to repo_root in git's slash form, or None when outside it."""
    try:
        relative_path = file_path.resolve().relative_to(repo_root.resolve())
    except ValueError:
        return None
    return relative_path.as_posix()


def report_violations(violations: list[Violation], scope: TaskScope, stream: TextIO) -> None:
    """Print every violation with a short explanation of how to fix the commit."""
    print(f"{HOOK_NAME}: {len(violations)} change(s) fall outside the task scope.", file=stream)
    if scope.task_description:
        print(f"{HOOK_NAME}: task: {scope.task_description}", file=stream)
    for violation in violations:
        print(f"  - {violation.describe()}", file=stream)
    print(
        f"{HOOK_NAME}: unstage or revert these changes, or widen the scope file on purpose.",
        file=stream,
    )


def handle_missing_scope(
    error: ScopeFileMissingError,
    allow_missing_scope: bool,
    stream: TextIO,
) -> int:
    """Return the exit code for a missing scope file: fail closed unless explicitly allowed."""
    if allow_missing_scope:
        print(f"{HOOK_NAME}: no task-scope file; skipping check.", file=stream)
        return EXIT_OK
    print(f"{HOOK_NAME}: {error}", file=stream)
    return EXIT_SCOPE_MISSING


def run_check(arguments: argparse.Namespace, stream: TextIO) -> int:
    """Run the full check for parsed arguments and return the process exit code."""
    try:
        return check_repository(arguments, stream)
    except GitCommandError as error:
        print(f"{HOOK_NAME}: {error}", file=stream)
        return EXIT_GIT_ERROR


def check_repository(arguments: argparse.Namespace, stream: TextIO) -> int:
    """Load the scope and staged changes, then report violations; git errors propagate."""
    repo_root = find_repo_root(Path.cwd())
    scope_path = resolve_scope_path(repo_root, arguments.scope)
    try:
        scope = load_task_scope(scope_path)
    except ScopeFileMissingError as error:
        return handle_missing_scope(error, arguments.allow_missing_scope, stream)
    except ScopeFileError as error:
        print(f"{HOOK_NAME}: {error}", file=stream)
        return EXIT_SCOPE_INVALID
    staged_files = load_staged_files(repo_root, arguments.base)
    scope_file_path = repo_relative_path(repo_root, scope_path)
    violations = check_staged_files(staged_files, scope, scope_file_path)
    if not violations:
        return EXIT_OK
    report_violations(violations, scope, stream)
    return EXIT_SCOPE_VIOLATION


def main(argv: list[str] | None = None) -> int:
    """Parse command-line arguments, run the check, and return the exit code."""
    parser = build_argument_parser()
    arguments = parser.parse_args(argv)
    return run_check(arguments, sys.stderr)
