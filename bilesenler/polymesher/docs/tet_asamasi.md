> **v25 notu:** Bu belge v20 tabanındaki çalışmayı (dal `yerel_gun23`) anlatır; ölçümler o tabanda yapılmıştır. v24'e taşınan kısımlar, taşımada değişenler ve v24 üzerindeki ölçümler: `SURUM_NOTLARI_v25.txt`.

# TET ve TETREFINE aşamaları: iş parçacığı güvenliği, tohum geri alma, Gmsh seçenekleri, iş parçacığı varsayılanı

Bu belge 13.8 milyon hücreli swirler koşusunda (24 fiziksel çekirdekli Windows makine) "Çekirdek tet" aşamasının 24 dk 9 s
sürmesi üzerine yapılan çalışmayı anlatır. Ölçümler 2 çekirdekli, 7 GB'lık bulut makinesinde yapıldı; makine aynı anda başka
bir ajanın koşularıyla **paylaşılıyordu** (yük ortalaması 3-4). Bu yüzden duvar saati süreleri gürültülüdür: tablolarda en küçük
değer ve CPU süresi verilir; iş parçacığı ölçeklenmesi bu makinede **ölçülemedi** (bölüm 6). Ölçülmeyen hiçbir sayı ölçülmüş gibi
yazılmamıştır; tahminler açıkça "tahmin" diye işaretlidir.

Durumlar: `run/kutu.cfg`, `run/new3ar.cfg` (127k hücre), `run/sahip/hxt.cfg` (sahibin HXT ayarları, 431k), `run/buyuk.cfg` (468k),
`run/olcek.cfg` (yeni: new3ar, minSize 0.13 / maxSize 2.1, 716k hücre, tepe bellek ~2.2 GB).

## 1. İş parçacığı güvenliği (Gmsh geri çağrıları)

### 1.1 Denetim

Gmsh'in bizim koda geri girdiği bütün yerler: yüzey geçiş 2 boyut geri çağrısı (`sizeCb`: `baseSize0` → `graded` / `sizeTree`
/ `faceH` / `curveH`, `surf.eval`, `boiField`), TET aşamasının `volumeCb` zinciri (taşıyıcı `SizeHost::eval`, `volumeSizeScale`,
kapak boyut katsayısı `capDistH`), boyut taşıyıcısının ilk tet örgüsü (`buildSizeCarrier`), BOI geçici modelinin yüzey örgüsü
(`buildBoiRegion`). Hepsi salt okunur (const kd-ağaçları, `find`/`count`, yığında yerel değişkenler) **bir istisna dışında**:
`GradedSize`'ın "önceki en küçük kaynak" ipuçları (`hint`, `hintD`) bütün iş parçacıklarınca paylaşılan `std::atomic<int>`
(relaxed) değişkenlerdi.

- Veri yarışı **yoktu**: atomik erişim yarış değildir ve ipucu sonucu değiştirmez (en küçük değer aynı aday kümesinin
  minimumudur; budama sınırları monoton). Yanlış boyut / çökme riski bulunmadı.
- Ama 24 iş parçacığında ipucu her çağrıda başka bir iş parçacığınca üzerine yazılıyordu (işe yaramaz ipucu, ortak önbellek
  satırına sürekli yazma). Ölçüm: ipucunu tamamen kapatmak tek iş parçacığında geri çağrı süresini değiştirmiyor (3.47 s / 3.37 s,
  sahip/hxt), yani ipucunun kendisi kazanç sağlamıyor; paylaşılan satıra yazma maliyeti bu makinede ölçülemez.
- Düzeltme: ipuçları artık **iş parçacığı başına** (`thread_local` yuvalar, her `build()` için tekil kimlik; başka ağacın
  yuvası sıfırlanır). `build()` artık `nearest()` ipucunu da sıfırlıyor (önceden yeniden kurulan ağaçta eski indeks kalabiliyordu;
  şimdiki kodda `nearest()` yeniden kurulan ağaçta çağrılmadığı için etkisizdi).
