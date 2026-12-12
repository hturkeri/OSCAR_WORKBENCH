#!/usr/bin/env bash
# OSCAR Private — İP-8a2 GAMG ölçeklenme testi (400–500 rank hazırlığı): derleme + ThreadWorld koşuları.
# Kullanım: bash tests/par_amg_olcek.sh [derle|zayif|poli|catal|r512|profil|anahtar|hepsi] [çıktı dizini]
#   derle   : par_amg_olcek'i -O2 -Wall -Wextra ile derle (0 uyarı şartı)
#   zayif   : sabit ~20k hücre/rank altıyüzlü kutu, P=4,16,64; pair ve quad ayrı: iter(P) <= 1.5·iter(4)
#   poli    : sabit ~20k hücre/rank polihedral kutu (tests/ag_uret.py poli), P=4,16,64; pair ve quad ayrı, aynı şart
#   catal   : çatal ağı ($CATAL), P=1,4,16; pair/quad yakınsama + bellek (+ 1-rank farkı, determinizm)
#   r512    : 512 rank, 512x200 = 102400 hücre (64x40x40 kutu): doğruluk (1-rank farkı), kilitlenmezlik, determinizm;
#             toplama eşiği max(4000,16·512) = 8192 (P >= 251'de devreye girer); pair/quad x ölçekleme açık/kapalı
#   profil  : OSCAR_AMG_PROFILE=1 örnek çıktısı (P=16, kutu 64^3)
#   anahtar : oscar_private ikilisiyle numerics.amg_aggregation / amg_coarse_scaling ayrıştırma denetimi
#             ($OSCAR ikilisi gerekir; geçersiz değer HATA, quad ile koşu tamamlanır)
# Çıktılar yalnız çıktı dizinine yazılır: $OP_AMG_OUT (varsayılan /tmp/op_amg_olcek; OP/ dışı).
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CMD="${1:-hepsi}"
OUT="${2:-${OP_AMG_OUT:-/tmp/op_amg_olcek}}"
CATAL="${CATAL:-$DIR/../../ornekler/catal/catal_files/dp0/FFF/mesh/foamCase/constant/polyMesh}"
CXX="${CXX:-g++}"
case "$(realpath -m "$OUT")/" in "$DIR"/*) echo "HATA: çıktı dizini kaynak klasörünün içinde" >&2; exit 2;; esac
mkdir -p "$OUT"
T="$OUT/par_amg_olcek"
SRCS="$DIR/tests/par_amg_olcek_main.cpp $DIR/src/linearAlgebra/linsolve.cpp $DIR/src/core/ThreadPool.cpp $DIR/src/linearAlgebra/amg.cpp $DIR/src/parallel/decomposition/partition.cpp $DIR/src/parallel/decomposition/decomp.cpp $DIR/src/parallel/communication/comm_thread.cpp $DIR/src/mesh/mesh.cpp $DIR/src/io/mesh/polymesh_io.cpp $DIR/src/core/json.cpp"
derle() {
    $CXX -std=c++17 -O2 -Wall -Wextra -pthread -I"$DIR/src" $SRCS -o "$T" >"$OUT/derle.log" 2>&1 || { cat "$OUT/derle.log"; exit 1; }
    NW=$(grep -c "warning:" "$OUT/derle.log"); echo "par_amg_olcek derlendi, uyarı: $NW"; [ "$NW" -eq 0 ] || { cat "$OUT/derle.log"; exit 1; }
}
RC=0
kos() { echo "+ $*"; "$@" || RC=1; }
case "$CMD" in
  derle) derle;;
  zayif)
    [ -x "$T" ] || derle
    kos "$T" --weak 20000 --ranks 4,16,64 --agg pair --growth 1.5
    kos "$T" --weak 20000 --ranks 4,16,64 --agg quad --growth 1.5;;
  poli)
    [ -x "$T" ] || derle
    for P in 4 16 64; do
      D="$OUT/poli_$P"
      [ -f "$D/constant/polyMesh/owner" ] || python3 -B "$DIR/tests/ag_uret.py" poli --cikti "$D" --hucre $((20000 * P)) >/dev/null || RC=1
    done
    kos "$T" --polymesh "$OUT/poli_%P/constant/polyMesh" --ranks 4,16,64 --agg pair --growth 1.5
    kos "$T" --polymesh "$OUT/poli_%P/constant/polyMesh" --ranks 4,16,64 --agg quad --growth 1.5;;
  catal)
    [ -x "$T" ] || derle
    kos "$T" --polymesh "$CATAL" --ranks 1,4,16 --agg pair,quad --ref1 --det 1;;
  r512)
    [ -x "$T" ] || derle
    kos "$T" --box 64,40,40 --ranks 512 --agg pair,quad --scaling on,off --ref1 --det 1 --acc-limit 1e-6;;
  profil)
    [ -x "$T" ] || derle
    OSCAR_AMG_PROFILE=1 "$T" --box 64,64,64 --ranks 16 --agg pair,quad || RC=1;;
  anahtar)
    B="${OSCAR:-}"
    [ -n "$B" ] && [ -x "$B" ] || { echo "HATA: OSCAR=<oscar_private ikilisi> verin" >&2; exit 2; }
    for V in pair quad gecersiz; do
      W="$OUT/anahtar_$V"; mkdir -p "$W"
      python3 - "$DIR/tests/cases/cavity.json" "$W/vaka.json" "$V" <<'PYEOF'
import json, sys
c = json.load(open(sys.argv[1]))
c.setdefault("numerics", {})["amg_aggregation"] = sys.argv[3]
c["numerics"]["amg_coarse_scaling"] = False
c["numerics"]["pressure_solver"] = "GAMG"
c.setdefault("control", {})["iterations"] = 50
c.setdefault("output", {})["dir"] = "out"
json.dump(c, open(sys.argv[2], "w"), indent=1)
PYEOF
      ( cd "$W" && "$B" vaka.json > koşu.log 2>&1 ); rc=$?
      if [ "$V" = gecersiz ]; then
        if [ $rc -ne 0 ] && grep -q "amg_aggregation" "$W/koşu.log"; then echo "  [GEÇTİ] geçersiz değer reddedildi"; else echo "  [KALDI] geçersiz değer kabul edildi"; RC=1; fi
      else
        if [ $rc -eq 0 ] && ! grep -qi "bilinmeyen" "$W/koşu.log"; then echo "  [GEÇTİ] amg_aggregation=$V koşu tamam"; else echo "  [KALDI] amg_aggregation=$V (çıkış $rc)"; tail -5 "$W/koşu.log"; RC=1; fi
      fi
    done;;
  hepsi) derle; for c in zayif poli catal r512 profil; do bash "$0" "$c" "$OUT" || RC=1; done;;
  *) echo "bilinmeyen komut: $CMD" >&2; exit 2;;
esac
exit $RC
