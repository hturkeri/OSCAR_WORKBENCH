@echo off
rem MiHAD CFD (FoamStudio) canli MCP koprusunu sinar ve istemcilere "mihad-cfd-canli" adiyla kaydeder.
rem Kullanim: mihad_cfd_canli_mcp_kaydet.bat [claude] [claude-desktop] [codex] [codex-global] [opencode] [hepsi]
rem   Arguman yoksa: claude-desktop. hepsi = claude + claude-desktop + codex + opencode.
rem Ayar dosyalarindaki diger sunucular korunur; degisen dosyanin .bak yedegi alinir.
setlocal EnableExtensions
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0..\.."
set "REPO=%CD%"
set "HERE=%REPO%\mcp_servers\mihad_cfd_canli"
set "PY=%REPO%\.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Hata: .venv bulunamadi. Once install_windows.bat calistirin.
  exit /b 1
)
echo [1/2] Kopru sinaniyor ^(pencere acik olmasa da araclari listelemeli^)...
"%PY%" -I "%HERE%\cfd_mcp_kopru.py" --repo "%REPO%" --list-instances
if errorlevel 1 (
  echo Hata: kopru calismadi.
  exit /b 3
)
set "CLIENTS=%*"
if "%CLIENTS%"=="" set "CLIENTS=claude-desktop"
if /I "%CLIENTS%"=="hepsi" set "CLIENTS=claude claude-desktop codex opencode"
echo [2/2] Kayit: %CLIENTS%
set "HATA="
for %%C in (%CLIENTS%) do (
  "%PY%" -I "%HERE%\istemci_kaydet.py" --client %%C --python "%PY%" --repo "%REPO%" || set "HATA=1"
)
if defined HATA exit /b 4
echo.
echo mihad-cfd-canli kaydedildi. Claude masaustu: uygulamayi TAMAMEN kapatip ^(tepsi - Quit^) yeniden acin.
echo Claude Code: bu klasorde claude calistirip mihad-cfd-canli sunucusunu onaylayin.
echo MiHAD CFD penceresi acikken ^(Workbench hucresi Duzenle^) araclar o pencerede calisir ^(ui_state ile baslayin^).
exit /b 0
