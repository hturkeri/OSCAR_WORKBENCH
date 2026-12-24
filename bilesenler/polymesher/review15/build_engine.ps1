param(
    [string]$Compiler='C:\Qt\Tools\mingw1310_64\bin\g++.exe',
    [string]$GmshHeaders="$env:USERPROFILE\Downloads\fluent_tet_method\work\PolyMesher_CPU_GPU\engine\third_party\gmsh\include",
    [string]$OccHeaders="$env:USERPROFILE\msys64\clang64\include\opencascade"
)
$ErrorActionPreference='Stop'
Push-Location $PSScriptRoot
$PreviousPath=$env:PATH
try {
    $env:PATH="$(Split-Path -Parent $Compiler);$env:PATH"
    $includes=@('-std=gnu++17','-O2','-fopenmp','-ffp-contract=off','-DPM_OCCT',"-I$GmshHeaders")
    & $Compiler @includes -isystem $OccHeaders -c src/mimesh/mm_occ.cpp -o occ.o
    if($LASTEXITCODE){throw 'OCCT compilation failed'}
    & $Compiler @includes -c src/polyMesher.cpp -o surface_main.o
    if($LASTEXITCODE){throw 'Engine compilation failed'}
    & $Compiler -std=gnu++17 -O2 -ffp-contract=off -c src/surface6.cpp -o s6.o
    if($LASTEXITCODE){throw 'Surface compilation failed'}
    $kits="TKDESTEP TKDE TKXCAF TKLCAF TKCAF TKCDF TKVCAF TKXSBase TKBRep TKTopAlgo TKGeomAlgo TKGeomBase TKG3d TKG2d TKMath TKernel TKShHealing TKBO TKPrim TKV3d TKService TKMesh TKHLR".Split(' ')|ForEach-Object {if(Test-Path "../lib$_.dll"){"../lib$_.dll"}}
    & $Compiler -fopenmp -static-libgcc -static-libstdc++ surface_main.o occ.o s6.o ../gmsh-4.15.dll $kits -o mesher6.exe
    if($LASTEXITCODE){throw 'Link failed'}
    $env:PATH="$(Resolve-Path ..);$env:PATH"
    & .\mesher6.exe --version
    if($LASTEXITCODE){throw 'Runtime check failed'}
} finally {
    $env:PATH=$PreviousPath
    Pop-Location
}
