---
name: or-t-liner-sogutma-ve-d-denetimler-tipik-d
description: "Liner soğutma ve duvar sıcaklığı: Denetimler (tipik; **doğrulanmalı**). Liner metal sıcaklığını ışınım ve taşınım dengesiyle hesaplamak, soğutma türünü (film, efüzyon, ısıl bariyer kaplama, soğutmasız) ve soğutma havası oranını belirlemek gerektiğinde kullan."
---

# Liner soğutma ve duvar sıcaklığı — Denetimler (tipik; **doğrulanmalı**)

Mimari: ortak · Grup: tasarim / sogutma. Aynı konunun diğer parçaları: `or-t-liner-sogutma-ve-d-amac`, `or-t-liner-sogutma-ve-d-model-lefebvre-isi`, `or-t-liner-sogutma-ve-d-girdiler-si`, `or-t-liner-sogutma-ve-d-adimlar`, `or-t-liner-sogutma-ve-d-karar-sirasi`, `or-t-liner-sogutma-ve-d-hangi-sayi-hangi-a`, `or-t-liner-sogutma-ve-d-sik-yapilan-hatala`, `or-t-liner-sogutma-ve-d-fiziksel-yon-hatir`, `or-t-liner-sogutma-ve-d-ornek-yer-tutucu-s`.

| Büyüklük | Beklenen |
|---|---|
| En yüksek metal sıcaklığı | ≤ sınır (varsayılan 1150 K; malzemeye göre) |
| Soğutma kesri | film 0,2–0,4; efüzyon daha düşük; tavan `cooling_fraction_max` = 0,40 |
| Film üfleme oranı | 0,5–4 (korelasyon geçerlilik aralığı) |
| Metal boyunca sıcaklık farkı | ısıl gerilme ve yorulma için `.claude/skills/yanma-mekanik-kontrol` |
| Seyreltme havası (soğutma sonrası) | ≥ 0,05; değilse hava dağılımına dön |
