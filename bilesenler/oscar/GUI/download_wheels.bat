@echo off
rem Run on a PC WITH internet access (same Python version as the target PC).
rem Copies all wheels to .\wheels so install.bat can install offline.
setlocal
cd /d "%~dp0"
set "PY=py -3"
where py >nul 2>&1 || set "PY=python"
%PY% -m pip download -r requirements.txt -d wheels --only-binary=:all:
if errorlevel 1 (echo Download failed & pause & exit /b 1)
echo Wheels saved in %~dp0wheels
pause
