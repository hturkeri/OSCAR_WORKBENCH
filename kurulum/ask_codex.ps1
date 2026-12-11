param([switch]$Write, [switch]$Check)
$ErrorActionPreference = 'Stop'
$cli = (Get-Command codex.exe -ErrorAction SilentlyContinue).Source
if (!$cli) {
    $cli = (Get-ChildItem "$env:USERPROFILE\.vscode\extensions\openai.chatgpt-*\bin\*\codex.exe" |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName
}
if (!$cli) { throw 'Codex CLI bulunamadi. codex.exe dosyasini PATH e ekleyin.' }
Set-Location (Split-Path $PSScriptRoot -Parent)
if ($Check) {
    & $cli login status
    exit $LASTEXITCODE
}
[Console]::InputEncoding = [Text.UTF8Encoding]::new($false)
$OutputEncoding = [Text.UTF8Encoding]::new($false)
$task = [Console]::In.ReadToEnd()
if ([string]::IsNullOrWhiteSpace($task)) { throw 'Standart girdiden gorev bekleniyor.' }
$mode = if ($Write) { 'workspace-write' } else { 'read-only' }
$task | & $cli -a never -s $mode exec --skip-git-repo-check -
exit $LASTEXITCODE
