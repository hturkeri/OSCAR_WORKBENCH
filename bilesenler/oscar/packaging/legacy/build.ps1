$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
& .venv\Scripts\python.exe packaging\stage_native_templates.py
if ($LASTEXITCODE -ne 0) { throw 'Template staging failed' }
& .venv\Scripts\python.exe -m PyInstaller --noconfirm packaging\FGMStudio.spec
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }
& dist\FGMStudio\FGMWorker.exe --self-test
if ($LASTEXITCODE -ne 0) { throw 'Frozen self-test failed' }
& dist\FGMStudio\FGMWorker.exe --ui-test (Join-Path (Get-Location) 'output\frozen-ui-build')
if ($LASTEXITCODE -ne 0) { throw 'Frozen Qt/VTK UI test failed' }
& .venv\Scripts\python.exe packaging\assemble_native_release.py
if ($LASTEXITCODE -ne 0) { throw 'Runtime/license/source assembly failed' }
& packaging\inno\ISCC.exe packaging\installer.iss
if ($LASTEXITCODE -ne 0) { throw 'Installer build failed' }
Get-FileHash release\FGMStudio-2.1.0-Setup-x64.exe -Algorithm SHA256