- Gmsh tarafı (bizim kodumuz değil, doğrulanmadı): Gmsh 4.9.2 kaynağında `DistanceField::operator()` sonucu nesne üyelerine
  (`_outIndex`, `_outDistSqr`) yazıyor, kilit yok. 4.15'te durum doğrulanamadı. Bu alan yalnız `faceSize <yama> <boyut>`
  verildiğinde (sahip/hxt'de `faceSize inlet 2.8`) ve faceSizing local/uniform değilken kullanılır; çok iş parçacığında o yama
  çevresinde boyut hatası olasılığı **[?]**.

### 1.2 Kanıt

- `tests/tsan/tsan_gmsh_hooks.cpp`: ThreadSanitizer derlemesinde `gmsh::model::mesh::generate` ve `setSizeCallback`'i araya
  alır. Gmsh ve libgomp enstrümante olmadığından havuz senkronizasyonu görünmez; ana iş parçacığından mesher iş parçacıklarına
  "go" (generate öncesi release / geri çağrı girişinde acquire) ve tersine "done" belirteçleri eklenir. Mesher iş parçacıkları
  birbirleriyle senkronize edilmez: aynı anda çalışan iki geri çağrı arasındaki paylaşılan yazma yine raporlanır.
  Pozitif kontrol `PM_TSAN_KONTROL=1` (geri çağrıda atomik olmayan sayaç): TSAN 4 yarış raporladı (yöntem yarışı yakalıyor).
- Derleme: `g++ -O1 -g -fsanitize=thread -std=c++17 polyMesher.cpp tests/tsan/tsan_gmsh_hooks.cpp -lgmsh -ldl`,
  `TSAN_OPTIONS="ignore_noninstrumented_modules=1"`, cfg'ye `tetThreads 4`, `surfaceThreads 4`.

| durum | ikili | TSAN raporu | aynı anda geri çağrıda en çok iş parçacığı (1B / 2B / 3B) | sonuç |
|---|---|---|---|---|
| kutu | eski kod | 0 | 4 / 3 / 4 | mesh valid |
| new3ar | eski kod | 0 | 4 / 3 / 4 | mesh valid |
| kutu | yeni kod | 0 | 4 / 3 / 4 | mesh valid |
| new3ar | yeni kod | 0 | 4 / 3 / 4 | mesh valid |
| periodic/g_boibody (BOI gövdesi) | yeni | 0 | 4 / 1 / 4 | mesh valid |
| kutu + faceSizing local | yeni | 0 | 2 / 3 / 4 | mesh valid |
| kutu + sizeGrowth graph | yeni | 0 | 4 / 3 / 4 | mesh valid |
| kutu + sizeGrowth source | yeni | 0 | 4 / 2 / 4 | mesh valid |
| sahip/hxt | yeni | 0 | 4 / 3 / 4 | mesh valid (835 s) |

"En çok eşzamanlı" sütunu Gmsh'in geri çağrıyı **gerçekten paralel** çağırdığını gösterir (3B'de 4): Gmsh geri çağrıyı bir
kritik bölgeye almıyor.

Normal derleme, çok iş parçacığı (`tetThreads`/`surfaceThreads` 4 ve 8; 2 çekirdekte aşırı abonelik): kutu 3+2 koşu, new3ar
3+2 koşu, hepsi "mesh valid, all quality limits met"; hücre sayıları koşudan koşuya değişiyor (kutu 38046..38148, new3ar
127427..127964) - beklenen HXT belirsizliği. `tetThreads 1`: kutu, new3ar, sahip/hxt çıktıları `polyMesher_ref` ile bayt bayt
aynı (dosyalar + günlük).

## 2. Kapak tohumu geri alma: bütün çekirdeği yeniden örmek yerine yerel onarım

### 2.1 Bulgular

