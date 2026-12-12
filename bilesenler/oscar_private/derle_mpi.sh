#!/usr/bin/env bash
# OSCAR Private — İP-8m: MPI'lı küme derlemesi (İSTEĞE BAĞLI; varsayılan derleme derle.sh'tir ve MPI'sızdır).
# Kümenin KENDİ MPI kurulumu kullanılır (OpenMPI/MPICH sarmalayıcısı mpicxx); kaynak ağacına MPI kodu girmez.
# Kullanım:  module load gcc openmpi        # (kümeye göre; örn. module load mpi/openmpi-4.1)
#            bash derle_mpi.sh [çıktı_yolu]  (varsayılan: $HOME/op_build/oscar_private_mpi)
# Ortam: MPICXX (vars. mpicxx; örn. MPICXX=mpicxx.mpich), EXTRA_FLAGS (örn. "-march=native").
# İkili ve günlük (<çıktı dizini>/derle_mpi.log) yalnız çıktı dizinine yazılır; çıktı dizini OP/ içinde ya da üst klasörü olamaz.
# 0 uyarı şarttır (-Wall -Wextra).
set -u
DIR="$(realpath -- "$(dirname -- "${BASH_SOURCE[0]}")")"
PARENT="$(dirname -- "$DIR")"
OUT="${1:-$HOME/op_build/oscar_private_mpi}"
MPICXX="${MPICXX:-mpicxx}"
EXTRA_FLAGS="${EXTRA_FLAGS:-}"
command -v "$MPICXX" >/dev/null 2>&1 || { echo "HATA: '$MPICXX' bulunamadı. Önce MPI modülünü yükleyin (örn. module load openmpi) ya da MPICXX=... verin." >&2; exit 2; }
OUT_ABS="$(realpath -m -- "$OUT")"
OUT_DIR="$(dirname -- "$OUT_ABS")"
case "$OUT_ABS/" in
  "$DIR"/*) echo "HATA: çıktı yolu kaynak klasörünün içinde ($OUT_ABS). Klasör DIŞINDA bir yol verin." >&2; exit 2;;
esac
case "$OUT_DIR/" in
  "$DIR/"|"$PARENT/") echo "HATA: çıktı dizini OP/ ($DIR) veya üst klasörü ($PARENT) olamaz." >&2; exit 2;;
esac
mkdir -p "$OUT_DIR"
LOG="$OUT_DIR/derle_mpi.log"
echo "Derleniyor (MPI): $MPICXX -> $OUT_ABS"
"$MPICXX" --version 2>/dev/null | head -1
# shellcheck disable=SC2086
# HDF5 (kayıt/restart; statik): OSCAR_HDF5=auto|on|off, HDF5_DIR (vars. $HOME/op_build/hdf5-mpi, yoksa hdf5-linux).
# hdf5-mpi (bash ucuncu_taraf/hdf5_derle.sh --hedef mpi) paralel HDF5'tir: kayıt dosyaları MPI-IO ile toplu yazılır
# (OSCAR_HDF5_PARALLEL). hdf5-linux (seri) ile de çalışır: birleştirici rank'lar sırayla yazar. Ayrıntı: derle.sh.
OSCAR_HDF5="${OSCAR_HDF5:-auto}"
if [ -z "${HDF5_DIR:-}" ]; then
  if [ -f "$HOME/op_build/hdf5-mpi/lib/libhdf5.a" ]; then HDF5_DIR="$HOME/op_build/hdf5-mpi"; else HDF5_DIR="$HOME/op_build/hdf5-linux"; fi
fi
H5FLAGS=()
H5LIBS=()
if [ "$OSCAR_HDF5" != off ] && [ -f "$HDF5_DIR/include/hdf5.h" ] && [ -f "$HDF5_DIR/lib/libhdf5.a" ] && [ -f "$HDF5_DIR/lib/libz.a" ]; then
  H5FLAGS=(-DOSCAR_WITH_HDF5 -isystem "$HDF5_DIR/include")
  if grep -q "H5_HAVE_PARALLEL 1" "$HDF5_DIR/include/H5pubconf.h" 2>/dev/null; then H5FLAGS+=(-DOSCAR_HDF5_PARALLEL); fi
  H5LIBS=("$HDF5_DIR/lib/libhdf5.a" "$HDF5_DIR/lib/libz.a" -ldl -lm)
  echo "HDF5: $(cat "$HDF5_DIR/OSCAR_HDF5_SURUM" 2>/dev/null || echo "$HDF5_DIR") (statik$( [ "${H5FLAGS[*]}" != "${H5FLAGS[*]/OSCAR_HDF5_PARALLEL/}" ] && echo ", paralel MPI-IO"))"
elif [ "$OSCAR_HDF5" = on ]; then
  echo "HATA: OSCAR_HDF5=on ama HDF5 bulunamadı ($HDF5_DIR). Önce: bash ucuncu_taraf/hdf5_derle.sh --hedef mpi" >&2; exit 2
else
  echo "HDF5: yok (kayıt/restart dosyaları devre dışı)"
fi
GIT_COMMIT="$(git -C "$DIR" rev-parse --short=12 HEAD 2>/dev/null || echo unknown)"
# kaynaklar: src/ ağacının tamamı (alt dizinler dahil; sıra sabit)
mapfile -t SRCS < <(find "$DIR/src" -name '*.cpp' | LC_ALL=C sort)
"$MPICXX" -std=c++17 -O2 -ffp-contract=off -Wall -Wextra -pthread -DOSCAR_WITH_MPI $EXTRA_FLAGS -I"$DIR/src" "${H5FLAGS[@]}" -DOSCAR_GIT_COMMIT="\"$GIT_COMMIT\"" -o "$OUT_ABS" "${SRCS[@]}" "${H5LIBS[@]}" >"$LOG" 2>&1
rc=$?
NW=$(grep -c "warning:" "$LOG")
NE=$(grep -c "error:" "$LOG")
echo "Uyarı sayısı: $NW   Hata sayısı: $NE   (günlük: $LOG)"
if [ $rc -ne 0 ]; then cat "$LOG"; echo "DERLEME BAŞARISIZ"; exit 1; fi
if [ "$NW" -ne 0 ]; then cat "$LOG"; echo "DERLEME UYARI İÇERİYOR (0 uyarı şart)"; exit 1; fi
echo "Tamam: $OUT_ABS   (çalıştırma: srun --mpi=pmix $OUT_ABS vaka.json --comm mpi | mpirun -np N ...; bkz. hpc/OKUBENI.md)"
