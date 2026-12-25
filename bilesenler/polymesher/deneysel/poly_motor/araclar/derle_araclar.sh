#!/usr/bin/env bash
# bagimsiz deney araclari (polyMesher'a baglanmaz): bash araclar/derle_araclar.sh <cikti dizini> [arac ...]
set -e; cd "$(dirname "$0")/../prototip"; O=$1; shift; mkdir -p "$O"; [ $# -gt 0 ] || set -- aglomera sisirme metrik blduz geotani
OC="-lTKSTEP -lTKSTEPAttr -lTKSTEP209 -lTKSTEPBase -lTKXSBase -lTKBRep -lTKTopAlgo -lTKGeomAlgo -lTKGeomBase -lTKG3d -lTKG2d -lTKMath -lTKernel -lTKShHealing -lTKBO -lTKPrim -lTKBool -lTKMesh"
for a in "$@"; do case $a in blduz|geotani) L="-isystem ${OCCT_INC:-/usr/include/opencascade}"; K=$OC;; *) L=; K=;; esac; g++ -O2 -std=c++17 -fopenmp $L $a.cpp $K -o "$O/$a" & done; wait; echo tamam
