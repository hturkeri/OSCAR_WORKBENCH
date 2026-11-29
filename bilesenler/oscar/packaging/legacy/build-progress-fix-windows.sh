#!/bin/bash
# Cross-compilation is a developer build step, not a Windows runtime dependency.
TOOLCHAIN=/home/hasret/oscar-windows-v2412
source "$TOOLCHAIN/OpenFOAM-v2412/etc/bashrc" WM_COMPILER=Mingw WM_MPLIB=MSMPI
set -eo pipefail
export CPATH="$TOOLCHAIN/zlib-1.3.1"
export FOAM_EXTRA_LDFLAGS="-L$CPATH"
export WM_NCOMPPROCS=4
cd /mnt/c/Users/hasret/Downloads/fgm/openfoam
bash Allwmake
cp platforms/linux64MingwDPInt32Opt/lib/liblagrangianIntermediate.dll ../runtime/windows/bin/
cp platforms/linux64MingwDPInt32Opt/lib/libFGMTable.dll ../runtime/windows/bin/
cp platforms/linux64MingwDPInt32Opt/lib/libFGMCombustion.dll ../runtime/windows/bin/
cp platforms/linux64MingwDPInt32Opt/lib/libFGMThermo.dll ../runtime/windows/bin/
cp platforms/linux64MingwDPInt32Opt/lib/libfgmLagrangian.dll ../runtime/windows/bin/
cp platforms/linux64MingwDPInt32Opt/lib/libfgmThermalCoupling.dll ../runtime/windows/bin/
cp platforms/linux64MingwDPInt32Opt/lib/libfgmEnhancedWallTreatment.dll ../runtime/windows/bin/
for app in reactingFGMFoam simpleSprayFGMFOAM sprayFGMFoam chtMultiRegionSimpleSprayFGMFoam chtMultiRegionReactingFGMFoam fgmQueryTable fgmSpraySourceTest; do
    cp "platforms/linux64MingwDPInt32Opt/bin/$app.exe" ../runtime/windows/bin/
done
