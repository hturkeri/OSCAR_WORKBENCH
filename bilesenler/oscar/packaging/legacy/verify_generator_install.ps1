param([switch]$UpgradeFrom420)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
$checkRoot = Join-Path (Get-Location) ('output\generator-install-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $checkRoot | Out-Null
$installDir = Join-Path $checkRoot 'FGM PDF Generator'
$installer = Join-Path (Get-Location) 'release\FGMPDFGenerator-4.2.1-Setup-x64.exe'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$isAdmin = ([Security.Principal.WindowsPrincipal]$identity).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if ($isAdmin) { throw 'Run this verification as a standard user, not an administrator.' }
if ($UpgradeFrom420) {
    $previous = Join-Path (Get-Location) 'release\FGMPDFGenerator-4.2.0-Setup-x64.exe'
    $oldSetup = Start-Process $previous -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-','/TestInstall=1',"/DIR=`"$installDir`"","/LOG=$checkRoot\old-setup.log") -WindowStyle Hidden -Wait -PassThru
    if ($oldSetup.ExitCode -ne 0) { throw 'Old setup failed' }
}
$setup = Start-Process $installer -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-','/TestInstall=1',"/DIR=`"$installDir`"","/LOG=$checkRoot\setup.log") -WindowStyle Hidden -Wait -PassThru
if ($setup.ExitCode -ne 0) { throw "Setup failed: $($setup.ExitCode)" }
try {
    $forbidden = Get-ChildItem $installDir -Recurse -File | Where-Object { $_.Name -in @('libOpenFOAM.dll','libFGMTable.dll','reactingFGMFoam.exe','mpiexec.exe','OpenFOAM-v2412.tgz','ThirdParty-v2412.tgz') }
    if ($forbidden) { throw 'Solver runtime or source archives remain in the installation.' }
    # No Python, development environment or third-party DLLs available through PATH.
    $env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
    foreach ($key in @('PYTHONHOME','PYTHONPATH','CANTERA_DATA','QT_PLUGIN_PATH')) { Remove-Item "Env:$key" -ErrorAction SilentlyContinue }
    $env:QT_QPA_PLATFORM = 'windows'
    & "$installDir\FGMWorker.exe" --self-test *> "$checkRoot\worker.log"
    if ($LASTEXITCODE -ne 0) { throw 'Installed worker self-test failed' }
    $gui = Start-Process "$installDir\FGMPDFGenerator.exe" -ArgumentList @('--ui-test',"$checkRoot\ui") -WindowStyle Hidden -Wait -PassThru
    if ($gui.ExitCode -ne 0) { throw 'Installed GUI failed' }
    $ui = Get-Content "$checkRoot\ui\ui-result.json" | ConvertFrom-Json
    if (!$ui.passed) { throw 'Installed GUI transitions failed' }
    @{passed=$true;admin=$isAdmin;isolated_path=$true;upgrade_from_420=[bool]$UpgradeFrom420;solver_runtime_absent=$true;ui=$ui;install_directory=$installDir} | ConvertTo-Json -Depth 4 | Set-Content "$checkRoot\result.json"
    Write-Output "INSTALL_VERIFIED $checkRoot"
} finally {
    $uninstaller = Join-Path $installDir 'unins000.exe'
    if (Test-Path $uninstaller) {
        $uninstall = Start-Process $uninstaller -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',"/LOG=$checkRoot\uninstall.log") -WindowStyle Hidden -Wait -PassThru
        if ($uninstall.ExitCode -ne 0) { Write-Warning 'Isolated test uninstall failed; check uninstall.log.' }
    }
}
