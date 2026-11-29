
## BL kap -> çekirdek: üretim kaydının bağımsız yeniden ölçümü (`x/D_def_1/new3ar/kap_arayuz.csv`)

22797 satır: kap 22797, yan temas 0; geçersiz (V <= 0 veya A = 0) 0; yüz / hücre çifti tutarsızlığı {'yuz_ic_degil': 0, 'yuz_cifti_uyusmuyor': 0}; kayıttaki değerle en büyük bağıl fark q 5.01e-12, A_kap 4.93e-12.

| kapsam | n | q P50 | P90 | P95 | P99 | max | q>3 | q>5 | R P50 | R P99 | l_poly P50 | t_BL_es P50 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| kap | 22797 | 1.557 | 2.666 | 3.398 | 4.583 | 10.09 | 1674 | 152 | 1.561 | 4.583 | 0.3195 | 0.1807 |
| kap_duz | 17596 | 1.503 | 2.06 | 2.322 | 2.843 | 6.344 | 121 | 3 | 1.508 | 2.843 | 0.2948 | 0.1802 |
| kap_kenar | 5201 | 2.194 | 4.032 | 4.471 | 6.134 | 10.09 | 1553 | 149 | 2.194 | 6.134 | 0.4364 | 0.1812 |
| kap_dar | 3669 | 1.55 | 2.53 | 2.942 | 4.984 | 9.759 | 177 | 36 | 1.575 | 4.984 | 0.3635 | 0.2305 |
| kap_genis | 19128 | 1.558 | 2.715 | 3.462 | 4.54 | 10.09 | 1497 | 116 | 1.559 | 4.54 | 0.3057 | 0.1709 |
| kap_yama:chamber_wall | 2607 | 1.452 | 2.227 | 2.953 | 3.716 | 4.079 | 126 | 0 | 1.455 | 3.716 | 0.9605 | 0.6889 |
| kap_yama:plenum_wall | 2697 | 1.489 | 1.899 | 2.156 | 2.424 | 2.744 | 0 | 0 | 1.489 | 2.424 | 0.7686 | 0.5665 |
| kap_yama:swirler_wall | 17493 | 1.6 | 2.881 | 3.559 | 4.853 | 10.09 | 1548 | 152 | 1.603 | 4.853 | 0.2769 | 0.1649 |
| kap_tohumlu | 17398 | 1.534 | 2.673 | 3.428 | 4.391 | 9.313 | 1314 | 77 | 1.537 | 4.391 | 0.2952 | 0.1697 |
| kap_tohumsuz | 5399 | 1.637 | 2.643 | 3.224 | 5.395 | 10.09 | 360 | 75 | 1.643 | 5.395 | 0.4018 | 0.2164 |

Kapak tanıma karşılaştırması: {'arac_kapak_yuzu': 20253, 'uretim_kapak_yuzu': 24303, 'ortak': 17284, 'yalniz_arac': 2969, 'yalniz_uretim': 7019, 'arac_yan_temas': 25130, 'not': "araç sütun başına tek üst kapak yüzü tanır; üretimde PLANAR aşamasının böldüğü kapaklar birden çok yüzdür (parçalar 'yalniz_uretim' ve aracın 'yan temas' sayısında görünür)"}

## BL → çekirdek arayüzü

- BL hücresi: tools/bl_olcum.py sıkı prizma sütun yürüyüşünde tanınan hücre (duvar yamalarından).
- Son katman prizması: üst kapak yüzü bir İÇ yüz olan ve o yüzün öbür tarafındaki hücre BL hücresi OLMAYAN tanınan hücre. Arayüz yüzü = bu üst kapak yüzü (her sütunda en çok bir). BL hücresi ile çekirdek hücresi arasındaki diğer iç yüzler "yan temas" olarak ayrıca sayılır.
- Halka 1: son katman prizmasıyla YÜZ paylaşan çekirdek hücreleri; halka k: halka k-1 ile yüz paylaşan, daha önce etiketlenmemiş çekirdek hücreleri.
- Arayüz yüzü başına: n_cap = yüzün çekirdeğe bakan birim normali; t_N = |(c_ust - c_alt).n_cap| (son katman prizmasının duvar tarafı ve kapak tarafı yüz merkezleri); h_cap iki tanımla: sqrt(|A_cap|) ve kapak yüzünün ortalama kenar uzunluğu; c_BL, c_core hacim merkezleri; d = c_core - c_BL; d_n = |d.n_cap|; d_t = |d - (d.n_cap) n_cap|; R = max(V_BL/V_core, V_core/V_BL). Biçim: prizma en-boy h_cap/t_N, çekirdek h_eq/h_cap (h_eq = (6 sqrt2 V)^(1/3), eşdeğer düzgün tet kenarı; gerçek kenar değil).
- Yönlü oran ve eşdeğer uzunluklar (docs/kap_gecisi.md): q = V_core / V_BL, R = max(q, 1/q), l_poly = V_core / A_cap, t_BL_es = V_BL / A_cap (aynı ortak alanla q = l_poly / t_BL_es tamdır; l_poly bir kenar ya da merkez uzaklığı değildir). V <= 0 olan çift ayrı sayılır (gecersiz), mutlak değer alınmaz. Yan temas yüzleri (kapak olmayan BL-çekirdek yüzleri) kendi dağılımıyla ayrı verilir, kapak dağılımına katılmaz. Bu büyüklüklerin "iyi" aralıkları proje seçimidir; burada yalnız raporlanır, yargılanmaz.

