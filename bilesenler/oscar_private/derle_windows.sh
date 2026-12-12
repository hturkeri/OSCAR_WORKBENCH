#!/usr/bin/env bash
# OSCAR Private — Windows (x86_64) statik çapraz derleme betiği (MinGW-w64 posix, Linux/bulut üzerinde çalışır).
# Kullanım: bash derle_windows.sh [çıktı_yolu]     (varsayılan: bin/oscar_private.exe)
# Çıktı statiktir (-static: libgcc/libstdc++/winpthread gömülü), -s ile soyulmuştur (sembol tablosu yok); yalnız Windows sistem DLL'lerine (KERNEL32, msvcrt vb.) bağlanır.
# TCP arka ucu (İP-8c) için ws2_32 (Winsock2, sistem DLL'i) bağlanır.
# Derleyicide tek bir uyarı bile varsa betik 1 ile çıkar (0 uyarı şart).
set -eu
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CXX="${CXX:-x86_64-w64-mingw32-g++}"
OUT="${1:-$DIR/bin/oscar_private.exe}"
mkdir -p "$(dirname "$OUT")"
LOG="$(mktemp)"
# HDF5 (kayıt/restart; statik): OSCAR_HDF5=auto|on|off, HDF5_DIR (vars. $HOME/op_build/hdf5-mingw;
# bash ucuncu_taraf/hdf5_derle.sh --hedef mingw kurar). Ayrıntı: derle.sh.
OSCAR_HDF5="${OSCAR_HDF5:-auto}"
HDF5_DIR="${HDF5_DIR:-$HOME/op_build/hdf5-mingw}"
H5FLAGS=()
H5LIBS=()
if [ "$OSCAR_HDF5" != off ] && [ -f "$HDF5_DIR/include/hdf5.h" ] && [ -f "$HDF5_DIR/lib/libhdf5.a" ] && [ -f "$HDF5_DIR/lib/libz.a" ]; then
  H5FLAGS=(-DOSCAR_WITH_HDF5 -isystem "$HDF5_DIR/include")
  H5LIBS=("$HDF5_DIR/lib/libhdf5.a" "$HDF5_DIR/lib/libz.a" -lshlwapi)
  echo "HDF5: $(cat "$HDF5_DIR/OSCAR_HDF5_SURUM" 2>/dev/null || echo "$HDF5_DIR") (statik)"
elif [ "$OSCAR_HDF5" = on ]; then
  echo "HATA: OSCAR_HDF5=on ama HDF5 bulunamadı ($HDF5_DIR). Önce: bash ucuncu_taraf/hdf5_derle.sh --hedef mingw" >&2; exit 2
else
  echo "HDF5: yok (kayıt/restart dosyaları devre dışı)"
fi
GIT_COMMIT="$(git -C "$DIR" rev-parse --short=12 HEAD 2>/dev/null || echo unknown)"
# kaynaklar: src/ ağacının tamamı (alt dizinler dahil; sıra sabit)
mapfile -t SRCS < <(find "$DIR/src" -name '*.cpp' | LC_ALL=C sort)
"$CXX" -std=c++17 -static -s -O2 -ffp-contract=off -pthread -Wall -Wextra -I"$DIR/src" "${H5FLAGS[@]}" -DOSCAR_GIT_COMMIT="\"$GIT_COMMIT\"" -o "$OUT" "${SRCS[@]}" "${H5LIBS[@]}" -lws2_32 >"$LOG" 2>&1 || { cat "$LOG"; echo "DERLEME BAŞARISIZ"; exit 1; }
if grep -q "warning:" "$LOG"; then cat "$LOG"; echo "DERLEME UYARI İÇERİYOR (0 uyarı şart)"; exit 1; fi
rm -f "$LOG"
echo "Tamam: $OUT"
