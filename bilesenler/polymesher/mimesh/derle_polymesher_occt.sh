#!/usr/bin/env bash
# polyMesher'i OCCT geometri cekirdegiyle derler (Linux): 'mesher mimesh' yolunda CAD sorgulari OCCT'de
# (mimesh/mm_dualgeom.hpp), Gmsh modeli depo ve tet icin es tutulur. 'mesher gmsh' yolu degismez.
# Kullanim (polymesher kokunden): bash mimesh/derle_polymesher_occt.sh <gmsh-sdk dizini (include/, lib/)> [cikti]
# MPI ile (dagitik MiMesh, 'mpirun -np N'): PM_MPI=1 bash mimesh/derle_polymesher_occt.sh ... (mpicxx gerekir, apt libopenmpi-dev).
# Gerekenler: apt libocct-*-dev (7.6 / 7.9), Gmsh 5.0.0 SDK (pip tekerleginden; DERLEME.txt).
set -euo pipefail
SDK=$1; OUT=${2:-polyMesher_occt}
INC=${OCCT_INC:-/usr/include/opencascade}
# OCCT >= 7.8 merged the STEP toolkits into TKDESTEP (+ TKDE); older versions have TKXDESTEP + TKSTEP*
if echo "int main(){}" | g++ -x c++ - -lTKDESTEP -o /dev/null >/dev/null 2>&1; then STEP="-lTKDESTEP -lTKDE"
else STEP="-lTKXDESTEP -lTKSTEP -lTKSTEPAttr -lTKSTEP209 -lTKSTEPBase"; fi
LIBS="$STEP -lTKXCAF -lTKLCAF -lTKCAF -lTKCDF -lTKVCAF -lTKXSBase -lTKBRep -lTKTopAlgo -lTKGeomAlgo -lTKGeomBase
      -lTKG3d -lTKG2d -lTKMath -lTKernel -lTKShHealing -lTKBO -lTKPrim -lTKV3d -lTKService -lTKMesh -lTKHLR"
GLIB=$SDK/lib
[ -e "$GLIB/libgmsh.so" ] || { mkdir -p /tmp/gmsh_lnk; ln -sf "$(ls "$GLIB"/libgmsh.so* | head -1)" /tmp/gmsh_lnk/libgmsh.so; GLIB_L=/tmp/gmsh_lnk; }
CXX=g++; MPIF=""
[ "${PM_MPI:-0}" = 1 ] && CXX=mpicxx && MPIF=-DPM_MPI
$CXX -O2 -ffp-contract=off -std=c++17 -fopenmp -Wall -Wextra -DPM_OCCT $MPIF -isystem "$INC" polyMesher.cpp mimesh/mm_occ.cpp \
    quality/engine.cpp quality/native.cpp review15/src/surface6.cpp -I. -I"$SDK/include" \
    -L"${GLIB_L:-$GLIB}" -lgmsh $LIBS -Wl,-rpath,"$GLIB" -o "$OUT"
echo "derlendi: $OUT"
