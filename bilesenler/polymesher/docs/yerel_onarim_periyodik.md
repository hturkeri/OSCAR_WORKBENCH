# AUTO-BL yerel onarım: periyodik hücre kuralının tuttuğu geçersiz yüzler (v36, aşama 2b)

Kaynak: `polyMesher.cpp` `autoBlLocalRepair` (aşama 2b), `pm_localrepair.hpp` (`plr::heldTouch`, `plr::releaseHeld`),
`tools/lr_harness.cpp` (`perfree` bağımsız değişkeni), birim testi `tests/cpp/localrepair_tests.cpp` ("held: ...").
Sayılar 4 çekirdekli paylaşımlı makinede, `PM_LR_DUMP` dökümlerinden ve tam koşulardan (`base` = `/tmp/pm/pm_d5`).

## Tanı: yerel onarımın bıraktığı tek tük geçersiz yüz nerede

Üç koşunun yerel onarım girdisi `PM_LR_DUMP` ile alındı; arama `lr_harness` ile yinelendi ve kalan geçersiz yüzlerin
iki hücresi, bu hücrelerin bütün noktaları, noktaların sabitlik işareti ve kısıt durumu yazdırıldı.

| vaka | geçiş | kalan geçersiz yüz | yer | iki hücre | hücre noktalarının durumu |
|---|---|---|---|---|---|
| `aerojet_kaba_bl` (kapı), mimesh | 1 | 1 | (74,07; 52,10; -21,39) | 15 yüzlü hücre (periyodik yamada yüzü var, piramit -0,131) + 7 yüzlü küçük hücre (hacim oranı 11) | 35 noktanın 35'i sabit (işaret 1) |
| aynı | 2 (birleşim inceltme) | 2 | (-0,09; 60,23; 24,91) ve (-4,57; 51,57; -4,28) | birincisi: 12 yüzlü periyodik hücre + 6 yüzlü küçük hücre; ikincisi: iki 3. katman hücresi | birincisi: hepsi sabit; ikincisi: hepsi serbest (aşağıda) |
| `aerojet_bl` + `MIMESH_TET_REZERV=1` | 1 | 1 | (93,35; 48,75; 20,17) | 15 yüzlü hücre (periyodik yamada yüzü var, piramit -0,070) + 6 yüzlü küçük hücre (hacim oranı 100) | hepsi sabit |

Dört geçersiz yüzün üçü aynı kalıp: periyodik düzleme (22,5°) oturan büyük bir hücre ile ona yapışık küçük bir hücre
arasındaki yüz, büyük hücrenin merkezinden bakınca hafifçe ters (piramit -0,006 ... -0,13). Yüzün ve iki hücrenin
**hiçbir noktası hareketli değil**: `autoBlLocalRepair` "periyodik yüzü olan hücrenin bütün noktaları sabittir" kuralını
uyguluyor; küçük hücre yalnız böyle noktalardan oluşuyor. Bu yüzden 28 (ya da 60) geçiş boyunca hiçbir hamle
denenemiyor: nokta hamlesi, sütun kaydırma, kabul kuralı ya da yer değiştirme sınırı devreye bile girmiyor.

Sorunun türü: **kısıt** (çağıranın sabitlik işareti). Kabul kuralı ("yeni kötü tet", geri alma) ya da topoloji değil.
Kanıt: aynı dökümde yalnız bu işaret kaldırılınca (periyodik hücrelerin **iç** noktaları serbest; yamadaki noktalar
sabit) aynı arama yüzü düzeltiyor:

| döküm | kalan yüzlerde ikinci arama (iç noktalar serbest) |
|---|---|
| `aerojet_kaba_bl` 1. geçiş | geçersiz 1 → 0, sınır dışı yüz 36 → 15 (234 hücrelik bölge, 456 nokta, 28 geçiş) |
| `aerojet_kaba_bl` 2. geçiş | geçersiz 2 → 1, sınır dışı yüz 27 → 15 |
| `aerojet_bl` + rezervasyon | geçersiz 1 → 0, sınır dışı yüz 0 → 0 (16 hücrelik bölge, 70 nokta, 4 geçiş) |

Kuralın kendisi gereğinden geniş: iki periyodik yamanın nokta nokta eşleşmesi için yalnız **yamanın üstündeki**
noktaların yerinde kalması gerekir; hücrenin iç noktaları eşleşmeye girmez.

