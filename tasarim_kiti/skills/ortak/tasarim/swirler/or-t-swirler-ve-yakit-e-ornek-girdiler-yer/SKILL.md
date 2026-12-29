---
name: or-t-swirler-ve-yakit-e-ornek-girdiler-yer
description: "Swirler ve yakıt enjeksiyonu: Örnek (girdiler yer tutucudur; çıktılar bu depodaki araçlardan alınmıştır, kendi çağrınla doğrula). Swirler boyutu ve swirl sayısını, enjektör sayısını ve yakıt enjektörü türünü (basınçlı, hava üflemeli, buharlaştırıcı, savurmalı) seçmek ve boyutlandırmak gerektiğinde k"
---

# Swirler ve yakıt enjeksiyonu — Örnek (girdiler yer tutucudur; çıktılar bu depodaki araçlardan alınmıştır, kendi çağrınla doğrula)

Mimari: ortak · Grup: tasarim / swirler. Aynı konunun diğer parçaları: `or-t-swirler-ve-yakit-e-amac`, `or-t-swirler-ve-yakit-e-girdiler-si`, `or-t-swirler-ve-yakit-e-adimlar`, `or-t-swirler-ve-yakit-e-hangi-sayi-hangi-a`, `or-t-swirler-ve-yakit-e-denetimler-tipik-d`, `or-t-swirler-ve-yakit-e-swirl-sayisi-geome`, `or-t-swirler-ve-yakit-e-sik-yapilan-hatala`, `or-t-swirler-ve-yakit-e-fiziksel-yon-hatir`.

Swirler başına 0,06 kg/s, P3 = 1,2·10⁶ Pa, T3 = 700 K, basınç düşümü 42 000 Pa, göbek oranı 0,5.
| Çağrı | Etkin alan | Dış çap | Göbek çapı | Swirl sayısı |
|---|---|---|---|---|
| `swirler_boyutu(..., kanat_acisi_deg=45)` | 8,4713·10⁻⁵ m² | 0,017045 m | 0,0085227 m | 0,77778 |
| `swirler_boyutu(..., kanat_acisi_deg=55)` | 8,4713·10⁻⁵ m² | 0,018926 m | 0,0094629 m | 1,1108 |

Yorum: açı 45'ten 55 dereceye çıkınca etkin alan aynı kalır, çap ve swirl sayısı artar.

### Kaynak ailesi
Beér & Chigier, *Combustion Aerodynamics* (1972); Lefebvre & Ballal, *Gas Turbine Combustion*, Bölüm 4 ve 6;
Lefebvre & McDonell, *Atomization and Sprays*; Mellor (1990).
