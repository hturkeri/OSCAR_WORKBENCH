$ErrorActionPreference = 'Stop'
$runtime = (Resolve-Path (Join-Path $PSScriptRoot '../../../runtime/windows')).Path
$env:WM_PROJECT='OpenFOAM'
$env:WM_PROJECT_VERSION='v2106'
$env:WM_PROJECT_DIR=$runtime
$env:WM_OPTIONS='win64MingwDPInt32Opt'
$env:WM_PRECISION_OPTION='DP'
$env:WM_LABEL_SIZE='32'
$env:FOAM_ETC=Join-Path $runtime 'etc'
$env:FOAM_LIBBIN=Join-Path $runtime 'bin'
$env:FOAM_USER_LIBBIN=$env:FOAM_LIBBIN
$env:PATH="$runtime/bin;$runtime/mpi/bin;$env:PATH"
Push-Location $PSScriptRoot
try {
    & "$runtime/bin/checkMesh.exe" | Tee-Object log.checkMesh
    if ($LASTEXITCODE) { throw 'checkMesh failed' }
    & "$runtime/bin/reactingFGMFoam.exe" | Tee-Object log.reactingFGMFoam
    if ($LASTEXITCODE) { throw 'Solver failed' }
} finally { Pop-Location }
