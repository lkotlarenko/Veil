#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
set -euo pipefail
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
cd "$ROOT"
command -v python3 >/dev/null || { echo "Python 3 is required." >&2; exit 1; }
python3 - <<'PY'
import sys
if sys.version_info < (3, 11):
    raise SystemExit("Veil Media requires Python 3.11 or newer.")
print(f"Python {sys.version_info.major}.{sys.version_info.minor} detected.")
print("No third-party packages are required.")
print("Installation complete. Use ./run.sh or ./run.sh --debug")
PY
