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
# HDF5 (kayıt/restart dosyaları; sıfır bağımlılık kuralının TEK istisnası, statik): OSCAR_HDF5=auto|on|off (vars. auto),
# HDF5_DIR (vars. $HOME/op_build/hdf5-linux; ucuncu_taraf/hdf5_derle.sh kurar). auto: bulunursa bağlanır, yoksa HDF5'siz derlenir
# (.ocas.h5/.odat.h5 açık hata verir). on: bulunamazsa derleme başarısız.
OSCAR_HDF5="${OSCAR_HDF5:-auto}"
HDF5_DIR="${HDF5_DIR:-$HOME/op_build/hdf5-linux}"
H5FLAGS=()
H5LIBS=()
if [ "$OSCAR_HDF5" != off ] && [ -f "$HDF5_DIR/include/hdf5.h" ] && [ -f "$HDF5_DIR/lib/libhdf5.a" ] && [ -f "$HDF5_DIR/lib/libz.a" ]; then
  H5FLAGS=(-DOSCAR_WITH_HDF5 -isystem "$HDF5_DIR/include")
  H5LIBS=("$HDF5_DIR/lib/libhdf5.a" "$HDF5_DIR/lib/libz.a" -ldl -lm -pthread)
  echo "HDF5: $(cat "$HDF5_DIR/OSCAR_HDF5_SURUM" 2>/dev/null || echo "$HDF5_DIR") (statik)"
elif [ "$OSCAR_HDF5" = on ]; then
  echo "HATA: OSCAR_HDF5=on ama HDF5 bulunamadı ($HDF5_DIR). Önce: bash ucuncu_taraf/hdf5_derle.sh" >&2; exit 2
else
  echo "HDF5: yok (kayıt/restart dosyaları devre dışı; kurmak için: bash ucuncu_taraf/hdf5_derle.sh)"
fi
GIT_COMMIT="$(git -C "$DIR" rev-parse --short=12 HEAD 2>/dev/null || echo unknown)"
# kaynaklar: src/ ağacının tamamı (alt dizinler dahil; sıra sabit)
mapfile -t SRCS < <(find "$DIR/src" -name '*.cpp' | LC_ALL=C sort)
"$CXX" -std=c++17 -O2 -ffp-contract=off -Wall -Wextra -I"$DIR/src" "${H5FLAGS[@]}" -DOSCAR_GIT_COMMIT="\"$GIT_COMMIT\"" -o "$OUT" "${SRCS[@]}" "${H5LIBS[@]}" >"$LOG" 2>&1
rc=$?
NW=$(grep -c "warning:" "$LOG")
NE=$(grep -c "error:" "$LOG")
echo "Uyarı sayısı: $NW   Hata sayısı: $NE   (günlük: $LOG)"
if [ $rc -ne 0 ]; then cat "$LOG"; echo "DERLEME BAŞARISIZ"; exit 1; fi
if [ "$NW" -ne 0 ]; then cat "$LOG"; echo "DERLEME UYARI İÇERİYOR (0 uyarı şart)"; exit 1; fi
echo "Tamam: $OUT"
