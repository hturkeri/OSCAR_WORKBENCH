@echo off
rem MTAG Workbench baslatici. Kullanim: run_windows.bat [proje.wbpj]
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo .venv eksik ya da yarim: once install_windows.bat calistirin ^(Workbench kapaliyken^).
  pause & exit /b 1
)
rem .venv PATH basinda: Seceneklerde cozucu Python bos ise FoamStudio bu ortamla acilir
set "PATH=%~dp0.venv\Scripts;%PATH%"
start "" ".venv\Scripts\pythonw.exe" run_workbench.py %*
