#!/bin/bash
# Developer cross-build only. Distributed binaries run directly on Windows.
TOOLCHAIN=/home/hasret/oscar-windows-v2412
source "$TOOLCHAIN/OpenFOAM-v2412/etc/bashrc" WM_COMPILER=Mingw WM_MPLIB=MSMPI
set -eo pipefail
export CPATH="$TOOLCHAIN/zlib-1.3.1"
export FOAM_EXTRA_LDFLAGS="-L$CPATH"
export WM_NCOMPPROCS=4
cd /mnt/c/Users/hasret/Downloads/fgm/openfoam
bash Allwmake
DEST=/mnt/c/Users/hasret/Downloads/fgm/runtime/windows/bin
find platforms/linux64MingwDPInt32Opt/bin -maxdepth 1 -name '*.exe' -exec cp -t "$DEST" {} +
find platforms/linux64MingwDPInt32Opt/lib -maxdepth 1 -name '*.dll' -exec cp -t "$DEST" {} +
echo NATIVE_FGM_BUILD_COMPLETE
