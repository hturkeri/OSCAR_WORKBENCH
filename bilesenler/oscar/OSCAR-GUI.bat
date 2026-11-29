@echo off
setlocal
set "FOAMSTUDIO_FOAM_ROOT=%~dp0openfoam"
cd /d "%~dp0"
if exist "build\oscar-setup-env\Scripts\pythonw.exe" (
 start "" "build\oscar-setup-env\Scripts\pythonw.exe" "GUI\run_foamstudio.py"
) else (
 py -3.12 "GUI\run_foamstudio.py"
)
