@echo off
setlocal
cd /d "%~dp0FoamStudio"
set "OSCAR_PYTHON=%~dp0FoamStudio\.venv\Scripts\pythonw.exe"
if not exist "%OSCAR_PYTHON%" set "OSCAR_PYTHON=%~dp0..\FoamStudio\.venv\Scripts\pythonw.exe"
if not exist "%OSCAR_PYTHON%" (
    echo Python environment missing. Run FoamStudio\install.bat first.
    pause
    exit /b 1
)
start "" "%OSCAR_PYTHON%" run_foamstudio.py
