#!/bin/sh
# Verification matrix of the saved surface mesh (docs/yuzey_yeniden_kullanim.md).  From the repository root:
#   sh tools/yuzey_yeniden_matris.sh [quick|sahip|buyuk|all] [md file]
# Every line: A (full run) vs B (surface saved by S, loaded by B): files byte for byte + log result lines, and the
# expected re-use decision (--bekle).  Exit status: number of failing lines.
set -u
part=${1:-quick}
md=${2:-/tmp/yuzey_yeniden_matris.md}
T="python3 tools/yuzey_yeniden_karsilastir.py --is-dizini /tmp/yy_matris --md $md"
fail=0
r() { echo "== $*"; $T "$@" || fail=$((fail + 1)); }
if [ ! -f "$md" ]; then
    echo "| durum | ayar | karar | neden | SURFACE A s | SURFACE B s | duvar A s | duvar B s | CPU A s | CPU B s | RSS A MB | RSS B MB | tekrar | sonuc |" > "$md"
    echo "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|" >> "$md"
fi
K=run/kutu.cfg
BOIFILE=$(pwd)/run/accept/kutu.step
if [ "$part" = quick ] || [ "$part" = all ]; then
    # positive: same settings -> re-used, identical
    r --durum $K --kayit-etkisi
    r --durum run/new3ar.cfg --durum run/new4.cfg --durum run/sec.cfg
    r --durum $K --ayar "faceSizing local; surfaceGrowth 1.2"
    r --durum $K --ayar "featureEdges wall; surfaceImprove on"
    r --durum $K --ayar "boi 5 2 2 15 10 10 0.3"
    r --durum $K --ayar "boiBody file \"$BOIFILE\" 0.4"
    r --durum $K --ayar "gapCells 3"
    r --durum $K --ayar=-layers
    r --durum $K --ayar "layerMethod legacy"
    r --durum $K --ayar "tetAlgorithm delaunay"
    r --durum $K --ayar "faceSizing uniform"
    r --durum $K --ayar "faceSizing graded"
    r --durum $K --ayar "surfaceCurvature on; narrowFaceCells 2"
    r --durum $K --ayar "maxCellSize 0.8"
    r --durum $K --is-parcacigi 1
    r --durum $K --is-parcacigi 2
    r --durum $K --is-parcacigi 4
    r --durum $K --yuzey-is-parcacigi 1 --is-parcacigi 4
    r --durum $K --gui-yuzey
    # only volume / BL settings differ between the save and the load: re-used, identical to a fresh run
    r --durum $K --hacim-ayar "layers n 2 growth 1.2 transition 0.272 patches walls"
    r --durum $K --hacim-ayar "capSeed off"
    r --durum $K --hacim-ayar "maxNonOrtho 65"
    r --durum $K --hacim-ayar "tetAlgorithm delaunay"
    # negative: a surface setting differs -> meshed again, identical to a fresh run with the run's own settings
    r --durum $K --yuzey-ayar "minSize 0.05" --bekle hayir
    r --durum $K --yuzey-ayar "curvatureAngle 12" --bekle hayir
    r --durum $K --ayar "patch giris type inlet faces 1" --yuzey-ayar "patch giris type inlet faces 1 2" --bekle hayir
    r --durum $K --yuzey-ayar "scale 0.01" --bekle hayir
    r --durum $K --yuzey-ayar "surfaceImprove on" --bekle hayir
    r --durum $K --yuzey-ayar "tetThreads 2" --bekle hayir
    r --durum $K --geometri-degistir --bekle hayir
    # damaged / missing file
    r --durum $K --bozma kes --bekle hayir
    r --durum $K --bozma boz --bekle hayir
    r --durum $K --bozma sil --bekle hayir
    r --durum $K --bozma bos --bekle hayir
    # another executable (one byte appended to a copy)
    cp ./polyMesher /tmp/yy_matris_ikili && printf 'x' >> /tmp/yy_matris_ikili
    r --durum $K --yuzey-ikili /tmp/yy_matris_ikili --bekle hayir
    rm -f /tmp/yy_matris_ikili
fi
if [ "$part" = sahip ] || [ "$part" = all ]; then
    r --durum run/sahip/mesh.cfg --gui-yuzey --tekrar 3
    r --durum run/sahip/hxt.cfg --gui-yuzey
fi
if [ "$part" = buyuk ] || [ "$part" = all ]; then
    r --durum run/buyuk.cfg --tekrar 3
fi
echo "matris: $fail basarisiz satir; tablo: $md"
exit $fail
