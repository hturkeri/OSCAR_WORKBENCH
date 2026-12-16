#!/usr/bin/env bash
# MiMesh kapisi: her vaka 'mesher gmsh' ve 'mesher mimesh' ile kosulur (ikili PM_OCCT ile derlenmis olmali). MiMesh yolu
# Gmsh'siz cekirdektir (mimesh/mm_pure.hpp: Gmsh baslatilmaz). MiMesh yolu icin hata sayilanlar:
#   - gecerli ag yok (RESULT: mesh valid yok), Gmsh'siz cekirdek secilmedi, MiMesh yuz ya da tet aglamadi
#   - onarim oncesi sinir alti hucre ([STAGE] POLYQUALITY end sinir_alti_hucre=) Gmsh yolundakinden fazla
#   - periyodik vakada her cift icin 'conformal' satiri yok (tests/data/periyodik: eksen egrisi paylasan dilim, delikli
#     periyodik yuz, cift periyodik kanal, iki yuzlu periyodik yamalar, periyodik duzlemden duzleme refleks basamak
#     kenari katmansiz / katmanli (v33.9, basamakli_sektor[_bl]); uretici tests/data/periyodik/uret.py)
# Ayrica iki vakada gelistirme kipi (MIMESH_HIBRIT=1 + MIMESH_DEPO_DENETIM=1): MiMesh deposu (mimesh/mm_store.hpp) ayni
# cagrilarda Gmsh deposuyla ayni sonucu vermeli ('[MIMESH-DEPO] fark' yok).
# AUTOREPAIR suresi bilgi olarak yazilir (makineye bagli, hata sayilmaz).
# kullanim: tests/mimesh_kapi.sh <polyMesher ikilisi> <cikis_dizini> [vaka ...]   (polymesher kokunden)
set -u
BIN=$1; OUT=$2; shift 2
K=$(pwd); A=$K/run/accept
VAKALAR=${*:-"sektor boru kutu_silindir_bl_yok aralik_1x cad_dikis cad_dikis_dar keskin_kama keskin_kama_ar pasta delikli_kanal cift_periyodik parcali_sektor basamakli_sektor basamakli_sektor_bl"}
PER=$K/tests/data/periyodik
fail=0
val() { grep -m1 -oE "$2=[0-9.]+" "$1" | cut -d= -f2; }
printf "%-16s %-6s %8s %8s %9s %9s\n" vaka cekirdek sinir_alti onarim_s hucre sonuc
for v in $VAKALAR; do
  for m in gmsh mimesh; do
    d=$OUT/$v/$m; rm -rf "$d"; mkdir -p "$d"
    if [ "$v" = sektor ]; then cp ornek/sektor.cfg "$d/c.cfg"; cp ornek/sektor.step "$d/"; sed -i '/^output fluent/d' "$d/c.cfg"
    elif [ -f "$PER/$v.cfg" ]; then cp "$PER/$v.cfg" "$d/c.cfg"; cp "$PER/$(awk '$1=="geometry"{print $2}' "$PER/$v.cfg")" "$d/"; echo "output openfoam case" >> "$d/c.cfg"
    else cp "$A/$v.cfg" "$d/c.cfg"; cp "$A/$(awk '$1=="geometry"{print $2}' "$d/c.cfg")" "$d/"; fi
    echo "mesher $m" >> "$d/c.cfg"
    (cd "$d" && "$BIN" c.cfg > pm.log 2>&1) || true
    L=$d/pm.log
    sa=$(grep -m1 'POLYQUALITY end' "$L" | grep -oE 'sinir_alti_hucre=[0-9]+' | cut -d= -f2); sa=${sa:-0}
    rs=$(grep -m1 'AUTOREPAIR end' "$L" | grep -oE 'end [0-9.]+s' | grep -oE '[0-9.]+'); rs=${rs:--}
    hc=$(grep -oE 'cells [0-9]+$' "$L" | tail -1 | cut -d' ' -f2)
    ok=$(grep -q '^RESULT: mesh valid' "$L" && echo gecerli || echo GECERSIZ)
    printf "%-16s %-6s %8s %8s %9s %9s\n" "$v" "$m" "$sa" "$rs" "${hc:--}" "$ok"
    eval "sa_$m=$sa"
    if [ "$m" = mimesh ]; then
      grep -q "^\[MESHER\] cekirdek: mimesh (Gmsh kullanilmiyor)" "$L" || { echo "HATA $v: Gmsh'siz cekirdek secilmedi"; fail=1; }
      [ "$ok" = gecerli ] || { echo "HATA $v: MiMesh yolu gecerli ag vermedi"; tail -20 "$L"; fail=1; }
      grep -q '^\[MIMESH\] 2B: [1-9]' "$L" || { echo "HATA $v: MiMesh yuz aglamadi"; fail=1; }
      grep -q '^\[MIMESH\] 3B: [1-9]' "$L" || { echo "HATA $v: MiMesh tet aglamadi"; fail=1; }
      [ "$sa_mimesh" -le "$sa_gmsh" ] || { echo "HATA $v: onarim oncesi sinir alti hucre MiMesh $sa_mimesh > Gmsh $sa_gmsh"; fail=1; }
      np=$(grep -c '^periodic ' "$d/c.cfg"); nc=$(grep -cE '^  periodic .* conformal$' "$L")
      [ "$nc" -ge "$np" ] || { echo "HATA $v: periyodik ciftler uyumlu degil ($nc / $np conformal)"; fail=1; }
    fi
  done
