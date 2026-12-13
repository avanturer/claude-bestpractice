@echo off
rem Windows shim for %~n0, the same as each of bin/*.cmd: hooks.json's commandWindows starts it
rem through PowerShell, and python.org installs py.exe and python.exe but no python3.exe.
rem Branched on the exit code of `where`, never chained with && and ||: a gate that refused by
rem exiting 2 would be run a second time through `python`, its stdin already read.
setlocal
where /q py
if %ERRORLEVEL% EQU 0 (
  py -3 "%~dp0%~n0" %*
) else (
  python "%~dp0%~n0" %*
)
exit /b %ERRORLEVEL%
