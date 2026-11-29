#!/bin/bash
# Build-time cross compiler only; resulting DLL runs natively on Windows.
TOOLCHAIN=/home/hasret/oscar-windows-v2412
source "$TOOLCHAIN/OpenFOAM-v2412/etc/bashrc" WM_COMPILER=Mingw WM_MPLIB=MSMPI
set -eo pipefail
export CPATH="$TOOLCHAIN/zlib-1.3.1"
export FOAM_EXTRA_LDFLAGS="-L$CPATH"
export WM_NCOMPPROCS=4
cd /mnt/c/Users/hasret/Downloads/fgm/openfoam
source env.sh
export FOAM_USER_LIBBIN="$PWD/platforms/$WM_OPTIONS/lib"
wmake libso src/FGMThermo
cp platforms/linux64MingwDPInt32Opt/lib/libFGMThermo.dll ../runtime/windows/bin/
