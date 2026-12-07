#!/usr/bin/env bash
# OSCAR Private — A1: bolgeler.json v1 uyumu (ortak sözleşme polyMesher docs/bolgeli_ag_sozlesmesi.md, SOZLESME.md (f)).
# Kullanım: bash tests/bolge_manifest_v1_testi.sh <oscar_private> [iş_dizini]   (iş dizini OP/ DIŞINDA; vars. $HOME/op_build_a1v1)
# Denetimler (kutu ağı, 1 örnek, özdeş; ağ --check-mesh --write-mesh ile yazılır):
#   1. polyMesher ekleriyle v1 manifest (contract, regions{cut, fingerprint null, ...}, instances[].region,
#      interfaces[].{kind, pmif, writer, n_faces, pmif_poly_sha256}) -> çıkış 0, HİÇ "UYARI" yok, processor* bayt aynı
#      (eklerin yok sayıldığı: aynı manifestin eksiz hali ile)
#   2. schema "oscar-private-regions/2" -> çıkış 1, "şema sürümü desteklenmiyor"
#   3. interfaces[].kind "baska" -> çıkış 1;  4. 'regions' nesne değil -> çıkış 1
#   5. instances[].region 'regions'ta yok -> çıkış 0 + UYARI
set -u
B="$(realpath "$1")"; IS="${2:-$HOME/op_build_a1v1}"
OPD="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
case "$(realpath -m "$IS")/" in "$OPD"/*) echo "HATA: iş dizini kaynak klasörünün içinde" >&2; exit 2;; esac
rm -rf "$IS"; mkdir -p "$IS"; cd "$IS" || exit 1
FAIL=0
sonuc() { printf '%-70s %s\n' "$1" "$2"; [ "$2" = GEÇTİ ] || FAIL=$((FAIL + 1)); }
cat >k.json <<'EOF'
{"schema": "oscar-private-case/1",
 "mesh": {"type": "box", "n": [12, 6, 4], "min": [0, 0, 0], "max": [1.0, 0.5, 0.3],
          "faces": {"xmin": "inlet", "xmax": "outlet", "ymin": "walls", "ymax": "walls", "zmin": "walls", "zmax": "walls"},
          "types": {"walls": "wall"}},
 "physics": {"flow": true}, "fluid": {"rho": 1.0, "mu": 0.01},
 "boundaries": {"inlet": {"type": "velocity-inlet", "velocity_magnitude": 0.1}, "outlet": {"type": "pressure-outlet", "pressure": 0}, "walls": {"type": "wall"}},
 "control": {"iterations": 1}, "output": {"dir": "out", "vtu": false}}
EOF
"$B" k.json --check-mesh --write-mesh "$IS/ag/constant/polyMesh" >w.log 2>&1 || { echo "kutu ağı yazılamadı"; cat w.log; exit 1; }
yaz() { # yaz <dosya> <schema> <kind> <regions_json> <region_adi>
  cat >"$1" <<EOF
{"schema": "$2", "contract": "bolgeli_ag_sozlesmesi/1", "scale": 1.0, "match_tolerance": 1e-6,
 "regions": $4,
 "instances": [{"name": "b1", "region": "$5", "path": "$IS/ag/constant/polyMesh", "transform": {"type": "identity"}}],
 "interfaces": [$3]}
EOF
}
REG='{"b1": {"cfg": "b1.cfg", "cfg_sha256": "x", "geometry": "b1.step", "geometry_sha256": "y", "artifact": "a.json", "n_cells": 288, "fingerprint": null, "cut": {"type": "plane", "point": [0, 0, 0], "normal": [1, 0, 0], "side": "negative", "units": "geometry"}}}'
yaz v1.json oscar-private-regions/1 "" "$REG" b1
cat >yalin.json <<EOF
{"schema": "oscar-private-regions/1", "instances": [{"name": "b1", "path": "$IS/ag/constant/polyMesh"}]}
EOF
"$B" --decompose 2 --regions v1.json --root "$IS/r1" >r1.log 2>&1; rc=$?
sonuc "1a. v1 manifest (polyMesher ekleri) çıkış 0" "$([ $rc = 0 ] && echo GEÇTİ || echo "KALDI (çıkış $rc)")"
sonuc "1b. v1 ekleri UYARI üretmez" "$(grep -q UYARI r1.log && echo "KALDI ($(grep -m1 UYARI r1.log))" || echo GEÇTİ)"
"$B" --decompose 2 --regions yalin.json --root "$IS/r0" >r0.log 2>&1
ok=GEÇTİ
for k in 0 1; do for f in points faces owner neighbour boundary cellProcAddressing faceProcAddressing pointProcAddressing boundaryProcAddressing; do
  cmp -s "$IS/r1/processor$k/constant/polyMesh/$f" "$IS/r0/processor$k/constant/polyMesh/$f" || ok="KALDI ($k/$f)"; done; done
sonuc "1c. processor* = eksiz manifestinkiyle bayt aynı" "$ok"
# arayüzlü v1 (kind/pmif/writer...): kutu iki kez aynı yerde olamaz; arayüz anahtarları yalnız ayrıştırıcıdan geçmeli -> 2 örnek, öteleme
cat >v1i.json <<EOF
{"schema": "oscar-private-regions/1", "contract": "bolgeli_ag_sozlesmesi/1", "regions": {"b": {"fingerprint": null}},
 "instances": [{"name": "b1", "region": "b", "path": "$IS/ag/constant/polyMesh"},
               {"name": "b2", "region": "b", "path": "$IS/ag/constant/polyMesh", "transform": {"type": "translation", "vector": [1.0, 0, 0]}}],
 "interfaces": [{"id": "1", "kind": "region", "a": {"instance": "b1", "patch": "outlet"}, "b": {"instance": "b2", "patch": "inlet"},
                 "pmif": "arayuz_1.pmif", "writer": "b1", "n_faces": 24, "pmif_poly_sha256": "z"}]}
EOF
"$B" --decompose 2 --regions v1i.json --root "$IS/r2" >r2.log 2>&1; rc=$?
sonuc "1d. v1 arayüz ekleri (kind/pmif/writer/n_faces/sha), öteleme: çıkış 0, UYARI yok" \
  "$([ $rc = 0 ] && ! grep -q UYARI r2.log && echo GEÇTİ || echo "KALDI (çıkış $rc $(grep -m1 -E 'UYARI|HATA' r2.log))")"
yaz s2.json oscar-private-regions/2 "" "$REG" b1
"$B" --decompose 2 --regions s2.json --root "$IS/r3" >r3.log 2>&1; rc=$?
sonuc "2. schema /2 -> HATA, çıkış 1" "$([ $rc = 1 ] && grep -q 'şema sürümü desteklenmiyor' r3.log && echo GEÇTİ || echo "KALDI (çıkış $rc)")"
sed 's/"kind": "region"/"kind": "baska"/' v1i.json >k2.json
"$B" --decompose 2 --regions k2.json --root "$IS/r4" >r4.log 2>&1; rc=$?
sonuc "3. interfaces[].kind geçersiz -> HATA, çıkış 1" "$([ $rc = 1 ] && grep -q 'kind: region | periodic' r4.log && echo GEÇTİ || echo "KALDI (çıkış $rc)")"
yaz rn.json oscar-private-regions/1 "" '[1, 2]' b1
"$B" --decompose 2 --regions rn.json --root "$IS/r5" >r5.log 2>&1; rc=$?
sonuc "4. 'regions' nesne değil -> HATA, çıkış 1" "$([ $rc = 1 ] && echo GEÇTİ || echo "KALDI (çıkış $rc)")"
yaz ry.json oscar-private-regions/1 "" "$REG" yok
"$B" --decompose 2 --regions ry.json --root "$IS/r6" >r6.log 2>&1; rc=$?
sonuc "5. instances[].region 'regions'ta yok -> çıkış 0 + UYARI" "$([ $rc = 0 ] && grep -q "region 'yok'" r6.log && echo GEÇTİ || echo "KALDI (çıkış $rc)")"
echo "bolge_manifest_v1_testi: $([ $FAIL = 0 ] && echo 'TÜMÜ GEÇTİ' || echo "$FAIL KALDI")"
exit $([ $FAIL = 0 ] && echo 0 || echo 1)
