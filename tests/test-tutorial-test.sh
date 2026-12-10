#!/usr/bin/env bash
# Regression tests for the tutorial-test helper scripts. They use a stubbed
# `gh` command and do not call the AI model or create GitHub issues.
set -euo pipefail

TEST_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPORT_SCRIPT="${TEST_ROOT}/scripts/report-to-issue.sh"
TEST_COUNT=0

fail() {
  echo "not ok - $*" >&2
  exit 1
}

pass() {
  TEST_COUNT=$((TEST_COUNT + 1))
  echo "ok ${TEST_COUNT} - $*"
}

new_case() {
  CASE_DIR="$(mktemp -d)"
  mkdir -p "${CASE_DIR}/bin"
  export GITHUB_OUTPUT="${CASE_DIR}/output"
  export GITHUB_STEP_SUMMARY="${CASE_DIR}/summary.md"
  export GH_STUB_LOG="${CASE_DIR}/gh.log"
  : > "${GITHUB_OUTPUT}"
  : > "${GITHUB_STEP_SUMMARY}"
  : > "${GH_STUB_LOG}"
  cat > "${CASE_DIR}/bin/gh" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "${GH_STUB_LOG}"
  if [ "$1" = "issue" ] && [ "$2" = "create" ]; then
  while [ "$#" -gt 0 ]; do
    if [ "$1" = "--body-file" ]; then
      echo "--- issue body ---" >> "${GH_STUB_LOG}"
      cat "$2" >> "${GH_STUB_LOG}"
    fi
    shift
  done
  echo "https://github.com/example/repo/issues/123"
fi
STUB
  chmod +x "${CASE_DIR}/bin/gh"
  export PATH="${CASE_DIR}/bin:${PATH}"

  export RESULT="pass"
  export REPORT_FILE="${CASE_DIR}/report.md"
  export ENV_FILE="${CASE_DIR}/environment.txt"
  export TUTORIAL_PATH="docs/tutorials/example tutorial.md"
  export OPENCODE_MODEL="openrouter/test-model"
  export ISSUE_LABELS="tutorial-test,documentation"
  export GITHUB_REPOSITORY="example/repo"
  export GITHUB_RUN_ID="42"
  export GITHUB_SERVER_URL="https://github.com"
  printf '%s\n' '- Date: 2026-01-01 00:00 UTC' > "${ENV_FILE}"
}

run_report() {
  bash "${REPORT_SCRIPT}"
}

assert_contains() {
  local file="$1"
  local expected="$2"
  grep -qF -- "${expected}" "${file}" || fail "expected ${file} to contain: ${expected}"
}

assert_not_contains() {
  local file="$1"
  local unexpected="$2"
  if grep -qF -- "${unexpected}" "${file}"; then
    fail "expected ${file} not to contain: ${unexpected}"
  fi
}

# PASS without suggestions does not create an issue.
new_case
cat > "${REPORT_FILE}" <<'EOF'
## Result: PASS

## Steps performed
1. Run tutorial — ok.

## Findings
- No findings.

## Suggested changes
None.
EOF
run_report >/dev/null
assert_contains "${GITHUB_OUTPUT}" "RESULT=pass"
assert_not_contains "${GH_STUB_LOG}" "issue create"
pass "PASS without suggestions opens no issue"

# PASS with suggestions is promoted to WARN and creates a feedback issue.
new_case
cat > "${REPORT_FILE}" <<'EOF'
## Result: PASS

## Steps performed
1. Run tutorial — ok.

## Findings
- An output drifted.

## Suggested changes
- Refresh the captured output.
EOF
run_report >/dev/null
assert_contains "${GITHUB_OUTPUT}" "RESULT=warn"
assert_contains "${GITHUB_OUTPUT}" "ISSUE_URL=https://github.com/example/repo/issues/123"
assert_contains "${GH_STUB_LOG}" "issue create"
assert_contains "${GH_STUB_LOG}" "--title Tutorial test feedback: example tutorial"
assert_contains "${GH_STUB_LOG}" "--repo example/repo"
assert_contains "${GH_STUB_LOG}" "--label tutorial-test"
assert_contains "${GH_STUB_LOG}" "--label documentation"
assert_contains "${GH_STUB_LOG}" "**Failure category:** no_failure"
pass "PASS with suggestions is promoted to WARN and opens an issue"

# FAIL creates a failure issue.
new_case
cat > "${REPORT_FILE}" <<'EOF'
## Result: FAIL

## Steps performed
1. Run tutorial — failed.

## Findings
- The setup command exits 1.

## Suggested changes
- Update the setup command.
EOF
RESULT="fail" run_report >/dev/null
assert_contains "${GITHUB_OUTPUT}" "RESULT=fail"
assert_contains "${GH_STUB_LOG}" "--title Tutorial test failing: example tutorial"
assert_contains "${GH_STUB_LOG}" "**Failure category:** tutorial_failure"
pass "FAIL opens a failure issue"

# An empty report is rendered as a tester failure.
new_case
: > "${REPORT_FILE}"
RESULT="fail" run_report >/dev/null
assert_contains "${GITHUB_OUTPUT}" "RESULT=fail"
assert_contains "${GH_STUB_LOG}" "The report file was missing or empty before publication."
assert_contains "${GITHUB_STEP_SUMMARY}" "## Result: FAIL"
assert_contains "${GH_STUB_LOG}" "**Failure category:** invalid_report"
pass "empty reports become explicit tester failures"

echo "1..${TEST_COUNT}"
echo "All ${TEST_COUNT} tests passed."
