#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Runs the same checks as CI, skipping developer tools that are not installed.
set -euo pipefail
cd "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
python3 -c 'import sys; sys.exit("Python 3.11 or newer is required.") if sys.version_info < (3, 11) else print("Python", sys.version.split()[0])'
./run.sh --help >/dev/null && echo "App loads."

run_if_available() {
  local label="$1" probe="$2"; shift 2
  if eval "$probe" >/dev/null 2>&1; then echo "== $label"; "$@"; else echo "-- $label skipped (not installed)"; fi
}
run_if_available "JavaScript syntax" "command -v node" bash -c "for f in src/veil/web/static/*.js; do node --input-type=module --check < \"\$f\" || exit 1; done"
run_if_available "Ruff" "python3 -m ruff --version" python3 -m ruff check .
run_if_available "mypy" "python3 -m mypy --version" python3 -m mypy
run_if_available "Tests" "python3 -m pytest --version" python3 -m pytest -q
echo "Doctor finished."
