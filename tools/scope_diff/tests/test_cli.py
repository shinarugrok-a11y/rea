"""End-to-end tests that stage real changes in a throwaway git repository."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from scope_diff.cli import (
    EXIT_OK,
    EXIT_SCOPE_INVALID,
    EXIT_SCOPE_MISSING,
    EXIT_SCOPE_VIOLATION,
    SCOPE_FILE_ENV_VAR,
    main,
)

TOOL_DIRECTORY = Path(__file__).resolve().parent.parent
HOOK_LAUNCHER = TOOL_DIRECTORY / "scope_diff_hook.py"
SERVICE_PATH = "pkg/service.py"
SERVICE_SOURCE = '''"""Service module."""


def fetch(url: str) -> str:
    """Fetch a URL."""
    return url


def close() -> None:
    """Close everything."""
'''
IN_SCOPE_SOURCE = SERVICE_SOURCE.replace("return url", "return url.strip()")
OUT_OF_SCOPE_SOURCE = SERVICE_SOURCE.replace('"""Close everything."""', '"""Close nothing."""')
FETCH_ONLY_SCOPE = '[scope]\ntask = "Trim URLs"\nsymbols = ["pkg/service.py::fetch"]\n'
GIT_IDENTITY = ["-c", "user.name=Scope Diff Test", "-c", "user.email=scope-diff@example.invalid"]


def git(repo: Path, *arguments: str) -> None:
    """Run a git command in repo and fail the test if git fails."""
    command = ["git", *GIT_IDENTITY, *arguments]
    subprocess.run(command, cwd=repo, check=True, capture_output=True)


def write_text(repo: Path, relative_path: str, text: str) -> None:
    """Write text to a repository-relative path, creating parent directories."""
    target = repo / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create a git repository with one committed Python file and chdir into it."""
    git(tmp_path, "init", "--quiet")
    write_text(tmp_path, SERVICE_PATH, SERVICE_SOURCE)
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "--quiet", "-m", "initial")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(SCOPE_FILE_ENV_VAR, raising=False)
    return tmp_path


def stage(repo: Path, relative_path: str, text: str) -> None:
    """Write a file and stage it."""
    write_text(repo, relative_path, text)
    git(repo, "add", relative_path)


def test_missing_scope_file_fails_closed(repo: Path) -> None:
    """Without a scope file the hook refuses the commit by default."""
    stage(repo, SERVICE_PATH, IN_SCOPE_SOURCE)
    assert main([]) == EXIT_SCOPE_MISSING


def test_missing_scope_file_can_be_allowed(repo: Path) -> None:
    """--allow-missing-scope turns the missing-file case into a pass."""
    stage(repo, SERVICE_PATH, IN_SCOPE_SOURCE)
    assert main(["--allow-missing-scope"]) == EXIT_OK


def test_in_scope_change_passes(repo: Path) -> None:
    """A change limited to the granted function passes."""
    write_text(repo, ".scope.toml", FETCH_ONLY_SCOPE)
    stage(repo, SERVICE_PATH, IN_SCOPE_SOURCE)
    assert main([]) == EXIT_OK


def test_out_of_scope_change_fails_and_names_the_symbol(
    repo: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Editing a function outside the scope fails and prints its name."""
    write_text(repo, ".scope.toml", FETCH_ONLY_SCOPE)
    stage(repo, SERVICE_PATH, OUT_OF_SCOPE_SOURCE)
    assert main([]) == EXIT_SCOPE_VIOLATION
    assert "pkg/service.py::close: symbol body changed" in capsys.readouterr().err


def test_new_file_outside_scope_fails(repo: Path) -> None:
    """A new file that the scope does not cover fails the commit."""
    write_text(repo, ".scope.toml", FETCH_ONLY_SCOPE)
    stage(repo, "pkg/extra.py", "VALUE = 1\n")
    assert main([]) == EXIT_SCOPE_VIOLATION


def test_staging_the_scope_file_fails(repo: Path) -> None:
    """Committing the scope file is refused so the agent cannot widen its scope."""
    stage(repo, ".scope.toml", FETCH_ONLY_SCOPE)
    assert main([]) == EXIT_SCOPE_VIOLATION


def test_invalid_scope_file_is_reported(repo: Path) -> None:
    """A malformed scope file gives the invalid-scope exit code."""
    write_text(repo, ".scope.toml", "[scope\n")
    stage(repo, SERVICE_PATH, IN_SCOPE_SOURCE)
    assert main([]) == EXIT_SCOPE_INVALID


def test_scope_path_from_environment(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The scope file can be supplied through the environment variable."""
    outside_scope = repo.parent / "task-scope.toml"
    outside_scope.write_text(FETCH_ONLY_SCOPE, encoding="utf-8")
    monkeypatch.setenv(SCOPE_FILE_ENV_VAR, str(outside_scope))
    stage(repo, SERVICE_PATH, IN_SCOPE_SOURCE)
    assert main([]) == EXIT_OK


def test_first_commit_without_head(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Before the first commit the index is compared against git's empty tree."""
    git(tmp_path, "init", "--quiet")
    monkeypatch.chdir(tmp_path)
    write_text(tmp_path, ".scope.toml", '[scope]\nfiles = ["pkg/*"]\n')
    stage(tmp_path, SERVICE_PATH, SERVICE_SOURCE)
    assert main([]) == EXIT_OK
    stage(tmp_path, "README.md", "hello\n")
    assert main([]) == EXIT_SCOPE_VIOLATION


def test_launcher_runs_as_a_git_hook(repo: Path) -> None:
    """The checked-in launcher script runs the check from any working directory."""
    write_text(repo, ".scope.toml", FETCH_ONLY_SCOPE)
    stage(repo, SERVICE_PATH, OUT_OF_SCOPE_SOURCE)
    completed = subprocess.run(
        [sys.executable, str(HOOK_LAUNCHER)],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == EXIT_SCOPE_VIOLATION
    assert "close" in completed.stderr
