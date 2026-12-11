#!/usr/bin/env bash
# OSCAR Private — İP-8b3 testi: dağıtık SIMPLE basınç adımı (basınç düzeltmesi + çarpıklık düzeltmesi).
# Kullanım: bash tests/par_p_testi.sh [--catal <polyMesh>] [--parts 1,2,3,4,8] [--methods rcb,graph] [--iters 3]
#                                     [--poli-hucre N] [--tcp-parts 2,4] [--mpi-parts 2,4] [--mpi-yok] [--tcp-yok] [--sikiyok]
#   1. par_p_test'i -O2 -Wall -Wextra ile derler (0 uyarı şart)
#   2. tests/ag_uret.py ile poli ağı üretir (numpy yoksa atlanır)
#   3. par_p_test (Thread; --tcp-parts için TCP): poiseuille, zigzag_poiseuille, cavity, heated_channel, turb_channel_20,
#      (çatal), (poli) x yöntem x P. Denetimler par_p_main.cpp başındadır (C.2 PARCHECK bit aynı, antisimetri, çarpıklık,
#      ∇p, divPhiCell, pRefCell, bozma; K2 farkları tabloda; "[sıkı]" satırları p çözücüsü relTol 0 / tol 1e-13).
#   4. mpicxx ve mpirun varsa (--mpi-yok verilmediyse): -DOSCAR_WITH_MPI derlemesi (0 uyarı) ve --mpi-parts için
#      mpirun -np P par_p_test --mpi (MPI arka ucu).
# Ortam: OP_PP_OUT çıktı dizini (varsayılan $HOME/op_build_ip8b3; OP/ DIŞINDA), CXX, MPICXX, MPIRUN. Kaynağı DEĞİŞTİRMEZ.
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${OP_PP_OUT:-$HOME/op_build_ip8b3}"
CXX="${CXX:-g++}"
MPICXX="${MPICXX:-mpicxx}"
MPIRUN="${MPIRUN:-mpirun}"
CATAL=""; PARTS="1,2,3,4,8"; METHODS="rcb,graph"; ITERS=3; POLIN=20000; TCPP="2,4"; MPIP="2,4"; MPI=1; TCP=1; SIKI=1
while [ $# -gt 0 ]; do
  case "$1" in
    --catal) CATAL="$2"; shift 2;;
    --parts) PARTS="$2"; shift 2;;
    --methods) METHODS="$2"; shift 2;;
    --iters) ITERS="$2"; shift 2;;
    --poli-hucre) POLIN="$2"; shift 2;;
    --tcp-parts) TCPP="$2"; shift 2;;
    --mpi-parts) MPIP="$2"; shift 2;;
    --mpi-yok) MPI=0; shift;;
    --tcp-yok) TCP=0; shift;;
    --sikiyok) SIKI=0; shift;;
    -h|--help) sed -n 2,13p "${BASH_SOURCE[0]}"; exit 0;;
    *) echo "bilinmeyen argüman: $1"; exit 2;;
  esac
done
case "$(realpath -m "$OUT")/" in "$DIR"/*) echo "HATA: çıktı dizini kaynak klasörünün içinde" >&2; exit 2;; esac
mkdir -p "$OUT"
FAIL=0
SRCS=()
while IFS= read -r f; do [ "$(basename "$f")" = main.cpp ] || SRCS+=("$f"); done < <(find "$DIR/src" -name '*.cpp' | LC_ALL=C sort)
T="$OUT/par_p_test"
$CXX -std=c++17 -O2 -Wall -Wextra -pthread -I"$DIR/src" "$DIR/tests/par_p_main.cpp" "${SRCS[@]}" -o "$T" >"$OUT/derle.log" 2>&1 \
  || { cat "$OUT/derle.log"; echo "DERLEME BAŞARISIZ"; exit 1; }
NW=$(grep -c "warning:" "$OUT/derle.log"); echo "par_p_test derlendi, uyarı: $NW"; [ "$NW" -eq 0 ] || { cat "$OUT/derle.log"; exit 1; }

ARGS=(--out "$OUT/vakalar" --parts "$PARTS" --methods "$METHODS" --iters "$ITERS" --tcp-parts "$TCPP" --json "$OUT/par_p_sonuc.json")
MARGS=(--out "$OUT/vakalar_mpi" --methods "$METHODS" --iters "$ITERS")
[ "$TCP" -eq 1 ] || ARGS+=(--no-tcp)
[ "$SIKI" -eq 1 ] || ARGS+=(--no-tight)
for c in poiseuille zigzag_poiseuille cavity heated_channel turb_channel_20; do
  ARGS+=(--case "$DIR/tests/cases/$c.json"); MARGS+=(--case "$DIR/tests/cases/$c.json")
done
[ -n "$CATAL" ] && ARGS+=(--catal "$CATAL") && MARGS+=(--catal "$CATAL")
if python3 -c "import numpy" 2>/dev/null; then
  rm -rf "$OUT/poli"
  python3 -B "$DIR/tests/ag_uret.py" poli --cikti "$OUT/poli" --hucre "$POLIN" --bicim binary | tail -1 || FAIL=1
  ARGS+=(--poly "$OUT/poli/constant/polyMesh")
  MARGS+=(--poly "$OUT/poli/constant/polyMesh")
else
  echo "  (numpy yok: poli ağı atlandı)"
fi
"$T" "${ARGS[@]}" > "$OUT/par_p.log" 2>&1 || FAIL=1
grep -vE "^(PARCHECK|Çarpıklık)" "$OUT/par_p.log"

if [ "$MPI" -eq 1 ] && command -v "$MPICXX" >/dev/null 2>&1 && command -v "$MPIRUN" >/dev/null 2>&1; then
  TM="$OUT/par_p_test_mpi"
  "$MPICXX" -std=c++17 -O2 -Wall -Wextra -pthread -DOSCAR_WITH_MPI -I"$DIR/src" "$DIR/tests/par_p_main.cpp" "${SRCS[@]}" \
    -o "$TM" >"$OUT/derle_mpi.log" 2>&1 || { cat "$OUT/derle_mpi.log"; echo "MPI DERLEMESİ BAŞARISIZ"; exit 1; }
  NW=$(grep -c "warning:" "$OUT/derle_mpi.log"); echo "par_p_test_mpi derlendi, uyarı: $NW"; [ "$NW" -eq 0 ] || { cat "$OUT/derle_mpi.log"; exit 1; }
  EXTRA=()
  "$MPIRUN" --version 2>/dev/null | grep -qi "open mpi" && EXTRA+=(--oversubscribe) && [ "$(id -u)" = 0 ] && EXTRA+=(--allow-run-as-root)
  IFS=',' read -r -a PL <<< "$MPIP"
  for P in "${PL[@]}"; do
    "$MPIRUN" "${EXTRA[@]}" -n "$P" "$TM" --mpi "${MARGS[@]}" >"$OUT/par_p_mpi_P$P.log" 2>&1 || { FAIL=1; echo "  [HATA] MPI P=$P"; }
    grep -E " mpi |SONUÇ|HATA|İSTİSNA" "$OUT/par_p_mpi_P$P.log"
  done
else
  echo "  (MPI yok ya da --mpi-yok: MPI arka ucu atlandı)"
fi
[ "$FAIL" -eq 0 ] && echo "par_p_testi: GEÇTİ" || { echo "par_p_testi: GEÇMEDİ"; exit 1; }
