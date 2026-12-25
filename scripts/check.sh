#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

AGENT_MODE=0
SKIP_GODOT=0
WITH_EXPORT=0
REQUIRE_RUFF=0
REQUIRE_PYRIGHT=0

usage() {
  cat <<'EOF'
Usage: bash scripts/check.sh [options]

Options:
  --agent            Compact one-line-per-check output (shows tail only on failure).
  --skip-godot       Skip Godot headless checks and Godot unit/onboarding tests.
  --with-export      Include the unsigned macOS debug export smoke check.
  --require-ruff     Fail if ruff is not installed.
  --require-pyright  Fail if pyright is not installed.
  -h, --help         Show this help text.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --agent)
      AGENT_MODE=1
      ;;
    --skip-godot)
      SKIP_GODOT=1
      ;;
    --with-export)
      WITH_EXPORT=1
      ;;
    --require-ruff)
      REQUIRE_RUFF=1
      ;;
    --require-pyright)
      REQUIRE_PYRIGHT=1
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
  shift
done

PASSED=0
FAILED=0
SKIPPED=0
TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/code-village-check.XXXXXX")"
trap 'rm -rf "$TMP_DIR"' EXIT

elapsed_since() {
  local start_ns="$1"
  local end_ns
  end_ns="$(python3 -c 'import time; print(time.monotonic_ns())')"
  python3 -c "print(f'{($end_ns - $start_ns) / 1_000_000_000:.2f}s')"
}

run_step() {
  local name="$1"
  shift
  local log_file="$TMP_DIR/${name//[^a-zA-Z0-9_.-]/_}.log"
  local start_ns
  start_ns="$(python3 -c 'import time; print(time.monotonic_ns())')"

  if [[ "$AGENT_MODE" -eq 0 ]]; then
    echo "==> $name"
  fi

  if "$@" >"$log_file" 2>&1; then
    local dur
    dur="$(elapsed_since "$start_ns")"
    PASSED=$((PASSED + 1))
    if [[ "$AGENT_MODE" -eq 1 ]]; then
      echo "PASS $name ($dur)"
    else
      cat "$log_file"
      echo "PASS $name ($dur)"
    fi
  else
    local dur
    dur="$(elapsed_since "$start_ns")"
    FAILED=$((FAILED + 1))
    echo "FAIL $name ($dur)"
    tail -n 40 "$log_file"
  fi
}

skip_step() {
  local name="$1"
  local reason="$2"
  SKIPPED=$((SKIPPED + 1))
  echo "SKIP $name ($reason)"
}

fail_missing_tool() {
  local name="$1"
  local tool="$2"
  FAILED=$((FAILED + 1))
  echo "FAIL $name (missing required executable: $tool)"
}

if command -v ruff >/dev/null 2>&1; then
  run_step "ruff" ruff check tools tests
elif [[ "$REQUIRE_RUFF" -eq 1 ]]; then
  fail_missing_tool "ruff" "ruff"
else
  skip_step "ruff" "ruff not installed"
fi

if command -v pyright >/dev/null 2>&1; then
  run_step "pyright" pyright tools tests
elif [[ "$REQUIRE_PYRIGHT" -eq 1 ]]; then
  fail_missing_tool "pyright" "pyright"
else
  skip_step "pyright" "pyright not installed"
fi

run_step "shell_syntax" bash -n scripts/check.sh

DEV_DEBUG_ARGS=()
if [[ "$SKIP_GODOT" -eq 1 ]]; then
  DEV_DEBUG_ARGS+=(--skip-godot)
elif [[ "$WITH_EXPORT" -eq 0 ]]; then
  DEV_DEBUG_ARGS+=(--fast)
fi
if [[ "${#DEV_DEBUG_ARGS[@]}" -gt 0 ]]; then
  run_step "dev_debug" python3 tools/dev_debug.py "${DEV_DEBUG_ARGS[@]}"
else
  run_step "dev_debug" python3 tools/dev_debug.py
fi

run_step "test_dev_debug_tool" python3 -m unittest tests/test_dev_debug_tool.py

if [[ "$SKIP_GODOT" -eq 1 ]]; then
  skip_step "start_village_test" "--skip-godot"
elif command -v godot >/dev/null 2>&1; then
  START_SAVE="$TMP_DIR/start_village_save.json"
  START_INBOX="$TMP_DIR/start_village_inbox.jsonl"
  run_step "start_village_test" env \
    "CODE_VILLAGE_SAVE_PATH=$START_SAVE" \
    "CODE_VILLAGE_ACTIVITY_INBOX=$START_INBOX" \
    godot --headless --path . --script res://tests/run_start_village_test.gd
else
  fail_missing_tool "start_village_test" "godot"
fi

if [[ "$FAILED" -gt 0 ]]; then
  echo "FAIL: $PASSED passed, $FAILED failed, $SKIPPED skipped"
  exit 1
fi
echo "OK: $PASSED passed, $FAILED failed, $SKIPPED skipped"
