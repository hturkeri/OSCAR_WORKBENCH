@echo off
rem persistCAD'i Workbench'e gomulu kaynaktan (bilesenler\persistcad) MSYS2 CLANG64 ile derler ve exe'leri bin\'e kurar.
rem Tek tikla: cift tiklayin. Ilk derleme 10-30 dk; sonrakiler yalniz degisen dosyalari derler.
rem MSYS2 yoksa once 1_kurulum.bat (MSYS2 + CLANG64 paketleri, %USERPROFILE%\msys64).
rem persistCAD pencereleri ve uygulamalari KAPALIYKEN calistirin (acik exe'nin uzerine yazilamaz).
rem Workbench'ten ayni is: Araclar > Bilesenleri Derle ve Guncelle.
chcp 65001 >nul
setlocal
call "%~dp0ortak.bat"
set "LOG=%PC_LOGS%\derle_ve_kur.log"
if not exist "%PC_BASH%" (
  echo MSYS2 bulunamadi: %PC_BASH%
  echo Once ayni klasordeki 1_kurulum.bat dosyasini calistirin ^(ya da once: set PC_MSYS=msys64 klasoru^).
  pause
  exit /b 2
)
cd /d "%PC_ROOT%"
echo persistCAD derleniyor ve kuruluyor... ayrinti: %LOG%
"%PC_BASH%" -l "%~dp0derle_ve_kur.sh" > "%LOG%" 2>&1
if errorlevel 1 goto hata
type "%LOG%"
echo.
echo Tamam: yeni exe'ler bilesenler\persistcad\bin klasorunde.
pause
exit /b 0
:hata
type "%LOG%"
echo.
echo DERLEME / KURULUM HATASI - %LOG%
pause
exit /b 1
