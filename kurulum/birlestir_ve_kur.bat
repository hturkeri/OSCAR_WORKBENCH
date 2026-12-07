@echo off
rem Parcalari birlestirip kurulum exesini olusturur, SHA-256'yi dogrular ve kurulumu baslatir.
setlocal EnableDelayedExpansion
cd /d "%~dp0"
set "OUT=MiHAD_Workbench_Kurulum_2026.12.07.exe"
set "BEKLENEN=27a38b5288e2fe2f95fef791043ed8925ee099473a2db8f9dd4cd6c59644bba8"
set "LISTE="
for /f "delims=" %%p in ('dir /b /on "%OUT%.parca*"') do (
  if defined LISTE (set "LISTE=!LISTE!+%%p") else (set "LISTE=%%p")
)
if not defined LISTE (echo Parca bulunamadi: %OUT%.parca00 ... & pause & exit /b 1)
echo Birlestiriliyor: !LISTE!
copy /b !LISTE! "%OUT%" >nul || (echo Birlestirme basarisiz & pause & exit /b 1)
set "H="
for /f "skip=1 tokens=*" %%h in ('certutil -hashfile "%OUT%" SHA256 ^| findstr /v ":"') do if not defined H set "H=%%h"
set "H=!H: =!"
if /i "!H!"=="%BEKLENEN%" (
  echo Dogrulandi: %OUT%
  start "" "%OUT%"
) else (
  echo SHA-256 uyusmuyor: !H!
  echo Beklenen:          %BEKLENEN%
  echo Parcalari yeniden indirin ^(git lfs yok; "Download raw" ya da git clone^).
  pause
  exit /b 1
)
