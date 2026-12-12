#!/usr/bin/env bash
# OSCAR Private — İP-8b1 testi: ParContext (paralel SIMPLE altyapısı) birim testleri.
# Kullanım: bash tests/par_ctx_testi.sh [--catal <polyMesh>] [--parts 1,2,3,4,8] [--poli-hucre N] [--mpi-yok] [--tcp-yok]
#   1. par_ctx_test'i -O2 -Wall -Wextra ile derler (0 uyarı şart)
#   2. tests/ag_uret.py ile poli ağı üretir (numpy yoksa atlanır)
#   3. par_ctx_test: kutu, zigzag, (çatal), (poli) x P; Thread + TCP arka uçları; ayrıca Solver kurucusu (S) için
#      tests/cases/{zigzag_poiseuille,par_kanal3b,heated_channel,turbulent_channel}.json. OSCAR_PAR_CHECK=1 ile koşulur.
#   4. mpicxx ve mpirun varsa (--mpi-yok verilmediyse): -DOSCAR_WITH_MPI derlemesi (0 uyarı) ve her P için
#      mpirun -np P par_ctx_test --mpi (MPI arka ucu).
# Ortam: OP_PC_OUT çıktı dizini (varsayılan $HOME/op_build_ip8b1; OP/ DIŞINDA), CXX, MPICXX, MPIRUN. Kaynağı DEĞİŞTİRMEZ.
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${OP_PC_OUT:-$HOME/op_build_ip8b1}"
CXX="${CXX:-g++}"
MPICXX="${MPICXX:-mpicxx}"
MPIRUN="${MPIRUN:-mpirun}"
CATAL=""; PARTS="1,2,3,4,8"; POLIN=30000; MPI=1; TCP=1
while [ $# -gt 0 ]; do
  case "$1" in
    --catal) CATAL="$2"; shift 2;;
    --parts) PARTS="$2"; shift 2;;
    --poli-hucre) POLIN="$2"; shift 2;;
    --mpi-yok) MPI=0; shift;;
    --tcp-yok) TCP=0; shift;;
    -h|--help) sed -n 2,11p "${BASH_SOURCE[0]}"; exit 0;;
    *) echo "bilinmeyen argüman: $1"; exit 2;;
  esac
done
case "$(realpath -m "$OUT")/" in "$DIR"/*) echo "HATA: çıktı dizini kaynak klasörünün içinde" >&2; exit 2;; esac
mkdir -p "$OUT"
FAIL=0
SRCS=()
while IFS= read -r f; do [ "$(basename "$f")" = main.cpp ] || SRCS+=("$f"); done < <(find "$DIR/src" -name '*.cpp' | LC_ALL=C sort)
T="$OUT/par_ctx_test"
$CXX -std=c++17 -O2 -Wall -Wextra -pthread -I"$DIR/src" "$DIR/tests/par_ctx_main.cpp" "${SRCS[@]}" -o "$T" >"$OUT/derle.log" 2>&1 \
  || { cat "$OUT/derle.log"; echo "DERLEME BAŞARISIZ"; exit 1; }
NW=$(grep -c "warning:" "$OUT/derle.log"); echo "par_ctx_test derlendi, uyarı: $NW"; [ "$NW" -eq 0 ] || { cat "$OUT/derle.log"; exit 1; }

ARGS=(--out "$OUT/vakalar" --parts "$PARTS" --json "$OUT/par_ctx_sonuc.json")
MARGS=(--out "$OUT/vakalar_mpi")
[ "$TCP" -eq 1 ] || ARGS+=(--no-tcp)
[ -n "$CATAL" ] && ARGS+=(--catal "$CATAL") && MARGS+=(--catal "$CATAL")
if python3 -c "import numpy" 2>/dev/null; then
  rm -rf "$OUT/poli"
  python3 -B "$DIR/tests/ag_uret.py" poli --cikti "$OUT/poli" --hucre "$POLIN" --bicim binary | tail -1 || FAIL=1
  ARGS+=(--poly "$OUT/poli/constant/polyMesh")
  MARGS+=(--poly "$OUT/poli/constant/polyMesh")
else
  echo "  (numpy yok: poli ağı atlandı)"
fi
for c in zigzag_poiseuille par_kanal3b heated_channel turbulent_channel; do ARGS+=(--case "$DIR/tests/cases/$c.json"); done
OSCAR_PAR_CHECK=1 "$T" "${ARGS[@]}" > "$OUT/par_ctx.log" 2>&1 || FAIL=1
grep -vE "^(PARCHECK|Çarpıklık)" "$OUT/par_ctx.log"
# PARCHECK satırları: aynı ağın tüm P ve arka uçlarında aynı özet olmalı
NP=$(grep -c "^PARCHECK" "$OUT/par_ctx.log")
NU=$(grep "^PARCHECK" "$OUT/par_ctx.log" | sed 's/^PARCHECK test_\([a-z]*\)_P[0-9]*_C /\1 /' | sort -u | wc -l)
NM=$(grep "^PARCHECK" "$OUT/par_ctx.log" | sed 's/^PARCHECK test_\([a-z]*\)_P.*/\1/' | sort -u | wc -l)
echo "  PARCHECK satırı: $NP, ağ: $NM, farklı (ağ, özet): $NU"
if [ "$NP" -eq 0 ] || [ "$NU" -ne "$NM" ]; then echo "  [HATA] PARCHECK özetleri P/arka uçtan bağımsız değil"; FAIL=1; fi

if [ "$MPI" -eq 1 ] && command -v "$MPICXX" >/dev/null 2>&1 && command -v "$MPIRUN" >/dev/null 2>&1; then
  TM="$OUT/par_ctx_test_mpi"
  "$MPICXX" -std=c++17 -O2 -Wall -Wextra -pthread -DOSCAR_WITH_MPI -I"$DIR/src" "$DIR/tests/par_ctx_main.cpp" "${SRCS[@]}" \
    -o "$TM" >"$OUT/derle_mpi.log" 2>&1 || { cat "$OUT/derle_mpi.log"; echo "MPI DERLEMESİ BAŞARISIZ"; exit 1; }
  NW=$(grep -c "warning:" "$OUT/derle_mpi.log"); echo "par_ctx_test_mpi derlendi, uyarı: $NW"; [ "$NW" -eq 0 ] || { cat "$OUT/derle_mpi.log"; exit 1; }
  EXTRA=()
  "$MPIRUN" --version 2>/dev/null | grep -qi "open mpi" && EXTRA+=(--oversubscribe) && [ "$(id -u)" = 0 ] && EXTRA+=(--allow-run-as-root)
  IFS=',' read -r -a PL <<< "$PARTS"
  for P in "${PL[@]}"; do
    OSCAR_PAR_CHECK=1 "$MPIRUN" "${EXTRA[@]}" -n "$P" "$TM" --mpi "${MARGS[@]}" >"$OUT/par_ctx_mpi_P$P.log" 2>&1 \
      || { FAIL=1; echo "  [HATA] MPI P=$P"; }
    grep -E " mpi |SONUÇ|HATA|İSTİSNA" "$OUT/par_ctx_mpi_P$P.log"
  done
else
  echo "  (MPI yok ya da --mpi-yok: MPI arka ucu atlandı)"
fi
[ "$FAIL" -eq 0 ] && echo "par_ctx_testi: GEÇTİ" || { echo "par_ctx_testi: GEÇMEDİ"; exit 1; }