`PM_DIAG_SEED=1` tanısı (her kötü tohumlu tetin düğümleri ve tohum özellikleri): sahip/hxt'de 4 + 1 kötü tetin **hepsi** iki
komşu kapak düğümü ve onların iki tohumundan oluşuyor. Kapak normalleri (neredeyse) paralel ve tohum yükseklikleri (neredeyse)
eşit olduğunda bu dört nokta (neredeyse) düzlemsel bir dikdörtgendir: dört noktası aynı küre üzerinde - Delaunay çekirdeğinin
dejenere durumu; HXT bazen o yassı teti bırakıyor (şekil 0.006 .. 0.09). Aralık (D/h 13..244), açıklık (sınır_yakın/z 1.41..1.57),
tohum aralığı (0.66..0.98 h_kap), normal açısı (0.9°..54°), yükseklik sınıfı (hepsi "hedef") ortak bir koşul göstermiyor:
**planlamadan önceden kestirilemez** (seçenek a elendi).

Sahibin 13.8M günlüğü (tetThreads 1): TET 1449.6 s = **üç** tam çekirdek örgüsü (tur 1: 5 kötü tet, 23 tohum; tur 2: 1 kötü tet,
12 tohum), her biri 74.5 M tet; aday denetimi 3 × ~27 s.

### 2.2 Değişiklik (`capSeedRepair local`, varsayılan)

Kötü tetteki tohum düğümü **yalnız kendi tet yumağı içinde** kaydırılır (`pct::relaxNode`): bağlantı, sınır ve diğer bütün düğümler
değişmez; yumaktaki her tet yönünü korur (işaretli hacim > 0 = düğüm yumağın çekirdeğinde kalır, ağ geçerli ve uyumlu kalır).
Amaç: yumaktaki en küçük şekil 6√6 V/(l_max A) (aday denetiminin ölçüsü) en büyük olsun; deterministik desen araması (14 sabit
yön, adım 0.25 h → 0.001 h). Düzeltilemeyen tohumlar eski yolla çıkarılır ve çekirdek yeniden örülür (`capSeedRounds` turu
kadar); turlar bittiyse kalan kötü tetler kabul edilir ve günlüğe yazılır. `capSeedRepair remesh` eski davranıştır (sahip/hxt'de
`polyMesher_ref` ile aynı ağı verdiği doğrulandı: points, faces, owner, neighbour, boundary, mesh.msh, kap_arayuz.csv).

Günlük: `[CAPTRANS] tohum yerel_onarim kotu_tet=… tohum=… duzelen=… kalan=… en_kotu_sekil once=… sonra=…`,
`[CAPTRANS] tohum cekirdek_orgusu=N onarim=local|remesh`; kayıt: `tohum.cekirdek_orgusu`, `tohum.yerel_onarim`.

(b) seçeneğinin diğer biçimleri: onarımsız kabul (`capSeedRepair remesh` + `capSeedRounds 0`) ölçüldü - nihai ağ olcek'te
onarımlı ile aynı istatistikleri verdi (aşağıda); onarım ek olarak tet düzeyindeki kötü tetleri kaldırıyor. (c) alt hacmin
yeniden örülmesi: Gmsh'te hacmi bölmeden sağlıklı yapılamıyor; denenmedi.

### 2.3 Ölçümler (tetThreads 1, `threads` cfg'deki gibi)

| durum | sürüm | tam çekirdek örgüsü | TET s (en küçük) | toplam CPU s | tepe RSS MB | hücre |
|---|---|---|---|---|---|---|
| sahip/hxt | önce | 3 (2 tur: 38 + 10 tohum) | 26.6 (3 koşu) | 97.3 | 1280-1373 | 431005 |
| sahip/hxt | sonra | 1 (4 kötü tet onarıldı) | 9.6 (3 koşu) | 82.6 | 1272-1359 | 431138 |
| olcek | önce | 3 (2 tur) | 56.6 | 184.7 | 2218 | 716264 |
| olcek | sonra | 1 (5 kötü tet onarıldı) | 18.2 | 145.8 | 2231 | 716169 |
| buyuk | önce | 2 (1 tur) | 32.7 | 107.4 | 1672 | 467640 |
| buyuk | sonra | 1 (1 kötü tet onarıldı) | 18.3 | 96.0 | 1727 | 467655 |
| new3ar | önce / sonra | 1 / 1 (kötü tet yok) | 2.1 / 2.4 | 27.6 / 27.0 | ~410 | 127634 (ağ aynı) |
| kutu | önce / sonra | 1 / 1 | - | - | ~150 | ağ aynı |

