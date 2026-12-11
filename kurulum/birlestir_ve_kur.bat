@echo off
rem Parcalari birlestirip kurulum exesini olusturur ve SHA-256 dogrular.
cd /d "%~dp0"
set "OUT=MTAG_Workbench_Kurulum_2026.11.30.exe"
copy /b MTAG_Workbench_Kurulum_2026.11.30.exe.parca00+MTAG_Workbench_Kurulum_2026.11.30.exe.parca01+MTAG_Workbench_Kurulum_2026.11.30.exe.parca02+MTAG_Workbench_Kurulum_2026.11.30.exe.parca03 "%OUT%" >nul || (echo Birlestirme basarisiz & pause & exit /b 1)
for /f "skip=1 tokens=*" %%h in ('certutil -hashfile "%OUT%" SHA256 ^| findstr /v ":"') do (set "H=%%h" & goto :kontrol)
:kontrol
set "H=%H: =%"
if /i "%H%"=="e7e7e33ecf2a57387e91c98fce2fa10fb1eb603aa3c1d3066fdc1ba38f7ceda8" (echo Dogrulandi: %OUT% & start "" "%OUT%") else (echo SHA-256 uyusmuyor: %H% & pause & exit /b 1)
