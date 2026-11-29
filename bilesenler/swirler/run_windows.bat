@echo off
REM ==========================================================================
REM  Radial-Radial Swirler CAD - Windows baslatici / kurulum
REM  Ilk calistirmada .venv sanal ortamini olusturur ve paketleri kurar.
REM  Sonraki calistirmalarda dogrudan uygulamayi acar.
REM ==========================================================================
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" goto :run

REM --- Python bul (once 'py' baslaticisi, sonra 'python') ------------------
set "PYEXE="
where py >nul 2>nul && (py -3 -c "import sys; assert sys.version_info[:2] >= (3,10)" >nul 2>nul && set "PYEXE=py -3")
if not defined PYEXE (
    where python >nul 2>nul && (python -c "import sys; assert sys.version_info[:2] >= (3,10)" >nul 2>nul && set "PYEXE=python")
)
if not defined PYEXE (
    echo.
    echo [HATA] Python 3.10 - 3.13 ^(64-bit^) bulunamadi.
    echo        https://www.python.org/downloads/windows/ adresinden kurun
    echo        ve kurulumda "Add python.exe to PATH" kutusunu isaretleyin.
    pause
    exit /b 1
)

echo Python bulundu: %PYEXE%
echo Sanal ortam olusturuluyor (.venv)...
%PYEXE% -m venv .venv || goto :err
call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
echo Paketler kuruluyor (cadquery-ocp, vtk, PyQt5, numpy, matplotlib)...
pip install -r requirements.txt || goto :err
echo.
echo Kurulum tamam. Testler calistiriliyor...
python tests\test_core.py > kurulum_test_sonucu.txt 2>&1
type kurulum_test_sonucu.txt
echo.

:run
call ".venv\Scripts\activate.bat"
start "" ".venv\Scripts\pythonw.exe" app.py %*
exit /b 0

:err
echo.
echo [HATA] Kurulum basarisiz. Yukaridaki mesaji kontrol edin.
echo        Kurumsal ag/proxy kullaniyorsaniz pip icin proxy ayari gerekebilir:
echo        pip install --proxy http://KULLANICI:SIFRE@PROXY:PORT -r requirements.txt
if exist .venv rmdir /s /q .venv
pause
exit /b 1
