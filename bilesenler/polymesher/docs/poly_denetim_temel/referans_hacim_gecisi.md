# Referans mesh üzerinde hacim / komşu hacim oranı yeniden üretimi

Dosya: `/home/claude/pm/ref/fluent_poly_bl3_20261118/swirler_poly_bl3.msh.h5`  
SHA-256: `ec1ed052774de33c928d9624903837c5376409bcf928f23baec28cd0ff2ef58c` (beklenenle aynı); birim mm.

> Bu sayılar TEK bir mesh'in (sahibin Fluent poly BL3 swirler mesh'i) ölçümleridir; bizim mesh'lerimiz için kabul eşiği DEĞİLDİR.

Okuma: tools/referans_hacim_gecisi.py (h5py ile ham okuma; kalite sayıları okunmaz).  Yön: H5'te sağ el normali c0'a doğru; her yüz ters çevrildi (ilk düğüm korunur), normal sahip c0'dan dışa; ters çevrilen yüz 1216458, yalnız c1'li yüz 0; c0 > c1 olan iç yüz 542568 (sahip = c0 olarak bırakıldı; hacim hesabını etkilemez).  Mutlak değer kullanılmadı: bütün hacimler işaretli.

Hacim: V_c = 1/3 sum_f s_cf A_f.(c_f - r_c); A_f = 0.5 sum (p_i - c0) x (p_(i+1) - c0); c_f işaretli yelpaze alanlarıyla ağırlıklı merkez; r_c = hücrenin yüz merkezlerinin ortalaması; s_cf = +1 sahip, -1 komşu.  R yüz başına (her iç yüz bir kez), SC hücre başına: İKİ AYRI dağılım.  Yüzdelik kuralı: numpy.percentile varsayılan 'linear' (medyan = numpy.median, çift sayıda değerde iki orta değerin ortalaması).

## Yan yana

| büyüklük | sahip | bizim | bağıl fark (bizim/sahip - 1) veya fark |
|---|---|---|---|
| hucre | 231300 | 231300 | 0 |
| yuz | 1216458 | 1216458 | 0 |
| ic_yuz | 1178038 | 1178038 | 0 |
| toplam_hacim | 1056145.6028184376 | 1056145.6028184379 | 2.220e-16 |
| min_hacim | 5.5084431373235509e-05 | 5.5084431373233036e-05 | -4.485e-14 |
| max_hacim | 211.17798929065748 | 211.17798929065779 | 1.554e-15 |
| R_medyan | 1.3569683579351732 | 1.3569683579351679 | -3.886e-15 |
| R_ortalama | 1.6209672691509651 | 1.6209672691509651 | 0.000e+00 |
| R_p90 | 2.4039311077768186 | 2.4039311077767982 | -8.549e-15 |
| R_p95 | 2.9164924842125846 | 2.9164924842125832 | -4.441e-16 |
| R_p99 | 4.7383207407392884 | 4.7383207407392973 | 1.776e-15 |
| R_p99_9 | 12.313257817029154 | 12.313257817029175 | 1.776e-15 |
| R_max | 160.57502290755113 | 160.57502290755136 | 1.332e-15 |
| R>1.728 | 315710 | 315710 | 0 |
| R>3 | 52604 | 52604 | 0 |
| R>5 | 10570 | 10570 | 0 |
| R>10 | 2396 | 2396 | 0 |
| R>20 | 385 | 385 | 0 |
| R>50 | 60 | 60 | 0 |
| SC_medyan | 2.3102544312287296 | 2.3102544312287279 | -7.772e-16 |
| SC_p99 | 10.90797483584676 | 10.907974835846558 | -1.854e-14 |
| SC_max | 160.57502290755113 | 160.57502290755136 | 1.332e-15 |
| enbuyuk_R_yuz | 433436 | 433436 | 0 |
| enbuyuk_R_hucre_a | 60164 | 60164 | 0 |
| enbuyuk_R_V_a | 0.0004902736895097871 | 0.00049027368950978493 | -4.441e-15 |
| enbuyuk_R_hucre_b | 86331 | 86331 | 0 |
| enbuyuk_R_V_b | 0.078725708924003671 | 0.078725708924003435 | -2.998e-15 |
| aynı hacim tanımının iki bağımsız hesabı arası en büyük bağıl fark (sahip: 320 hücre; biz: TÜM hücreler, r = küresel kutu merkezi vs r_c = hücre yüz merkezleri ortalaması) | 1.7624343082749168e-13 | 1.3862753758740046e-12 | 6.866e+00 |
| alan vektörü kapanma hatası |sum s A|/sum|A| (sahip: 320 hücre; biz: TÜM hücreler) | 1.5649326303460725e-16 | 2.2686413363846685e-16 | 4.497e-01 |

## Ek denetimler

