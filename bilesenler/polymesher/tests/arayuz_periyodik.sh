#!/usr/bin/env bash
# Periyodik yamayla kesisen bolge arayuzu (docs/bolgeli_ag_sozlesmesi.md, bolum 7): periyodik vakalar eksenel duzlemlerle
# 2 ve 3 bolgeye kesilir, 'mesher mimesh' ile aglanir ve su kosullar denetlenir (biri tutmazsa cikis kodu 1):
#   - her bolge: "RESULT: mesh valid", periyodik cift(ler) "conformal", tools/poly_denetim.py GECTI (bagimsiz denetci);
#   - okuyan bolge ('interfaceSnap off' ile, yani snap YOK): her arayuzde "different 0 ... bit-identical";
#   - tools/a0_birlestir.py bolgeleri tek polyMesh'e birlestirir (bit ayni nokta sarti) ve birlesik ag poly_denetim'den gecer.
# kullanim: tests/arayuz_periyodik.sh <polyMesher ikilisi (PM_OCCT derlemesi)> <is dizini> [test ...]
# testler (varsayilan: hepsi): ps2 ps2_ince ps3 sektor3 pasta2 delikli2 cift2
#   ps2      parcali_sektor (30 derece halka sektor, BL duvarda), x = 20 kesimi (CAD yuz sinirinda), 2 bolge
#   ps2_ince ayni, x = 17 (yuz icinden) ve minSize 0.25 / maxSize 1
#   ps3      parcali_sektor, x = 15 ve x = 25: dis iki bolge yazar, orta bolge IKI arayuzu okur
#   sektor3  ornek/sektor (30 derece sektor, hub / shroud / kanat duvarlari, 4 katman), x = 20 ve x = 40: kanat (x 26..34)
#            orta "tasarim bolgesi"nde kalir; urun kullaniminin kucuk modeli
#   pasta2   pasta (eksenden gecen sektor: arayuz, iki periyodik yuzun ortak eksen egrisine de degiyor), x = 20
#   delikli2 delikli_kanal (oteleme periyodik in/out), z = 10 kesimi
#   cift2    cift_periyodik (iki oteleme cifti, kose egrisi), y = 5 kesimi: arayuz iki cifti de keser
# Ortam: PM_THREADS (varsayilan 2), MESHER (varsayilan mimesh).
set -u
BIN=$(readlink -f "$1"); IS=$2; shift 2
K=$(cd "$(dirname "$0")/.." && pwd)
D=$K/tests/data/periyodik
export PM_THREADS=${PM_THREADS:-2}
MESHER=${MESHER:-mimesh}
TESTLER=${*:-"ps2 ps2_ince ps3 sektor3 pasta2 delikli2 cift2"}
mkdir -p "$IS"; IS=$(cd "$IS" && pwd)
HATA=0
OZET=$IS/ozet.txt; : > "$OZET"
yaz() { echo "$*" | tee -a "$OZET"; }
kalir() { yaz "  KALDI: $*"; HATA=1; }

