#!/usr/bin/env bash
# OSCAR Private — OP-B1 testi: bölgeli ön ayrıştırma (`oscar_private [vaka.json] --decompose N --regions bolgeler.json`).
# Kullanım: bash tests/decomp_regions_testi.sh [--catal <polyMesh>] [--parts 4,8,16] [--openfoam-yok] [--rss-yok]
#   1. decomp_regions_test (src/ ağacındaki *.cpp, main.cpp hariç) -O2 -Wall -Wextra ile derlenir (0 uyarı şart)
#   2. tests/bolge_uret.py: kutu (hex, poli) ve (varsa) çatal ağı düzlem / θ kesimiyle 2/3/5 bölgeye bölünür (örnek sırası
#      karıştırılmış, öteleme/dönme dönüşümlü bölgeler dahil); sektör ağı 4 ve 12 dönel örnekle (kapalı halka) ve 5x30° (açık)
#      manifestlenir. Her manifest için bağımsız birleştirici (bolge_uret.py birlestir) global numaralamalı tek parça ağı yazar.
#   3. (a) bayt: --regions çıktısı = birleştirilmiş ağın decompose()+writeProcessorMeshes çıktısı (AYNI hücre->parça), tüm
#      processor*/constant/polyMesh dosyaları BAYT AYNI; ayrıca checkDecomposition + hücre C/V bit aynı.
#      tek: 1 örnekli manifest = --decompose aracı (decomposePolyMesh) çıktısı, bayt aynı ve aynı bölümleme.
#   4. (c) cozum: bölgeli ve tek parça processor dizinlerinden ParContext + Solver::run (laminer kanal) -> U, p BİT AYNI.
#   5. (b, e) OpenFOAM varsa: her çıktı kökünde `mpirun -np P checkMesh -parallel` -> "Mesh OK" ve hücre sayısı.
#   6. (d) tepe RSS: aynı global ağın tek parça (--decompose) ve 2/4/8 bölgeli / 12 dönel örnekli ayrıştırması (VmHWM).
# Ortam: OP_RG_OUT çıktı dizini (varsayılan $HOME/op_build_opb1; OP/ DIŞINDA), CXX. Kaynağı DEĞİŞTİRMEZ.
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${OP_RG_OUT:-$HOME/op_build_opb1}"
CXX="${CXX:-g++}"
CATAL=""; PARTS="4,8,16"; OF=1; RSS=1
while [ $# -gt 0 ]; do
  case "$1" in
    --catal) CATAL="$2"; shift 2;;
    --parts) PARTS="$2"; shift 2;;
    --openfoam-yok) OF=0; shift;;
    --rss-yok) RSS=0; shift;;
    -h|--help) sed -n 2,17p "${BASH_SOURCE[0]}"; exit 0;;
    *) echo "bilinmeyen argüman: $1"; exit 2;;
  esac
