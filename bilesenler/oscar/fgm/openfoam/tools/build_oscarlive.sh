#!/bin/bash
# oscarLive (canlı alan kanalı) kütüphanesini wmake kurmadan derler.
#
#   Windows DLL (çapraz derleme; gönderilen v2106 çalışma zamanına karşı bağlanır):
#     OF_SRC=/yol/OpenFOAM-v2106 MINGW_CXX=x86_64-w64-mingw32-g++-posix \
#       tools/build_oscarlive.sh windows ../../openfoam/bin /tmp/cikti
#   Linux .so (kurulu OpenFOAM kitaplıklarına karşı; OF_SRC aynı sürümün kaynağı):
#     OF_SRC=/yol/OpenFOAM-vXXXX tools/build_oscarlive.sh linux /usr/lib /tmp/cikti
#
# OF_SRC altında src/{OpenFOAM,OSspecific,finiteVolume,meshTools,surfMesh,fileFormats,sampling} yeterlidir;
# lnInclude klasörleri yoksa burada oluşturulur. Tam kurulu bir OpenFOAM ortamında bunun yerine
# `wmake libso src/oscarLive` (Allwmake) kullanılır.
#
# Gönderilen FGM DLL'leriyle aynı derleyici: MinGW-w64 GCC 9.3 (posix iş parçacıkları), -std=gnu++11.
set -euo pipefail
target=${1:?windows|linux}
libdir=$(cd "${2:?kitaplik klasoru}" && pwd)
out=${3:?cikti klasoru}
: "${OF_SRC:?OF_SRC=OpenFOAM kaynak kökü}"
here=$(cd "$(dirname "$0")/.." && pwd)
src="$here/src/oscarLive"
mkdir -p "$out"
os=POSIX; [[ $target == windows ]] && os=MSwindows
inc=()
for d in OpenFOAM "OSspecific/$os" finiteVolume meshTools surfMesh fileFormats sampling; do
    dir="$OF_SRC/src/$d"
    if [[ ! -d "$dir/lnInclude" ]]; then
        mkdir -p "$dir/lnInclude"
        find "$dir" -path "$dir/lnInclude" -prune -o \( -name '*.H' -o -name '*.C' \) -type f -print |
            while read -r f; do ln -sf "$f" "$dir/lnInclude/"; done
    fi
    inc+=("-I$dir/lnInclude")
done
version=$(basename "$OF_SRC" | sed -n 's/.*v\([0-9]\{4\}\).*/\1/p')
flags=(-m64 -Dlinux64 -DWM_ARCH_OPTION=64 -DWM_DP -DWM_LABEL_SIZE=32 "-DOPENFOAM=${version:-2106}"
       -Wall -Wextra -Wnon-virtual-dtor -Wno-unused-parameter -Wno-invalid-offsetof -Wno-attributes
       -Wno-unknown-pragmas -O2 -DNoRepository -ftemplate-depth-100 "${inc[@]}" "-I$src")
libs=(sampling surfMesh meshTools finiteVolume OpenFOAM)
if [[ $target == windows ]]; then
    cxx=${MINGW_CXX:-x86_64-w64-mingw32-g++-posix}
    args=()
    for l in "${libs[@]}" Pstream; do args+=("$libdir/lib$l.dll"); done
    "$cxx" -std=gnu++11 -pthread "${flags[@]}" -shared -Wl,--no-undefined -Wl,--enable-runtime-pseudo-reloc \
        -Wl,--enable-auto-import -Wl,--enable-auto-image-base -Wl,--strip-all \
        "$src/oscarLiveFields.C" -o "$out/liboscarLive.dll" "${args[@]}"
    echo "$out/liboscarLive.dll"
else
    args=("-L$libdir")
    for l in "${libs[@]}"; do args+=("-l$l"); done
    "${CXX:-g++}" -std=c++11 -fPIC "${flags[@]}" -shared "$src/oscarLiveFields.C" -o "$out/liboscarLive.so" "${args[@]}"
    echo "$out/liboscarLive.so"
fi
