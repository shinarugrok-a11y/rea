"""Readability checks ruff cannot express: nested ternaries, multi-loop loops, bare numbers.

Run it as ``python -m scope_diff.readability_check PATH [PATH ...]``. It exits non-zero and
lists each finding when any file breaks one of these rules.
"""

from __future__ import annotations

import ast
import sys
from dataclasses import dataclass
from pathlib import Path

ALLOWED_BARE_NUMBERS = frozenset({0, 1})
MAX_COMPREHENSION_LOOPS = 1
EXIT_CLEAN = 0
EXIT_FINDINGS = 1
PYTHON_GLOB = "*.py"
COMPREHENSION_TYPES = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
NESTED_TERNARY_MESSAGE = "nested conditional expression; use an if/else statement"
COMPREHENSION_MESSAGE = "comprehension with more than one 'for'; use an explicit loop"
MAGIC_NUMBER_MESSAGE = "bare number {value!r}; give it a named UPPER_CASE constant"


@dataclass(frozen=True)
class ReadabilityFinding:
    """One place in a file that breaks a readability rule."""

    file_path: str
    line_number: int
    message: str

    def describe(self) -> str:
        """Return the finding in the usual 'path:line: message' form."""
        return f"{self.file_path}:{self.line_number}: {self.message}"


def contains_conditional_expression(node: ast.AST) -> bool:
    """Return True when node is, or contains, a conditional (ternary) expression."""
    return any(isinstance(inner_node, ast.IfExp) for inner_node in ast.walk(node))


def find_nested_ternaries(file_path: str, tree: ast.AST) -> list[ReadabilityFinding]:
    """Report every conditional expression that has another one inside it."""
    findings = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.IfExp):
            continue
        for part in (node.test, node.body, node.orelse):
            if contains_conditional_expression(part):
                findings.append(ReadabilityFinding(file_path, node.lineno, NESTED_TERNARY_MESSAGE))
                break
    return findings


def find_multi_loop_comprehensions(file_path: str, tree: ast.AST) -> list[ReadabilityFinding]:
    """Report comprehensions that pack more than one loop into a single expression."""
    findings = []
    for node in ast.walk(tree):
        if not isinstance(node, COMPREHENSION_TYPES):
            continue
        if len(node.generators) > MAX_COMPREHENSION_LOOPS:
            findings.append(ReadabilityFinding(file_path, node.lineno, COMPREHENSION_MESSAGE))
    return findings


def is_constant_definition(statement: ast.stmt) -> bool:
    """Return True for an assignment whose every target is an UPPER_CASE name."""
    targets: list[ast.expr] = []
    if isinstance(statement, ast.Assign):
        targets = statement.targets
    elif isinstance(statement, ast.AnnAssign):
        targets = [statement.target]
    if not targets:
        return False
    for target in targets:
        if not isinstance(target, ast.Name) or target.id != target.id.upper():
            return False
    return True


def collect_constant_value_nodes(statements: list[ast.stmt], exempt_ids: set[int]) -> None:
    """Remember every node inside module- or class-level UPPER_CASE constant definitions."""
    for statement in statements:
        if isinstance(statement, ast.ClassDef):
            collect_constant_value_nodes(statement.body, exempt_ids)
            continue
        if not is_constant_definition(statement):
            continue
        for inner_node in ast.walk(statement):
            exempt_ids.add(id(inner_node))


def is_bare_number(node: ast.AST) -> bool:
    """Return True for an int or float literal (booleans do not count)."""
    if not isinstance(node, ast.Constant):
        return False
    if isinstance(node.value, bool):
        return False
    return isinstance(node.value, int | float)


def find_magic_numbers(file_path: str, tree: ast.Module) -> list[ReadabilityFinding]:
    """Report numeric literals other than 0 and 1 that are not named constants."""
    exempt_ids: set[int] = set()
    collect_constant_value_nodes(tree.body, exempt_ids)
    findings = []
    for node in ast.walk(tree):
        if not is_bare_number(node) or id(node) in exempt_ids:
            continue
        if node.value in ALLOWED_BARE_NUMBERS:
            continue
        message = MAGIC_NUMBER_MESSAGE.format(value=node.value)
        findings.append(ReadabilityFinding(file_path, node.lineno, message))
    return findings


def finding_line_number(finding: ReadabilityFinding) -> int:
    """Return the line number used to sort findings top to bottom."""
    return finding.line_number


def check_source(file_path: str, source: str) -> list[ReadabilityFinding]:
    """Run every readability rule over one file's source and return the findings."""
    tree = ast.parse(source, filename=file_path)
    findings = find_nested_ternaries(file_path, tree)
    findings.extend(find_multi_loop_comprehensions(file_path, tree))
    findings.extend(find_magic_numbers(file_path, tree))
    return sorted(findings, key=finding_line_number)


def collect_python_files(raw_paths: list[str]) -> list[Path]:
    """Expand files and directories on the command line into a sorted list of .py files."""
    python_files: list[Path] = []
    for raw_path in raw_paths:
        path = Path(raw_path)
        if path.is_dir():
            python_files.extend(path.rglob(PYTHON_GLOB))
        else:
            python_files.append(path)
    return sorted(python_files)


def main(argv: list[str] | None = None) -> int:
    """Check every given path and return EXIT_FINDINGS when any rule is broken."""
    raw_paths = argv
    if raw_paths is None:
        raw_paths = sys.argv[1:]
    all_findings: list[ReadabilityFinding] = []
    for python_file in collect_python_files(raw_paths):
        source = python_file.read_text(encoding="utf-8")
        all_findings.extend(check_source(str(python_file), source))
    for finding in all_findings:
        print(finding.describe(), file=sys.stderr)
    if all_findings:
        return EXIT_FINDINGS
    return EXIT_CLEAN


if __name__ == "__main__":
    sys.exit(main())
