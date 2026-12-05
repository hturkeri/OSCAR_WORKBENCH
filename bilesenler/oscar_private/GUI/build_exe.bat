@echo off
rem Builds a stand-alone dist\FoamStudio\FoamStudio.exe (no Python needed on target PCs).
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (echo Run install.bat first & pause & exit /b 1)
".venv\Scripts\python.exe" -m pip install "pyinstaller>=6.0"
if errorlevel 1 (pause & exit /b 1)
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean FoamStudio.spec
if errorlevel 1 (echo Build failed & pause & exit /b 1)
echo.
echo Built: dist\FoamStudio\FoamStudio.exe  (copy the whole dist\FoamStudio folder)
pause
