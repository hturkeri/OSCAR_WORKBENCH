param([string]$Root = (Split-Path $PSScriptRoot -Parent))
$ErrorActionPreference = 'Stop'
$runtime = Join-Path $Root 'openfoam'
$required = @(
    'bin\libOpenFOAM.dll', 'bin\libPstream.dll', 'bin\msmpi.dll',
    'bin\libfgmEnhancedWallTreatment.dll', 'bin\libFGMThermo.dll',
    'bin\libFGMTable.dll', 'bin\libFGMCombustion.dll', 'bin\libfgmLagrangian.dll',
    'bin\simpleFoam.exe', 'bin\rhoSimpleFoam.exe', 'bin\blockMesh.exe',
    'bin\checkMesh.exe', 'bin\createPatch.exe', 'bin\decomposePar.exe', 'bin\reconstructPar.exe',
    'bin\reactingFGMFoam.exe', 'bin\sprayFGMFoam.exe',
    'bin\simpleSprayFGMFOAM.exe', 'bin\chtMultiRegionReactingFGMFoam.exe',
    'bin\chtMultiRegionSimpleSprayFGMFoam.exe',
    'mpi\bin\mpiexec.exe', 'mpi\bin\smpd.exe', 'mpi\bin\msmpilaunchsvc.exe',
    'etc\controlDict', 'etc\bashrc', 'OpenFOAM-v2106.cmd',
    'licenses\OpenFOAM-COPYING', 'licenses\MicrosoftMPI-Redistributable-EULA.rtf'
)
foreach ($relative in $required) {
    $path = Join-Path $runtime $relative
    if (!(Test-Path -LiteralPath $path -PathType Leaf) -or (Get-Item -LiteralPath $path).Length -eq 0) {
        throw "Incomplete OpenFOAM v2106 runtime: $path. Restore openfoam/ before building the installer."
    }
}
$records = @(Get-ChildItem -LiteralPath $runtime -Recurse -File | ForEach-Object {
    [ordered]@{path=$_.FullName.Substring($runtime.Length+1).Replace('\','/'); bytes=$_.Length; sha256=(Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash}
})
New-Item -ItemType Directory -Force -Path (Join-Path $Root 'build') | Out-Null
[ordered]@{openfoam='v2106'; mpi='Microsoft MPI (app-local)'; files=$records} |
    ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $Root 'build\oscar-runtime-manifest.json') -Encoding UTF8
Write-Output "OpenFOAM runtime verified: $($records.Count) files; all will be included in Setup."
