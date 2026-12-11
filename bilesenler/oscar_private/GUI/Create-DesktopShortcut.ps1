param(
    [string]$PythonPath = "$env:LOCALAPPDATA\Programs\FoamStudio_3\python\pythonw.exe"
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$entry = Join-Path $root 'run_foamstudio.py'
$icon = Join-Path $root 'foamstudio\assets\oscar-desktop.ico'
foreach ($path in @($PythonPath, $entry, $icon)) {
    if (!(Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Required file missing: $path"
    }
}
$desktop = [Environment]::GetFolderPath('Desktop')
$desktopIcon = Join-Path $desktop 'OSCAR-CFD-symbol.ico'
Copy-Item -LiteralPath $icon -Destination $desktopIcon -Force
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut((Join-Path $desktop 'OSCAR CFD — Güncel.lnk'))
$shortcut.TargetPath = (Resolve-Path -LiteralPath $PythonPath).Path
$shortcut.Arguments = '"' + $entry + '"'
$shortcut.WorkingDirectory = $root
$shortcut.IconLocation = "$desktopIcon,0"
$shortcut.Description = 'OSCAR CFD'
$shortcut.Save()
& "$env:windir\System32\ie4uinit.exe" -show
Write-Output 'OSCAR CFD desktop shortcut updated.'
