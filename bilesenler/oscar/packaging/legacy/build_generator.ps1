$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
& .venv\Scripts\python.exe -m PyInstaller --noconfirm packaging\FGMPDFGenerator.spec
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }
& dist\FGMPDFGenerator\FGMWorker.exe --self-test
if ($LASTEXITCODE -ne 0) { throw 'Frozen worker test failed' }
$testDir = Join-Path (Get-Location) ('output\frozen-generator-' + [guid]::NewGuid().ToString('N'))
$testProcess = Start-Process dist\FGMPDFGenerator\FGMPDFGenerator.exe -ArgumentList @('--ui-test', $testDir) -WindowStyle Hidden -Wait -PassThru
if ($testProcess.ExitCode -ne 0 -or !(Test-Path "$testDir\ui-result.json")) { throw 'Frozen UI test failed' }
if (!(Get-Content "$testDir\ui-result.json" | ConvertFrom-Json).passed) { throw 'Frozen UI test failed' }
if (!(Get-Content "$testDir\case-editor-result.json" | ConvertFrom-Json).passed) { throw 'Frozen case editor test failed' }
& dist\FGMPDFGenerator\FGMWorker.exe --policy-test (Join-Path $testDir 'source-policy')
if ($LASTEXITCODE -ne 0) { throw 'Frozen source-policy test failed' }
& .venv\Scripts\python.exe packaging\assemble_generator.py
if ($LASTEXITCODE -ne 0) { throw 'Release assembly failed' }
& packaging\inno\ISCC.exe packaging\generator-installer.iss
if ($LASTEXITCODE -ne 0) { throw 'Installer build failed' }
Get-FileHash release\FGMPDFGenerator-4.3.0-Setup-x64.exe -Algorithm SHA256
