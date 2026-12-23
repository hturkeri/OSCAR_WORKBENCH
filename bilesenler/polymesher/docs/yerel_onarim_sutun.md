# AUTO-BL yerel onarım: bütün sütun hamlesi ve gradyan denemesi (v34)

Kaynak: `pm_localrepair.hpp` (`plr::Repairer`), çağrı: `polyMesher.cpp` `autoBlLocalRepair`. Araştırma maddesi 3.2
("26 yönlü desen araması yerine gradyan tabanlı, bariyerli çözme"). Bu not ne ölçüldüğünü, neyin işe yaradığını ve
neyin yaramadığını yazar. Sayılar 4 çekirdekli paylaşımlı makinede, `PM_LR_DUMP` dökümleri ve tam koşulardan.

## Tanı: kalan sınır dışı yüzler nerede

`PM_LR_DUMP` dökümü + `tools/lr_harness.cpp` ile (tam ağ koşmadan) onarımdan sonra kalan yüzler sınıflandırıldı.

| vaka | kalan yüz | tür | neden çözülemiyordu |
|---|---|---|---|
| kanat-gövde (15 katman) | 68, hepsi katman içi | aynı katmandaki iki komşu prizmanın yan yüzü (dörtgen), 1.–8. katman, 70–76° | Kusur duvar çokgenlerinde: 5 mm kalınlığındaki düz kanat ucu yüzeyi iki sıra uzun üçgenle örülmüş, bunların duali zikzak bir orta çizgi veriyor; yan yüz, iki hücre merkezini birleştiren doğruya neredeyse paralel. Aynı kusur yığının her katmanında var. Düzeltmek için sütunun **bütün** noktaları duvar düzleminde birlikte 0,2–0,85 mm kaymalı; tek nokta ise en çok kendi katman yüksekliği (0,005 mm) kadar kayabiliyor (daha fazlası iki katmanı keser), duvar noktasının kayma sınırı da en kısa kenara (katman yüksekliği) göreydi: en büyük kayma 0,0025 mm. |
| keskin_kama (10° kama, 3 katman) | 49: 42 katman içi, 7 katman–çekirdek | uç (apeks) kenarındaki yelpaze hücrelerinde katmanlar arası yüzler 80–83°, yan yüzler 70–79° | Uç sütunu açıortay boyunca yatıyor (5°); üst üste gelen dilim hücrelerin merkezleri yüz boyunca kayık. Noktaların yarısı bir kısıtta (529 cezalı noktanın 117'si kayma sınırında, 107'si katman sırası sınırında, 62'si yer değiştirme sınırında). Kısıtlar deneme olarak çok gevşetildiğinde (yer değiştirme ×5, kayma ×6, sıra ×0,1, OQ tabanı yok, 3 halka) bile 23 yüz kalıyor: kalan kısım topolojik (katman düşürme, madde 1.1). |

## Ne eklendi

1. **Bütün sütun hamlesi** (`plr::Repairer::tryColumn`, `Params::colSlideMax`, varsayılan 0,5). Duvar noktası *tam düzlemsel*
   bir duvarda kayan katman sütunu (çağıran `fixed[v] = 3` ile işaretler: noktanın bütün sınır yüzü normalleri arasında
   `1 - cos < 1e-10`), tek tek noktalara ek olarak bütün olarak da denenir: bütün noktaları duvar düzleminde aynı vektörle
   taşınır (8 yön, ilk adım 0,3 × duvar noktasındaki en kısa duvar kenarı, 5 kez yarılanır; toplam en çok
   `colSlideMax` × o kenar). Katman yükseklikleri, ilk katman yüksekliği ve sütun adımları değişmez. Kabul kuralı nokta
   hamlesiyle aynı: sütunun çevresindeki bütün hücrelerin bütün yüzlerinde ceza toplamı düşmeli (geçersiz yüz 1e6
   olduğundan hücre geçerliliği korunur). Bölgeye değen sütun bütün yüksekliğiyle hareketli olur. Sütun kaydıkça
   noktalarının yer değiştirme sınırlarının merkezi de kayar (`shift_`).
   İşaret 3 yoksa (eski çağıranlar, birim testleri, eğri duvarlar) hiçbir şey değişmez.
2. **Gradyan aşaması, deneysel, varsayılan kapalı** (`gradStage`, `Params::gradIters`, `PM_LR_GRAD=<yineleme>`). Aynı
   cezanın sonlu fark gradyanı (nokta başına, sıçramada tek yanlı), ölçekli değişkenlerde L-BFGS (8 çift), Armijo geri
   izlemeli çizgi araması; bariyer nokta başına: adımı bir kısıtı bozan ya da bir yüzü geçersiz / yeni kötü ayrışım
   tetli yapan noktalar o adımda yerinde kalır.

## Ölçüm

Arama düzeyi (döküm, `lr_harness`), kalan sınır dışı yüz:

| yöntem | keskin_kama (161 yüz) | kanat (181 yüz) |
|---|---|---|
| desen araması (v33.9) | 49 | 68 |
| yalnız gradyan (300 yineleme) | 121 (ceza 25341 → 12108; desen araması 4840) | ölçülmedi |
| gradyan (200) + desen | 47 | 68 |
| desen + gradyan + desen | 48 (iki tur: 45) | ölçülmedi |
| desen + bütün sütun hamlesi | 32 | 0 |
| gradyan (200) + desen + bütün sütun hamlesi | 31 | ölçülmedi |

Gradyan yolu aynı cezada desen aramasından daha iyi bir yere varmıyor: ceza parçalı (geçersizlik ve "yeni kötü tet"
sıçramaları, kısıtlar), ilk sürümde bütün adım tek bir yüzün sıçramasıyla 1e-9'a düşüyordu; nokta başına bariyerle
ilerliyor ama yavaş. Kazanç yöntemden değil, eksik serbestlik derecesinden (sütunun birlikte hareketi) geldi.

Tam koşu (4 iş parçacığı; "önce" = `base`):

| vaka | sınır dışı hücre | non-ortho en büyük | OQ < 0,10 | AUTOREPAIR cpu_s | sonuç |
|---|---|---|---|---|---|
| keskin_kama, mimesh | 63 → 49 | 82,83° → 83,39° | 69 → 62 | 9,5 → 8,0 (boş makine) | sınır dışı (bilinen açık) |
| keskin_kama, gmsh | 60 → 60 | 83,19° → 83,26° | 82 → 66 | 18,5 → 27,8 | sınır dışı |
| kanat-gövde, mimesh | 91 → 0 | 76,21° → 69,91° | 495 → 382 | 28,5 → 42,5 | bütün sınırlar tutuyor |

- kanat: ilk aşama ucuzladı (8,56 M → 2,22 M deneme); süre artışı, ağ artık sınırların içinde olduğu için **pay
  aşamasının** (margin stage, önceden "denenmedi") çalışmasından (12,7 M deneme; bölgenin en kötü açısı 68,29° → 64,19°).
- keskin_kama / gmsh: ilk arama 126 → 51 hücreye iniyor ama kötü ayrışım teti sayısı 54 → 135 olduğu için
  `keepRepair` reddediyor, arama `tetChecker` ile yineleniyor (süre artışı bundan); sonuç 60 hücre, kötü tet 91 → 26.
- keskin_kama / mimesh: en büyük açı 0,56° arttı (hücre sayısı düşerken); `keepRepair` sayıya bakar.

## Anahtarlar

| ortam değişkeni | etkisi |
|---|---|
| `PM_LR_NOCOLUMN=1` | bütün sütun hamlesi kapalı: v33.9 araması (keskin_kama'da `base` ile bayt bayt aynı ağ) |
| `PM_LR_GRAD=<n>` | deneysel gradyan aşaması, en çok n yineleme (varsayılan yok) |
| `PM_LR_STATS=1` | ek satırlar: ceza bileşenleri, kısıtta duran nokta sayıları, sütun hamlesi sayısı |

`lr_harness <döküm> [maxPasses [stallFail [stallWorst [tetChecker [gradIters [colSlideMax [mark3]]]]]]]`:
`mark3 = 1`, v34 öncesi dökümlerde (işaret 3 yok) bütün kayan noktaları sütun hamlesine açar.

## Belirlenimcilik

Arama seri ve sabit sıralıdır; sütun hamlesi de öyle. keskin_kama'da 1 ve 4 iş parçacığı aynı polyMesh'i verir
(mimesh ve gmsh). Onarımın tetiklenmediği vakalar (sektor, kutu_*, aerojet katmansız) `base` ile bayt bayt aynıdır.

## Riskler

- Duvar noktası düzlem içinde en çok 0,5 × en kısa duvar kenarı kayar (kanat: 0,848 mm). Yalnız tam düzlemsel
  (1e-10) komşulukta açıktır; nokta yamasının sınırına / özellik kenarına değiyorsa zaten sabittir.
- Sütun hamlesi sütunun üstündeki çekirdek hücresini de çeker; ceza toplamı ve geçerlilik denetimi bunu sınırlar.
- Kalan keskin_kama hücreleri nokta taşımayla çözülmüyor (yukarıdaki gevşetme deneyi): katman düşürme gerekir.
