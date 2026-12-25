#!/usr/bin/env bash
# Deneysel ikili: ana kaynagin KOPYASINA yama/*.patch uygulanir ve derlenir. Ana kaynak agaci degismez.
#   bash araclar/derle_deney.sh <gmsh-sdk> <calisma dizini> [cikti adi]     (ortam: EK="-g1", YAMA="0" yamasiz temel)
# Yalniz degisen dosyalar yeniden derlenir (nesne dosyalari calisma dizininde kalir).
set -euo pipefail
SDK=$1; W=$2; OUT=${3:-pm_deney}; BU=$(cd "$(dirname "$0")/.." && pwd); KOK=$(cd "$BU/../.." && pwd)
mkdir -p "$W/yeni" "$W/src" "$W/obj"
rm -rf "$W/yeni"; mkdir -p "$W/yeni"
( cd "$KOK" && tar cf - *.hpp polyMesher.cpp mimesh/*.hpp mimesh/*.cpp quality/*.hpp quality/*.cpp review1[5-9]/src review20/src ) | tar xf - -C "$W/yeni"
cp "$BU"/prototip/*.hpp "$W/yeni/"
if [ "${YAMA:-1}" = 1 ]; then for p in "$BU"/yama/*.patch; do [ -e "$p" ] && patch -s -p1 -d "$W/yeni" < "$p"; done; fi
( cd "$W/yeni" && find . -type f ) | while read -r f; do # yalniz icerigi degisen dosya kopyalanir (zaman damgasi korunur)
  cmp -s "$W/yeni/$f" "$W/src/$f" || { mkdir -p "$W/src/$(dirname "$f")"; cp "$W/yeni/$f" "$W/src/$f"; }
done
cd "$W/src"
INC="-isystem ${OCCT_INC:-/usr/include/opencascade} -I. -I$SDK/include"; F="-O2 -ffp-contract=off -std=c++17 -fopenmp -DPM_OCCT ${EK:-}"
der() { # kaynak nesne : bagimliliklardan biri yeniyse derle
  if [ ! -e "$W/obj/$2" ] || [ -n "$(g++ $F $INC -MM "$1" | tr -d '\\' | tr ' ' '\n' | grep -v ':' | grep -v '^$' | while read -r d; do [ "$d" -nt "$W/obj/$2" ] && echo x; done | head -1)" ]; then echo "derleniyor $1"; g++ $F $INC -c "$1" -o "$W/obj/$2.tmp" && mv "$W/obj/$2.tmp" "$W/obj/$2"; fi; }
der polyMesher.cpp pm.o & a=$!; der mimesh/mm_occ.cpp occ.o & b=$!; der quality/engine.cpp eng.o & c=$!; der quality/native.cpp nat.o & d=$!; der review15/src/surface6.cpp s6.o & e=$!
for x in $a $b $c $d $e; do wait $x; done
mkdir -p "$W/lnk"; ln -sf "$(ls "$SDK"/lib/libgmsh.so* | head -1)" "$W/lnk/libgmsh.so"
g++ -fopenmp "$W"/obj/{pm,occ,eng,nat,s6}.o -L"$W/lnk" -lgmsh -lTKXDESTEP -lTKSTEP -lTKSTEPAttr -lTKSTEP209 -lTKSTEPBase -lTKXCAF -lTKLCAF -lTKCAF -lTKCDF -lTKVCAF -lTKXSBase -lTKBRep -lTKTopAlgo \
  -lTKGeomAlgo -lTKGeomBase -lTKG3d -lTKG2d -lTKMath -lTKernel -lTKShHealing -lTKBO -lTKPrim -lTKV3d -lTKService -lTKMesh -lTKHLR -Wl,-rpath,"$SDK/lib" -o "$W/$OUT"
echo "tamam: $W/$OUT"
