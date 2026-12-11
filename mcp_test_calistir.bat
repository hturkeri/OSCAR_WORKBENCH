@echo off
rem MiHAD MCP sunucusu: eksik paketleri kurar ve MCP testlerini calistirir.
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "VPY=%CD%\.venv\Scripts\python.exe"
if not exist "%VPY%" (
  echo Hata: .venv yok. Once install_windows.bat calistirin.
  exit /b 1
)
"%VPY%" -c "import pytest" 2>nul || "%VPY%" -m pip install --disable-pip-version-check pytest
"%VPY%" -c "import mcp" 2>nul || "%VPY%" -m pip install --disable-pip-version-check -r mcp_servers\workbench\requirements.txt
set "QT_QPA_PLATFORM=offscreen"
set "MTAGWB_NO_SYNC=1"
set "PYTHONUTF8=1"
"%VPY%" -m pytest -q tests\test_remote_ops.py tests\test_remote_channel.py tests\test_ui_mcp_bridge.py mcp_servers\workbench\tests
set "RC=%ERRORLEVEL%"
echo.
if "%RC%"=="0" (echo TESTLER GECTI) else (echo TESTLERDE HATA VAR - cikis kodu %RC%)
pause
exit /b %RC%
