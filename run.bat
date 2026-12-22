@echo off
rem SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
rem SPDX-License-Identifier: AGPL-3.0-or-later
setlocal EnableExtensions
set "ROOT=%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%ROOT%run.ps1" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
  echo.
  echo Veil has stopped. The message above explains why.
  pause
)
exit /b %RC%
