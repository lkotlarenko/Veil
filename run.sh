#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
set -euo pipefail
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
cd "$ROOT"
command -v python3 >/dev/null || { echo "Veil needs Python 3.11 or newer." >&2; exit 1; }
exec python3 "$ROOT/bootstrap.py" "$@"
