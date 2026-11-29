@echo off
rem Boru ornegi: tum tasarim noktalarini calistirir (persistCAD -> polyMesher -> OSCAR)
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (echo Once install_windows.bat calistirin. & pause & exit /b 1)
set "PATH=%~dp0.venv\Scripts;%PATH%"
if not exist "ornekler\boru\boru_ornek.wbpj" ".venv\Scripts\python.exe" run_workbench.py -B -R ornekler\boru\olustur.py
".venv\Scripts\python.exe" run_workbench.py -B -R ornekler\boru\calistir.py ornekler\boru\boru_ornek.wbpj
pause
