@echo off
rem MitCad MCP sunucusunu Claude masaustu uygulamasina kaydeder (claude_desktop_config.json, ad: mitcad).
rem Isi bilesenler\mitcad\mitcad_mcp_kaydet.bat yapar: once sunucuyu sinar, ayar dosyasini yedekler, sonra kaydeder.
cd /d "%~dp0"
call "%~dp0bilesenler\mitcad\mitcad_mcp_kaydet.bat"
