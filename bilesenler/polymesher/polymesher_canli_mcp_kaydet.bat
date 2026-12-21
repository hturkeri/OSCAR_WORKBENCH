@echo off
rem polyMesher canli MCP koprusunu sinar ve Claude masaustu uygulamasina (claude_desktop_config.json, ad: polymesher-canli) kaydeder.
rem Ayar dosyasinin yedegi alinir. Sonra Claude uygulamasini tamamen kapatip (tepsi - Quit) yeniden acin.
setlocal
set "HERE=%~dp0"
set "LOG=%HERE%derleme_gunluk"
if not exist "%LOG%" mkdir "%LOG%"
(
  echo {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"kurulum-testi","version":"1"}}}
  echo {"jsonrpc":"2.0","method":"notifications/initialized"}
  echo {"jsonrpc":"2.0","id":2,"method":"tools/list"}
) > "%TEMP%\pm_canli_mcp_test_in.txt"
call "%HERE%polymesher_canli_mcp_sunucu.bat" < "%TEMP%\pm_canli_mcp_test_in.txt" > "%LOG%\canli_mcp_test.txt"
echo == cikis kodu: %errorlevel% >> "%LOG%\canli_mcp_test.txt"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
 "$p = Join-Path $env:APPDATA 'Claude\claude_desktop_config.json';" ^
 "if (Test-Path $p) { Copy-Item $p ($p + '.yedek_' + (Get-Date -Format yyyyMMdd_HHmmss)); $c = Get-Content $p -Raw | ConvertFrom-Json } else { New-Item -ItemType Directory -Force (Split-Path $p) | Out-Null; $c = New-Object PSObject };" ^
 "if (-not $c.PSObject.Properties['mcpServers']) { $c | Add-Member -NotePropertyName mcpServers -NotePropertyValue (New-Object PSObject) };" ^
 "$e = [ordered]@{ command = (Join-Path $env:SystemRoot 'System32\cmd.exe'); args = @('/d','/c', '%HERE%polymesher_canli_mcp_sunucu.bat') };" ^
 "if ($c.mcpServers.PSObject.Properties['polymesher-canli']) { $c.mcpServers.'polymesher-canli' = $e } else { $c.mcpServers | Add-Member -NotePropertyName 'polymesher-canli' -NotePropertyValue $e };" ^
 "$j = $c | ConvertTo-Json -Depth 32; [IO.File]::WriteAllText($p, $j, (New-Object Text.UTF8Encoding $false));" ^
 "'== kayit: ' + $p | Out-File -Append -Encoding utf8 '%LOG%\canli_mcp_test.txt'"
type "%LOG%\canli_mcp_test.txt"
echo.
echo polyMesher canli MCP kaydedildi. Claude uygulamasini TAMAMEN kapatip (tepsi simgesi - Quit) yeniden acin.
pause
