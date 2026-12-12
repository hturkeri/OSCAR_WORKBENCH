#!/usr/bin/env bash
# OSCAR Private — İP-8g1 testi: yön-duyarlı alt ağ geometrisi, kanonik hücre yüz sırası, processor dizini yaz/oku.
# Kullanım: bash tests/procmesh_testi.sh [--catal <polyMesh>] [--parts 2,3,4,8] [--poli-hucre N] [--openfoam-yok]
#   1. procmesh_test'i -O2 -Wall -Wextra ile derler (0 uyarı şart)
#   2. tests/ag_uret.py ile poli (2:1 iyileştirme polihedral) ağı üretir (numpy yoksa atlanır)
#   3. procmesh_test: kutu, zigzag, (çatal), (poli) x P için seri I1, alt ağ=global bit eşitliği, doğrulama, yaz/oku eşdeğerliği
#   4. (OpenFOAM varsa; FOAM_BASHRC ya da /usr/share/openfoam/etc/bashrc) her yazılan vaka için, kopyada:
#        reconstructParMesh -constant -> checkMesh "Mesh OK" + nokta/yüz/iç yüz/hücre sayıları ve min/maks hücre hacmi
#        global ağın checkMesh çıktısıyla birebir; ayrıca foamToVTK -constant ile processor0 tek başına açılır.
# Ortam: OP_PM_OUT çıktı dizini (varsayılan $HOME/op_build_ip8g1; OP/ DIŞINDA), CXX. Kaynağı DEĞİŞTİRMEZ.
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${OP_PM_OUT:-$HOME/op_build_ip8g1}"
CXX="${CXX:-g++}"
CATAL=""; PARTS="2,3,4,8"; POLIN=60000; OF=1
while [ $# -gt 0 ]; do
  case "$1" in
    --catal) CATAL="$2"; shift 2;;
    --parts) PARTS="$2"; shift 2;;
    --poli-hucre) POLIN="$2"; shift 2;;
    --openfoam-yok) OF=0; shift;;
    -h|--help) sed -n 2,11p "${BASH_SOURCE[0]}"; exit 0;;
    *) echo "bilinmeyen argüman: $1"; exit 2;;
  esac
