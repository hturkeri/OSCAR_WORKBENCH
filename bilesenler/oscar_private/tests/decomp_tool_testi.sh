#!/usr/bin/env bash
# OSCAR Private — İP-8d2 testi: ön ayrıştırma aracı (`oscar_private vaka.json --decompose N [--method] [--threads]`).
# Kullanım: bash tests/decomp_tool_testi.sh [--catal <polyMesh|vaka dizini>] [--parts 2,4,8,64] [--methods rcb,graph]
#                                          [--threads 1,2,4] [--hucre N] [--openfoam-yok]
#   1. decomp_tool_test (src/ ağacındaki *.cpp, main.cpp hariç) ve oscar_private -O2 -Wall -Wextra ile derlenir (0 uyarı şart)
#   2. tests/ag_uret.py ile hex ve poli ağları (--hucre, varsayılan 50000) üretilir (numpy yoksa atlanır)
#   3. decomp_tool_test: (çatal), hex, poli, kutu (par_kanal3b) x P x yöntem: araç çıktısı = decompose()+writeProcessorMeshes
#      (BAYT AYNI), hücre->parça ataması = bellek içi partition, readProcessorMesh + syncProcFaceGeometry (sıfır fark) +
#      checkDecomposition, T listesi için bayt aynı; girdi biçimi çeşitleri (label=64, ascii, 64 bit indis); hata yolları
#   4. Komut satırı: --decompose 4 (par_kanal3b) -> tests/par_simple.py ayristirma_denetle (bağımsız denetleyici);
#      hata yolları (mevcut processor dizini, geçersiz N/yöntem/T, bilinmeyen bayrak, eksik değer, olmayan vaka) çıkış != 0
#   5. (OpenFOAM varsa) kopyada reconstructParMesh -constant -> checkMesh "Mesh OK", sayılar global ağla birebir, hacimler
#      bağıl <= 1e-12; pyvista varsa POpenFOAMReader (case_type=decomposed) parçalı vakayı açar, hücre sayısı = global.
# Ortam: OP_DT_OUT çıktı dizini (varsayılan $HOME/op_build_ip8d2; OP/ DIŞINDA), CXX. Kaynağı DEĞİŞTİRMEZ.
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${OP_DT_OUT:-$HOME/op_build_ip8d2}"
CXX="${CXX:-g++}"
CATAL=""; PARTS="2,4,8,64"; METHODS="rcb,graph"; THREADS="1,2,4"; HUCRE=50000; OF=1
while [ $# -gt 0 ]; do
  case "$1" in
    --catal) CATAL="$2"; shift 2;;
    --parts) PARTS="$2"; shift 2;;
    --methods) METHODS="$2"; shift 2;;
    --threads) THREADS="$2"; shift 2;;
    --hucre) HUCRE="$2"; shift 2;;
    --openfoam-yok) OF=0; shift;;
    -h|--help) sed -n 2,16p "${BASH_SOURCE[0]}"; exit 0;;
    *) echo "bilinmeyen argüman: $1"; exit 2;;
  esac
