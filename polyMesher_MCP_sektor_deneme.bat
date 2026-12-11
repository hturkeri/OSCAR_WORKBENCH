@echo off
rem polyMesher MCP denemesi: MCP sunucusunu kurar, Claude Code'u bu depoda baslatir ve
rem Claude_Mesher_BL\ornek\sektor.step icin polyMesher ile ag urettirir (her sey bu bilgisayarda).
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
set "REPO=%CD%"
set "DEN=%REPO%\calisma_mcp\_deneme"
set "VENV_PY=%REPO%\.venv\Scripts\python.exe"
if not exist "%DEN%" mkdir "%DEN%"
echo BASLADI %DATE% %TIME% > "%DEN%\durum.txt"

echo [1/3] polyMesher MCP sunucusu kuruluyor ve Claude Code'a kaydediliyor...
call "%REPO%\mcp_servers\polymesher\kur_windows.bat" claude > "%DEN%\kurulum.log" 2>&1
set "RC=%ERRORLEVEL%"
cd /d "%REPO%"
type "%DEN%\kurulum.log"
if not "%RC%"=="0" (
  echo KURULUM_HATASI %RC% >> "%DEN%\durum.txt"
  echo Kurulum basarisiz oldu ^(cikis kodu %RC%^). Ayrinti: %DEN%\kurulum.log
  goto :son
)
echo KURULUM_TAMAM >> "%DEN%\durum.txt"

"%VENV_PY%" -I "%DEN%\mcp_yaz.py" "%REPO%" >nul

echo [2/3] Claude Code araniyor...
set "CLAUDE_EXE="
for /f "delims=" %%i in ('where claude 2^>nul') do if not defined CLAUDE_EXE set "CLAUDE_EXE=%%i"
if not defined CLAUDE_EXE if exist "%USERPROFILE%\.local\bin\claude.exe" set "CLAUDE_EXE=%USERPROFILE%\.local\bin\claude.exe"
if not defined CLAUDE_EXE if exist "%APPDATA%\npm\claude.cmd" set "CLAUDE_EXE=%APPDATA%\npm\claude.cmd"
for %%D in ("%APPDATA%\Claude" "%LOCALAPPDATA%\Claude" "%LOCALAPPDATA%\AnthropicClaude" "%LOCALAPPDATA%\Programs") do (
  if not defined CLAUDE_EXE for /f "delims=" %%i in ('dir /s /b /o:d "%%~D\claude.exe" 2^>nul ^| findstr /i "claude-code"') do set "CLAUDE_EXE=%%i"
)
echo ARANAN_SONUC "%CLAUDE_EXE%" >> "%DEN%\durum.txt"
if not defined CLAUDE_EXE (
  echo CLAUDE_YOK >> "%DEN%\durum.txt"
  echo Claude Code ^(claude^) bu bilgisayarda bulunamadi.
  goto :son
)
echo CLAUDE %CLAUDE_EXE% >> "%DEN%\durum.txt"
call "%CLAUDE_EXE%" --version >> "%DEN%\durum.txt" 2>&1

echo [3/3] Claude Code polyMesher ile sektor.step icin ag uretiyor. Bu pencereyi kapatmayin...
echo Ilerleme: %DEN%\claude_akis.jsonl
call "%CLAUDE_EXE%" -p --mcp-config "%DEN%\sektor_mcp.json" --strict-mcp-config --allowedTools "mcp__polymesher" --output-format stream-json --verbose < "%DEN%\gorev.txt" > "%DEN%\claude_akis.jsonl" 2> "%DEN%\claude_hata.log"
echo CLAUDE_BITTI %ERRORLEVEL% %DATE% %TIME% >> "%DEN%\durum.txt"
"%VENV_PY%" -I -c "import json,sys;r=[json.loads(l) for l in open(sys.argv[1],encoding='utf-8') if l.strip().startswith('{')];t=[x.get('result') for x in r if x.get('type')=='result'];open(sys.argv[2],'w',encoding='utf-8').write(t[-1] if t and t[-1] else 'sonuc metni yok');print(t[-1] if t and t[-1] else 'sonuc metni yok')" "%DEN%\claude_akis.jsonl" "%DEN%\claude_rapor.txt"

:son
echo BITTI >> "%DEN%\durum.txt"
echo.
echo Bitti. Bu pencereyi kapatabilirsiniz.
pause
