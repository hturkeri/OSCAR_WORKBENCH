#!/usr/bin/env bash
# A0 regresyonu: v33.4'un 20 vakasi (SURUM_NOTLARI_v33.4.txt 5. bolum) bir polyMesher ikilisiyle kosulur, cikti dosyalarinin
# (polyMesh, .msh; log / json haric) SHA-256 listesi yazilir. Iki ikilinin listeleri ayniysa cikti bayt bayt aynidir.
# kullanim: tests/a0_regresyon.sh <ikili> <cikis_dizini> <polymesher_kok> <catal_mesh_dizini> [vaka ...]
# Ortam: PM_THREADS (varsayilan 2).  saf poly kutu vakalari (kutu_181k, kutu_589k) icin run/bench cfg'leri depoda olmadigindan
# kutu.step + kutu_bl_yok ayarlari, minSize = maxSize = 0.5 / 0.34 ile uretilir (v33.4 raporundaki hucre sayilarina yakin).
set -u
BIN=$1; OUT=$2; K=$3; CAT=$4; shift 4
export PM_THREADS=${PM_THREADS:-2}
A=$K/run/accept
VAKALAR=${*:-"catal boru boru_bl_yok kutu_silindir kutu_silindir_bl_yok l_kanal l_kanal_first kutu_tek_duvar kutu_tek_duvar_cm kutu_bl_yok basamak keskin_kama_ar kama_aralik ince_plaka aralik_1x sektor boru_ascii_fluent kutu_silindir_bl_yok_fluent kutu_181k kutu_589k"}
mkdir -p "$OUT"
: > "$OUT/ozet.txt"
for v in $VAKALAR; do
  d=$OUT/$v; mkdir -p "$d"
  case $v in
    catal) cp "$CAT/mesh.cfg" "$d/c.cfg"; cp "$CAT/geometry.step" "$CAT/surface.pmsurf" "$d/";;
    sektor) cp "$K/ornek/sektor.cfg" "$d/c.cfg"; cp "$K/ornek/sektor.step" "$d/";;
    boru_ascii_fluent) (cat "$A/boru.cfg"; echo "meshFormat ascii"; echo "output fluent boru.msh") > "$d/c.cfg"; cp "$A/boru.step" "$d/";;
    kutu_silindir_bl_yok_fluent) (cat "$A/kutu_silindir_bl_yok.cfg"; echo "output fluent ksb.msh") > "$d/c.cfg"; cp "$A/kutu_silindir.step" "$d/";;
    kutu_181k|kutu_589k) h=0.5; [ $v = kutu_589k ] && h=0.34
       sed -e "s/^minSize .*/minSize $h/" -e "s/^maxSize .*/maxSize $h/" -e "s/kutu_bl_yokCase/${v}Case/" "$A/kutu_bl_yok.cfg" > "$d/c.cfg"; cp "$A/kutu.step" "$d/";;
    *) cp "$A/$v.cfg" "$d/c.cfg"; g=$(awk '$1=="geometry"{print $2}' "$d/c.cfg"); cp "$A/$g" "$d/";;
  esac
  ( cd "$d" && s=$(date +%s.%N) && "$BIN" c.cfg > pm.log 2>&1; rc=$?; e=$(date +%s.%N)
    echo "$v rc=$rc sure=$(echo "$e - $s" | bc) $(grep -m1 '^RESULT' pm.log)" >> "$OUT/ozet.txt" )
  # *.pmproj (v33.5 CAD izdusum onbellegi) haric: basliginda ikilinin SHA-256'si var (A1, 2026-12-07)
  ( cd "$d" && find . -type f ! -name '*.log' ! -name '*.json' ! -name '*.cfg' ! -name '*.step' ! -name '*.pmsurf' ! -name '*.pmproj' -print0 | sort -z | xargs -0 -r sha256sum ) > "$OUT/$v.sha"
done
cat "$OUT"/*.sha | sort -k2 > "$OUT/hepsi.sha"
