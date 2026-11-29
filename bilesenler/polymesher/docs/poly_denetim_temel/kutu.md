# Poly mesh denetimi: kutuCase

Sürüm `poly_denetim/1`; sonuç: **GEÇTİ**

Mesh parmak izi: `d216fbe0507e0186…`

| nokta | yüz | iç yüz | sınır yüz | hücre |
|---|---|---|---|---|
| 97933 | 142846 | 137163 | 5683 | 28242 |

## Sert denetimler

| denetim | sonuç | sayı | açıklama |
|---|---|---|---|
| aralik | geçti |  | düğüm indisleri points içinde; owner yüz sayısı kadar; neighbour <= yüz sayısı |
| yuz_dugum_sayisi | geçti | 0 | her yüzde en az 3 düğüm |
| sahip_komsu | geçti | aynı 0 / owner>nei 0 | her iç yüzde owner < neighbour ve iki farklı hücre |
| yama_duzeni | geçti |  | sınır yüzleri yamalara bitişik gruplar halinde, boundary sayılarıyla tutarlı |
| hucre_yuz_sayisi | geçti | 0 | her hücrede en az 4 yüz (yüzü olmayan hücre dahil) |
| tekrarli_dugum | geçti | 0 | bir yüzde aynı düğüm indisi iki kez |
| sifir_alan | geçti | 0 | |A| <= 1e-12 (çevre/n)^2 |
| yinelenen_yuz | geçti | 0 | aynı düğüm kümesine sahip iki yüz |
| kenar_kapali | geçti | 0 | hücrenin her kenarı tam iki kez kullanılır |
| kenar_yon | geçti | 0 | yüzler dışa yönlendirildiğinde her kenar iki zıt yönde (yüz yönü tutarlı) |
| alan_kapali | geçti | 0 | |sum A_dis| / sum |A| <= 1e-06 |
| hacim_pozitif | geçti | div 0 / yelpaze 0 | V / S^1.5 > 1e-12 (S = hücre toplam yüz alanı), iki yöntemle de |

## Bilgi

- Aynı iki hücre arasında birden çok yüz: 1122 hücre çifti, 2244 yüz (dağılım {'2': 1122}).
- Kullanılmayan nokta: 0; upper-triangular sıra bozukluğu: 0.
- Negatif yüz piramidi: 0 yüz tarafı, 0 hücre; ters alt-tet içeren hücre: 7.

## Hacim

- Toplam (diverjans) 1.500035006e-05, toplam (yelpaze) 1.500035006e-05; min 1.543e-11, max 2.900e-09; iki yöntemin en büyük bağıl farkı 2.980e-14.
- CAD hacmi 1.499469000e-05; mesh/CAD - 1 = 3.775e-04.

## BL tanıma

Duvar yamaları: walls; BL hücre 17363, BL yan yüz 52918, iç kapak yüz 17363; derinlik histogramı {'0': 0, '1': 0, '2': 0, '3': 5369, '4': 314, '5': 0, '6': 0, '7': 0, '8': 0, '9': 0, '10': 0, '11': 0, '12+': 0}.

## Ölçüler

Yön: `buyuk_kotu` = büyük değer kötü (eşik: değer > eşik sayılır); `kucuk_kotu` = küçük değer kötü (değer < eşik sayılır).  Eşitlik tetiklemez.

> Sıfır sapma (ör. üçgen yüzlerde düzlemsellik 0) geçerliliği KANITLAMAZ: üçgen her zaman düzlemdir; dejenere / ters üçgen yine de hatalı olabilir.
>
> Düzlemsellik ölçüleri bu projenin kendi tanımlarıdır; herhangi bir ticari aracın iç metriğiyle denklik iddia edilmez.

### alan

|A_vec| = |0.5 sum p_i x p_(i+1)| — yön `-`, birim uzunluk^2

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max |
|---|---|---|---|---|---|---|---|---|---|
| tum | 142846 | 0 | 1.160e-09 | 2.868e-08 | 6.910e-08 | 2.114e-07 | 9.225e-07 | 1.171e-06 | 1.786e-06 |
| ic | 137163 | 0 | 1.160e-09 | 2.833e-08 | 6.721e-08 | 1.911e-07 | 9.204e-07 | 1.174e-06 | 1.786e-06 |
| bl_yan | 52918 | 0 | 1.979e-08 | 3.250e-08 | 6.842e-08 | 1.224e-07 | 1.587e-07 | 2.213e-07 | 3.689e-07 |
| bl_kapak | 17363 | 0 | 8.199e-08 | 2.498e-07 | 3.350e-07 | 8.414e-07 | 9.317e-07 | 1.034e-06 | 1.246e-06 |
| ic_bl_disi | 66882 | 0 | 1.160e-09 | 2.156e-08 | 5.526e-08 | 3.514e-07 | 1.033e-06 | 1.263e-06 | 1.786e-06 |
| sinir:walls | 5683 | 0 | 2.030e-07 | 3.192e-07 | 3.745e-07 | 8.629e-07 | 9.426e-07 | 1.114e-06 | 1.242e-06 |

### alan_yelpaze

sum |t_i|, yüz merkezi c_f etrafında yelpaze üçgen alanları — yön `-`, birim uzunluk^2

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max |
|---|---|---|---|---|---|---|---|---|---|
| tum | 142846 | 0 | 1.160e-09 | 2.879e-08 | 6.947e-08 | 2.122e-07 | 9.285e-07 | 1.180e-06 | 1.804e-06 |
| ic | 137163 | 0 | 1.160e-09 | 2.839e-08 | 6.759e-08 | 1.918e-07 | 9.273e-07 | 1.184e-06 | 1.804e-06 |
| bl_yan | 52918 | 0 | 1.979e-08 | 3.251e-08 | 6.847e-08 | 1.225e-07 | 1.588e-07 | 2.213e-07 | 3.689e-07 |
| bl_kapak | 17363 | 0 | 8.354e-08 | 2.503e-07 | 3.354e-07 | 8.415e-07 | 9.327e-07 | 1.035e-06 | 1.249e-06 |
| ic_bl_disi | 66882 | 0 | 1.160e-09 | 2.163e-08 | 5.577e-08 | 3.535e-07 | 1.042e-06 | 1.276e-06 | 1.804e-06 |
| sinir:walls | 5683 | 0 | 2.030e-07 | 3.192e-07 | 3.745e-07 | 8.629e-07 | 9.426e-07 | 1.114e-06 | 1.242e-06 |