done
case "$(realpath -m "$OUT")/" in "$DIR"/*) echo "HATA: çıktı dizini kaynak klasörünün içinde" >&2; exit 2;; esac
mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"
FAIL=0; SATIR=()
sonuc() { SATIR+=("$1|$2|$3"); [ "$2" = "GEÇTİ" ] || FAIL=$((FAIL+1)); }
SRCS=$(find "$DIR/src" -name '*.cpp' ! -name main.cpp | LC_ALL=C sort)
T="$OUT/decomp_regions_test"
# shellcheck disable=SC2086
$CXX -std=c++17 -O2 -Wall -Wextra -pthread -I"$DIR/src" "$DIR/tests/decomp_regions_test_main.cpp" $SRCS -o "$T" >"$OUT/derle.log" 2>&1 \
  || { cat "$OUT/derle.log"; echo "DERLEME BAŞARISIZ"; exit 1; }
NW=$(grep -c "warning:" "$OUT/derle.log"); echo "decomp_regions_test derlendi, uyarı: $NW"; [ "$NW" -eq 0 ] || { cat "$OUT/derle.log"; exit 1; }
python3 -c "import numpy" 2>/dev/null || { echo "numpy yok: test üreteci çalışamaz"; exit 1; }
U="python3 -B $DIR/tests/bolge_uret.py"
A="$OUT/agl"; rm -rf "$A" "$OUT/k"; mkdir -p "$A" "$OUT/k"
$U kutu --cikti "$A/hex/constant/polyMesh" --hex 40 12 12 >/dev/null || exit 1
$U kutu --cikti "$A/poli/constant/polyMesh" --poli 24 8 8 >/dev/null || exit 1

# ad | kaynak | K | kesim+seçenekler
VAKALAR=(
  "hex_d2|$A/hex|2|--kesim duzlem --eksen x"
  "poli_d3|$A/poli|3|--kesim duzlem --eksen x --sira 2,0,1"
  "poli_t5|$A/poli|5|--kesim teta --eksen x --merkez 0.3 0.05 0.05 --sira 4,2,0,3,1 --oteleme --donme"
)
if [ -n "$CATAL" ]; then
  VAKALAR+=("catal_d2|$CATAL|2|--kesim duzlem --eksen x"
            "catal_d3|$CATAL|3|--kesim duzlem --eksen z --sira 1,2,0"
            "catal_d5|$CATAL|5|--kesim duzlem --eksen x --oteleme"
            "catal_t2|$CATAL|2|--kesim teta --eksen x --merkez 0 0 0"
            "catal_t3|$CATAL|3|--kesim teta --eksen x --merkez 0 0 0 --donme"
            "catal_t5|$CATAL|5|--kesim teta --eksen x --merkez 0 0 0 --sira 3,1,4,0,2 --oteleme --donme")
fi
for v in "${VAKALAR[@]}"; do
  IFS='|' read -r ad src K sec <<<"$v"
  # shellcheck disable=SC2086
  $U bol --ag "$src" --cikti "$A/$ad" --bolge "$K" $sec >/dev/null && $U birlestir --manifest "$A/$ad/bolgeler.json" \
     --cikti "$A/$ad/birlesik/constant/polyMesh" >/dev/null || { sonuc "üretim $ad" KALDI "-"; continue; }
done
for s in "4|90|6 8 10" "12|30|6 8 10" "5|30|4 6 5"; do
  IFS='|' read -r N aci n <<<"$s"; ad="sektor${N}x${aci}"
  # shellcheck disable=SC2086
  $U sektor --cikti "$A/$ad" --kopya "$N" --aci "$aci" --n $n >/dev/null && $U birlestir --manifest "$A/$ad/bolgeler.json" \
     --cikti "$A/$ad/birlesik/constant/polyMesh" >/dev/null || sonuc "üretim $ad" KALDI "-"
done

echo "== (a) bayt-aynılık"
IFS=',' read -r -a PL <<<"$PARTS"
for d in "$A"/*/bolgeler.json; do
  ad=$(basename "$(dirname "$d")"); nInst=$(python3 -c "import json,sys;print(len(json.load(open(sys.argv[1]))['instances']))" "$d")
  for P in "${PL[@]}"; do
    PP=$P; [ "$PP" -lt "$nInst" ] && PP=$nInst
    o="$OUT/k/${ad}_P$PP"; [ -d "$o" ] && continue
    if "$T" bayt --manifest "$d" --merged "$A/$ad/birlesik/constant/polyMesh" --parts "$PP" --out "$o" --quiet 1 >"$o.log" 2>&1; then
      sonuc "bayt $ad P=$PP" GEÇTİ "$(grep -m1 '^BAYT' "$o.log" | cut -d: -f2 | cut -c1-60)"
    else sonuc "bayt $ad P=$PP" KALDI "$(grep -m1 -E '^BAYT|HATA|FARK|KALDI' "$o.log" | cut -c1-90)"; fi
  done
done
for m in poli${CATAL:+ catal}; do
  src="$A/poli"; [ "$m" = catal ] && src="$CATAL"
  for P in 4 8; do
    o="$OUT/k/tek_${m}_P$P"
    if "$T" tek --mesh "$src" --parts $P --out "$o" --quiet 1 >"$o.log" 2>&1; then sonuc "tek $m P=$P (= --decompose)" GEÇTİ "$(tail -1 "$o.log" | cut -c1-70)"
    else sonuc "tek $m P=$P" KALDI "$(tail -1 "$o.log" | cut -c1-90)"; fi
  done
done

echo "== (c) çözüm (laminer kanal)"
cat > "$OUT/kanal.json" <<EOF
{"schema": "oscar-private-case/1",
 "mesh": {"type": "polyMesh", "path": "$A/hex_d2/birlesik/constant/polyMesh"},
 "physics": {"flow": true}, "fluid": {"rho": 1.0, "mu": 0.01},
 "boundaries": {"inlet": {"type": "velocity-inlet", "velocity_magnitude": 0.1},
                "outlet": {"type": "pressure-outlet", "pressure": 0}, "walls": {"type": "wall"}},
 "initial": {"velocity": [0.1, 0, 0]}, "control": {"iterations": 40, "log_interval": 1000},
 "output": {"dir": "$OUT/kanal_out"}}
EOF
for P in 4 8; do
  o="$OUT/k/hex_d2_P$P"
  if "$T" cozum --case "$OUT/kanal.json" --reg "$o/reg" --ref "$o/ref" --parts $P --iters 40 >"$o.cozum.log" 2>&1; then
    sonuc "çözüm hex_d2 P=$P" GEÇTİ "$(grep -m1 '^COZUM' "$o.cozum.log" | cut -d: -f2- | cut -c1-110)"
  else sonuc "çözüm hex_d2 P=$P" KALDI "$(grep -m1 -E '^COZUM|HATA' "$o.cozum.log" | cut -c1-110)"; fi
done