Kalite (q = V_poly / V_BL, kapsam=kap):

| durum | sürüm | q p50 | q p90 | q p99 | q max | >5 | >10 | tet min | OQ min | OQ<0.1 | OQ<0.2 | checkMesh |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| sahip/hxt | önce | 1.5189 | 2.1784 | 4.0497 | 30.7 | 157 | 7 | 0.0245 | 0.1614 | 0 | 3 | Mesh OK |
| sahip/hxt | sonra | 1.5195 | 2.1765 | 4.0778 | 37.5 | 195 | 15 | 0.2038 | 0.1754 | 0 | 2 | Mesh OK |
| olcek | önce | 1.5069 | 2.0526 | 4.0379 | 10.5 | 255 | 1 | 0.1478 | 0.2000 | 0 | 0 | - |
| olcek | sonra | 1.5070 | 2.0508 | 4.0310 | 9.86 | 247 | 0 | 0.0082* | 0.1595 | 0 | 2 | - |
| buyuk | önce | 1.5166 | 2.1624 | 4.0580 | 9.78 | 200 | 0 | 0.1746 | 0.1807 | 0 | 1 | - |
| buyuk | sonra | 1.5164 | 2.1610 | 4.0555 | 13.0 | 196 | 1 | 0.1746 | 0.1509 | 0 | 1 | - |

\* olcek: kalan tek kötü tet tohumsuz bir tettir (tohumsuz kötü tetler önceden de ele alınmıyordu); nihai kaliteye etkisi yok.

q p50 / p90 / p99 her durumda önceki değerin %1'i içinde. Uç kuyruk (q > 5, > 10, OQ min) eşdeğer HXT ağları arasında
dalgalanır; ilk örgü (sonra) ile üçüncü örgü (önce) farklı ağlardır. Bunu ayırmak için:

- sahip/hxt, **tetThreads 2**, her biri 3 koşu (HXT belirsiz): remesh: 3 örgü, q p99 4.082..4.095, >5: 180..187, >10: 8..12,
  OQ min 0.2000; local: 1 örgü, q p99 4.056..4.061, >5: 168..172, >10: 5..7, OQ min 0.2000..0.2002. Kuyruk yerel onarımda
  daha kötü değil.
- olcek, aynı ilk örgü onarımsız kabul: OQ min 0.1595, OQ<0.2: 2, q istatistikleri onarımlı ile **aynı** - OQ farkı onarımdan değil
  ilk örgünün kendisinden geliyor (POLYQUALITY'nin 0.2 cilası her iki durumda da "rolled back" ile bitiyor; bugünkü sahip/hxt ve
  buyuk'ta da öyle).
- checkMesh (seçeneksiz, kabul ölçütü): sahip/hxt önce ve sonra "Mesh OK". `-allGeometry -allTopology` (bilgi): yüz tetleri
  43 (önce) / 69 (sonra) / 65 (aynı ilk örgü onarımsız) - fark çoğunlukla örgü farkından.
- Belirlenimcilik: sabit tetThreads için onarım deterministik (sabit sıra, sabit yönler); `threads` değerinden bağımsız
  (onarım seri, yeni paralel döngüler kesin aynı sırayla birleştiriliyor).

## 3. Gmsh tarafı verimlilik

- **Geri çağrı payı** (`PM_PROF=1`, `[THREADS]` satırı): sahip/hxt'de bizim boyut geri çağrımız tek çekirdek örgüsünün 8.1 s'sinin
  3.7 s'si (%46), olcek'te 16.7 s'nin 7.7 s'si. Geri çağrının büyük kısmı kapak boyut katsayısı (`capDistH`): capSeed kapalıyken
  çağrı başına ~0.9 µs, açıkken ~2.5 µs; uzak alan kısayolu çağrıların yalnız %3'ünde işliyordu (swirler'de çekirdeğin neredeyse
  tamamı bir tohumlu kapağa 8 h_kap'tan yakın). İki kd-araması tek geçişte birleştirildi (`GradedSize::nearestAndMin`, aynı aday
  değerler, aynı sonuç: bayt-özdeş): geri çağrı 3.8-4.0 → 3.0-3.2 s, çekirdek örgüsü 8.5-8.7 → 7.8 s.
