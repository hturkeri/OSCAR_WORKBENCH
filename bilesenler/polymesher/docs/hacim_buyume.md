# Hacim ağı büyümesi ve komşu hacim geçişi

Bu belge hacim (tet → poly) ağında boyutun nasıl büyüdüğünü, gerçek hücre hacminin ve komşu hacim geçişinin nasıl
ölçüldüğünü, hangi kuralın ne sınıfta olduğunu ve ölçülen sonuçları anlatır. Kaynak: `pm_size.hpp`, `pm_sizehost.hpp`,
`pm_volratio.hpp`, `polyMesher.cpp` (cfg, kancalar). Testler: `tests/cpp/size_tests.cpp` (83 denetim),
`tests/cpp/volratio_tests.cpp` (75 denetim).

Kural sınıfları: **[D]** doğrulanmış davranış (kodda okunarak / koşuyla ölçülerek doğrulandı, ya da ürün sahibinin
"belgelenmiş / doğrulanmış" olarak bildirdiği davranış — hangisi olduğu yazılır), **[M]** matematiksel sonuç,
**[P]** PROJE TERCİHİ (bu projenin seçtiği yöntem; ticari bir aracın iç uygulaması olarak sunulmaz, eşdeğerlik iddia
edilmez), **[?]** KESİNLEŞMEYEN.

Buradaki bütün sayılar bu çalışmada yapılan koşulardan alınmıştır (backend sürümü: git `0e986c5` sonrası; swirler girdisi
`run/geometry.step` SHA-256 `16d56d33283149e2…`, `run/new3ar.cfg` SHA-256 `86d992a871dc950d…`; çıktı kimlikleri tablo
satır adlarıdır). Süreler iki çekirdekli, başka işlerle paylaşılan bir makinede ölçüldü; ±%30 oynar.

## 1. Dört ayrı değişken

| Değişken | Anlamı | cfg | Günlük | Kod |
|---|---|---|---|---|
| `h(x)` | hedef uzunluk (boyut alanı) | `growthRate` (g), `sizeGrowth`, `sizeFieldMode`, `sizeSources`, `capStart`, `maxSize`, `maxCellSize`, `faceSize`, `bodySize`, `boi`, `boiBody` | `[SIZE]`, `[BLCAP]` | `pm_size.hpp`, `pm_sizehost.hpp` |
| `V` | gerçek geometrik hücre hacmi | — (ölçüm) | `[VOLRATIO] ozet` | `pm_volratio.hpp` |
| `t` | BL katmanının duvar-normali kalınlığı | `layers … growth <r>` | `[BL]`, `[BLCAP]` | `pm_bl.hpp` |
| `SC` | komşu hacim geçişi | `maxVolumeRatio` (τ) | `[VOLRATIO]`, `[IFACE]` | `pm_volratio.hpp` |

Bu dördü kodda, cfg'de, günlükte ve kayıtta ayrı adlarla tutulur; hiçbir yerde tek bir "growth" hepsinin yerine
kullanılmaz. `growthRate` bir uzunluk büyümesidir; hacim oranı değildir, BL büyümesi (`layers … growth`) değildir ve
`maxVolumeRatio` ile bağlı değildir.

## 2. Hedef boyut alanı `h(x)`

### 2.1 İdeal basamaklı model
- **[M]** `g ≥ 1`, `h0 > 0`, `hmax ≥ h0` için `h_k = min(hmax, h0 g^k)`; `d_(k+1) = d_k + h_k` ile
  `d_k = h0 (g^k − 1)/(g − 1)` (`g = 1`: `d_k = k h0`), dolayısıyla sınırın altında `h = h0 + (g − 1) d`. `α = g − 1`.
  (`pms::idealStepSize / idealStepDistance / idealSize`; 1-B zincir testinde düğüm düğüm doğrulandı.)
- **[D]** (kodda okundu ve düzeltildi) Eski kod eğimi `max(g − 1, 0.01)` alıyordu (`polyMesher.cpp`, yüzey ve hacim için ortak
  `slope`, ayrıca `BoiField::slope`): `growthRate 1` sıfır eğim vermiyordu. Şimdi `slope = g − 1` (yalnız bölmelerde
  `max(α, 1e-12)`). Ölçüm (L kanal, `faceSize inlet 0.5`, `growthRate 1`): yeni kod 54 465 hücre, gerçekleşen eğim
  −0.0015 (sabit boyut); eski ikili (`polyMesher_ref`) aynı cfg ile 28 979 hücre (yüzde 1 eğimle büyüyor);
  `growthRate 1.2` ile 10 905 hücre. `g ≥ 1.01` için bit düzeyinde değişiklik yok. Bu değişken yüzey boyutlandırmasında da
  kullanıldığından `1 ≤ g < 1.01` aralığında yüzey ağı da değişir.
- **[P]** `g < 1` ve sonlu olmayan `g` açık hata verir (`config: growthRate must be >= 1 …`); sıfır / negatif
  `faceSize`, `bodySize`, `boi`, `boiBody` boyutu açık hata verir; `minSize > maxSize` hata verir. Çelişen bölgesel
  sınırlar raporlanır: `[SIZE] celiski …` (bölgesel boyut `minSize` altında → `minSize` kazanır; üst sınırın üstünde →
  etkisiz).

### 2.2 Mevcut kodun yaptığı (bulgu)
- **[D]** (kodda okundu) Hacim boyut alanı `GradedSize` zarfıdır: `h(x) = min(hmax, min_s [h_s + α |x − s|_2])`, **bütün**
  yüzey düğümleri üzerinden, düz çizgi (Öklid) uzaklığıyla (`GradedSize::operator()`, kd-ağaçlı tam minimum; Gmsh boyut geri
  çağrısı `baseSize`, `dim == 3`). Düz çizgi katının / alan dışının içinden geçebilir; alan içi yol denetlenmez.
- **[D]** (kodda okundu) Kaynaklar yüzey ağının ikinci geçişinden hemen sonra, **BL'den önce** kurulur ("tet size field
  from surface mesh" bloğu): koordinat = duvar düğümü, boyut = düğüme bağlı yüzey kenarlarının ortalaması.
  `GradedSize` koordinatların kendi kopyasını tutar (`p`). BL aşaması düğümleri `gmsh::model::mesh::setNode` ile kapağa
  taşıdıktan sonra alan **yeniden kurulmuyordu**: çekirdek tetleri kaynakları eski duvar konumunda duran alanla
  üretiliyordu. (Ürün sahibinin bildirdiği durum dosya/işlev düzeyinde doğrulandı.)
- **[D]** (ölçüldü, swirler `new3ar`) Eski alanın kapak düğümlerindeki değeri / gerçek kapak teğet boyutu
  (`[SIZE] kap_kaynak_farki`, 20 062 kapak düğümü): p1 0.78, p10 0.90, **medyan 1.08**, p90 1.17, p99 1.28, maks 1.40;
  `(h_eski − h_kap)/L_b`: p10 −0.10, medyan 0.083, p90 0.16. Kutu+silindirde medyan 1.02, p90 1.15, maks 1.49.
- **[M]** Tek kaynaklı, duvar-normali, sıkıştırılmamış yerel örnek (birim testi; ağ geneli ölçüm değildir):
  `h_eski(kap) = h_s + (g − 1) T_BL`; 3 katman, `r = 1.2`, `t_N = 0.272 L_b` → `T_BL = 0.68755556 L_b`; `g = 1.2` ile fazlalık
  `0.13751111 L_b` (`h_s = L_b` için ≈ %13.75). Swirlerde ölçülen medyan fazlalık `0.083 L_b`: çok kaynak, değişen kapak
  boyutu ve içbükey bölgeler (oran < 1 olan düğümler) bunu değiştirir.
- **[D]** (ölçüldü) Tet üretici (Gmsh HXT) verilen hedeften uzun kenar üretir: iç düğümlerde ortalama kenar / hedef
  p10 1.31, **p50 1.43**, p90 1.55 (swirler; kutuda p50 1.44; L kanalda 1.44–1.45). En yakın sınır düğümüne düz uzaklığa göre
  gerçekleşen eğim 0.368, aynı düğümlerde hedef alanın eğimi 0.255, `α = 0.2` (`[SIZE] gerceklesen`).
- **[?]** `faceSizing uniform | graded` modlarında hacim alanı ilk yüzey geçişinin düğümlerinden (en yakın düğüm kuralı)
  gelir; `sizeSources cap` bu modlarda zarfı yenilemez (uyarı basılır). Bu modlar ölçülmedi.