BL hücresi 60626, son katman prizması 20253, arayüz yüzü 20253, yan temas yüzü 25130; halka hücre sayıları {'bl': 40373, 'bl_son': 20253, 'h1': 23004, 'h2': 24034, 'h3': 13776, 'cekirdek_derin': 6194}.

### Arayüz yüzleri — bütün mesh

| yama | yüz | büyüklük | P50 | P90 | P99 | P99.9 | min | max |
|---|---|---|---|---|---|---|---|---|
| tum_yamalar | 20253 | q | 1.582 | 3.632 | 6.707 | 9.409 | 0.4085 | 16.97 |
| tum_yamalar | 20253 | l_poly | 3.515e-04 | 0.001109 | 0.00416 | 0.01178 | 3.935e-05 | 0.0144 |
| tum_yamalar | 20253 | t_BL_es | 1.870e-04 | 5.741e-04 | 0.002405 | 0.002584 | 2.155e-05 | 0.003171 |
| tum_yamalar | 20253 | R | 1.583 | 3.632 | 6.707 | 9.409 | 1 | 16.97 |
| tum_yamalar | 20253 | dn_tN | 1.307 | 1.858 | 2.687 | 3.156 | 0.7514 | 4.326 |
| tum_yamalar | 20253 | dt_hcap_sqrtA | 0.05114 | 0.2151 | 0.392 | 0.4818 | 8.483e-07 | 0.7594 |
| tum_yamalar | 20253 | dt_hcap_kenar | 0.08153 | 0.3003 | 0.5653 | 0.6986 | 1.367e-06 | 1.163 |
| tum_yamalar | 20253 | prizma_en_boy_sqrtA | 3.423 | 4.201 | 5.928 | 7.584 | 1.177 | 11.08 |
| tum_yamalar | 20253 | cekirdek_heq_hcap_sqrtA | 1.562 | 2.226 | 2.777 | 3.147 | 0.8843 | 3.678 |
| tum_yamalar | 20253 | t_N | 1.835e-04 | 5.681e-04 | 0.002373 | 0.00247 | 2.881e-05 | 0.00275 |
| tum_yamalar | 20253 | h_cap_sqrtA | 6.516e-04 | 0.001898 | 0.007932 | 0.008602 | 1.345e-04 | 0.009333 |
| yama:plenum_wall | 2697 | q | 1.56 | 2.308 | 4.919 | 6.294 | 0.5209 | 8.377 |
| yama:plenum_wall | 2697 | l_poly | 8.368e-04 | 0.001087 | 0.002927 | 0.00353 | 1.101e-04 | 0.003755 |
| yama:plenum_wall | 2697 | t_BL_es | 5.685e-04 | 5.840e-04 | 7.480e-04 | 7.536e-04 | 1.436e-04 | 7.575e-04 |
| yama:plenum_wall | 2697 | R | 1.56 | 2.308 | 4.919 | 6.294 | 1.001 | 8.377 |
| yama:plenum_wall | 2697 | dn_tN | 1.319 | 1.74 | 2.311 | 2.58 | 0.8801 | 2.639 |
| yama:plenum_wall | 2697 | dt_hcap_sqrtA | 0.04791 | 0.1666 | 0.2278 | 0.2615 | 8.483e-07 | 0.3784 |
| yama:plenum_wall | 2697 | dt_hcap_kenar | 0.07718 | 0.2409 | 0.3167 | 0.3545 | 1.367e-06 | 0.4173 |
| yama:plenum_wall | 2697 | prizma_en_boy_sqrtA | 3.341 | 4.048 | 4.54 | 4.801 | 2.177 | 4.859 |
| yama:plenum_wall | 2697 | cekirdek_heq_hcap_sqrtA | 1.59 | 1.78 | 2.62 | 2.827 | 1.051 | 2.911 |
| yama:plenum_wall | 2697 | t_N | 5.574e-04 | 5.732e-04 | 6.508e-04 | 6.547e-04 | 1.319e-04 | 6.587e-04 |
| yama:plenum_wall | 2697 | h_cap_sqrtA | 0.00179 | 0.001898 | 0.002051 | 0.002167 | 5.572e-04 | 0.0024 |
| yama:chamber_wall | 2607 | q | 1.525 | 3.73 | 6.676 | 9.888 | 0.6336 | 15.94 |
| yama:chamber_wall | 2607 | l_poly | 0.001143 | 0.003984 | 0.01136 | 0.01378 | 1.417e-04 | 0.0144 |
| yama:chamber_wall | 2607 | t_BL_es | 6.844e-04 | 0.002369 | 0.002503 | 0.003147 | 1.051e-04 | 0.003171 |
| yama:chamber_wall | 2607 | R | 1.526 | 3.73 | 6.676 | 9.888 | 1 | 15.94 |
| yama:chamber_wall | 2607 | dn_tN | 1.278 | 1.809 | 2.73 | 3.017 | 0.9168 | 3.352 |
| yama:chamber_wall | 2607 | dt_hcap_sqrtA | 0.04961 | 0.2326 | 0.4054 | 0.4547 | 5.729e-04 | 0.4851 |
| yama:chamber_wall | 2607 | dt_hcap_kenar | 0.07754 | 0.3148 | 0.5978 | 0.6655 | 0.00108 | 0.7182 |
| yama:chamber_wall | 2607 | prizma_en_boy_sqrtA | 3.392 | 3.893 | 4.287 | 4.515 | 1.177 | 4.606 |
| yama:chamber_wall | 2607 | cekirdek_heq_hcap_sqrtA | 1.564 | 2.317 | 2.778 | 3.259 | 1.278 | 3.678 |
| yama:chamber_wall | 2607 | t_N | 6.741e-04 | 0.002308 | 0.002451 | 0.002737 | 1.144e-04 | 0.00275 |
| yama:chamber_wall | 2607 | h_cap_sqrtA | 0.002218 | 0.007749 | 0.00839 | 0.009236 | 3.607e-04 | 0.009333 |
| yama:swirler_wall | 14949 | q | 1.599 | 3.815 | 6.847 | 9.479 | 0.4085 | 16.97 |
| yama:swirler_wall | 14949 | l_poly | 2.787e-04 | 7.289e-04 | 0.001651 | 0.002275 | 3.935e-05 | 0.00276 |
| yama:swirler_wall | 14949 | t_BL_es | 1.650e-04 | 2.953e-04 | 4.796e-04 | 5.371e-04 | 2.155e-05 | 5.996e-04 |
| yama:swirler_wall | 14949 | R | 1.6 | 3.815 | 6.847 | 9.479 | 1 | 16.97 |
| yama:swirler_wall | 14949 | dn_tN | 1.307 | 1.896 | 2.716 | 3.177 | 0.7514 | 4.326 |
| yama:swirler_wall | 14949 | dt_hcap_sqrtA | 0.05201 | 0.2232 | 0.3909 | 0.4955 | 2.812e-05 | 0.7594 |
| yama:swirler_wall | 14949 | dt_hcap_kenar | 0.08272 | 0.3097 | 0.5527 | 0.711 | 5.342e-05 | 1.163 |
| yama:swirler_wall | 14949 | prizma_en_boy_sqrtA | 3.472 | 4.32 | 6.065 | 7.748 | 1.471 | 11.08 |
| yama:swirler_wall | 14949 | cekirdek_heq_hcap_sqrtA | 1.557 | 2.228 | 2.801 | 3.153 | 0.8843 | 3.678 |
| yama:swirler_wall | 14949 | t_N | 1.649e-04 | 2.819e-04 | 4.745e-04 | 5.378e-04 | 2.881e-05 | 5.624e-04 |
| yama:swirler_wall | 14949 | h_cap_sqrtA | 5.826e-04 | 0.00106 | 0.001704 | 0.001967 | 1.345e-04 | 0.002287 |

