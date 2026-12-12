#!/usr/bin/env bash
# wb_guncelle_hazirla.sh <depo koku> <MitCad tasinabilir klasoru (cmake --install)> <cikti klasoru>
# Workbench guncelleme kurulumunun yukunu <cikti>/pkg altina toplar: workbench/, docs/ (testsiz),
# bilesenler/polymesher (pm_guncelle_hazirla.sh ile ayni secim) ve bilesenler/mitcad/uygulama (MitCad).
set -euo pipefail
D=$(cd "$1" && pwd); M=$(cd "$2" && pwd); mkdir -p "$3"; O=$(cd "$3" && pwd)/pkg
rm -rf "$O"; mkdir -p "$O/bilesenler/polymesher" "$O/bilesenler/mitcad/uygulama"
kopyala() {  # kopyala <kaynak alt klasor> : __pycache__/pyc/tests disinda her sey
  (cd "$D" && find "$1" -type f ! -path '*__pycache__*' ! -name '*.pyc' ! -path '*/tests/*' -print0 | xargs -0 -I{} cp --parents {} "$O/")
}
for a in workbench docs; do kopyala "$a"; done
K="$D/bilesenler/polymesher"
find "$K" -maxdepth 1 -type f ! -name '*.log' ! -name '*.bak' ! -name 'EXE_YENILE' -exec cp {} "$O/bilesenler/polymesher/" \;
for a in pmgui scdoc_cad tools docs; do
  [ -d "$K/$a" ] && (cd "$K" && find "$a" -type f ! -path '*__pycache__*' ! -name '*.pyc' -print0 | xargs -0 -I{} cp --parents {} "$O/bilesenler/polymesher/")
done
grep -q PM_MIMESH_GMSHSIZ_1 "$O/bilesenler/polymesher/polyMesher.exe" || { echo "HATA: polyMesher.exe MiMesh icermiyor"; exit 1; }
cp -r "$M"/. "$O/bilesenler/mitcad/uygulama/"
[ -f "$O/bilesenler/mitcad/uygulama/bin/mitcad-cli.exe" ] || { echo "HATA: MitCad bin/mitcad-cli.exe yok"; exit 1; }
[ -f "$D/bilesenler/mitcad/OKUBENI_MIHAD.md" ] && cp "$D/bilesenler/mitcad/OKUBENI_MIHAD.md" "$O/bilesenler/mitcad/"
du -sh "$O"/* "$O"/bilesenler/*; find "$O" -type f | wc -l
