#!/usr/bin/env bash
# OSCAR Private — İP-8a dağıtık lineer cebir Poisson testi: derleme + çalıştırma.
# Kullanım: bash tests/par_poisson.sh [derle|tsan|kutu N|catal|det|agac|hepsi] [çıktı dizini]
#   derle     : -O2 -Wall -Wextra ile par_poisson derle (0 uyarı şartı)
#   tsan      : -fsanitize=thread ile derleyip küçük kutu (16^3), 1/2/4 rank, tüm yöntemler (setarch -R ile)
#   kutu N    : N^3 kutu, 1/2/4 rank, PCG+GAMG (her yöntem ayrı süreçte; 1-rank referansı dosyadan)
#   catal     : çatal ağı ($CATAL ya da varsayılan yol), 1/2/4 rank, PCG+GAMG
#   det       : çatal ve 32^3 kutu, 4 rank, 20 koşu bit düzeyinde aynılık
#   agac      : (İP-8k1) 24^3 kutu, P=3,5,8,16,64,128,512, PCG+GAMG(+PBiCGStab): çözücünün her allreduce'u
#               Comm::referenceReduce ile bit düzeyinde (--verify-reduce) + 3 koşu determinizm
# Çıktılar (ikili, .bin, .json, günlük) yalnız çıktı dizinine yazılır: $OP_PAR_OUT (varsayılan /tmp/op_par_poisson; OP/ dışı).
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CMD="${1:-hepsi}"
ARG2="${2:-}"
OUT="${OP_PAR_OUT:-/tmp/op_par_poisson}"
CATAL="${CATAL:-$DIR/../../ornekler/catal/catal_files/dp0/FFF/mesh/foamCase/constant/polyMesh}"
CXX="${CXX:-g++}"
case "$(realpath -m "$OUT")/" in "$DIR"/*) echo "HATA: çıktı dizini kaynak klasörünün içinde" >&2; exit 2;; esac
mkdir -p "$OUT"
SRCS="$DIR/tests/par_poisson_main.cpp $DIR/src/linearAlgebra/linsolve.cpp $DIR/src/core/ThreadPool.cpp $DIR/src/linearAlgebra/amg.cpp $DIR/src/parallel/decomposition/partition.cpp $DIR/src/parallel/decomposition/decomp.cpp $DIR/src/parallel/communication/comm_thread.cpp $DIR/src/mesh/mesh.cpp $DIR/src/io/mesh/polymesh_io.cpp $DIR/src/core/json.cpp"
derle() {
    $CXX -std=c++17 -O2 -Wall -Wextra -pthread -I"$DIR/src" $SRCS -o "$OUT/par_poisson" >"$OUT/derle.log" 2>&1 || { cat "$OUT/derle.log"; exit 1; }
    NW=$(grep -c "warning:" "$OUT/derle.log"); echo "par_poisson derlendi, uyarı: $NW"; [ "$NW" -eq 0 ] || { cat "$OUT/derle.log"; exit 1; }
}
case "$CMD" in
  derle) derle;;
  tsan)
    if [ ! -x "$OUT/par_poisson_tsan" ] || [ -n "$(find "$DIR/src" "$DIR/tests/par_poisson_main.cpp" -newer "$OUT/par_poisson_tsan" -name '*.?pp')" ]; then
      $CXX -std=c++17 -O1 -g -fsanitize=thread -Wall -Wextra -pthread -I"$DIR/src" $SRCS -o "$OUT/par_poisson_tsan" >"$OUT/tsan_derle.log" 2>&1 || { cat "$OUT/tsan_derle.log"; exit 1; }
    fi
    # GAMG küçük kutuda toplama eşiğinin altında kalmasın diye OSCAR_AMG_GATHER=200 (dağıtık seviyeler + rank 0 alt hiyerarşisi birlikte sınansın)
    TSAN_OPTIONS="halt_on_error=0 exitcode=66" OSCAR_AMG_GATHER=200 setarch "$(uname -m)" -R "$OUT/par_poisson_tsan" --box 16 --ranks 1,2,4 --methods PCG,GAMG,PBiCGStab,GaussSeidel --repeat 1 --tol 1e-10 --maxiter 400 --det 1 --acc-limit 1 > "$OUT/tsan.log" 2>&1
    rc=$?; grep -c "WARNING: ThreadSanitizer" "$OUT/tsan.log" | sed 's/^/TSan uyarı sayısı: /'; tail -12 "$OUT/tsan.log"; echo "çıkış kodu: $rc";;
  kutu)
    N="${ARG2:-100}"; [ -x "$OUT/par_poisson" ] || derle
    for M in PCG GAMG; do
      "$OUT/par_poisson" --box "$N" --ranks 1 --methods $M --save "$OUT/kutu$N" --json "$OUT/sonuc.json" || true
      "$OUT/par_poisson" --box "$N" --ranks 2,4 --methods $M --ref "$OUT/kutu$N" --json "$OUT/sonuc.json" || true
    done;;
  catal)
    [ -x "$OUT/par_poisson" ] || derle
    "$OUT/par_poisson" --polymesh "$CATAL" --tag catal --ranks 1,2,4 --methods PCG,GAMG --serial-check --json "$OUT/sonuc.json";;
  det)
    [ -x "$OUT/par_poisson" ] || derle
    "$OUT/par_poisson" --polymesh "$CATAL" --tag catal --ranks 4 --methods PCG,GAMG --repeat 1 --det 20
    "$OUT/par_poisson" --box 32 --ranks 4 --methods PCG,GAMG,PBiCGStab --repeat 1 --det 20;;
  agac)
    [ -x "$OUT/par_poisson" ] || derle
    "$OUT/par_poisson" --box 24 --ranks 3,5,8,16,64 --methods PCG,GAMG,PBiCGStab --repeat 1 --det 3 --verify-reduce --acc-limit 1e-6
    "$OUT/par_poisson" --box 24 --ranks 128,512 --methods PCG,GAMG --repeat 1 --det 2 --verify-reduce --acc-limit 1e-6;;
  hepsi) derle; bash "$0" catal; bash "$0" kutu 100; bash "$0" det; bash "$0" agac; bash "$0" tsan;;
  *) echo "bilinmeyen komut: $CMD" >&2; exit 2;;
esac
