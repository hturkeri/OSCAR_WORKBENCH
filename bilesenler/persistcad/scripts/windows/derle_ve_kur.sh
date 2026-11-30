#!/usr/bin/env bash
# persistCAD'i BU klasördeki (Workbench'e gömülü bilesenler/persistcad) kaynaktan MSYS2 CLANG64 ile derler ve
# exe'leri bin/'e kurar. derle_ve_kur.bat ve Workbench "Araçlar > Bileşenleri Derle ve Güncelle" çağırır.
#   * build-clang64/ yoksa yapılandırır (Release, testler kapalı; isteğe bağlı OCR/PDF bağımlılıkları yoksa kapanır)
#   * yalnız değişen dosyalar derlenir (ninja, artımlı)
#   * persistcad, persistcad_runner, pc_mkapp, pc_kesit, pc_drawing_cli -> bin/
#   * exe'lerin bağlı olduğu CLANG64 DLL'leri bin/'dekilerden farklıysa yenilenir (exe ile DLL aynı sürüm olsun)
# Çalışma klasörü: bilesenler/persistcad (betik kendisi oraya geçer).
set -eo pipefail
if [ ! -f CMakeLists.txt ] || [ ! -d src/designer ]; then   # .bat already starts in bilesenler/persistcad
  cd "$(dirname "$(cygpath -u "$0" 2>/dev/null || echo "$0")")/../.."
fi
export PATH=${MINGW_PREFIX:-/clang64}/bin:$PATH
ENVN=$(echo "${MSYSTEM:-CLANG64}" | tr A-Z a-z)
B=build-$ENVN
export CC=${CC:-$( [ "$ENVN" = clang64 ] && echo clang || echo gcc )} CXX=${CXX:-$( [ "$ENVN" = clang64 ] && echo clang++ || echo g++ )}
for t in cmake ninja; do
  command -v $t >/dev/null || { echo "HATA: '$t' yok. Önce scripts/windows/1_kurulum.bat ile MSYS2 paketlerini kurun."; exit 3; }
done
if [ ! -f "$B/build.ninja" ]; then
  echo "[$(date)] cmake yapılandırma ($B)"
  cmake -S . -B "$B" -G Ninja -DCMAKE_BUILD_TYPE=Release -DPC_BUILD_TESTS=OFF
fi
TARGETS=""
for t in persistcad persistcad_runner pc_mkapp pc_kesit pc_drawing_cli; do
  ninja -C "$B" -t query "$t" >/dev/null 2>&1 && TARGETS="$TARGETS $t"
done
echo "[$(date)] ninja:$TARGETS"
ninja -C "$B" $TARGETS
mkdir -p bin
EXE=""; [ -f "$B/bin/persistcad_runner.exe" ] && EXE=.exe
for t in $TARGETS; do
  if [ -f "$B/bin/$t$EXE" ]; then
    cp -f "$B/bin/$t$EXE" "bin/$t$EXE" || { echo "HATA: bin/$t$EXE yazılamadı (persistCAD açık mı?)"; exit 4; }
    echo "kuruldu: bin/$t$EXE"
  fi
done
if command -v ntldd >/dev/null 2>&1; then
  n=0
  for f in $(for t in $TARGETS; do [ -f "bin/$t$EXE" ] && ntldd -R "bin/$t$EXE" 2>/dev/null; done \
             | grep -iE 'clang64|ucrt64' | sed -E 's/.*=> (.*) \(0x.*/\1/' | tr '\\' '/' | sort -u); do
    u=$(cygpath -u "$f" 2>/dev/null || echo "$f"); d="bin/$(basename "$u")"
    [ -f "$u" ] || continue
    if ! cmp -s "$u" "$d"; then cp -f "$u" "$d" && n=$((n+1)); fi
  done
  echo "DLL yenilendi: $n"
fi
echo "[$(date)] persistCAD derlendi ve bin/'e kuruldu."
