$ErrorActionPreference='Stop'
Push-Location $PSScriptRoot
try {
    foreach($name in 'search','merge','relax'){
        g++ -O3 -std=c++17 -ffp-contract=off -shared -static-libgcc -static-libstdc++ "$name.cpp" -o "$name.dll"
        if($LASTEXITCODE){throw "Build failed $name"}
    }
} finally {Pop-Location}
