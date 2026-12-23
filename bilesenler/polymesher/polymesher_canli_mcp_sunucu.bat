@echo off
rem polyMesher canli MCP koprusu (stdio). MitCad'in "mitcad-cli mcp --connect" koprusuyle ayni mimari:
rem acik polyMesher penceresine (Workbench hucresinden ya da dogrudan acilmis) baglanir, degisiklikler canli gorunur.
rem stdout yalniz JSON-RPC icindir; bilgi iletileri derleme_gunluk\canli_mcp_*.err dosyasina yazilir.
setlocal
set "HERE=%~dp0"
set "PY=%HERE%..\..\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
if not exist "%HERE%derleme_gunluk" mkdir "%HERE%derleme_gunluk"
set "ERRF=%HERE%derleme_gunluk\canli_mcp_%RANDOM%%RANDOM%.err"
"%PY%" -X utf8 "%HERE%polymesher_mcp_kopru.py" --connect %* 2>> "%ERRF%"
