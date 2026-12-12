#!/usr/bin/env bash
# OSCAR Private — İP-8o1 testi: parça başına çıktı + --reconstruct + VTU/PVTU.
# Kullanım: bash tests/par_cikti_testi.sh [--catal <polyMesh>] [--parts 2,3,4,8] [--tcp-parts 2] [--dis-yok]
#   1. par_cikti_test'i -O2 -Wall -Wextra ile derler (0 uyarı şart); ThreadWorld P=2,3,4,8 + TCP P=2: işlemci yaması değerleri,
#      reconstruct = seri çıktı (BAYT AYNI), keep, negatif.
#   2. tests/par_cikti_kontrol.py: pyvista POpenFOAMReader(decomposed), OpenFOAM v1912 reconstructPar (kuruluysa), pvtu/pvtp.
# Ortam: OP_PC_OUT çıktı dizini (varsayılan $HOME/op_build_ip8o1; OP/ DIŞINDA), CXX.
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${OP_PC_OUT:-$HOME/op_build_ip8o1}"
CXX="${CXX:-g++}"
CATAL=""; PARTS="2,3,4,8"; TCPP="2"; DIS=1
while [ $# -gt 0 ]; do
  case "$1" in
    --catal) CATAL="$2"; shift 2;;
    --parts) PARTS="$2"; shift 2;;
    --tcp-parts) TCPP="$2"; shift 2;;
    --dis-yok) DIS=0; shift;;
    *) echo "bilinmeyen argüman: $1"; exit 2;;
  esac
done
case "$(realpath -m "$OUT")/" in "$DIR"/*) echo "HATA: çıktı dizini kaynak klasörünün içinde" >&2; exit 2;; esac
mkdir -p "$OUT"
SRCS=()
while IFS= read -r f; do [ "$(basename "$f")" = main.cpp ] || SRCS+=("$f"); done < <(find "$DIR/src" -name '*.cpp' | LC_ALL=C sort)
$CXX -std=c++17 -O2 -Wall -Wextra -pthread -I"$DIR/src" "$DIR/tests/par_cikti_main.cpp" "${SRCS[@]}" -o "$OUT/par_cikti_test" >"$OUT/derle.log" 2>&1 \
  || { cat "$OUT/derle.log"; echo "DERLEME BAŞARISIZ"; exit 1; }
NW=$(grep -c "warning:" "$OUT/derle.log"); echo "par_cikti_test derlendi, uyarı: $NW"; [ "$NW" -eq 0 ] || exit 1
rm -rf "$OUT/vaka"
ARGS=(--out "$OUT/vaka" --parts "$PARTS" --tcp-parts "$TCPP")
[ -n "$CATAL" ] && ARGS+=(--catal "$CATAL")
FAIL=0
"$OUT/par_cikti_test" "${ARGS[@]}" 2>&1 | grep -v "^Çarpıklık" | tee "$OUT/par_cikti.log"
[ "${PIPESTATUS[0]}" -eq 0 ] || FAIL=1
if [ "$DIS" -eq 1 ]; then
  python3 -B "$DIR/tests/par_cikti_kontrol.py" "$OUT/vaka" 2>&1 | tee "$OUT/par_cikti_dis.log"
  [ "${PIPESTATUS[0]}" -eq 0 ] || FAIL=1
fi
[ "$FAIL" -eq 0 ] && echo "par_cikti_testi: GEÇTİ" || { echo "par_cikti_testi: GEÇMEDİ"; exit 1; }
