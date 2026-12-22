@echo off
rem SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
rem SPDX-License-Identifier: AGPL-3.0-or-later
setlocal EnableExtensions
set "ROOT=%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%ROOT%setup.ps1"
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
  echo.
  echo Veil Media setup failed with exit code %RC%.
  pause
)
exit /b %RC%