done
# store audit (development kernel: OCCT queries, Gmsh store mirrored by the MiMesh store)
for v in sektor cad_dikis; do
  d=$OUT/denetim/$v; rm -rf "$d"; mkdir -p "$d"
  if [ "$v" = sektor ]; then cp ornek/sektor.cfg "$d/c.cfg"; cp ornek/sektor.step "$d/"; sed -i '/^output fluent/d' "$d/c.cfg"
  else cp "$A/$v.cfg" "$d/c.cfg"; cp "$A/$(awk '$1=="geometry"{print $2}' "$d/c.cfg")" "$d/"; fi
  echo "mesher mimesh" >> "$d/c.cfg"
  (cd "$d" && MIMESH_HIBRIT=1 MIMESH_DEPO_DENETIM=1 "$BIN" c.cfg > pm.log 2>&1) || true
  grep -q '^\[MIMESH-DEPO\] ozet' "$d/pm.log" || { echo "HATA $v: depo denetimi calismadi"; fail=1; }
  ! grep -m3 '^\[MIMESH-DEPO\] fark' "$d/pm.log" || { echo "HATA $v: MiMesh deposu Gmsh deposundan farkli"; fail=1; }
done
# surfaceSave / surfaceLoad with MiMesh (the store's own record): the loading run must finish and write the same files
# as the saving run
d=$OUT/yukle; rm -rf "$d"; mkdir -p "$d"
cp ornek/sektor.cfg "$d/c.cfg"; cp ornek/sektor.step "$d/"; sed -i '/^output fluent/d' "$d/c.cfg"
printf 'mesher mimesh\nsurfaceSave yuzey.pms\n' >> "$d/c.cfg"
(cd "$d" && "$BIN" c.cfg > kaydet.log 2>&1 && mv sektorCase kaydet) || true
sed -i 's/^surfaceSave .*/surfaceLoad yuzey.pms/' "$d/c.cfg"
(cd "$d" && timeout 300 "$BIN" c.cfg > yukle.log 2>&1) || true
fark=$(cd "$d" && for f in $(cd kaydet 2>/dev/null && find . -type f ! -name '*kayit.json'); do cmp -s "kaydet/$f" "sektorCase/$f" || echo "$f"; done)
if grep -q '^RESULT: mesh valid' "$d/yukle.log" && [ -d "$d/kaydet" ] && [ -z "$fark" ] && ! grep -q 'WARNING: surfaceLoad' "$d/yukle.log"; then
  echo "surfaceLoad (mimesh, sektor): kayitli yuzeyle ayni ag"
else
  echo "HATA surfaceLoad (mimesh, sektor): yukleyen kosu farkli / basarisiz ${fark}"; tail -5 "$d/yukle.log"; fail=1
fi
exit $fail
