@echo off
rem Sahte motorlarla deneme (gercek araclar gerekmez)
cd /d "%~dp0"
set MTAGWB_FAKE_ENGINES=1
set "PATH=%~dp0.venv\Scripts;%PATH%"
start "" ".venv\Scripts\pythonw.exe" run_workbench.py %*
