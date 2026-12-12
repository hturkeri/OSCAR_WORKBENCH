#!/usr/bin/env bash
# OSCAR Private — HDF5 + zlib statik kütüphane derlemesi (sıfır bağımlılık kuralının TEK istisnası; bkz. ucuncu_taraf/OKUBENI.md).
# Resmi kaynak paketleri indirilir, SHA-256 doğrulanır, yalnız C kütüphanesi (araçsız, testsiz) statik derlenir.
#
# Kullanım: bash ucuncu_taraf/hdf5_derle.sh [--hedef linux|mingw|mpi] [--onek DIZIN] [--indir DIZIN]
#   --hedef linux  (varsayılan) yerel gcc; önek $HOME/op_build/hdf5-linux
#   --hedef mingw  x86_64-w64-mingw32-gcc ile Windows için;  önek $HOME/op_build/hdf5-mingw
#   --hedef mpi    mpicc ile paralel HDF5 (MPI-IO; derle_mpi.sh kullanır); önek $HOME/op_build/hdf5-mpi
#   --indir D      kaynak paketlerinin indirileceği / önbellekten okunacağı dizin (vars. $HOME/op_build/indir)
# Ortam: JOBS (paralel derleme işi; vars. nproc), MINGW_CC (vars. x86_64-w64-mingw32-gcc; CI: ...-gcc-posix)
# Çıktı: <önek>/include/hdf5.h, <önek>/lib/libhdf5.a, <önek>/lib/libz.a, <önek>/OSCAR_HDF5_SURUM
set -euo pipefail
HDF5_VER=1.14.6
HDF5_URL="https://github.com/HDFGroup/hdf5/releases/download/hdf5_${HDF5_VER}/hdf5-${HDF5_VER}.tar.gz"
HDF5_SHA=e4defbac30f50d64e1556374aa49e574417c9e72c6b1de7a4ff88c4b1bea6e9b
ZLIB_VER=1.3.1
ZLIB_URL="https://github.com/madler/zlib/releases/download/v${ZLIB_VER}/zlib-${ZLIB_VER}.tar.gz"
ZLIB_SHA=9a93b2b7dfdac77ceba5a558a580e74667dd6fede4585b91eefb60f03b72df23

HEDEF=linux
ONEK=""
INDIR="$HOME/op_build/indir"
while [ $# -gt 0 ]; do
  case "$1" in
    --hedef) HEDEF="$2"; shift 2;;
    --onek) ONEK="$2"; shift 2;;
    --indir) INDIR="$2"; shift 2;;
    -h|--help) sed -n 2,12p "$0"; exit 0;;
    *) echo "HATA: bilinmeyen seçenek '$1'" >&2; exit 2;;
  esac
done
case "$HEDEF" in linux|mingw|mpi) ;; *) echo "HATA: --hedef linux|mingw|mpi" >&2; exit 2;; esac
ONEK="$(realpath -m -- "${ONEK:-$HOME/op_build/hdf5-$HEDEF}")"
JOBS="${JOBS:-$(nproc 2>/dev/null || echo 2)}"
command -v cmake >/dev/null || { echo "HATA: cmake bulunamadı" >&2; exit 2; }

if [ -f "$ONEK/OSCAR_HDF5_SURUM" ] && grep -q "hdf5 $HDF5_VER zlib $ZLIB_VER" "$ONEK/OSCAR_HDF5_SURUM"; then
  echo "Hazır: $ONEK ($(cat "$ONEK/OSCAR_HDF5_SURUM"))"; exit 0
fi

mkdir -p "$INDIR"
indir() {   # url sha dosya
  local f="$INDIR/$3"
  if [ ! -f "$f" ] || ! echo "$2  $f" | sha256sum -c --quiet - 2>/dev/null; then
    echo "İndiriliyor: $1"
    curl -fsSL --retry 4 -o "$f.tmp" "$1"
    mv "$f.tmp" "$f"
  fi
  echo "$2  $f" | sha256sum -c --quiet - || { echo "HATA: SHA-256 uyuşmuyor: $f" >&2; exit 1; }
}
indir "$ZLIB_URL" "$ZLIB_SHA" "zlib-$ZLIB_VER.tar.gz"
indir "$HDF5_URL" "$HDF5_SHA" "hdf5-$HDF5_VER.tar.gz"

IS="$(mktemp -d)"
trap 'rm -rf "$IS"' EXIT
tar -xzf "$INDIR/zlib-$ZLIB_VER.tar.gz" -C "$IS"
tar -xzf "$INDIR/hdf5-$HDF5_VER.tar.gz" -C "$IS"

