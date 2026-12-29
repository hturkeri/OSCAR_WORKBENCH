@echo off
rem komut\skills icindeki 10 Claude Code komutunu bu klasorun .claude\skills klasorune kopyalar. Baska hicbir seyi degistirmez.
cd /d "%~dp0"
echo Su komutlar .claude\skills klasorune kopyalanacak:
dir /b /ad komut\skills
echo.
pause
xcopy komut\skills .claude\skills\ /e /i /y
if errorlevel 1 (echo Kopyalama basarisiz.) else (echo Tamam. Simdi basla.bat dosyasini acabilirsiniz.)
pause
