param(
  [string]$Compiler='C:\Qt\Tools\mingw1310_64\bin\g++.exe',
  [string]$Gmsh="$env:USERPROFILE\Downloads\fluent_tet_method\work\PolyMesher_CPU_GPU\engine\third_party\gmsh\include",
  [string]$Occ="$env:USERPROFILE\msys64\clang64\include\opencascade",
  [ValidateSet('all','modules','host','native','link','tests')][string]$Part='all',
  [string]$GmshDll='gmsh-5.0.dll',
  [switch]$Install
)
$ErrorActionPreference='Stop'
$oldPath=$env:PATH
Push-Location $PSScriptRoot
try {
  $env:PATH="$(Split-Path -Parent $Compiler);$env:SystemRoot\System32;$env:SystemRoot"
  $flags=@('-std=gnu++17','-O2','-ffp-contract=off','-fopenmp','-DPM_OCCT',"-I$Gmsh","-I..")
  function Invoke-MeshCompiler {
    & $Compiler @flags @args
    if($LASTEXITCODE){throw "Compilation failed $args"}
  }
  if(!(Test-Path build)){New-Item -ItemType Directory build | Out-Null}
  if($Part -in 'all','modules'){
    Invoke-MeshCompiler -isystem $Occ -c ../mimesh/mm_occ.cpp -o build/occ.o
    Invoke-MeshCompiler -c ../review15/src/surface6.cpp -o build/surface.o
    Invoke-MeshCompiler -c engine.cpp -o build/engine.o
  }
  if($Part -in 'all','host'){
    Invoke-MeshCompiler -c ../polyMesher.cpp -o build/host.o
  }
  if($Part -in 'all','native'){
    Invoke-MeshCompiler -c native.cpp -o build/native.o
  }
  if($Part -in 'all','tests'){
    Invoke-MeshCompiler -static-libgcc -static-libstdc++ tee.cpp "../$GmshDll" -o build/tee.exe
    Invoke-MeshCompiler -static-libgcc -static-libstdc++ tests.cpp build/engine.o -o build/tests.exe
    Invoke-MeshCompiler -static-libgcc -static-libstdc++ transition_test.cpp build/engine.o -o build/transition_test.exe
  }
  if($Part -in 'all','link'){
    $libs="TKDESTEP TKDE TKXCAF TKLCAF TKCAF TKCDF TKVCAF TKXSBase TKBRep TKTopAlgo TKGeomAlgo TKGeomBase TKG3d TKG2d TKMath TKernel TKShHealing TKBO TKPrim TKV3d TKService TKMesh TKHLR".Split(' ')|ForEach-Object {if(Test-Path "../lib$_.dll"){"../lib$_.dll"}}
    Invoke-MeshCompiler -static-libgcc -static-libstdc++ build/host.o build/occ.o build/surface.o build/engine.o build/native.o "../$GmshDll" @libs -o build/polyMesher.exe
    $env:PATH="$(Resolve-Path ..);$oldPath"
    & .\build\polyMesher.exe --version
    if($LASTEXITCODE){throw 'Runtime check failed'}
    if($Install){
      $dest=(Resolve-Path ..).Path
      $target=Join-Path $dest 'polyMesher.exe'
      $tmp=Join-Path $dest ('polyMesher.'+[guid]::NewGuid().ToString('N')+'.tmp')
      [IO.File]::Copy((Resolve-Path build/polyMesher.exe).Path,$tmp)
      if(Test-Path -LiteralPath $target){
        [IO.File]::Replace($tmp,$target,(Join-Path $dest ('polyMesher_'+(Get-Date -Format yyyyMMdd_HHmmss)+'_yedek.exe')))
      }else{[IO.File]::Move($tmp,$target)}
    }
  }
} finally {
  $env:PATH=$oldPath
  Pop-Location
}
