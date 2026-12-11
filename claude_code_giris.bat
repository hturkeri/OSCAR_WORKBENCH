@echo off
rem Claude Code'u (masaustu uygulamasinin icindeki surum) bu depoda etkilesimli acar; ilk acilista /login yapin.
chcp 65001 >nul
cd /d "%~dp0"
set "CLAUDE_EXE="
for /f "delims=" %%i in ('dir /s /b /o:d "%APPDATA%\Claude\claude-code\claude.exe" 2^>nul ^| findstr /i "claude-code"') do set "CLAUDE_EXE=%%i"
if not defined CLAUDE_EXE (
  echo Claude Code bulunamadi.
  pause
  exit /b 1
)
echo Claude Code: %CLAUDE_EXE%
echo Acilinca /login yazip Enter'a basin ve tarayicida girisi tamamlayin. Sonra /exit ile cikabilirsiniz.
"%CLAUDE_EXE%"
pause
