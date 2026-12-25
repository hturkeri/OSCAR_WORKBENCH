# Keskin içbükey kenarda basamaklı katman düşürme ve periyodik biten sütun düzeltmesi (v35)

Kaynak: `pm_bl.hpp` (`bl::Generator::rampAndFit`, `syncPositions`, `Params::constDrop`), çağrı `polyMesher.cpp` BL aşaması.
Araştırma maddesi 1.1 (kademeli katman düşürme). Sayılar 4 çekirdekli paylaşımlı makinede ölçüldü.

## 1. `layerConstant` altında basamak (yalnız keskin içbükey kenar çevresinde)

**Tanı.** `layerConstant on` (ilk yükseklik verilen cfg'lerde varsayılan) hiçbir sütunu sonlandırmaz. 10° kama ucunda
(`run/accept/keskin_kama`) iki duvarın arasındaki açıklık uca doğru sıfıra iner: 563 sütunun 223'ünde `N x h1` sığmaz ve
3 katman `h1`'in altına eşit sıkıştırılır, uç kenarındaki 9 sütun (yönü duvar yüzüne 75°'den fazla yatık, `sharp-edge`)
açıortay boyunca kurulur. Bu yelpaze hücrelerinde katmanlar arası yüzler 80–83° çıkar; nokta taşıyan onarım çözemez
(`yerel_onarim_sutun.md`). Aynı vaka `layerConstant off` ile (eski sonlandırma kuralı) bütün sınırları tutuyordu: sorun
katman sayısını korumakta, yön seçiminde değil.

**Kural.** `layerConstant` açıkken:

1. Keskin kenar sütunu (`q < cos(layerTerminateAngle)`, `q > 0`) `layerConstant off`'taki gibi biter.
2. Basamak bölgesi: böyle bir sütuna, `N x h1` sığmayan sütunlar üzerinden (duvar üçgeni kenarlarıyla) bağlı olan sütunlar.
   Bölgedeki sütun `h1`'i korur, `n = floor(izin verilen kalınlık / h1)` katman kurar (`n < N`; hiç sığmıyorsa sütun biter).
3. Bölgeye komşu sütunlar arasında katman farkı en çok 1'dir (fazlası varsa yüksek olanın üst katmanları düşürülür;
   `keskin_kama`'da kalınlık rampası bunu zaten sağlıyor, kural devreye girmedi).
4. Eksik katmanlar BLJOIN'in var olan geçiş hücreleriyle kapanır (`gecis=` sayısı; yeni hücre türü yok).

Keskin kenar sütunu olmayan yerde hiçbir şey değişmez: `N x h1` sığmayan dar aralıkta (`aralik_1x`, `aralik_2x`,
`kama_aralik`) `N` katman eskisi gibi `h1`'in altına sıkıştırılır. Çoklu normal / yelpaze sütunu (madde 1.2) eklenmedi:
bu vaka içbükeydir ve katman düşürmeyle çözülür.

Günlük: `layerConstant stair: 223 columns around a sharp concave edge, where N x h_1 does not fit, keep h_1 and drop upper
layers (102 of them have no layer left)`.

**Ölçüm** (`keskin_kama`, 4 iş parçacığı; "önce" = `base`):

| çekirdek | hücre | sınır dışı hücre | 70° üstü yüz | non-ortho en büyük | OQ < 0,10 | katmansız duvar yüzü | toplam süre |
|---|---|---|---|---|---|---|---|
| mimesh | 2588 → 2139 | 49 → 0 | 32 → 0 | 83,39° → 64,99° | 62 → 2 | 0 → 91 / 572 | 12,9 s → 0,8 s |
| gmsh | 2652 → 2171 | 60 → 0 | 40 → 0 | 83,26° → 65,06° | 66 → 10 | 0 → 100 / 588 | 24,6 s → 1,4 s |

