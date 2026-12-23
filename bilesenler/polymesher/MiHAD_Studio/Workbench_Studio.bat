@echo off
setlocal
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
cd /d "%~dp0"
set "PYTHONDONTWRITEBYTECODE=1"
set "PATH=%~dp0..\..\..\.venv\Scripts;%PATH%"
set "PY=%~dp0..\..\..\.venv\Scripts"
"%PY%\python.exe" -B -c "import sys;sys.exit(sys.version_info[:2] != (3,11))" >nul 2>&1
if not errorlevel 1 goto run
set "PY=%~dp0..\..\..\_gecici\tam_kurulum\python"
if exist "%PY%\pythonw.exe" goto run
set "PY=%USERPROFILE%\AppData\Local\Programs\CFDCADPrep-0.5\runtime"
if exist "%PY%\pythonw.exe" goto run
echo Python 3.11 / Workbench .venv bulunamadi.
pause
exit /b 1
:run
if "%QT_QPA_PLATFORM%"=="offscreen" goto test
start "" "%PY%\pythonw.exe" -B "%~dp0start.py" %*
exit /b 0
:test
"%PY%\python.exe" -B "%~dp0start.py" %*
exit /b %errorlevel%


