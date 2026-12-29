---
name: or-t-swirler-ve-yakit-e-girdiler-si
description: "Swirler ve yakıt enjeksiyonu: Girdiler (SI). Swirler boyutu ve swirl sayısını, enjektör sayısını ve yakıt enjektörü türünü (basınçlı, hava üflemeli, buharlaştırıcı, savurmalı) seçmek ve boyutlandırmak gerektiğinde kullan."
---

# Swirler ve yakıt enjeksiyonu — Girdiler (SI)

Mimari: ortak · Grup: tasarim / swirler. Aynı konunun diğer parçaları: `or-t-swirler-ve-yakit-e-amac`, `or-t-swirler-ve-yakit-e-adimlar`, `or-t-swirler-ve-yakit-e-hangi-sayi-hangi-a`, `or-t-swirler-ve-yakit-e-denetimler-tipik-d`, `or-t-swirler-ve-yakit-e-swirl-sayisi-geome`, `or-t-swirler-ve-yakit-e-sik-yapilan-hatala`, `or-t-swirler-ve-yakit-e-fiziksel-yon-hatir`, `or-t-swirler-ve-yakit-e-ornek-girdiler-yer`.

| Girdi | Birim | Kaynak |
|---|---|---|
| Swirler başına hava debisi | kg/s | kubbe/swirler payı × toplam hava ÷ enjektör sayısı (araçla) |
| P3, T3 | Pa, K | ister |
| Swirler basınç düşümü | Pa | genellikle liner basınç düşümü ΔP_L |
| Kanat açısı | derece | tasarım kararı, varsayılan 45 |
| Göbek/dış çap oranı | — | araç varsayılanı 0,5; ister varsayılanı 0,55 |
| Yakıt debisi aralığı (rölanti – en yüksek güç) | kg/s | `termodinamik-far-alev` |
| Yakıt besleme basıncı sınırı | Pa | yakıt sistemi |
| Yakıt özellikleri (yoğunluk, viskozite, yüzey gerilimi) | kg/m³, Pa·s, N/m | yakıt verisi |
