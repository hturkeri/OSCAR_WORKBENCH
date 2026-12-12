#!/usr/bin/env bash
# OSCAR Private — İP-8p1 bölümleyici ölçek/kalite/belirlenim koşucusu (tests/par_olcek_main.cpp).
# Kullanım: bash tests/par_olcek.sh [derle|kalite|kutu-cozucu|olcek|hepsi] [çıktı dizini]
#   derle       : par_olcek'i -O2 -Wall -Wextra ile derle (0 uyarı şartı)
#   kalite      : çatal (polihedral, Mesh yolu) + kutu (makeBoxMesh) + Mesh'siz 1 M hex ve 1 M polihedral (BCC):
#                 parça 4/64/500/512, --strict (dengesizlik, komşu, bağlılık, işlemci yüzü oranı, T=1,2,4,8 birebir)
#   kutu-cozucu : çözücüyü derle.sh ile derler, kutu vakasını --check-mesh ve --write-mesh ile yazar, polyMesh'i
#                 par_olcek --polymesh ile bölümler (çözücünün kutu ağı; Mesh yolu)
#   olcek       : 5 M hex ve 5 M polihedral (Mesh'siz), parça 500/512, T = 1 ve $OLCEK_T (varsayılan nproc),
#                 süre + tepe RSS (her ağ ayrı süreçte)
#   hepsi       : derle + kalite + kutu-cozucu + olcek
# Çıktılar yalnız çıktı dizinine yazılır: $OP_OLCEK_OUT (varsayılan /tmp/op_par_olcek; OP/ dışı).
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CMD="${1:-hepsi}"
OUT="${2:-${OP_OLCEK_OUT:-/tmp/op_par_olcek}}"
CATAL="${CATAL:-$DIR/../../ornekler/catal/catal_files/dp0/FFF/solution/case/constant/polyMesh}"
CXX="${CXX:-g++}"
NT="${OLCEK_T:-$(nproc 2>/dev/null || echo 4)}"
case "$(realpath -m "$OUT")/" in "$DIR"/*) echo "HATA: çıktı dizini kaynak klasörünün içinde" >&2; exit 2;; esac
mkdir -p "$OUT"
SRCS="$DIR/tests/par_olcek_main.cpp $DIR/src/parallel/decomposition/partition.cpp $DIR/src/mesh/mesh.cpp $DIR/src/io/mesh/polymesh_io.cpp $DIR/src/core/json.cpp"
EXE="$OUT/par_olcek"
derle() {
    $CXX -std=c++17 -O2 -Wall -Wextra -pthread -I"$DIR/src" $SRCS -o "$EXE" >"$OUT/derle.log" 2>&1 || { cat "$OUT/derle.log"; exit 1; }
    NW=$(grep -c "warning:" "$OUT/derle.log"); echo "par_olcek derlendi, uyarı: $NW"; [ "$NW" -eq 0 ] || { cat "$OUT/derle.log"; exit 1; }
}
rc=0
case "$CMD" in
  derle) derle;;
  kalite)
    [ -x "$EXE" ] || derle
    if [ -d "$CATAL" ]; then
      "$EXE" --etiket catal --polymesh "$CATAL" --parts 4,64,500,512 --strict --raw --json "$OUT/kalite_catal.json" || rc=1
    else echo "UYARI: çatal ağı yok ($CATAL); CATAL=... ile verin"; fi
    "$EXE" --box-mesh 40,30,20 --hex 126,95,84 --bcc 100,75,67 --parts 4,64,500,512 --strict --raw \
           --json "$OUT/kalite_kutu_1m.json" || rc=1;;
  kutu-cozucu)
    [ -x "$EXE" ] || derle
    bash "$DIR/derle.sh" "$OUT/oscar_private" >/dev/null || { echo "derle.sh başarısız"; exit 1; }
    cat > "$OUT/kutu_vaka.json" <<'JSON'
{"schema": "oscar-private-case/1",
 "mesh": {"type": "box", "n": [120, 90, 60], "min": [0, 0, 0], "max": [2, 1.5, 1],
          "faces": {"xmin": "inlet", "xmax": "outlet"}, "types": {"ymin": "wall", "ymax": "wall"}},
 "fluid": {"rho": 1.0, "mu": 0.01},
 "boundaries": {"inlet": {"type": "wall"}, "outlet": {"type": "wall"}},
 "control": {"iterations": 1}, "output": {"dir": "out_kutu"}}
JSON
    ( cd "$OUT" && ./oscar_private kutu_vaka.json --check-mesh > kutu_checkmesh.log 2>&1 ) || echo "UYARI: --check-mesh rc!=0 (bkz. $OUT/kutu_checkmesh.log)"
    rm -rf "$OUT/kutu_polyMesh"
    ( cd "$OUT" && ./oscar_private kutu_vaka.json --write-mesh kutu_polyMesh > kutu_writemesh.log 2>&1 ) || { echo "--write-mesh başarısız"; tail -5 "$OUT/kutu_writemesh.log"; exit 1; }
    "$EXE" --etiket kutu_cozucu --polymesh "$OUT/kutu_polyMesh" --parts 4,64,500,512 --strict --raw \
           --json "$OUT/kalite_kutu_cozucu.json" || rc=1;;
  olcek)
    [ -x "$EXE" ] || derle
    "$EXE" --hex 215,161,144 --parts 500,512 --strict --raw --threads "1,$NT" --det-threads 2,4,8 --json "$OUT/olcek_hex5m.json" || rc=1
    "$EXE" --bcc 172,129,113 --parts 500,512 --strict --raw --threads "1,$NT" --det-threads 2,4,8 --json "$OUT/olcek_bcc5m.json" || rc=1;;
  hepsi) derle; for k in kalite kutu-cozucu olcek; do bash "$0" "$k" "$OUT" || rc=1; done;;
  *) echo "bilinmeyen komut: $CMD" >&2; exit 2;;
esac
echo "GENEL: $([ $rc -eq 0 ] && echo BAŞARILI || echo BAŞARISIZ)"
exit $rc