### duzlem_a

(a) |sum t_i| / sum |t_i|, c_f etrafında yelpaze (1 = düz) — yön `kucuk_kotu`, birim -

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max | <0.8 | <0.99 | <0.999 | <0.999999 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tum | 142846 | 0 | 0.7574 | 0.9569 | 0.9817 | 0.9998 | 1 | 1 | 1 | 4 | 14439 | 48490 | 104109 |
| ic | 137163 | 0 | 0.7574 | 0.9562 | 0.9811 | 0.9997 | 1 | 1 | 1 | 4 | 14439 | 47971 | 103443 |
| bl_yan | 52918 | 0 | 0.886 | 0.9981 | 0.9992 | 1 | 1 | 1 | 1 | 0 | 95 | 1737 | 30717 |
| bl_kapak | 17363 | 0 | 0.9453 | 0.9959 | 0.9988 | 1 | 1 | 1 | 1 | 0 | 57 | 2065 | 11090 |
| ic_bl_disi | 66882 | 0 | 0.7574 | 0.9428 | 0.9712 | 0.9974 | 1 | 1 | 1 | 4 | 14287 | 44169 | 61636 |
| sinir:walls | 5683 | 0 | 0.9967 | 0.9984 | 0.999 | 1 | 1 | 1 | 1 | 0 | 0 | 519 | 666 |

En kötü (tümü, kimlik:değer): 62468:0.7574, 49486:0.7688, 62466:0.7808, 120051:0.7966, 62469:0.8006

### duzlem_b

(b) max |(p_i - c_f).n| / sqrt(|A|), alan ağırlıklı ortalama düzleme en büyük düğüm uzaklığı — yön `buyuk_kotu`, birim -

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max | >1e-06 | >0.001 | >0.01 | >0.05 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tum | 142846 | 0 | 0 | 0 | 0 | 0.009144 | 0.09324 | 0.144 | 0.4329 | 122068 | 101122 | 68434 | 23416 |
| ic | 137163 | 0 | 0 | 0 | 3.343e-12 | 0.009807 | 0.09468 | 0.1452 | 0.4329 | 121402 | 100456 | 67768 | 23416 |
| bl_yan | 52918 | 0 | 0 | 0 | 6.528e-12 | 0.001395 | 0.01649 | 0.02789 | 0.2332 | 44267 | 28580 | 10265 | 192 |
| bl_kapak | 17363 | 0 | 0 | 1.232e-12 | 3.640e-10 | 0.002319 | 0.02362 | 0.0401 | 0.1468 | 14548 | 10550 | 3966 | 107 |
| ic_bl_disi | 66882 | 0 | 0 | 0 | 1.745e-14 | 0.03462 | 0.118 | 0.1659 | 0.4329 | 62587 | 61326 | 53537 | 23117 |
| sinir:walls | 5683 | 0 | 0 | 0 | 0 | 0 | 0.02176 | 0.02561 | 0.03358 | 666 | 666 | 666 | 0 |

En kötü (tümü, kimlik:değer): 62466:0.4329, 21325:0.3673, 69178:0.3647, 49488:0.3549, 88594:0.3477

### duzlem_c_derece

(c) max_i atan2(|t_i x n|, |t_i . n|): yelpaze üçgen normalinin yüz normal doğrusuna eğimi (0..90; ters dönmüş üçgen eğim olarak sayılmaz, ayrıca sayılır) — yön `buyuk_kotu`, birim derece

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max | >0.01 | >1 | >5 | >10 | >20 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tum | 142846 | 0 | 0 | 0 | 0 | 1.693 | 20.52 | 34.74 | 89.99 | 113975 | 81970 | 41609 | 24253 | 7611 |
| ic | 137163 | 0 | 0 | 0 | 5.862e-10 | 1.775 | 20.86 | 35.11 | 89.99 | 113309 | 81304 | 41555 | 24253 | 7611 |
| bl_yan | 52918 | 0 | 0 | 0 | 1.213e-09 | 0.2523 | 2.986 | 4.575 | 59.91 | 37807 | 18200 | 393 | 97 | 23 |
| bl_kapak | 17363 | 0 | 0 | 1.983e-10 | 5.656e-08 | 0.3805 | 3.877 | 7.864 | 52.87 | 13123 | 5684 | 509 | 95 | 6 |
| ic_bl_disi | 66882 | 0 | 0 | 0 | 3.155e-12 | 6.946 | 27.06 | 42.57 | 89.99 | 62379 | 57420 | 40653 | 24061 | 7582 |
| sinir:walls | 5683 | 0 | 0 | 0 | 0 | 0 | 3.099 | 4.305 | 7.539 | 666 | 666 | 54 | 0 | 0 |

En kötü (tümü, kimlik:değer): 26525:89.99, 114634:89.66, 62421:84.08, 69185:83.9, 49486:83.82

### duzlem_d_derece

