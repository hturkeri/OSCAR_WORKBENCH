# BL → çekirdek arayüzü: new3ar (mevcut backend) ve sahibin referans mesh'i

> Referans sayıları TEK bir mesh'in (sahibin Fluent poly BL3 swirler mesh'i, SHA-256 `ec1ed052…`) ölçümleridir; bizim mesh'lerimiz için hedef veya kabul eşiği DEĞİLDİR.  Arayüz büyüklüklerinin iyi aralıkları proje seçimidir; burada yalnız raporlanır, yargılanmaz.

Tanımlar: docs/poly_denetim.md bölüm 14.  Kaynak raporlar: `new3ar.{md,json}` ve `referans_tam_denetim.{md,json}` (aynı denetçi, `tools/poly_denetim.py`).  BL tanıma her iki mesh'te de bizim sıkı prizma sütun yürüyüşümüzdür (referans dosyada BL/çekirdek etiketi yoktur; bu ayrım bizim sınıflandırmamızdır).  Yüzdelikler numpy 'linear'.

Bölge (dar swirler kanalı; x ekseni etrafında halka, r 5–19 mm, x −2…21 mm): new3ar'da `silindir:1,0,0,0,0,0,0.005,0.019,-0.002,0.021` (m), referansta `silindir:1,0,0,0,0,0,5,19,-2,21` (mm).  Hücre/yüz merkezi bölgedeyse içeride.