Bedel: uçta açıklığın iki `h1` + emniyet payından dar olduğu şeritte (572 duvar yüzünün 91'i) katman yoktur, 121 yüzde
katman sayısı 3'ten azdır.

**Kapatma.** `PM_BL_CONST_DROP=0`: v34 kuralı (`keskin_kama`'da `base` ile bayt bayt aynı ağ). cfg ile: `layerConstant off`
bütün yüzeyde eski sonlandırma kurallarına döner.

## 2. Periyodik çiftte biten sütun: `BL fail` (geçersiz prizma) kök nedeni

**Tanı** (`aerojet_kaba_bl`, 2. geçiş, `PM_BL_PRISM_DIAG=1`). Birleşim inceltmesi (squeezeEnd) 73 sütunu bitirdikten sonra
her turda aynı 4–5 prizma geçersiz çıkıyor, sütunlarını %60 inceltmek hiçbir şeyi değiştirmiyordu (ölçü: `worst = -0,4018`,
tur 5–8'de aynı). Geçersiz prizmaların hepsinde periyodik yüzeydeki bitmiş (n = 0) bir sütun var. `syncPositions`
periyodik çiftin düzey konumlarını `0,5 (A + M⁻¹ B)` ile ortalar; bitmiş sütunda bu, düzey 1..N'yi düzey 0'dan yuvarlama
hatası kadar (≈1e-14) ayırıyordu. `prismOk` sütun kenarını yalnız uzunluğu tam 0 ise çökmüş sayar: sıfırdan farklı,
rastgele yönlü kenar "ters köşe" verdi. İnceltme komşuları etkiler, bitmiş sütunu değil; 4. vuruşta komşular da bitince
hata bir halka dışarı taşındı ve 12 tur doldu.

**Düzeltme.** `syncPositions`: iki sütunun da son katmanının üstündeki düzey, altındaki düzeyin tam kopyasıdır
(ortalanmaz). Sonuç: 5. tur 0 geçersiz prizma, `[STAGE] BL end`.

**Kapatma.** `PM_BL_PER_ENDSYNC=0` (v34 ortalaması).

**Ölçüm** (`aerojet_kaba_bl`, mimesh, 4 iş parçacığı). Önce: 2. geçişte `[STAGE] BL fail` (12 turdan sonra 5 geçersiz
prizma), ağ yok. Sonra: iki geçiş de kurulur; 1. geçiş yerel onarımdan sonra 1 geçersiz yüz + 53 sınır dışı hücre, birleşim
inceltme geçişi 2 geçersiz yüz + 44 hücre (daha iyi değil, 1. geçiş geri yüklenir): `RESULT: MESH INVALID`, 147 472 hücre.
Kalan geçersiz yüz BL aşamasının değil sonraki aşamaların konusu: 1. geçişte periyodik düzleme eğik oturan birleşim
sütununun (q = 0,33) 3. katman hücresi ile çekirdek hücresi arasında; `layerTerminateAngle 70` ile o sütunlar biter ve
kalan geçersiz yüzler çekirdek–çekirdek olur (yine geçersiz), `layerTerminateAngle 65` ile ağ geçerli çıktı (31 sınır dışı
hücre). Sonuç geçişten geçişe oynak; varsayılan değiştirilmedi.

## Tanı anahtarları

| ortam değişkeni | etkisi |
|---|---|
| `PM_BL_PRISM_DIAG=1` | her geçerlilik turunda geçersiz prizmaların sütunları (n, kalınlık, neden, konum) ve katman başına `prismOk` ölçüsü (stderr, `[BLPRISM]`) |
| `PM_BL_CONST_DROP_DIAG=1` | komşu katman farkı kuralı sütun düşürdüyse sayısı (stderr, `[BLDROP]`) |

## Dar aralıkta ilk katman küçültme (yapılmadı; gereken)

Bugün keskin kenarsız dar aralıkta `layerConstant` `N` katmanı eşit sıkıştırır (`h1`'in altına). Fluent benzeri davranış
(önce büyüme oranı, sonra `h1`'i aralığa oranla küçültme, en son katman düşürme) için gerekenler: (a) `constFit`'e sütun
başına `h1` alt sınırı (ör. `layerGapFactor`: `h1 >= f x açıklık / N`) ve altında basamak; (b) basamak bölgesinin
tetikleyicisini keskin kenar yerine bu alt sınırla genellemek; (c) karşılıklı iki duvarın aynı `n`'yi seçmesi için
`oppNodeList` üzerinden eşleme (bugün iki taraf ayrı ayrı uydurulup `R_GapVerify` ile düzeltiliyor); (d) ölçüt olarak
`aralik_1x/2x`, `kama_aralik` (bugün üçü de sınırları tutuyor, kazanç y+ tutarlılığı olur, kalite değil).