(d) yalnız dörtgen: iki köşegen bölünmesinin üçgen normalleri arası açının KÜÇÜĞÜ — yön `buyuk_kotu`, birim derece

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max | >0.01 | >1 | >5 | >10 | >20 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tum | 142846 | 70446 | 0 | 0 | 5.969e-08 | 1.393 | 17.11 | 34.11 | 89.33 | 58385 | 39854 | 15494 | 7534 | 2711 |
| ic | 137163 | 64764 | 0 | 0 | 5.970e-08 | 1.393 | 17.11 | 34.11 | 89.33 | 58385 | 39854 | 15494 | 7534 | 2711 |
| bl_yan | 52918 | 0 | 0 | 0 | 2.464e-09 | 0.4874 | 5.669 | 8.756 | 76.63 | 39787 | 23192 | 3960 | 391 | 112 |
| bl_kapak | 17363 | 17359 | 5.869e-13 | 1.064e-12 | 2.973e-12 | 1.666e-11 | 24.69 | 28.17 | 29.04 | 1 | 1 | 1 | 1 | 1 |
| ic_bl_disi | 66882 | 47405 | 3.716e-15 | 2.418e-12 | 0.03617 | 6.791 | 30.62 | 48.31 | 89.33 | 18597 | 16661 | 11533 | 7142 | 2598 |
| sinir:walls | 5683 | 5682 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

En kötü (tümü, kimlik:değer): 68971:89.33, 62469:88.65, 107170:86.22, 62468:85.21, 57693:84.53

### duzlem_d_max_derece

(d') yalnız dörtgen: iki köşegen açısının BÜYÜĞÜ (içbükey dörtgende 180'e gider) — yön `buyuk_kotu`, birim derece

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max | >1 | >10 | >90 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tum | 142846 | 70446 | 0 | 0 | 5.986e-08 | 1.671 | 20.26 | 42 | 180 | 41045 | 9019 | 106 |
| ic | 137163 | 64764 | 0 | 0 | 5.992e-08 | 1.671 | 20.26 | 42 | 180 | 41045 | 9019 | 106 |
| bl_yan | 52918 | 0 | 0 | 0 | 2.591e-09 | 0.5927 | 7.177 | 11.59 | 91.18 | 24217 | 879 | 1 |
| bl_kapak | 17363 | 17359 | 6.318e-13 | 1.201e-12 | 3.476e-12 | 2.041e-11 | 28.09 | 32.06 | 33.05 | 1 | 1 | 0 |
| ic_bl_disi | 66882 | 47405 | 4.671e-15 | 2.791e-12 | 0.04154 | 7.785 | 37.12 | 69.88 | 180 | 16827 | 8139 | 105 |
| sinir:walls | 5683 | 5682 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

En kötü (tümü, kimlik:değer): 51035:180, 23772:179.6, 90219:179.5, 36169:178.9, 44167:176.9

### kenar_orani

yüzün en kısa kenarı / aynı yüzün en uzun kenarı — yön `kucuk_kotu`, birim -

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max | <0.01 | <0.05 | <0.1 | <0.2 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tum | 142846 | 0 | 0.01969 | 0.1031 | 0.1798 | 0.4339 | 0.9902 | 1 | 1 | 0 | 20 | 1289 | 9132 |
| ic | 137163 | 0 | 0.01969 | 0.102 | 0.1765 | 0.421 | 0.96 | 1 | 1 | 0 | 20 | 1289 | 9132 |
| bl_yan | 52918 | 0 | 0.1726 | 0.298 | 0.3148 | 0.3931 | 0.6949 | 0.8885 | 0.98 | 0 | 0 | 0 | 3 |
| bl_kapak | 17363 | 0 | 0.1495 | 0.3324 | 0.405 | 0.9078 | 1 | 1 | 1 | 0 | 0 | 0 | 1 |
| ic_bl_disi | 66882 | 0 | 0.01969 | 0.0845 | 0.1325 | 0.3996 | 0.7756 | 0.8857 | 0.9897 | 0 | 20 | 1289 | 9128 |
| sinir:walls | 5683 | 0 | 0.3255 | 0.3768 | 0.4425 | 0.945 | 1 | 1 | 1 | 0 | 0 | 0 | 0 |

En kötü (tümü, kimlik:değer): 12791:0.01969, 17862:0.02157, 41938:0.03129, 42035:0.03195, 101973:0.03488

### ic_aci_max_derece

yüzün en büyük iç açısı (yüz normaline göre işaretli; >180 = içbükey köşe) — yön `buyuk_kotu`, birim derece

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max | >180 | >190 | >200 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tum | 142846 | 0 | 60.48 | 76.42 | 90 | 120 | 153.3 | 180.2 | 348.8 | 1722 | 158 | 77 |
| ic | 137163 | 0 | 60.48 | 75.91 | 90 | 118.1 | 152.4 | 180.2 | 348.8 | 1631 | 158 | 77 |
| bl_yan | 52918 | 0 | 90 | 90 | 90 | 92.92 | 132.3 | 142.5 | 162.4 | 0 | 0 | 0 |
| bl_kapak | 17363 | 0 | 94.21 | 113.7 | 120 | 123 | 180.4 | 184.5 | 193.7 | 1333 | 6 | 0 |
| ic_bl_disi | 66882 | 0 | 60.48 | 69.7 | 94 | 127.6 | 155.1 | 169.6 | 348.8 | 298 | 152 | 77 |
| sinir:walls | 5683 | 0 | 90.59 | 111.9 | 119.4 | 121.2 | 180 | 180 | 186.7 | 91 | 0 | 0 |

En kötü (tümü, kimlik:değer): 69977:348.8, 69185:345, 26527:344.5, 26210:278.8, 114634:262.6

### icbukey_aci_derece

OpenFOAM faceConcavity tanımı: içbükey köşelerde asin(|e_prev x e_next|), 0..90 — yön `buyuk_kotu`, birim derece

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max | >10 |
|---|---|---|---|---|---|---|---|---|---|---|
| tum | 142846 | 0 | 0 | 0 | 0 | 0 | 0 | 0.3628 | 89.83 | 269 |
| ic | 137163 | 0 | 0 | 0 | 0 | 0 | 0 | 0.3026 | 89.83 | 269 |
| bl_yan | 52918 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| bl_kapak | 17363 | 0 | 0 | 0 | 0 | 0 | 0.6423 | 6.872 | 13.79 | 12 |
| ic_bl_disi | 66882 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 89.83 | 257 |
| sinir:walls | 5683 | 0 | 0 | 0 | 0 | 0 | 0 | 6.667 | 6.667 | 0 |

