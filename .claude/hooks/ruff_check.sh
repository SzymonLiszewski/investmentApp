#!/usr/bin/env bash
# Claude Code hook (Stop, SubagentStop): when an agent finishes, check backend/ with ruff.
#
# Exit codes: 0 - clean or nothing to check; 2 - the report on stderr goes back to the agent,
# which keeps working; 1 - does not block, stderr is shown to the user only.
# It never changes files. The rules are those of CI, from backend/pyproject.toml.

input=$(cat)
has() { grep -qE "\"$1\"[[:space:]]*:[[:space:]]*$2" <<<"$input"; }

# Read-only agents cannot fix anything.
has agent_type '"(Explore|Plan)"' && exit 0

cd "${CLAUDE_PROJECT_DIR:-$(dirname "$0")/../..}" || exit 0

# Skip when no backend Python file differs from main (committed or not) and none is new.
base=$(git merge-base HEAD origin/main 2>/dev/null || echo HEAD)
if git diff --quiet "$base" -- 'backend/*.py' &&
    [ -z "$(git ls-files --others --exclude-standard -- 'backend/*.py')" ]; then
    exit 0
fi

# uvx runs ruff outside the project, so backend/.venv is left alone.
version=$(sed -nE 's/.*"ruff==([0-9.]+)".*/\1/p' backend/pyproject.toml | head -n 1)
ruff=(uvx "ruff@${version:-latest}")
if ! error=$("${ruff[@]}" --version 2>&1); then
    echo "ruff hook skipped, could not run uvx: $error" >&2
    exit 1
fi

cd backend || exit 0
lint=$("${ruff[@]}" check --quiet --output-format=concise . 2>&1)
lint_status=$?
format=$("${ruff[@]}" format --check --output-format=concise . 2>&1)
format_status=$?
[ $lint_status -eq 0 ] && [ $format_status -eq 0 ] && exit 0

{
    echo "ruff found problems in backend/ (CI will reject them):"
    [ $lint_status -ne 0 ] && head -n 50 <<<"$lint"
    [ $format_status -ne 0 ] && head -n 50 <<<"$format"
} >&2

# The agent was already sent back once: let it finish, and tell the user.
has stop_hook_active true && exit 1

cat >&2 <<MSG

Fix the problems in the files you changed, from backend/:
  ${ruff[*]} check --fix .
  ${ruff[*]} format .
Fix the code rather than adding "# noqa". If a problem is in a file you did not change, leave it and mention it in your answer.
MSG
exit 2
