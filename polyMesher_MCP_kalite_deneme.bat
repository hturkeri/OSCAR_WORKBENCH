@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
set "DEN=%CD%\calisma_mcp\_deneme"
set "CLAUDE_EXE=%USERPROFILE%\.local\bin\claude.exe"
echo BASLADI %DATE% %TIME% > "%DEN%\kalite_durum.txt"
echo Claude Code polyMesher MCP ile sektorCase kalite denetimi yapiyor...
"%CLAUDE_EXE%" -p --mcp-config "%DEN%\sektor_mcp.json" --strict-mcp-config --allowedTools "mcp__polymesher" --output-format stream-json --verbose < "%DEN%\gorev_kalite.txt" > "%DEN%\kalite_akis.jsonl" 2> "%DEN%\kalite_hata.log"
echo BITTI %ERRORLEVEL% %DATE% %TIME% >> "%DEN%\kalite_durum.txt"
echo Bitti.
pause
