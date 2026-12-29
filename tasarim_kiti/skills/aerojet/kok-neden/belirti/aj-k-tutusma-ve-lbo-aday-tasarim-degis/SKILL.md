---
name: aj-k-tutusma-ve-lbo-aday-tasarim-degis
description: "Tutuşma, alev tutunma ve zayıf sönme (LBO): Aday tasarım değişiklikleri. Alev tutunmuyor, aşağı akışa kayıyor, tutuşmuyor ya da zayıf sönme (LBO) payı yetersiz olduğunda geri akış bölgesi, birincil bölge karışım oranı, sprey ve yükleme kanıtlarıyla nedeni bulur; swirler göbeğinden kanala geri akışı "
---

# Tutuşma, alev tutunma ve zayıf sönme (LBO) — Aday tasarım değişiklikleri

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-tutusma-ve-lbo-belirti-tanimi`, `aj-k-tutusma-ve-lbo-kanit-tablosu`, `aj-k-tutusma-ve-lbo-fiziksel-mekanizma`, `aj-k-tutusma-ve-lbo-atesleme-fizigi-ve`, `aj-k-tutusma-ve-lbo-yanma-dinamigi-aku`, `aj-k-tutusma-ve-lbo-sik-akil-yurutme-h`, `aj-k-tutusma-ve-lbo-kisa-ornek-ogretic`.

| Değişiklik | Beklenen yön | Yan etki / ödünleşim |
|---|---|---|
| Swirler uç yarıçapını küçült (göbek sabit) → swirler payı ↓ | PZ φ ↑, alev öne gelir, LBO payı ↑ | tam güçte PZ zengin → CO/is; swirl ve geri akış değişir |
| Birincil delik alanını azalt / sırayı aşağı akışa al | PZ'ye dönen hava ↓, PZ φ ↑ | CO için hava geç gelir; zorunlu birincil uzaklık kuralı |
| Kanat açısını artır (S ↑) | CRZ güçlenir, tutunma ↑ | swirler C_d ↓ → pay ↓, kayıp ↑; fazlası `gobek` |
| Kanat açısını azalt (S ↓) | kanala geri akış ↓ | CRZ zayıflar, tutunma ↓ |
| Birincil delikleri aşağı akışa al (geri akışı öne itiyorsa) | kanala geri akış ↓ | PZ hacmi büyür |
| Atomizasyonu iyileştir | buharlaşma öne gelir, tutuşma/LBO ↑ | alev kubbeye yaklaşır |
| PZ hacmini büyüt | yükleme ↓, süre ↑ | boy/ağırlık, NOx eğilimi ↑ |

Büyüklük: `hava_dagilimi(kayit, hedef_pz_hava=..., hedef_swirl=...)` → `tasarim` (alan oranı, kanat açısı tanjant
oranı; doğrusal ilk tahmin). Tasarım dışı noktalar için `aerojet_ister_analiz(degisiklikler={...})` ile `LBO_payi`
ve `phi_pz` oku.