Arayüzde R > eşik: tum_yamalar: >1.2: 17284, >1.5: 11453, >2: 4606, >3: 2687, >5: 969, >10: 16; yama:plenum_wall: >1.2: 2369, >1.5: 1511, >2: 410, >3: 187, >5: 24, >10: 0; yama:chamber_wall: >1.2: 2331, >1.5: 1371, >2: 627, >3: 374, >5: 131, >10: 3; yama:swirler_wall: >1.2: 12584, >1.5: 8571, >2: 3569, >3: 2126, >5: 814, >10: 13

Yan temas yüzleri (bütün mesh; kapak DEĞİL, ayrı dağılım): 25130 yüz, geçersiz 0; q P50 1.269, P90 3.238, P95 4.346, P99 7.903, max 24.53.

### Halkalara göre hacim geçişi — bütün mesh

| hücre etiketi | n | V_min | V_max | SC P50 | P90 | P99 | P99.9 | max |
|---|---|---|---|---|---|---|---|---|
| bl | 40373 | 3.253e-12 | 1.867e-07 | 1.972 | 3.492 | 5.596 | 9.433 | 51.83 |
| bl_son | 20253 | 1.055e-12 | 2.174e-07 | 2.195 | 4.466 | 8.561 | 18.95 | 55.44 |
| h1 | 23004 | 4.224e-13 | 6.315e-07 | 3.418 | 5.807 | 10.98 | 23.27 | 95.68 |
| h2 | 24034 | 5.918e-13 | 6.870e-07 | 3.119 | 5.388 | 12.22 | 31.48 | 84.69 |
| h3 | 13776 | 6.804e-13 | 6.890e-07 | 2.572 | 4.394 | 13.06 | 26.29 | 84.69 |
| cekirdek_derin | 6194 | 5.659e-12 | 6.063e-07 | 2.943 | 4.317 | 6.134 | 8.469 | 16.54 |