done
case "$(realpath -m "$OUT")/" in "$DIR"/*) echo "HATA: çıktı dizini kaynak klasörünün içinde" >&2; exit 2;; esac
mkdir -p "$OUT"
FAIL=0
T="$OUT/procmesh_test"
$CXX -std=c++17 -O2 -Wall -Wextra -pthread -I"$DIR/src" "$DIR/tests/procmesh_test_main.cpp" "$DIR/src/parallel/decomposition/partition.cpp" \
  "$DIR/src/parallel/decomposition/decomp.cpp" "$DIR/src/parallel/communication/comm_thread.cpp" "$DIR/src/mesh/mesh.cpp" "$DIR/src/io/mesh/polymesh_io.cpp" "$DIR/src/core/json.cpp" \
  -o "$T" >"$OUT/derle.log" 2>&1 || { cat "$OUT/derle.log"; echo "DERLEME BAŞARISIZ"; exit 1; }
NW=$(grep -c "warning:" "$OUT/derle.log"); echo "procmesh_test derlendi, uyarı: $NW"; [ "$NW" -eq 0 ] || { cat "$OUT/derle.log"; exit 1; }

ARGS=(--out "$OUT/vakalar" --parts "$PARTS" --json "$OUT/procmesh_sonuc.json")
rm -rf "$OUT/vakalar"; mkdir -p "$OUT/vakalar"
[ -n "$CATAL" ] && ARGS+=(--catal "$CATAL")
if python3 -c "import numpy" 2>/dev/null; then
  rm -rf "$OUT/poli"
  python3 -B "$DIR/tests/ag_uret.py" poli --cikti "$OUT/poli" --hucre "$POLIN" --bicim binary | tail -1 || FAIL=1
  ARGS+=(--poly "$OUT/poli")
else
  echo "  (numpy yok: poli ağı atlandı)"
fi
"$T" "${ARGS[@]}" || FAIL=1

if [ "$OF" -eq 1 ]; then
  rc="${FOAM_BASHRC:-/usr/share/openfoam/etc/bashrc}"
  # shellcheck disable=SC1090
  set +u; [ -f "$rc" ] && source "$rc" >/dev/null 2>&1; set -u
  if ! command -v reconstructParMesh >/dev/null; then
    echo "  (OpenFOAM yok: reconstructParMesh/foamToVTK denetimi atlandı)"
  else
    echo "== OpenFOAM ($(command -v reconstructParMesh)) ile açılış"
    sysdir() {
      mkdir -p "$1/system"
      printf 'FoamFile { version 2.0; format ascii; class dictionary; object controlDict; }\napplication checkMesh; startFrom startTime; startTime 0; stopAt endTime; endTime 1; deltaT 1; writeControl timeStep; writeInterval 1; writeFormat binary; writePrecision 17;\n' > "$1/system/controlDict"
      printf 'FoamFile { version 2.0; format ascii; class dictionary; object fvSchemes; }\nddtSchemes { default steadyState; } gradSchemes { default Gauss linear; } divSchemes { default none; } laplacianSchemes { default Gauss linear corrected; } interpolationSchemes { default linear; } snGradSchemes { default corrected; }\n' > "$1/system/fvSchemes"
      printf 'FoamFile { version 2.0; format ascii; class dictionary; object fvSolution; }\nsolvers { }\n' > "$1/system/fvSolution"
    }
    ozet() {   # checkMesh çıktısından karşılaştırılacak satırlar (toplam hacim toplama sırasına bağlı: hariç)
      grep -E "^ +(points|faces|internal faces|cells): " "$1" | tr -s ' '
      sed -n 's/.*\(Min volume = [^.]*\.[0-9eE+-]*\)\. \(Max volume = [^ ]*\)\..*/\1 \2/p' "$1"
    }
    printf "  %-14s %-16s %-10s %-22s %-10s\n" "vaka" "reconstructPar" "checkMesh" "sayılar/hacim=global" "foamToVTK"
    for g in "$OUT"/vakalar/*_global; do
      ad="$(basename "$g" _global)"
      sysdir "$g"
      (cd "$g" && checkMesh >"$g/checkMesh.log" 2>&1)
      for v in "$OUT"/vakalar/"$ad"_P*; do
        [ -d "$v" ] || continue
        k="$OUT/of_$(basename "$v")"; rm -rf "$k"; cp -r "$v" "$k"; sysdir "$k"
        r1=HATA; r2=HATA; r3=HATA; r4=HATA
        (cd "$k" && reconstructParMesh -constant >"$k/reconstruct.log" 2>&1) && r1=tamam
        if [ "$r1" = tamam ]; then
          (cd "$k" && checkMesh >"$k/checkMesh.log" 2>&1)
          grep -q "^Mesh OK" "$k/checkMesh.log" && r2="Mesh OK"
          if [ -n "$(ozet "$g/checkMesh.log")" ] && [ "$(ozet "$k/checkMesh.log")" = "$(ozet "$g/checkMesh.log")" ]; then r3=birebir; fi
        fi
        p0="$k/p0"; mkdir -p "$p0"; cp -r "$v/processor0/constant" "$p0/"; sysdir "$p0"
        (cd "$p0" && foamToVTK -constant >"$p0/foamToVTK.log" 2>&1) && ls "$p0"/VTK/*/internal.vtu >/dev/null 2>&1 && r4=tamam
        printf "  %-14s %-16s %-10s %-22s %-10s\n" "$(basename "$v")" "$r1" "$r2" "$r3" "$r4"
        if [ "$r1" != tamam ] || [ "$r2" != "Mesh OK" ] || [ "$r3" != birebir ] || [ "$r4" != tamam ]; then
          # global ağ zaten checkMesh'ten geçmiyorsa (kalite ölçütü) Mesh OK beklenmez; sayılar yine birebir olmalı
          if grep -q "^Mesh OK" "$g/checkMesh.log" || [ "$r1" != tamam ] || [ "$r3" != birebir ] || [ "$r4" != tamam ]; then FAIL=1; fi
        fi
      done
    done
  fi
fi
[ "$FAIL" -eq 0 ] && echo "procmesh_testi: GEÇTİ" || { echo "procmesh_testi: GEÇMEDİ"; exit 1; }
