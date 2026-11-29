
## BL kap -> çekirdek: üretim kaydının bağımsız yeniden ölçümü (`x/F_off_1/new3ar/kap_arayuz.csv`)

22796 satır: kap 22796, yan temas 0; geçersiz (V <= 0 veya A = 0) 0; yüz / hücre çifti tutarsızlığı {'yuz_ic_degil': 0, 'yuz_cifti_uyusmuyor': 0}; kayıttaki değerle en büyük bağıl fark q 4.80e-12, A_kap 4.93e-12.

| kapsam | n | q P50 | P90 | P95 | P99 | max | q>3 | q>5 | R P50 | R P99 | l_poly P50 | t_BL_es P50 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| kap | 22796 | 2.496 | 4.768 | 6.02 | 9.241 | 18.29 | 7996 | 1991 | 2.496 | 9.241 | 0.5639 | 0.1808 |
| kap_duz | 17596 | 2.498 | 4.086 | 4.667 | 6.123 | 18.29 | 5649 | 598 | 2.498 | 6.123 | 0.5699 | 0.1804 |
| kap_kenar | 5200 | 2.463 | 7.49 | 9.022 | 12.16 | 17.89 | 2347 | 1393 | 2.463 | 12.16 | 0.5356 | 0.1813 |
| kap_dar | 3669 | 2.054 | 3.915 | 4.65 | 7.784 | 14.84 | 818 | 132 | 2.054 | 7.784 | 0.5051 | 0.2307 |
| kap_genis | 19127 | 2.578 | 4.941 | 6.214 | 9.442 | 18.29 | 7178 | 1859 | 2.578 | 9.442 | 0.5763 | 0.1714 |
| kap_yama:chamber_wall | 2607 | 2.239 | 3.592 | 4.788 | 8.296 | 12.42 | 492 | 122 | 2.239 | 8.296 | 1.361 | 0.6889 |
| kap_yama:plenum_wall | 2697 | 2.194 | 3.353 | 3.743 | 4.618 | 7.03 | 479 | 11 | 2.194 | 4.618 | 1.124 | 0.5665 |
| kap_yama:swirler_wall | 17492 | 2.636 | 5.107 | 6.339 | 9.729 | 18.29 | 7025 | 1858 | 2.636 | 9.729 | 0.4834 | 0.1649 |

Kapak tanıma karşılaştırması: {'arac_kapak_yuzu': 20289, 'uretim_kapak_yuzu': 24556, 'ortak': 16869, 'yalniz_arac': 3420, 'yalniz_uretim': 7687, 'arac_yan_temas': 27418, 'not': "araç sütun başına tek üst kapak yüzü tanır; üretimde PLANAR aşamasının böldüğü kapaklar birden çok yüzdür (parçalar 'yalniz_uretim' ve aracın 'yan temas' sayısında görünür)"}

## BL → çekirdek arayüzü

- BL hücresi: tools/bl_olcum.py sıkı prizma sütun yürüyüşünde tanınan hücre (duvar yamalarından).
- Son katman prizması: üst kapak yüzü bir İÇ yüz olan ve o yüzün öbür tarafındaki hücre BL hücresi OLMAYAN tanınan hücre. Arayüz yüzü = bu üst kapak yüzü (her sütunda en çok bir). BL hücresi ile çekirdek hücresi arasındaki diğer iç yüzler "yan temas" olarak ayrıca sayılır.
- Halka 1: son katman prizmasıyla YÜZ paylaşan çekirdek hücreleri; halka k: halka k-1 ile yüz paylaşan, daha önce etiketlenmemiş çekirdek hücreleri.
- Arayüz yüzü başına: n_cap = yüzün çekirdeğe bakan birim normali; t_N = |(c_ust - c_alt).n_cap| (son katman prizmasının duvar tarafı ve kapak tarafı yüz merkezleri); h_cap iki tanımla: sqrt(|A_cap|) ve kapak yüzünün ortalama kenar uzunluğu; c_BL, c_core hacim merkezleri; d = c_core - c_BL; d_n = |d.n_cap|; d_t = |d - (d.n_cap) n_cap|; R = max(V_BL/V_core, V_core/V_BL). Biçim: prizma en-boy h_cap/t_N, çekirdek h_eq/h_cap (h_eq = (6 sqrt2 V)^(1/3), eşdeğer düzgün tet kenarı; gerçek kenar değil).
- Yönlü oran ve eşdeğer uzunluklar (docs/kap_gecisi.md): q = V_core / V_BL, R = max(q, 1/q), l_poly = V_core / A_cap, t_BL_es = V_BL / A_cap (aynı ortak alanla q = l_poly / t_BL_es tamdır; l_poly bir kenar ya da merkez uzaklığı değildir). V <= 0 olan çift ayrı sayılır (gecersiz), mutlak değer alınmaz. Yan temas yüzleri (kapak olmayan BL-çekirdek yüzleri) kendi dağılımıyla ayrı verilir, kapak dağılımına katılmaz. Bu büyüklüklerin "iyi" aralıkları proje seçimidir; burada yalnız raporlanır, yargılanmaz.

