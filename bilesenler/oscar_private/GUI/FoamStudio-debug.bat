@echo off
rem Starts FoamStudio with a console window that shows Python errors.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run install.bat first.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" run_foamstudio.py %*
echo.
echo FoamStudio exited with code %ERRORLEVEL%
pause
