# BL → TET → POLY: önce sınır tabakası mimarisi

Dayanak: `BL_SARTNAME.txt` (bölüm numaraları köşeli parantez içinde). Bu belge uygulamanın ne yaptığını,
hangi kararın **şartname kuralı [K]**, hangisinin şartnamedeki **koşullu formül [F]**, hangisinin
**uygulama tercihi [T]** ve hangisinin **henüz kesinleşmemiş / yapılmamış [?]** olduğunu ayırarak anlatır
[13, 20]. Ölçülmüş referans sayıları hedef olarak zorlanmaz; yalnız karşılaştırma için kullanılır [8, 12].

Kaynak dosyalar

| Dosya | İçerik |
|---|---|
| `pm_blmath.hpp` | Bağımsız formüller (profil, yerel taban ölçüsü, normal grupları, yön adayı, mesafe düzeltmesi, dar aralık, konum güncelleme, orta nokta adayı). Yalnız standart kütüphane. |
| `pm_bl.hpp` | Yüzey üçgen ağı üzerinde BL prizma üreticisi (tet yok, Gmsh yok; CAD izdüşümü geri çağırma ile). Yüzey denetimleri, sütunlar, geçerlilik turları, ölçümler. |
| `pm_blhost.hpp` | `polyMesher.cpp` içine gömülü parça: aşama tablosu, Gmsh yüzeyinden `bl::Surface`, kayıtlar, BL/çekirdek birleşimi, nihai yeniden ölçüm, sütun doğrulama. |
| `polyMesher.cpp` | Ana akış, cfg, dual, kalite iyileştirici, yazıcılar. |
| `tests/cpp/bl_math_tests.cpp`, `tests/cpp/bl_gen_tests.cpp` | Formül ve üretici testleri (çerçevesiz `main`). |

## 1. Aşamalar ve bağımlılıklar [1, 10]

Aşamalar kodda bir tablo olarak durur (`kStages`, `StageLog`): ad, bağımlı olduğu aşamalar, girdi, çıktı;
çalışma sırasında durum (`bekliyor / calisiyor / tamam / atlandi / basarisiz`) ve süre. Bir aşama,
bağımlılıkları bitmeden başlatılırsa program iç hata verir. Günlükte her aşama için satır başında
`[STAGE] <AD> begin`, `[STAGE] <AD> end <s>s <anahtar=değer...>`, `[STAGE] <AD> skip <neden>`,
`[STAGE] <AD> fail <neden>` yazılır; aynı tablo `polyMesher_kayit.json` içine girer.

```
SURFACE      CAD + boyut alanı                  -> üçgensel yüzey ağı
REGIONS      yüzey ağı + yamalar                -> kapalı, yönlendirilmiş yüzey; BL duvar seçimi
BL           yönlü yüzey + katman ayarları      -> prizma sütunları, BL üst cephesi, komşu sınırların uyarlanması, BL kaydı
TET          çekirdek sınırı + boyut alanı      -> çekirdek tetleri            (bağımlılık: BL)
TETREFINE    çekirdek tetleri                   -> doğrulanmış tetler, tet kalitesi
POLY         çekirdek tetleri                   -> çekirdek dual poly ağı
BLJOIN       çekirdek dual + prizma sütunları   -> tek uyumlu ağ (çekirdek poly + çokgen tabanlı prizma katmanları)
POLYQUALITY  birleşik ağ                        -> iyileştirilmiş ağ
CHECK        nihai ağ                           -> topoloji / hacim / kalite / etiket / katman denetimleri
WRITE        denetlenmiş ağ                     -> OpenFOAM / Fluent dosyaları, kayıtlar
```

- **[K]** BL, çekirdek tetinden önce üretilir: `TET` aşaması `BL` bitmeden (veya atlanmadan) başlayamaz.
  BL prizma sütunları yalnız yüzey üçgen ağından hesaplanır; çekirdek tetleri bu hesapta kullanılmaz.
- **[K]** BL kapalıyken (`layers` yok / duvar seçilmemiş) akış doğrudan tet → poly çekirdektir; çıktı dosyaları
  eski sürümle bayt bayt aynıdır (kutu ve swirler ile doğrulandı).
- **[T]** `TETREFINE`: boyut alanına göre inceltme ve tet iyileştirmesi Gmsh `generate(3)` içinde yapılır
  (`Mesh.Optimize 1`); bu aşama sonucu çıkarır ve doğrular (sınır uyumu, ters/sıfır hacim, sliver, kalite).
  Ayrı bir yerel boşluk yeniden örme / kenar-yüz takası adımı yazılmadı **[?]**.
