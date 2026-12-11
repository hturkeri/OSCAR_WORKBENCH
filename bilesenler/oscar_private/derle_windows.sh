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
# kaynaklar: src/ ağacının tamamı (alt dizinler dahil; sıra sabit)
mapfile -t SRCS < <(find "$DIR/src" -name '*.cpp' | LC_ALL=C sort)
"$CXX" -std=c++17 -static -s -O2 -ffp-contract=off -pthread -Wall -Wextra -I"$DIR/src" -o "$OUT" "${SRCS[@]}" -lws2_32 >"$LOG" 2>&1 || { cat "$LOG"; echo "DERLEME BAŞARISIZ"; exit 1; }
if grep -q "warning:" "$LOG"; then cat "$LOG"; echo "DERLEME UYARI İÇERİYOR (0 uyarı şart)"; exit 1; fi
rm -f "$LOG"
echo "Tamam: $OUT"
