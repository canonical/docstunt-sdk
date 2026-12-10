#!/usr/bin/env bash
# GitHub Actions compatibility adapter. Workshop supplies OpenCode separately.
set -euo pipefail
: "${OPENROUTER_API_KEY:?OPENROUTER_API_KEY must be set}"
: "${SHARED_TEST_DIR:?SHARED_TEST_DIR must be set}"
echo '::group::Install opencode (snap)'
sudo snap install opencode --classic --channel=2/stable
opencode --version
echo '::endgroup::'
exec python3 "$SHARED_TEST_DIR/scripts/tutorial_test.py" actions-run