Referansın sert denetimlerinde yalnız `sahip_komsu` başarısızdır (542568 iç yüzde c0 > c1: Fluent'te owner < neighbour kuralı yoktur; OpenFOAM sırası kuralıdır, geometri hatası değildir).  Diğer bütün sert denetimler geçer.


## Arayüz yüzleri — bütün mesh

| büyüklük | new3ar P50 | P90 | P99 | max | referans P50 | P90 | P99 | max |
|---|---|---|---|---|---|---|---|---|
| yüz sayısı | 22772 | | | | 37632 | | | |
| R | 2.84 | 8.52 | 17.63 | 56.97 | 1.534 | 2.143 | 3.996 | 38.18 |
| dn_tN | 1.897 | 2.474 | 3.213 | 7.549 | 1.31 | 1.542 | 1.897 | 3.81 |
| dt_hcap_sqrtA | 0.09224 | 0.4492 | 1.013 | 5.326 | 0.04083 | 0.2223 | 0.4385 | 1.586 |
| dt_hcap_kenar | 0.1454 | 0.6539 | 1.495 | 4.661 | 0.06259 | 0.2361 | 0.5068 | 0.9636 |
| prizma_en_boy_sqrtA | 3.408 | 4.193 | 5.746 | 12.57 | 3.457 | 3.968 | 5.202 | 9.026 |
| prizma_en_boy_kenar | 2.157 | 2.787 | 4.093 | 10.62 | 2.214 | 2.906 | 4.778 | 12.13 |
| cekirdek_heq_hcap_sqrtA | 1.896 | 3.185 | 5.167 | 11.48 | 1.551 | 1.686 | 2.392 | 5.662 |
| cekirdek_heq_hcap_kenar | 3.028 | 4.606 | 7.635 | 10.59 | 2.452 | 2.766 | 3.161 | 5.356 |
| t_N (new3ar m, referans mm) | 2.011e-04 | 5.681e-04 | 0.002369 | 0.004818 | 0.1263 | 0.6037 | 1.305 | 2.069 |
| h_cap_sqrtA (new3ar m, referans mm) | 6.353e-04 | 0.001897 | 0.007828 | 0.009333 | 0.4341 | 1.8 | 4.493 | 5.124 |

Arayüzde R > eşik (new3ar / referans): >1.2: 22021 / 31977, >1.5: 20513 / 20387, >2: 17579 / 5671, >3: 10393 / 1044, >5: 4262 / 104, >10: 1832 / 25

### Halkalara göre SC — bütün mesh

| etiket | new3ar n | SC P50 | P99 | max | referans n | SC P50 | P99 | max |
|---|---|---|---|---|---|---|---|---|
| bl | 48042 | 2.099 | 7.745 | 125.9 | 72258 | 1.928 | 4.709 | 14.36 |
| bl_son | 22767 | 3.351 | 18.51 | 90.94 | 37631 | 2.077 | 4.928 | 38.18 |
| h1 | 20644 | 7.379 | 30.32 | 144.8 | 37067 | 3.165 | 16.64 | 160.6 |
| h2 | 6698 | 5.746 | 41.78 | 144.8 | 33908 | 3.076 | 17.89 | 160.6 |
| h3 | 2625 | 2.769 | 6.766 | 20.04 | 24150 | 2.138 | 4.509 | 36.11 |
| cekirdek_derin | 1179 | 2.734 | 4.778 | 9.801 | 26286 | 2.081 | 3.346 | 6.322 |

### Halka çiftlerine göre yüz başına R — bütün mesh

| yüz çifti | new3ar yüz | R P50 | P99 | max | >2 | referans yüz | R P50 | P99 | max | >2 |
|---|---|---|---|---|---|---|---|---|---|---|
| bl-bl | 161804 | 1.205 | 4.519 | 125.9 | 25555 | 238125 | 1.234 | 3.291 | 14.36 | 26514 |
| bl-bl_son | 35912 | 1.193 | 3.609 | 90.94 | 2063 | 46564 | 1.203 | 3.387 | 9.77 | 3618 |
| bl_son-bl_son | 54896 | 1.248 | 4.768 | 34.21 | 10970 | 98790 | 1.244 | 3.053 | 15.2 | 11540 |
| bl_son-h1 | 35796 | 2.499 | 16.36 | 56.97 | 24240 | 46552 | 1.57 | 4.358 | 38.18 | 10123 |
| h1-h1 | 73052 | 1.746 | 12.04 | 135.2 | 31479 | 101719 | 1.308 | 4.758 | 125.9 | 17060 |
| h1-h2 | 41978 | 3.592 | 18.77 | 144.8 | 30074 | 137615 | 2.26 | 10.52 | 160.6 | 83797 |
| h2-h2 | 25392 | 1.381 | 3.726 | 13.82 | 3802 | 107746 | 1.354 | 6.734 | 89.44 | 17587 |
| h2-h3 | 15053 | 1.557 | 4.076 | 20.04 | 3844 | 102070 | 1.422 | 3.394 | 36.11 | 12055 |
| h3-h3 | 9250 | 1.422 | 3.829 | 6.803 | 1657 | 83702 | 1.309 | 2.636 | 6.405 | 6097 |
| h3-cekirdek_derin | 4204 | 1.582 | 3.814 | 9.801 | 1144 | 66440 | 1.4 | 2.702 | 5.37 | 6896 |
| cekirdek_derin-cekirdek_derin | 6437 | 1.487 | 3.443 | 4.98 | 1371 | 148681 | 1.327 | 2.55 | 6.322 | 10526 |
| bl-h1 | - | - | - | - | - | 34 | 1.574 | 4.309 | 4.416 | 10 |

## Arayüz yüzleri — bölge içi

| büyüklük | new3ar P50 | P90 | P99 | max | referans P50 | P90 | P99 | max |
|---|---|---|---|---|---|---|---|---|
| yüz sayısı | 13604 | | | | 27832 | | | |
| R | 2.86 | 8.975 | 18.25 | 56.97 | 1.523 | 2.075 | 2.866 | 38.18 |
| dn_tN | 1.925 | 2.44 | 3.045 | 7.549 | 1.308 | 1.535 | 1.832 | 2.91 |
| dt_hcap_sqrtA | 0.08823 | 0.3983 | 1.08 | 5.326 | 0.03858 | 0.1525 | 0.4018 | 1.586 |
| dt_hcap_kenar | 0.1397 | 0.5734 | 1.528 | 4.661 | 0.05926 | 0.206 | 0.4297 | 0.8502 |
| prizma_en_boy_sqrtA | 3.464 | 4.171 | 5.945 | 11.57 | 3.477 | 3.968 | 4.896 | 6.712 |
| prizma_en_boy_kenar | 2.179 | 2.823 | 4.32 | 10.62 | 2.233 | 2.809 | 4.766 | 6.568 |
| cekirdek_heq_hcap_sqrtA | 1.897 | 3.609 | 5.256 | 11.48 | 1.548 | 1.665 | 1.893 | 5.031 |
| cekirdek_heq_hcap_kenar | 3.03 | 5.355 | 7.69 | 9.154 | 2.451 | 2.747 | 3.127 | 4.986 |
| t_N (new3ar m, referans mm) | 1.658e-04 | 2.947e-04 | 4.240e-04 | 7.040e-04 | 0.1062 | 0.2149 | 0.2949 | 0.3988 |
| h_cap_sqrtA (new3ar m, referans mm) | 5.623e-04 | 0.001012 | 0.001396 | 0.001849 | 0.3504 | 0.7651 | 1.118 | 1.652 |

Arayüzde R > eşik (new3ar / referans): >1.2: 13041 / 23694, >1.5: 12143 / 14722, >2: 10532 / 3615, >3: 6263 / 243, >5: 2140 / 70, >10: 1204 / 13

### Halkalara göre SC — bölge içi

| etiket | new3ar n | SC P50 | P99 | max | referans n | SC P50 | P99 | max |
|---|---|---|---|---|---|---|---|---|
| bl | 31065 | 1.998 | 9.239 | 125.9 | 55345 | 1.909 | 4.846 | 14.36 |
| bl_son | 13775 | 3.393 | 19.49 | 90.94 | 28294 | 2.06 | 4.867 | 38.18 |
| h1 | 11496 | 7.471 | 22.43 | 125.2 | 27527 | 3.178 | 16.22 | 160.6 |
| h2 | 2223 | 6.871 | 20.6 | 42.05 | 23806 | 3.09 | 15.47 | 160.6 |
| h3 | 376 | 2.622 | 4.707 | 5.653 | 15300 | 2.142 | 4.515 | 9.021 |
| cekirdek_derin | 98 | 2.474 | 4.675 | 4.773 | 10906 | 2.1 | 3.297 | 6.322 |

### Halka çiftlerine göre yüz başına R — bölge içi

| yüz çifti | new3ar yüz | R P50 | P99 | max | >2 | referans yüz | R P50 | P99 | max | >2 |
|---|---|---|---|---|---|---|---|---|---|---|
| bl-bl | 102652 | 1.207 | 4.615 | 125.9 | 15577 | 182273 | 1.246 | 3.277 | 10.56 | 19704 |
| bl-bl_son | 23475 | 1.193 | 3.728 | 90.94 | 1404 | 35267 | 1.208 | 3.427 | 8.715 | 2754 |
| bl_son-bl_son | 32189 | 1.257 | 4.885 | 34.21 | 6418 | 74510 | 1.258 | 3.06 | 13.1 | 8378 |
| bl_son-h1 | 22263 | 2.507 | 16.81 | 56.97 | 15142 | 34391 | 1.56 | 4.287 | 38.18 | 6976 |
| h1-h1 | 43049 | 1.779 | 12.26 | 71.16 | 18945 | 75638 | 1.317 | 4.601 | 125.9 | 12740 |
| h1-h2 | 18282 | 3.694 | 13.71 | 42.05 | 12858 | 100425 | 2.273 | 10.61 | 160.6 | 61625 |
| h2-h2 | 8561 | 1.329 | 3.023 | 5.778 | 896 | 75655 | 1.353 | 6.238 | 89.44 | 11963 |
| h2-h3 | 2471 | 1.57 | 3.519 | 4.788 | 641 | 67484 | 1.431 | 3.464 | 9.021 | 8026 |
| h3-h3 | 1312 | 1.378 | 3.07 | 4.939 | 188 | 52699 | 1.315 | 2.617 | 6.405 | 3875 |
| h3-cekirdek_derin | 651 | 1.568 | 3.672 | 4.773 | 154 | 40634 | 1.421 | 2.692 | 5.37 | 4355 |
| cekirdek_derin-cekirdek_derin | 447 | 1.42 | 2.79 | 3.299 | 61 | 55459 | 1.334 | 2.518 | 6.322 | 3827 |
| bl-h1 | - | - | - | - | - | 18 | 1.777 | 4.045 | 4.092 | 6 |

## Sayılar

| | new3ar | referans |
|---|---|---|
| bl_hucre | 70809 | 109889 |
| son_katman_prizma | 22767 | 37631 |
| arayuz_yuz | 22772 | 37632 |
| yan_temas_yuz | 13024 | 8954 |
| hücre bl | 48042 | 72258 |
| hücre bl_son | 22767 | 37631 |
| hücre h1 | 20644 | 37067 |
| hücre h2 | 6698 | 33908 |
| hücre h3 | 2625 | 24150 |
| hücre cekirdek_derin | 1179 | 26286 |
| BL derinlik histogramı | {'0': 0, '1': 0, '2': 0, '3': 20370, '4': 2426, '5': 0, '6': 0, '7': 0, '8': 0, '9': 0, '10': 0, '11': 0, '12+': 0} | {'0': 0, '1': 0, '2': 3265, '3': 34116, '4': 253, '5': 0, '6': 0, '7': 0, '8': 0, '9': 0, '10': 0, '11': 0, '12+': 0} |

Kesit görüntüleri için: `python3 tools/poly_kesit.py run/new3ar --nokta 0.008 0 0 --normal 1 0 0 --olcek 1000 --bolge silindir:1,0,0,0,0,0,0.005,0.019,-0.002,0.021 --cikti run/kesit/new3ar_x8mm` ve `python3 tools/poly_kesit.py <referans.msh.h5> --nokta 8 0 0 --normal 1 0 0 --bolge silindir:1,0,0,0,0,0,5,19,-2,21 --cikti run/kesit/referans_x8mm` (iki çıktı da mm'de; aynı düzlem, aynı bölge).  Dosyalar `run/kesit/` altındadır (git dışı; yeniden üretilebilir).  Görüntüleyicinin üçgenlemesi ve ışıklandırması mesh yüzleri değildir.
