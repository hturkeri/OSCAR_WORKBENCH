@echo off
rem FoamStudio - Fluent-style GUI for OpenFOAM
setlocal
cd /d "%~dp0"
if exist "dist\FoamStudio\FoamStudio.exe" (
    start "" "dist\FoamStudio\FoamStudio.exe" %*
    exit /b 0
)
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" run_foamstudio.py %*
    exit /b 0
)
echo FoamStudio is not installed yet. Run install.bat first.
echo (FoamStudio henuz kurulmamis. Once install.bat dosyasini calistirin.)
pause
exit /b 1