- **[T]** Eski yöntem yalnız `layerMethod legacy` ile çalışır; günlükte "BL-first şartını karşılamaz" uyarısı
  basılır ve `[STAGE] BL` satırları gerçekte çalıştığı yerde (POLY'den sonra) görünür, yani sıra denetimi bu
  yöntemde bilinçli olarak başarısız olur.
- Eski numaralı başlıklar (`[1]..[7]`, `[7] final mesh`, `RESULT:`) arayüz için korunur; BL-first'te sıra
  `[4] boundary layers FIRST`, `[5] tetrahedral mesh of the core`, `[6] polyhedral dual ...`, `[7] final mesh`.

## 2. Yüzey ve bölge hazırlığı [2]

`bl::checkSurface` Gmsh yüzey üçgenlemesini denetler: serbest kenar, manifold dışı kenar, yinelenen üçgen,
bozuk üçgen (yükseklik ≤ tolerans), çakışık düğüm, yönlendirilebilirlik, kabuk sayısı, kapalı hacim.

- **[K]** Tolerans `bl::surfaceMergeTol(köşegen, minSize) = min(1e-9 × sınır kutusu köşegeni, 1e-4 × minSize)`
  (geometri birimi; günlükte metre karşılığı da yazılır; tavan devredeyse günlükte `1e-4 x minSize` yazar). v33.2: tavan
  `1e-4 × minSize` = mikro kenar sınırının (1e-3 × minSize) onda biri; yalnız köşegen / minSize > 1e5 olan modellerde
  devreye girer (bugüne kadarki tüm vakalarda değer v33.1 ile aynı). Gerekçe: yalnız uzak alanı büyütmek (gen5: kutu
  ±1.36 m → ±25 m, köşegen 6139 → 86602 mm) toleransı 6.1e-6 → 8.7e-5 mm'ye çıkarıyor, uçaktaki 5.6e-5 mm'lik CAD mikro
  kenarları "çakışık düğüm" / "bozuk üçgen" sayılıyor ve onları çökertecek temizlik reddediliyordu. Tavanla, denetimin
  işaretleyebildiği her kenar temizliğin çökerttiği bir mikro kenardır. Hiçbir düğüm birleştirilmez; kusur sayılır ve
  raporlanır.
- **[K]** (v33.2) Çakışık düğüm çiftleri ikiye ayrılır: bir ağ kenarıyla bağlı olanlar (`SurfaceCheck::nCoincidentLinked`;
  toleranstan kısa kenar = mikro kenar) ve bağlı olmayanlar (iki yaprağın değmesi, birleştirilmemiş dikiş: topoloji
  kusuru). `SurfaceCheck::topologyOk()` = kapalı, yönlendirilebilir, manifold dışı kenar / yinelenen üçgen / bağlı olmayan
  çakışık düğüm yok, hacim > 0: mikro temizliğin ve bozuk üçgen onarımının kapısı budur (bozuk üçgen ve bağlı çakışık
  düğüm temizliğin işidir). Temizlik / onarım sonrası yüzey baştan denetlenir ve `ok()` (tüm sayımlar 0) şartı
  değişmedi; gerçek topoloji kusurunda eskisi gibi durulur. Günlük: `coincident nodes N (M of them joined by a mesh
  edge: micro edges)` (yalnız M > 0 iken). Test: `tests/cpp/surf_tol_tests.cpp` (aynı gövde, uzak alan kenarı 3 .. 3e6:
  aynı sınıflandırma, aynı temizlenmiş yüzey).
- **[K]** Normaller bölge bilgisiyle akışkana yönlendirilir: her kabuk kenar komşuluğuyla tutarlı yönlenir;
  bir kabuk tek sayıda başka kabuğun içindeyse akışkandaki bir boşluğun sınırıdır (ışın sayımı) ve ters yönlenir.
- **[K]** BL duvarları yalnız kullanıcının `layers ... patches` listesidir. Tipi `wall` olmayan yama
  (inlet/outlet/symmetry/cyclic) hata verir; olmayan yama adı hata verir.
- **[T]** `layers` satırı `patches` olmadan verilirse hiçbir duvara katman uygulanmaz ve bu karar günlüğe yazılır
  (`[BL] decision: ...`, `[STAGE] BL skip katman-icin-duvar-secilmedi`). Eski kod da bu durumda sessizce katman
  üretmiyordu; artık karar açıkça görünür. Arayüz her zaman açık yama adları gönderir (`_layer_zones`).
- BL istenmişse geçersiz yüzey (kapalı değil / manifold değil) hatadır; BL kapalıysa yalnız uyarıdır.
- **[T]** Bozuk üçgen onarımı (`bl::repairDegenerateTriangles`, `applyMergesToGmsh`): yalnız BL istenmiş ve tek kusur
  bozuk üçgen ise çalışır (başka her koşuda yüzeye dokunulmaz). CAD mikro kenarlarının (ör. kanat/pilon birleşiminde
  0.05 mm'lik eğri, minSize 114 mm) bıraktığı düz "kapak" üçgenlerinde en kısa uygun kenar çökertilir: uçlardan biri
  silinir (yüz düğümü > eğri düğümü; CAD köşesi asla silinmez, eğri düğümü yalnız kendi eğrisi boyunca kayar), kenarın
  iki üçgeni kalkar, diğer üçgenler CAD yüzü / yamasını korur. Koşullar: kenar ≤ `1e-3 × minSize` (geometri en çok bu
  kadar oynar), bağ koşulu (iki uç yalnız iki tepe düğümünü ortak komşu olarak paylaşır), komşu üçgen normali 60°'den
  fazla dönmez ve bozulmaz (v33.2: yalnız toleranstan kısa bir kenarı yüzünden bozuk olan üçgen, yani henüz çökertilecek
  bir mikro kenar, ara adım sayılır; böyle bir kenar kalırsa son denetim yakalar — çakışık düğümü olmayan yüzeyde bu
  durum oluşamaz, kural v33.1 ile aynı), yüz sınırı = eğri kenarı tutarlılığı. Tüm kenarları uzun olan kapak (kenar çevirme
  gerektirir) onarılmaz, hata kalır. Çökertme Gmsh modelinin kendisine uygulanır (ilgili yüz / eğri ağları aynı
  düğüm / eleman etiketleriyle yeniden yazılır, silinen düğüm modelden kalkar); yüzey Gmsh'ten yeniden çıkarılır,
  planlanan yüzeyle birebir karşılaştırılır ve `checkSurface` baştan çalışır. TET aşaması Gmsh üçgenlerinden ördüğü
  için B.sm ile tet sınırı aynı ağdır (günlük: `surface repair: ...`, `[STAGE] REGIONS end ... onarilan_kenar=N`).
  Testler: `tests/cpp/surf_repair_tests.cpp`.
- **[T]** Yüzey hijyeni (`[AUTO-SURF]`, v32; v33.1 `surfaceCleanup first|onFail|off`, varsayılan `first`): REGIONS'ta
  census (salt okuma) CAD mikro kenarlarını, kanatları ve **kapak üçgenlerini** sayar. Kapak: bir CAD eğrisi çizgi
  elemanı (a,b) üzerindeki üçgenin yüz düğümü tepesi c'nin **eğriye** uzaklığı (Gmsh `getClosestPoint`)
  ≤ min(1e-2 × minSize, 1e-3 × |ab|) — iki yanı aynı yüz olan dikiş eğrisi dahil; kiriş yüksekliği yalnız ön eleme
  (≤ 0.05 |ab|). `bl::findCaps` (pm_bl.hpp) onarım türünü de seçer: eğri noktası ab'nin [0.1, 0.9]'unda → kenar
  bölme (`applyCapSplits`, `applyCapSplitToGmsh`); uca yakın ya da eğri / karşı yüz periyodik → c yakın uca
  çökertilir (`MicroOptions::capCollapses`, `repairDegenerateTriangles` kabul kuralları); kapağın kendi yüzü periyodik →
  rapor. Çift kapak kanat çökertmesine girmez (`MicroOptions::capEdges`): bölünür, ikinci tepe sonraki turda yeni eğri
  düğümüne birleşir. Bir tur bir şey değiştirdikçe en çok 3 tur; her tur Gmsh'e yazılır, yüzey yeniden çıkarılır ve
  planlananla karşılaştırılır. `first`: census her geçişte, katmanlı ve katmansız her koşuda; mikro özellik varsa
  temizlik ilk geçişte, puan yargısı / ham yüzeye dönüş yok. Değişmez: `bl::countStandingTriangles` (en büyük açı
  > 150°, normali tüm komşularından > 60° sapan) temizlikten sonra 0 olmalı; kalırsa `[SURF] WARNING`, kayıtta
  `yuzey_mikro.dik_ucgen_kalan`, böyle bir düğümde invalid-prism ile biten BL sütunu için `[BL] note` (tanı). `onFail`:
  v33 akışı (yalnız BL-first, başarısız geçişten sonra, puanla karşılaştırma). Census'u boş yüzeyde üç mod da aynı
  çıktı. BL normaline kapak için yama yapılmaz (dik üçgen üzerindeki prizma her yönde sıfır hacimlidir).
- **[?]** Birden çok akışkan hacmi arasındaki iç arayüz yüzleri (manifold dışı kenar) BL-first ile desteklenmez.

## 3. BL üretimi (`bl::Generator`) [3, 11, 15–18]

Veri yapıları: `bl::Surface` (düğümler, dışa bakan üçgenler, üçgen başına yama / CAD yüzü / BL bayrağı, düğüm
başına CAD sınıfı), `bl::Params`, `bl::Column` (yüzey düğümü başına bir sütun: L_b, istenen/gerçekleşen
yükseklikler, yön adayı ve son yön, q, yol katsayısı, dar aralık kaydı, neden bayrakları, N+1 seviye konumu),
`bl::Result` (sütunlar, her yüzey düğümünün çekirdek sınırındaki konumu, tur günlüğü, prizma sayıları).

### 3.1 İstenen profil [3, 11.1, 11.2]
- **[K]** `h_i = h_1 r^(i-1)`, `T = h_1 (r^N − 1)/(r − 1)`, `r = 1` için `T = N h_1`. Toplam, `r ≈ 1` için
  `expm1(N·log1p(r−1))/(r−1)` ile kararlı hesaplanır.
- **[K]** Girdi doğrulaması: N pozitif tam sayı, yükseklikler pozitif ve sonlu. **[T]** `r < 1` (küçülen profil)
  desteklenmez, açık hata verir.
- Üç mod ayrı tutulur:
  - `firstHeight <h1>` **[K]**: ilk yükseklik doğrudan verilir.
  - `aspectRatio <A1>` **[K]**: `h_1 = L_b / A_1`.
  - `transition <oran>` **[T]** (polyMesher'ın kendi "smooth-transition" kuralı): son katman `oran × L_b`,
    `h_1 = oran·L_b / r^(N−1)`. Yalnız `oran = r^(N−1)/A_1` iken aspect-ratio profiliyle aynıdır
    (A_1 = 5.294117647058823, N = 3, r = 1.2 için 0.272). 0.272 evrensel bir varsayılan olarak sunulmaz;
    N = 4 için aynı oran farklı bir profil verir (birim testinde gösterilir).
  - `layerThickness face` **[T]**: L_b yerine düğümün CAD yüz(ler)indeki L_b medyanı (yüzler arası en küçük)
    kullanılır, rampa ile harmanlanır. Hâlâ kenar tabanlı bir ölçüdür.

### 3.2 Yerel taban ölçüsü [15]
- **[K]** Düğüme bağlı bütün yüzlerin düğümleri toplanır, düğümün kendisi çıkarılır, düğüm kimliğine göre
  tekrarlar kaldırılır; `L_b = (1/m) Σ |x_j − x_0|`. Alan, en kısa/uzun kenar veya global boyut kullanılmaz.
- **[T]** BL duvarının sınırındaki düğümde yelpaze komşu sınırın (ör. inlet) üçgenlerini de içerir.
- **[T]** 1, 2 veya 4 yüzlü yelpazeler: aynı benzersiz-komşu ortalaması kullanılır ve kayıtta "özel dal"
  olarak işaretlenir (`BaseSize::general = false`, günlükte "low-valence fans"). Şartname bu dalı açık bırakır **[?]**.
- **[K]** `m = 0`, sıfır uzunluk, sonlu olmayan değer, `A ≤ 0`: açık hata (sessiz onarım yok).

### 3.3 Yön [16]
- **[K]** Yüz normalleri birimdir ve akışkana bakar. Tek yüz: o yüzün normali.
- **[K]** Genel aday: topolojik komşu yüzler `n_i·n_j ≥ cos θ` ise aynı grupta (bileşenler);
  `g_k = normalize(grup ortalaması)`, `d = normalize(Σ g_k)`, gruplar eşit ağırlıklı.
- **[T]** `θ = layerGroupAngle` (derece, varsayılan 30). Evrensel bir değer olduğu iddia edilmez.
- **[K]** Sıfıra yakın toplam normalize edilmez. **[T]** O durumda ve `q < cos 88°` iken ek aday
  değerlendirilir: "en görünür yön" (min_i n_i·d'yi en büyük yapan birim vektör; tek normal, çift açıortayı
  ve üçlü eş-uzak yön adaylarının en iyisi). Daha iyi q vereni tutulur; hiçbir aday pozitif q vermezse sütun
  yerel olarak üretilmez (`no-direction`).
- **[K]** `q = clamp(min_i n_i·d, −1, 1)`; 0.03489949670250108 yalnız ek adayın tetikleyicisidir.
- **[T]** Yerel sonlandırma eşiği: son yön herhangi bir komşu duvar yüzü normalinden
  `layerTerminateAngle` (varsayılan 75°) fazla sapıyorsa sütun kurulmaz (`sharp-edge`), komşuları rampa ile iner.
- **[T]** Yön yumuşatma (`layerNormalSmooth`, varsayılan 10 geçiş): tek gruplu duvar-içi düğümlerde komşuların
  katman yer değiştirmesinin teğet bileşeni sütunu eğer (en fazla `layerMaxTilt` = 40°). İçbükey kenarın
  yanında sütunlar kenardan uzağa, dışbükey kenarın yanında kenara doğru yatar; düz duvarda hiçbir şey
  değişmez. Aday hareket: q sonlandırma eşiğinin altına veya adayın yarısının altına düşerse geri alınır.
  Kenar/köşe (çok gruplu) ve kavşak düğümleri yönlerini korur.
- **BL duvarı başka sınırla buluşunca [T]**: kavşak düğümünün sütunu komşu sınırın üzerinde kalır. Komşu
  (BL'siz) üçgenlerin normalleri kümelenir: 1 küme → yön o yüzeyin teğet düzlemine izdüşürülür ve her adımdan
  sonra CAD yüzüne izdüşürülür; 2 küme → iki yüzeyin arakesiti boyunca; ≥3 küme veya teğet yön yok →
  sütun sonlandırılır (`junction-corner`, `junction-tangent`). Yol uzunluğu `h/(n_ref·d)` alınır (katmanlar
  duvara paralel kalır; [17] ile aynı formül, burada kavşak kuralı olarak her zaman).
- **BL duvarı başka BL duvarıyla buluşunca [T]**: kenar düğümü tek sütundur, yönü grupların açıortayıdır;
  yüzey dualinde kenarın iki yanı ayrı çokgendir, dolayısıyla kenarda yan yana iki hücre sütunu oluşur
  (sarma/fan hücresi eklenmez). `layerConcaveOffset on` ile içbükey kenarda yol `T/q` olur (varsayılan kapalı).

### 3.4 Mesafe düzeltmesi [17]
- **[F]** `h_new = h_old/(n_ref·n_new)`, yalnız çarpım ≥ 0.5 iken ("güvenli pozitif" eşiği **[T]**).
- **[K]** Açık seçenek `layerOffsetCorrection on|off`, varsayılan **kapalı**. Açık/kapalı ayrı test edildi.

### 3.5 Dar aralık [18, 11.5]
- **[T]** Karşı yüz adayı: sütun yönündeki ışının ilk çarptığı, (yön) ışına bakan, (topoloji) düğüme komşu
  olmayan, (bölge) aynı kapalı yüzeyin üçgeni. Işın bir kenara/düğüme denk gelirse aynı mesafedeki bütün
  yüzler seçilir (sonuç yuvarlamaya ve birime bağlı olmasın diye).
- **[K]** `D` = seçilen yüz(ler)deki en yakın noktaya uzaklık; `T_self` = sütunun istenen toplamı,
  `T_opposite` = seçilen yüzlerin düğümlerindeki en büyük istenen toplam (BL'siz yüzde 0);
  `T_sum = T_self + T_opposite`, `D_available = D − c`.
- **[K]** `T_sum ≤ D_available` → sıkıştırma yok. `T_sum > 0` ve `0 < D_available < T_sum` →
  `s = D_available/T_sum`, `h_new = max(s·h, h_floor)`. `D_available ≤ 0`, sıfır talep, geçersiz girdi ayrı
  dallardır (negatif katsayı yok).
- **[T]** `c`: `layerGapClearance <uzunluk>` veya varsayılan `layerGapClearanceRel × L_b` (0.5).
  `h_floor`: `layerHeightFloor <uzunluk>` veya `layerHeightFloorRel × istenen yükseklik` (0.05).
  "Gap factor" c veya s yerine kullanılmaz.
- **[K]** Sıkıştırmadan sonra sığma yeniden denetlenir (en çok 3 geçiş, `gap-refit`).
- **[T]** Taban sıkıştırmayı engellerse karar: `layerTermination full` (varsayılan) sütunu tamamen
  sonlandırır ve komşuları rampayla iner; `stair` yalnız üst katmanları düşürür. Dual katman hücreleri
  basamakta yassı sliver olduğu için varsayılan `full`'dur. Komşularının çoğu sonlanmış sütun da sonlandırılır
  (`pinch-region`), aksi halde hücre ayrık loblara bölünür.
- **[K]** `layerKeepFirstHeight on`: ilk yükseklik küçültülmez, çatışma kaydedilir (`first-height-kept`,
  `first-height-conflict`); kalan katmanlar kalan payı alır.
- **[T]** Rampa: sıkıştırılmış/sonlandırılmış sütunun yanında toplam kalınlık birim duvar uzunluğu başına
  en çok `layerBlendSlope` (0.3) artar; rampa taban uygulamaz.
- **[F]** Konum güncelleme `x_new = x_anchor + (ℓ_new/ℓ)(x_old − x_anchor)` (ℓ = 0 önce ele alınır) ve bağlı
  ilk offset düzeltmesi `pm_blmath.hpp` içinde fonksiyon olarak vardır ve test edilmiştir. Ana akışta konum
  güncelleme yalnız birleşim sonrası "yerel onarım" adayında kullanılır; bağlı ilk offset düzeltmesi hiçbir
  modda otomatik uygulanmaz **[?]**.

### 3.6 İlerleme ve geçerlilik [11.3, 11.4, 3]
- **[K]** `x_(i+1) = x_i + d_i n_i`; yol uzunluğu `d_i`, duvar adayına izdüşüm `t_i`, yol toplamı, uçtan uca
  uzaklık ve duvar-normali toplamı ayrı adlarla kaydedilir (`bl::measure`).
- **[T]** Yön duvarda bir kez hesaplanır ve üst katmanlarda yeniden kullanılır; kavşak sütunlarında her adım
  CAD yüzüne izdüşürüldüğü için yön katmana göre değişir. Cepheden katman katman normal yeniden hesabı yok **[?]**.
- Geçerlilik turları (en çok 12): prizma köşe hacimleri, komşu sınır üçgenlerinin yönü/şekli, çekirdek
  sınırının (BL üst cephesi + uyarlanmış sınırlar) kendisiyle kesişmesi. Başarısız sütunlar %60'a inceltilir,
  dördüncü seferde sonlandırılır. Kesişme / geçersiz prizma kalırsa aşama **başarısız** olur (ağ üretilmez).
- **[F]** Orta nokta adayı [11.4]: sonraki aralık öncekinden küçükse `(x_(i−1)+x_(i+1))/2`; en çok 5 tarama;
  duvar düğümü, üst uç, korunmuş ilk yükseklik, katman sırası ve kavşak sınırı ihlal edilmez; prizma
  denetimi başarısızsa geri alınır. Büyüyen profilde tetiklenmez (sayaçlar günlükte).
- **[T]** `layerCellCheck on` (varsayılan kapalı): çokgen katman hücreleri tetten önce öngörülür ve bozuk
  sütunlar inceltilir. Varsayılanda kalite düzeltmesi birleşimden sonra doğrulamalı iyileştiriciye bırakılır.

### 3.7 Komşu sınırların uyarlanması [3, 4]
**[T]** BL'siz sınırın yüzey ağı topolojisini korur: kavşak düğümleri sütunlarının tepesine çıkar, sonraki
8 düğüm halkası yer değiştirmeyi harmonik olarak sönümler (CAD eğrisindeki düğüm yalnız eğri boyunca komşularını
izler, CAD köşesi sabit), sonra kendi CAD eğrisine/yüzüne izdüşürülür. Böylece çekirdek sınırı kapalıdır; BL
yan yüzleri komşu yamanın üzerinde ve o yamanın etiketiyle yazılır.

## 4. Çekirdek tet ağı [4]
- **[K]** Yüzey ağının düğümleri çekirdek sınırına taşınır (`gmsh::model::mesh::setNode`): aynı üçgenler, yani
  yamalar, CAD yüz sınıfları, boyut alanı, BOI, `maxCellSize`, `tetAlgorithm` aynen geçerlidir. Gmsh hacmi
  bu kapalı sınırın içinde örer (delikler ve içbükey bölgeler korunur; dışbükey zarf değil).
- **[K]** Denetimler: tetlerin sınır yüzleri = çekirdek sınır üçgenleri (eksik/fazla yok), ikiden çok tete
  ait yüz yok, sıfır/negatif hacim yok, tet hacmi = sınırın kapattığı hacim (1e-6). Aksi halde hata.
- **[K]** Tet kalitesi adıyla ve yönüyle: `[TETQ] metric=gamma_6sqrt6_V_over_Lmax_A yon=high ...`
  (düzgün tet = 1). Poly orthogonal quality ile aynı satırda/adda verilmez.

## 5. Tet → dual poly [5]
- **[K]** tet düğümü → hücre, tet kenarı → ortak yüz, tet merkezi adayı → dual nokta (`buildDual`); her iç yüz
  bir kez, sınır kapalı, etiketler aktarılır.
- **[F]** Merkez adayı çevrel küre merkezi (şartnamedeki 3×3 sistemin kapalı çözümü). **[T]** Aday tetin güvenli
  bölgesinin dışındaysa (en küçük barisentrik koordinat < 0.04) ağırlık merkezine doğru karıştırılır; tekil
  sistemde veya kalite onarımında ağırlık merkezi. Seçim sayıları günlükte ve `[STAGE] POLY end` satırında
  (`cevrel / karisim / agirlik`). Sonuç saf Voronoi ağı olarak adlandırılmaz.
- **[K]** Özellik kenarı kuralı (v33.2, `cadFeatures on`, varsayılan; `pmsf::classifyEdges`): yüzey kenarının iki
  üçgeni farklı yamadaysa **veya** yüzleri arası açı `featureAngle`'ı aşıyorsa **veya** iki üçgenin CAD yüzü farklıysa
  kenar özelliktir. CAD yüzü kararında açı eşiği yoktur; teğet (pürüzsüz) dikişler de dahildir. Tek CAD yüzünün kendi
  dikişi (silindir, periyodik parametre dikişi) özellik olmaz. Sonuç: duvar çokgeni (özellik kenarları arasındaki
  sektör) CAD yüz sınırını aşmaz; her duvar çokgeni tek CAD yüzüne aittir. Karar BL'den önce son yüzeyde bir kez verilir;
  BL-önce duvar → dual, `featureEdges cap` modu, katmansız / legacy yol ve `nodeRing` aynı kenar listesini kullanır.
  **[T]** İğne koruması (iç sabit 0.25, kullanıcı parametresi değil): kenarın yanındaki üçgenin karşı düğümü kendi CAD
  yüzünün sınırında ve yükseklik / kenar < 0.25 ise (yüz o noktada ağ boyutunun çok altına inmiştir) kenar yalnız CAD
  sebebiyle özellik yapılmaz; yama ve açı özellikleri bundan etkilenmez. `cadFeatures off` = v33.1 davranışı (bayt eşit).
  Kesin sayaç `[FEAT] cad_siniri ...` (dual sınır çokgeni başına CAD yüzü sayısı; yalnız `cad + igne > 0` iken yazılır).

## 6. BL / çekirdek birleşimi [6]
- **[T]** Prizmalar yalnız yüzeyde dualize edilir. Çekirdek dualinin sınır çokgenleri (yüzey düğümü ve
  özellik kenarları arasındaki sektör başına bir çokgen; köşeleri üçgen merkezi / özellik kenarı ortası /
  düğüm) BL üst yüzüdür. Her köşe noktası her katman seviyesinde tekrarlanır (seviye konumu = ilgili
  düğüm sütunlarının ortalaması + duvar seviyesindeki CAD izdüşüm farkı) ve çokgenin altına N hücre dizilir.
- **[K]** Duvar çokgenlerinin sektör sınırları özellik kenarlarıdır (§5 kuralı): CAD yüz sınırı varsayılanda sektör
  sınırıdır, bu yüzden teğet CAD dikişi boyunca da iki sıra yarım taban oluşur (ölçülen maliyet: duvar çokgeni yaklaşık
  +%3–6, toplam hücre +%2–3). `cadFeatures off` ile pürüzsüz dikiş sektör sınırı olmaz (v33.1).
- **[K]** Arayüzün iki tarafı aynı nokta kimliklerini kullanır (tek iç yüz: çekirdek hücresi ↔ üst katman
  hücresi); boşluk/çakışma yapısal olarak yoktur. Ayrıca bütün hücrelerin kapalılığı ve hacim toplamı denetlenir.
- **[K]** Sütunlar ve yama etiketleri korunur; BL yan yüzleri komşu yamanın etiketini alır. Katman kimliği
  (`cellLayer`) ve sütun kimliği (`cellColumn`) birleşimde her hücre için tutulur ve kalite / nihai ölçüm
  raporlarında kullanılır. Bu kimlikler `diagFields on` (ya da `PM_TANI=alan`) ile `0/katmanNo` ve `0/sutunNo`
  alanları olarak yazılır (`docs/tani_ciktilari.md`); varsayılan: yazılmaz.
- **[K]** Katmanı eksik veya kenarı çökmüş hücreler "geçiş hücresi" olarak sayılır ve ayrı raporlanır
  (`gecis`, `katmansiz`); "BL yok" denmez.

## 7. Kalite iyileştirmesi [7]
- Mevcut nokta taşıma iyileştiricisi kullanılır; sınır noktaları (duvar seviyesi dahil) sabittir.
- **[T]** `layerOptimize on` (varsayılan): duvarın üstündeki katman noktaları da adaydır. Her turdan sonra
  sütunlar doğrulanır: her adım özgün yönünde özgün boyunun en az %10'unu korumalı, hiçbir nokta sütun
  yüksekliğinden fazla kaymamalı; ihlal eden sütun birleşim sonrası konumuna geri alınır ve dondurulur.
  `layerOptimize off`: bütün katman yapısı dondurulur. `layerKeepFirstHeight on`: 1. seviye noktaları sabit.
- **[T]** Yerel onarım adayı: hâlâ bozuk katman hücrelerinin sütunları duvar noktasına doğru %60'a
  sıkıştırılır ([18] konum güncellemesi); bozuk hücre sayısı düşmezse geri alınır.
- **[T]** `orthoPolish 0.2`: çokyüzlü orthogonal quality'si hedefin altındaki hücreler gevşetilir (yüz piramidi
  terimi hedefe yükseltilir); sınırlar bozulursa veya 0.10 altı hücre azalmazsa tamamı geri alınır.
- **[K]** Rapor: minimum, yüzdelikler, 0.10 / 0.20 / 0.25 altı hücre sayıları; `[POLYQ] metric=orthogonal_quality
  yon=high`. Non-orthogonality / skewness "küçük daha iyi" olarak ayrı satırda.
- **[?]** Kısa kenar birleştirme / hücre-yüz bölme yalnız çekirdekte mevcut olan sliver yüz çöktürme ile
  sınırlıdır; katman hücrelerinde topoloji değiştiren işlem yok.

## 8. Kayıtlar ve ölçümler [9, 10, 12, 14, 19]
- **BL kaydı** (`[BLRECORD]`, varsayılan `<foamCase>/bl_kayit.json`, `blRecord off` ile kapatılır): BL
  aşamasından hemen sonra, tetten **önce** yazılır; şema `docs/bl_kayit_semasi.md` (agentB2) + `ek` bloğu
  (yön, q, yol katsayısı, gerçekleşen yükseklikler, d_i / t_i / üç toplam, dar aralık kaydı D, c, T, s).
  Swirler için ≈ 13 MB.
- **Günlük özeti**: yama başına sütun/üçgen sayısı, L_b min/medyan/maks, istenen ve gerçekleşen h1 / T,
  katman sayısı dağılımı, sıkıştırılan/sonlandırılan sütunlar ve nedenleri, etkilenen üçgen sayısı.
- **Nihai yeniden ölçüm** (`[BL] final patch=...`): aynı sütunlar kimlikle (yüzey ağı varlığı → nihai ağ
  noktaları) ölçülür; istatistik bölüm 12 tanımıyla (yüz başına düğüm yollarının medyanı, sonra yüzler arası
  medyan; oranlar aynı yoldan). `tam / gecis / katmansiz` yüz sayıları, `baslangictan_sapma` (BL aşamasından
  beri en büyük nokta kayması), `sira_ihlali`, `pozitif_olmayan_izdusum`.
- **Tekrarlanabilirlik kaydı** (`[RECORD]`, `polyMesher_kayit.json`): geometri ve cfg SHA-256, cfg metni, birim,
  ayarlar, yöntemler, aşama tablosu, sonuç (`tamam` / `basarisiz:<aşama>`). Hata durumunda da yazılır.
- **Ara ağlar** (`keepStages bl tet`): `stage_bl_prisms.vtk`, `stage_core_tets.vtk`. Varsayılan: yazılmaz.
- **Tanı çıktıları** (`diagSets auto|on|off`, `diagFields on|off`; `[TANI]`): sınır dışı hücre / yüz kümeleri
  (`constant/polyMesh/sets`), `polymesher_tani.json`, katman / sütun alanları. Ayrıntı: `docs/tani_ciktilari.md`.

## 9. Bilinen sınırlamalar ve açık noktalar [13, 20]
1. Periyodik yamalar + BL-first desteklenmiyor (sütunların tam görüntü olması gerekir): açık hata;
   `layerMethod legacy` bu durumda kullanılabilir ama sırayı sağlamaz.
2. Keskin dışbükey kenar ve eyer köşelerinde (kanat kenarının uç duvara oturduğu nokta) tek sütun
   eğik hücre verir; kalite iyileştirici ve orthoPolish bunları sınır içine çeker, ancak katman noktaları
   kayar (`baslangictan_sapma`) ve birkaç yol adımının duvar yüzü normaline izdüşümü pozitif kalmaz
   (`pozitif_olmayan_izdusum`; `layerStrictNormal on` bunu yasaklar, kalite pahasına).
3. Daralan aralık uçlarında (kama) sonlandırma bölgesinin kenarındaki hücrelerde orthogonal quality düşük
   kalır (geçerli, sınırlar içinde; 0.10 altı hücreler raporlanır).
4. Katman cephesinden katman katman normal yeniden hesabı, katman hücrelerinde topolojik düzeltme, çoklu
   hacim arayüzleri yok.
5. `faceTetPolish` sonrası ayrışım-teti hatalı yüz sayısı eski yöntemden yüksek (yalnız parçacık takibi için önemli).
6. Referansın iç algoritması bilinmiyor; buradaki tercihler onun eşdeğeri olarak sunulmaz.

## 10. Testler
- `tests/cpp/bl_math_tests.cpp` (95 denetim): 12 geometrik toplam; 0.272 / 0.188888889 / 0.687555556 cebiri;
  N = 3, r = 1.2 profili; bölüm 19'daki 18 dal denetimi; dar aralık dalları ve sütun sığdırma (iki taraf sığar,
  taban sıkıştırmayı engeller, ilk yüksekliği koruma çatışması); özel yelpazeler ve hata durumları; grup
  **oluşturma** (düz, silindir zinciri, keskin kenar, ayrık yelpaze, sıra bağımsızlığı) verilmiş grupların
  vektör hesabından ayrı; karşıt normal / sıfır toplam / cos 88° dalı; orta nokta örneği; birim değişimi.
- `tests/cpp/bl_gen_tests.cpp` (51 denetim, Gmsh'siz üretici): yüzey denetimleri (eksik üçgen, yinelenen,
  bozuk, iç kabuk); düz plaka üç modda ideal profil; kademeli plakada yerel L_b; dar aralık (sığma, taban,
  basamak, ilk yüksekliği koruma, yer yok); mm ↔ m eşdeğerliği.
- Kabul geometrileri: `agentB2/run/accept` + `tools/kabul_testi.py` (kutu, boru, kutu+silindir, 1×/2×/4× aralık,
  daralan kama, L kanal, basamak, ince plaka, 10° keskin kama, BL kapalı çeşitleri).
- Her test çıktısı: test adı, girdi, beklenen, gerçekleşen, tolerans, GEÇTİ/KALDI. Şartnamedeki referans
  doğrulamaları bu uygulamanın testi olarak sayılmaz.