### 2.3 Kaynak konumu düzeltmesi: `sizeSources wall | cap` **[P]**
`cap`: BL geometrisi kesinleştikten (sıkıştırma ve sonlandırma bitti) sonra zarf kaynakları gerçek çekirdek sınırından
yeniden kurulur: güncel (kapak) koordinatları ve kapağın **teğet** boyutu (düğüme bağlı sınır üçgeni kenarlarının güncel
ortalaması). BL'siz sınırlar, bölgesel sınırlar ve yerel boyutlar aynı kalır. BL ilk katman yüksekliği hiçbir yerde
çekirdek boyutu olarak kullanılmaz. Alanın hangi üretim aşamasına ait olduğu her koşuda yazılır
(`[SIZE] faz kaynaklar="…"`); `wall` seçiliyken BL etkinse eski alan sessizce kullanılmaz, uyarı satırı basılır
(`[SIZE] uyari hacim boyut alani BL-ONCESI …`). Varsayılan `wall` (bkz. §8).

### 2.4 Son BL katmanı → ilk çekirdek hücresi: `capStart` **[P]**
Her yüzey düğümü için BL sonrası kayıt (`CapData`, `main` içinde `capData`; `pm_sizehost.hpp`, `CapNode`): gerçek son
katman kalınlığı `tN` (isteğin değil, kurulan sütunun duvar-normali yüksekliği) ve yol boyunca uzunluğu `tNPath`, kapak
teğet boyutu `hCap`, kapak normali `normal` (çekirdeğe doğru) ve konum `pos`, kalan çekirdek aralığı `dCore` (kapak
normali boyunca karşı çekirdek sınırına ışın), kurulan / istenen katman sayısı, sıkıştırma oranı `compression`
(gerçekleşen / istenen toplam), sonlanma durumu `state`, başlangıç boyutu `hStart`, hangi terimle sınırlandığı.
Günlük özeti: `[BLCAP]`.

`capStart on` ile başlangıç boyutu:
`h_start = min(h_kap, capThicknessRatio × t_N, D_core / capGapCells)`, ardından `h_start ≥ max(t_N, minSize)`.
- Normal yöndeki geçiş uzunluğu ile izotrop tet kenarı ayrı değişkenlerdir: `h_core = t_N` dayatılmaz (alt sınır yalnız
  aşırı incelmeyi önler).
- `capThicknessRatio` (varsayılan 3) ve `capGapCells` (varsayılan 2) **ilk seçimlerdir**, referans sabiti değildir; 0 terimi
  kapatır. Swirlerde `h_kap/t_N` medyanı 3.67 (p10 3.41, p90 4.11) olduğundan oran 3 düğümlerin 16 003 / 20 062'sini
  sınırlar; aralık terimi 819 düğümü sınırlar (taramada §6).
- Yüzey ağı (kapak üçgenleri) değişmez; yalnız hacim hedefi küçülür.
- `capStart on` kapak kaynaklarını gerektirir: zarf modunda `sizeSources cap` yazılmasa da kaynaklar kapaktan
  yeniden kurulur (kayıtta `sizeSources: cap`).
- Dar aralık göstergesi (swirler, 20 009 düğüm): `D_core/h_kap` p1 1.11, p10 2.66, medyan 10.9; `D_core < h_kap`
  100 düğüm, `< 2 h_kap` 1236, `< 4 h_kap` 3223. (Yüzey boyutlandırma ajanı için girdi: kapak boyutu p10 / p50 / p90 =
  0.545 / 0.867 / 2.04, `t_N` 0.147 / 0.224 / 0.569 geometri birimi.)
- **[?]** Eğri CAD yüzü başına tek boyut kuralının dar kanalı ve geniş bölgeyi birlikte kapsayan yüzlerde ne kadar
  etkili olduğu burada ayrı ölçülmedi; yüzey boyutlandırması bu çalışmanın kapsamı dışında bırakıldı.

### 2.5 Yayılım seçenekleri: `sizeGrowth envelope | graph | source`
Üçü ayrı seçenektir, aynı yöntem sayılmaz.

| | envelope (mevcut) | graph (alternatif proje yöntemi) | source (doğrudan kaynak-uzaklığı, "3A") |
|---|---|---|---|
| Kural | `min_s [h_s + α‖x − s‖₂]`, bütün kaynaklar | `h(v) ← min(h(v), h(u) + α l_uv)`, çok kaynaklı en kısa yol | `h(v) ← min(h(v), h(s) + α‖x_v − x_s‖₂)`, `s` düğüme **atanmış** tek kaynak |
| Uzaklık | düz çizgi | taşıyıcı çizge kenarları toplamı (alan içi) | düz çizgi, kaynak koordinatından |
| Taşıyıcı | yok | gerekli | gerekli (atama tet komşuluğundan yayılır) |
| Eğim sınırı `α` | sağlanır | sağlanır (her kenarda) | **sağlanmaz** (atama değişen yerde sıçrama) |
| Sınıf | **[D]** kodda okundu | **[P]** | varlığı: ürün sahibince doğrulanmış olarak bildirildi; buradaki uygulama **[P]** |

- **graph [P]**: bütün düğümler başlangıç değeriyle kuyruğa girer (kaynak: kendi boyutu, diğer düğüm: üst sınırı);
  Dijkstra; her güncelleme yalnız küçültür. Sonuç `h(v) = min(h0(v), min_u h(u) + α l_uv)` denkleminin tek sabit
  noktasıdır: işlem sırasından ve düğüm numaralamasından bağımsızdır (testte bit düzeyinde aynı).
- **source [P uygulama]**: kaynak düğüm kendine atanır (`d = 0`, değişmez). Atama komşudan komşuya yayılır; uzaklık
  kaynak koordinatından hedef koordinatına doğrudan ölçülür (kenar toplanmaz). Atanmış kaynak yalnız
  `1.0404 d_yeni² < d_eski²` ise değişir (eşitlik değiştirmez); bu bir yakınlık-iyileşme koşuludur, `g` ile ilgisi yoktur.
  Sıra: atanmış kaynağa uzaklığın karesine göre öncelik kuyruğu (eşitlikte düğüm numarası). Ara aritmetik `double`.
  Aritmetik denetimler: `g_in = 1.2`, `h(s) = 0.5`, `d = 0, 1, 5` → 0.5, 0.7, 1.5; `h_mevcut = 1` ile sonuncu 1.
  - **[?]** Bunun referans swirlerdeki etkin dal olduğu, arayüzdeki büyüme değerinin `g_in` ile bire bir eşleştiği ve
    bütün boyutlandırma modlarının aynı formülü kullandığı kesinleşmemiştir.
  - **[D]** (ölçüldü) Sonuç zarfa eşit değildir: atama yakınlığa göre yapıldığından daha uzaktaki ince kaynak etkisizdir.
  - **[D]** (ölçüldü) Sonuç, eşit uzaklıktaki kaynakların geliş sırasına bağlıdır: simetrik kafeste koordinatları 1e-3 ile
    çarpmak 49 düğümde atamayı değiştirdi (en büyük bağıl boyut farkı 0.71); 2⁻¹⁰ ile (tam) ölçekleme ve düzensiz
    (oynatılmış) kafeste 1e-3 ölçekleme aynı sonucu verdi. Gerçek tet ağında tam eşitlik beklenmez; yine de yöntem birim
    değişimine karşı graph kadar sağlam değildir.
- **Depolama**: düğüm boyutunu tek duyarlıkta saklamak (`sizeStorage single`, uyumluluk denemesi) en çok 1.2e-7
  (graph, swirler) / 5.9e-8 (source) bağıl fark verdi. **[P]** Ürün `double` saklar.
- **Mod** `sizeFieldMode geometric | field` **[P]**: `geometric` → kaynaklar sınır / BL kapağı, bölgesel boyutlar
  (maxCellSize, bodySize, boi, boiBody) düğüm üst sınırı olarak birlikte uygulanır. `field` → mevcut boyut alanı taşıyıcı
  düğümlerinde değerlendirilir ve yalnız küçültülür; geri çağrı ayrıca mevcut alanın altında kalır (saf duvar-uzaklığı
  kuralıyla değiştirilmez; kullanıcının verdiği küçük boyut büyütülmez — testte gösterildi). Dar bölge (proximity)
  kısıtı ayrı hesaplanır: `capGapCells` terimi (§2.4).
- **[?]** Periyodik yama çiftleri taşıyıcı çizgesinde birbirine bağlanmıyor (zarf da bağlamıyordu).

### 2.6 Taşıyıcı (tasarım kararı) **[P]**
Tetler var olmadan çizge yoktur. Seçilen taşıyıcı: **çekirdeğin ilk tetrahedralizasyonu** — Gmsh, BL kapağı kesinleştikten
sonra çekirdeği mevcut zarf alanıyla bir kez örer; boyutlar bu ağın düğümlerinde yayılır; hacim ağı silinir
(`gmsh::model::mesh::clear`, yüzey kalır) ve yeni alanla yeniden örülür (iki geçişli şema).
- Gerekçe: zarf düz çizgi kullandığı için alan içi alandan hiçbir yerde büyük değildir; taşıyıcı her yerde nihai ağın
  gerektirdiği kadar incedir. Kenarlar ve tet içi doğrular alanın içindedir, karşı duvarın etkisi alan dışından taşınmaz.