done
case "$(realpath -m "$OUT")/" in "$DIR"/*) echo "HATA: çıktı dizini kaynak klasörünün içinde" >&2; exit 2;; esac
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
FAIL=0
SRCS=$(find "$DIR/src" -name '*.cpp' ! -name main.cpp | LC_ALL=C sort)
T="$OUT/decomp_tool_test"; B="$OUT/oscar_private"
# shellcheck disable=SC2086
$CXX -std=c++17 -O2 -Wall -Wextra -pthread -I"$DIR/src" "$DIR/tests/decomp_tool_test_main.cpp" $SRCS -o "$T" >"$OUT/derle_test.log" 2>&1 \
  || { cat "$OUT/derle_test.log"; echo "DERLEME BAŞARISIZ (test)"; exit 1; }
$CXX -std=c++17 -O2 -Wall -Wextra -pthread -I"$DIR/src" $(find "$DIR/src" -name '*.cpp' | LC_ALL=C sort) -o "$B" >"$OUT/derle.log" 2>&1 \
  || { cat "$OUT/derle.log"; echo "DERLEME BAŞARISIZ (oscar_private)"; exit 1; }
NW=$(cat "$OUT/derle_test.log" "$OUT/derle.log" | grep -c "warning:")
echo "decomp_tool_test + oscar_private derlendi, uyarı: $NW"; [ "$NW" -eq 0 ] || { cat "$OUT/derle_test.log" "$OUT/derle.log"; exit 1; }

V="$OUT/vakalar"; rm -rf "$V" "$OUT/agl"; mkdir -p "$V" "$OUT/agl"
ARGS=(--out "$V" --parts "$PARTS" --methods "$METHODS" --threads "$THREADS" --json "$OUT/decomp_tool_sonuc.json")
declare -A GLOBAL   # ad -> global polyMesh (OpenFOAM karşılaştırması)
if [ -n "$CATAL" ]; then ARGS+=(--mesh "catal=$CATAL"); GLOBAL[catal]="$CATAL"; fi
if python3 -c "import numpy" 2>/dev/null; then
  for t in hex poli; do
    python3 -B "$DIR/tests/ag_uret.py" $t --cikti "$OUT/agl/$t" --hucre "$HUCRE" --bicim binary | tail -1 || FAIL=1
    ARGS+=(--mesh "$t=$OUT/agl/$t"); GLOBAL[$t]="$OUT/agl/$t"
  done
else
  echo "  (numpy yok: hex/poli ağları atlandı)"
fi
cp "$DIR/tests/cases/par_kanal3b.json" "$OUT/agl/kutu.json"
ARGS+=(--case "kutu=$OUT/agl/kutu.json")
"$T" "${ARGS[@]}" || FAIL=1

echo "== komut satırı"
C="$OUT/cli"; rm -rf "$C"; mkdir -p "$C/ok"
cp "$DIR/tests/cases/par_kanal3b.json" "$C/ok/par_kanal3b.json"
if "$B" "$C/ok/par_kanal3b.json" --decompose 4 --method rcb --threads 2 >"$C/ok.log" 2>&1; then
  echo "  --decompose 4: çıkış 0 ($(grep -m1 'AYRIŞTIRMA TAMAM' "$C/ok.log" | cut -c1-90))"
  python3 -B - "$DIR/tests" "$C/ok/par_kanal3b.json" "$B" <<'PY' || FAIL=1
import os, sys
sys.path.insert(0, sys.argv[1])
import par_simple as S
vj, B = sys.argv[2], sys.argv[3]
o = S.Ortam(B, os.path.dirname(vj), None, None)
n = S.hucre_sayisi(o, vj)
ok = S.ayristirma_denetle("uctan-uca", "par_kanal3b", vj, 4, n or -1)
kaldi = [r for r in S.SONUC if r[5] == "KALDI"]
print("  par_simple.ayristirma_denetle (%d hücre): %d satır, KALDI %d" % (n or -1, len(S.SONUC), len(kaldi)))
for r in kaldi: print("    KALDI:", r)
sys.exit(0 if ok and not kaldi else 1)
PY
else
  cat "$C/ok.log"; echo "  [HATA] --decompose 4 başarısız"; FAIL=1
fi
hata() {   # hata <ad> <beklenen çıkış> <ileti anahtarı> komut...
  local ad="$1" bek="$2" key="$3"; shift 3
  "$@" >"$C/h.log" 2>&1; local rc=$?
  if [ "$rc" -eq "$bek" ] && grep -q "HATA" "$C/h.log" && grep -qi -- "$key" "$C/h.log"; then
    echo "  $ad: çıkış $rc -> $(grep -m1 HATA "$C/h.log" | cut -c1-110)"
  else
    echo "  [HATA] $ad: çıkış $rc (beklenen $bek), ileti: $(head -2 "$C/h.log" | tr '\n' ' ')"; FAIL=1
  fi
}
hata "mevcut processor dizini" 1 "processor" "$B" "$C/ok/par_kanal3b.json" --decompose 2
hata "--decompose 0" 2 "decompose" "$B" "$C/ok/par_kanal3b.json" --decompose 0
hata "--decompose iki" 2 "decompose" "$B" "$C/ok/par_kanal3b.json" --decompose iki
hata "--decompose değersiz" 2 "decompose" "$B" "$C/ok/par_kanal3b.json" --decompose
hata "--method xyz" 2 "method" "$B" "$C/ok/par_kanal3b.json" --decompose 2 --method xyz
hata "--threads 0" 2 "threads" "$B" "$C/ok/par_kanal3b.json" --decompose 2 --threads 0
hata "bilinmeyen bayrak" 2 "bilinmeyen" "$B" "$C/ok/par_kanal3b.json" --decompose 2 --np 2
hata "olmayan vaka" 1 "yok.json" "$B" "$C/yok.json" --decompose 2
hata "vaka dosyası yok" 2 "vaka" "$B" --decompose 2
"$B" --help | grep -q -- "--decompose N" && echo "  --help: --decompose satırı var" || { echo "  [HATA] --help'te --decompose yok"; FAIL=1; }

if [ "$OF" -eq 1 ]; then
  rc="${FOAM_BASHRC:-/usr/share/openfoam/etc/bashrc}"
  # shellcheck disable=SC1090
  set +u; [ -f "$rc" ] && source "$rc" >/dev/null 2>&1; set -u
  if ! command -v reconstructParMesh >/dev/null; then
    echo "  (OpenFOAM yok: reconstructParMesh/checkMesh denetimi atlandı)"
  else
    echo "== OpenFOAM ($(command -v reconstructParMesh)) + pyvista ile açılış"
    sysdir() {
      mkdir -p "$1/system"
      printf 'FoamFile { version 2.0; format ascii; class dictionary; object controlDict; }\napplication checkMesh; startFrom startTime; startTime 0; stopAt endTime; endTime 1; deltaT 1; writeControl timeStep; writeInterval 1; writeFormat binary; writePrecision 17;\n' > "$1/system/controlDict"
      printf 'FoamFile { version 2.0; format ascii; class dictionary; object fvSchemes; }\nddtSchemes { default steadyState; } gradSchemes { default Gauss linear; } divSchemes { default none; } laplacianSchemes { default Gauss linear corrected; } interpolationSchemes { default linear; } snGradSchemes { default corrected; }\n' > "$1/system/fvSchemes"
      printf 'FoamFile { version 2.0; format ascii; class dictionary; object fvSolution; }\nsolvers { }\n' > "$1/system/fvSolution"
    }
    oz() { grep -E "^ +(points|faces|internal faces|cells): " "$1" | tr -s ' '; }
    vol() { sed -n 's/.*Min volume = \([^ ]*\)\. Max volume = \([^ ]*\)\. *Total volume = \([^ ]*\)\. .*/\1 \2 \3/p' "$1"; }
    HAVEPV=0; python3 -c "import pyvista" 2>/dev/null && HAVEPV=1
    printf "  %-22s %-12s %-10s %-24s %-10s\n" "vaka" "reconstruct" "checkMesh" "sayı/hacim = global" "pyvista"
    for ad in "${!GLOBAL[@]}"; do
      g="$OUT/of_${ad}_global"; rm -rf "$g"; mkdir -p "$g/constant"
      src="${GLOBAL[$ad]}"; [ -f "$src/faces" ] || src="$src/constant/polyMesh"
      cp -r "$src" "$g/constant/polyMesh"; sysdir "$g"; (cd "$g" && checkMesh >"$g/checkMesh.log" 2>&1)
      for v in "$V"/"$ad"_P*_T"${THREADS%%,*}"; do
        [ -d "$v" ] || continue
        k="$OUT/of_$(basename "$v")"; rm -rf "$k"; mkdir -p "$k"; cp -r "$v"/processor* "$k/"; sysdir "$k"
        r1=HATA; r2=HATA; r3=FARKLI; r4=atlandı
        if [ "$HAVEPV" -eq 1 ]; then
          touch "$k/vaka.foam"   # kökte constant/ yok: yalnız processor* okunur
          n=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['global']['nCells'])" "$v/decomp.json")
          python3 - "$k/vaka.foam" "$n" >/dev/null 2>&1 <<'PY' && r4=tamam || r4=HATA
