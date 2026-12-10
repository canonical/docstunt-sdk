#!/usr/bin/env bash
# Actions-specific summary and output adapter around shared ticket commands.
set -euo pipefail
exec python3 "$(dirname "$(readlink -f "$0")")/tutorial_test.py" actions-publish