| yüz çifti | yüz | R P50 | P90 | P99 | P99.9 | max | >1.2 | >1.5 | >2 | >3 | >5 | >10 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bl-bl | 130951 | 1.187 | 2.185 | 3.89 | 5.834 | 9.8 | 60991 | 31641 | 16647 | 4495 | 293 | 0 |
| bl-bl_son | 31777 | 1.196 | 1.891 | 4.127 | 6.622 | 20.78 | 15403 | 5656 | 2694 | 915 | 122 | 9 |
| bl-h1 | 3304 | 1.47 | 2.721 | 5.371 | 20.51 | 51.83 | 2437 | 1600 | 925 | 224 | 35 | 13 |
| bl-h2 | 3502 | 1.474 | 2.948 | 5.203 | 23.57 | 28.62 | 2569 | 1700 | 1096 | 337 | 40 | 8 |
| bl-h3 | 1138 | 1.494 | 2.81 | 4.66 | 5.98 | 6.397 | 812 | 565 | 306 | 95 | 11 | 0 |
| bl_son-bl_son | 45979 | 1.149 | 2.28 | 3.798 | 5.268 | 8.552 | 20029 | 11495 | 6444 | 1702 | 66 | 0 |
| bl_son-h1 | 37439 | 1.661 | 3.855 | 7.862 | 16.68 | 55.44 | 31745 | 22955 | 12044 | 6057 | 1907 | 152 |
| h1-h1 | 64597 | 1.431 | 2.998 | 5.556 | 9.218 | 95.68 | 47276 | 29265 | 16334 | 6447 | 1052 | 51 |
| h1-h2 | 90717 | 1.908 | 3.298 | 5.564 | 10.15 | 84.42 | 79013 | 64018 | 41400 | 12949 | 1504 | 94 |
| h2-h2 | 82571 | 1.39 | 2.73 | 5.86 | 12.76 | 65.49 | 57422 | 34774 | 18311 | 6312 | 1416 | 131 |
| h2-h3 | 65742 | 1.516 | 2.76 | 5.971 | 14.82 | 84.69 | 50059 | 33549 | 17270 | 5059 | 1046 | 169 |
| h3-h3 | 50718 | 1.357 | 2.201 | 4.818 | 13.16 | 50.81 | 34730 | 18981 | 7136 | 1717 | 468 | 104 |
| h3-cekirdek_derin | 27341 | 1.495 | 2.53 | 4.124 | 5.835 | 16.54 | 21004 | 13582 | 6306 | 1392 | 90 | 6 |
| cekirdek_derin-cekirdek_derin | 31539 | 1.547 | 2.705 | 4.288 | 5.946 | 8.691 | 24557 | 16740 | 8502 | 2055 | 108 | 0 |