- **HXT evreleri** (`General.Verbosity 5`, olcek, 1 iş parçacığı, yüklü makine): tEmptyMesh 0.9-1.1, tVerifyBnd 0.5-0.7,
  tBndRecovery 2.8-3.7, tConvertMesh 1.3-1.6, tRefine 11.5-14.6 (geri çağrı burada), tOptimize 1.0 s. Sınır kurtarma ve dönüştürme
  seridir; capSeed kapalıyken tBndRecovery 1.5 s, tConvertMesh 0.2 s (gömülü tohum kenarlarının maliyeti).
- **Sabit boyut** (geri çağrı maliyeti yok, `PM_CB_TEST`, yalnız deney ikilisi): tRefine 6.5 s / 5.4 M tet; ama sabit boyut
  duvar boyutlarıyla uyuşmadığından tOptimize 179 s - karşılaştırılabilir bir ağ değil, yalnız HXT'nin geri çağrısız hızını gösterir.
- **Geri çağrısız boyut** (Gmsh arka plan alanı, PostView): yapılmadı. Gerekçe: geri çağrı paralel çalışıyor (bölüm 1.2) ve iş
  parçacığıyla ölçekleniyor; PostView alanı da nokta başına bir arka plan ağ aramasıdır (maliyeti benzer), sonucu bugünkü alanla
  aynı değildir ve Gmsh alanlarının iş parçacığı güvenliği doğrulanmamıştır (bölüm 1.1).
- **Mesh.Optimize** (`tetOptimize 0|1`, varsayılan 1 = eskisi gibi; değerlendirme seçeneği): `tetOptimize 0` daha **yavaş** ve
  kötü: sahip/hxt TET 22.2 s, olcek 35.1 s (2 örgü: tohumlu aday sıfır hacimli tet içerdi, bütün tohumlar geri alındı), q p50 2.12 /
  2.05 (tohumsuz). Mesh.Optimize 1 kalır. `tetOptimizeThreshold` (Mesh.OptimizeThreshold) de seçenek olarak eklendi, varsayılanda
  ayarlanmaz (Gmsh'in 0.3'ü).
- **TETREFINE** Gmsh işini tekrarlamıyor: çıkarma + doğrulama + raporlar. Seri raporlar paralel ve kesin (aynı basılan sayılar)
  yapıldı: tet kalite istatistikleri ve aday denetimi blok-paralel (tet başına değerler paralel, toplamlar tet sırasıyla seri),
  yüz sayımı `TetFaceCount::fillParallel`, gerçekleşen büyüme raporunda tekil kenar toplamları düğüm başına (komşular artan
  sırada = eski global sıralı anahtar döngüsünün sırası): sahip/hxt 1.94 → 0.99 s. kutu, new3ar, sahip/hxt bayt-özdeş.
