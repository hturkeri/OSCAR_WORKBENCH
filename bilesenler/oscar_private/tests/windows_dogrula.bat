@echo off
rem OSCAR Private - Windows dogrulama. Cift tiklayin ya da komut satirindan calistirin.
rem   windows_dogrula.bat [/nopause] [--hizli] [--kutu N] [--adimlar 1,2,3,4,5]
rem Tum mantik windows_dogrula.py icindedir. Rapor: windows_dogrula_sonuc.txt (bu klasorde).
setlocal EnableExtensions
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONDONTWRITEBYTECODE=1"
set "TESTS=%~dp0"
set "NOPAUSE="
set "ARGS="

:argloop
if "%~1"=="" goto argdone
if /i "%~1"=="/nopause" (set "NOPAUSE=1") else (set ARGS=%ARGS% %1)
shift
goto argloop
:argdone

echo ==============================================================
echo  OSCAR Private - Windows dogrulama
echo ==============================================================
echo  Adimlar: 1 ortam/SHA-256, 2 regresyon, 3 Workbench pytest (gercek Qt),
echo           4 paralel olcekleme (1/2/4/8 rank), 5 Windows TCP
echo  Qt testleri sirasinda pencere acilabilir. TCP adiminda Windows
echo  Guvenlik Duvari uyarisi cikabilir: "Ozel aglar" icin izin verin.
echo  Toplam sure makine ve g++ varligina gore onlarca dakika surebilir.
echo ==============================================================
echo.

rem --- Python bul: once Workbench .venv, sonra py -3, sonra python
set "PYCMD="
if exist "%TESTS%..\..\..\.venv\Scripts\python.exe" (
  "%TESTS%..\..\..\.venv\Scripts\python.exe" -c "import sys" >nul 2>&1
  if not errorlevel 1 set PYCMD="%TESTS%..\..\..\.venv\Scripts\python.exe"
)
if not defined PYCMD (
  py -3 -c "import sys" >nul 2>&1
  if not errorlevel 1 set "PYCMD=py -3"
)
if not defined PYCMD (
  python -c "import sys" >nul 2>&1
  if not errorlevel 1 set "PYCMD=python"
)
if not defined PYCMD (
  set "RC=9"
  echo [KALDI] Python bulunamadi. Python 3.10+ kurun ya da install_windows.bat ile .venv olusturun.
  goto bitis
)
echo Kullanilan Python: %PYCMD%
echo.

%PYCMD% -B "%TESTS%windows_dogrula.py" %ARGS%
set "RC=%ERRORLEVEL%"
echo.
if "%RC%"=="0" (
  echo === GENEL: GECTI ===
) else (
  echo === GENEL: KALDI ^(cikis kodu %RC%^) ===
)
echo Rapor: %TESTS%windows_dogrula_sonuc.txt

:bitis
if not defined NOPAUSE pause
endlocal & exit /b %RC%