En kötü (tümü, kimlik:değer): 69185:89.83, 17536:89.66, 26210:88.53, 131581:86.55, 52630:85.96

### ortogonal_olmama_derece

acos(A.d/(|A||d|)), d = komşu hücre merkezi - sahip hücre merkezi (iç ve periyodik yüzler) — yön `buyuk_kotu`, birim derece

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max | >45 | >65 | >70 | >80 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tum | 142846 | 5683 | 0 | 1.708e-06 | 8.633e-04 | 4.991 | 33.64 | 44.26 | 64.69 | 1152 | 0 | 0 | 0 |
| ic | 137163 | 0 | 0 | 1.708e-06 | 8.633e-04 | 4.991 | 33.64 | 44.26 | 64.69 | 1152 | 0 | 0 | 0 |
| bl_yan | 52918 | 0 | 0 | 0 | 2.150e-05 | 3.436 | 38.48 | 44.38 | 53.94 | 395 | 0 | 0 | 0 |
| bl_kapak | 17363 | 0 | 0 | 8.538e-07 | 2.196e-04 | 6.758 | 43.7 | 46.92 | 50.52 | 720 | 0 | 0 | 0 |
| ic_bl_disi | 66882 | 0 | 0.01725 | 0.5796 | 1.351 | 5.419 | 16.62 | 25.52 | 64.69 | 37 | 0 | 0 | 0 |

En kötü (tümü, kimlik:değer): 87566:64.69, 78083:62.32, 105944:56.94, 59594:55.33, 114633:55.18

### hacim

diverjans teoremi: V = 1/3 sum_f s_f (c_f - X0).A_f, X0 küresel — yön `kucuk_kotu`, birim uzunluk^3

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max |
|---|---|---|---|---|---|---|---|---|---|
| tum | 28242 | 0 | 1.543e-11 | 4.137e-11 | 5.595e-11 | 2.049e-10 | 1.881e-09 | 2.217e-09 | 2.900e-09 |
| bl | 17363 | 0 | 1.543e-11 | 3.801e-11 | 5.129e-11 | 1.637e-10 | 2.356e-10 | 2.670e-10 | 4.435e-10 |
| bl_disi | 10879 | 0 | 2.268e-11 | 7.318e-11 | 2.069e-10 | 1.240e-09 | 2.092e-09 | 2.368e-09 | 2.900e-09 |

En kötü (tümü, kimlik:değer): 17300:1.543e-11, 872:1.685e-11, 18434:1.698e-11, 74:1.766e-11, 28198:1.787e-11

### hacim_yelpaze

hücre merkezi C etrafında yelpaze piramitleri: sum s (c_f-C).t_i/3 — yön `kucuk_kotu`, birim uzunluk^3

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max |
|---|---|---|---|---|---|---|---|---|---|
| tum | 28242 | 0 | 1.543e-11 | 4.137e-11 | 5.595e-11 | 2.049e-10 | 1.881e-09 | 2.217e-09 | 2.900e-09 |
| bl | 17363 | 0 | 1.543e-11 | 3.801e-11 | 5.129e-11 | 1.637e-10 | 2.356e-10 | 2.670e-10 | 4.435e-10 |
| bl_disi | 10879 | 0 | 2.268e-11 | 7.318e-11 | 2.069e-10 | 1.240e-09 | 2.092e-09 | 2.368e-09 | 2.900e-09 |

En kötü (tümü, kimlik:değer): 17300:1.543e-11, 872:1.685e-11, 18434:1.698e-11, 74:1.766e-11, 28198:1.787e-11

### kapalilik

|sum s_f A_f| / sum |A_f| (0 = kapalı) — yön `buyuk_kotu`, birim -

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max | >1e-12 | >1e-09 | >1e-06 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tum | 28242 | 0 | 0 | 0 | 5.258e-18 | 3.989e-17 | 8.532e-17 | 1.119e-16 | 2.145e-16 | 0 | 0 | 0 |
| bl | 17363 | 0 | 0 | 0 | 4.652e-18 | 4.129e-17 | 8.872e-17 | 1.212e-16 | 2.145e-16 | 0 | 0 | 0 |
| bl_disi | 10879 | 0 | 0 | 0 | 7.449e-18 | 3.743e-17 | 7.287e-17 | 9.488e-17 | 1.552e-16 | 0 | 0 | 0 |

En kötü (tümü, kimlik:değer): 28187:2.145e-16, 25408:2.087e-16, 6451:1.799e-16, 27295:1.776e-16, 6799:1.757e-16

### yuz_alan_orani_hucre

hücrenin en küçük yüz alanı / hücrenin toplam yüz alanı — yön `kucuk_kotu`, birim -

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max | <0.0001 | <0.001 | <0.01 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tum | 28242 | 0 | 2.306e-04 | 0.001402 | 0.003556 | 0.04143 | 0.05872 | 0.07316 | 0.1254 | 0 | 147 | 4715 |
| bl | 17363 | 0 | 0.01764 | 0.02365 | 0.02772 | 0.04632 | 0.05877 | 0.07531 | 0.1254 | 0 | 0 | 0 |
| bl_disi | 10879 | 0 | 2.306e-04 | 8.661e-04 | 0.00201 | 0.0121 | 0.05271 | 0.06365 | 0.08295 | 0 | 147 | 4715 |

En kötü (tümü, kimlik:değer): 15197:2.306e-04, 16446:2.566e-04, 16499:2.657e-04, 4763:2.802e-04, 23859:2.993e-04

### yuz_alan_orani_enbuyuk

hücrenin en küçük yüz alanı / en büyük yüz alanı — yön `kucuk_kotu`, birim -

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max | <0.001 | <0.01 | <0.05 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tum | 28242 | 0 | 0.001631 | 0.009304 | 0.023 | 0.1241 | 0.2075 | 0.2647 | 0.5501 | 0 | 333 | 3963 |
| bl | 17363 | 0 | 0.05068 | 0.07291 | 0.08479 | 0.1339 | 0.1813 | 0.2511 | 0.5501 | 0 | 0 | 0 |
| bl_disi | 10879 | 0 | 0.001631 | 0.005629 | 0.01304 | 0.06895 | 0.2279 | 0.283 | 0.5192 | 0 | 333 | 3963 |

