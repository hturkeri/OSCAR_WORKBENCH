@echo off
rem OSCAR (MiHAD cozucu) MCP sunucusu: bagimlilik kurulumu, selftest ve istemci kayitlari.
rem Kullanim: kur_windows.bat [claude] [claude-desktop] [codex] [codex-global] [opencode] [hepsi]
rem   hepsi = claude + codex + opencode. codex-global dahil degildir, cunku kullanicinin tum projelerini etkiler.
rem Cikis kodlari: 0 basarili, 1 .venv yok veya klasor hatasi, 2 pip hatasi, 3 selftest hatasi,
rem                4 istemci kaydi hatasi, 5 kullanim hatasi.
setlocal EnableExtensions
chcp 65001 >nul
set "PYTHONUTF8=1"

cd /d "%~dp0..\.."
if errorlevel 1 (
  echo Hata: depo koku acilamadi.
  exit /b 1
)

set "REPO=%CD%"
set "OSDIR=%REPO%\mcp_servers\oscar"
set "VENV_PY=%REPO%\.venv\Scripts\python.exe"

if not exist "%VENV_PY%" (
  echo Hata: .venv bulunamadi. Once install_windows.bat calistirin.
  exit /b 1
)

set "CLIENTS="
set "BAD="
if not "%~1"=="" for %%A in (%*) do call :addclient "%%~A"
if defined BAD (
  echo Kullanim: kur_windows.bat [claude] [claude-desktop] [codex] [codex-global] [opencode] [hepsi]
  exit /b 5
)

echo [1/4] Bagimliliklar kuruluyor...
rem HTTPS_PROXY ortam degiskeni tanimliysa pip bunu otomatik kullanir.
if exist "%OSDIR%\wheels\" (
  echo Cevrimdisi kurulum: "%OSDIR%\wheels"
  "%VENV_PY%" -m pip install --no-index --find-links "%OSDIR%\wheels" -r "%OSDIR%\requirements.txt"
) else (
  "%VENV_PY%" -m pip install -r "%OSDIR%\requirements.txt"
)
if errorlevel 1 (
  echo Hata: pip kurulumu basarisiz oldu.
  exit /b 2
)

echo [2/4] Kendi kendini sinama ^(selftest^)...
"%VENV_PY%" -I "%OSDIR%\run_oscar_mcp.py" --selftest --repo "%REPO%"
if errorlevel 1 (
  echo Hata: selftest basarisiz oldu. Ayrinti yukarida.
  exit /b 3
)

if not defined CLIENTS (
  echo Istemci secilmedi, kayit yapilmadi. Ornek: kur_windows.bat hepsi
  goto :ozet
)

echo [3/4] Istemci kayitlari yaziliyor...
set "KAYIT_HATA="
for %%C in (%CLIENTS%) do call :kaydet %%C
if defined KAYIT_HATA exit /b 4
goto :ozet

:ozet
echo [4/4] Sonraki adimlar:
echo  - Claude Code: bu klasorde claude calistirin ve oscar sunucusunu onaylayin.
echo  - Codex: bu projeyi guvenilir olarak isaretleyin, sonra yeni bir oturum acin.
echo  - opencode: yeniden baslatin.
echo Ayrinti: mcp_servers\oscar\README.md
exit /b 0

:addclient
set "KNOWN="
if /I "%~1"=="hepsi" (set "CLIENTS=%CLIENTS% claude codex opencode" & set "KNOWN=1")
if /I "%~1"=="claude" (set "CLIENTS=%CLIENTS% claude" & set "KNOWN=1")
if /I "%~1"=="claude-desktop" (set "CLIENTS=%CLIENTS% claude-desktop" & set "KNOWN=1")
if /I "%~1"=="codex" (set "CLIENTS=%CLIENTS% codex" & set "KNOWN=1")
if /I "%~1"=="codex-global" (set "CLIENTS=%CLIENTS% codex-global" & set "KNOWN=1")
if /I "%~1"=="opencode" (set "CLIENTS=%CLIENTS% opencode" & set "KNOWN=1")
if not defined KNOWN (
  echo Hata: bilinmeyen istemci: %~1
  set "BAD=1"
)
exit /b 0

:kaydet
echo  - %~1 kaydediliyor...
"%VENV_PY%" -I "%OSDIR%\istemci_kaydet.py" --client %~1 --python "%VENV_PY%" --script "%OSDIR%\run_oscar_mcp.py" --repo "%REPO%"
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" exit /b 0
if "%RC%"=="3" (
  echo Uyari: %~1 kaydi atlandi, hicbir dosya yazilmadi. Elle ekleyin: mcp_servers\oscar\istemci_ornekleri
  exit /b 0
)
echo Hata: %~1 kaydi basarisiz oldu, cikis kodu %RC%.
set "KAYIT_HATA=1"
exit /b 0
