@echo off
rem Releases sayfasindan indirilen kurulum exesinin SHA-256'sini dogrular ve kurulumu baslatir.
rem Exe'yi bu dosyanin yanina (kurulum\ klasorune) koyun.
setlocal EnableDelayedExpansion
cd /d "%~dp0"
set "OUT=MiHAD_Workbench_Kurulum_2026.12.07.exe"
set "BEKLENEN=27a38b5288e2fe2f95fef791043ed8925ee099473a2db8f9dd4cd6c59644bba8"
if not exist "%OUT%" (
  echo %OUT% bulunamadi.
  echo GitHub ^> Releases ^> "Kurulum 2026.12.07" sayfasindan indirip bu klasore koyun:
  echo   https://github.com/hturkeri/OSCAR_WORKBENCH/releases/tag/kurulum-2026.12.07
  pause & exit /b 1
)
set "H="
for /f "skip=1 tokens=*" %%h in ('certutil -hashfile "%OUT%" SHA256 ^| findstr /v ":"') do if not defined H set "H=%%h"
set "H=!H: =!"
if /i "!H!"=="%BEKLENEN%" (
  echo Dogrulandi: %OUT%
  start "" "%OUT%"
) else (
  echo SHA-256 uyusmuyor: !H!
  echo Beklenen:          %BEKLENEN%
  echo Dosyayi Releases sayfasindan yeniden indirin.
  pause
  exit /b 1
)
