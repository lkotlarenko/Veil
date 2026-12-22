# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Checks that Veil can run on this computer. Nothing is installed or downloaded.
$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'run.ps1') --help | Out-Null
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host 'Veil is ready. Start it with run.bat'
