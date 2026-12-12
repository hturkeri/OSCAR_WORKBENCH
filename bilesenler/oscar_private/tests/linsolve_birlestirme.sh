#!/usr/bin/env bash
# OSCAR Private — İP-8b6a: Krylov döngülerinde birleşik indirgeme testi (bit aynılığı + allreduce sayısı + süre).
# Kullanım: bash tests/linsolve_birlestirme.sh [--taban DIZIN] [--ranks-say 2,4,16,64] [--ranks-zaman 4,16,64] [--hizli]
#   --taban DIZIN : karşılaştırma tabanı (eski kaynak ağacı kökü; DIZIN/src/linearAlgebra/linsolve.cpp ile derlenir). Verilirse
#                   "--bit" özeti (iterasyon sayısı, kalıntı bitleri, çözüm özeti; seri + P=1,2,4,7,16) eski/yeni diff'lenir:
#                   FARK = hata (çıkış 1). Verilmezse yalnız yeni ikili koşulur (bit özeti yazılır, diff yok).
#   --hizli       : süre ölçümünü atla.
# Çıktılar (ikili, günlük) yalnız $OP_LB_OUT'a (varsayılan /tmp/op_linsolve_birlestirme; OP/ DIŞINDA) yazılır.
# Derleme -O2 -Wall -Wextra: 0 uyarı şart. Çıkış kodu: 0 = geçti, 1 = kaldı, 2 = kullanım hatası.
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${OP_LB_OUT:-/tmp/op_linsolve_birlestirme}"
CXX="${CXX:-g++}"
TABAN=""; RS="2,4,16,64"; RZ="4,16,64"; HIZLI=0
while [ $# -gt 0 ]; do
  case "$1" in
    --taban) TABAN="$2"; shift 2;;
    --ranks-say) RS="$2"; shift 2;;
    --ranks-zaman) RZ="$2"; shift 2;;
    --hizli) HIZLI=1; shift;;
    *) echo "bilinmeyen argüman: $1" >&2; exit 2;;
  esac
done
case "$(realpath -m "$OUT")/" in "$DIR"/*) echo "HATA: çıktı dizini kaynak klasörünün içinde" >&2; exit 2;; esac
mkdir -p "$OUT"
FAIL=0
derle() {   # derle KÖK ÇIKTI
  $CXX -std=c++17 -O2 -Wall -Wextra -pthread -I"$1/src" "$1/tests/linsolve_birlestirme_main.cpp" "$1/src/linearAlgebra/linsolve.cpp" $( [ -f "$1/src/core/ThreadPool.cpp" ] && echo "$1/src/core/ThreadPool.cpp" ) "$1/src/parallel/communication/comm_thread.cpp" -o "$2" >"$2.log" 2>&1 \
    || { cat "$2.log"; exit 1; }
  local nw; nw=$(grep -c "warning:" "$2.log"); echo "derlendi: $(basename "$2"), uyarı: $nw"; [ "$nw" -eq 0 ] || { cat "$2.log"; exit 1; }
}
derle "$DIR" "$OUT/lb_yeni"
"$OUT/lb_yeni" --bit > "$OUT/bit_yeni.txt" || { echo "[GEÇMEDİ] --bit koşusu"; FAIL=1; }
echo "bit özeti satırı: $(grep -c '^BIT' "$OUT/bit_yeni.txt")"
if [ -n "$TABAN" ]; then
  # taban: kendi src'si (başlıklar dahil) + bu testin kopyası; ODR karışmasın diye "../src/..." göreli include'lar taban src'sine gider
  mkdir -p "$OUT/tb/tests"; cp "$DIR/tests/linsolve_birlestirme_main.cpp" "$OUT/tb/tests/"; ln -sfn "$TABAN/src" "$OUT/tb/src"
  derle "$OUT/tb" "$OUT/lb_taban"
  "$OUT/lb_taban" --bit > "$OUT/bit_taban.txt" || FAIL=1
  if diff -q "$OUT/bit_taban.txt" "$OUT/bit_yeni.txt" >/dev/null; then echo "[GEÇTİ]  bit özeti eski/yeni AYNI"
  else echo "[GEÇMEDİ] bit özeti farklı:"; diff "$OUT/bit_taban.txt" "$OUT/bit_yeni.txt" | head -20; FAIL=1; fi
  "$OUT/lb_taban" --say --ranks "$RS" --nz 128 | sed 's/^/TABAN /' | grep -v GENEL
fi
"$OUT/lb_yeni" --say --ranks "$RS" --nz 128 | sed 's/^/YENİ  /' | grep -v GENEL
# denetim: PCG <= 3, PBiCGStab <= 5 allreduce/iterasyon. Hızlandırma 5 (2026-12-12): kalıntı denetimi artık hemen
# indirgeniyor (birleşik "bekleyen denetim" son yinelemede önkoşul+Amul boşa harcıyordu; rank içi allreduce ~5 us).
# Eski sınırlar (birleşik yol): PCG <= 2, PBiCGStab <= 3.
"$OUT/lb_yeni" --say --ranks "$RS" --nz 128 | awk '
  /PCG/ && /allreduce\/iter=/ { split($4,a,"="); if (a[2] > 3.001) bad=1 }
  /PBiCGStab/ && /allreduce\/iter=/ { split($4,a,"="); if (a[2] > 5.001) bad=1 }
  END { exit bad }' && echo "[GEÇTİ]  allreduce/iterasyon: PCG <= 3, PBiCGStab <= 5" || { echo "[GEÇMEDİ] allreduce/iterasyon sınırı aşıldı"; FAIL=1; }
if [ "$HIZLI" -eq 0 ]; then
  "$OUT/lb_yeni" --zaman --ranks "$RZ" --nx 24 --ny 24 --nz 128 | grep -v GENEL
fi
[ "$FAIL" -eq 0 ] && echo "GENEL: BAŞARILI" || echo "GENEL: BAŞARISIZ"
exit "$FAIL"
