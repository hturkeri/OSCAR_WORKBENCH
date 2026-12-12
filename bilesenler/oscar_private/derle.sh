#!/usr/bin/env bash
# OSCAR Private — Linux/VM derleme betiği.
# Kullanım: bash derle.sh [çıktı_yolu]     (varsayılan: $HOME/op_build/oscar_private)
# İkili (çıktı_yolu) ve günlük (<çıktı dizini>/derle.log) yalnız çıktı dizinine yazılır.
# Çıktı dizini OP/ içinde, OP/ ile aynı yolda (symlink dahil) ya da doğrudan üst klasörde (bilesenler/) olamaz.
set -u
DIR="$(realpath -- "$(dirname -- "${BASH_SOURCE[0]}")")"
PARENT="$(dirname -- "$DIR")"
OUT="${1:-$HOME/op_build/oscar_private}"
CXX="${CXX:-g++}"
# -ffp-contract=off: FMA birleştirmesi (-march=native/EXTRA_FLAGS) seri ve paralel yollarda farklı ifadeleri farklı birleştirip bit eşitliğini bozmasın.
# göreli yol cwd'ye göre TEK SEFERDE çözülür; günlük yolu bu çözülmüş yoldan türetilir
OUT_ABS="$(realpath -m -- "$OUT")"
OUT_DIR="$(dirname -- "$OUT_ABS")"
case "$OUT_ABS/" in
  "$DIR"/*) echo "HATA: çıktı yolu kaynak klasörünün içinde ($OUT_ABS). Klasör DIŞINDA bir yol verin (örn. \$HOME/op_build/oscar_private)." >&2; exit 2;;
esac
case "$OUT_DIR/" in
  "$DIR/"|"$PARENT/") echo "HATA: çıktı dizini OP/ ($DIR) veya üst klasörü ($PARENT) olamaz; günlük (derle.log) oraya düşer. Örn. \$HOME/op_build/oscar_private kullanın." >&2; exit 2;;
esac
OUT="$OUT_ABS"
mkdir -p "$OUT_DIR"
LOG="$OUT_DIR/derle.log"
echo "Derleniyor: $CXX -> $OUT"
# kaynaklar: src/ ağacının tamamı (alt dizinler dahil; sıra sabit)
mapfile -t SRCS < <(find "$DIR/src" -name '*.cpp' | LC_ALL=C sort)
"$CXX" -std=c++17 -O2 -ffp-contract=off -Wall -Wextra -I"$DIR/src" -o "$OUT" "${SRCS[@]}" >"$LOG" 2>&1
rc=$?
NW=$(grep -c "warning:" "$LOG")
NE=$(grep -c "error:" "$LOG")
echo "Uyarı sayısı: $NW   Hata sayısı: $NE   (günlük: $LOG)"
if [ $rc -ne 0 ]; then cat "$LOG"; echo "DERLEME BAŞARISIZ"; exit 1; fi
if [ "$NW" -ne 0 ]; then cat "$LOG"; echo "DERLEME UYARI İÇERİYOR (0 uyarı şart)"; exit 1; fi
echo "Tamam: $OUT"