En kötü (tümü, kimlik:değer): 16446:0.001631, 4763:0.00166, 6351:0.001792, 15197:0.001811, 16499:0.001854

### alt_tet_orani

en küçük alt-tet hacmi (C, c_f, p_i, p_i+1) / (V / alt-tet sayısı); < 0 ters alt-tet — yön `kucuk_kotu`, birim -

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max | <0 | <0.01 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| tum | 28242 | 0 | -0.05378 | 0.03896 | 0.08391 | 0.7989 | 1 | 1 | 1 | 7 | 22 |
| bl | 17363 | 0 | 0.153 | 0.5244 | 0.6385 | 0.9575 | 1 | 1 | 1 | 0 | 0 |
| bl_disi | 10879 | 0 | -0.05378 | 0.0236 | 0.05321 | 0.1836 | 0.5631 | 0.6792 | 0.7896 | 7 | 22 |

En kötü (tümü, kimlik:değer): 26583:-0.05378, 26945:-0.04478, 5853:-0.02132, 26570:-0.01448, 9992:-0.004248

### hacim_c0

V_c0 = 1/3 sum_f s_f A_f.(c0_f - r_c): yüz merkezi = köşe ortalaması c0 (köşe ortalaması etrafında yelpaze), r_c = yüz merkezlerinin ortalaması; mutlak değer yok — yön `kucuk_kotu`, birim uzunluk^3

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max |
|---|---|---|---|---|---|---|---|---|---|
| tum | 28242 | 0 | 1.543e-11 | 4.138e-11 | 5.595e-11 | 2.049e-10 | 1.881e-09 | 2.217e-09 | 2.902e-09 |
| bl | 17363 | 0 | 1.543e-11 | 3.801e-11 | 5.129e-11 | 1.637e-10 | 2.356e-10 | 2.670e-10 | 4.435e-10 |
| bl_disi | 10879 | 0 | 2.270e-11 | 7.323e-11 | 2.067e-10 | 1.239e-09 | 2.091e-09 | 2.369e-09 | 2.902e-09 |

En kötü (tümü, kimlik:değer): 17300:1.543e-11, 872:1.685e-11, 18434:1.698e-11, 74:1.766e-11, 28198:1.787e-11

### hacim_tanim_farki

|V_c0 - V_cf| / |V_cf|: iki yüz merkezi tanımı arasındaki bağıl hacim farkı (düz yüzlerde 0; yalnız bükülmüş yüzlerden gelir) — yön `buyuk_kotu`, birim -

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max | >1e-12 | >1e-09 | >1e-06 | >0.001 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tum | 28242 | 0 | 0 | 0 | 4.741e-16 | 4.699e-06 | 0.001149 | 0.002224 | 0.007831 | 23979 | 22293 | 16359 | 1852 |
| bl | 17363 | 0 | 0 | 0 | 2.637e-16 | 1.252e-07 | 5.206e-05 | 1.688e-04 | 0.003373 | 13100 | 11414 | 5494 | 23 |
| bl_disi | 10879 | 0 | 2.075e-07 | 6.457e-06 | 3.188e-05 | 4.134e-04 | 0.001736 | 0.002966 | 0.007831 | 10879 | 10879 | 10865 | 1829 |

En kötü (tümü, kimlik:değer): 26945:0.007831, 22290:0.006567, 3655:0.006209, 19034:0.005972, 24557:0.005751

### hacim_orani_R

R_ij = max(V_i/V_j, V_j/V_i) >= 1, yalnız iç yüzler (yüz paylaşan komşular; sınır ve periyodik yüzler atlanır); V <= 0 içeren yüz tanımsız (fiziksel ölçü) — yön `buyuk_kotu`, birim -

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max | >1.2 | >1.5 | >2 | >3 | >5 | >10 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ic | 137163 | 0 | 1 | 1 | 1 | 1.185 | 3.466 | 5.24 | 17.86 | 62476 | 37465 | 25189 | 10765 | 1668 | 73 |
| cift:bl-bl | 62796 | 0 | 1 | 1 | 1 | 1.065 | 2.316 | 3.107 | 5.068 | 14097 | 8128 | 4864 | 718 | 2 | 0 |
| cift:bl-cekirdek | 7485 | 0 | 1 | 1.092 | 1.31 | 2.204 | 4.709 | 8.265 | 17.86 | 7305 | 6387 | 4567 | 1266 | 345 | 41 |
| cift:cekirdek-cekirdek | 66882 | 0 | 1 | 1.004 | 1.021 | 1.29 | 4.049 | 5.747 | 12.59 | 41074 | 22950 | 15758 | 8781 | 1321 | 32 |

### hacim_gecis_SC

SC_i = max_j R_ij (fiziksel); karşılaştırılabilir komşusu olmayan hücre 'komşu yok' olarak ayrı sayılır ve dağılıma girmez (uyumluluk değeri 0) — yön `buyuk_kotu`, birim -

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max | >1.2 | >1.5 | >2 | >3 | >5 | >10 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tum | 28242 | 0 | 1.134 | 1.164 | 1.186 | 2.272 | 5.689 | 8.449 | 17.86 | 22837 | 19800 | 16081 | 8730 | 2224 | 130 |
| bl | 17363 | 0 | 1.134 | 1.163 | 1.178 | 1.946 | 3.557 | 6.425 | 17.86 | 11965 | 10146 | 8427 | 2068 | 301 | 41 |
| bl_disi | 10879 | 0 | 1.141 | 1.299 | 1.397 | 3.415 | 6.791 | 9.656 | 17.86 | 10872 | 9654 | 7654 | 6662 | 1923 | 89 |

