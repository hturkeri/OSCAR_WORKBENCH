@echo off
rem Swirler ornegi: projeyi kurar (yoksa) ve tum tasarim noktalarini calistirir
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (echo Once install_windows.bat calistirin. & pause & exit /b 1)
set "PATH=%~dp0.venv\Scripts;%PATH%"
if not exist "ornekler\swirler\swirler_ornek.wbpj" ".venv\Scripts\python.exe" run_workbench.py -B -R ornekler\swirler\olustur.py
".venv\Scripts\python.exe" run_workbench.py -B -R ornekler\swirler\calistir.py ornekler\swirler\swirler_ornek.wbpj
pause
