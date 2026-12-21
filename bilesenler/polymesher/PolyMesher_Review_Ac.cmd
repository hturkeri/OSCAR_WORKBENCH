@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "POLYMESHER=%~dp0polyMesher_review_20261214.exe"
set "PATH=%~dp0;%PATH%"
if not exist "%POLYMESHER%" exit /b 2
"%POLYMESHER%" --version
if errorlevel 1 exit /b 2
if /i "%~1"=="--version" exit /b 0
set "VPY=%~dp0..\..\.venv\Scripts\python.exe"
if not exist "%VPY%" set "VPY=%~dp0.venv\Scripts\python.exe"
if not exist "%VPY%" (
 echo Python ortami bulunamadi.
 pause
 exit /b 2
)
"%VPY%" -B "%~dp0polymesher_gui.py" %*
if errorlevel 1 pause

