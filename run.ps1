# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Starts Veil on this computer only (http://127.0.0.1) and opens it in the browser.
# Every argument is passed to app.py, for example: .\run.bat --port 9000 --no-open
$ErrorActionPreference = 'Stop'
$App = Join-Path $PSScriptRoot 'app.py'

$python = $null
foreach ($candidate in @(@('py', '-3'), @('python'), @('python3'))) {
    $command = $candidate[0]
    $prefix = @($candidate | Select-Object -Skip 1)
    if (-not (Get-Command $command -ErrorAction SilentlyContinue)) { continue }
    # The Microsoft Store placeholder exits with an error, so test before choosing.
    $ErrorActionPreference = 'Continue'
    & $command @prefix -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>$null
    $ErrorActionPreference = 'Stop'
    if ($LASTEXITCODE -eq 0) { $python = $command; break }
}
if ($null -eq $python) {
    Write-Host 'Python 3.11 or newer is required: https://www.python.org/downloads/windows/' -ForegroundColor Red
    exit 1
}

& $python @prefix $App --open @args
exit $LASTEXITCODE
