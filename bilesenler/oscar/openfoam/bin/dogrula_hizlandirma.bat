@echo off
rem designLoop / OSCAR hizlandirma - Windows dogrulamasi
rem fgmEWT y+ hesabinin Windows matematik kutuphanesiyle eski kodla bit-bit ayni oldugunu sinar.
rem Beklenen son satir: SONUC: GECTI
cd /d "%~dp0"
echo fgmEWT esdegerlik testi calisiyor: yaklasik 40 milyon nokta, 1-5 dakika surer.
echo Sonuclar test bitince toplu olarak gorunebilir; pencereyi kapatmayin...
echo.
ewtLawsEquivTest.exe
echo.
if %ERRORLEVEL%==0 (echo Dogrulama GECTI.) else (echo Dogrulama KALDI - yeni ikilileri kullanmayin, bin_yedek_20261123_oncesi_hizlandirma klasorunden geri yukleyin.)
pause
