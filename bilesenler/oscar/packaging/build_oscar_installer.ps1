param([switch]$CheckOnly, [string]$Python)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
function Run([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe failed (exit $LASTEXITCODE)" }
}
function Find-Python {
    $candidates = @(
        $Python,
        $env:OSCAR_BUILD_PYTHON,
        "$root\build\oscar-setup-env\Scripts\python.exe",
        "$root\GUI\.venv\Scripts\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
    )
    foreach ($name in @('python.exe','python3.exe')) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if ($cmd) { $candidates += $cmd.Source }
    }
    $py = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($py) {
        $found = & $py.Source -3.12 -c 'import sys; print(sys.executable)' 2>$null
        if ($LASTEXITCODE -eq 0) { $candidates += $found }
    }
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) {
            & $candidate -c 'import sys; sys.exit(0 if sys.version_info[:2]==(3,12) and sys.maxsize>2**32 else 1)' 2>$null
            if ($LASTEXITCODE -eq 0) { return $candidate }
        }
    }
}
function Find-ISCC {
    $paths = @("$root\packaging\inno\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe")
    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($cmd) { $paths += $cmd.Source }
    foreach ($path in $paths) { if (Test-Path -LiteralPath $path) { return $path } }
}
function Install-Dependency([string]$Id) {
    $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
    if (!$winget) { throw "Install Windows App Installer (winget), then run this BAT again. Missing dependency: $Id" }
    Run $winget.Source @('install','--id',$Id,'--exact','--source','winget','--accept-package-agreements','--accept-source-agreements','--disable-interactivity')
}
& "$PSScriptRoot\verify_oscar_runtime.ps1" -Root $root
$python = Find-Python
$iscc = Find-ISCC
if ($CheckOnly) {
    Write-Output "Python: $python"
    Write-Output "Inno Setup: $iscc"
    Write-Output "Output: $root\release\OSCAR-CFD-v2106-Setup-x64.exe"
    exit 0
}
if (!$python) {
    Install-Dependency 'Python.Python.3.12'
    $python = Find-Python
    if (!$python) { throw 'Python 3.12 was not found after installation. Restart this BAT.' }
}
if (!$iscc) {
    Install-Dependency 'JRSoftware.InnoSetup'
    $iscc = Find-ISCC
    if (!$iscc) { throw 'Inno Setup compiler was not found after installation.' }
}
$buildPython = "$root\build\oscar-setup-env\Scripts\python.exe"
if (!(Test-Path -LiteralPath $buildPython)) {
    Run $python @('-m','venv',"$root\build\oscar-setup-env")
}
Run $buildPython @('-m','pip','install','--upgrade','pip')
Run $buildPython @('-m','pip','install','-r',"$root\packaging\requirements-build.lock.txt")
Run $buildPython @('-m','pip','check')
Run $buildPython @("$PSScriptRoot\sync_fgm_engine.py")
Push-Location "$root\GUI"
try {
    Run $buildPython @('-m','PyInstaller','--noconfirm','--clean','FoamStudio.spec')
} finally { Pop-Location }
if (!(Test-Path "$root\GUI\dist\FoamStudio\FoamStudio.exe")) { throw 'GUI EXE missing after build.' }
Run $buildPython @("$PSScriptRoot\prepare_full_bundle.py")
Run $iscc @("$PSScriptRoot\oscar-installer.iss")
$output = "$root\release\OSCAR-CFD-v2106-Setup-x64.exe"
if (!(Test-Path -LiteralPath $output)) { throw 'Installer output missing.' }
Write-Output "Installer ready: $output"
Get-FileHash -LiteralPath $output -Algorithm SHA256
