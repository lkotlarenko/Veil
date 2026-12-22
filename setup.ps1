# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Sets Veil up without starting it.
$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'run.ps1') --setup-only
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host 'Veil is ready. Start it with run.bat'
