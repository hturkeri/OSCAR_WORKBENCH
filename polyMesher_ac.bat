@echo off
rem polyMesher arayuzunu (polymesher_gui.py) Workbench .venv ortamiyla acar.
setlocal EnableExtensions
chcp 65001 >nul
title polyMesher
cd /d "%~dp0"
set "APPDIR=%CD%\bilesenler\polymesher"
set "VPY=%CD%\.venv\Scripts\python.exe"
set "POLYMESHER=%APPDIR%\polyMesher.exe"
set "PATH=%APPDIR%;%PATH%"
if not exist "%VPY%" ( echo .venv bulunamadi: %VPY% & pause & exit /b 1 )
echo polyMesher arayuzu aciliyor...
"%VPY%" "%APPDIR%\polymesher_gui.py" %* 2> "%CD%\calisma_mcp\_deneme\polymesher_gui_hata.log"
echo Arayuz kapandi ^(cikis kodu %ERRORLEVEL%^).
