@echo off
setlocal EnableExtensions
set "PATH=%~dp0..;%PATH%"
set "POLYMESHER=%~dp0mesher6.exe"
if exist "%~dp0..\polyMesher.exe" set "POLYMESHER=%~dp0..\polyMesher.exe"
"%POLYMESHER%" --version
if errorlevel 1 exit /b 2
if /i "%~1"=="--version" exit /b 0
set "VPY="
for %%P in ("%~dp0..\..\..\.venv\Scripts\python.exe" "%~dp0..\.venv\Scripts\python.exe" "%~dp0..\..\..\..\fluent_tet_method\work\PolyMesher_CPU_GPU\runtime\python.exe") do if not defined VPY if exist "%%~P" (
    "%%~P" -B -c "import numpy,importlib.util as u,sys;sys.exit(0 if u.find_spec('PySide6') or sys.version_info[:2]==(3,11) else 1)" >nul 2>&1
    if not errorlevel 1 set "VPY=%%~P"
)
if not defined VPY (
    echo Python ortami bulunamadi.
    exit /b 2
)
"%VPY%" -B -X utf8 "%~dp0launch.py" wb %*
exit /b %errorlevel%
