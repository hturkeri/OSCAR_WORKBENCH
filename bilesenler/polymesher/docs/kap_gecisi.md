# BL kapağı → ilk çokyüzlü çekirdek hücresi geçişi (kap geçişi)

Dayanak: `BL_POLY_HACIM_SARTNAME.txt` (ürün sahibinin şartnamesi). Konu: son sınır tabaka (BL) hücresi ile ona komşu
ilk çokyüzlü (poly) çekirdek hücresi arasındaki hacim farkı; ölçümü, nedeni, uygulanan çözüm ve bedeli.

Kaynak: `pm_captrans.hpp` (kurallar, kapalı formüller, ölçüm tanımları; yalnız standart kütüphane),
`pm_captranshost.hpp` (`polyMesher.cpp` içine gömülü yapıştırıcı: tohumların Gmsh'e verilmesi, aday denetimi, rapor),
`polyMesher.cpp` (cfg, TET aşaması kancası, rapor kancası), `pm_blhost.hpp` (sütunun çekirdek hücresi kaydı).
Testler: `tests/cpp/captrans_tests.cpp` (109 denetim). Araçlar: `tools/bl_arayuz.py` (bağımsız yeniden ölçüm),
`tools/kap_ozet.py` (günlüklerden tablo), `tools/kap_kesit_ciz.py` (kesit resmi).

Sınıflar: **[D]** doğrulanmış davranış (bu depoda koşuyla ölçüldü ya da kodda okundu), **[M]** matematiksel türetim
(ideal geometri), **[P]** PROJE TERCİHİ (bu projenin seçtiği kural / parametre; ticari bir aracın kuralı değildir,
eşdeğerlik iddia edilmez), **[?]** KESİNLEŞMEYEN. Hiçbir eşik "oran her yerde şunun altında tutulur" biçiminde bir
kural değildir; raporlama düzeyleri (1.5, 2, 3, 5, 10) sınır değildir.

Buradaki bütün sayılar bu çalışmanın koşularından alınmıştır (seri derleme `sh build.sh`; girdi `run/new3ar.cfg`,
`run/geometry.step`, `run/kutu.cfg`, `run/new4.cfg`; iki çekirdekli paylaşımlı makine). Ürün sahibinin resimlerindeki
yaklaşık 479 bin hücreli çıktı ve 293 829 hücreli dosya bizde yoktur: o resimlerde işaretlenen hücrelere ölçüm
atanmadı, o sürümler bu tablolarla karıştırılmadı. Şartnamedeki referans sayıları (medyan 1.487, P90 2.099, P95 2.347,
P99 3.591, en büyük 29.8; 42 023 yüzde q > 3: 850, q > 5: 25) katman sonlanması çevresindeki yan bağlantıları da içeren
bir kümenin ölçümüdür: saf kap dağılımı, kalite sınırı ya da algoritma eşiği olarak kullanılmadı; hiçbir parametre o
sayılara göre ayarlanmadı.

## 1. Tanımlar (ayrı adlar, ayrı hesaplar)

| Ad | Tanım | Nerede |
|---|---|---|
| `t_N` | son BL katmanının gerçek duvar-normali kalınlığı (isteğin değil, kurulan sütunun; sıkıştırma ve sonlandırma sonrası) | `CapNode::tN` |
| `h_kap` | kapağın teğet boyutu: düğüme bağlı çekirdek sınırı üçgen kenarlarının ortalaması | `CapNode::hCap` |
| `D_core` | kap normali boyunca karşı çekirdek sınırına kalan açıklık | `CapNode::dCore` |
| `tau_h = t_N / H` | yükseklik oranı; `H` ilk hacim hücresinin (kapak üçgenine oturan tetin) yüksekliği, `H = 3 V_tet / A` | `[CAPTRANS] tet_duzeyi` |
| `transition = t_N / L_b` | projenin mevcut `layers … transition` kuralı (`L_b`: duvar düğümünün komşu düğümlere ortalama uzaklığı). **tau_h değildir**, hacim oranı değildir | `docs/bl_once_mimari.md` §3.1 |
| `q = V_poly / V_BL` | yönlü hacim oranı (kap başına: çekirdek hücresi / son katman hücresi) | `[CAPTRANS] olcu=q` |
| `R = max(q, 1/q)` | simetrik oran; yalnız `V > 0` iken tanımlı | `[CAPTRANS] olcu=R` |
| `l_poly = V_poly / A_kap` | hacim/alan eşdeğer uzunluğu (kenar ya da merkez uzaklığı **değildir**) | kayıt `l_poly` |
| `t_BL,eş = V_BL / A_kap` | son katman hücresinin hacim/alan eşdeğer kalınlığı; `q = l_poly / t_BL,eş` aynı `A_kap` ile tamdır | kayıt `t_BL_es` |
| `q_tet = V_tet / V_BL` | tet düzeyinde (poly dönüşümünden önce) aynı kapak üçgenindeki tet / prizma oranı `= H / (3 t_N) = 1 / (3 tau_h)` | `[CAPTRANS] tet_duzeyi` |
| `q*` (`capSeedRatio`) | **[P]** tohumlu katmanın hedefi: ideal dizilişte `l_poly / t_BL,eş` | cfg |
| `d_n`, `d_t` | `d = c_core − c_BL` (hacim merkezleri), `n` kap normali: `d_n = |d·n|`, `d_t = |d − (d·n) n|` | `[CAPTRANS] olcu=hizalanma` |

- **Kap** (true cap): bir sütunun son katman hücresi ile o sütunun üst yüzünün öbür yanındaki çekirdek hücresi
  arasındaki temas. Üretimde saklanır: sütun kimliği, katman, son katman hücresi, çekirdek hücresi (`BlJoin::Stack::coreCell`,
  yeniden numaralamayla birlikte taşınır). PLANAR aşaması bir kapağı birkaç yüze bölebilir; kap alanı parçaların toplamıdır.
- **Yan temas**: kap olmayan BL–çekirdek teması (katman sonlanması çevresindeki yan yüzler). Ayrı dağılım; kap dağılımına
  hiç katılmaz.
- **Geçersiz**: `V_BL ≤ 0`, `V_poly ≤ 0` ya da `A_kap = 0`. Ayrı sayılır (`gecersiz`, `pozitif_olmayan_hacim`); mutlak değer
  alınmaz, kırpılmaz.
- Rapor sınıfları (yalnız rapor): `kap_duz` yüzey düğümü başına tek kap (düz / pürüzsüz duvar); `kap_kenar` aynı yüzey
  düğümünde birden çok kap (özellik kenarı / yama sınırı: dual çokgen sektörlere bölünmüş); `kap_dar` `D_core < capNarrowGap × h_kap`
  (varsayılan 4; dar kanal göstergesi); `kap_genis` kalanı; `kap_sikismis` sütun toplamı / istenen toplam < 0.95;
  `kap_eksik_katman` istenenden az katman; `kap_yama:<ad>`; `kap_tohumlu` / `kap_tohumsuz`.
- Hacim ve yüz geometrisi `[VOLRATIO]` raporuyla aynıdır (işaretli yelpaze ağırlıklı yüz merkezi; `docs/hacim_buyume.md` §4).
- Halkalar: halka 1 = kapların çekirdek hücreleri; halka k+1 = halka k ile yüz paylaşan, etiketlenmemiş çekirdek hücreleri.

## 2. Matematiksel türetimler [M] (ideal geometri; evrensel kural değildir)

Birim testleri `tests/cpp/captrans_tests.cpp` içinde koordinatlardan hesaplanan hacimlerle doğrulandı.

1. Ortak üçgen tabanlı ideal prizma ve tet: `V_BL = A t_N`, `V_tet = A H / 3`, dolayısıyla
   `V_tet / V_BL = H / (3 t_N) = 1 / (3 tau_h)`. Hedef `q* = V_tet / V_BL` seçilirse `t_N = H / (3 q*)`.
2. Düzgün tet (kenar `L`): `H = sqrt(2/3) L`. Eşit tet / prizma hacmi: `t_N = H / 3 = (sqrt(2/3)/3) L ≈ 0.272166 L`,
   `tau_h = 1/3`. Bu ideal geometrinin sonucudur; referans mesherin ya da swirler çalışmasının uygulama formülü
   olarak sunulmaz. Projenin `transition 0.272` kuralı `L_b` kullanır: `L_b = L` olsa bile `tau_h = 0.272 / sqrt(2/3) = 0.3331`
   olur, `L_b ≠ L` iken ikisi tümüyle ayrışır (testte `L_b = 1.2 L`).
3. Geometrik katman serisi (sıkıştırma / sonlandırma öncesi): `t_k = t_1 r^(k−1)`, `t_1 = t_N / r^(N−1)`,
   `T = t_1 (r^N − 1)/(r − 1)`, `r = 1` için `T = N t_1`. (`t_N = 0.272`, `r = 1.2`, `N = 3` → `T = 0.68755556`.)
   Gerçek katmanlar sıkışmış / sonlanmışsa nominal formül kullanılmaz; ölçümler oluşan geometriden yapılır.
4. Sabit kap alanı ve sabit çekirdek hücresiyle kalınlık sıkışması: `t_N' = λ t_N` → `q' = q / λ` (yarıya sıkışma oranı ikiye katlar).
5. Eğri / değişen kesitli BL: `t_BL,eş = V_BL / A_kap ≠ t_N`. Kesik piramit (taban `s` ile ölçekli): `t_eş = t (1 + s + s²)/3`;
   silindirik duvar (kap yarıçapı `ρ`): `t_eş = t (1 + t/(2ρ))`.
6. **Dual (poly) hücrenin yarım hücre etkisi.** Tet ağının SINIR düğümünün dual hücresi yarım hücredir. Prizmatik dizilişte
   (her kap düğümünün tam üstünde `δ` yükseklikte bir iç düğüm) her dik prizmanın altı düğümü aynı küre üzerindedir; üç tetinin
   çevrel merkezi `δ/2` yüksekliktedir. Kap düğümünün dual hücresi, yüzey dual çokgeni üzerinde `δ/2` yükseklikli prizmadır:
   `l_poly = δ / 2`, `q = δ / (2 t_N)`. Aynı diziliş tet düzeyinde `q_tet = δ / (3 t_N)` verir: **poly dönüşümü arayüz oranını
   bu dizilişte 3/2 ile çarpar** (tet düzeyi 1 ↔ poly düzeyi 1.5).
7. Aynı dizilişte ikinci halka (tohum düğümünün hücresi) `(δ + s_2)/2` yüksekliktedir (`s_2`: sonraki düğüm aralığı):
   halka 2 / halka 1 `= (δ + s_2)/δ`. Eşit aralıkta bu oran **2**'dir: sınırdaki yarım hücre nedeniyle halka 1 → 2 oranı
   düzgün aralıklı bir tet ağında bile 2'nin altına inmez (aralık küçültülmedikçe).
8. `q* = 1.5` ve eşit-hacim `t_N = H/3` birlikte `δ = 3 t_N = H` verir: tohum yüksekliği düzgün tetin yüksekliğidir.

## 3. Ölçüm: üretim kaydı ve bağımsız yeniden ölçüm

- **[D]** Her koşuda (BL-first) nihai ağ üzerinde her gerçek kap için kayıt tutulur ve `<çıktı>/kap_arayuz.csv` dosyasına yazılır
  (`capRecord <dosya>|off`): `tur` (kap / yan), `bl_hucre`, `cekirdek_hucre`, `sutun`, `katman`, `sutun_katman`, `yama`, `yuz_sayisi`,
  `A_kap`, `V_BL`, `V_poly`, `l_poly`, `t_BL_es`, `q`, `R`, `gecerli`, `d_n`, `d_t`, `t_N`, `h_kap`, `dik_olmama_derece`, `carpiklik`,
  `en_kucuk_yuz_orani`, `dar`, `durum`, `sikistirma`, `tohum_katmani`, `dugum`, `dugum_kap_sayisi`, merkez, yüz kimlikleri.
  Hücre ve yüz kimlikleri yazılan ağın kimlikleridir (yeniden numaralamadan sonra). Özet: `[CAPTRANS]` satırları ve kayıt JSON
  (`kap_gecisi`: `tohum`, `tet_duzeyi`, `olcum`).
- **[D]** Hizalanma hacim oranından ayrı raporlanır (`olcu=hizalanma`): `d_n/t_N`, `d_t/h_kap`, kap normali ile merkezler doğrusu
  arasındaki açı (`dik_olmama_derece`), yüz çarpıklığı (`1 − |ΣA| / yelpaze alanı`), kap alanının %5'inden küçük parçası olan kap
  sayısı (`kucuk_yuzlu`), birden çok yüzden oluşan kap sayısı (`cok_parcali`). Bunların kabul eşiği tanımlanmadı **[?]**; düşük hacim
  oranı tek başına iyi kalite sayılmaz, bu yüzden kalite kapıları (bölüm 7.3) ayrıca verilir.
- **[D]** Bağımsız yeniden ölçüm: `python3 tools/bl_arayuz.py <vaka> [--tanima] [--bolge …]` kaydı okur, her satır için hacimleri
  ve ortak alanı yazılan mesh dosyalarından yeniden hesaplar. new3ar varsayılan çıktısında kayıtla en büyük bağıl fark `q` için
  5.01e-12, `A_kap` için 4.93e-12; yüz / hücre çifti tutarsızlığı 0; dağılım backend ile aynı (ör. q P50 1.557, P90
  2.666, P99 4.583). Çıktılar: `docs/kap_gecisi/new3ar_once_bagimsiz.md`, `…_varsayilan_bagimsiz.md`.
- **[D]** Yan temas: ölçülen bütün BL-first koşularda (swirler new3ar / new4, kutu, 14 kabul geometrisinin `first` ve `ar` varyantları)
  `yan_temas = 0`, `kapsiz_sutun = 0`, `etiket_uyusmazligi = 0`, `pozitif_olmayan_hacim = 0`. Bu kod tabanında katman sonlanması
  sütunu sıfır kalınlığa indirerek kapatır; BL hücresinin yan yüzü çekirdek hücresine açılmaz. Rapordaki `yan` dalı bu yüzden gerçek
  bir ağla sınanmadı **[?]**.
- **[D]** Önceki "bilinen" sayılar (arayüz R medyanı ≈ 2.8, P99 ≈ 17.6) bağımsız aracın KENDİ sütun tanımasından geliyordu. Aynı temel
  ağda araç 20 289 "kapak yüzü" tanıyor; bunların 16 869'u üretimin 24 556 kapak yüzüyle ortak, 3 420'si üretimde kapak değil (araç
  üst BL katmanlarının bir bölümünü BL olarak tanımıyor), araç ayrıca 27 418 "yan temas" sayıyor. Aracın tanımasıyla R P50 / P90 /
  P99 = 2.689 / 8.296 / 17.5 (önce) ve 1.583 / 3.632 / 6.707 (varsayılan). Üretim etiketleriyle temiz kap dağılımı aşağıdadır;
  ürün sahibinin uyardığı karışma (kap + yan bağlantı) aracın tanımasında gerçekten vardı.

Temel durum (new3ar, `capSeed off`, `polyMesher_ref` ile bayt eşit, 101955 hücre, 22 796 kap, yan temas 0):
q P50 2.496, P90 4.768, P95 6.02, P99 9.241, en büyük 18.29; q > 3: 7996, q > 5:
1991. `l_poly` P50 0.5639, `t_BL,eş` P50 0.1808 (geometri birimi). `d_n/t_N` P50 1.777, `d_t/h_kap` P50 0.0643.
Halka 1 → 2 R P50 5.13 (P90 10.68), halka 2 → 3 1.56; halka 1 hücre başına SC P50 7.383.

## 4. Neden ayrıştırma (diğer her şey sabit; `capSeed off` temelinden)

Deneyler: (i) boyut alanı kaynaklarının gerçek kapaktan kurulması (`sizeSources cap`), (ii) kap başlangıç kontrolü (`capStart on`),
(iii) tet üreticinin hedefi aşması (`volumeSizeScale`), (iv) kapağın arkasındaki ilk tet düğümlerinin yeri (tohumlu ofset katmanı),
(v) dual nokta yerleşimi (`dualCentre staged`, `dualSafeZone`), (vi) sıkışma / sonlanma bölgeleri (sınıf ayrımıyla: `kap_sikismis`).

### 4.1 Tet düzeyi ↔ poly düzeyi (swirler new3ar)

| koşu | kap üçgeni | tepe düğümü sınırda | H/h_kap P50 | (tepe iç düğüm) | tau_h P50 | q_tet P50 | q_tet P90 | poly q P50 | poly / tet |
|---|---|---|---|---|---|---|---|---|---|
| temel | 40071 | 8656 | 1.185 | 1.248 | 0.226 | 1.474 | 2.083 | 2.496 | 1.69 |
| (i) sizeSources cap | 40071 | 8300 | 1.157 | 1.213 | 0.232 | 1.435 | 2.016 | 2.442 | 1.70 |
| (i+ii) + capStart | 40071 | 7651 | 1.096 | 1.147 | 0.244 | 1.367 | 1.875 | 2.340 | 1.71 |
| (iii) volumeSizeScale 0.7 | 40071 | 7026 | 0.979 | 1.014 | 0.273 | 1.220 | 1.635 | 2.122 | 1.74 |
| tetAlgorithm delaunay | 40071 | 8485 | 1.172 | 1.236 | 0.229 | 1.457 | 1.977 | 2.440 | 1.67 |
| (iv) tohum 1 katman | 40071 | 4899 | 0.778 | 0.784 | 0.345 | 0.965 | 1.010 | 1.549 | 1.61 |
| (iv) tohum 2 katman | 40071 | 4940 | 0.778 | 0.784 | 0.345 | 0.965 | 1.011 | 1.553 | 1.61 |
| varsayılan | 40071 | 4881 | 0.782 | 0.788 | 0.345 | 0.966 | 1.018 | 1.557 | 1.61 |

### 4.2 Arayüz ve halkalar (swirler new3ar)

| ölçü | temel | (i) sizeSources cap | (i+ii) + capStart | (iii) volumeSizeScale 0.75 | (iii) volumeSizeScale 0.7 | tetAlgorithm delaunay | (v) dualCentre staged | (v) dualSafeZone 0.001 | (v) dualSafeZone 0.249 | (iv) tohum 1 katman | (iv) tohum 2 katman | (iv)+(iii yerel) varsayılan |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hucre | 101955 | 102546 | 106419 | 118769 | 124801 | 105731 | 101955 | 101955 | 101955 | 114468 | 122539 | 127634 |
| cekirdek | 33567 | 34149 | 38028 | 50375 | 56410 | 37340 | 33567 | 33567 | 33567 | 46077 | 54148 | 59243 |
| sure_s | 22.8 | 24.9 | 25.6 | 25.7 | 29.6 | 29.8 | 22.2 | 26.1 | 25.4 | 27.5 | 34.6 | 28.8 |
| tohum | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 16118 | 27891 | 16138 |
| q[kap] p50 | 2.496 | 2.442 | 2.34 | 2.177 | 2.122 | 2.44 | 2.584 | 2.538 | 2.082 | 1.549 | 1.553 | 1.557 |
| p90 | 4.768 | 4.665 | 4.164 | 3.699 | 3.583 | 4.702 | 5.012 | 4.759 | 4.651 | 2.668 | 2.675 | 2.666 |
| p95 | 6.02 | 6.08 | 5.14 | 4.673 | 4.446 | 6.115 | 6.276 | 6.001 | 5.926 | 3.401 | 3.395 | 3.398 |
| p99 | 9.241 | 9.306 | 7.578 | 6.885 | 6.447 | 9.179 | 9.763 | 9.273 | 9.409 | 4.586 | 4.575 | 4.583 |
| max | 18.29 | 40.72 | 14.96 | 13.81 | 13.17 | 18.55 | 23.16 | 17.92 | 22.55 | 11.97 | 12.31 | 10.09 |
| >3 | 7996 | 7523 | 6367 | 4401 | 4030 | 7153 | 8696 | 8207 | 6430 | 1705 | 1700 | 1674 |
| >5 | 1991 | 1902 | 1247 | 899 | 738 | 1955 | 2297 | 1990 | 1863 | 137 | 152 | 152 |
| n | 22796 | 22799 | 22797 | 22798 | 22797 | 22797 | 22796 | 22796 | 22796 | 22797 | 22797 | 22797 |
| q[kap_duz] p50 | 2.498 | 2.439 | 2.335 | 2.166 | 2.105 | 2.426 | 2.587 | 2.542 | 2.079 | 1.498 | 1.499 | 1.503 |
| p90 | 4.086 | 3.885 | 3.607 | 3.091 | 3.019 | 3.739 | 4.348 | 4.078 | 4.033 | 2.039 | 2.046 | 2.06 |
| p95 | 4.667 | 4.487 | 4.046 | 3.437 | 3.348 | 4.274 | 4.965 | 4.63 | 4.855 | 2.292 | 2.306 | 2.322 |
| p99 | 6.123 | 6.062 | 5.141 | 4.218 | 4.188 | 5.716 | 6.384 | 5.997 | 6.728 | 2.775 | 2.803 | 2.843 |
| max | 18.29 | 10.9 | 9.62 | 10.58 | 11.11 | 13.91 | 18.9 | 17.92 | 19.1 | 7.473 | 6.573 | 6.344 |
| >3 | 5649 | 5127 | 4060 | 2120 | 1825 | 4641 | 6301 | 5832 | 4327 | 94 | 106 | 121 |
| >5 | 598 | 501 | 215 | 46 | 35 | 405 | 844 | 584 | 764 | 4 | 6 | 3 |
| n | 17596 | 17594 | 17596 | 17595 | 17596 | 17596 | 17596 | 17596 | 17596 | 17596 | 17596 | 17596 |
| h1>2 R p50 | 5.127 | 4.862 | 3.957 | 2.856 | 2.569 | 4.056 | 4.745 | 5.056 | 5.827 | 2.465 | 2.14 | 2.169 |
| p90 | 10.68 | 9.765 | 7.69 | 5.153 | 4.561 | 7.804 | 9.845 | 10.29 | 14.52 | 4.894 | 4.146 | 3.782 |
| h2>3 R p50 | 1.556 | 1.55 | 1.534 | 1.354 | 1.314 | 1.451 | 1.565 | 1.556 | 1.597 | 3.411 | 1.47 | 1.648 |
| SC h1 p50 | 7.383 | 6.93 | 5.95 | 4.438 | 4.075 | 5.974 | 6.961 | 7.197 | 9.588 | 4.284 | 3.664 | 3.669 |
| SC h2 p50 | 8.491 | 7.881 | 5.904 | 3.925 | 3.428 | 6.174 | 7.984 | 8.202 | 11.61 | 5.595 | 3.017 | 3.228 |
| d_n/t_N p50 | 1.777 | 1.75 | 1.702 | 1.623 | 1.598 | 1.753 | 1.818 | 1.8 | 1.587 | 1.299 | 1.301 | 1.304 |
| d_t/h p50 | 0.0643 | 0.0627 | 0.062 | 0.0583 | 0.0575 | 0.059 | 0.0674 | 0.0616 | 0.0879 | 0.0477 | 0.0483 | 0.0483 |
| dik_olm p99 | 46.88 | 47.34 | 45.22 | 44.64 | 44.29 | 48.18 | 46.13 | 46.87 | 47.82 | 41.73 | 42.26 | 42.89 |
| OQ min | 0.2 | 0.181 | 0.2 | 0.2003 | 0.2001 | 0.2 | 0.2001 | 0.2001 | 0.2001 | 0.2003 | 0.2 | 0.2 |
| <0.10 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| <0.25 | 1189 | 1221 | 1091 | 1151 | 1182 | 1223 | 1134 | 1312 | 1449 | 980 | 1094 | 1049 |
| no_max | 67.46 | 68.2 | 68.63 | 66.33 | 69.85 | 66.25 | 66.88 | 66.91 | 67.37 | 68.51 | 69.05 | 69.21 |
| skew | 3.728 | 3.784 | 3.737 | 3.752 | 3.728 | 3.728 | 3.728 | 3.817 | 3.728 | 3.728 | 3.819 | 3.728 |
| tet_min | 0.2421 | 0.2756 | 0.2849 | 0.2992 | 0.2992 | 0.1315 | 0.2421 | 0.2421 | 0.2421 | 0.2748 | 0.1057 | 0.2854 |
| planar ust | 92308>5815 | 94181>6083 | 100446>5711 | 122476>5214 | 133957>5401 | 95240>6204 | 79482>5758 | 89782>6587 | 102603>6030 | 102415>5131 | 112772>5433 | 123099>5443 |
| sonuc | OK | OK | OK | OK | OK | OK | OK | OK | OK | OK | OK | OK |

### 4.3 Kutu + silindir (`run/kutu.cfg`)

| koşu | kap üçgeni | tepe düğümü sınırda | H/h_kap P50 | (tepe iç düğüm) | tau_h P50 | q_tet P50 | q_tet P90 | poly q P50 | poly / tet |
|---|---|---|---|---|---|---|---|---|---|
| temel | 10586 | 2092 | 1.060 | 1.114 | 0.260 | 1.281 | 1.723 | 2.176 | 1.70 |
| (i) sizeSources cap | 10586 | 2048 | 1.059 | 1.113 | 0.260 | 1.280 | 1.719 | 2.173 | 1.70 |
| (i+ii) + capStart | 10586 | 1958 | 1.047 | 1.093 | 0.264 | 1.262 | 1.699 | 2.156 | 1.71 |
| (iii) volumeSizeScale 0.7 | 10586 | 1660 | 0.885 | 0.908 | 0.315 | 1.058 | 1.365 | 1.800 | 1.70 |
| tetAlgorithm delaunay | 10586 | 1997 | 1.058 | 1.104 | 0.261 | 1.276 | 1.647 | 2.151 | 1.69 |
| varsayılan | 10586 | 1567 | 0.816 | 0.817 | 0.335 | 0.996 | 1.001 | 1.508 | 1.51 |

| ölçü | temel | (i) sizeSources cap | (i+ii) + capStart | (iii) volumeSizeScale 0.7 | tetAlgorithm delaunay | (v) dualSafeZone 0.249 | (iv) tohum 1 katman (capSizeScale 1) | varsayılan |
|---|---|---|---|---|---|---|---|---|
| hucre | 28242 | 28248 | 28308 | 39697 | 29194 | 28242 | 30882 | 38044 |
| cekirdek | 11193 | 11199 | 11259 | 22648 | 12145 | 11193 | 13833 | 20995 |
| sure_s | 2.7 | 2.9 | 2.8 | 4.6 | 4 | 3.3 | 3.4 | 4.9 |
| tohum | 0 | 0 | 0 | 0 | 0 | 0 | 4131 | 4131 |
| q[kap] p50 | 2.176 | 2.173 | 2.156 | 1.8 | 2.151 | 1.813 | 1.509 | 1.508 |
| p90 | 3.082 | 3.072 | 2.991 | 2.267 | 2.834 | 3.251 | 2.074 | 2.076 |
| p95 | 3.361 | 3.348 | 3.239 | 2.443 | 3.074 | 3.69 | 2.254 | 2.254 |
| p99 | 3.971 | 3.934 | 3.75 | 2.768 | 3.619 | 4.706 | 2.5 | 2.502 |
| max | 5.98 | 6.598 | 5.582 | 3.734 | 5.03 | 8.016 | 3.237 | 3.242 |
| >3 | 678 | 670 | 557 | 21 | 346 | 771 | 4 | 4 |
| >5 | 7 | 7 | 1 | 0 | 1 | 40 | 0 | 0 |
| n | 5683 | 5683 | 5683 | 5683 | 5683 | 5683 | 5683 | 5683 |
| h1>2 R p50 | 3.103 | 3.113 | 3.086 | 1.66 | 2.805 | 3.621 | 2.277 | 1.952 |
| p90 | 4.772 | 4.777 | 4.697 | 2.38 | 4.044 | 7.01 | 3.317 | 2.761 |
| h2>3 R p50 | 1.19 | 1.185 | 1.192 | 1.245 | 1.171 | 1.343 | 1.778 | 1.21 |
| SC h1 p50 | 4.177 | 4.175 | 4.141 | 2.283 | 3.663 | 5.734 | 3.307 | 2.746 |
| SC h2 p50 | 3.871 | 3.895 | 3.888 | 1.897 | 3.356 | 5.31 | 2.848 | 2.238 |
| d_n/t_N p50 | 1.639 | 1.637 | 1.632 | 1.458 | 1.623 | 1.495 | 1.316 | 1.317 |
| d_t/h p50 | 0.0497 | 0.0496 | 0.0504 | 0.0433 | 0.0455 | 0.0792 | 0.0569 | 0.0567 |
| dik_olm p99 | 31.33 | 31.28 | 31.23 | 31.13 | 31.37 | 29.68 | 31.38 | 31.41 |
| OQ min | 0.2002 | 0.2004 | 0.2033 | 0.2067 | 0.2055 | 0.2026 | 0.2117 | 0.2035 |
| <0.10 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| <0.25 | 21 | 20 | 28 | 15 | 30 | 78 | 12 | 12 |
| no_max | 64.98 | 64.98 | 64.74 | 64.74 | 65.07 | 65.36 | 64.73 | 64.97 |
| skew | 3.198 | 3.139 | 3.413 | 3.238 | 3.285 | 3.726 | 3.43 | 3.73 |
| tet_min | 0.2781 | 0.2781 | 0.3003 | 0.3 | 0.1524 | 0.2781 | 0.285 | 0.3 |
| planar ust | 21535>43 | 21698>46 | 21828>36 | 40311>64 | 18643>58 | 32890>41 | 19817>27 | 30023>52 |
| sonuc | OK | OK | OK | OK | OK | OK | OK | OK |

### 4.4 Ne doğrulandı, ne doğrulanmadı

- **[D] Yarım hücre (hipotez a doğrulandı).** Temelde tet düzeyinde `q_tet` P50 1.474, poly düzeyinde `q` P50
  2.496: oran 1.69 (ideal prizmatik dizilişte 1.5, türetim 2.6). Kutuda 1.70. Yani arayüz oranının bir çarpanı poly
  dönüşümünün kendisinden gelir (sınır düğümünün dual hücresi yarım hücredir) ve tet düzeyinde 1 olan oran poly düzeyinde 1.5–1.7 olur.
- **[D] İlk iç düğümlerin yeri (iv).** Temelde kapak üçgenine oturan tetin yüksekliği `H / h_kap` P50 1.185 (tepe düğümü iç
  düğüm olanlarda 1.248; düzgün tet 0.8165), `tau_h` P50 0.226. 40 071 kapak üçgeninin 8656'sında tetin
  tepe düğümü yine çekirdek sınırındadır (arkada iç düğüm yok: dar aralık, köşe). Tohumlu katmanla `H / h_kap` 0.778,
  `tau_h` 0.345, `q_tet` 0.965, poly `q` 1.549 olur: arayüz oranındaki düşüşün tamamına yakını bu
  değişkendendir.
- **[D] Tet üreticinin hedefi aşması (iii).** Gmsh HXT iç düğümlerde hedefin 1.43 katı kenar gerçekleştirir (`[SIZE] gerceklesen
  h_gercek/h_hedef` P50 1.4316). `volumeSizeScale 0.7` arayüz q medyanını 2.496 → 2.122, halka 1 → 2'yi
  5.13 → 2.57 yapar (hücre +%22.4): halka 1 → 2 sıçramasının büyük bölümü buradan gelir (1.43³ ≈ 2.9 hacim çarpanı ×
  yarım hücre çarpanı 2 ≈ 5.8; ölçülen 5.13), arayüz q'su için ise ikincil etkendir.
- **[D] Kaynak konumu (i) ve başlangıç kontrolü (ii)** küçük etkilidir: q P50 2.496 → 2.442 → 2.34;
  halka 1 → 2 5.13 → 4.86 → 3.96. Hipotez (b) (bayat / büyük boyut) tek başına ana neden değildir.
- **[D] Dual nokta yerleşimi (v)** yalnız yer değiştirir: ağırlık merkezi dualı (`dualSafeZone 0.249`) arayüz q medyanını
  2.082 yapar ama halka 1 → 2'yi 5.83'e çıkarır; `dualCentre staged` q 2.584, halka 1 → 2
  4.75. Düğüm eklemeden yapılan nokta kaydırma arayüz ile ilk halka arasında sıfır toplamlı bir takastır (önceki
  `maxVolumeRatio` gözlemiyle aynı yön). Hipotez (c) ana neden değildir.
- **[D] Sıkışma / sonlanma (vi).** Sıkışmış sütunların kapları (`kap_sikismis`, 470 kap) temelde q P50 2.215 ile genel dağılımdan
  kötü değildir; swirlerde ana neden sıkışma değildir. Türetim 2.4 (q' = q/λ) geçerlidir, ancak sıkışan yerde `h_kap` da küçük
  olduğundan çekirdek hücresi de küçülmüştür. Yerel katkıların tam ayrıştırması yapılmadı **[?]**.
- **[D] Tet algoritması**: Gmsh Delaunay ile temel q P50 2.44, halka 1 → 2 4.06: algoritmaya özgü değil.
- **[?]** Ticari referans mesherin arayüzde ne yaptığı (yarım hücreyi nasıl dengelediği) bilinmiyor; buradaki açıklama yalnız
  polyMesher'ın kendi ağları için doğrulandı.

## 5. Uygulanan yöntem

### 5.1 Tohumlu ofset katmanı (`capSeed`) [P]

BL bittikten (sıkıştırma ve sonlandırma tamam), çekirdek tetleri örülmeden önce her kap düğümünün arkasına, kap normali üzerinde,
`δ` yükseklikte bir iç tet düğümü ("tohum") yerleştirilir ve tet üreticiye kap düğümü → tohum kenarıyla birlikte verilir. BL
tetlerden türetilmez, BL'ye dokunulmaz (ilk katman yüksekliği, katman sırası, katman sayısı, kalınlık aynen kalır; `bl_kayit.json`
bayt bayt aynı). Yüzey ağı ve kapak üçgenleri değişmez.

| Kural | Sınıf | Açıklama |
|---|---|---|
| `δ_hedef = 2 q* t_N` | [M]+[P] | ideal prizmatik dizilişte `l_poly = δ/2` (türetim 2.6); `q*` = `capSeedRatio` (1.5) proje hedefidir |
| `δ = clamp(δ_hedef, capSeedMinAspect × h_kap, capSeedMaxAspect × h_kap)` | [P] | 0.5 … 1.0. Alt sınır: ilk çekirdek kenarı `t_N`'ye eşitlenmez (yassı tet ve gereksiz incelme yok). `t_N ≪ h_kap` ise hedefe **ulaşılmaz**; `alt_en_boy` sayacıyla raporlanır |
| aralık: `z_M ≤ D_core × M / (2M − 2 + capSeedGapCells)` | [P] | `capSeedGapCells 3`, tek katman: açıklığın üçte biri (karşılıklı iki kapak ortadaki üçte biri boş bırakır). Önce dış katmanlar düşer, sonra `δ` kısalır |
| dar aralık: `D_core/3 < 0.5 h_kap ≤ D_core/2` ise açıklığın ortasına tek tohum (`capSeedMid on`) | [P] | iki kapak aynı orta yüzeyi önerir; orta tohumlar birbirine `capSeedMidSpacing × h_kap` (0.8) yaklaşamaz. Daha dar aralıkta tohum yok (`aralik`) |
| açıklık: başka bir çekirdek sınırı düğümü `capSeedClearance × z` (0.75) içindeyse, düğümü içermeyen bir sınır üçgeni o uzaklıktaysa ya da tohum kendi üçgenlerinin düzleminden `0.375 z`'den alçaksa tohum konmaz | [P] | içbükey köşe ve kıvrımlar (`sinir_yakin`, `yuz_yakin`) |
| (v33.2) üçgen ızgarası: sınır üçgenleri `2 × medyan h_kap` hücreli ızgaraya konur; sınır kutusu 4096'dan çok hücre kaplayan üçgen (büyük uzak alan, ör. 50 m kutu, 1250 mm üçgen) 64 kat iri ikinci ızgaraya gider | [P] | yalnız aday kümesi değişir, karar (`yuz_yakin`) aynı kesin uzaklık testiyle verilir: sonuç bayt bayt aynı; eski ince ızgara gen5 / 25 m kutuda ~1e8 girdi, 6 GB, bellek taşması |
| tohum aralığı: kabul edilmiş bir tohum `capSeedSpacing × h_kap` (0.5) içindeyse konmaz | [P] | içbükey yüzeyde birbirine yaklaşan normaller (`tohum_yakin`) |
| uygunluk: yalnız katmanı olan, kap normali tanımlı ve çevresindeki bütün üçgenleri katmanlı duvar olan düğümler | [P] | katmansız sınıra oturan kavşak düğümleri ve sonlanmış sütunlar tohum almaz (`uygun_degil`); sonlanma bölgesinin üstü tet üreticiye bırakılır |
| katman sayısı `capSeedLayers` (1), aralık büyümesi `capSeedGrowth` (1.3) | [P] | katman m, m−1'in `δ × 1.3^(m−1)` üstünde |
| yalnız `tetAlgorithm hxt` ile varsayılan; `delaunay` ile ancak açıkça `capSeed on` | [P]+[D] | ölçüm: Gmsh Delaunay gömülü düğümlerin çevresinde çok sayıda kötü tet üretiyor (aşağıda) |
| tek hacim | [P] | birden çok hacimde atlanır (`birden-cok-hacim`) |

Kullanılan veriler şartnamenin istediği gibi birliktedir: kapağın teğet boyutu `h_kap`, gerçek son katman kalınlığı `t_N`, kalan
açıklık `D_core`, yerel eğrilik (açıklık / aralık denetimleri üzerinden), kullanıcı boyut sınırları (hacim hedefi `minSize` altına
inmez; tohum yüksekliği BL yükseklikleri gibi `minSize` ile sınırlanmaz, `h_kap`'a oranla sınırlanır **[P]**), korunan ilk katman
yüksekliği (BL değişmez). Bütün sınamalar uzunluk oranlarıdır: mm ve m modeli aynı kararı verir (birim testi). Düğüm sırasıyla, seri
ve deterministik çalışır.

Tet üreticiye veriliş **[D]**: tohumlar tek bir ayrık eğri varlığının düğümleridir; elemanları kap düğümü → tohum (ve tohum → tohum)
doğru parçalarıdır; eğri hacme gömülür (`gmsh::model::mesh::embed`). Ölçüm: tohumlar çıplak nokta olarak gömüldüğünde
(`PM_CAPSEED_POINTS=1`, yalnız karşılaştırma için) Gmsh HXT bazı tohumların 0.014–0.07 uzağına (h_kap ≈ 0.55 iken) kendi düğümlerini
ekliyor ve tet biçim kalitesi en küçüğü 0.24'ten 0.04'e düşüyordu; doğru parçalarıyla en yakın düğüm çifti 0.25'tir. Gömülü varlıklar
varken Gmsh'in düğüm yeniden numaralaması (`Mesh.Renumber`) yüzey düğüm kimliklerini değiştirdiği için tohumlu üretimde kapatılır ve
sonra geri açılır; aday denetimi kimliklerin değişmediğini ayrıca sınar.

### 5.2 Aday denetimi ve geri alma [P]

Tohumlu tet ağı bir adaydır (`[CAPTRANS] tohum aday_denetimi`): (1) tet var; (2) çekirdek sınırı düğüm kimlikleri ve koordinatları
değişmemiş; (3) sıfır / negatif hacimli tet yok (pozitif hacim); (4) ikiden çok tete ait yüz yok (manifoldluk); (5) tetlerin sınır
yüzleri tam olarak çekirdek sınırı üçgenleri (ortak yüz bağlantısı, geometrik uyum); (6) tet hacmi = çevrelenen çekirdek hacmi (1e-6).
Biri sağlanmazsa bütün tohumlar modelden çıkarılır ve çekirdek tohumsuz örülür (`tohum GERI ALINDI neden=…`). Ayrıca biçim kalitesi
`capSeedMinTet` (0.1) altındaki tetlerin düğümü olan tohumlar ve yüzey komşularının tohumları çıkarılır, çekirdek yeniden örülür
(en çok `capSeedRounds` = 2 tur; `tohum geri_alma … neden=kotu_tet`). Nedenlere göre sayım günlükte ve kayıtta durur. BL sırası ve ilk
katman koruması bu aşamada yapısal olarak sağlanır (BL değişmez); nihai ağın pozitif hacim / kapalılık / kalite denetimleri mevcut
CHECK aşamasında aynen sürer. Tohumlu ağ nihai kalite kapılarını geçemezse otomatik tohumsuz yeniden üretim **yoktur** **[?]**.

new3ar varsayılan koşusu: 20418 çekirdek sınırı düğümü; yerleşen 16138, uygun değil
485, aralık 100, sınır yakın 2093, tohum yakın 520,
yüz yakın 1082; sınır türü: hedef 15529, alt en-boy 2, aralıkla kısalan
431, aralık ortası 176; kötü tet nedeniyle çıkarılan düğüm
0; uygulanan tohum 16138. `δ / h_kap` P10 / P50 / P90 =
0.7176 / 0.8082 / 0.8513.

### 5.3 Tohumların arkasında yerel boyut düzeltmesi (`capSizeScale`) [P]

Yalnız tohum konduğunda sıçrama ortadan kalkmaz, tohumlu katmanın arkasına taşınır: tek katmanda halka 2 → 3 R P50 3.41
(P90 7.15), iki katmanda halka 3 → 4 4.19 (P90 10.45). Nedeni (iii)'tür: tohumların arkasındaki ilk serbest
düğümler hedefin 1.43 katı aralıkla ve teğet yönde de irileşerek gelir. Bu yüzden tohumlu kapakların çevresinde hacim hedefi yerel
olarak küçültülür:

`s(d) = capSizeScale` (0.7) `d ≤ 3 h_kap` için; `8 h_kap`'a kadar doğrusal olarak 1'e döner; ötesinde değişmez (`capSizeReach 3 8`).
`d`: en yakın tohumlu kap düğümüne uzaklık, `h_kap`: o düğümün teğet boyutu. Hedef `minSize` altına inmez. 0.7 ≈ 1/1.43 ölçülen
aşmanın tersidir; evrensel bir sabit değildir. Uzak alan (kullanıcının `growthRate` / `maxSize` ile istediği) değişmez; genel
`volumeSizeScale` değişmez ve ayrı bir seçenek olarak kalır.

### 5.4 Şartnamedeki seçeneklerin durumu

| Seçenek (şartname 7) | Durum | Ölçüm / gerekçe |
|---|---|---|
| 1. Güncel kap yüzeyinden boyut alanı | değerlendirildi; `sizeSources cap` seçenek olarak **kapalı** kaldı | tek başına q P50 2.496 → 2.442. Tohumlar ve `capSizeScale` zaten BL SONRASI gerçek kap verisini (`t_N`, `h_kap`, `D_core`) kullanır; zarf alanının kendi kaynakları varsayılanda hâlâ BL öncesi duvardadır (kapakta medyan +%8, `docs/hacim_buyume.md` §2.2) **[?]** |
| 2. Kap çevresinde tet yerleşimi | **varsayılan** (`capSeed`) | bölüm 7 |
| 3. İlk çekirdek hücrelerinin yerel inceltilmesi | **varsayılan** (`capSizeScale`, tohumlarla birlikte); `capStart` ayrı seçenek, kapalı | bölüm 6.3 |
| 4. Yerel yeniden örme | yalnız geri alma mekanizması olarak (kötü tetli tohumlar çıkarılıp ÇEKİRDEĞİN TAMAMI yeniden örülür) | gerçek yerel boşluk yeniden örmesi yazılmadı |
| 5. Arayüzde dual topoloji / nokta yerleşimi | değerlendirildi, değişiklik yok | sıfır toplamlı takas (bölüm 4.4); yarım hücreyi değiştiren bir topoloji işlemi yazılmadı |
| 6. Kontrollü sonlandırma + uyumlu geçiş hücreleri | yapılmadı | bu kod tabanında yan temas oluşmuyor (bölüm 3); sonlanmış sütunların üstüne tohum konmaz |
| Anizotrop boyutlandırma / prizma-piramit geçiş katmanı | yapılmadı | tohumlu tet katmanı aynı amaca hizmet eden seçilen yöntemdir |

## 6. Parametre duyarlılığı (swirler new3ar; her sütun tek parametre farkı)

### 6.1 Hedef `q*` (`capSeedRatio`)

| koşu | hücre | arayüz q P50 | halka 1→2 R P50 (P90) | 2→3 | 3→4 | 4→5 | 5→6 | 6→7 |
|---|---|---|---|---|---|---|---|---|
| q* 1.0 | 133907 | 1.136 | 2.44 (4.26) | 1.70 (2.92) | 1.39 (2.15) | 1.66 (2.96) | 1.88 (3.38) | 1.65 (2.65) |
| q* 1.25 | 130695 | 1.359 | 2.29 (3.96) | 1.68 (2.84) | 1.42 (2.17) | 1.69 (3.00) | 1.86 (3.26) | 1.67 (2.64) |
| q* 1.5 (varsayılan) | 127634 | 1.557 | 2.17 (3.78) | 1.65 (2.78) | 1.45 (2.24) | 1.76 (3.16) | 1.80 (3.05) | 1.62 (2.68) |
| q* 2.0 | 121666 | 1.959 | 2.07 (3.82) | 1.67 (2.88) | 1.51 (2.49) | 1.83 (3.32) | 1.74 (3.07) | 1.67 (2.58) |

| ölçü | q* 1.0 | q* 1.25 | q* 1.5 (varsayılan) | q* 2.0 (capSeedMaxAspect 1.2) |
|---|---|---|---|---|
| hucre | 133907 | 130695 | 127634 | 121666 |
| cekirdek | 65516 | 62304 | 59243 | 53272 |
| sure_s | 38.3 | 32.1 | 28.8 | 29.6 |
| tohum | 17151 | 16592 | 16138 | 15655 |
| q[kap] p50 | 1.136 | 1.359 | 1.557 | 1.959 |
| p90 | 2.136 | 2.384 | 2.666 | 3.255 |
| p95 | 2.646 | 2.965 | 3.398 | 4.292 |
| p99 | 3.811 | 4.083 | 4.583 | 5.789 |
| max | 10.05 | 10.24 | 10.09 | 13.62 |
| >3 | 686 | 1098 | 1674 | 2691 |
| >5 | 70 | 95 | 152 | 606 |
| n | 22797 | 22797 | 22797 | 22798 |
| q[kap_duz] p50 | 1.042 | 1.273 | 1.503 | 1.94 |
| p90 | 1.484 | 1.789 | 2.06 | 2.514 |
| p95 | 1.748 | 2.087 | 2.322 | 2.708 |
| p99 | 2.412 | 2.638 | 2.843 | 3.423 |
| max | 6.969 | 5.726 | 6.344 | 7.278 |
| >3 | 51 | 59 | 121 | 437 |
| >5 | 2 | 2 | 3 | 12 |
| n | 17596 | 17596 | 17596 | 17595 |
| q[kap_dar] p50 | 1.264 | 1.454 | 1.55 | 1.593 |
| p90 | 2.046 | 2.391 | 2.53 | 2.765 |
| p95 | 2.629 | 2.836 | 2.942 | 3.212 |
| p99 | 4.197 | 4.626 | 4.984 | 5.371 |
| max | 10.05 | 10.24 | 9.759 | 12.52 |
| >3 | 128 | 159 | 177 | 240 |
| >5 | 17 | 27 | 36 | 52 |
| n | 3669 | 3669 | 3669 | 3669 |
| h1>2 R p50 | 2.439 | 2.287 | 2.169 | 2.07 |
| p90 | 4.264 | 3.962 | 3.782 | 3.821 |
| h2>3 R p50 | 1.701 | 1.675 | 1.648 | 1.67 |
| SC h1 p50 | 4.048 | 3.798 | 3.669 | 3.63 |
| SC h2 p50 | 3.564 | 3.373 | 3.228 | 3.189 |
| d_n/t_N p50 | 1.067 | 1.183 | 1.304 | 1.499 |
| d_t/h p50 | 0.0464 | 0.0471 | 0.0483 | 0.0486 |
| dik_olm p99 | 46.26 | 44.02 | 42.89 | 43.19 |
| OQ min | 0.2002 | 0.2001 | 0.2 | 0.2006 |
| <0.10 | 0 | 0 | 0 | 0 |
| <0.25 | 1162 | 1090 | 1049 | 1073 |
| no_max | 66.94 | 69.98 | 69.21 | 69.05 |
| skew | 3.77 | 3.758 | 3.728 | 3.801 |
| tet_min | 0.2019 | 0.282 | 0.2854 | 0.2751 |
| planar ust | 150854>5924 | 134249>5334 | 123099>5443 | 116049>5384 |
| sonuc | OK | OK | OK | OK |

`q*` küçüldükçe arayüz oranı düşer, hücre sayısı artar; `q* = 1.0`'da ortogonal kalite ve diğer kapılar hâlâ sağlanıyor ama `δ ≈ 0.54 h_kap`
ile tetler yassılaşır. `q* = 2.0` daha az hücreyle daha büyük arayüz oranı verir. 1.5, eşit-hacim `t_N` ile düzgün tet yüksekliğine
denk geldiği için seçildi (türetim 2.8) **[P]**.

### 6.2 Katman sayısı ve dar aralık tohumu

| koşu | hücre | arayüz q P50 | halka 1→2 R P50 (P90) | 2→3 | 3→4 | 4→5 | 5→6 | 6→7 |
|---|---|---|---|---|---|---|---|---|
| capSeedLayers 1 (varsayılan) | 127634 | 1.557 | 2.17 (3.78) | 1.65 (2.78) | 1.45 (2.24) | 1.76 (3.16) | 1.80 (3.05) | 1.62 (2.68) |
| capSeedLayers 2 | 129365 | 1.560 | 2.09 (3.62) | 1.32 (2.01) | 2.03 (4.06) | 1.73 (3.02) | 1.90 (3.37) | 1.54 (2.43) |
| capSeedLayers 3 | 132488 | 1.567 | 2.09 (3.67) | 1.30 (2.00) | 1.41 (2.42) | 4.42 (10.37) | 1.93 (3.37) | 1.63 (2.70) |
| capSeedMid off | 127466 | 1.570 | 2.18 (3.80) | 1.65 (2.78) | 1.45 (2.26) | 1.75 (3.14) | 1.80 (3.05) | 1.60 (2.66) |

| ölçü | capSeedLayers 1 (varsayılan) | capSeedLayers 2 | capSeedLayers 3 | capSeedMid off |
|---|---|---|---|---|
| hucre | 127634 | 129365 | 132488 | 127466 |
| cekirdek | 59243 | 60974 | 64097 | 59075 |
| sure_s | 28.8 | 38.5 | 41.4 | 31.6 |
| tohum | 16138 | 27891 | 36017 | 15976 |
| q[kap] p50 | 1.557 | 1.56 | 1.567 | 1.57 |
| p90 | 2.666 | 2.697 | 2.738 | 2.679 |
| p95 | 3.398 | 3.437 | 3.508 | 3.401 |
| p99 | 4.583 | 4.638 | 4.836 | 4.6 |
| max | 10.09 | 12.35 | 9.254 | 9.627 |
| >3 | 1674 | 1731 | 1807 | 1671 |
| >5 | 152 | 144 | 199 | 150 |
| n | 22797 | 22797 | 22797 | 22797 |
| q[kap_duz] p50 | 1.503 | 1.508 | 1.513 | 1.522 |
| p90 | 2.06 | 2.072 | 2.091 | 2.097 |
| p95 | 2.322 | 2.321 | 2.356 | 2.342 |
| p99 | 2.843 | 2.851 | 2.946 | 2.862 |
| max | 6.344 | 7.99 | 7.595 | 6.736 |
| >3 | 121 | 121 | 153 | 118 |
| >5 | 3 | 3 | 7 | 6 |
| n | 17596 | 17596 | 17596 | 17596 |
| q[kap_dar] p50 | 1.55 | 1.557 | 1.556 | 1.659 |
| p90 | 2.53 | 2.557 | 2.598 | 2.582 |
| p95 | 2.942 | 2.975 | 3.039 | 3.001 |
| p99 | 4.984 | 4.999 | 5.33 | 5.164 |
| max | 9.759 | 11.64 | 9.254 | 9.627 |
| >3 | 177 | 180 | 192 | 184 |
| >5 | 36 | 37 | 43 | 40 |
| n | 3669 | 3669 | 3669 | 3669 |
| h1>2 R p50 | 2.169 | 2.086 | 2.087 | 2.178 |
| p90 | 3.782 | 3.622 | 3.669 | 3.796 |
| h2>3 R p50 | 1.648 | 1.323 | 1.296 | 1.651 |
| SC h1 p50 | 3.669 | 3.485 | 3.507 | 3.707 |
| SC h2 p50 | 3.228 | 2.829 | 2.838 | 3.232 |
| d_n/t_N p50 | 1.304 | 1.306 | 1.308 | 1.307 |
| d_t/h p50 | 0.0483 | 0.0484 | 0.0482 | 0.0482 |
| dik_olm p99 | 42.89 | 42.27 | 42.11 | 43.27 |
| OQ min | 0.2 | 0.2003 | 0.2001 | 0.2001 |
| <0.10 | 0 | 0 | 0 | 0 |
| <0.25 | 1049 | 1028 | 1114 | 1052 |
| no_max | 69.21 | 68.3 | 67 | 65.78 |
| skew | 3.728 | 3.728 | 3.745 | 3.844 |
| tet_min | 0.2854 | 0.1057 | 0.0544 | 0.2854 |
| planar ust | 123099>5443 | 121853>5203 | 130412>5320 | 122706>5315 |
| sonuc | OK | OK | OK | OK |

İki ve üç katman arayüz oranını değiştirmez; halka 2 → 3'ü düşürür ama sıçramayı bir halka dışarı iter ve çekirdeği daha çok kez
yeniden ördürür (iki katmanda süre 37.8 / 38.5 / 38.6 s). `capSizeScale` ile birlikte tek katman benzer düzgünlüğü daha az süreyle verdiği için
varsayılan 1'dir **[P]**.

### 6.3 Yerel boyut düzeltmesi

| koşu | hücre | arayüz q P50 | halka 1→2 R P50 (P90) | 2→3 | 3→4 | 4→5 | 5→6 | 6→7 |
|---|---|---|---|---|---|---|---|---|
| capSizeScale 1 (kapalı) | 114468 | 1.549 | 2.46 (4.89) | 3.41 (7.15) | 1.60 (2.63) | 1.58 (2.55) | 1.63 (2.58) | 1.55 (2.40) |
| 0.8 | 121311 | 1.553 | 2.28 (4.16) | 2.03 (3.73) | 1.53 (2.44) | 1.70 (2.91) | 1.73 (2.93) | 1.60 (2.61) |
| 0.7 (varsayılan) | 127634 | 1.557 | 2.17 (3.78) | 1.65 (2.78) | 1.45 (2.24) | 1.76 (3.16) | 1.80 (3.05) | 1.62 (2.68) |
| 0.6 | 136817 | 1.557 | 2.07 (3.49) | 1.51 (2.42) | 1.33 (1.98) | 1.71 (3.11) | 1.94 (3.64) | 1.74 (2.78) |
| capSizeReach 2 5 | 124230 | 1.556 | 2.16 (3.80) | 1.71 (3.03) | 1.68 (3.14) | 1.86 (3.37) | 1.60 (2.55) | 1.63 (2.56) |
| capSizeReach 3 12 | 128637 | 1.557 | 2.16 (3.77) | 1.65 (2.77) | 1.43 (2.16) | 1.58 (2.56) | 1.76 (3.01) | 1.71 (2.94) |

| ölçü | capSizeScale 1 (kapalı) | 0.8 | 0.7 (varsayılan) | 0.6 | capSizeReach 2 5 | capSizeReach 3 12 |
|---|---|---|---|---|---|---|
| hucre | 114468 | 121311 | 127634 | 136817 | 124230 | 128637 |
| cekirdek | 46077 | 52920 | 59243 | 68426 | 55839 | 60246 |
| sure_s | 27.5 | 28.2 | 28.8 | 33.7 | 29 | 28.6 |
| tohum | 16118 | 16138 | 16138 | 16138 | 16138 | 16138 |
| q[kap] p50 | 1.549 | 1.553 | 1.557 | 1.557 | 1.556 | 1.557 |
| p90 | 2.668 | 2.692 | 2.666 | 2.615 | 2.675 | 2.675 |
| p95 | 3.401 | 3.457 | 3.398 | 3.299 | 3.398 | 3.394 |
| p99 | 4.586 | 4.619 | 4.583 | 4.475 | 4.591 | 4.579 |
| max | 11.97 | 14.38 | 10.09 | 9.571 | 10.6 | 10.21 |
| >3 | 1705 | 1741 | 1674 | 1537 | 1678 | 1692 |
| >5 | 137 | 158 | 152 | 135 | 148 | 149 |
| n | 22797 | 22797 | 22797 | 22797 | 22797 | 22797 |
| q[kap_duz] p50 | 1.498 | 1.499 | 1.503 | 1.507 | 1.502 | 1.503 |
| p90 | 2.039 | 2.051 | 2.06 | 2.056 | 2.066 | 2.062 |
| p95 | 2.292 | 2.311 | 2.322 | 2.316 | 2.323 | 2.322 |
| p99 | 2.775 | 2.79 | 2.843 | 2.845 | 2.829 | 2.847 |
| max | 7.473 | 6.859 | 6.344 | 6.162 | 6.331 | 5.807 |
| >3 | 94 | 104 | 121 | 123 | 112 | 125 |
| >5 | 4 | 5 | 3 | 4 | 4 | 3 |
| n | 17596 | 17596 | 17596 | 17596 | 17596 | 17596 |
| h1>2 R p50 | 2.465 | 2.278 | 2.169 | 2.073 | 2.162 | 2.163 |
| p90 | 4.894 | 4.163 | 3.782 | 3.494 | 3.795 | 3.774 |
| h2>3 R p50 | 3.411 | 2.031 | 1.648 | 1.512 | 1.708 | 1.653 |
| SC h1 p50 | 4.284 | 3.902 | 3.669 | 3.534 | 3.683 | 3.671 |
| SC h2 p50 | 5.595 | 3.809 | 3.228 | 2.924 | 3.346 | 3.216 |
| d_n/t_N p50 | 1.299 | 1.302 | 1.304 | 1.304 | 1.303 | 1.303 |
| d_t/h p50 | 0.0477 | 0.0482 | 0.0483 | 0.0488 | 0.0483 | 0.0483 |
| dik_olm p99 | 41.73 | 42.35 | 42.89 | 43.28 | 42.8 | 42.77 |
| OQ min | 0.2003 | 0.2001 | 0.2 | 0.2 | 0.2001 | 0.2 |
| <0.10 | 0 | 0 | 0 | 0 | 0 | 0 |
| <0.25 | 980 | 1035 | 1049 | 1084 | 1040 | 1032 |
| no_max | 68.51 | 68.24 | 69.21 | 68.43 | 69.71 | 69.19 |
| skew | 3.728 | 3.765 | 3.728 | 3.728 | 3.728 | 3.728 |
| tet_min | 0.2748 | 0.2854 | 0.2854 | 0.2854 | 0.2854 | 0.2854 |
| planar ust | 102415>5131 | 113418>5220 | 123099>5443 | 142345>5572 | 118314>5352 | 124804>5460 |
| sonuc | OK | OK | OK | OK | OK | OK |

## 7. Önce / sonra (aynı geometri, aynı ayarlar, aynı tanımlar)

### 7.1 Swirler `run/new3ar.cfg` (3 katman, büyüme 1.2, aspectRatio)

Hücre 101955 → 127634 (**+%25.2**). Süre (seri, üç tekrar, sıralı): önce 22.8 / 22.9 / 23.9 s, sonra 28.9 / 28.9 / 29.7 s;
medyan 22.9 → 28.9 s (**+%26.0**). Aynı koşu iki kez üretildiğinde çıktı bayt bayt aynıdır.

| koşu | hücre | arayüz q P50 | halka 1→2 R P50 (P90) | 2→3 | 3→4 | 4→5 | 5→6 | 6→7 |
|---|---|---|---|---|---|---|---|---|
| önce (capSeed off) | 101955 | 2.496 | 5.13 (10.68) | 1.56 (2.51) | 1.58 (2.56) | 1.62 (2.58) | 1.55 (2.50) | 1.51 (2.26) |
| yalnız tohum, 1 katman (capSizeScale 1) | 114468 | 1.549 | 2.46 (4.89) | 3.41 (7.15) | 1.60 (2.63) | 1.58 (2.55) | 1.63 (2.58) | 1.55 (2.40) |
| yalnız tohum, 2 katman (capSizeScale 1) | 122539 | 1.553 | 2.14 (4.15) | 1.47 (2.57) | 4.19 (10.45) | 1.62 (2.74) | 1.58 (2.59) | 1.49 (2.44) |
| varsayılan (1 katman + capSizeScale 0.7) | 127634 | 1.557 | 2.17 (3.78) | 1.65 (2.78) | 1.45 (2.24) | 1.76 (3.16) | 1.80 (3.05) | 1.62 (2.68) |
| 2 katman + capSizeScale 0.7 | 129365 | 1.560 | 2.09 (3.62) | 1.32 (2.01) | 2.03 (4.06) | 1.73 (3.02) | 1.90 (3.37) | 1.54 (2.43) |
| tohumsuz, volumeSizeScale 0.7 | 124801 | 2.122 | 2.57 (4.56) | 1.31 (1.94) | 1.40 (2.06) | 1.39 (2.06) | 1.41 (2.10) | 1.39 (2.09) |
| tohumsuz, volumeSizeScale 0.65 | 132287 | 2.063 | 2.34 (4.20) | 1.28 (1.86) | 1.35 (1.97) | 1.37 (2.00) | 1.38 (2.03) | 1.38 (2.04) |

| ölçü | önce (capSeed off) | yalnız tohum (capSizeScale 1) | varsayılan | tohumsuz, volumeSizeScale 0.7 | tohumsuz, volumeSizeScale 0.65 |
|---|---|---|---|---|---|
| hucre | 101955 | 114468 | 127634 | 124801 | 132287 |
| cekirdek | 33567 | 46077 | 59243 | 56410 | 63896 |
| sure_s | 22.8 | 27.5 | 28.8 | 29.6 | 33.8 |
| tohum | 0 | 16118 | 16138 | 0 | 0 |
| q[kap] p50 | 2.496 | 1.549 | 1.557 | 2.122 | 2.063 |
| p90 | 4.768 | 2.668 | 2.666 | 3.583 | 3.463 |
| p95 | 6.02 | 3.401 | 3.398 | 4.446 | 4.269 |
| p99 | 9.241 | 4.586 | 4.583 | 6.447 | 6.176 |
| max | 18.29 | 11.97 | 10.09 | 13.17 | 11.9 |
| >3 | 7996 | 1705 | 1674 | 4030 | 3675 |
| >5 | 1991 | 137 | 152 | 738 | 635 |
| n | 22796 | 22797 | 22797 | 22797 | 22797 |
| q[kap_duz] p50 | 2.498 | 1.498 | 1.503 | 2.105 | 2.046 |
| p90 | 4.086 | 2.039 | 2.06 | 3.019 | 2.942 |
| p95 | 4.667 | 2.292 | 2.322 | 3.348 | 3.256 |
| p99 | 6.123 | 2.775 | 2.843 | 4.188 | 3.998 |
| max | 18.29 | 7.473 | 6.344 | 11.11 | 7.104 |
| >3 | 5649 | 94 | 121 | 1825 | 1553 |
| >5 | 598 | 4 | 3 | 35 | 31 |
| n | 17596 | 17596 | 17596 | 17596 | 17596 |
| q[kap_kenar] p50 | 2.463 | 2.26 | 2.194 | 2.458 | 2.389 |
| p90 | 7.49 | 4.002 | 4.032 | 5.37 | 5.183 |
| p95 | 9.022 | 4.437 | 4.471 | 6.242 | 6.025 |
| p99 | 12.16 | 5.909 | 6.134 | 8.165 | 7.805 |
| max | 17.89 | 11.97 | 10.09 | 13.17 | 11.9 |
| >3 | 2347 | 1611 | 1553 | 2205 | 2122 |
| >5 | 1393 | 133 | 149 | 703 | 604 |
| n | 5200 | 5201 | 5201 | 5201 | 5201 |
| q[kap_dar] p50 | 2.054 | 1.538 | 1.55 | 1.969 | 1.93 |
| p90 | 3.915 | 2.552 | 2.53 | 3.035 | 2.909 |
| p95 | 4.65 | 3.085 | 2.942 | 3.712 | 3.513 |
| p99 | 7.784 | 5.284 | 4.984 | 6.872 | 6.293 |
| max | 14.84 | 10.7 | 9.759 | 13.17 | 10.42 |
| >3 | 818 | 201 | 177 | 384 | 322 |
| >5 | 132 | 43 | 36 | 94 | 69 |
| n | 3669 | 3669 | 3669 | 3669 | 3669 |
| q[kap_genis] p50 | 2.578 | 1.55 | 1.558 | 2.148 | 2.09 |
| p90 | 4.941 | 2.7 | 2.715 | 3.668 | 3.549 |
| p95 | 6.214 | 3.446 | 3.462 | 4.528 | 4.378 |
| p99 | 9.442 | 4.488 | 4.54 | 6.388 | 6.145 |
| max | 18.29 | 11.97 | 10.09 | 13.15 | 11.9 |
| >3 | 7178 | 1504 | 1497 | 3646 | 3353 |
| >5 | 1859 | 94 | 116 | 644 | 566 |
| n | 19127 | 19128 | 19128 | 19128 | 19128 |
| q[kap_sikismis] p50 | 2.215 | 1.968 | 1.854 | 2.031 | 1.981 |
| p90 | 3.934 | 3.319 | 3.24 | 3.95 | 3.726 |
| p95 | 5.174 | 4.216 | 4.226 | 5.244 | 4.454 |
| p99 | 7.687 | 5.796 | 6.802 | 9.044 | 7.415 |
| max | 9.084 | 10.7 | 10.09 | 10.43 | 9.731 |
| >3 | 119 | 69 | 64 | 83 | 75 |
| >5 | 26 | 10 | 9 | 26 | 19 |
| n | 470 | 470 | 470 | 470 | 470 |
| q[kap_yama:swirler_wall] p50 | 2.636 | 1.587 | 1.6 | 2.249 | 2.217 |
| p90 | 5.107 | 2.885 | 2.881 | 3.795 | 3.633 |
| p95 | 6.339 | 3.577 | 3.559 | 4.645 | 4.445 |
| p99 | 9.729 | 4.732 | 4.853 | 6.724 | 6.385 |
| max | 18.29 | 11.97 | 10.09 | 13.17 | 11.9 |
| >3 | 7025 | 1567 | 1548 | 3786 | 3470 |
| >5 | 1858 | 134 | 152 | 667 | 555 |
| n | 17492 | 17493 | 17493 | 17493 | 17493 |
| q[kap_yama:chamber_wall] p50 | 2.239 | 1.448 | 1.452 | 1.794 | 1.707 |
| p90 | 3.592 | 2.241 | 2.227 | 2.618 | 2.479 |
| p95 | 4.788 | 3.07 | 2.953 | 4.142 | 4.383 |
| p99 | 8.296 | 3.723 | 3.716 | 5.951 | 5.88 |
| max | 12.42 | 5.799 | 4.079 | 9.017 | 8.101 |
| >3 | 492 | 138 | 126 | 206 | 189 |
| >5 | 122 | 3 | 0 | 71 | 80 |
| n | 2607 | 2607 | 2607 | 2607 | 2607 |
| q[kap_yama:plenum_wall] p50 | 2.194 | 1.485 | 1.489 | 1.851 | 1.776 |
| p90 | 3.353 | 1.92 | 1.899 | 2.502 | 2.345 |
| p95 | 3.743 | 2.166 | 2.156 | 2.68 | 2.537 |
| p99 | 4.618 | 2.433 | 2.424 | 3.061 | 2.872 |
| max | 7.03 | 2.763 | 2.744 | 4.211 | 3.446 |
| >3 | 479 | 0 | 0 | 38 | 16 |
| >5 | 11 | 0 | 0 | 0 | 0 |
| n | 2697 | 2697 | 2697 | 2697 | 2697 |
| q[kap_tohumlu] p50 | - | 1.523 | 1.534 | - | - |
| p90 | - | 2.647 | 2.673 | - | - |
| p95 | - | 3.411 | 3.428 | - | - |
| p99 | - | 4.343 | 4.391 | - | - |
| max | - | 8.775 | 9.313 | - | - |
| >3 | - | 1320 | 1314 | - | - |
| >5 | - | 60 | 77 | - | - |
| n | - | 17372 | 17398 | - | - |
| q[kap_tohumsuz] p50 | - | 1.644 | 1.637 | - | - |
| p90 | - | 2.72 | 2.643 | - | - |
| p95 | - | 3.335 | 3.224 | - | - |
| p99 | - | 5.471 | 5.395 | - | - |
| max | - | 11.97 | 10.09 | - | - |
| >3 | - | 385 | 360 | - | - |
| >5 | - | 77 | 75 | - | - |
| n | - | 5425 | 5399 | - | - |
| h1>2 R p50 | 5.127 | 2.465 | 2.169 | 2.569 | 2.342 |
| p90 | 10.68 | 4.894 | 3.782 | 4.561 | 4.205 |
| h2>3 R p50 | 1.556 | 3.411 | 1.648 | 1.314 | 1.279 |
| SC h1 p50 | 7.383 | 4.284 | 3.669 | 4.075 | 3.838 |
| SC h2 p50 | 8.491 | 5.595 | 3.228 | 3.428 | 3.03 |
| d_n/t_N p50 | 1.777 | 1.299 | 1.304 | 1.598 | 1.573 |
| d_t/h p50 | 0.0643 | 0.0477 | 0.0483 | 0.0575 | 0.0574 |
| dik_olm p99 | 46.88 | 41.73 | 42.89 | 44.29 | 44.04 |
| OQ min | 0.2 | 0.2003 | 0.2 | 0.2001 | 0.2002 |
| <0.10 | 0 | 0 | 0 | 0 | 0 |
| <0.25 | 1189 | 980 | 1049 | 1182 | 1135 |
| no_max | 67.46 | 68.51 | 69.21 | 69.85 | 65.74 |
| skew | 3.728 | 3.728 | 3.728 | 3.728 | 3.728 |
| tet_min | 0.2421 | 0.2748 | 0.2854 | 0.2992 | 0.2992 |
| planar ust | 92308>5815 | 102415>5131 | 123099>5443 | 133957>5401 | 148027>5549 |
| sonuc | OK | OK | OK | OK | OK |

Benzer hücre bütçesinde karşılaştırma: tohumsuz `volumeSizeScale 0.65` (132287 hücre, +%29.8) arayüzde q P50
2.063, P90 3.463, P99 6.176 verir; varsayılan (127634 hücre) 1.557 /
2.666 / 4.583. Yani kazanç yalnız "daha çok hücre" değildir. Buna karşılık tohumsuz genel küçültme halka 2'den
sonra daha düzgündür (halka 2 → 3 ve ötesi 1.28–1.38; varsayılanda 1.45–1.80).

### 7.2 Bölgelere göre okuma (varsayılan)

- Düz / pürüzsüz duvar (`kap_duz`, 17 596 kap): q P50 2.498 → 1.503, P90 4.086 →
  2.06, P99 6.123 → 2.843; q > 3: 5649 → 121.
- Dar kanal (`kap_dar`, `D_core < 4 h_kap`, 3 669 kap): P50 2.054 → 1.55, P90 3.915 →
  2.53, P99 7.784 → 4.984. En dar yarıkta (`D_core < h_kap`) tohum konamaz; orada değişiklik yoktur.
- Özellik kenarları, kanat uçları (`kap_kenar`, 5 201 kap): P50 2.463 → 2.194, P90
  7.49 → 4.032, P99 12.16 → 6.134. Bu sınıfta medyan az iyileşir: yüzey
  dual çokgeni özellik kenarında sektörlere bölünür (BL hücresi yarım / çeyrek tabanlıdır), çekirdek hücresi ise bölünmez; oran yapısal
  olarak yüksektir **[?]** (bölüm 9).
- Yamalar: swirler_wall P50 2.636 → 1.6, chamber_wall
  2.239 → 1.452, plenum_wall 2.194 →
  1.489.
- Hizalanma: `d_n/t_N` P50 1.777 → 1.304; `d_t/h_kap` P50 0.0643 → 0.0483; kap normali –
  merkez doğrusu açısı P99 46.88° → 42.89°. Halka 1 hücre başına SC P50 7.383 → 3.669, halka 2
  8.491 → 3.228.

### 7.3 Kalite kapıları ve gerileyenler

| Ölçü | önce | sonra |
|---|---|---|
| ortogonal kalite en küçük / < 0.10 / < 0.25 hücre | 0.2 / 0 / 1189 | 0.2 / 0 / 1049 |
| en büyük non-orthogonality (sınır 70) | 67.46 | 69.21 |
| en büyük skewness (sınır 4) | 3.728 | 3.728 |
| tet biçim kalitesi en küçük | 0.2421 | 0.2854 |
| PLANAR: tolerans üstü yüz, aşamadan önce → sonra | 92308 → 5815 | 123099 → 5443 |
| `checkMesh` | Mesh OK | Mesh OK |
| `checkMesh -allGeometry -allTopology`: düşük kaliteli ayrışım-teti yüzü | 372 | 401 |
| … içbükey hücre (yüz düzlemleriyle) | 24140 | 23444 |
| … küçük hacim oranlı yüz (< 0.01) | 5 | 0 |

Gerileyenler (gizlenmeden): hücre sayısı +%25.2, süre +%26.0; `checkMesh -allGeometry` düşük kaliteli ayrışım-teti yüzü
372 → 401 (yalnız parçacık takibi için önemli); en büyük non-orthogonality 67.46 → 69.21 (sınır 70 içinde; new4'te
68.52 → 69.99, sınıra çok yakın); halka 2'den sonraki oranlar 1.56–1.62'den 1.45–1.80'e dağıldı (tabloda); kutuda en
büyük skewness 3.198 → 3.73 ve içbükey hücre 3518 → 3762; kabul geometrisi `kama_aralik`'ta ortogonal kalitesi
0.1 altındaki hücre 56 → 65. İyileşenler: tet biçim kalitesi en küçüğü 0.2421 → 0.2854, ortogonal kalitesi 0.25 altı
hücre 1189 → 1049, PLANAR sonrası tolerans üstü yüz 5815 → 5443, küçük hacim oranlı yüz 5 → 0, en
büyük kap q'su 18.29 → 10.09. PLANAR ve dual temizliği kazancı geri almıyor: rapor nihai ağdan (PLANAR, temizlik
ve iyileştirmeden sonra) ölçülür.

BL kalınlığı (`tools/bl_olcum.py`, bağımsız; mm):

| yama | yüz önce → sonra | d1 medyan önce → sonra | T (katman medyanları toplamı) | T duvar-normali izdüşümü |
|---|---|---|---|---|
| plenum_wall | 2697 → 2697 | 0.394591 → 0.394591 | 1.436219 → 1.436219 | 1.415540 → 1.415540 |
| chamber_wall | 2607 → 2607 | 0.468511 → 0.468511 | 1.705381 → 1.705381 | 1.700770 → 1.700770 |
| swirler_wall | 17492 → 17493 | 0.126984 → 0.127069 | 0.464411 → 0.464433 | 0.420750 → 0.420713 |

BL aşaması kaydı (`bl_kayit.json`) iki koşuda bayt bayt aynıdır: tohumlar BL'yi değiştirmez. swirler_wall'daki küçük fark nihai
kalite iyileştiricisinin katman noktalarını oynatmasından gelir (temelde de vardır: `baslangictan_sapma` 0.552 → 0.434).

### 7.4 Kesit resimleri (gerçek hücre – düzlem kesişim çokgenleri; aynı düzlem, aynı pencere, düz dolgu)

- `docs/kap_gecisi/duz_duvar_z0.png`: yanma odası ön duvarı (düz duvar).
- `docs/kap_gecisi/dar_kanal_z0.png`: swirler dar kanalları, karşılıklı BL.
- `docs/kap_gecisi/kanal_kose_z0.png`: 6 birim genişlikte kanal, köşeler.

Resimler `tools/poly_kesit.py` + `tools/kap_kesit_ciz.py` ile üretildi. Renkler bağımsız aracın kendi hücre tanımasıdır (üretim
etiketi değil); araç bazı bölgelerde üst BL katmanını çekirdek halkası olarak boyar (bölüm 3). Yargı resme göre değil yukarıdaki
sayılara göre verilmiştir. Resimde görülen: düz duvarda ve geniş kanalda son prizmanın ardından gelen ilk hücre sırası incelmiştir;
en dar yarıkta (x ≈ 0…3.5) kapaktan kapağa tek sıra hücre aynen durmaktadır.

## 8. Diğer vakalar ve kipler

| koşu | hücre | arayüz q P50 | halka 1→2 R P50 (P90) | 2→3 | 3→4 | 4→5 | 5→6 | 6→7 |
|---|---|---|---|---|---|---|---|---|
| kutu önce | 28242 | 2.176 | 3.10 (4.77) | 1.19 (1.54) | 1.18 (1.52) | 1.19 (1.51) | 1.17 (1.49) | 1.18 (1.49) |
| kutu varsayılan | 38044 | 1.508 | 1.95 (2.76) | 1.21 (1.58) | 1.20 (1.56) | 1.20 (1.55) | 1.20 (1.56) | 1.20 (1.58) |
| kutu capSizeScale 1 | 30882 | 1.509 | 2.28 (3.32) | 1.78 (2.48) | 1.18 (1.49) | 1.18 (1.49) | 1.18 (1.51) | 1.16 (1.47) |
| new4 önce | 123862 | 2.489 | 5.21 (11.08) | 1.57 (2.54) | 1.57 (2.54) | 1.63 (2.63) | 1.61 (2.63) | 1.45 (1.73) |
| new4 varsayılan | 148708 | 1.555 | 2.15 (3.80) | 1.68 (2.87) | 1.46 (2.29) | 1.76 (3.12) | 1.82 (3.28) | 1.61 (2.61) |

| ölçü | kutu önce | kutu varsayılan | kutu capSizeScale 1 | new4 önce | new4 varsayılan |
|---|---|---|---|---|---|
| hucre | 28242 | 38044 | 30882 | 123862 | 148708 |
| cekirdek | 11193 | 20995 | 13833 | 32566 | 57412 |
| sure_s | 2.7 | 4.9 | 3.4 | 32.2 | 38.3 |
| tohum | 0 | 4131 | 4131 | 0 | 15762 |
| q[kap] p50 | 2.176 | 1.508 | 1.509 | 2.489 | 1.555 |
| p90 | 3.082 | 2.076 | 2.074 | 4.828 | 2.637 |
| p95 | 3.361 | 2.254 | 2.254 | 6.058 | 3.337 |
| p99 | 3.971 | 2.502 | 2.5 | 9.275 | 4.546 |
| max | 5.98 | 3.242 | 3.237 | 34.55 | 25.21 |
| >3 | 678 | 4 | 4 | 8197 | 1606 |
| >5 | 7 | 0 | 0 | 2041 | 140 |
| n | 5683 | 5683 | 5683 | 22824 | 22824 |
| q[kap_duz] p50 | 2.297 | 1.578 | 1.573 | 2.495 | 1.506 |
| p90 | 3.138 | 2.131 | 2.12 | 4.177 | 2.064 |
| p95 | 3.421 | 2.282 | 2.282 | 4.768 | 2.337 |
| p99 | 4.021 | 2.525 | 2.542 | 6.088 | 2.977 |
| max | 5.98 | 3.242 | 3.237 | 14.87 | 5.085 |
| >3 | 678 | 4 | 4 | 5841 | 161 |
| >5 | 7 | 0 | 0 | 654 | 1 |
| n | 4911 | 4911 | 4911 | 17575 | 17575 |
| q[kap_kenar] p50 | 1.426 | 1.426 | 1.427 | 2.412 | 2.105 |
| p90 | 1.597 | 1.621 | 1.621 | 7.552 | 3.909 |
| p95 | 1.661 | 1.708 | 1.704 | 8.929 | 4.412 |
| p99 | 1.974 | 2.052 | 2.037 | 12.56 | 6.288 |
| max | 2.17 | 2.356 | 2.358 | 34.55 | 25.21 |
| >3 | 0 | 0 | 0 | 2356 | 1445 |
| >5 | 0 | 0 | 0 | 1387 | 139 |
| n | 772 | 772 | 772 | 5249 | 5249 |
| q[kap_dar] p50 | 1.965 | 2.107 | 2.095 | 2.019 | 1.574 |
| p90 | 2.687 | 2.396 | 2.397 | 3.986 | 2.479 |
| p95 | 2.978 | 2.497 | 2.499 | 4.691 | 3.005 |
| p99 | 3.335 | 2.712 | 2.752 | 6.924 | 4.693 |
| max | 3.517 | 3.242 | 3.237 | 14.47 | 11.75 |
| >3 | 18 | 3 | 3 | 1150 | 239 |
| >5 | 0 | 0 | 0 | 181 | 33 |
| n | 362 | 362 | 362 | 4737 | 4737 |
| h1>2 R p50 | 3.103 | 1.952 | 2.277 | 5.212 | 2.152 |
| p90 | 4.772 | 2.761 | 3.317 | 11.08 | 3.802 |
| h2>3 R p50 | 1.19 | 1.21 | 1.778 | 1.572 | 1.683 |
| SC h1 p50 | 4.177 | 2.746 | 3.307 | 7.504 | 3.705 |
| SC h2 p50 | 3.871 | 2.238 | 2.848 | 8.747 | 3.257 |
| d_n/t_N p50 | 1.639 | 1.317 | 1.316 | 1.779 | 1.302 |
| d_t/h p50 | 0.0497 | 0.0567 | 0.0569 | 0.0664 | 0.0481 |
| dik_olm p99 | 31.33 | 31.41 | 31.38 | 50.79 | 47.09 |
| OQ min | 0.2002 | 0.2035 | 0.2117 | 0.0982 | 0.2002 |
| <0.10 | 0 | 0 | 0 | 1 | 0 |
| <0.25 | 21 | 12 | 12 | 1697 | 1550 |
| no_max | 64.98 | 64.97 | 64.73 | 68.52 | 69.99 |
| skew | 3.198 | 3.73 | 3.43 | 3.706 | 3.843 |
| tet_min | 0.2781 | 0.3 | 0.285 | 0.2269 | 0.2593 |
| planar ust | 21535>43 | 30023>52 | 19817>27 | 100317>10247 | 132419>9228 |
| sonuc | OK | OK | OK | OK | OK |

- Kutu + silindir: hücre 28242 → 38044 (+%34.7); `capSizeScale 1` ile 30882. Boyut alanı düzgün olan bu
  vakada yerel düzeltme duvarların 3–8 `h_kap` çevresini (hacmin büyük bölümünü) inceltir; hücre artışı swirlerden büyüktür.
- new4 (4 katman, `transition 0.272`): hücre 123862 → 148708 (+%20.1); temelde ortogonal kalitesi 0.1 altında 1 hücre
  vardı (0.0982), varsayılanda 0 (0.2002).
- Kabul testleri (18 geometri; `tools/kabul_testi.py --hepsi --checkmesh`): `first` 339 geçti / 0 zorunlu kaldı / 2 zorunlu olmayan
  kaldı; `mevcut` 339 / 0 / 2; `ar` 285 / 0 / 2. Referans ikili (`polyMesher_ref`) ile aynı sayılar ve aynı iki zorunlu olmayan test
  (`kama_aralik`, `keskin_kama`: ortogonal kalite < 0.1 hücreleri; `kama_aralik`'ta `first` / `mevcut` varyantında 0.1 altı hücre 56 → 65, en küçük 0.0207 → 0.0162: biraz kötüleşti; `keskin_kama` ve `ar` varyantları referansla aynı). Bütün vakalarda `checkMesh` "Mesh OK".
- Periyodik (`run/sec.cfg`): BL-first periyodik yamaları desteklemediği için legacy yönteme düşer; tohum yok; çıktı
  `polyMesher_ref` ile bayt bayt aynı. `layerMethod legacy` ve katmansız koşularda `[CAPTRANS]` satırı yok, davranış değişmedi.
- Diğer kipler (hepsi geçerli ağ):

| koşu | hücre | arayüz q P50 | halka 1→2 R P50 (P90) | 2→3 | 3→4 | 4→5 | 5→6 | 6→7 |
|---|---|---|---|---|---|---|---|---|
| maxCellSize 4 | 200678 | 1.542 | 2.04 (3.60) | 1.94 (3.67) | 1.38 (2.10) | 1.23 (1.93) | 1.21 (1.66) | 1.20 (1.58) |
| boi (2.0) | 178927 | 1.538 | 2.10 (3.58) | 1.46 (2.58) | 1.32 (2.06) | 1.30 (2.36) | 1.28 (1.98) | 1.23 (1.69) |
| sizeGrowth graph + sizeSources cap | 124902 | 1.554 | 2.19 (3.89) | 1.72 (2.80) | 1.48 (2.39) | 1.85 (3.42) | 1.83 (3.22) | 1.62 (2.69) |
| sizeSources cap + capStart | 135676 | 1.557 | 2.04 (3.41) | 1.49 (2.47) | 1.41 (2.16) | 1.67 (2.91) | 1.87 (3.29) | 1.62 (2.70) |
| firstHeight 0.03 N 5, capSeed off | 150541 | 10.014 | 4.89 (9.35) | 1.53 (2.44) | 1.56 (2.50) |
| firstHeight 0.03 N 5, varsayılan | 187809 | 4.478 | 2.51 (4.37) | 1.65 (2.76) | 1.37 (2.12) | 1.63 (2.86) | 1.85 (3.41) | 1.61 (2.59) |
| delaunay, capSeed on | 125622 | 1.575 | 2.54 (5.33) | 1.64 (3.13) | 1.31 (1.93) | 1.58 (2.60) | 1.73 (2.85) | 1.55 (2.42) |

| ölçü | maxCellSize 4 | boi (2.0) | sizeGrowth graph + sizeSources cap | sizeSources cap + capStart | firstHeight 0.03 N 5, capSeed off | firstHeight 0.03 N 5, varsayılan | delaunay, capSeed on |
|---|---|---|---|---|---|---|---|
| hucre | 200678 | 178927 | 124902 | 135676 | 150541 | 187809 | 125622 |
| cekirdek | 122993 | 94555 | 56511 | 67285 | 36606 | 73854 | 57231 |
| sure_s | 52.7 | 44.4 | 30.6 | 33.8 | 91.2 | 115.4 | 51 |
| tohum | 18781 | 20702 | 16138 | 16138 | 0 | 18777 | 14824 |
| q[kap] p50 | 1.542 | 1.538 | 1.554 | 1.557 | 10.01 | 4.478 | 1.575 |
| p90 | 2.555 | 2.475 | 2.705 | 2.574 | 27.75 | 10.75 | 2.703 |
| p95 | 3.282 | 3.211 | 3.455 | 3.18 | 42.66 | 19.41 | 3.382 |
| p99 | 4.403 | 4.424 | 4.66 | 4.387 | 97.16 | 43.76 | 4.535 |
| max | 10.96 | 9.736 | 10.82 | 11.26 | 169.9 | 328.4 | 13.95 |
| >3 | 1709 | 1706 | 1776 | 1393 | 22629 | 14328 | 1730 |
| >5 | 104 | 104 | 148 | 112 | 20204 | 10211 | 138 |
| n | 25895 | 28124 | 22797 | 22797 | 22787 | 22791 | 22797 |
| q[kap_duz] p50 | 1.5 | 1.503 | 1.502 | 1.507 | 9.616 | 3.177 | 1.527 |
| p90 | 1.988 | 2.007 | 2.068 | 2.048 | 25.54 | 9.57 | 2.146 |
| p95 | 2.262 | 2.257 | 2.328 | 2.309 | 41.09 | 16.62 | 2.384 |
| p99 | 2.767 | 2.751 | 2.86 | 2.82 | 101.8 | 40.96 | 2.952 |
| max | 4.879 | 6.137 | 6.541 | 5.928 | 169.9 | 75.13 | 13.95 |
| >3 | 108 | 122 | 122 | 117 | 17458 | 9224 | 153 |
| >5 | 0 | 5 | 4 | 4 | 15349 | 6007 | 11 |
| n | 20472 | 22539 | 17596 | 17596 | 17581 | 17577 | 17596 |
| h1>2 R p50 | 2.038 | 2.096 | 2.194 | 2.045 | 4.891 | 2.506 | 2.541 |
| p90 | 3.596 | 3.578 | 3.891 | 3.408 | 9.351 | 4.371 | 5.328 |
| h2>3 R p50 | 1.944 | 1.46 | 1.719 | 1.493 | 1.527 | 1.648 | 1.645 |
| SC h1 p50 | 3.426 | 3.44 | 3.737 | 3.477 | 11.83 | 5.615 | 4.387 |
| SC h2 p50 | 3.332 | 3.013 | 3.261 | 2.903 | 7.789 | 3.515 | 3.971 |
| d_n/t_N p50 | 1.299 | 1.296 | 1.303 | 1.304 | 5.256 | 2.736 | 1.311 |
| d_t/h p50 | 0.0477 | 0.0458 | 0.0483 | 0.0491 | 0.0466 | 0.041 | 0.0474 |
| dik_olm p99 | 41.39 | 41.71 | 42.72 | 43.52 | 42.76 | 52.57 | 41.81 |
| OQ min | 0.2003 | 0.2001 | 0.2003 | 0.2003 | 0.0057 | 0.0297 | 0.2002 |
| <0.10 | 0 | 0 | 0 | 0 | 230 | 246 | 0 |
| <0.25 | 1145 | 1108 | 1028 | 1139 | 2874 | 3157 | 1146 |
| no_max | 69.22 | 68.17 | 69.04 | 68.01 | 69.96 | 69.71 | 68.86 |
| skew | 3.662 | 3.72 | 3.738 | 3.728 | 4.013 | 3.789 | 3.806 |
| tet_min | 0.2969 | 0.2767 | 0.2854 | 0.2591 | 0.3 | 0.2206 | 0.0236 |
| planar ust | 241950>5542 | 178610>5624 | 118966>5225 | 140884>5988 | 88208>3899 | 168511>6667 | 116076>6018 |
| sonuc | OK | OK | OK | OK | mesh valid, some cells exceed the quality limits | OK | OK |

  İnce BL sınırı: `firstHeight 0.03`, 5 katman (`t_N ≈ 0.07 h_kap`) zorlama vakasında hedefe ulaşılmaz: q P50 10.01 →
  4.478, P99 97.16 → 43.76 (`δ` alt en-boy sınırında: `alt_en_boy` 18759 düğüm). Tohumsuz koşu
  kalite sınırlarını aşan hücre bırakıyor (skewness 4.013); varsayılanda sınırlar sağlanıyor, ancak ortogonal kalitesi 0.1
  altındaki hücre 230 → 246 (en küçük 0.0057 → 0.0297), hücre 150541 → 187809. İnce
  son katmanlı BL'de hacim oranını ancak daha çok katman ya da daha küçük yüzey boyutu düşürür; tohum BL'yi kalınlaştırmaz ve katman
  düşürmez.
  Gmsh Delaunay + `capSeed on`: geri alma mekanizması 1314 düğümün tohumunu çıkardı;
  ağ geçerli, ama varsayılan olarak önerilmez.

## 9. Sınırlar ve açık noktalar

1. **Özellik kenarları / kanat uçları** (`kap_kenar`): medyan q 2.194 kaldı. Çözüm adayı: çekirdek hücresini özellik
   kenarında BL sektörleriyle aynı biçimde bölmek ya da kenar düğümlerinde sektör başına tohum; yapılmadı **[?]**.
2. **En dar aralıklar** (`D_core < h_kap`): tohum yok; kapaktan kapağa tek hücre. Çözüm: yüzey boyutunu aralığa göre küçültmek
   (yüzey ağı bu çalışmanın dışında) ya da katmanları kontrollü sonlandırıp geçiş hücresi kurmak; yapılmadı.
3. **Halka 1 → 2 oranı ≈ 2**: sınırdaki yarım hücrenin sonucudur (türetim 2.7); bu yöntemle 2'nin belirgin altına inmez. Yarım hücreyi
   değiştiren bir dual topoloji işlemi (ör. ilk iki düğüm katmanının birleştirilmesi) denenmedi **[?]**.
4. **Bedel**: hücre +%25.2 (swirler), +%34.7 (kutu), +%20.1 (new4); süre +%26.0 (swirler). `capSizeScale 1` hücre
   artışını +%12.3'e indirir ama sıçramayı halka 2 → 3'e (3.41) taşır.
5. **Nihai kalite kapısı için otomatik geri dönüş yok**: tohumlu ağ nihai sınırları geçemezse kullanıcı `capSeed off` yazmalıdır.
   Ölçülen 3 ana vaka + 18 kabul geometrisinde gerekmedi.
6. **`tetAlgorithm delaunay`**: varsayılan kapalı. **Çok hacimli modeller**: atlanır. **Periyodik + BL-first**: zaten desteklenmiyor.
7. **Zarf alanının kaynakları** varsayılanda BL öncesi duvardadır (`sizeSources wall`); `sizeSources cap` ile birlikte ölçüldü ve
   sorunsuzdur ama varsayılan yapılmadı **[?]**.
8. **Eşikler**: hizalanma göstergeleri için kabul eşiği tanımlanmadı; `q*`, en-boy sınırları, 0.7 ve 3–8 erişimi proje
   parametreleridir, duyarlılıkları bölüm 6'dadır. Referans mesherin etkin üst sınırı, yerel tet yüksekliği tahmini, düğümsel
   ortalama ağırlıkları, boyut yayılımı dalı bilinmiyor ve varsayımla doldurulmadı. Ürün sahibinin yeni resimlerinde işaretlenen
   hücrelerin gerçek oranları ölçülmedi (dosya yok).
9. **`yan` (yan temas) rapor dalı** gerçek bir ağla sınanmadı (hiç oluşmadı).

## 10. Arayüz (GUI) için cfg anahtarları ve günlük satırları

cfg (hepsi isteğe bağlı; varsayılanlar parantez içinde):

| Anahtar | Değer | Açıklama |
|---|---|---|
| `capSeed` | `on` \| `off` (BL-first + HXT ile `on`) | kap geçişi düzeltmesi; `off`: önceki sürümle bayt eşit ağ |
| `capSeedRatio` | sayı (1.5) | `q*`; `δ = 2 q* t_N` |
| `capSeedMinAspect`, `capSeedMaxAspect` | sayı (0.5, 1) | `δ / h_kap` alt ve üst sınırı |
| `capSeedLayers`, `capSeedGrowth` | 1…3 (1), sayı (1.3) | tohum katmanı sayısı ve aralık büyümesi |
| `capSeedGapCells` | sayı ≥ 2 (3) | aralık kuralı |
| `capSeedMid`, `capSeedMidSpacing` | `on`\|`off` (on), sayı (0.8) | dar aralıkta orta tohum |
| `capSeedClearance`, `capSeedSpacing` | sayı (0.75, 0.5) | sınıra / tohuma uzaklık kuralları |
| `capSeedMinTet`, `capSeedRounds` | sayı (0.1), tam sayı (2) | aday denetimi: kötü tet eşiği ve tur sayısı |
| `capSizeScale`, `capSizeReach a b` | 0.3…1 (0.7), iki sayı (3 8) | tohumların arkasında yerel hacim hedefi çarpanı ve erişimi |
| `capRecord` | dosya \| `off` (`<çıktı>/kap_arayuz.csv`) | kap kaydı |
| `capNarrowGap` | sayı (4) | `kap_dar` rapor sınıfı eşiği (yalnız rapor) |

Günlük satırları (hepsi `[CAPTRANS]` ile başlar; mevcut satır biçimleri değişmedi):

- `tohum plan q*=… en_boy=[…] katman=… buyume=… aralik_hucresi=… aciklik=… tohum_araligi=…`
- `tohum dugum=N yerlesti=… uygun_degil=… kalinlik_yok=… aralik=… sinir_yakin=… tohum_yakin=… yuz_yakin=… | toplam_tohum=… | sinir: hedef=… alt_en_boy=… ust_en_boy=… aralikla_kisalan=… aralik_ortasi=…`
- `tohum delta/h_kap p10=… p50=… p90=… | delta/t_N …`
- `boyut capSizeScale=… capSizeReach=… …`
- `tohum aday_denetimi tet=… tohum_dugumu=a/b sifir_hacim=… sinir_yuzu=… kisit_ucgeni=… eksik_kisit=… cok_paylasilan=… hacim_farki=… tohumlu_kotu_tet=…`
- `tohum geri_alma tur=k neden=kotu_tet tet=… cikarilan_tohum=… kalan=…`, `tohum GERI ALINDI neden=<neden>`
- `tohum sonuc uygulanan=… kotu_tet_nedeniyle_cikarilan_dugum=… geri_alindi=evet|hayir neden=…`, `tohum kapali (…)`
- `tet_duzeyi kap_ucgeni=… tepe_sinirda=… | H/h_kap … | tau_h=t_N/H … | q_tet=… p50=… p90=… p95=… p99=… max=…`
- `sayim sutun=… kap=… yan_temas=… kapsiz_sutun=… etiket_uyusmazligi=… pozitif_olmayan_hacim=…`
- `olcu=q kapsam=<kapsam> n=… gecersiz=… p10=… p50=… p90=… p95=… p99=… max=… ort=… ust_1.5=… ust_2=… ust_3=… ust_5=… ust_10=…`
  (kapsamlar: `kap`, `yan`, `kap_duz`, `kap_kenar`, `kap_dar`, `kap_genis`, `kap_sikismis`, `kap_eksik_katman`, `kap_yama:<ad>`,
  `kap_tohumlu`, `kap_tohumsuz`), `olcu=R kapsam=…`, `olcu=hizalanma kapsam=…`
- `halka=k cekirdek_hucre=… V_p50=… | halka_ici R p50=… p90=… | sonraki_halkaya n=… R p50=… p90=… p99=… max=… q(dis/ic) p50=… ust_3=… ust_5=… ust_10=…`
  (k = 1…6), `halka=1 sonraki_halkaya bolge: dar … | genis …`, `SC_hucre halka=k n=… p50=… p90=… p99=… max=…`
- `kayit <dosya> (… satir; …)`

Kayıt (`polyMesher_kayit.json`): `ayarlar.capSeed…`, `ayarlar.capSizeScale`, `ayarlar.capSizeReach`; `kap_gecisi.tohum`
(`etkin`, `tohum`, `tet_dugumu_olan`, `kotu_tet_nedeniyle_cikarilan_dugum`, `geri_alindi`, `neden`), `kap_gecisi.tet_duzeyi`,
`kap_gecisi.olcum` (`kapsamlar`, `halkalar`, `SC_halka`, `kayit`).

## 11. Doğrulama özeti

- Birim testleri: `tests/cpp/captrans_tests.cpp` 109 denetim (ideal prizma / tet; düzgün tet; 0.272166 ve `transition` ≠ `tau_h`; katman
  serisi ve r = 1; sıkışma; kesik piramit ve silindirik BL'de gerçek hacim / alan; geçerlilik ve yön; prizmatik dizilişte tet ↔ poly
  (3/2); tohum yüksekliği dalları; dar kanalda karşılıklı BL (D = 6 h, 2.1 h, 1.2 h, 0.9 h) ve sonlanmış şerit; mm ↔ m; içbükey köşe;
  determinizm; anahtarlar; yerel boyut çarpanı). Diğer C++ testleri değişmeden geçiyor.
- `pytest tests`: 314 geçti, 1 atlandı. Varsayılanın değiştirdiği iki sabit beklenen hücre sayısı güncellendi
  (`tests/test_revisions.py`: kutu 28 242 → 38044, new4 123 862 → 148708). `bench/test_periodic.py`: ALL PASSED.
- Bayt eşitliği: `capSeed off` ile kutu, swirler (new3ar) ve sektör çıktıları (`constant/polyMesh`, `.msh`, `bl_kayit.json`,
  `duzlem_parcalar.json`) `./polyMesher_ref` ile bayt bayt aynı; sektör varsayılanda da aynı. Fark: `polyMesher_kayit.json` (süreler ve
  yeni alanlar) ve yeni `kap_arayuz.csv`.
- Determinizm: OpenMP derlemesi 1 / 2 / 4 iş parçacığıyla new3ar ve kutu çıktıları (ağ dosyaları ve `kap_arayuz.csv`) seri derlemeyle
  bayt bayt aynı; aynı koşunun üç tekrarı aynı (`tetThreads 1`).
- Tablolar `tools/kap_ozet.py` ile günlüklerden üretildi; hiçbir sayı elle hesaplanmadı.
