@echo off
rem MTAG Workbench kurulum / onarim: .venv olusturur (ya da onarir) ve bagimliliklari kurar.
rem Workbench ve ondan acilan FoamStudio pencereleri KAPALIYKEN calistirin.
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "VPY=.venv\Scripts\python.exe"

rem ---- calisan Workbench / FoamStudio (bu ortamin pythonw.exe'si) varsa dur
if exist ".venv\Scripts\pythonw.exe" (
  2>nul ( >>".venv\Scripts\pythonw.exe" (call ) ) || (
    echo [HATA] MTAG Workbench ya da ondan acilan FoamStudio su an acik ^(.venv\Scripts\pythonw.exe kullanimda^).
    echo        Pencereleri kapatip bu dosyayi yeniden calistirin.
    pause & exit /b 1
  )
)

rem ---- 64-bit Python 3.11+ bul
set "PY="
for %%V in (3.12 3.11 3.13) do if not defined PY (py -%%V -c "import sys; sys.exit(sys.maxsize <= 2**32)" >nul 2>&1 && set "PY=py -%%V")
if not defined PY (python -c "import sys; sys.exit(not (sys.maxsize > 2**32 and sys.version_info >= (3,11)))" >nul 2>&1 && set "PY=python")
if not defined PY (
  echo [HATA] 64-bit Python 3.11 veya ustu bulunamadi. python.org'dan Python 3.12 kurun.
  pause & exit /b 1
)
echo Python: %PY%

rem ---- ortam: yoksa olustur, varsa onar (paketler korunur, python.exe / pythonw.exe yeniden yazilir)
if exist ".venv\pyvenv.cfg" (
  echo Var olan .venv onariliyor...
  %PY% -m venv --upgrade .venv
) else (
  echo .venv olusturuluyor...
  %PY% -m venv .venv
)
if errorlevel 1 goto :venvfail
if not exist "%VPY%" goto :venvfail

"%VPY%" -m pip install --disable-pip-version-check --upgrade pip
"%VPY%" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 (echo [HATA] Paket kurulumu basarisiz. Internet / kurum ici pip aynasini kontrol edin. & pause & exit /b 1)
set "FS="
set /p FS="FoamStudio arayuz bagimliliklari da kurulsun mu (vtk, pyvista...)? [E/h] "
if /i not "%FS%"=="h" "%VPY%" -m pip install --disable-pip-version-check -r requirements-foamstudio.txt
rem Swirler Designer (bilesenler\swirler): cadquery-ocp, matplotlib ... Basarisiz olursa Workbench yine acilir;
rem yalniz Swirler Tasarimi hucresi "bilesen eksik" uyarisi verir.
echo Swirler Designer bagimliliklari kuruluyor (cadquery-ocp, matplotlib)...
"%VPY%" -m pip install --disable-pip-version-check -r requirements-swirler.txt
if errorlevel 1 echo [UYARI] Swirler Designer bagimliliklari kurulamadi; Swirler hucresi calismaz, Workbench etkilenmez.
echo.
echo Kurulum tamam. run_windows.bat ile baslatin.
pause
exit /b 0

:venvfail
echo.
echo [HATA] .venv olusturulamadi / onarilamadi. Workbench ve FoamStudio pencerelerinin kapali oldugundan emin olun.
echo        Sorun surerse .venv klasorunu silip bu dosyayi yeniden calistirin.
pause
exit /b 1