if [ $OF -eq 1 ] && [ -f /usr/share/openfoam/etc/bashrc ] && command -v mpirun >/dev/null; then
  echo "== (b, e) OpenFOAM checkMesh -parallel"
  for o in "$OUT"/k/*_P*/; do
    o=${o%/}; ad=$(basename "$o"); case "$ad" in tek_*) continue;; esac
    R="$o/reg"; P=$(ls -d "$R"/processor* | wc -l)
    mkdir -p "$R/system"
    printf 'FoamFile { version 2.0; format ascii; class dictionary; object controlDict; }\napplication checkMesh; startFrom startTime; startTime 0; stopAt endTime; endTime 1; deltaT 1; writeControl timeStep; writeInterval 1;\n' >"$R/system/controlDict"
    printf 'FoamFile { version 2.0; format ascii; class dictionary; object fvSchemes; }\nddtSchemes { default steadyState; } gradSchemes { default Gauss linear; } divSchemes { default none; } laplacianSchemes { default Gauss linear corrected; } interpolationSchemes { default linear; } snGradSchemes { default corrected; }\n' >"$R/system/fvSchemes"
    printf 'FoamFile { version 2.0; format ascii; class dictionary; object fvSolution; }\n' >"$R/system/fvSolution"
    printf 'FoamFile { version 2.0; format ascii; class dictionary; object decomposeParDict; }\nnumberOfSubdomains %d; method scotch;\n' "$P" >"$R/system/decomposeParDict"
    NC=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['global']['nCells'])" "$R/decomp.json")
    ( set +u; cd "$R" && source /usr/share/openfoam/etc/bashrc >/dev/null 2>&1; \
      timeout 170 mpirun --allow-run-as-root --oversubscribe -np "$P" checkMesh -parallel >"$o.checkMesh.log" 2>&1 )
    c=$(grep -m1 -E '^ +cells:' "$o.checkMesh.log" | awk '{print $2}')
    if grep -q "^Mesh OK" "$o.checkMesh.log" && [ "$c" = "$NC" ]; then sonuc "checkMesh -parallel $ad" GEÇTİ "Mesh OK, $c hücre, P=$P"
    else sonuc "checkMesh -parallel $ad" KALDI "$(grep -m1 -E 'Failed|FATAL|\*\*\*' "$o.checkMesh.log" | cut -c1-80) hücre $c/$NC"; fi
  done
else
  echo "  (OpenFOAM/mpirun yok ya da --openfoam-yok: checkMesh atlandı)"
fi

if [ $RSS -eq 1 ]; then
  echo "== (d) tepe bellek (VmHWM)"
  R="$OUT/rss"; rm -rf "$R"; mkdir -p "$R"
  $U kutu --cikti "$R/buyuk/constant/polyMesh" --poli 120 20 20 >/dev/null
  "$T" rss-tek --mesh "$R/buyuk" --parts 16 --threads 1 --out "$R/o_tek" | tee -a "$R/rss.log"
  for K in 2 4 8; do
    $U bol --ag "$R/buyuk" --cikti "$R/b$K" --bolge "$K" --kesim duzlem --eksen x >/dev/null
    "$T" rss --manifest "$R/b$K/bolgeler.json" --parts 16 --threads 1 --out "$R/o_b$K" | sed "s/^RSS bolgeli/RSS bolgeli_K$K/" | tee -a "$R/rss.log"
  done
  $U sektor --cikti "$R/s12" --kopya 12 --n 40 60 50 >/dev/null
  $U birlestir --manifest "$R/s12/bolgeler.json" --cikti "$R/s12b/constant/polyMesh" >/dev/null
  "$T" rss-tek --mesh "$R/s12b" --parts 24 --threads 1 --out "$R/o_s12tek" | sed "s/^RSS tek/RSS tek_halka/" | tee -a "$R/rss.log"
  "$T" rss --manifest "$R/s12/bolgeler.json" --parts 24 --threads 1 --out "$R/o_s12" | sed "s/^RSS bolgeli/RSS sektor_x12/" | tee -a "$R/rss.log"
  T1=$(awk '/^RSS tek /{print $6}' "$R/rss.log"); B8=$(awk '/^RSS bolgeli_K8 /{print $6}' "$R/rss.log")
  H1=$(awk '/^RSS tek_halka /{print $6}' "$R/rss.log"); H12=$(awk '/^RSS sektor_x12 /{print $6}' "$R/rss.log")
  if [ -n "$H1" ] && [ -n "$H12" ] && [ "$H12" -lt "$H1" ]; then sonuc "RSS 12 dönel örnek < tek parça halka" GEÇTİ "$H12 kB < $H1 kB"
  else sonuc "RSS 12 dönel örnek < tek parça halka" KALDI "$H12 / $H1"; fi
  if [ -n "$T1" ] && [ -n "$B8" ] && [ "$B8" -lt "$T1" ]; then sonuc "RSS 8 bölge < tek parça" GEÇTİ "$B8 kB < $T1 kB"
  else sonuc "RSS 8 bölge < tek parça" KALDI "$B8 / $T1"; fi
fi

echo; echo "== ÖZET"
for s in "${SATIR[@]}"; do IFS='|' read -r a b c <<<"$s"; printf "  %-42s %-7s %s\n" "$a" "$b" "$c"; done
echo "Toplam: ${#SATIR[@]} satır, KALDI: $FAIL"
[ $FAIL -eq 0 ]
