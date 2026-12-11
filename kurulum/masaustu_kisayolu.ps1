# MiHAD Workbench masaustu kisayolu: gelistirme klasorundeki MiHAD Workbench'i yeni logosuyla masaustunden acar.
# Kullanim: masaustu_kisayolu_olustur.bat (ya da: powershell -ExecutionPolicy Bypass -File kurulum\masaustu_kisayolu.ps1)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$desktop = [Environment]::GetFolderPath('Desktop')
$lnk = Join-Path $desktop 'MiHAD Workbench.lnk'
$shell = New-Object -ComObject WScript.Shell
$s = $shell.CreateShortcut($lnk)
$s.TargetPath = Join-Path $env:SystemRoot 'System32\cmd.exe'
$s.Arguments = '/c "' + (Join-Path $root 'run_windows.bat') + '"'
$s.WorkingDirectory = $root
$s.WindowStyle = 7   # simge durumunda: konsol penceresi gorunmez
$s.IconLocation = (Join-Path $root 'workbench\ui\resources\wb.ico') + ',0'
$s.Description = 'MiHAD Workbench - Milli Hesaplamali Akiskanlar Dinamigi Yazilimi'
$s.Save()
Write-Host "Olusturuldu: $lnk"
