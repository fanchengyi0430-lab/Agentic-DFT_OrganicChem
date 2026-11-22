@echo off
setlocal
rem Unverified bootstrap entry point. No downloads or environment changes.
set "native_arch=%PROCESSOR_ARCHITECTURE%"
if defined PROCESSOR_ARCHITEW6432 set "native_arch=%PROCESSOR_ARCHITEW6432%"
if /I not "%native_arch%"=="AMD64" (
  echo Unsupported Windows architecture for the planned bootstrap. 1>&2
  exit /b 1
)
echo Bootstrap not implemented ^(spec section 14^). Required verified lock: windows-x64.lock. 1>&2
echo See bootstrap\LOCKS-TODO.md. 1>&2
exit /b 1