En kötü (tümü, kimlik:değer): 28063:17.86, 28055:17.86, 2937:17.19, 1886:17.19, 23333:17.18

### hacim_gecis_SC_korumali

korumalı SC: V -> [eps, DBL_MAX], q = V_i*/V_j*; q < eps -> DBL_MAX, q < 1 -> 1/q; komşular üzerinde max (eps rapor edilir; birim bağımlı) — yön `buyuk_kotu`, birim -

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max | >1.2 | >1.5 | >2 | >3 | >5 | >10 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tum | 28242 | 0 | 1.134 | 1.164 | 1.186 | 2.272 | 5.689 | 8.449 | 17.86 | 22837 | 19800 | 16081 | 8730 | 2224 | 130 |
| bl | 17363 | 0 | 1.134 | 1.163 | 1.178 | 1.946 | 3.557 | 6.425 | 17.86 | 11965 | 10146 | 8427 | 2068 | 301 | 41 |
| bl_disi | 10879 | 0 | 1.141 | 1.299 | 1.397 | 3.415 | 6.791 | 9.656 | 17.86 | 10872 | 9654 | 7654 | 6662 | 1923 | 89 |

En kötü (tümü, kimlik:değer): 28063:17.86, 28055:17.86, 2937:17.19, 1886:17.19, 23333:17.18

### SC_kup_koku

SC^(1/3): eşdeğer hacim tabanlı uzunluk oranı (gerçek kenar oranı DEĞİL) — yön `buyuk_kotu`, birim -

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max | >1.0627 | >1.1447 | >1.2599 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tum | 28242 | 0 | 1.043 | 1.052 | 1.059 | 1.315 | 1.785 | 2.037 | 2.614 | 22836 | 19802 | 16082 |
| bl | 17363 | 0 | 1.043 | 1.052 | 1.056 | 1.248 | 1.526 | 1.859 | 2.614 | 11964 | 10147 | 8428 |
| bl_disi | 10879 | 0 | 1.045 | 1.091 | 1.118 | 1.506 | 1.894 | 2.129 | 2.614 | 10872 | 9655 | 7654 |

En kötü (tümü, kimlik:değer): 28063:2.614, 28055:2.614, 2937:2.581, 1886:2.581, 23333:2.58

### h_esdeger

h_eq = (6 sqrt2 V)^(1/3), V > 0: eşdeğer düzgün tet kenarı (genel çokyüzlünün gerçek kenar uzunluğu DEĞİL) — yön `-`, birim uzunluk

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max |
|---|---|---|---|---|---|---|---|---|---|
| tum | 28242 | 0 | 5.078e-04 | 7.054e-04 | 7.801e-04 | 0.001203 | 0.002518 | 0.00266 | 0.002909 |
| bl | 17363 | 0 | 5.078e-04 | 6.858e-04 | 7.578e-04 | 0.001116 | 0.00126 | 0.001313 | 0.001555 |
| bl_disi | 10879 | 0 | 5.773e-04 | 8.531e-04 | 0.001206 | 0.002191 | 0.002609 | 0.002719 | 0.002909 |

### ortogonal_kalite

Fluent Orthogonal Quality (pmgui/quality_fluent.py), -1..1, büyük iyi — yön `kucuk_kotu`, birim -

| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max | <0.01 | <0.05 | <0.1 | <0.2 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tum | 28242 | 0 | 0.2326 | 0.3528 | 0.4231 | 0.9517 | 1 | 1 | 1 | 0 | 0 | 0 | 0 |
| bl | 17363 | 0 | 0.2326 | 0.3397 | 0.3916 | 0.9832 | 1 | 1 | 1 | 0 | 0 | 0 | 0 |
| bl_disi | 10879 | 0 | 0.2615 | 0.6728 | 0.8075 | 0.9397 | 0.9762 | 0.9836 | 0.9925 | 0 | 0 | 0 | 0 |

En kötü (tümü, kimlik:değer): 4906:0.2326, 11374:0.2327, 8165:0.2363, 10254:0.2382, 4782:0.2422

## Yüz sayımları

| grup | yüz | üçgen | dörtgen | çokgen | içbükey | içbükey>10° | ters yelpaze üçgenli | doğrusal köşeli | sıfır kenarlı | çok küçük alan |
|---|---|---|---|---|---|---|---|---|---|---|
| tum | 142846 | 2603 | 72400 | 67843 | 1722 | 269 | 4 | 641 | 0 | 0 |
| ic | 137163 | 2603 | 72399 | 62161 | 1631 | 269 | 4 | 0 | 0 | 0 |
| bl_yan | 52918 | 0 | 52918 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| bl_kapak | 17363 | 0 | 4 | 17359 | 1333 | 12 | 0 | 0 | 0 | 0 |
| ic_bl_disi | 66882 | 2603 | 19477 | 44802 | 298 | 257 | 4 | 0 | 0 | 0 |
| sinir:walls | 5683 | 0 | 1 | 5682 | 91 | 0 | 0 | 641 | 0 | 0 |

## Hacim geçişi (komşu hacim oranı)

V_c = 1/3 sum_f s_f A_f.(c_f - r_c), c_f işaretli ağırlıklı yüz merkezi, r_c = yüz merkezlerinin ortalaması (= hacim_yelpaze).  Komşu: yüz paylaşan hücreler (iç yüzler); sınır ve periyodik yüzler atlanır; aynı çift arasındaki birden çok yüz aynı R'yi tekrarlar.  eşik sayımı R > eşik (eşitlik sayılmaz); R >= 1 tanım gereği.  Korumalı ölçü eps = 1.17576e-16 (1e-12 * (sınır kutusu köşegeni)^3).

