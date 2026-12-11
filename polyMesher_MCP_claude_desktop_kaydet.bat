@echo off
rem polyMesher MCP sunucusunu Claude masaustu uygulamasina kaydeder (claude_desktop_config.json).
cd /d "%~dp0"
call "%~dp0mcp_servers\polymesher\kur_windows.bat" claude-desktop
echo.
echo Simdi Claude uygulamasini TAMAMEN kapatip (tepsi simgesi - Quit) yeniden acin.
pause