CM=(-DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$ONEK" -DCMAKE_POSITION_INDEPENDENT_CODE=ON)
case "$HEDEF" in
  mingw)
    MINGW_CC="${MINGW_CC:-x86_64-w64-mingw32-gcc}"
    command -v "$MINGW_CC" >/dev/null || { echo "HATA: $MINGW_CC yok (apt install gcc-mingw-w64-x86-64-posix)" >&2; exit 2; }
    cat > "$IS/mingw.cmake" <<TC
set(CMAKE_SYSTEM_NAME Windows)
set(CMAKE_SYSTEM_PROCESSOR x86_64)
set(CMAKE_C_COMPILER $MINGW_CC)
set(CMAKE_RC_COMPILER x86_64-w64-mingw32-windres)
set(CMAKE_FIND_ROOT_PATH /usr/x86_64-w64-mingw32)
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
TC
    CM+=(-DCMAKE_TOOLCHAIN_FILE="$IS/mingw.cmake");;
  mpi)
    command -v mpicc >/dev/null || { echo "HATA: mpicc yok (module load openmpi ya da apt install libopenmpi-dev)" >&2; exit 2; }
    CM+=(-DCMAKE_C_COMPILER=mpicc);;
esac

echo "zlib $ZLIB_VER derleniyor ($HEDEF) -> $ONEK"
cmake -S "$IS/zlib-$ZLIB_VER" -B "$IS/bz" "${CM[@]}" -DZLIB_BUILD_EXAMPLES=OFF >"$IS/zlib_cmake.log" 2>&1 || { cat "$IS/zlib_cmake.log"; exit 1; }
cmake --build "$IS/bz" -j "$JOBS" --target zlibstatic >"$IS/zlib_build.log" 2>&1 || { tail -50 "$IS/zlib_build.log"; exit 1; }
mkdir -p "$ONEK/lib" "$ONEK/include"
ZA=$(find "$IS/bz" -maxdepth 1 \( -name 'libz.a' -o -name 'libzlibstatic.a' -o -name 'zlibstatic.lib' \) | head -1)
cp "$ZA" "$ONEK/lib/libz.a"
cp "$IS/zlib-$ZLIB_VER/zlib.h" "$IS/bz/zconf.h" "$ONEK/include/"

echo "HDF5 $HDF5_VER derleniyor ($HEDEF) -> $ONEK  (birkaç dakika)"
H=(-DBUILD_SHARED_LIBS=OFF -DBUILD_STATIC_LIBS=ON -DBUILD_TESTING=OFF -DHDF5_BUILD_TOOLS=OFF -DHDF5_BUILD_EXAMPLES=OFF
   -DHDF5_BUILD_UTILS=OFF -DHDF5_BUILD_HL_LIB=OFF -DHDF5_BUILD_FORTRAN=OFF -DHDF5_BUILD_CPP_LIB=OFF -DHDF5_BUILD_JAVA=OFF
   -DHDF5_ENABLE_Z_LIB_SUPPORT=ON -DHDF5_ENABLE_SZIP_SUPPORT=OFF -DHDF5_ALLOW_EXTERNAL_SUPPORT=NO
   -DZLIB_INCLUDE_DIR="$ONEK/include" -DZLIB_LIBRARY="$ONEK/lib/libz.a" -DZLIB_USE_EXTERNAL=OFF
   -DHDF5_ENABLE_THREADSAFE=OFF -DHDF5_USE_PREGEN=OFF)
[ "$HEDEF" = mpi ] && H+=(-DHDF5_ENABLE_PARALLEL=ON)
cmake -S "$IS/hdf5-$HDF5_VER" -B "$IS/bh" "${CM[@]}" "${H[@]}" >"$IS/hdf5_cmake.log" 2>&1 || { tail -80 "$IS/hdf5_cmake.log"; exit 1; }
cmake --build "$IS/bh" -j "$JOBS" >"$IS/hdf5_build.log" 2>&1 || { tail -80 "$IS/hdf5_build.log"; exit 1; }
cmake --install "$IS/bh" >"$IS/hdf5_install.log" 2>&1 || { tail -40 "$IS/hdf5_install.log"; exit 1; }
# CMake bazı hedeflerde libhdf5.a yerine libhdf5-static.a / libhdf5_debug.a adı verebilir: tek ada indir
if [ ! -f "$ONEK/lib/libhdf5.a" ]; then
  HA=$(find "$ONEK/lib" -maxdepth 1 -name 'libhdf5*.a' | grep -v hl | head -1)
  [ -n "$HA" ] && cp "$HA" "$ONEK/lib/libhdf5.a"
fi
[ -f "$ONEK/include/hdf5.h" ] && [ -f "$ONEK/lib/libhdf5.a" ] || { echo "HATA: kurulum eksik ($ONEK)" >&2; exit 1; }
echo "hdf5 $HDF5_VER zlib $ZLIB_VER hedef $HEDEF" > "$ONEK/OSCAR_HDF5_SURUM"
echo "Tamam: $ONEK"
