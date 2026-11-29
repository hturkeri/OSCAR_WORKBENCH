@echo off
rem ===========================================================================
rem  polyMesher - Fluent-Meshing tarzi polyhedral mesh uretici
rem
rem  Cift tikla calistir. Ilk calistirmada bu klasorde ".venv" adinda bir Python
rem  ortami kurulur (PyQt5 + VTK + numpy, ~250 MB, birkac dakika). Sonraki
rem  calistirmalar dogrudan acilir.
rem
rem  - Bir .step / .stp dosyasini run.bat uzerine surukleyip birakirsan o
rem    geometri ile acilir; bir proje .json'u birakirsan proje acilir.
rem  - Kurumsal proxy arkasindaysan once:  set HTTPS_PROXY=http://proxy:port
rem  - Internetsiz kurulum: wheel dosyalarini "wheels" klasorune koy, run.bat
rem    oradan kurar.
rem  - Ortami sifirlamak icin ".venv" klasorunu sil.
rem ===========================================================================
setlocal EnableExtensions
chcp 65001 >nul
title polyMesher
cd /d "%~dp0"

set "APPDIR=%~dp0"
set "VENV=%APPDIR%.venv"
set "VPY=%VENV%\Scripts\python.exe"
set "POLYMESHER=%APPDIR%polyMesher.exe"
set "PATH=%APPDIR%;%PATH%"
set "PYCHECK=import sys; sys.exit(0 if sys.maxsize > 2**32 and (3,10) <= sys.version_info[:2] <= (3,15) else 1)"

if not exist "%POLYMESHER%" (
    echo [HATA] polyMesher.exe bulunamadi: %POLYMESHER%
    goto :fail
)
if not exist "%APPDIR%gmsh-4.15.dll" (
    echo [HATA] gmsh-4.15.dll bulunamadi. polyMesher.exe ile ayni klasorde olmali.
    goto :fail
)
if not exist "%APPDIR%polymesher_gui.py" (
    echo [HATA] polymesher_gui.py bulunamadi.
    goto :fail
)

rem ---- ortam hazirsa dogrudan ac -------------------------------------------
if exist "%VPY%" (
    "%VPY%" -c "import PyQt5.QtWidgets, vtk, numpy" >nul 2>&1 && goto :launch
)

echo.
echo ================================================================
echo   polyMesher ilk kurulum
echo ================================================================
echo.

rem ---- 64-bit Python 3.10 - 3.15 bul ----------------------------------------
set "PY="
for %%V in (3.12 3.13 3.11 3.10 3.14 3.15) do call :trycmd "py -%%V"
call :trycmd "py -3"
call :trycmd "python"
for %%V in (312 313 311 310 314) do call :trypath "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
for %%V in (312 313 311 310 314) do call :trypath "%ProgramFiles%\Python%%V\python.exe"
if defined PY goto :havepy

echo Uygun Python bulunamadi. winget ile Python 3.12 kuruluyor...
where winget >nul 2>&1 || goto :nopython
winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
call :trypath "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if defined PY goto :havepy

:nopython
echo.
echo [HATA] 64-bit Python 3.10 - 3.15 bulunamadi.
echo        https://www.python.org/downloads/windows/ adresinden Python 3.12
echo        (64-bit) kurup run.bat'i tekrar calistir.
goto :fail

:havepy
echo Python: %PY%
%PY% --version

rem ---- sanal ortam + paketler ------------------------------------------------
if exist "%VPY%" goto :pip
echo Sanal ortam olusturuluyor: %VENV%
%PY% -m venv "%VENV%"
if errorlevel 1 (
    echo [HATA] venv olusturulamadi.
    goto :fail
)

:pip
set "PIPSRC="
if exist "%APPDIR%wheels\" set PIPSRC=--no-index --find-links "%APPDIR%wheels"
"%VPY%" -m pip install --disable-pip-version-check --upgrade pip %PIPSRC%
echo Paketler kuruluyor (PyQt5, vtk, numpy)...
"%VPY%" -m pip install --disable-pip-version-check %PIPSRC% PyQt5 vtk numpy
if errorlevel 1 (
    echo.
    echo [HATA] Paket kurulumu basarisiz. Internet / proxy ayarini kontrol et.
    echo        Proxy gerekiyorsa:  set HTTPS_PROXY=http://proxy:port  sonra run.bat
    goto :fail
)
"%VPY%" -c "import PyQt5.QtWidgets, vtk, numpy; print('vtk', vtk.vtkVersion.GetVTKVersion())"
if errorlevel 1 (
    echo [HATA] Kurulan paketler yuklenemedi.
    goto :fail
)
echo.
echo Kurulum tamam. polyMesher aciliyor...

rem ---- GUI'yi baslat -----------------------------------------------------------
:launch
start "" "%VENV%\Scripts\pythonw.exe" "%APPDIR%polymesher_gui.py" %*
exit /b 0

:fail
echo.
pause
exit /b 1

rem ---- yardimci rutinler -------------------------------------------------------
:trycmd
if defined PY exit /b 0
%~1 -c "%PYCHECK%" >nul 2>&1
if not errorlevel 1 set "PY=%~1"
exit /b 0

:trypath
if defined PY exit /b 0
if not exist "%~1" exit /b 0
"%~1" -c "%PYCHECK%" >nul 2>&1
if not errorlevel 1 set PY="%~1"
exit /b 0