- Çizge kenarları: tet kenarları + "yüz bağlantıları" (ortak yüzün karşı iki köşesi, aralarındaki doğru o yüzden geçiyorsa;
  doğru iki tetin içinde kalır). Swirlerde 186 657 tet kenarı + 130 156 yüz bağlantısı (`sizeFaceLinks`).
- Noktada değerlendirme: graph → içeren tetin köşeleri üzerinden `min(h_v + α|x − x_v|)`; source → köşe değerlerinin
  doğrusal ara değeri (yöntem yalnız düğüm değeri tanımlar). Tet dışı nokta: en yakın düğüm.
- Maliyet (swirler, `[SIZE] sure_…` ve zamanlayıcılar; beş koşu): ilk tet ağı 1.2–2.3 s, çizge + yayılım 0.3–0.75 s;
  ikinci tet üretimi zaten gereken üretimdir (1.1–2.3 s). Yani ≈ +1.5–3 s (16–30 s'lik koşuda). `sizeCarrierCoarsen > 1` taşıyıcıyı
  kabalaştırır (ölçülmedi).

## 3. Çizge uzaklığı – geometrik uzaklık hata analizi
Çizge uzaklığı ≥ alan içi geometrik uzaklık; bu yüzden `h_graph ≥ h_tam` (boyut hiçbir zaman olduğundan küçük çıkmaz,
kenar eğimi `α`'yı aşmaz). Ölçümler (`tests/cpp/size_tests.cpp`, "analysis" satırları; `α = 0.2`):

| Durum | Sonuç |
|---|---|
| Kutu 16³, bütün sınır düğümleri kaynak (x = 0 yüzü ince) | graph = zarf (0 / 4913 düğüm farklı); source / zarf ortalama 1.095, maks 2.67 (977 düğüm), source kenar eğimi 4.87 α'ya kadar (1535 kenar) |
| Kutu, ortada **tek** kaynak, düzenli Kuhn kafesi | çizge / düz uzaklık ortalama 1.280, maks 1.474; boyut oranı ortalama 1.211, maks 1.390 |
| aynı, oynatılmış kafes, yalnız tet kenarları | uzaklık ortalama 1.214, maks 1.707; boyut ortalama 1.161, maks 1.332 |
| aynı, oynatılmış kafes, yüz bağlantılarıyla | uzaklık ortalama 1.084, maks 1.407; boyut ortalama 1.063, maks 1.160 |
| Dar kanal (2.0 genişlikte iki yarık, 0.5 kalın katı duvar, ince taraf h 0.1, kaba taraf h 1.0) | kaba yarıkta 525 düğüm: **zarf** en küçük h 0.20, 525 düğümün hepsi kendi duvar boyutunun altında (karşı duvar katının içinden etkiyor); **graph** en küçük 1.00, 0 düğüm; **source** en küçük 1.00, 0 düğüm, ince kaynağa atanan 0 düğüm |
| Dirsek (L, 3.0 genişlik, kaynak bir uç yüzde), ikinci kolun içinde 700 düğüm | graph / tam alan-içi alan ortalama 1.017, maks 1.035; tam / zarf maks 1.39 (düz çizgi köşeyi kesiyor); tam / source maks 1.34 |
| Swirler, taşıyıcı 32 317 düğüm, aynı kaynaklar | graph / zarf: 9294 düğüm farklı, %5'ten fazla 837, p99 1.062, maks 1.162; source / zarf: 12 895 farklı, %5'ten fazla 7624, p99 1.51, maks 2.47; source / graph 0.918 … 2.39; kenar eğimi: zarf 1.0 α, graph 1.0 α, **source 7.06 α'ya kadar (34 306 kenar)** |
| Kutu+silindir, taşıyıcı 11 193 düğüm | graph / zarf: 42 farklı, maks 1.078; source / zarf: 276 farklı, maks 1.153; source kenar eğimi 1.91 α'ya kadar (273 kenar) |

Yorum sınırı: swirlerdeki graph / zarf farkı hem "düz çizgi alan dışından geçiyor" etkisini hem çizge ayrıklaştırma
hatasını içerir; ikisi bu ölçümde ayrılmadı. Tek noktasal kaynak en kötü durumdur; sınırın tamamı kaynak olduğunda hata
küçüktür (kutuda sıfır).

## 4. Gerçek hacim `V` ve komşuluk
- **[M]** `V_c = (1/3) Σ_f s_cf A_f·(c_f − r_c)`; `s = +1` sahip, `−1` komşu; `r_c` = hücrenin yüz merkezlerinin
  ortalaması. İşaretlidir: ters hücre `V ≤ 0` verir, mutlak değer alınmaz (testte ters küp −1).
- **[P]** Yüz merkezi ve alanı — hacim raporunda tek tanım (`pmv::faceCentreArea`): köşe ortalaması etrafında üçgen yelpazesi,
  `A_f = Σ t_i`, merkez `c_f` yelpaze ağırlık merkezlerinin **işaretli** yelpaze alanıyla (`sign(t_i·n)|t_i|`) ağırlıklı
  ortalaması. Bağımsız denetçinin (`tools/poly_denetim.py`) tanımıyla aynıdır.
- **[D]** (kodda okundu) Tutarsızlık listesi:
  1. İyileştirici, `checkQuality`, `QualityTracker`, BL birleşimi ve yazıcılar tek bir işlevi kullanır: `faceGeom`
     (**işaretsiz** `|t_i|` ağırlığı, OpenFOAM `primitiveMesh` formülü). Hacim raporu işaretli ağırlık kullanır. Fark yalnız
     içbükey yelpazeli yüzlerde vardır; her koşuda ölçülür (`[VOLRATIO] tanim …`): swirlerde 419 / 487 829 yüzün merkezi,
     364 / 101 955 hücrenin hacmi farklı, en büyük bağıl hacim farkı 1.86e-2. Nihai raporun `cell volume min/max` satırı
     (`report()`) `checkQuality` hacimlerini, `[VOLRATIO]` satırları işaretli tanımı kullanır.
  2. `tools/mesh_denetim.py` yüz merkezi olarak köşe ortalamasını kullanır (üçüncü bir tanım; denetçi bu tanımla farkı en çok
     4.4e-2 bağıl olarak raporluyor).
  3. BOI raporu hücre "merkezi" olarak yüz merkezlerinin ortalamasını kullanır (yalnız içeride/dışarıda sınaması için).
  `faceGeom` bu çalışmada değiştirilmedi (değişirse iyileştirici ve bütün ağlar değişir; eski modla bayt eşitliği bozulur).
- **[D]** (testte) Komşu: yalnız yüz paylaşan hücreler; sınır yüzleri atlanır (testte).
- Çapraz denetim: `new3ar` temel ağında backend `[VOLRATIO]` ile bağımsız denetçi aynı sonucu verdi — yüz başına R:
  p50 1.38994, p90 4.01174, p99 11.1723, p99.9 22.0844, maks 144.753; R > 3 / 5 / 10: 72 668 / 32 252 / 6 550; hücre başına SC
  p50 3.05466, p99 19.8868. BL / çekirdek ayrımındaki sayılar farklıdır, çünkü denetçi BL hücrelerini derinlikten çıkarır
  (70 809), backend üretim etiketini kullanır (68 388).

## 5. Komşu hacim geçişi ölçüsü
- **[M]** `R_ij = max(V_i/V_j, V_j/V_i) ≥ 1` (ortak yüz başına bir değer); `SC_i = max_j R_ij` (hücre başına bir değer).
  İkisi her raporda ayrı dağılım olarak verilir (`olcu=R_yuz`, `olcu=SC_hucre`).
- **[D]** (ürün sahibinin belgelenmiş davranış olarak bildirdiği) uyumluluk koruması: `V* = clamp(V, eps, DBL_MAX)`,
  `q = V_i*/V_j*`; `q < eps → DBL_MAX`, `q < 1 → 1/q`, aksi halde `q`; komşular üzerinden en büyük.
  Karşılaştırılabilir komşusu olmayan hücre uyumluluk için 0 döndürür ve ayrı sayılır (`komsusuz`); iyi geçiş sayılmaz,
  dağılıma girmez.
- **[P]** Koruma negatif hacmi geçerli yapmaz: `V ≤ 0` ayrı sayılır (`pozitif_olmayan`) ve fiziksel kalite denetiminde
  (`negative volumes`, `RESULT: MESH INVALID`) ayrı bir kesin hatadır.
- **[P]** `eps` birim ve ölçeğe bağlı bir parametredir (hacim); 1e-12 evrensel sabit olarak sunulmaz. Varsayılan:
  `1e-12 × ortalama hücre hacmi` (mm ve m modeli aynı kararı verir — testte); `volumeRatioEps <V>` ile verilebilir.
  Bağımsız denetçinin varsayılanı farklıdır (`1e-12 × köşegen³`); geçerli ağda sonuç aynıdır.
- **[M]** `SC^(1/3)` hacme dayalı eşdeğer uzunluk oranıdır (`SC_max_kupkok`), gerçek kenar oranı değildir.
  `h_eş = (6√2 V)^(1/3)` aynı hacimli düzgün dörtyüzlünün kenarıdır.
- **[M]** Aynı şeklin izotrop ölçeklenmesinde uzunluk oranı g → hacim oranı g³ (1.2 → 1.728; düzgün tet testi).
  **[P]** Bu, rastgele tet / poly komşuları arasında zorunlu hacim oranı olarak dayatılmaz. Sabit tabanlı prizmalarda hacim
  oranı kalınlık oranı r'dir (taban değişirse × taban alanı oranı), r³ değildir (testte 1.2).
- Rapor (her koşu): nihai rapor (iki satır), `[VOLRATIO]` satırları, kayıt JSON (`hacim_gecisi`): `V_min`, `V_max`, yüz
  başına R ve hücre başına SC için p50 / p90 / p95 / p99 / p99.9 / maks / ortalama, τ üstü ortak yüz sayısı, sabit raporlama
  eşikleri (1.728, 3, 5, 10, 20, 50 — sınır değil), en kötü 5 hücrenin kimliği; BL-BL, BL-core, core-core ayrı.
  Hücre kimlikleri yazılan ağın hücre kimlikleridir (yeniden numaralamadan sonra).
- **[D]** BL / çekirdek etiketi üretimden rapor aşamasına kadar taşınır (`cellIsBl`, yeniden numaralamayla birlikte
  permüte edilir). **[?]** `cellZones` yazılmıyor (çıktı dosya kümesi değişmedi).
- BL / çekirdek arayüzü (`[IFACE]`, kayıt `bl_cekirdek_arayuzu`): arayüz yüzü başına `d_n = |(c_core − c_BL)·n_kap|`,
  `d_t = |(c_core − c_BL) − ((c_core − c_BL)·n_kap) n_kap|`, `d_n/t_N` (`t_N = V_BL / A_f`, üst katman hücresinin gerçek
  ortalama kalınlığı), `d_t/h_kap` (`h_kap = 2√(A_f/π)`, poly kapak yüzünün eşdeğer çapı). Arayüzün arkasındaki çekirdek
  halkaları (1–4): hücre sayısı, V medyanı, halka içi ve sonraki halkaya R. Bu oranların "iyi" aralığı proje seçimidir **[?]**.

## 6. Ölçümler

### 6.1 Swirler (`run/new3ar.cfg`, 3 katman, aspectRatio) — deney sırası
Satırlar: `s0_base` temel (varsayılan ayarlar, `polyMesher_ref` ile bayt eşit); `s1_cap` yalnız `sizeSources cap`;
`s2_cap_start` + `capStart on` (oran 3, aralık 2); `s2_kT4`, `s2_kT2` yalnız kalınlık oranı 4 / 2; `s2_gap2`, `s2_gap3` yalnız
aralık hücresi 2 / 3; `s3_graph`, `s3_source` yayılım seçenekleri (kaynak = kapak); `s3_graph_field` graph + field modu;
`s4_scale085`, `s4_scale07` `sizeSources cap` + `volumeSizeScale`; `d_tau10`, `d_tau5` temel + `maxVolumeRatio`.
Kaynak-konumu düzeltmesi (s1) ile kaynak-seçimi yöntemi (s3) ayrı deneylerdir.

| Koşu | hücre | çekirdek hücresi | R tüm yüzler p50 / p90 / p99 / p99.9 / max | R core-core p50 / p90 / p99 / max | R BL-core p50 / p90 / p99 / max | R BL-BL p50 / p90 / p99 / max | SC hücre (tüm) p50 / p99 / max | SC çekirdek hücresi p50 / p99 |
|---|---|---|---|---|---|---|---|---|
| s0_base | 101955 | 33567 | 1.38994 / 4.01174 / 11.1723 / 22.0844 / 144.753 | 1.77695 / 6.29109 / 14.2068 / 144.753 | 2.4886 / 4.7693 / 9.49929 / 21.9988 | 1.20357 / 2.36225 / 4.51819 / 125.937 | 3.05466 / 19.8868 / 144.753 | 6.80076 / 30.4451 |
| s1_cap | 102546 | 34149 | 1.39186 / 3.942 / 10.3662 / 22.0841 / 201.807 | 1.76639 / 5.91152 / 13.2858 / 201.807 | 2.43954 / 4.69727 / 9.45952 / 28.172 | 1.20394 / 2.36024 / 4.52342 / 127.493 | 3.04106 / 19.6735 / 201.807 | 6.44501 / 29.0206 |
| s2_cap_start | 106419 | 38028 | 1.38743 / 3.53433 / 8.5111 / 16.6259 / 112.491 | 1.67137 / 4.83927 / 10.3211 / 107.626 | 2.34616 / 4.16935 / 7.70337 / 15.8662 | 1.20356 / 2.36042 / 4.51906 / 112.491 | 2.98732 / 15.3606 / 112.491 | 5.19525 / 20.4044 |
| s2_kT4 | 102999 | 34605 | 1.39053 / 3.87854 / 9.99499 / 20.6875 / 139.289 | 1.75053 / 5.77145 / 12.6228 / 139.289 | 2.42804 / 4.59465 / 8.99252 / 18.5003 | 1.20383 / 2.36424 / 4.5123 / 133.467 | 3.03888 / 18.7289 / 139.289 | 6.29246 / 27.4559 |
| s2_kT2 | 112082 | 43691 | 1.37329 / 3.13856 / 7.83058 / 15.1795 / 114.756 | 1.55952 / 3.9579 / 9.35569 / 107.626 | 2.16565 / 3.96643 / 7.21264 / 15.4185 | 1.20339 / 2.35878 / 4.51787 / 114.756 | 2.81714 / 14.1876 / 114.756 | 3.88038 / 17.9921 |
| s2_gap2 | 102815 | 34418 | 1.3901 / 3.89325 / 10.1783 / 21.6114 / 219.662 | 1.75401 / 5.82688 / 12.9458 / 219.662 | 2.41037 / 4.62822 / 9.34595 / 31.2534 | 1.20357 / 2.35947 / 4.51483 / 138.954 | 3.03359 / 19.3511 / 219.662 | 6.352 / 27.717 |
| s2_gap3 | 103280 | 34886 | 1.39112 / 3.82977 / 9.80835 / 20.0938 / 219.113 | 1.74263 / 5.64423 / 12.2999 / 219.113 | 2.37696 / 4.53954 / 8.98488 / 22.0027 | 1.20366 / 2.36375 / 4.50652 / 120.965 | 3.02788 / 18.5599 / 219.113 | 6.14799 / 25.7619 |
| s3_graph | 101124 | 32733 | 1.39462 / 4.09525 / 11.1748 / 23.7569 / 236.171 | 1.8271 / 6.42918 / 14.4576 / 236.171 | 2.46795 / 4.76586 / 9.75868 / 28.409 | 1.20344 / 2.36232 / 4.51121 / 112.891 | 3.07595 / 21.006 / 236.171 | 7.02211 / 31.7575 |
| s3_source | 100310 | 31919 | 1.39899 / 4.24314 / 11.3556 / 24.9721 / 205.301 | 1.90456 / 6.59794 / 15.1092 / 179.228 | 2.47957 / 4.76672 / 9.65852 / 37.1286 | 1.20368 / 2.36023 / 4.5033 / 205.301 | 3.11796 / 22.2291 / 205.301 | 7.25876 / 35.3306 |
| s3_graph_field | 102528 | 34140 | 1.39094 / 3.94451 / 10.3745 / 21.234 / 163.744 | 1.76828 / 5.97715 / 13.1332 / 163.744 | 2.45114 / 4.62271 / 9.10244 / 48.0602 | 1.20357 / 2.36227 / 4.51787 / 140.961 | 3.04147 / 19.2715 / 163.744 | 6.51716 / 28.8651 |
| s4_scale085 | 110782 | 42388 | 1.37015 / 3.2565 / 7.31297 / 15.0491 / 144.143 | 1.56731 / 4.0272 / 8.58642 / 85.05 | 2.25288 / 4.0795 / 7.86279 / 19.244 | 1.20351 / 2.36213 / 4.52157 / 144.143 | 2.85708 / 13.6435 / 144.143 | 4.28788 / 17.5272 |
| s4_scale07 | 125897 | 57503 | 1.32726 / 2.68426 / 5.42868 / 10.7695 / 176.98 | 1.40526 / 2.81428 / 5.8348 / 70.0346 | 2.10023 / 3.60985 / 6.43844 / 15.2037 | 1.20361 / 2.36054 / 4.51065 / 176.98 | 2.55711 / 10.0387 / 176.98 | 2.85487 / 11.5949 |
| d_tau10 | 101955 | 33567 | 1.38306 / 3.93334 / 9.39196 / 18.0818 / 138.187 | 1.73845 / 5.91215 / 9.95736 / 138.187 | 2.63597 / 4.98935 / 9.8225 / 21.9988 | 1.20357 / 2.36225 / 4.51819 / 125.937 | 3.08613 / 15.5536 / 138.187 | 6.53538 / 23.2229 |
| d_tau5 | 101955 | 33567 | 1.38134 / 3.6249 / 8.15376 / 18.6461 / 144.753 | 1.71572 / 4.48709 / 10.0959 / 144.753 | 3.03119 / 5.77721 / 11.7622 / 21.9988 | 1.20357 / 2.36225 / 4.51819 / 125.937 | 3.19529 / 16.2312 / 144.753 | 4.86108 / 24.9447 |

| Koşu | hücre | halka 1→2 R p50 / p90 | d_n/t_N p50 (p10–p90) | d_t/h_kap p50 (p10–p90) | non-ortho max | skewness max | OQ min / <0.10 / <0.25 | h_gerçek/h_hedef p50 | eğim gerçek / hedef alan | V_min / V_max | süre s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| s0_base | 101955 | 5.0752 / 10.5374 | 1.7635 (1.2579–2.4749) | 0.0678 (0.0248–0.2406) | 65.08 | 3.277 | 0.2000 / 0 / 615 | 1.4316 | 0.3681 / 0.2548 | 0.000346496893 / 1917.18999 | 18.2 |
| s1_cap | 102546 | 4.8219 / 9.5596 | 1.7353 (1.2546–2.4379) | 0.0661 (0.0238–0.2377) | 68.17 | 3.161 | 0.1581 / 0 / 646 | 1.4333 | 0.3742 / 0.2579 | 0.000362893601 / 1908.60815 | 25.4 |
| s2_cap_start | 106419 | 3.9490 / 7.6835 | 1.6902 (1.2548–2.2852) | 0.0650 (0.0232–0.2356) | 66.95 | 3.190 | 0.2000 / 0 / 609 | 1.4495 | 0.3707 / 0.2579 | 0.000349523092 / 1869.39849 | 17.6 |
| s2_kT4 | 102999 | 4.7025 / 9.1948 | 1.7310 (1.2554–2.4062) | 0.0661 (0.0238–0.2390) | 65.09 | 3.350 | 0.2000 / 0 / 653 | 1.4337 | 0.3739 / 0.2579 | 0.000341918052 / 1879.04944 | 14.9 |
| s2_kT2 | 112082 | 3.0078 / 6.9003 | 1.6068 (1.2472–2.2130) | 0.0642 (0.0219–0.2353) | 66.64 | 3.395 | 0.2000 / 0 / 581 | 1.4698 | 0.4629 / 0.3174 | 0.000463937521 / 1472.96501 | 22.1 |
| s2_gap2 | 102815 | 4.7212 / 9.3543 | 1.7244 (1.2541–2.4131) | 0.0660 (0.0239–0.2406) | 67.23 | 3.313 | 0.2000 / 0 / 612 | 1.4353 | 0.3760 / 0.2591 | 0.000383769187 / 1812.90185 | 16.4 |
| s2_gap3 | 103280 | 4.5421 / 8.9592 | 1.7077 (1.2547–2.3955) | 0.0662 (0.0238–0.2381) | 65.01 | 3.064 | 0.2000 / 0 / 620 | 1.4399 | 0.3864 / 0.2659 | 0.000356889761 / 1879.04341 | 22.3 |
| s3_graph | 101124 | 5.1289 / 10.4526 | 1.7503 (1.2526–2.4707) | 0.0681 (0.0245–0.2414) | 65.06 | 3.282 | 0.2000 / 0 / 612 | 1.4335 | 0.3939 / 0.2714 | 0.000375109441 / 1889.54373 | 25.8 |
| s3_source | 100310 | 5.2720 / 10.5367 | 1.7570 (1.2499–2.4559) | 0.0678 (0.0247–0.2424) | 64.90 | 2.981 | 0.2000 / 0 / 680 | 1.4237 | 0.3994 / 0.2710 | 0.000425465841 / 1948.67078 | 27.3 |
| s3_graph_field | 102528 | 4.8442 / 9.6408 | 1.7377 (1.2521–2.4232) | 0.0666 (0.0241–0.2392) | 64.95 | 3.363 | 0.2000 / 0 / 635 | 1.4350 | 0.3739 / 0.2589 | 0.000322363521 / 1816.55156 | 26.7 |
| s4_scale085 | 110782 | 3.4209 / 6.2687 | 1.6458 (1.2483–2.2234) | 0.0614 (0.0214–0.2384) | 65.00 | 3.262 | 0.2000 / 0 / 615 | 1.4553 | 0.4075 / 0.2802 | 0.000392575725 / 1192.22938 | 24.5 |
| s4_scale07 | 125897 | 2.4989 / 4.4245 | 1.5739 (1.2429–2.0631) | 0.0593 (0.0202–0.2336) | 68.36 | 3.212 | 0.2000 / 0 / 601 | 1.4674 | 0.3288 / 0.2280 | 0.000471246051 / 791.88772 | 18.3 |
| d_tau10 | 101955 | 4.8303 / 9.0558 | 1.8408 (1.2892–2.5601) | 0.0677 (0.0244–0.2476) | 65.10 | 3.277 | 0.2000 / 0 / 626 | 1.4316 | 0.3681 / 0.2548 | 0.000346496893 / 1820.29912 | 21.2 |
| d_tau5 | 101955 | 3.7286 / 6.7264 | 2.0507 (1.3451–2.8692) | 0.0722 (0.0246–0.2550) | 65.10 | 3.277 | 0.2000 / 0 / 614 | 1.4316 | 0.3681 / 0.2548 | 0.000346496893 / 1781.11754 | 22.1 |

Okuma:
- **Yalnız kapak kaynakları (s1)**: hücre +%0.6; core-core R p90 6.29 → 5.91, halka 1→2 R medyanı 5.08 → 4.82. Kötüleşenler:
  en büyük R 144.8 → 201.8, non-orthogonality maks 65.08 → 68.17, orthogonal quality min 0.2000 → 0.1581 (cila hedefe
  ulaşmadı), checkMesh "low quality face tets" 684 → 751, "small volume ratio" yüzleri 9 → 16. BL kalınlığı değişmedi.
- **+ başlangıç kontrolü (s2, oran 3 / aralık 2)**: hücre +%4.4; core-core R p90 6.29 → 4.84, p99 14.2 → 10.3; BL-core R p90
  4.77 → 4.17; çekirdek hücresi SC medyanı 6.80 → 5.20; halka 1→2 R medyanı 5.08 → 3.95; `d_n/t_N` medyanı 1.76 → 1.69;
  OQ min 0.2000 (aynı); non-ortho maks 65.08 → 66.95; checkMesh face tets 684 → 815, small volume ratio yüzleri 9 → 2.
- **Parametre taraması**: kalınlık oranı 4 → +%1.0 hücre (R core-core p90 5.77), 3 → +%4.4 (4.84), 2 → +%9.9 (3.96); yalnız
  aralık terimi 2 / 3 → +%0.8 / +%1.3 hücre, etkisi küçük (5.83 / 5.64) ve en büyük R 219'a çıkıyor.
- **Benzer hücre bütçesinde**: `s2_kT2` (112 082 hücre) ile `s4_scale085` (110 782 hücre) benzer sonuç verir (core-core R p90
  3.96 / 4.03; çekirdek SC medyanı 3.88 / 4.29; halka 1→2 3.01 / 3.42). Yani kazancın büyük kısmı hücre sayısı artışıyla
  birlikte gelir; kapak kontrolü aynı bütçede arayüze biraz daha yakın çalışır.
- **`volumeSizeScale 0.7`** (hedef × 0.7 ≈ ölçülen 1.43 aşımının tersi): hücre +%23.5; core-core R p90 2.81, çekirdek SC
  medyanı 2.85; non-ortho maks 68.36.
- **Yayılım seçenekleri (s3)**: graph ve source bu geometride dağılımı iyileştirmedi (core-core R p90 6.43 / 6.60, çekirdek SC
  medyanı 7.02 / 7.26, en büyük R 236 / 205; hücre −%0.8 / −%1.6). Zarfın "neden" olduğu sonucu buradan çıkarılamaz;
  yöntemler farklı alan üretiyor (§3) ama swirlerde hacim geçişi ölçüleri zarfla aynı düzeyde kalıyor.
- **Olası etkiler (kanıtlanmış neden değil)**: ölçülen iki olgu var — (i) arayüzün arkasındaki birinci çekirdek halkasından
  ikinciye R medyanı 5.08, halka içinde 1.33–1.60; (ii) tet üretici hedefin 1.43 katı kenar üretiyor. Dual ağda sınır
  düğümü hücresinin yarım hücre olması ve (ii) bu sıçramayla uyumludur; hangisinin ne kadar pay taşıdığı ayrı deneyle
  ölçülmedi.
- **BL kalınlığı** (`tools/bl_olcum.py`, swirler_wall): toplam medyan 0.46261 / 0.46253 / 0.46398 mm, ilk yükseklik medyanı
  0.12691 / 0.12703 / 0.12708 mm (s0 / s1 / s2): hacim oranını düşürmek için BL inceltilmedi.
- **checkMesh (OpenFOAM v1912)**: üç koşu da "Failed 3 mesh checks" (face tets, concave cells, small volume ratio faces) —
  temel ağ da öyle; yukarıdaki sayılar dışında fark yok.

### 6.2 Kutu+silindir (`run/kutu.cfg`) ve 4 katmanlı swirler (`run/new4.cfg`)
| Koşu | hücre | çekirdek hücresi | R tüm yüzler p50 / p90 / p99 / p99.9 / max | R core-core p50 / p90 / p99 / max | R BL-core p50 / p90 / p99 / max | R BL-BL p50 / p90 / p99 / max | SC hücre (tüm) p50 / p99 / max | SC çekirdek hücresi p50 / p99 |
|---|---|---|---|---|---|---|---|---|
| k0_base | 28242 | 11193 | 1.185 / 2.73536 / 5.23952 / 8.7845 / 17.8626 | 1.30178 / 3.36334 / 6.14277 / 17.8626 | 2.16904 / 3.08145 / 3.94121 / 5.55262 | 1.06354 / 1.71929 / 3.11191 / 5.06779 | 2.27227 / 8.44921 / 17.8626 | 3.47167 / 10.3621 |
| k1_cap | 28248 | 11199 | 1.18492 / 2.73481 / 5.24509 / 8.70561 / 18.1786 | 1.30244 / 3.36684 / 6.15174 / 18.1786 | 2.16004 / 3.07224 / 3.9043 / 6.2994 | 1.06354 / 1.71929 / 3.11191 / 5.06779 | 2.26991 / 8.37608 / 18.1786 | 3.47154 / 10.1452 |
| k2_cap_start | 28308 | 11259 | 1.18618 / 2.72009 / 5.13805 / 8.44832 / 35.8351 | 1.30697 / 3.34896 / 6.04 / 35.8351 | 2.14903 / 2.9862 / 3.73175 / 5.49248 | 1.06346 / 1.71929 / 3.11451 / 5.06779 | 2.26964 / 8.15561 / 35.8351 | 3.47462 / 9.75372 |
| k3_graph | 28251 | 11202 | 1.18454 / 2.73902 / 5.22344 / 8.81357 / 19.438 | 1.30029 / 3.36717 / 6.11674 / 19.438 | 2.15792 / 3.06048 / 3.9076 / 5.53553 | 1.0635 / 1.71929 / 3.11191 / 5.06779 | 2.2697 / 8.47987 / 19.438 | 3.47368 / 10.3811 |
| k3_source | 28279 | 11230 | 1.18552 / 2.73582 / 5.21385 / 8.6137 / 17.1899 | 1.30439 / 3.36708 / 6.10448 / 17.1899 | 2.14934 / 3.04506 / 3.86505 / 6.2994 | 1.06352 / 1.71929 / 3.11191 / 5.06779 | 2.26583 / 8.24471 / 17.1899 | 3.47783 / 10.362 |
| n4_base | 123862 | 32566 | 1.33341 / 3.66931 / 11.0142 / 21.9826 / 224.229 | 1.79924 / 6.46092 / 14.9544 / 224.229 | 2.49551 / 4.8208 / 9.47756 / 72.8659 | 1.20386 / 2.35904 / 4.57566 / 105.085 | 2.86405 / 20.1204 / 224.229 | 6.93324 / 31.1688 |
| n4_cap_start | 128673 | 37377 | 1.33667 / 3.31291 / 8.25946 / 17.3724 / 121.32 | 1.68149 / 4.80997 / 10.5493 / 121.32 | 2.32883 / 4.20839 / 7.58645 / 59.824 | 1.20359 / 2.35469 / 4.57479 / 103.431 | 2.81722 / 15.6392 / 121.32 | 5.16115 / 21.878 |

| Koşu | hücre | halka 1→2 R p50 / p90 | d_n/t_N p50 (p10–p90) | d_t/h_kap p50 (p10–p90) | non-ortho max | skewness max | OQ min / <0.10 / <0.25 | h_gerçek/h_hedef p50 | eğim gerçek / hedef alan | V_min / V_max | süre s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| k0_base | 28242 | 3.1145 / 4.7902 | 1.6131 (1.2630–1.9638) | 0.0517 (0.0193–0.1735) | 64.69 | 2.085 | 0.2325 / 0 / 9 | 1.4414 | 0.0000 / 0.0000 | 0.0154340389 / 2.90034891 | 1.3 |
| k1_cap | 28248 | 3.1211 / 4.7917 | 1.6105 (1.2643–1.9636) | 0.0517 (0.0192–0.1736) | 64.69 | 2.085 | 0.2325 / 0 / 9 | 1.4421 | 0.5462 / 0.0811 | 0.0154340389 / 2.83737559 | 1.3 |
| k2_cap_start | 28308 | 3.0948 / 4.7200 | 1.6046 (1.2667–1.9394) | 0.0521 (0.0196–0.1737) | 64.69 | 2.085 | 0.2325 / 0 / 9 | 1.4413 | 0.3497 / 0.0989 | 0.0154340389 / 3.0027969 | 1.3 |
| k3_graph | 28251 | 3.1219 / 4.7831 | 1.6093 (1.2650–1.9558) | 0.0518 (0.0192–0.1737) | 64.69 | 2.085 | 0.2325 / 0 / 9 | 1.4417 | 0.4007 / 0.0192 | 0.0154340389 / 2.90034891 | 1.7 |
| k3_source | 28279 | 3.1163 / 4.7905 | 1.6040 (1.2657–1.9510) | 0.0519 (0.0192–0.1737) | 64.69 | 2.085 | 0.2325 / 0 / 9 | - | - / - | 0.0154340389 / 2.90034891 | 1.7 |
| n4_base | 123862 | 5.1695 / 10.9681 | 1.7669 (1.2405–2.5111) | 0.0702 (0.0258–0.2539) | 69.40 | 3.399 | 0.0473 / 3 / 1079 | 1.4301 | 0.3712 / 0.2547 | 0.000341042759 / 1804.1783 | 22.0 |
| n4_cap_start | 128673 | 3.8575 / 7.7425 | 1.6813 (1.2332–2.3029) | 0.0660 (0.0234–0.2475) | 65.02 | 3.396 | 0.1990 / 0 / 1071 | 1.4509 | 0.3807 / 0.2646 | 0.000329756886 / 1871.1316 | 23.4 |

- Kutu+silindirde boyut hemen her yerde doymuş olduğundan (tek boyut) seçenekler arasında fark küçüktür; `capStart`
  en büyük R'yi 17.9 → 35.8 yapmıştır (tek hücre çifti).
- `new4`: temel ağda orthogonal quality min 0.047 (3 hücre < 0.10), non-ortho maks 69.40; `sizeSources cap + capStart on` ile
  min 0.199 (0 hücre < 0.10), non-ortho maks 65.02, hücre +%3.9, core-core R p90 6.46 → 4.81. Tek geometri, tek koşu.

### 6.3 Referans ağ ile karşılaştırma — iki FARKLI ağ, hedef değildir
Referans sayılar ürün sahibinin verdiği ölçümlerdir (`swirler_poly_bl3.msh.h5`, 231 300 hücre, 1 178 038 iç yüz; tek
poly bölgesi, BL / çekirdek etiketi yok); bağımsız denetçi bunları yeniden üretmiştir. Bizim sütun `s0_base` (101 955
hücre, 463 774 iç yüz). Tanımlar aynıdır. Yüzey ayarları da farklıdır (ör. eğrilik açısı); aynı büyüme oranı aynı
başlangıç boyutu anlamına gelmez.

| Ölçü | Referans ağ | Bizim swirler (temel) | + cap + capStart |
|---|---|---|---|
| Yüz başına R: medyan | 1.3570 | 1.3899 | 1.3874 |
| ortalama | 1.6210 | 2.1580 | — |
| p90 | 2.4039 | 4.0117 | 3.5343 |
| p95 | 2.9165 | 5.9769 | — |
| p99 | 4.7383 | 11.172 | 8.5111 |
| p99.9 | 12.313 | 22.084 | 16.626 |
| maks | 160.58 | 144.75 | 112.49 |
| R > 1.728 yüz (oran) | 315 710 (%26.8) | 168 647 (%36.4) | — |
| R > 3 | 52 604 (%4.47) | 72 668 (%15.7) | — |
| R > 5 | 10 570 (%0.90) | 32 252 (%6.95) | — |
| R > 10 | 2 396 (%0.20) | 6 550 (%1.41) | — |
| R > 20 | 385 | 628 | — |
| R > 50 | 60 | 78 | — |
| Hücre başına SC: medyan | 2.3103 | 3.0547 | 2.9873 |
| p99 | 10.908 | 19.887 | 15.361 |
| maks | 160.58 | 144.75 | 112.49 |

Referansta R > 3 olan 52 604 yüz, kayıtlı `max-growth = 3` ayarının nihai ağda genel bir hacim oranı sınırı olmadığını
gösterir; bundan τ'nun ne olduğu çıkarılmaz ve 160.575 τ olarak kullanılmaz. Referans dağılımı bütün iç yüzleri kapsar;
swirler kanalına ya da BL-çekirdek arayüzüne özgü değildir.

## 7. Aşırı hacim geçişinin yerel iyileştirmesi (`maxVolumeRatio <τ>`) **[P]**
- τ kullanıcı sınırıdır; `g`, `g³` ya da kayıtlı herhangi bir büyüme sayısına bağlanmaz. **Varsayılan: kapalı (yalnız
  rapor)**; bir varsayılan τ seçilmedi (aşağıdaki ölçümler tek bir geometridendir ve yan etki gösterir).
- Aday mantığı: dış kapı `SC_i ≥ τ` (eşitlik geçer); iç kapı `V_i < V_j` ve `V_j/V_i > τ` (eşitlik geçmez) → **küçük**
  hücre tarafı adaydır. Komşu süzgeci aynı bölgede çalışır ve prizma (BL) hücrelerini dışlar; BL-BL ve BL-core geçişleri
  yalnız raporlanır. Eşitlik durumu testte: V = 1, 3, 9 → aday yok; 9.0000001 → yalnız 3 hacimli hücre.
- **Uygulanan**: nokta taşıma ile yerel yeniden boyutlandırma. Adayın sınırı aşan her ortak yüzü, normali boyunca büyük
  komşunun içine kaydırılır (`R = 0.9 τ` için gereken hacim `dV = (V_j − tV_i)/(1 + t)`, kayma `adım × dV / A`, yüzün
  `√A`'sının 0.25'i ile sınırlı). Topoloji değişmez. Sınır noktaları ve prizma hücrelerinin bütün noktaları sabittir
  (BL koruması, geometrik sınıra uyum); toplam hacim yapı gereği korunur ve ayrıca denetlenir.
- **Önce birleştirme** (`volumeRatioMerge on`, varsayılan; yalnız `maxVolumeRatio` açıkken): sınırı aşan küçük çekirdek
  hücre, en çok alanı paylaştığı uygun komşusuna katılır. Koşullar: birleşim tek ve basit kapalı bir yüzey; bütün
  yüzlerinde piramitler geçerli; açı, çarpıklık ve ara değer ağırlığı sınır içinde ya da öncekinden kötü değil. Her tur
  bütün ağda denetlenir, zarar veren birleşmeler ayıklanıp tur yinelenir. Katman hücresi birleştirilmez.
- **Uygulanmayan**: boşluğun yeniden örülmesi, hücre bölme, nokta ekleme / silme, tet düzeyinde yerel
  inceltme ve aşamaların yeniden koşturulması; BL-core arayüzü için yerel hedef (birleştirmeden sonraki adıma bırakıldı).
- Her tur adaydır; şu koşullarda tutulur: bütün hacimler pozitif; toplam hacim korunmuş (1e-9 bağıl); τ üstü aynı-bölge
  yüz sayısı düşmüş (eşitse aşım toplamı düşmüş); kalite kapısı: hiçbir hücre `optimizeMargin × sınır` (ya da ağ zaten daha
  kötüyse mevcut en kötü değer) ötesine geçmemiş, orthogonal quality `min(önceki min, 0.2)` altına inmemiş, face-tet sayısı
  cila kuralını aşmamış, ters hacim / piramit ve açık hücre yok. Kapı reddederse bozulan hücrelerin noktaları dondurulur ve
  tur onlarsız yinelenir (yerel geri alma); liste boşsa bütün tur geri alınır ve adım yarılanır. Geri alma birim testinde
  bit düzeyinde.
- Günlük: kullanılan τ ve ilgili hücrelerin önceki / sonraki durumu birlikte yazılır (`[VOLRATIO] iyilestirme …`,
  kayıt `hacim_gecisi_iyilestirme`).
- Ölçüm (swirler, temel ağ üzerinde):

| τ | aday önce → sonra | core-core τ üstü yüz | işlenen hücrelerde SC (çekirdek komşu) p50 / p90 | BL-core τ üstü yüz | d_n/t_N medyanı | non-ortho maks | OQ min | süre |
|---|---|---|---|---|---|---|---|---|
| 10 | 5119 → 1510 | 6141 → 1809 | 12.52 / 20.01 → 9.58 / 15.02 | 184 → 214 | 1.76 → 1.84 | 65.08 → 65.10 | 0.2000 → 0.2000 | +≈7 s |
| 5 | 15 856 → 8757 | 28 694 → 12 561 | 8.31 / 14.55 → 5.31 / 10.19 | **1981 → 3573** | 1.76 → 2.05 | 65.08 → 65.10 | 0.2000 → 0.2000 | +≈7 s |

- Kalanlar ve nedeni: τ = 10'da 1510, τ = 5'te 8757 aday kalır; hepsinin hareketli noktası vardır, yani kalite kapısı,
  adım sınırı ve tur sayısı (8) tarafından durdurulmuşlardır. En büyük SC neredeyse değişmez (144.75 → 138.19 / 144.75).
- **Yan etki**: büyüyen birinci halka çekirdek hücreleri BL üst katman hücresine göre büyür — BL-core τ üstü yüz sayısı
  artar ve `d_n/t_N` kötüleşir. Yerel sayılardaki iyileşme genel bir güvence değildir.

- **Bütün turların geri alınması (düzeltildi):** ağın en düşük orthogonal quality değeri eksi olunca taban
  `min × (1 − 1e-9)` o değerin üstünde kalıyordu; en kötü hücre kendisi hiç oynamasa da her turu reddettiriyordu
  (Tur 12 ve CRM'de 36 turun 36'sı). Ayrıca başta geçersiz olan hücreler artık ret nedeni değil; buna karşılık
  kullanıcı sınırı içindeki hiçbir hücre sınır dışına çıkamaz.
- Ölçüm (Tur 12, MiMesh, τ = 20, son ağ): önce ve sonra

  | ölçü | önce | sonra |
  |---|---|---|
  | R > 20 yüz, tümü | 995 | 506 |
  | R > 20 yüz, çekirdek-çekirdek | 722 | 242 |
  | R > 20 yüz, katman-çekirdek | 91 | 77 |
  | en büyük R | 325 | 162 |
  | R > 50 yüz, tümü | 197 | 57 |
  | ara değer ağırlığı < 0,05 olan yüz | 67 | 46 |
  | içbükey hücre | 86.455 | 86.485 |
  | hücre | 916.409 | 916.231 |

## 8. Varsayılanlar ve gerekçe
Varsayılan ayarlarda ağ dosyaları (`points`, `faces`, `owner`, `neighbour`, `boundary`, Fluent `.msh`) `polyMesher_ref`
ile bayt bayt aynıdır (kutu+silindir, swirler `new3ar` ve `new4`, periyodik sektör; seri derleme ve OpenMP 1 / 2 / 4
iş parçacığı). Varsayılanla değişen: yeni günlük satırları (`[SIZE]`, `[BLCAP]`, `[VOLRATIO]`, `[IFACE]`), kayıt JSON'a
eklenen bloklar, `growthRate < 1` hatası, `1 ≤ growthRate < 1.01` davranışı.

| Anahtar | Varsayılan | Neden |
|---|---|---|
| `sizeGrowth` | `envelope` | graph / source swirlerde hacim geçişini iyileştirmedi; source eğim sınırını sağlamıyor; taşıyıcı +≈2 s |
| `sizeSources` | `wall` (eski davranış, uyarı satırıyla) | `cap` doğru kaynak konumudur ama tek başına karışık sonuç verdi (OQ min 0.200 → 0.158, non-ortho 65.1 → 68.2); yüzey ajanı aynı kod üzerinde çalışacak. Öneri: `capStart` ile birlikte açmak ve kabul takımını o varsayılanla yeniden koşturmak |
| `capStart` | `off` | ilk parametre seçimi (3 / 2) hücreyi %4.4 artırıyor; iki swirler koşusu dışında doğrulanmadı |
| `volumeSizeScale` | 1 | hücre sayısını doğrudan artırır |
| `maxVolumeRatio` | `off` | BL-core arayüzünde yan etki (§7) |
| `volumeRatioMerge` | `on` | yalnız `maxVolumeRatio` ile etkin; `off` eski davranış (yalnız nokta taşıma) |

Yeni modlar da iş parçacığı sayısından bağımsızdır: `sizeSources cap + capStart on + sizeGrowth graph + maxVolumeRatio 10`
seri = OpenMP 1 / 2 / 4; `sizeGrowth source` seri = OpenMP 4; `sizeSources cap + capStart on` seri = OpenMP 2; aynı koşu
iki kez → aynı dosyalar (`tetThreads 1`).

## 9. Referans swirler vakasının kayıtlı ayarları — KESİNLEŞMEYEN **[?]**
Bunlar ayar anahtarlarıdır, ölçüm değildir:
volume fill: polyhedra; cell-size growth 1.2; max-growth 3; max-cell-size 25.30755312129934; max-cell-size-factor 2;
poly mesh-type 0; poly/remesh? true; poly/remesh-target-skew 0.99; poly/remesh-front-extensions 3;
poly/remesh-global-extensions 3; poly/remesh-smooth-tries 5.
- "Her komşu hacim oranı ≤ 3" sonucu çıkarılmaz (referans ağda 52 604 yüz 3'ü aşıyor).
- `max-cell-size` 25.3 mm kenar uzunluğu olarak etiketlenmez (birimi / anlamı açık).
- `mesh-type 0`'ın neye karşılık geldiğine karar verilmez.
- 0.99 bir skew hedefidir; τ olarak kullanılmaz. Remesh'in genel olarak açık olması özel hacim-oranı yordamının çalıştığını
  kanıtlamaz.
- `cell-size growth 1.2` ↔ `growthRate`, `max-growth 3` ↔ `maxVolumeRatio` eşlemesi yapılmamıştır.

## 10. Sınırlar ve açık noktalar
1. Tet üretici hedefin ≈ 1.43 katı kenar üretir; hedef alan ne kadar doğru olursa olsun gerçekleşen uzunluk büyümesi
   hedeften büyüktür (0.37'ye karşı 0.2). `volumeSizeScale` bunu ölçekler, düzeltmez.
2. Birinci çekirdek halkası → ikinci halka sıçraması (R medyanı ≈ 5) en büyük core-core kaynağıdır; boyut alanıyla
   yalnız kısmen azalır (3.9 – 3.0, hücre artışıyla).
3. `faceSizing uniform | graded` ile `sizeSources cap` zarfı yenilemez.
4. Periyodik çiftler taşıyıcıda bağlı değil; periyodik + katman vakaları (legacy BL) `capStart` kullanmaz (kapak verisi
   yalnız BL-first).
5. Yerel iyileştirme topoloji değiştirmez; kalan adaylar ve BL-core yan etkisi §7.
6. `cellZones` yazılmıyor; BL / çekirdek etiketi ve kapak verisi bellekte (`cellIsBl`, `capData`) ve günlük / kayıtta.
7. Kabul takımı yalnız varsayılan ayarlarla koşturuldu.

## 11. Anahtar sözcükler

| Anahtar | Varsayılan | Açıklama |
|---|---|---|
| `growthRate <g>` | 1.2 | hedef uzunluğun büyümesi, `g ≥ 1` (1 = sabit boyut) |
| `sizeGrowth envelope\|graph\|source` | envelope | yayılım yöntemi (§2.5) |
| `sizeFieldMode geometric\|field` | geometric | graph / source için mod |
| `sizeSources wall\|cap` | wall | zarf kaynakları: BL öncesi yüzey / BL sonrası çekirdek sınırı |
| `capStart on\|off` | off | kapak başlangıç kontrolü |
| `capThicknessRatio <k>` | 3 | `h_start ≤ k t_N` (0 = kapalı) |
| `capGapCells <n>` | 2 | `h_start ≤ D_core / n` (0 = kapalı) |
| `volumeSizeScale <f>` | 1 | tet üreticisine verilen hacim hedefinin çarpanı, (0, 1] |
| `sizeStorage double\|single` | double | taşıyıcı düğüm boyutunun saklanma duyarlığı (deneme) |
| `sizeCarrierCoarsen <f>` | 1 | taşıyıcı ağın kabalaştırma çarpanı (≥ 1) |
| `sizeFaceLinks on\|off` | on | taşıyıcı çizgesinde yüz bağlantıları |
| `sizeCompare on\|off` | off | zarf / graph / source farklarını taşıyıcı düğümlerinde yazdır |
| `maxVolumeRatio <τ>\|off` | off | komşu hacim oranı sınırı, τ > 1 (0 / off = yalnız rapor) |
| `volumeRatioSweeps <n>` | 8 | yerel iyileştirme tur sayısı |
| `volumeRatioEps <V>` | 1e-12 × ortalama hücre hacmi | oran korumasının eps'i (geometri birimi³) |

## 12. Arayüz (GUI) için gerekenler
Üç ayrı denetim:

| Arayüz denetimi | cfg anahtarı | Not |
|---|---|---|
| "Uzunluk büyüme oranı" | `growthRate <g>` | `g ≥ 1`; 1'in altı backend hatası |
| "Komşu hacim oranı sınırı" | `maxVolumeRatio <τ>` ya da `maxVolumeRatio off` | τ > 1; boş / kapalı = yalnız rapor |
| BL kalınlık büyümesi (mevcut) | `layers n <N> growth <r> …` | değişmedi |

İsteğe bağlı gelişmiş seçenekler: `sizeGrowth`, `sizeFieldMode`, `sizeSources`, `capStart`, `capThicknessRatio`,
`capGapCells`, `volumeSizeScale`.

Okunacak günlük satırları (hepsi satır başında, `anahtar=değer` biçiminde; mevcut `[STAGE]`, `[BL]`, `[TETQ]`, `[POLYQ]`,
`[RECORD]`, `[1]`..`[7]`, `RESULT:` biçimleri değişmedi):
- `[SIZE] yontem=… mod=… g=… alpha=…` (+ taşıyıcı varsa `tasiyici_dugum`, `tasiyici_tet`, `kaynak`, `sure_tasiyici_s`,
  `sure_yayilim_s`); `[SIZE] faz kaynaklar="…"`; `[SIZE] uyari …`; `[SIZE] celiski …`;
  `[SIZE] gerceklesen ic_dugum=… h_gercek/h_hedef p10=… p50=… p90=… max=… | … egim_gercek=… egim_hedef_alan=… alpha=…`;
  `[SIZE] gerceklesen_dilim d/h0=[a,b) n=… h_gercek_p50=… h_hedef_p50=…`; `[SIZE] kap_kaynak_farki …`;
  `[SIZE] karsilastirma …` (yalnız `sizeCompare on`).
- `[BLCAP] faz=… kap_dugumu=… tam=… eksik_katman=… sonlanmis=… | h_kap … | t_N … | h_kap/t_N …`;
  `[BLCAP] D_core/h_kap …`; `[BLCAP] baslangic_kontrolu=acik|kapali …`.
- `[VOLRATIO] ozet asama=son hucre=… ortak_yuz=… V_min=… V_max=… V_toplam=… pozitif_olmayan=… komsusuz=… eps=…
  tau=<τ>|kapali tau_ustu_yuz=… tau_esit_ustu_hucre=… SC_max=… SC_max_kupkok=…`
- `[VOLRATIO] olcu=R_yuz kapsam=tum|core-core|BL-core|BL-BL n=… p50=… p90=… p95=… p99=… p99.9=… max=… ort=… tau_ustu=…
  ust_1.728=… ust_3=… ust_5=… ust_10=… ust_20=… ust_50=…`
- `[VOLRATIO] olcu=SC_hucre kapsam=tum|core|BL|core_yalniz_core_komsu …` (aynı alanlar)
- `[VOLRATIO] en_kotu sira=k hucre=… SC=… V=… komsu=… V_komsu=… tur=core-core|BL-core|BL-BL`
- `[VOLRATIO] tanim …`; `[VOLRATIO] iyilestirme tau=… …` (üç satır; yalnız `maxVolumeRatio` açıkken)
- `[IFACE] bl_core_arayuz_yuzu=… d_n/t_N p10=… p50=… p90=… p99=… max=… | … d_t/h_kap …`; `[IFACE] halka=k …`
- Kayıt (`polyMesher_kayit.json`) yeni blokları: `boyut_alani`, `hacim_gecisi`, `bl_cekirdek_arayuzu`,
  `hacim_gecisi_iyilestirme` (varsa); mevcut anahtarlar yerinde.