BL hücresi 60981, son katman prizması 20289, arayüz yüzü 20289, yan temas yüzü 27418; halka hücre sayıları {'bl': 40692, 'bl_son': 20289, 'h1': 22614, 'h2': 12556, 'h3': 4530, 'cekirdek_derin': 1274}.

### Arayüz yüzleri — bütün mesh

| yama | yüz | büyüklük | P50 | P90 | P99 | P99.9 | min | max |
|---|---|---|---|---|---|---|---|---|
| tum_yamalar | 20289 | q | 2.689 | 8.296 | 17.5 | 27.05 | 0.4331 | 43.09 |
| tum_yamalar | 20289 | l_poly | 6.477e-04 | 0.003741 | 0.01193 | 0.03124 | 4.759e-05 | 0.08246 |
| tum_yamalar | 20289 | t_BL_es | 2.016e-04 | 5.776e-04 | 0.002416 | 0.003938 | 3.653e-05 | 0.005903 |
| tum_yamalar | 20289 | R | 2.689 | 8.296 | 17.5 | 27.05 | 1 | 43.09 |
| tum_yamalar | 20289 | dn_tN | 1.848 | 2.427 | 2.968 | 3.51 | 0.7629 | 3.862 |
| tum_yamalar | 20289 | dt_hcap_sqrtA | 0.07989 | 0.3769 | 0.8513 | 1.276 | 2.007e-04 | 2.05 |
| tum_yamalar | 20289 | dt_hcap_kenar | 0.1276 | 0.5596 | 1.273 | 1.823 | 3.227e-04 | 2.553 |
| tum_yamalar | 20289 | prizma_en_boy_sqrtA | 3.406 | 4.224 | 5.882 | 7.55 | 0.449 | 13.17 |
| tum_yamalar | 20289 | cekirdek_heq_hcap_sqrtA | 1.873 | 3.203 | 5.16 | 6.934 | 0.8179 | 10.29 |
| tum_yamalar | 20289 | t_N | 2.060e-04 | 5.681e-04 | 0.002384 | 0.003359 | 4.065e-05 | 0.004916 |
| tum_yamalar | 20289 | h_cap_sqrtA | 6.499e-04 | 0.001898 | 0.007927 | 0.008602 | 1.345e-04 | 0.009333 |
| yama:plenum_wall | 2697 | q | 2.423 | 5.34 | 15.48 | 27.32 | 0.921 | 43.09 |
| yama:plenum_wall | 2697 | l_poly | 0.001258 | 0.003657 | 0.02025 | 0.03897 | 1.346e-04 | 0.08246 |
| yama:plenum_wall | 2697 | t_BL_es | 5.732e-04 | 6.071e-04 | 0.001515 | 0.001917 | 1.436e-04 | 0.002019 |
| yama:plenum_wall | 2697 | R | 2.423 | 5.34 | 15.48 | 27.32 | 1.001 | 43.09 |
| yama:plenum_wall | 2697 | dn_tN | 1.775 | 2.239 | 2.556 | 2.947 | 1.044 | 3.055 |
| yama:plenum_wall | 2697 | dt_hcap_sqrtA | 0.06583 | 0.2246 | 0.774 | 1.181 | 5.785e-04 | 1.97 |
| yama:plenum_wall | 2697 | dt_hcap_kenar | 0.1046 | 0.3218 | 1.199 | 1.863 | 9.320e-04 | 2.396 |
| yama:plenum_wall | 2697 | prizma_en_boy_sqrtA | 3.341 | 4.044 | 4.54 | 4.801 | 0.5048 | 4.859 |
| yama:plenum_wall | 2697 | cekirdek_heq_hcap_sqrtA | 1.826 | 2.95 | 4.93 | 8.012 | 1.243 | 10.29 |
| yama:plenum_wall | 2697 | t_N | 5.624e-04 | 5.961e-04 | 0.001211 | 0.001501 | 1.319e-04 | 0.001572 |
| yama:plenum_wall | 2697 | h_cap_sqrtA | 0.001761 | 0.001898 | 0.002051 | 0.002167 | 4.157e-04 | 0.0024 |
| yama:chamber_wall | 2607 | q | 2.391 | 6.242 | 16.2 | 31.46 | 0.5448 | 41.97 |
| yama:chamber_wall | 2607 | l_poly | 0.001725 | 0.006193 | 0.02798 | 0.0488 | 2.220e-04 | 0.07475 |
| yama:chamber_wall | 2607 | t_BL_es | 7.349e-04 | 0.002384 | 0.003791 | 0.004947 | 1.427e-04 | 0.005903 |
| yama:chamber_wall | 2607 | R | 2.391 | 6.242 | 16.2 | 31.46 | 1 | 41.97 |
| yama:chamber_wall | 2607 | dn_tN | 1.716 | 2.162 | 2.508 | 2.75 | 0.8836 | 2.891 |
| yama:chamber_wall | 2607 | dt_hcap_sqrtA | 0.07201 | 0.3447 | 0.7047 | 1.373 | 0.001796 | 2.05 |
| yama:chamber_wall | 2607 | dt_hcap_kenar | 0.1158 | 0.5002 | 0.9814 | 1.591 | 0.003416 | 2.273 |
| yama:chamber_wall | 2607 | prizma_en_boy_sqrtA | 3.38 | 3.893 | 4.287 | 4.515 | 0.5132 | 4.606 |
| yama:chamber_wall | 2607 | cekirdek_heq_hcap_sqrtA | 1.816 | 2.856 | 5.006 | 8.162 | 1.24 | 9.188 |
| yama:chamber_wall | 2607 | t_N | 7.171e-04 | 0.00233 | 0.003228 | 0.004292 | 1.449e-04 | 0.004916 |
| yama:chamber_wall | 2607 | h_cap_sqrtA | 0.002198 | 0.007728 | 0.00839 | 0.009236 | 2.490e-04 | 0.009333 |
| yama:swirler_wall | 14985 | q | 2.85 | 9.27 | 17.83 | 26.43 | 0.4331 | 42.28 |
| yama:swirler_wall | 14985 | l_poly | 5.294e-04 | 0.00257 | 0.006916 | 0.01199 | 4.759e-05 | 0.02617 |
| yama:swirler_wall | 14985 | t_BL_es | 1.722e-04 | 3.462e-04 | 5.309e-04 | 8.508e-04 | 3.653e-05 | 0.001151 |
| yama:swirler_wall | 14985 | R | 2.85 | 9.27 | 17.83 | 26.43 | 1 | 42.28 |
| yama:swirler_wall | 14985 | dn_tN | 1.903 | 2.49 | 3.041 | 3.609 | 0.7629 | 3.862 |
| yama:swirler_wall | 14985 | dt_hcap_sqrtA | 0.08453 | 0.3983 | 0.8849 | 1.285 | 2.007e-04 | 1.668 |
| yama:swirler_wall | 14985 | dt_hcap_kenar | 0.1353 | 0.5958 | 1.301 | 1.82 | 3.227e-04 | 2.553 |
| yama:swirler_wall | 14985 | prizma_en_boy_sqrtA | 3.448 | 4.386 | 6.047 | 7.651 | 0.449 | 13.17 |
| yama:swirler_wall | 14985 | cekirdek_heq_hcap_sqrtA | 1.902 | 3.493 | 5.189 | 6.756 | 0.8179 | 9.901 |
| yama:swirler_wall | 14985 | t_N | 1.707e-04 | 3.136e-04 | 5.031e-04 | 7.046e-04 | 4.065e-05 | 9.937e-04 |
| yama:swirler_wall | 14985 | h_cap_sqrtA | 5.802e-04 | 0.00106 | 0.001688 | 0.001967 | 1.345e-04 | 0.002287 |