# bol <vaka.cfg> <cikis> "<px py pz nx ny nz>" [arayuz adi]
bol() { python3 "$K/tools/a0_bolge_bol.py" "$1" "$2" $3 --arayuz "${4:-arayuz_1}" > "$2.bol.log" 2>&1 || { kalir "kesim $2 (bkz. $2.bol.log)"; return 1; }; }
# hazirla <kaynak cfg> <hedef cfg> <bolge adi> <ek satir> ...   (STEP yolu mutlak yapilir, cikti <bolge adi>Case)
hazirla() {
  local src=$1 dst=$2 ad=$3; shift 3
  local g; g=$(awk '$1=="geometry"{print $2}' "$src")
  # 'layers ... patches a b c': kesimden sonra bu bolgede kalmayan yamalar listeden cikarilir (cift2: alt / ust)
  local yamalar; yamalar=$(awk '$1=="patch"{printf "%s ", $2}' "$src")
  { grep -v -E '^(geometry|output) ' "$src" | awk -v Y="$yamalar" 'BEGIN{n=split(Y,a," "); for(i=1;i<=n;i++) var[a[i]]=1}
      $1=="layers"{o=""; p=0; for(i=1;i<=NF;i++){ if(p && !($i in var)) continue; o=o (i>1?" ":"") $i; if($i=="patches") p=1 } print o; next} {print}'
    echo "geometry $(dirname "$src")/$g"; echo "output openfoam ${ad}Case"
    echo "mesher $MESHER"; echo "regionName $ad"; echo "interfaceSnap off"; for s in "$@"; do echo "$s"; done; } > "$dst"
}
# kos <dizin> <bolge adi>: aglar, gecerlilik + periyodik + bagimsiz denetim
kos() {
  local d=$1 ad=$2 s e
  s=$(date +%s.%N)
  ( cd "$d" && "$BIN" "$ad.cfg" > "$ad.log" 2>&1 ); local rc=$?
  e=$(date +%s.%N)
  local res; res=$(grep -m1 '^RESULT' "$d/$ad.log")
  yaz "  $ad: rc=$rc sure=$(echo "$e - $s" | bc)s hucre=$(grep -o '  cells [0-9]*' "$d/$ad.log" | tail -1 | awk '{print $2}') nonOrtho_max=$(grep '^  non-orthogonality max' "$d/$ad.log" | tail -1 | awk '{print $3}') | $res"
  [ $rc -eq 0 ] && echo "$res" | grep -q 'mesh valid' || { kalir "$ad gecersiz: $(grep -m1 -i 'error' "$d/$ad.log")"; return 1; }
  local np nc
  np=$(grep -c '^  periodic .*conformal' "$d/$ad.log"); nc=$(grep -c '^  periodic .*NOT CONFORMAL' "$d/$ad.log")
  [ "$np" -ge 1 ] && [ "$nc" -eq 0 ] || kalir "$ad periyodik cift uyumsuz (conformal satiri $np, NOT CONFORMAL $nc)"
  grep '^  periodic ' "$d/$ad.log" | sed 's/^/    /' >> "$OZET"
  python3 "$K/tools/poly_denetim.py" "$d/${ad}Case" > "$d/$ad.denetim.txt" 2>&1 || kalir "$ad poly_denetim (bkz. $d/$ad.denetim.txt)"
}
# okuyan <dizin> <bolge adi> <arayuz sayisi>: her arayuz bit ayni, snap yok
okuyan() {
  local d=$1 ad=$2 n=$3
  grep '^\[BOLGE\] interfaceRead .*: here ' "$d/$ad.log" | sed 's/^/    /' | tee -a "$OZET"
  local ok; ok=$(grep '^\[BOLGE\] interfaceRead .*: here ' "$d/$ad.log" | grep -c ' different 0 .*unmatched 0, .* bit-identical$')
  [ "$ok" -eq "$n" ] || kalir "$ad: $n arayuzden $ok tanesi bit ayni"
  grep -q 'SNAPPED\|points snapped' "$d/$ad.log" && kalir "$ad: snap kullanildi"
}
# birlestir <dizin> <case1> <case2> <cikis> <yama>
birlestir() {
  local d=$1
  ( cd "$d" && python3 "$K/tools/a0_birlestir.py" "$2" "$3" "$4" "$5" > "$4.birlestir.json" 2> "$4.birlestir.err" ) || { kalir "birlestirme $4: $(tail -1 "$d/$4.birlestir.err")"; return 1; }
  yaz "  birlesik $4: $(cat "$d/$4.birlestir.json")"
  python3 "$K/tools/poly_denetim.py" "$d/$4" > "$d/$4.denetim.txt" 2>&1 || kalir "birlesik $4 poly_denetim (bkz. $d/$4.denetim.txt)"
  yaz "    $(tail -1 "$d/$4.denetim.txt")"
}
# iki_bolge <test> <vaka cfg> "<duzlem>" [ek cfg satiri ...]
iki_bolge() {
  local t=$1 cfg=$2 dz=$3; shift 3
  local d=$IS/$t; mkdir -p "$d"
  yaz "== $t: $(basename "$cfg") duzlem [$dz] $*"
  local src=$cfg
  if [ $# -gt 0 ]; then # boyut degisikligi: ayni anahtarlar yeniden yazilir (son deger gecerli degil: satir degistirilir)
    src=$d/vaka.cfg; cp "$cfg" "$src"; cp "$(dirname "$cfg")/$(awk '$1=="geometry"{print $2}' "$cfg")" "$d/"
    for s in "$@"; do k=${s%% *}; sed -i "s/^$k .*/$s/" "$src"; done
  fi
  bol "$src" "$d/kes" "$dz" || return
  hazirla "$d/kes/bolge1.cfg" "$d/b1.cfg" b1 "interfaceWrite arayuz_1 arayuz_1.pmif"
  hazirla "$d/kes/bolge2.cfg" "$d/b2.cfg" b2 "interfaceRead arayuz_1 arayuz_1.pmif"
  kos "$d" b1 || return
  kos "$d" b2 || return
  okuyan "$d" b2 1
  birlestir "$d" b1Case b2Case birlesikCase arayuz_1
}

# uc_bolge <test> <vaka cfg> "<duzlem 1>" "<duzlem 2>": dis iki bolge (sol, sag) yazar, orta bolge IKI arayuzu okur
uc_bolge() {
  local t=$1 cfg=$2 d1=$3 d2=$4
  local d=$IS/$t; mkdir -p "$d"
  yaz "== $t: $(basename "$cfg") duzlem [$d1] (arayuz_1) ve [$d2] (arayuz_2); orta bolge iki arayuzu okur"
  bol "$cfg" "$d/kesA" "$d1" arayuz_1 || return
  bol "$d/kesA/bolge2.cfg" "$d/kesB" "$d2" arayuz_2 || return
  hazirla "$d/kesA/bolge1.cfg" "$d/sol.cfg" sol "interfaceWrite arayuz_1 arayuz_1.pmif"
  hazirla "$d/kesB/bolge2.cfg" "$d/sag.cfg" sag "interfaceWrite arayuz_2 arayuz_2.pmif"
  hazirla "$d/kesB/bolge1.cfg" "$d/orta.cfg" orta "interfaceRead arayuz_1 arayuz_1.pmif" "interfaceRead arayuz_2 arayuz_2.pmif"
  kos "$d" sol || return
  kos "$d" sag || return
  kos "$d" orta || return
  okuyan "$d" orta 2
  birlestir "$d" solCase ortaCase solOrtaCase arayuz_1 && birlestir "$d" solOrtaCase sagCase birlesikCase arayuz_2
}

for t in $TESTLER; do
  case $t in
    ps2) iki_bolge ps2 "$D/parcali_sektor.cfg" "20 0 0 1 0 0";;
    ps2_ince) iki_bolge ps2_ince "$D/parcali_sektor.cfg" "17 0 0 1 0 0" "minSize 0.25" "maxSize 1";;
    pasta2) iki_bolge pasta2 "$D/pasta.cfg" "20 0 0 1 0 0";;
    delikli2) iki_bolge delikli2 "$D/delikli_kanal.cfg" "0 0 10 0 0 1";;
    cift2) iki_bolge cift2 "$D/cift_periyodik.cfg" "0 5 0 0 1 0";;
    ps3) uc_bolge ps3 "$D/parcali_sektor.cfg" "15 0 0 1 0 0" "25 0 0 1 0 0";;
    sektor3) uc_bolge sektor3 "$K/ornek/sektor.cfg" "20 0 0 1 0 0" "40 0 0 1 0 0";;
    *) kalir "bilinmeyen test $t";;
  esac
done
[ $HATA -eq 0 ] && yaz "SONUC: GECTI ($TESTLER)" || yaz "SONUC: KALDI"
exit $HATA
