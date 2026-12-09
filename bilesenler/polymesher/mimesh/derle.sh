#!/usr/bin/env bash
# MiMesh araclarini derler (Linux, sistem OCCT'si: apt libocct-*-dev). Kullanim: bash mimesh/derle.sh [cikti]
# polyMesher'in kendi derlemesi bundan etkilenmez: MiMesh henuz polyMesher ikilisine baglanmadi (bkz. docs/mimesh.md).
set -euo pipefail
OUT=${1:-mm_geom_dump}
INC=${OCCT_INC:-/usr/include/opencascade}
LIBS="-lTKXDESTEP -lTKSTEP -lTKSTEPAttr -lTKSTEP209 -lTKSTEPBase -lTKXCAF -lTKLCAF -lTKCAF -lTKCDF -lTKVCAF -lTKXSBase
      -lTKBRep -lTKTopAlgo -lTKGeomAlgo -lTKGeomBase -lTKG3d -lTKG2d -lTKMath -lTKernel -lTKShHealing -lTKBO -lTKPrim
      -lTKV3d -lTKService -lTKMesh -lTKHLR"
cd "$(dirname "$0")/.."
g++ -O1 -std=c++17 -Wall -Wextra -isystem "$INC" mimesh/tools/mm_geom_dump.cpp $LIBS -o "$OUT"
echo "derlendi: $OUT"
