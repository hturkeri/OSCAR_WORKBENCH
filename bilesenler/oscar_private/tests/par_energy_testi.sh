#!/usr/bin/env bash
# OSCAR Private — İP-8b5 testi: dağıtık enerji denklemi, run() kontrol akışı ve reports() (tests/par_energy_main.cpp).
# Kullanım: bash tests/par_energy_testi.sh [--parts 2,3,4] [--tcp-parts 2] [--no-tcp]
#   1. par_energy_test'i -O2 -Wall -Wextra ile derler (0 uyarı şart)
#   2. conduction, heated_channel, thermal_turb_channel vakalarında koşar (bkz. par_energy_main.cpp başı: A-G denetimleri)
# Ortam: OP_PE_OUT çıktı dizini (varsayılan $HOME/op_build_ip8b5; OP/ DIŞINDA), CXX. Kaynağı DEĞİŞTİRMEZ.
# NOT: Çözücünün bu paketten bağımsız parçaları (gradyan/momentum/basınç/türbülans) paralel olana dek akış vakalarında yalnız
#      İLK iterasyon enerji montajı (deterministik alanlarla) ve reports() denetlenir; run() denetimleri saf iletimde yapılır.
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${OP_PE_OUT:-$HOME/op_build_ip8b5}"
CXX="${CXX:-g++}"
EXTRA=()
while [ $# -gt 0 ]; do
  case "$1" in
    --parts|--tcp-parts) EXTRA+=("$1" "$2"); shift 2;;
    --no-tcp) EXTRA+=("$1"); shift;;
    -h|--help) sed -n 2,9p "${BASH_SOURCE[0]}"; exit 0;;
    *) echo "bilinmeyen argüman: $1"; exit 2;;
  esac
done
case "$(realpath -m "$OUT")/" in "$DIR"/*) echo "HATA: çıktı dizini kaynak klasörünün içinde" >&2; exit 2;; esac
mkdir -p "$OUT"
SRCS=()
while IFS= read -r f; do [ "$(basename "$f")" = main.cpp ] || SRCS+=("$f"); done < <(find "$DIR/src" -name '*.cpp' | LC_ALL=C sort)
T="$OUT/par_energy_test"
$CXX -std=c++17 -O2 -Wall -Wextra -pthread -I"$DIR/src" "$DIR/tests/par_energy_main.cpp" "${SRCS[@]}" -o "$T" >"$OUT/derle.log" 2>&1 \
  || { cat "$OUT/derle.log"; echo "DERLEME BAŞARISIZ"; exit 1; }
NW=$(grep -c "warning:" "$OUT/derle.log"); echo "par_energy_test derlendi, uyarı: $NW"; [ "$NW" -eq 0 ] || { cat "$OUT/derle.log"; exit 1; }
ARGS=()
for c in conduction heated_channel thermal_turb_channel; do ARGS+=(--case "$DIR/tests/cases/$c.json"); done
"$T" "${ARGS[@]}" "${EXTRA[@]}" 2>&1 | tee "$OUT/par_energy.log"
if grep -q "^SONUÇ: .* 0 başarısız" "$OUT/par_energy.log" && ! grep -q "\[HATA\]" "$OUT/par_energy.log"; then
  echo "par_energy_testi: GEÇTİ"
else
  echo "par_energy_testi: GEÇMEDİ"; exit 1
fi
