#!/usr/bin/env bash
# OSCAR Private — bit kapısı ek vakaları: regresyonun kapsamadığı yolları (tüm sıcaklık sınır koşulu tipleri, kütle debisi
# girişi, açıklıkta geri akış, türbülanslı enerji, --np paralel) kısa koşularla çalıştırır. Referans YOKTUR: çıktılar yalnız
# taban ↔ PR bit karşılaştırması içindir (tests/bit_karsilastir.py).
# Kullanım: bash tests/bit_vakalar/kos.sh <cozucu> <calisma_dizini>
#   <calisma_dizini>/seri/out_*  ve  <calisma_dizini>/np3/out_*  üretir.
set -u
B="$1"; W="$2"; D="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
rc=0
for kip in seri np3; do
  mkdir -p "$W/$kip"
  for v in "$D"/tb_*.json; do
    ad="$(basename "$v" .json)"; cp "$v" "$W/$kip/"
    ek=(); [ "$kip" = np3 ] && ek=(--np 3)
    ( cd "$W/$kip" && "$B" "$ad.json" "${ek[@]}" > "$ad.log" 2>&1 ) || { echo "HATA: $kip/$ad (bkz. $W/$kip/$ad.log)"; rc=1; }
  done
done
exit $rc
