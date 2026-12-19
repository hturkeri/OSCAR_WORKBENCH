#!/usr/bin/env bash
# pm_guncelle_hazirla.sh <depo koku> <cikti klasoru>: polyMesher guncelleme kurulumunun yukunu (pkg_pm/) hazirlar.
# Secim paket_hazirla.py grup_polymesher ile ayni mantik, ama ornek/, run/, bench/, tests/ yok (guncelleme kucuk kalsin).
set -euo pipefail
K=$1/bilesenler/polymesher; O=$2/pkg_pm
rm -rf "$O"; mkdir -p "$O"
find "$K" -maxdepth 1 -type f ! -name '*.log' ! -name '*.bak' ! -name 'polyMesher_v33.4_yedek.exe' ! -name 'EXE_YENILE' -exec cp {} "$O/" \;
for a in pmgui scdoc_cad tools docs mimesh; do
  [ -d "$K/$a" ] && (cd "$K" && find "$a" -type f ! -path '*__pycache__*' ! -name '*.pyc' -print0 | xargs -0 -I{} cp --parents {} "$O/")
done
grep -q PM_MIMESH_GMSHSIZ_1 "$O/polyMesher.exe" || { echo "HATA: polyMesher.exe MiMesh icermiyor"; exit 1; }
du -sh "$O"; find "$O" -type f | wc -l