- Karşılaştırılabilir komşusu olmayan hücre ('komşu yok'): 0 (yalnız sınır yüzlü 0, komşuları geçersiz 0); V <= 0 nedeniyle tanımsız iç yüz: 0.
- SC^(1/3) eşdeğer hacim tabanlı uzunluk oranıdır, gerçek kenar oranı değildir. h_eq = (6 sqrt2 V)^(1/3) eşdeğer düzgün tet kenarıdır, genel çokyüzlünün gerçek kenarı değildir.
- İki yüz merkezi tanımıyla hacim (|V_c0 - V_cf|/|V_cf|): en büyük 0.007831; bükülmüş yüzlü hücrelerde (28071) 0.007831, düz yüzlü hücrelerde 6.953e-15.

| hücre grubu | n | V_min | V_max | SC P50 | P90 | P99 | P99.9 | max SC | max SC^(1/3) | h_eq min | h_eq max | en kötü hücreler (id:SC) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tum | 28242 | 1.543e-11 | 2.900e-09 | 2.272 | 4.65 | 8.449 | 13.06 | 17.86 | 2.614 | 5.078e-04 | 0.002909 | 28063:17.86, 28055:17.86, 2937:17.19, 1886:17.19, 23333:17.18 |
| bl | 17363 | 1.543e-11 | 4.435e-10 | 1.946 | 3.14 | 6.425 | 12.83 | 17.86 | 2.614 | 5.078e-04 | 0.001555 | 28055:17.86, 1886:17.19, 22337:17.18, 7895:16.75, 3650:15.77 |
| cekirdek | 10879 | 2.268e-11 | 2.900e-09 | 3.415 | 5.77 | 9.656 | 13.18 | 17.86 | 2.614 | 5.773e-04 | 0.002909 | 28063:17.86, 2937:17.19, 23333:17.18, 8886:16.75, 4788:15.77 |

| yüz çifti | yüz | R P50 | P90 | P99 | P99.9 | max R | >1.2 | >1.5 | >2 | >3 | >5 | >10 | en kötü yüzler (id:R) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bl-bl | 62796 | 1.065 | 1.716 | 3.107 | 4.047 | 5.068 | 14097 | 8128 | 4864 | 718 | 2 | 0 | 37520:5.068, 37641:5.008, 62863:4.834, 31664:4.811, 34278:4.776 |
| bl-cekirdek | 7485 | 2.204 | 3.415 | 8.265 | 13.52 | 17.86 | 7305 | 6387 | 4567 | 1266 | 345 | 41 | 136547:17.86, 8198:17.19, 106936:17.18, 36229:16.75, 15952:15.77 |
| cekirdek-cekirdek | 66882 | 1.29 | 3.316 | 5.747 | 9.102 | 12.59 | 41074 | 22950 | 15758 | 8781 | 1321 | 32 | 63611:12.59, 136587:12.46, 22797:12.27, 106891:12.22, 132179:12.21 |
| tum | 137163 | 1.185 | 2.735 | 5.24 | 8.785 | 17.86 | 62476 | 37465 | 25189 | 10765 | 1668 | 73 | 136547:17.86, 8198:17.19, 106936:17.18, 36229:16.75, 15952:15.77 |

## BL → çekirdek arayüzü

- BL hücresi: tools/bl_olcum.py sıkı prizma sütun yürüyüşünde tanınan hücre (duvar yamalarından).
- Son katman prizması: üst kapak yüzü bir İÇ yüz olan ve o yüzün öbür tarafındaki hücre BL hücresi OLMAYAN tanınan hücre. Arayüz yüzü = bu üst kapak yüzü (her sütunda en çok bir). BL hücresi ile çekirdek hücresi arasındaki diğer iç yüzler "yan temas" olarak ayrıca sayılır.
- Halka 1: son katman prizmasıyla YÜZ paylaşan çekirdek hücreleri; halka k: halka k-1 ile yüz paylaşan, daha önce etiketlenmemiş çekirdek hücreleri.
- Arayüz yüzü başına: n_cap = yüzün çekirdeğe bakan birim normali; t_N = |(c_ust - c_alt).n_cap| (son katman prizmasının duvar tarafı ve kapak tarafı yüz merkezleri); h_cap iki tanımla: sqrt(|A_cap|) ve kapak yüzünün ortalama kenar uzunluğu; c_BL, c_core hacim merkezleri; d = c_core - c_BL; d_n = |d.n_cap|; d_t = |d - (d.n_cap) n_cap|; R = max(V_BL/V_core, V_core/V_BL). Biçim: prizma en-boy h_cap/t_N, çekirdek h_eq/h_cap (h_eq = (6 sqrt2 V)^(1/3), eşdeğer düzgün tet kenarı; gerçek kenar değil). Bu büyüklüklerin "iyi" aralıkları proje seçimidir; burada yalnız raporlanır, yargılanmaz.

BL hücresi 17363, son katman prizması 5683, arayüz yüzü 5683, yan temas yüzü 1802; halka hücre sayıları {'bl': 11680, 'bl_son': 5683, 'h1': 5233, 'h2': 2589, 'h3': 1621, 'cekirdek_derin': 1436}.

### Arayüz yüzleri — bütün mesh

