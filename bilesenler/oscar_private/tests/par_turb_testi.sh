#!/usr/bin/env bash
# OSCAR Private — İP-8b4 testi: dağıtık k-ω SST (turbulence.cpp) + dağıtık duvar mesafesi (mesh-wave).
# Kullanım: bash tests/par_turb_testi.sh [--catal <polyMesh>] [--parts 1,2,3,4,8] [--methods rcb,graph] [--tcp 2,4]
#                                        [--mpi-parts 2,4] [--mpi-yok] [--pre N]
#   1. par_turb_test'i -O2 -Wall -Wextra ile derler (0 uyarı şart)
#   2. par_turb_test (Thread P listesi + TCP P listesi; rcb ve graph), varsayılan wall_distance = exact; ayrıca
#      --wall meshwave ile turb_channel_20, turb_channel_resolved (+ çatal). Vakalar turb_channel_20, turb_channel_20_standard,
#      thermal_turb_channel, turb_channel_resolved (omega_wall=menter, low-re) (+ --catal ile çatal SST). Denetimler:
#      W yWall = seri (exact: bit aynı + kaba kuvvet kahin), I başlangıç k/ω/mut bit aynı, A k/ω matrisleri + k/ω/mut PARCHECK özetleri seri ve P=1 ile bit aynı,
#      B gerçek çözüm farkı (bilgi), X bozma testi özetleri bozar. OSCAR_PAR_CHECK=1 ile koşulur (çözücü PARCHECK satırları).
#   3. mpicxx ve mpirun varsa (--mpi-yok verilmediyse): -DOSCAR_WITH_MPI derlemesi (0 uyarı) ve her P için
#      mpirun -np P par_turb_test --mpi (MPI arka ucu; çatal hariç).
# Ortam: OP_PT_OUT çıktı dizini (varsayılan $HOME/op_build_ip8b4; OP/ DIŞINDA), CXX, MPICXX, MPIRUN. Kaynağı DEĞİŞTİRMEZ.
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${OP_PT_OUT:-$HOME/op_build_ip8b4}"
CXX="${CXX:-g++}"
MPICXX="${MPICXX:-mpicxx}"
MPIRUN="${MPIRUN:-mpirun}"
CATAL=""; PARTS="1,2,3,4,8"; METHODS="rcb,graph"; TCPP="2,4"; MPIP="2,4"; MPI=1; PRE=5
while [ $# -gt 0 ]; do
  case "$1" in
    --catal) CATAL="$2"; shift 2;;
    --parts) PARTS="$2"; shift 2;;
    --methods) METHODS="$2"; shift 2;;
    --tcp) TCPP="$2"; shift 2;;
    --mpi-parts) MPIP="$2"; shift 2;;
    --mpi-yok) MPI=0; shift;;
    --pre) PRE="$2"; shift 2;;
    -h|--help) sed -n 2,13p "${BASH_SOURCE[0]}"; exit 0;;
    *) echo "bilinmeyen argüman: $1"; exit 2;;
  esac
done
case "$(realpath -m "$OUT")/" in "$DIR"/*) echo "HATA: çıktı dizini kaynak klasörünün içinde" >&2; exit 2;; esac
mkdir -p "$OUT"
FAIL=0
SRCS=()
while IFS= read -r f; do [ "$(basename "$f")" = main.cpp ] || SRCS+=("$f"); done < <(find "$DIR/src" -name '*.cpp' | LC_ALL=C sort)
T="$OUT/par_turb_test"
$CXX -std=c++17 -O2 -Wall -Wextra -pthread -I"$DIR/src" "$DIR/tests/par_turb_main.cpp" "${SRCS[@]}" -o "$T" >"$OUT/derle.log" 2>&1 \
  || { cat "$OUT/derle.log"; echo "DERLEME BAŞARISIZ"; exit 1; }
NW=$(grep -c "warning:" "$OUT/derle.log"); echo "par_turb_test derlendi, uyarı: $NW"; [ "$NW" -eq 0 ] || { cat "$OUT/derle.log"; exit 1; }

CASES=()
for c in turb_channel_20 turb_channel_20_standard thermal_turb_channel turb_channel_resolved; do CASES+=(--case "$DIR/tests/cases/$c.json"); done
ARGS=(--out "$OUT/vakalar" --parts "$PARTS" --methods "$METHODS" --tcp "$TCPP" --pre "$PRE" --json "$OUT/par_turb_sonuc.json" "${CASES[@]}")
[ -n "$CATAL" ] && ARGS+=(--catal "$CATAL")
OSCAR_PAR_CHECK=1 "$T" "${ARGS[@]}" > "$OUT/par_turb.log" 2>&1 || FAIL=1
grep -E "^(==|  \[|SONUÇ|İSTİSNA)" "$OUT/par_turb.log"
# eski yayılım (wall_distance = meshwave): kanal vakaları + çatal; W BİLGİ, W2/I/A/B/X zorunlu
MW=(--out "$OUT/vakalar_mw" --parts "$PARTS" --methods "$METHODS" --tcp "$TCPP" --pre "$PRE" --wall meshwave
    --json "$OUT/par_turb_mw_sonuc.json" --case "$DIR/tests/cases/turb_channel_20.json" --case "$DIR/tests/cases/turb_channel_resolved.json")
[ -n "$CATAL" ] && MW+=(--catal "$CATAL")
OSCAR_PAR_CHECK=1 "$T" "${MW[@]}" > "$OUT/par_turb_mw.log" 2>&1 || FAIL=1
grep -E "^(==|  \[|SONUÇ|İSTİSNA)" "$OUT/par_turb_mw.log"

if [ "$MPI" -eq 1 ] && command -v "$MPICXX" >/dev/null 2>&1 && command -v "$MPIRUN" >/dev/null 2>&1; then
  TM="$OUT/par_turb_test_mpi"
  "$MPICXX" -std=c++17 -O2 -Wall -Wextra -pthread -DOSCAR_WITH_MPI -I"$DIR/src" "$DIR/tests/par_turb_main.cpp" "${SRCS[@]}" \
    -o "$TM" >"$OUT/derle_mpi.log" 2>&1 || { cat "$OUT/derle_mpi.log"; echo "MPI DERLEMESİ BAŞARISIZ"; exit 1; }
  NW=$(grep -c "warning:" "$OUT/derle_mpi.log"); echo "par_turb_test_mpi derlendi, uyarı: $NW"; [ "$NW" -eq 0 ] || { cat "$OUT/derle_mpi.log"; exit 1; }
  EXTRA=()
  "$MPIRUN" --version 2>/dev/null | grep -qi "open mpi" && EXTRA+=(--oversubscribe) && [ "$(id -u)" = 0 ] && EXTRA+=(--allow-run-as-root)
  IFS=',' read -r -a PL <<< "$MPIP"
  for P in "${PL[@]}"; do
    "$MPIRUN" "${EXTRA[@]}" -n "$P" "$TM" --mpi --out "$OUT/vakalar_mpi" --methods "$METHODS" --pre "$PRE" "${CASES[@]}" \
      >"$OUT/par_turb_mpi_P$P.log" 2>&1 || { FAIL=1; echo "  [HATA] MPI P=$P"; }
    grep -E "^(  \[|SONUÇ|İSTİSNA)|HATA" "$OUT/par_turb_mpi_P$P.log"
  done
else
  echo "  (MPI yok ya da --mpi-yok: MPI arka ucu atlandı)"
fi
[ "$FAIL" -eq 0 ] && echo "par_turb_testi: GEÇTİ" || { echo "par_turb_testi: GEÇMEDİ"; exit 1; }