Bu kalıba uymayan tek yüz (2. geçiş, (-4,57; 51,57; -4,28)) topolojik: alt ve üst yüzü 13 köşeli olan 3. katman
hücresi (alan 1,04, hacim 0,0030: kalınlık / genişlik ≈ 0,003) buruşmuş, altı yüzünün piramidi 0,014'ün altında (biri -0,018);
noktaları serbest ama dördü yer değiştirme sınırının dışında, üçü katman sırası sınırında. Nokta taşıma bunu çözmüyor (katman düşürme
gerekir). Bu geçiş artık sonucu belirlemiyor: 1. geçiş geçerli olduğu için puanı (22) 2. geçişinkinden (1024) iyi.

## Ne eklendi: aşama 2b

İlk aramadan (ve varsa "kötü ayrışım teti" yinelemesinden) sonra, **yalnız** ağ hâlâ başarısızsa (geçersiz yüz, sınır
dışı hücre ya da ilk arama geri alındıysa) ve hâlâ başarısız olan bir yüzün hücrelerinden birinde bu kuralla tutulan
bir iç nokta varsa (`plr::heldTouch`):

1. Periyodik hücrelerin iç noktaları serbest bırakılır (`plr::releaseHeld`). Periyodik yamaların ve bütün öteki
   sınırların noktaları eskisi gibi kalır (sabit ya da düzlemde kayan). Katman sırası kısıtları ve yer değiştirme
   sınırları aynen geçerlidir.
2. İlk arama tutulduysa, kalan başarısız yüzler (tam denetimin `badFace` listesi) bugünkü durumdan bir kez daha
   aranır; ilk arama geri alındıysa ilk arama kendi başlangıcından bu işaretlerle yinelenir.
3. Sonuç her adım gibi `plr::keepRepair` ile (tam denetim, önce / sonra) tutulur ya da geri alınır.

İlk aramadan sonra ağ sınırların içindeyse ya da başarısız yüzlerin hücrelerinde tutulan nokta yoksa hiçbir şey
değişmez (aynı ağ, bayt bayt). Yeni hamle türü, yüz bölme ya da kabul kuralı gevşetmesi eklenmedi: ölçüm bunlara gerek
göstermedi.

Günlük: `[AUTO-BL] local repair, periodic-cell stage: 37 failing faces left by the first stage, ... -> 33549 interior
points of such cells released, region of 234 cells, 456 points moved; invalid faces 1 -> 0, cells beyond the limits
53 -> 22, ...: kept`.

## Kapatma ve tanı