- **v27: tek tet çıkarması ve paralel döngüler** (`pm_tetextract.hpp`; ağ bayt bayt aynı, iş parçacığı sayısından bağımsız):
  - Tohumlu aday denetimi ve TETREFINE aynı Gmsh tet listesini kullanır (`GmshTets`, `CapSeedHost::tets`): kabul edilen adayın
    `getNodes` + `getElementsByType(4)` çıktısı denetimde bir kez okunur, TETREFINE çıkarması onu yeniden kullanır (yerel onarım
    düğümleri `setNode` ile kaydırırken aynı koordinatları listede de yazar). Gmsh ağı her değişmeden önce (`coreGenerate`) liste
    boşaltılır; tohumsuz koşuda TETREFINE kendi listesini okur. Gmsh API'si paralel bölgeden hiç çağrılmaz.
  - `TetFaceCount::build(tets, n, nThreads)`: 1 iş parçacığında seri yol (eski algoritma, ara `tv` kopyası yok, 4'lü sıralama ağı ile
    daha ucuz); > 1 iş parçacığında atomik kova sayımı + doldurma + kova içi sıralama (sonuç aynı sıralı kovalar). Prototipin 2 iş
    parçacığında CPU'yu artırma nedenleri: (1) `num_threads` verilmediği için `PM_THREADS` yok sayılıyordu (1 iş parçacığı istense de
    OpenMP tüm çekirdekleri açıyordu); (2) her dilim için tet başına iki kez `std::sort` (dallanmalı); (3) doldurma döngüsünde her
    atomik `fetch_add` (kilitli komut) bir önceki tetin dağınık mağaza yazmalarının bitmesini bekliyordu: bu döngü seri döngüden
    ~3.5 kat yavaştı. Çözüm: sıralama ağı (dalsız), 32 tetlik grupta önce yuvaları al sonra yaz, başlangıç denetimini sayım
    geçişine kat, `rest` dizisini sıfırlamadan ayır. Ölçüm (3.3 M tet, 1 çekirdek, CPU): seri 0.56 → 0.47 s; 2 iş parçacığında
    prototip 1.06 → 0.72 s (atomik komutların kendisi kalan fark).
  - `tetCompact`: ilk görülme sırasında düğüm numaralandırma (tet çıkarmasının seri döngüsü) paralel: her düğümün ilk tet'i atomik
    minimum, sonra parça başına ilk görülme sayıları + önek toplamı; numaralar seri döngüyle aynıdır. Yönelim düzeltmesi aynı geçişte.
  - TETQ ve TETD döngüleri: tet başına değerler paralel, min/maks/sayaçlar indirgeme ile (sıradan bağımsız), kayan nokta toplamları
    (hacim, ortalamalar) tet sırasında seri okunur: basılan sayılar iş parçacığından bağımsız ve eskisiyle aynı.
  - Aday denetimi: tet köşeleri, hacim/şekil, yüz sayımı, eksik kısıt, yeniden etiket sayımları paralel (yalnız yerel onarım
    sırasındaki top listesi döngüsü seri kaldı: yalnız kötü tohumlu tet varken çalışır).
  - Tanı anahtarı `PM_FC_SERIAL=1`: TETREFINE sınır uyumluluğunu 1 iş parçacığında koşar. Günlüğe yeni zamanlayıcı satırları
    eklendi (`tet list: gmsh getNodes`, `tet list: gmsh getElements (tets)`, `cap seeds: check tet corners / volumes / face count`,
    `tetrefine: tet numbering`, `tetrefine: tet quality loop`).

## 4. Yüzey yeniden kullanımı ve tetThreads

Sahibin günlüğünde yalnız tetThreads değiştiği için kayıtlı yüzey reddedildi (`neden=ayar degismis: tetThreads`, 95.5 s yerine
~50 s). Sebep: `General.NumThreads` yüzey geçişlerinden önce tetThreads'e ayarlanıyordu ve bu yüzden parmak izindeydi. Ölçüm
(eski ikili): sahip/hxt yüzeyi tetThreads 1 ve 4 ile bayt bayt aynı. Değişiklik: yüzey geçişleri boyunca `General.NumThreads =
surfaceThreads`, TET aşamasında `= tetThreads`; tetThreads parmak izinden çıkarıldı (eski dosyalardaki tetThreads anahtarı yok
sayılır). Kanıt: tetThreads 1 ile kaydedilen yüzey tetThreads 4 ile yüklendi (`yeniden_kullanim=evet`), çıkan yüzey .msh taze
tetThreads 1 yüzeyiyle aynı; tetThreads 1 + surfaceLoad nihai ağı (points, faces, mesh.msh) kayıtsız koşuyla aynı.
Not: 13.8M'de yeniden kullanımda bile SURFACE ~50 s (`surface pass 1 generate(2)` 43 s) - tasarım gereği (tet
tekrarlanabilirliği için geçiş 1 tutuluyor); bu çalışmada değiştirilmedi.

