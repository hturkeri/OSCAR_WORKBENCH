#!/usr/bin/env bash
# MiMesh yuzey kapisi: her vaka 'mesher gmsh' ve 'mesher mimesh' ile kosulur. MiMesh yolu icin hata sayilanlar:
#   - gecerli ag yok (RESULT: mesh valid yok) veya MiMesh hic yuz aglamadi
#   - onarim oncesi sinir alti hucre ([STAGE] POLYQUALITY end sinir_alti_hucre=) Gmsh yolundakinden fazla
# AUTOREPAIR suresi bilgi olarak yazilir (makineye bagli, hata sayilmaz).
# kullanim: tests/mimesh_kapi.sh <polyMesher ikilisi> <cikis_dizini> [vaka ...]   (polymesher kokunden)
set -u
BIN=$1; OUT=$2; shift 2
K=$(pwd); A=$K/run/accept
VAKALAR=${*:-"sektor boru kutu_silindir_bl_yok aralik_1x cad_dikis cad_dikis_dar keskin_kama keskin_kama_ar"}
fail=0
val() { grep -m1 -oE "$2=[0-9.]+" "$1" | cut -d= -f2; }
printf "%-16s %-6s %8s %8s %9s %9s\n" vaka cekirdek sinir_alti onarim_s hucre sonuc
for v in $VAKALAR; do
  for m in gmsh mimesh; do
    d=$OUT/$v/$m; rm -rf "$d"; mkdir -p "$d"
    if [ "$v" = sektor ]; then cp ornek/sektor.cfg "$d/c.cfg"; cp ornek/sektor.step "$d/"; sed -i '/^output fluent/d' "$d/c.cfg"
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
      [ "$ok" = gecerli ] || { echo "HATA $v: MiMesh yolu gecerli ag vermedi"; tail -20 "$L"; fail=1; }
      grep -q '^\[MIMESH\] 2B: [1-9]' "$L" || { echo "HATA $v: MiMesh yuz aglamadi"; fail=1; }
      [ "$sa_mimesh" -le "$sa_gmsh" ] || { echo "HATA $v: onarim oncesi sinir alti hucre MiMesh $sa_mimesh > Gmsh $sa_gmsh"; fail=1; }
    fi
  done
done
exit $fail
