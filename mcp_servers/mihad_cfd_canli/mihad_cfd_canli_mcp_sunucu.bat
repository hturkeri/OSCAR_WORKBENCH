@echo off
rem MiHAD CFD canli MCP koprusu (stdio). MitCad "mitcad-cli mcp --connect" ve polyMesher canli koprusuyle ayni mimari:
rem acik MiHAD CFD (FoamStudio) penceresine baglanir, degisiklikler pencerede canli gorunur.
rem stdout yalniz JSON-RPC icindir; bilgi iletileri %%LOCALAPPDATA%%\MiHAD\cfd_mcp_kopru.err dosyasina yazilir.
setlocal
set "HERE=%~dp0"
set "PY=%HERE%..\..\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
set "ERRD=%LOCALAPPDATA%\MiHAD"
if not exist "%ERRD%" mkdir "%ERRD%"
"%PY%" -X utf8 "%HERE%cfd_mcp_kopru.py" --connect %* 2>> "%ERRD%\cfd_mcp_kopru.err"
