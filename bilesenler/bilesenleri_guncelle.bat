@echo off
rem MTAG Workbench - gomulu bilesenleri ozgun klasorlerinden yeniler (robocopy /MIR).
rem   persistcad  <- %USERPROFILE%\Downloads\designLoop\components\persistcad  (build-clang64\bin + share, src, docs, samples)
rem   polymesher  <- %USERPROFILE%\Downloads\Claude_Mesher_BL  (yedek_*, .venv, ornek ciktilari haric)
rem   oscar       <- %USERPROFILE%\Downloads\designLoop\components\solver
rem Hedefteki .venv klasorlerine dokunulmaz (/XD ile hem kopyadan hem silmeden haric).
rem Workbench, persistCAD, polyMesher ve FoamStudio pencereleri KAPALIYKEN calistirin.
rem Kaynak klasorleri degistirmek icin: set PC_SRC=... / set PM_SRC=... / set OSCAR_SRC=... sonra bu dosyayi calistirin.
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "DL=%USERPROFILE%\Downloads"
if not defined PC_SRC set "PC_SRC=%DL%\designLoop\components\persistcad"
if not defined PM_SRC set "PM_SRC=%DL%\Claude_Mesher_BL"
if not defined OSCAR_SRC set "OSCAR_SRC=%DL%\designLoop\components\solver"
set "RC=/MIR /R:2 /W:2 /NP /NFL /NDL"
set "XD=/XD .venv __pycache__ .git .pytest_cache"
set "FAIL="

echo.
echo ==== persistCAD: %PC_SRC%
if not exist "%PC_SRC%\build-clang64\bin\persistcad.exe" (
  echo [ATLANDI] %PC_SRC%\build-clang64\bin\persistcad.exe yok.
) else (
  robocopy "%PC_SRC%\build-clang64\bin" "persistcad\bin" %RC% %XD%
  if errorlevel 8 set "FAIL=1"
  if exist "%PC_SRC%\build-clang64\share" (
    robocopy "%PC_SRC%\build-clang64\share" "persistcad\share" %RC% %XD%
    if errorlevel 8 set "FAIL=1"
  )
  for %%D in (src docs samples) do if exist "%PC_SRC%\%%D" (
    robocopy "%PC_SRC%\%%D" "persistcad\%%D" %RC% %XD%
    if errorlevel 8 set "FAIL=1"
  )
)

echo.
echo ==== polyMesher: %PM_SRC%
if not exist "%PM_SRC%\polyMesher.exe" (
  echo [ATLANDI] %PM_SRC%\polyMesher.exe yok.
) else (
  rem ornek\ ayrica: yalniz ornek geometri (STEP / SCDOC), ag ve cozum ciktilari kopyalanmaz
  robocopy "%PM_SRC%" "polymesher" %RC% %XD% yedek_* ornek
  if errorlevel 8 set "FAIL=1"
  if exist "%PM_SRC%\ornek" (
    robocopy "%PM_SRC%\ornek" "polymesher\ornek" *.step *.stp *.scdoc *.igs *.iges /MIR /R:2 /W:2 /NP /NFL /NDL /LEV:1
    if errorlevel 8 set "FAIL=1"
  )
)

echo.
echo ==== OSCAR: %OSCAR_SRC%
if not exist "%OSCAR_SRC%\GUI\run_foamstudio.py" (
  echo [ATLANDI] %OSCAR_SRC%\GUI\run_foamstudio.py yok.
) else (
  robocopy "%OSCAR_SRC%" "oscar" %RC% %XD%
  if errorlevel 8 set "FAIL=1"
)

echo.
if defined FAIL (
  echo [HATA] Bazi kopyalamalar basarisiz oldu ^(robocopy cikis kodu 8 veya ustu^). Yukaridaki iletileri inceleyin.
  pause & exit /b 1
)
echo Bilesenler guncellendi. OKUBENI.md'deki tarihi guncellemeyi unutmayin.
pause
exit /b 0
