@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not exist ".venv\Scripts\python.exe" goto missing
".venv\Scripts\python.exe" generator_entry.py %*
if errorlevel 1 pause
exit /b
:missing
echo Proje Python ortami bulunamadi: .venv\Scripts\python.exe
echo Bu BAT dosyasini .venv klasorunu iceren FGM proje klasorunden calistirin.
pause
exit /b 1