import sys, pyvista as pv
r = pv.POpenFOAMReader(sys.argv[1])
r.case_type = "decomposed"
r.skip_zero_time = False
m = r.read()
assert m["internalMesh"].n_cells == int(sys.argv[2])
PY
          rm -f "$k/vaka.foam"
        fi
        (cd "$k" && reconstructParMesh -constant >"$k/reconstruct.log" 2>&1) && r1=tamam
        if [ "$r1" = tamam ]; then
          (cd "$k" && checkMesh >"$k/checkMesh.log" 2>&1)
          grep -q "^Mesh OK" "$k/checkMesh.log" && r2="Mesh OK"
          vok=$(python3 -c "import sys;a=list(map(float,sys.argv[1].split()));b=list(map(float,sys.argv[2].split()));print(int(len(a)==3 and len(b)==3 and all(abs(x-y)<=1e-12*abs(y) for x,y in zip(a,b))))" "$(vol "$k/checkMesh.log")" "$(vol "$g/checkMesh.log")")
          if [ -n "$(oz "$g/checkMesh.log")" ] && [ "$(oz "$k/checkMesh.log")" = "$(oz "$g/checkMesh.log")" ] && [ "$vok" = 1 ]; then r3=birebir; fi
        fi
        printf "  %-22s %-12s %-10s %-24s %-10s\n" "$(basename "$v")" "$r1" "$r2" "$r3" "$r4"
        if [ "$r1" != tamam ] || [ "$r3" != birebir ] || [ "$r4" = HATA ]; then FAIL=1; fi
        if [ "$r2" != "Mesh OK" ] && grep -q "^Mesh OK" "$g/checkMesh.log"; then FAIL=1; fi
      done
    done
  fi
fi
[ "$FAIL" -eq 0 ] && echo "decomp_tool_testi: GEÇTİ" || { echo "decomp_tool_testi: GEÇMEDİ"; exit 1; }
