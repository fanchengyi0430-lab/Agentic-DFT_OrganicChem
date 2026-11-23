@echo off
setlocal DisableDelayedExpansion
set "native_arch=%PROCESSOR_ARCHITECTURE%"
if defined PROCESSOR_ARCHITEW6432 set "native_arch=%PROCESSOR_ARCHITEW6432%"
if /I not "%native_arch%"=="AMD64" (
  echo This installer requires Windows x64. 1>&2
  exit /b 1
)
set "AGENTDFT_SETUP_ROOT=%~dp0."
set "AGENTDFT_SETUP_FROM="
set "AGENTDFT_SETUP_DRY="
:options
if "%~1"=="" goto install
if /I "%~1"=="--dry-run" (
  set "AGENTDFT_SETUP_DRY=1"
  shift /1
  goto options
)
if /I "%~1"=="--from" (
  if "%~2"=="" goto usage
  if "%~2"=="--dry-run" goto usage
  set "AGENTDFT_SETUP_FROM=%~f2"
  shift /1
  shift /1
  goto options
)
:usage
echo Usage: install.cmd [--from DIR] [--dry-run] 1>&2
exit /b 1
:install
rem Windows PowerShell creates AppData\Roaming at startup in a redirected profile.
set "AGENTDFT_SETUP_PROFILE=%USERPROFILE%"
if not exist "%USERPROFILE%\AppData\Roaming\." set "USERPROFILE="
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -Command - < "%~dp0bootstrap\install-windows.ps1"
exit /b %errorlevel%
