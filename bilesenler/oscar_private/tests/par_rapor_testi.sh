#!/usr/bin/env bash
# OSCAR Private — İP-8b7a testi: dağıtık postProcessing rapor yazıcı (ReportWriter + ParContext).
# Kullanım: bash tests/par_rapor_testi.sh [--catal <polyMesh>] [--parts 2,3,4,8] [--tcp-parts 2,4] [--mpi-yok] [--mpi-parts 2,4]
#   1. par_rapor_test'i -O2 -Wall -Wextra ile derler (0 uyarı şart)
#   2. kutu A (giriş/çıkış birçok rank'a bölünür), kutu B (her yama tek rank'ta; boş rank'lar), (çatal): seri ReportWriter referansı
#      ile ThreadWorld (P=1 ParContext: BİT AYNI; P=2,3,4,8 + dağınık bölümleme + mutlak basınç) ve TCP (P=2,4) dağıtık
#      ReportWriter dosyaları karşılaştırılır: yalnız rank 0 dosya oluşturur, biçim aynı, min/max BİT aynı,
#      diğerleri <= 1e-12 bağıl. Her rapor türü (surface/volume/force) ve işlem kapsanır.
#   3. mpicxx ve mpirun varsa (--mpi-yok verilmediyse): -DOSCAR_WITH_MPI derlemesi (0 uyarı) ve her P için mpirun -np P ... --mpi.
# Ortam: OP_PR_OUT çıktı dizini (varsayılan $HOME/op_build_ip8b7a; OP/ DIŞINDA), CXX, MPICXX, MPIRUN. Kaynağı DEĞİŞTİRMEZ.
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${OP_PR_OUT:-$HOME/op_build_ip8b7a}"
CXX="${CXX:-g++}"
MPICXX="${MPICXX:-mpicxx}"
MPIRUN="${MPIRUN:-mpirun}"
CATAL=""; PARTS="2,3,4,8"; TCPP="2,4"; MPI=1; MPIP="2,4"
while [ $# -gt 0 ]; do
  case "$1" in
    --catal) CATAL="$2"; shift 2;;
    --parts) PARTS="$2"; shift 2;;
    --tcp-parts) TCPP="$2"; shift 2;;
    --mpi-parts) MPIP="$2"; shift 2;;
    --mpi-yok) MPI=0; shift;;
    -h|--help) sed -n 2,11p "${BASH_SOURCE[0]}"; exit 0;;
    *) echo "bilinmeyen argüman: $1"; exit 2;;
  esac
done
case "$(realpath -m "$OUT")/" in "$DIR"/*) echo "HATA: çıktı dizini kaynak klasörünün içinde" >&2; exit 2;; esac
mkdir -p "$OUT"
FAIL=0
SRCS=()
while IFS= read -r f; do [ "$(basename "$f")" = main.cpp ] || SRCS+=("$f"); done < <(find "$DIR/src" -name '*.cpp' | LC_ALL=C sort)
T="$OUT/par_rapor_test"
$CXX -std=c++17 -O2 -Wall -Wextra -pthread -I"$DIR/src" "$DIR/tests/par_rapor_main.cpp" "${SRCS[@]}" -o "$T" >"$OUT/derle.log" 2>&1 \
  || { cat "$OUT/derle.log"; echo "DERLEME BAŞARISIZ"; exit 1; }
NW=$(grep -c "warning:" "$OUT/derle.log"); echo "par_rapor_test derlendi, uyarı: $NW"; [ "$NW" -eq 0 ] || { cat "$OUT/derle.log"; exit 1; }
ARGS=(--out "$OUT/vakalar" --parts "$PARTS" --tcp-parts "$TCPP" --json "$OUT/par_rapor_sonuc.json")
[ -n "$CATAL" ] && ARGS+=(--catal "$CATAL")
rm -rf "$OUT/vakalar"
"$T" "${ARGS[@]}" 2>&1 | grep -v "^Çarpıklık" | tee "$OUT/par_rapor.log"
[ "${PIPESTATUS[0]}" -eq 0 ] || FAIL=1

if [ "$MPI" -eq 1 ] && command -v "$MPICXX" >/dev/null 2>&1 && command -v "$MPIRUN" >/dev/null 2>&1; then
  TM="$OUT/par_rapor_test_mpi"
  "$MPICXX" -std=c++17 -O2 -Wall -Wextra -pthread -DOSCAR_WITH_MPI -I"$DIR/src" "$DIR/tests/par_rapor_main.cpp" "${SRCS[@]}" \
    -o "$TM" >"$OUT/derle_mpi.log" 2>&1 || { cat "$OUT/derle_mpi.log"; echo "MPI DERLEMESİ BAŞARISIZ"; exit 1; }
  NW=$(grep -c "warning:" "$OUT/derle_mpi.log"); echo "par_rapor_test_mpi derlendi, uyarı: $NW"; [ "$NW" -eq 0 ] || { cat "$OUT/derle_mpi.log"; exit 1; }
  EXTRA=()
  "$MPIRUN" --version 2>/dev/null | grep -qi "open mpi" && EXTRA+=(--oversubscribe) && [ "$(id -u)" = 0 ] && EXTRA+=(--allow-run-as-root)
  MARGS=(--out "$OUT/vakalar_mpi")
  [ -n "$CATAL" ] && MARGS+=(--catal "$CATAL")
  IFS=',' read -r -a PL <<< "$MPIP"
  for P in "${PL[@]}"; do
    rm -rf "$OUT/vakalar_mpi"
    "$MPIRUN" "${EXTRA[@]}" -n "$P" "$TM" --mpi "${MARGS[@]}" >"$OUT/par_rapor_mpi_P$P.log" 2>&1 || { FAIL=1; echo "  [HATA] MPI P=$P"; }
    grep -E " mpi |SONUÇ|HATA|İSTİSNA|BAŞARISIZ" "$OUT/par_rapor_mpi_P$P.log"
  done
else
  echo "  (MPI yok ya da --mpi-yok: MPI arka ucu atlandı)"
fi
[ "$FAIL" -eq 0 ] && echo "par_rapor_testi: GEÇTİ" || { echo "par_rapor_testi: GEÇMEDİ"; exit 1; }