| ortam değişkeni | etkisi |
|---|---|
| `PM_LR_NOPERFREE=1` | aşama 2b kapalı: önceki davranış (`aerojet_kaba_bl`'de `base` ile aynı sonuç, ölçüm aşağıda) |
| `PM_LR_DUMP=<dosya>` | (önceden vardı) her `plr::repair` çağrısının girdisi; aşama 2b'nin araması da ayrı bir döküm yazar |

`lr_harness <döküm> 100 25 0 0 0 0.5 0 1`: son bağımsız değişken `perfree = 1`; ilk aramadan sonra dökümdeki iç sabit
noktaları (dökümde bunlar tam olarak periyodik hücre kuralının tuttuğu noktalardır) serbest bırakıp kalan yüzleri bir
kez daha arar ve ikinci satırı yazar (yukarıdaki tablo bu çıktıdan).

## Ölçüm (tam koşu, 4 iş parçacığı)

"Önce" = `base`; "sonra" = bu sürüm. Süre ve bellek `/usr/bin/time -v` çıktısından (duvar süresi gürültülüdür).

| vaka | sürüm | sonuç | geçersiz yüz | sınır dışı hücre | non-ortho en büyük | OQ en küçük | OQ < 0,10 | geçiş | toplam süre | tepe bellek |
|---|---|---|---|---|---|---|---|---|---|---|
| `aerojet_kaba_bl` (147 472 hücre) | önce | `MESH INVALID` | 1 | 53 | 91,77° | -0,131 | 55 | 2 (1. geri yüklendi) | 188,1 s | 473 MB |
| | sonra | geçerli, sınır dışı hücre var | 0 | 22 | 88,94° | 0,00001 | 50 | 2 (1. geri yüklendi) | 192,2 s | 474 MB |
| | sonra, `PM_LR_NOPERFREE=1` | `MESH INVALID` (polyMesh `base` ile bayt bayt aynı) | 1 | 53 | 91,77° | -0,131 | 55 | 2 | 171,0 s | 471 MB |
| `aerojet_bl` + `MIMESH_TET_REZERV=1` (1 742 647 hücre) | önce | `MESH INVALID` | 1 | 2 | 92,03° | -0,070 | 57 | 2 (1. geri yüklendi) | 310,9 s | 4 840 MB |
| | sonra | geçerli, bütün sınırlar içinde | 0 | 0 | 69,93° | 0,021 | 52 | 1 (yeniden kurulum yok) | 164,1 s | 3 662 MB |
| `aerojet_bl`, varsayılan (1 738 191 hücre) | önce / sonra | geçerli, bütün sınırlar içinde; polyMesh bayt bayt aynı (aşama 2b tetiklenmedi) | 0 | 0 | 67,71° | 0,099 | 6 | 1 | 167,5 s / 158,5 s | 3 650 MB / 3 653 MB |
| kanat-gövde (2 865 723 hücre, periyodik yama yok) | önce / sonra | geçerli, bütün sınırlar içinde; polyMesh bayt bayt aynı | 0 | 0 | 69,91° | — | — | 1 | 201,6 s / 295,8 s (ikincisi yüklü makinede) | 4 315 MB / 4 333 MB |

Aşama 2b'nin kendi satırları:

- `aerojet_kaba_bl`, 1. geçiş: 37 başarısız yüz, 33 549 iç nokta serbest, 234 hücrelik bölge, 456 nokta; geçersiz yüz
  1 → 0, sınır dışı hücre 53 → 22, en büyük açı 91,77° → 88,94°, kötü ayrışım teti 2219 → 2258: tutuldu.
- `aerojet_kaba_bl`, 2. geçiş: 29 yüz; geçersiz 2 → 1, sınır dışı hücre 44 → 24: tutuldu (puan 1024; 1. geçiş 22 ile seçildi).
- `aerojet_bl` + rezervasyon: 1 yüz, 150 810 iç nokta serbest, 16 hücrelik bölge, 70 nokta; geçersiz 1 → 0, sınır dışı
  hücre 2 → 0, en büyük açı 92,03° → 69,93°: tutuldu; ardından pay aşaması çalıştı (geri alındı: 68,38° → 67,99°).

AUTOREPAIR süresi (`aerojet_kaba_bl`, iki geçişin toplamı, `[STAGE] AUTOREPAIR end`): 98,7 s → 122,9 s duvar,
177,2 s → 203,2 s CPU (aynı anda başka koşu olan makinede; aşama 2b iki ek arama + iki tam denetim).

Onarımın tetiklenmediği vakalar `base` ile bayt bayt aynı (`tools/perf_olcum.py --referans`, `ayni=True`): sektor,
kutu_20k, kutu_300k (1 ve 4 iş parçacığı), aerojet_kaba; hepsi iki çekirdekte (10 koşu). keskin_kama iki çekirdekte 0
sınır dışı hücre, polyMesh `base` ile aynı.

## Belirlenimcilik

Arama seri ve sabit sıralıdır. `aerojet_kaba_bl` 1 ve 4 iş parçacığında aynı polyMesh'i verdi (`points`, `faces`,
`owner`, `neighbour`, `boundary` md5 toplamı aynı).

## Riskler ve kalanlar

- Periyodik yamaya değen hücrelerin iç noktaları artık (yalnız bu aşamada) oynayabilir: yamanın iki yanındaki hücreler
  birbirinin tam görüntüsü olmayabilir. Yama noktaları değişmediği için `periodic ... conformal` denetimi etkilenmez.
- `aerojet_kaba_bl` geçerli ama sınırların içinde değil: 22 sınır dışı hücrenin hepsi katman hücresi (`PM_TANI=on`,
  `kotuHucreler` tür sayıları: katman 22, geçiş 0, çekirdek 0), duvar köşelerindeki çok ince 1.–2. katman hücreleri
  (hacim 1e-5 ... 1e-3). İkinci aramadan sonra cezalı 237 noktanın 54'ü katman sırası, 25'i yer değiştirme sınırında.
  Bunlar nokta taşımayla değil katman düşürmeyle çözülür (`bl_keskin_kenar_basamak.md`, `yerel_onarim_sutun.md`).
- Birleşim inceltme geçişindeki 13 köşeli buruşuk katman hücresi (yukarıda) duruyor; 1. geçiş başarısız kalıp 2. geçişe
  düşen başka bir vakada yeniden görülebilir.
