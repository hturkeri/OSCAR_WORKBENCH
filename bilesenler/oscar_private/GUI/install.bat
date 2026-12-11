@echo off
rem Creates .venv and installs the Python packages FoamStudio needs.
rem Behind a proxy:  set HTTPS_PROXY=http://proxy:port  before running this file.
rem Offline:  put the wheels made by download_wheels.bat into the "wheels" folder.
setlocal EnableExtensions
cd /d "%~dp0"
set "PY="
where py >nul 2>&1 && set "PY=py -3"
if not defined PY (where python >nul 2>&1 && set "PY=python")
if not defined PY (
    echo Python 3.10 - 3.13 [64-bit] was not found. Install it from python.org and retry.
    pause
    exit /b 1
)
%PY% -c "import sys,struct; sys.exit(0 if sys.version_info>=(3,10) and struct.calcsize('P')==8 else 1)"
if errorlevel 1 (
    echo Python 3.10 or newer, 64-bit, is required.
    pause
    exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment .venv ...
    %PY% -m venv .venv
    if errorlevel 1 (echo venv creation failed & pause & exit /b 1)
)
set "VPY=.venv\Scripts\python.exe"
if exist "wheels\*.whl" (
    echo Installing from the local wheels folder ...
    "%VPY%" -m pip install --no-index --find-links wheels -r requirements.txt
) else (
    "%VPY%" -m pip install --upgrade pip
    "%VPY%" -m pip install -r requirements.txt
)
if errorlevel 1 (
    echo.
    echo Package installation failed. Check the internet / proxy settings or use download_wheels.bat on a connected PC.
    pause
    exit /b 1
)
"%VPY%" -c "import PySide6, vtk, pyvista, pyvistaqt, pyqtgraph; print('OK: all packages import')"
"%VPY%" -c "import cantera, scipy; print('OK: cantera', cantera.__version__, '(FGM table generation)')"
echo.
echo Installation complete. Start FoamStudio with FoamStudio.bat
pause
exit /b 0