- Bütün hacimler pozitif ve sonlu: evet (pozitif olmayan 0).
- Diverjans hacmi (küresel referans) toplamı 1056145.6028184376; hücre başına diverjans / yelpaze en büyük bağıl farkı 1.386e-12.
- İki yüz merkezi tanımıyla hacim farkı dağılımı (tüm hücreler): P50 8.425e-05, P99 1.930e-03, max 3.107e-02.  Bu, iki FARKLI yüz merkezi tanımının (c_f / köşe ortalaması c0) hacim farkıdır; yalnız bükülmüş yüzlerden gelir.  Sahibin 320 hücrelik 'iki bağımsız hesap' farkının karşılığı yan yana tablodaki satırdır (aynı tanım, farklı referans noktası).
- Negatif yüz piramidi (yüz tarafı): 0; 'komşu yok' hücre: 0; tanımsız R: 0.
- max SC^(1/3) = 5.43533 (eşdeğer hacim tabanlı uzunluk oranı; gerçek kenar oranı değil).  h_eq = (6 sqrt2 V)^(1/3): min 0.07761, P50 0.7575, max 12.15 mm (eşdeğer düzgün tet kenarı; gerçek kenar değil).

## Yüz merkezi ağırlığı (bulgu)

İlk denemede yelpaze ağırlığı izdüşüm alanı alpha_i = t_i . n idi; sahibin sayılarından toplam hacimde -3.4e-9, en küçük hacimde -1.5e-3, R yüzdeliklerinde ~1e-5 bağıl fark ve R > 5 / > 10 sayımlarında 2'şer fark verdi.  alpha_i = sign(t_i . n) |t_i| (işaretli yelpaze alanı; sahibin tanımı) ile bütün değerler ~1e-14 içinde ve sayımlar birebir tuttu; tools/poly_denetim.py bu tanıma geçirildi.  İki ağırlık düz yüzlerde aynıdır; fark yalnız bükülmüş yüzlerdedir ve bu mesh'te en küçük hacmi 1.5e-3 bağıl kadar değiştirecek büyüklüktedir.  |t_i| (işaretsiz, OpenFOAM v1912 faceCentres) toplam hacimde 1.3e-11 bağıl fark verir, en küçük/en büyük hacim ve uç hücreler sahibinkiyle aynı çıkar.

## Yüzdelik kuralı duyarlılığı (yüz başına R)

| yöntem | P90 | P95 | P99 | P99.9 |
|---|---|---|---|---|
| linear | 2.4039311077767982 | 2.9164924842125832 | 4.7383207407392973 | 12.313257817029175 |
| lower | 2.4039310783990877 | 2.9164922221077423 | 4.7383044246473363 | 12.311461374949547 |
| higher | 2.4039311763247886 | 2.9164939694733487 | 4.7383303232060099 | 12.31332683920626 |
| nearest | 2.4039310783990877 | 2.9164922221077423 | 4.7383303232060099 | 12.31332683920626 |
| midpoint | 2.4039311273619379 | 2.9164930957905453 | 4.7383173739266731 | 12.312394107077903 |
| hazen | 2.4039311469470781 | 2.9164932705271061 | 4.7383430843209062 | 12.31643161404468 |
| weibull | 2.4039318099462936 | 2.9164939756615862 | 4.7383951922067835 | 12.319785039681891 |
| median_unbiased | 2.4039311600038382 | 2.9164935326319466 | 4.738360453616199 | 12.317549422590417 |

## BL / çekirdek ayrımı (BİZİM topolojik sınıflandırmamız)

Dosyada tek poly hücre bölgesi var, BL/çekirdek etiketi yok: yukarıdaki sayılar BÜTÜN iç yüzler içindir.  Aşağıdaki ayrım bizim sıkı prizma sütun yürüyüşümüzle (tools/bl_olcum.py, duvar yamalarından) yapılan KENDİ sınıflandırmamızdır; sahibin bir ölçümü değildir.

Tanınan BL hücresi 109889; derinlik histogramı {'0': 0, '1': 0, '2': 3265, '3': 34116, '4': 253, '5': 0, '6': 0, '7': 0, '8': 0, '9': 0, '10': 0, '11': 0, '12+': 0}.

| yüz çifti | yüz | R medyan | P90 | P99 | P99.9 | max | >1.728 | >3 | >5 | >10 | >20 | >50 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bl-bl | 383479 | 1.228 | 2.048 | 3.252 | 5.083 | 15.2 | 68968 | 6546 | 413 | 16 | 0 | 0 |
| bl-cekirdek | 46586 | 1.57 | 2.47 | 4.359 | 8.74 | 38.18 | 16906 | 2586 | 212 | 38 | 6 | 0 |
| cekirdek-cekirdek | 747973 | 1.426 | 2.571 | 5.996 | 14.53 | 160.6 | 229836 | 43472 | 9945 | 2342 | 379 | 60 |

| hücre grubu | hücre | V_min | V_max | SC medyan | SC P99 | SC max |
|---|---|---|---|---|---|---|
| bl | 109889 | 7.483e-05 | 39.94 | 1.987 | 4.806 | 38.18 |
| cekirdek | 121411 | 5.508e-05 | 211.2 | 2.635 | 13.46 | 160.6 |

Süre: okuma 1.1 s, toplam 15.4 s.