Arayüzde R > eşik: tum_yamalar: >1.2: 19000, >1.5: 17304, >2: 14827, >3: 8388, >5: 3341, >10: 1605; yama:plenum_wall: >1.2: 2602, >1.5: 2326, >2: 1856, >3: 757, >5: 281, >10: 135; yama:chamber_wall: >1.2: 2539, >1.5: 2283, >2: 1795, >3: 699, >5: 323, >10: 109; yama:swirler_wall: >1.2: 13859, >1.5: 12695, >2: 11176, >3: 6932, >5: 2737, >10: 1361

Yan temas yüzleri (bütün mesh; kapak DEĞİL, ayrı dağılım): 27418 yüz, geçersiz 0; q P50 1.304, P90 2.922, P95 3.703, P99 6.079, max 18.9.

### Halkalara göre hacim geçişi — bütün mesh

| hücre etiketi | n | V_min | V_max | SC P50 | P90 | P99 | P99.9 | max |
|---|---|---|---|---|---|---|---|---|
| bl | 40692 | 1.243e-12 | 1.867e-07 | 1.921 | 3.456 | 5.469 | 9.372 | 24.98 |
| bl_son | 20289 | 1.055e-12 | 2.535e-07 | 3.184 | 8.551 | 17.88 | 27.22 | 43.09 |
| h1 | 22614 | 8.808e-13 | 1.907e-06 | 6.307 | 12.07 | 21.05 | 41.75 | 115.1 |
| h2 | 12556 | 3.784e-13 | 1.780e-06 | 5.291 | 12.52 | 36.64 | 85.75 | 129.2 |
| h3 | 4530 | 5.615e-13 | 1.705e-06 | 3.077 | 10.72 | 50.47 | 85.77 | 129.2 |
| cekirdek_derin | 1274 | 9.127e-13 | 8.070e-07 | 2.765 | 3.761 | 8.732 | 22.29 | 47.8 |