| yama | yüz | büyüklük | P50 | P90 | P99 | P99.9 | min | max |
|---|---|---|---|---|---|---|---|---|
| tum_yamalar | 5683 | R | 2.274 | 3.384 | 8.669 | 14.27 | 1 | 17.86 |
| tum_yamalar | 5683 | dn_tN | 1.684 | 2.052 | 2.331 | 2.526 | 1.086 | 2.577 |
| tum_yamalar | 5683 | dt_hcap_sqrtA | 0.06284 | 0.2094 | 0.4627 | 0.9231 | 9.840e-04 | 1.204 |
| tum_yamalar | 5683 | dt_hcap_kenar | 0.1003 | 0.2952 | 0.725 | 1.196 | 0.001586 | 1.493 |
| tum_yamalar | 5683 | prizma_en_boy_sqrtA | 3.42 | 3.945 | 4.418 | 4.83 | 0.4891 | 4.916 |
| tum_yamalar | 5683 | cekirdek_heq_hcap_sqrtA | 1.775 | 2.044 | 3.618 | 4.812 | 1.208 | 7.823 |
| tum_yamalar | 5683 | t_N | 2.648e-04 | 2.721e-04 | 4.375e-04 | 5.393e-04 | 1.315e-04 | 5.854e-04 |
| tum_yamalar | 5683 | h_cap_sqrtA | 9.027e-04 | 9.476e-04 | 9.851e-04 | 0.001042 | 2.863e-04 | 0.001116 |
| yama:walls | 5683 | R | 2.274 | 3.384 | 8.669 | 14.27 | 1 | 17.86 |
| yama:walls | 5683 | dn_tN | 1.684 | 2.052 | 2.331 | 2.526 | 1.086 | 2.577 |
| yama:walls | 5683 | dt_hcap_sqrtA | 0.06284 | 0.2094 | 0.4627 | 0.9231 | 9.840e-04 | 1.204 |
| yama:walls | 5683 | dt_hcap_kenar | 0.1003 | 0.2952 | 0.725 | 1.196 | 0.001586 | 1.493 |
| yama:walls | 5683 | prizma_en_boy_sqrtA | 3.42 | 3.945 | 4.418 | 4.83 | 0.4891 | 4.916 |
| yama:walls | 5683 | cekirdek_heq_hcap_sqrtA | 1.775 | 2.044 | 3.618 | 4.812 | 1.208 | 7.823 |
| yama:walls | 5683 | t_N | 2.648e-04 | 2.721e-04 | 4.375e-04 | 5.393e-04 | 1.315e-04 | 5.854e-04 |
| yama:walls | 5683 | h_cap_sqrtA | 9.027e-04 | 9.476e-04 | 9.851e-04 | 0.001042 | 2.863e-04 | 0.001116 |

Arayüzde R > eşik: tum_yamalar: >1.2: 5591, >1.5: 4910, >2: 3678, >3: 994, >5: 271, >10: 39; yama:walls: >1.2: 5591, >1.5: 4910, >2: 3678, >3: 994, >5: 271, >10: 39

### Halkalara göre hacim geçişi — bütün mesh

| hücre etiketi | n | V_min | V_max | SC P50 | P90 | P99 | P99.9 | max |
|---|---|---|---|---|---|---|---|---|
| bl | 11680 | 1.821e-11 | 2.743e-10 | 1.252 | 2.685 | 3.778 | 4.432 | 4.811 |
| bl_son | 5683 | 1.543e-11 | 4.435e-10 | 2.524 | 3.661 | 8.913 | 14.27 | 17.86 |
| h1 | 5233 | 2.268e-11 | 2.797e-09 | 4.202 | 6.615 | 10.87 | 14.42 | 17.86 |
| h2 | 2589 | 8.127e-10 | 2.900e-09 | 3.474 | 5.295 | 8.7 | 11.06 | 12.27 |
| h3 | 1621 | 7.891e-10 | 2.680e-09 | 1.583 | 1.949 | 2.477 | 2.827 | 3.546 |
| cekirdek_derin | 1436 | 6.987e-10 | 2.641e-09 | 1.577 | 1.979 | 2.556 | 2.982 | 3.546 |

| yüz çifti | yüz | R P50 | P90 | P99 | P99.9 | max | >1.2 | >1.5 | >2 | >3 | >5 | >10 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bl-bl | 40076 | 1.054 | 1.75 | 3.087 | 3.929 | 4.746 | 8915 | 5346 | 3185 | 446 | 0 | 0 |
| bl-bl_son | 7485 | 1.161 | 1.267 | 2.221 | 3.001 | 4.811 | 1314 | 421 | 141 | 8 | 0 | 0 |
| bl_son-bl_son | 15235 | 1.031 | 2.01 | 3.402 | 4.286 | 5.068 | 3868 | 2361 | 1538 | 264 | 2 | 0 |
| bl_son-h1 | 7485 | 2.204 | 3.415 | 8.265 | 13.52 | 17.86 | 7305 | 6387 | 4567 | 1266 | 345 | 41 |
| h1-h1 | 17620 | 1.38 | 3.759 | 6.823 | 10.28 | 12.59 | 12074 | 7349 | 4578 | 2834 | 715 | 22 |
| h1-h2 | 13580 | 2.854 | 4.336 | 6.394 | 9.503 | 12.27 | 12469 | 11707 | 10903 | 5945 | 606 | 10 |
| h2-h2 | 9511 | 1.18 | 1.505 | 1.919 | 2.299 | 2.887 | 4355 | 969 | 58 | 0 | 0 | 0 |
| h2-h3 | 8002 | 1.189 | 1.529 | 1.942 | 2.435 | 2.69 | 3816 | 917 | 60 | 0 | 0 | 0 |
| h3-h3 | 5910 | 1.183 | 1.521 | 1.933 | 2.382 | 2.708 | 2750 | 663 | 42 | 0 | 0 | 0 |
| h3-cekirdek_derin | 3698 | 1.178 | 1.525 | 1.994 | 2.556 | 3.546 | 1692 | 419 | 36 | 2 | 0 | 0 |
| cekirdek_derin-cekirdek_derin | 8561 | 1.179 | 1.522 | 1.991 | 2.548 | 2.93 | 3918 | 926 | 81 | 0 | 0 | 0 |


## Eş-düzlemli parçalar

| küme | grup | yüz | eş-düzlemli | eş-düzlemli değil | max açı (°) | max mesafe oranı |
|---|---|---|---|---|---|---|
| ayni_hucre_cifti | 1122 | 2244 | 960 | 162 | 2.644 | 0.02645 |
| sinir_ayni_hucre_yama | 0 | 0 | 0 | 0 | - | - |

Tolerans: açı < 0.5°, mesafe/sqrt(alan) < 0.0001.

## Süre (s)

topoloji 0.01, yuz_geometrisi 1.75, kenar_denetimi 0.74, hucre_olculeri 0.29, periyodik 0.00, bl_tanima 0.37, ortogonal_kalite 0.18, esduzlem 0.01, hacim_gecisi 0.09, dagilimlar 0.50, toplam 3.99
