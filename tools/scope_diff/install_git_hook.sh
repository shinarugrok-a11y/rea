#!/usr/bin/env bash
# Install the scope-diff check as a plain git pre-commit hook (no pre-commit framework needed).
set -euo pipefail

readonly HOOK_MARKER="# scope-diff-hook"
readonly HOOK_SCRIPT_RELATIVE="tools/scope_diff/scope_diff_hook.py"

# Print the hook body that git will run before every commit.
print_hook_body() {
  echo "#!/usr/bin/env bash"
  echo "$HOOK_MARKER"
  echo 'exec python3 "$(git rev-parse --show-toplevel)/'"$HOOK_SCRIPT_RELATIVE"'" "$@"'
}

# Write the hook unless another, unrelated pre-commit hook is already there.
main() {
  local hooks_dir
  local hook_path
  hooks_dir="$(git rev-parse --git-path hooks)"
  hook_path="$hooks_dir/pre-commit"
  if [ -n "$(git config --get core.hooksPath || true)" ]; then
    echo "core.hooksPath is set (husky or similar manages hooks here)." >&2
    echo "Add this line to that manager's pre-commit script instead:" >&2
    echo "  python3 $HOOK_SCRIPT_RELATIVE" >&2
    exit 1
  fi
  if [ -f "$hook_path" ] && ! grep -q "$HOOK_MARKER" "$hook_path"; then
    echo "A different pre-commit hook already exists at $hook_path; not overwriting it." >&2
    echo "Add this line to it instead:  python3 $HOOK_SCRIPT_RELATIVE" >&2
    exit 1
  fi
  mkdir -p "$hooks_dir"
  print_hook_body > "$hook_path"
  chmod +x "$hook_path"
  echo "Installed scope-diff pre-commit hook at $hook_path"
}

main "$@"