| yüz çifti | yüz | R P50 | P90 | P99 | P99.9 | max | >1.2 | >1.5 | >2 | >3 | >5 | >10 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bl-bl | 131459 | 1.187 | 2.182 | 3.886 | 5.808 | 9.8 | 60925 | 31662 | 16644 | 4472 | 289 | 0 |
| bl-bl_son | 34226 | 1.192 | 1.694 | 3.512 | 6.251 | 20.78 | 15756 | 4826 | 2084 | 640 | 78 | 9 |
| bl-h1 | 3234 | 1.447 | 2.76 | 4.907 | 18.54 | 23.34 | 2392 | 1503 | 914 | 237 | 28 | 5 |
| bl-h2 | 3566 | 1.502 | 3.009 | 5.388 | 22.22 | 24.98 | 2666 | 1785 | 1152 | 359 | 50 | 15 |
| bl-h3 | 1015 | 1.505 | 2.884 | 5.61 | 6.065 | 6.482 | 737 | 510 | 262 | 84 | 14 | 0 |
| bl_son-bl_son | 43673 | 1.192 | 2.404 | 4.028 | 5.781 | 9.058 | 21469 | 13264 | 7231 | 1966 | 104 | 0 |
| bl_son-h1 | 39892 | 2.221 | 4.983 | 15.63 | 22.87 | 43.09 | 35530 | 30200 | 23074 | 11342 | 3972 | 1666 |
| h1-h1 | 73399 | 1.684 | 6.001 | 11.68 | 18.31 | 72.4 | 57624 | 42579 | 30354 | 20338 | 10537 | 1560 |
| h1-h2 | 62303 | 2.529 | 7.356 | 14.26 | 29.32 | 115.1 | 54330 | 45835 | 37004 | 26977 | 14427 | 2305 |
| h2-h2 | 43422 | 1.537 | 4.484 | 14.13 | 34.31 | 120.4 | 32985 | 22624 | 13518 | 7189 | 3674 | 1001 |
| h2-h3 | 26869 | 1.68 | 4.328 | 16.2 | 61.34 | 129.2 | 22105 | 16332 | 9837 | 4700 | 2152 | 698 |
| h3-h3 | 13922 | 1.504 | 3.061 | 11.15 | 28.65 | 71.42 | 10562 | 7014 | 3702 | 1443 | 582 | 176 |
| h3-cekirdek_derin | 4938 | 1.599 | 2.775 | 5.443 | 19.23 | 47.8 | 4018 | 2830 | 1452 | 376 | 62 | 19 |
| cekirdek_derin-cekirdek_derin | 6641 | 1.486 | 2.393 | 3.444 | 4.445 | 7.018 | 5026 | 3251 | 1417 | 185 | 2 | 0 |
