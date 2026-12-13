# scope-diff: zero-LLM pre-commit scope check

`scope-diff` is a pre-commit hook that compares what an agent actually staged against
the task scope it was given, and refuses the commit when anything falls outside it. It
catches silent out-of-scope edits: a "small fix" that also rewrites a neighbouring
function, deletes a helper, changes a signature, or touches module-level code.

It uses no network and no language model. Python files are parsed with the standard
`ast` module, and git is the only other dependency.

> REA itself is a TypeScript/Node project. This tool is a self-contained Python 3.11+
> utility under `tools/scope_diff/` because Python's built-in `ast` gives deterministic
> parsing with zero dependencies. Python files get symbol-level checks. Every other file
> type gets file-level checks.

## How it works

1. It reads the staged file list with `git diff --cached --name-status --no-renames`
   against `HEAD`, or against git's empty tree before the first commit.
2. A file matched by a whole-file pattern in the scope is allowed.
3. For each other Python file, it loads the `HEAD` version and the index version and
   splits both into **symbols**: every function, async function, and class, named by
   its dotted path (`Client.close`), plus a `<module>` pseudo-symbol for imports,
   constants, and top-level statements.
4. Each symbol is fingerprinted with `ast.dump` (no line numbers), and nested symbols
   are left out of their parent's fingerprint. So formatting and comment edits never
   count, and editing one method does not also flag its class.
5. Each differing symbol is classified as **added**, **deleted**, **signature changed**
   (parameters, return annotation, decorators, bases), **body changed**, or
   **module-level code changed**. Any such change that the scope does not grant is a
   violation.
6. Non-Python files, and added or deleted Python files with no symbol grants, get one
   file-level verdict.
7. If the scope file itself is staged, that is also a violation, so an agent cannot
   widen its own scope in the same commit.

The hook lists every violation and exits with one of these codes:

| Code | Constant | Meaning |
| ---: | --- | --- |
| 0 | `EXIT_OK` | Everything staged is in scope, or nothing is staged |
| 1 | `EXIT_SCOPE_VIOLATION` | One or more out-of-scope changes |
| 2 | `EXIT_USAGE_ERROR` | Bad command-line arguments (argparse) |
| 3 | `EXIT_SCOPE_MISSING` | No scope file. The hook fails closed unless `--allow-missing-scope` is set |
| 4 | `EXIT_SCOPE_INVALID` | The scope file is not valid TOML or does not match the format |
| 5 | `EXIT_GIT_ERROR` | A git command failed |

## The task-scope file

Write a TOML file before the agent starts. By default the hook reads `.scope.toml` at
the repository root. You can point it elsewhere with `--scope PATH` or the
`SCOPE_DIFF_FILE` environment variable. Keeping the file outside the repository is the
safest choice. Do not commit it.

```toml
[scope]
task = "Retry the Hopper bridge handshake once before giving up"

# Whole files (fnmatch globs, repository-relative) that may change freely.
# Note: "*" also matches "/".
files = ["bridge/test_hopper_bridge.py"]

# Individual symbols, written as "path.py::Qualified.name".
# Granting a class grants its methods. Granting a method does not grant its siblings.
symbols = ["bridge/hopper_bridge.py::connect_with_retry"]

# Files whose module-level code (imports, constants, top-level statements) may change.
module_level = ["bridge/hopper_bridge.py"]
```

Example output:

```text
scope-diff: 1 change(s) fall outside the task scope.
scope-diff: task: demo
  - bridge/hopper_bridge.py::_resolve_bridge_max_request_bytes: symbol body changed
scope-diff: unstage or revert these changes, or widen the scope file on purpose.
```

## Installing

- **pre-commit framework:** this repository publishes the hook in
  `.pre-commit-hooks.yaml` (id `scope-diff`). See
  [`examples/pre-commit-config.yaml`](examples/pre-commit-config.yaml) for a local entry
  and a remote entry.
- **Plain git hook:** run `tools/scope_diff/install_git_hook.sh`. It writes
  `.git/hooks/pre-commit` and refuses to overwrite a different hook. If
  `core.hooksPath` is set, which is the case for REA's husky setup, it prints the line
  to add to that hook manager instead:
  `python3 tools/scope_diff/scope_diff_hook.py`.
- **Manual run:** `python3 tools/scope_diff/scope_diff_hook.py [--scope PATH] [--base REF]`.

## Readability rules and how they are enforced

Every function in this tool follows the same rules: a one-line purpose docstring, full
type hints, consistent snake_case naming, no clever one-liners, no magic numbers, and no
nested ternaries.

| Rule | Enforced by |
| --- | --- |
| One-line purpose docstring on every module, class, function, and method | ruff `D100`-`D107`, `D200`, `D400` (`ruff.toml`) |
| Full type hints | ruff `ANN` |
| Consistent naming | ruff `N` |
| No magic numbers | ruff `PLR2004` (comparisons) plus `readability_check.py` (every bare number other than 0 and 1 outside an UPPER_CASE constant) |
| No nested ternaries | `readability_check.py` (ruff has no rule for this). `SIM108` is disabled so ruff never suggests ternaries |
| No clever one-liners | ruff `E701`/`E702`/`E731`, `C4`, and `readability_check.py` (no comprehension with more than one `for`) |
| Small, readable functions | ruff `C901` (max complexity 8) and `PLR0911`-`PLR0915` |

`tests/test_readability.py` runs `readability_check.py` over this directory, so the
custom rules are enforced by the test suite.

## Development

```bash
cd tools/scope_diff
python3 -m venv .venv && .venv/bin/pip install ruff pytest
.venv/bin/pytest -q
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/python -m scope_diff.readability_check .
```

## Known limits

- Only Python gets symbol-level diffs. Other languages are checked file by file.
- A definition nested inside an `if`, `try`, or `with` block counts as part of its
  enclosing scope (`<module>` or the parent symbol). This errs toward reporting a change.
- Reordering methods is not reported, because a parent's fingerprint leaves out its
  nested symbols.
- Renames are reported as a delete plus an add.
- This is a guardrail for agent sessions. An agent that can run
  `git commit --no-verify` can skip it, so CI or a server-side check should run the same
  command too.