## 5. İş parçacığı varsayılanı ve GUI

- Varsayılan `tetThreads 1` **değiştirilmedi**: tekrarlanabilirlik (aynı girdi → bayt-özdeş ağ) sahibin kuralı; çok iş parçacığında
  her koşu farklı ağ verir (bölüm 1.2). Bu makinede çok iş parçacığının hızı ölçülemedi (bölüm 6).
- `tetThreads 0` = bütün çekirdekler: GUI (`0 (tümü)`) ve arka uç zaten destekliyordu; doğrulandı (2 çekirdeğin 2'si kullanıldı).
- GUI hacim panelinde "Tet iş parçacığı"nın altına not: "1 = tekrarlanabilir; çok çekirdekli makinede 0 = bütün çekirdekler, çok
  daha hızlı ama her koşuda ağ biraz farklı olur." İpucu metni de güncellendi.
- Günlük: `[THREADS] gmsh yuzey (1B/2B, gecis 2): istenen=… kullanilan=…` ve `[THREADS] gmsh tet (3B, cekirdek): istenen=…
  kullanilan=…`; "kullanılan" = boyut geri çağrısını yapan farklı iş parçacığı sayısı (gerçekten çalışan Gmsh iş parçacıkları).
  Ölçüm: tetThreads 4 istendiğinde 3B'de 8 farklı iş parçacığı görüldü (olcek) - Gmsh'in kendi havuz davranışı.

## 6. 24 çekirdekli makinede beklenti (TAHMİN)

Ölçülen: tek iş parçacığında tam çekirdek örgüsü sayısı 3 → 1 (sahip/hxt, olcek), 2 → 1 (buyuk). Sahibin 13.8M günlüğü: tek
iş parçacığında örgü başına ~455 s (1449.6 s / 3, aday denetimi dahil); tetThreads 20 ile tek örgü 257.7 s.

- **Tahmin, tetThreads 1**: TET ≈ 1 örgü ≈ 420-480 s (önceki 1449.6 s yerine), artı daha ucuz aday denetimi (artık paralel).
  Kapak katsayısı birleştirmesiyle örgü içindeki geri çağrı payı ~%20 daha az: örgü başına ~%9 daha kısa (sahip/hxt ölçümü).
- **Tahmin, tetThreads 0/20**: ~250 s (sahibin ölçümü) civarı; gözlenen ölçeklenme zayıf (20 iş parçacığıyla ~1.8×). Bulgular:
  geri çağrı Gmsh içinde seri değil (eşzamanlı 4 gözlendi) ve ipucu paylaşımı sonucu değiştirmiyordu; seri kısımlar HXT'nin
  sınır kurtarması / dönüştürmesi (olcek'te tek iş parçacığı süresinin ~%25'i, gömülü tohum kenarlarıyla büyüyor), bizim seri
  aday denetimimiz (sahipte ~27 s/çağrı; şimdi paralel) ve tohum planı (4.4 s). Bunlar 20 iş parçacığında ~2-3× üst sınır
  verir (Amdahl, kaba). Paylaşılan makine nedeniyle burada ölçeklenme doğrulanamadı: 2 iş parçacığında olcek CPU 18.4 s /
  duvar 18.9 s, 1 iş parçacığında CPU 15.2 / duvar 22.2 s (başka süreçler çekirdek paylaşıyordu).
- TETREFINE (sahipte 73.6-78.2 s): realised growth raporu sahip/hxt'de 2×, tet kalite ve aday denetimi döngüleri paralel; 24
  çekirdekte daha büyük kazanç **beklenir** (ölçülmedi).

## 7. Testler

`tools/kabul_testi.py --hepsi --varyant first --checkmesh`: 339 geçti / 0 zorunlu / 2 zorunlu olmayan (kama_aralik_first,
keskin_kama_first orthogonal_quality; önceki durumla aynı) - kabul testlerinin hiçbiri yerel onarımı tetiklemiyor (hepsinde 1
örgü). `xvfb-run -a python3 -m pytest -q tests`: 326 geçti, 2 atlandı. `tests/cpp/*.cpp`: hepsi geçti (captrans 118 denetim:
relaxNode için 6 yeni). `bench/test_periodic.py`: ALL PASSED. Windows çapraz derleme (MinGW posix, `thread_local` dahil): tamam;
TSAN düzeneği yalnız Linux içindir.

## 8. HXT'nin tek iş parçacığında ara sıra farklı tet ağı (WP8, v33)

Belirti: aynı girdi, `tetThreads 1`, `PM_THREADS=1`, `OMP_NUM_THREADS=1` ile `run/accept/kama_aralik.cfg` koşunlarının ~%3-7'sinde
`[CAPTRANS] tohum aday_denetimi tet=2972` (öbürlerinde 2971, `hacim_farki -6.66e-16` / `-9.99e-16`) ve sonrasında farklı poliMesh.
v32.1 ve v33 ikilisinde aynı; yarış yok, iş parçacığı sayısından ve CPU yükünden bağımsız.

Kök neden (kanıtlı): Gmsh 4.15 HXT tet iyileştiricisi. `hxt_edgeRemoval.c` (yeni tet için `date.values[t].creation = date.current`) ve
`hxt_smoothing.c` yalnız `{creation, check}` tarih kaydının `creation` yarısını yazar; `HXTSPR.c` `hxtSPR_opti` ise
`lastCheck = date.values[badTet].check` okuyup `verifyDates` içinde `creation >= lastCheck` ile SPR denemesini atlar ya da yapar.
`date.values` `hxtAlignedMalloc`/realloc ile ayrılır, yalnız `[0, tetrahedra.num)` sıfırlanır; hiç kullanılmamış tet yuvalarının
`check` alanı **ilklenmemiş yığın içeriğidir** (valgrind memcheck: TET aşamasında tek `Conditional jump depends on
uninitialised value`, kaynağı `date.values` ayırması). İçerik eski yığın işaretçilerinin alt 16 biti olduğundan ASLR'ye bağlıdır
(bit 12-15 rastgele; ~1/16 olasılıkla küçük değer → SPR denemesi yapılır → farklı ağ).

Kanıtlar (kama_aralik, 1 iş parçacığı): ASLR açık 2/40, 4/60, 1/70 farklı; `setarch -R` (ASLR kapalı) 0/180; `PM_GMSH_VERB=5`
ile HXT girdi özeti (`Input mesh hash`) farklı koşuda da aynı, fark `Improving ... (GSC)` turlarından sonra başlıyor; boyut geri çağrısı
sorguları (`PM_CB_DUMP`) iki koşuda bit bit aynı; `Mesh.Reproducible 1` (`tetReproducible 1`) düzeltmiyor (2/60 farklı; tek iş
parçacığında zaten işlevsiz); `MALLOC_PERTURB_=255` (ayrılan bellek sıfır) %100 azınlık ağını (2972) üretir, `1`/`85`/`170`
%100 çoğunluk ağını (2971).

Önlem: `HxtHeapFill` (`polyMesher.cpp`, `coreGenerate`): `generate(3)` süresince `mallopt(M_PERTURB, 1)` (ayrılan bellek 0xFE ile dolar,
`check` büyük → tekrar SPR denemesi atlanır; olağan çıktı ile aynı). Yalnız glibc; Windows (MinGW) yığını kapsanmaz: orada kalıcı çözüm
Gmsh'te bu iki geçişin `.check` alanını yazması (ya da HXT `date.values` ayırmasının sıfırlanması). `PM_HEAPFILL=0` kapatır.
