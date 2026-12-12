#!/usr/bin/env bash
# OSCAR Private — İP-8d1 polyMesh G/Ç testi: derleme + yerleşik testler + bellek ölçümü + (varsa) OpenFOAM checkMesh.
# Kullanım: bash tests/polymesh_io_testi.sh [derle|self|bellek|openfoam|hepsi] [N]
#   derle     polymesh_io_testi'yi -Wall -Wextra ile derler (0 uyarı şartı)
#   self      yerleşik testler: gidiş-dönüş (ascii/ikili, label 32/64, faceList/faceCompactList), iş parçacığı/pencere bağımsızlığı,
#             hata yolları (gzip, kesik dosya, bozuk sayı, MSB, ikili faceList), labelIOList (faceProcAddressing)
#   bellek    N^3 kutu ağı ($OSCAR varsa çözücünün --check-mesh --write-mesh çıktısı, yoksa test aracı) -> ikili (label 64 ve 32);
#             taze süreçte okuma, VmHWM / diskteki ikili ağ boyutu. label=64 için <= 1.2 şart; label=32 için oran yalnız bildirilir
#             (Mesh label'ı int64: 32 bitlik dosya bellekte iki katına çıkar). Varsayılan N=100 (1 M hücre).
#   openfoam  (checkMesh varsa; source $FOAM_BASHRC ya da /usr/share/openfoam/etc/bashrc) yazılan ikili ağları OpenFOAM okur
# Ortam: OP_IO_OUT çıktı dizini (varsayılan /tmp/op_polymesh_io; OP/ DIŞINDA), OSCAR çözücü yolu (isteğe bağlı), CXX.
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CMD="${1:-hepsi}"
N="${2:-100}"
OUT="${OP_IO_OUT:-/tmp/op_polymesh_io}"
CXX="${CXX:-g++}"
case "$(realpath -m "$OUT")/" in "$DIR"/*) echo "HATA: çıktı dizini kaynak klasörünün içinde" >&2; exit 2;; esac
mkdir -p "$OUT"
T="$OUT/polymesh_io_testi"
FAIL=0
derle() {
  $CXX -std=c++17 -O2 -Wall -Wextra -pthread -I"$DIR/src" "$DIR/tests/polymesh_io_testi.cpp" "$DIR/src/mesh/mesh.cpp" "$DIR/src/core/json.cpp" "$DIR/src/io/mesh/polymesh_io.cpp" -o "$T" >"$OUT/derle.log" 2>&1 \
    || { cat "$OUT/derle.log"; echo "DERLEME BAŞARISIZ"; exit 1; }
  NW=$(grep -c "warning:" "$OUT/derle.log"); echo "polymesh_io_testi derlendi, uyarı: $NW"; [ "$NW" -eq 0 ] || { cat "$OUT/derle.log"; exit 1; }
}
self() {
  rm -rf "$OUT/self"; mkdir -p "$OUT/self"
  "$T" self "$OUT/self" || FAIL=1
}
bellek() {
  local src="$OUT/bellek_kaynak" ; rm -rf "$OUT/bellek"; mkdir -p "$OUT/bellek"
  if [ -n "${OSCAR:-}" ] && [ -x "${OSCAR:-}" ]; then
    mkdir -p "$src"
    cat > "$OUT/bellek/kutu.json" <<JSON
{"schema":"oscar-private-case/1","mesh":{"type":"box","n":[$N,$N,$N],"min":[0,0,0],"max":[1,1,1],
 "faces":{"xmin":"walls","xmax":"walls","ymin":"walls","ymax":"lid","zmin":"walls","zmax":"walls"},"types":{"walls":"wall","lid":"wall"}},
 "fluid":{"rho":1.0,"mu":0.01},"boundaries":{"lid":{"type":"wall","wall_velocity":[1,0,0]},"walls":{"type":"wall"}},
 "numerics":{"convection":"linearUpwind","relax":{"U":0.7,"p":0.3}},"control":{"iterations":1},"output":{"dir":"$OUT/bellek/cikti"}}
JSON
    "$OSCAR" "$OUT/bellek/kutu.json" --check-mesh --write-mesh "$src" >/dev/null || { echo "çözücü ağ yazamadı"; FAIL=1; return; }
  else
    "$T" gen "$OUT/bellek_kaynak" "$N" "$N" "$N" ascii17 || { FAIL=1; return; }
  fi
  mkdir -p "$OUT/bellek/b64" "$OUT/bellek/b32"
  "$T" conv "$src" "$OUT/bellek/b64" bin64 || { FAIL=1; return; }
  "$T" conv "$src" "$OUT/bellek/b32" bin32 || { FAIL=1; return; }
  for k in b64 b32; do
    local disk hwm
    disk=$(cat "$OUT/bellek/$k"/{points,faces,owner,neighbour,boundary} | wc -c)
    hwm=$("$T" read "$OUT/bellek/$k" | sed -n 's/.*VmHWM \([0-9]*\) kB.*/\1/p')
    awk -v d="$disk" -v h="$hwm" -v k="$k" 'BEGIN{r=h*1024/d; printf "  %s: disk %.1f MB, okuma VmHWM %.1f MB, oran %.3f\n",k,d/1e6,h/1024,r; exit (k=="b64" && r>1.2)}' \
      || { echo "  [GEÇMEDİ] label=64 ikili okuma tepe belleği > 1.2 x disk"; FAIL=1; }
  done
}
openfoam() {
  local rc="${FOAM_BASHRC:-/usr/share/openfoam/etc/bashrc}"
  # shellcheck disable=SC1090
  set +u; [ -f "$rc" ] && source "$rc" >/dev/null 2>&1; set -u
  command -v checkMesh >/dev/null || { echo "  (checkMesh yok: OpenFOAM denetimi atlandı)"; return; }
  for k in bin32 bin64 ascii17; do
    local c="$OUT/of_$k"; rm -rf "$c"; mkdir -p "$c/system" "$c/constant/polyMesh"
    printf 'FoamFile { version 2.0; format ascii; class dictionary; object controlDict; }\napplication checkMesh; startFrom startTime; startTime 0; stopAt endTime; endTime 1; deltaT 1; writeControl timeStep; writeInterval 1; writeFormat binary; writePrecision 12;\n' > "$c/system/controlDict"
    printf 'FoamFile { version 2.0; format ascii; class dictionary; object fvSchemes; }\nddtSchemes { default steadyState; } gradSchemes { default Gauss linear; } divSchemes { default none; } laplacianSchemes { default Gauss linear corrected; } interpolationSchemes { default linear; } snGradSchemes { default corrected; }\n' > "$c/system/fvSchemes"
    printf 'FoamFile { version 2.0; format ascii; class dictionary; object fvSolution; }\nsolvers { }\n' > "$c/system/fvSolution"
    "$T" gen "$c/constant/polyMesh" 30 25 20 "$k" 0.4 >/dev/null || { FAIL=1; continue; }
    if (cd "$c" && checkMesh 2>&1 | grep -q "^Mesh OK"); then echo "  [GEÇTİ] OpenFOAM checkMesh $k: Mesh OK"; else echo "  [GEÇMEDİ] OpenFOAM checkMesh $k"; FAIL=1; fi
  done
}
case "$CMD" in
  derle) derle;;
  self) derle; self;;
  bellek) derle; bellek;;
  openfoam) derle; openfoam;;
  hepsi) derle; self; bellek; openfoam;;
  *) echo "kullanım: bash tests/polymesh_io_testi.sh [derle|self|bellek|openfoam|hepsi] [N]"; exit 2;;
esac
[ "$FAIL" -eq 0 ] && echo "polymesh_io_testi: GEÇTİ" || { echo "polymesh_io_testi: GEÇMEDİ"; exit 1; }
