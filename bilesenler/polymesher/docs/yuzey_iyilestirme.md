# Yüzey boyut alanı ve yüzey çokgen kalitesi (faz 2: uygulama ve ölçüm)

Kapsam: son yüzey geçişinin boyut alanı (eğrilik, yüz içi yerel alan, yüz içi geçiş, yakınlık), özellik kenarı kimliği ve BL
öncesi CAD'e kısıtlı yüzey iyileştirme. Hacim boyut alanı (`sizeSources`, `capStart`, `sizeGrowth`, `maxVolumeRatio`), PLANAR ve
dual temizliği **değiştirilmedi**. Faz 1 denetimi: `docs/yuzey_denetim.md`.

Her ifade dört etiketten biriyle yazılır ve karıştırılmaz:

- **[KOD]** doğrulanmış kod davranışı · **[MAT]** matematiksel sonuç · **[HİP]** olası neden (hipotez, kanıtlanmış neden değil) ·
  **[TERCİH]** proje için seçilen yöntem (PROJE TERCİHİ). Hiçbir kural ticari bir aracın iç algoritması olarak sunulmaz.
- **[ÖLÇÜM]** bu çalışmada hesaplanmış sayı (kaynak dosyası yanında). Hesaplanmamış sayı yazılmamıştır.

Kod: `pm_surf.hpp` (Gmsh'siz algoritmalar, birim testli), `pm_surfhost.hpp` (Gmsh tarafı), `polyMesher.cpp` içinde yerel ekler.

---

## 0. Özet

**Varsayılan olarak açılan yeni özellik YOK.** Bütün yeni anahtarlar kapalıyken çıktı `polyMesher_ref` ile bayt bayt aynıdır
(kutu, sektör, swirler `new3ar` ve `new4`; OpenFOAM + Fluent). Nedenleri (hepsi [ÖLÇÜM], ayrıntı bölüm 9):

1. `gapCells` (yakınlık) açıkken kabul testlerinde **2 yeni zorunlu hata** (`aralik_2x`, `kama_aralik`: `aralik_sigma`) çıkıyor;
   yüzey incelince BL aralık payı `c = 0.5 L_b` de küçülüyor [KOD: log satırı "gap clearance c = 0.5 x L_b"]; bu BL tarafının
   konusudur ve bu işte değiştirilmedi.
2. `faceSizing local` yüzey boyutunu, dolayısıyla `layers ... aspectRatio` kullanan cfg'lerde BL ilk yüksekliğini değiştirir
   (`h_1 = L_b / A_1` [KOD]); bu bir ürün kararıdır.
3. `featureEdges wall` + `surfaceImprove on` kabul testlerini bozmaz (339 / 0 / 2, iki varyant) ve yüzeyde küçük, tutarlı kazanç
   verir; ama aşağı akışta karışık küçük değişiklikler var (PLANAR en kötü W 0.58 -> 0.80, katmansız duvar yüzü 220 -> 252); açık
   bir iyileşme sayılmadığı için varsayılan yapılmadı.

**Faz 1 başlık sayılarının düzeltilmesi [ÖLÇÜM].** Kanal bölgesindeki "üçgen q p5 0.433, min açı p5 17.9°, çokgen uzama p95 8.87"
değerlerinin tamamı 12 adet **0.173 mm genişliğindeki şerit CAD yüzünden** (yüz 17, 21, ..., 61; her biri 1.04 mm², 6 mm boy) gelir;
`minSize = 0.559 mm` şerit genişliğinin 3.2 katıdır. Şeritler hariç kanal: üçgen q p5 **0.886**, min açı p5 **42.2°**, çokgen uzama
p95 **2.17**. Şerit üçgenleri bölgenin %5.8'i, şerit çokgenleri %9.9'udur; p5 / p95 istatistiği bu payın eşiğin altında ya da
üstünde olmasına göre sıçrar. Faz 1'deki `fs10` "q p5 0.786" sonucu da bu bileşim etkisini içerir [HİP: aynı mekanizma; `fs10`
için şerit ayrımı bu çalışmada yeniden ölçülmedi]. Bu yüzden aşağıdaki tablolarda şerit / şerit hariç **ayrı** verilir.

**Önerilen takım** (`rec`: `faceSizing local`, `gapCells 5`, `narrowFaceCells 1`, `featureEdges wall`, `surfaceImprove on`),
swirler `new3ar`, taban ile karşılaştırma [ÖLÇÜM]:

| | taban | a5 (yaklaşık aynı bütçe: local + gapCells 5) | rec |
|---|---|---|---|
| yüzey üçgeni / hücre | 40908 / 101955 | 40794 / 102998 | 43194 / 109592 |
| süre, 3 tekrar [s] | 20.6 / 20.1 / 20.5 | 19.6 / 20.0 / 20.0 | 20.7 / 20.6 / 21.4 |
| kanal, şerit hariç: (i) q p5 / min açı p5 | 0.886 / 42.2° | 0.906 / 43.8° | 0.904 / 42.1° |
| kanal, şeritler: (i) q p5 | 0.328 | 0.275 | 0.499 |
| kanal (i) D/h p10 / min | 4.22 / 2.86 | 5.02 / 4.10 | 5.60 / 3.94 |
| kanal (iii) çokgen uzama p95: tümü / şerit hariç / şerit medyanı | 8.87 / 2.17 / 8.87 | 9.44 / 2.21 / 9.97 | 5.64 / 2.19 / 5.64 |
| kanal (iii) şerit hariç kısa kenar p5 / r_L p95 | 0.355 / 1.63 | 0.406 / 1.59 | 0.397 / 1.63 |
| dönüş (i) üçgen sayısı / q p5 / q min | 8158 / 0.900 / 0.699 | 5239 / 0.856 / 0.618 | 5239 / 0.895 / 0.752 |
| dönüş (iii) uzama p95 / kısa kenar p5 / r_L p95 | 1.32 / 0.681 / 1.33 | 1.39 / 0.579 / 1.51 | 1.28 / 0.611 / 1.52 |
| serbest (minSize'a bağlı olmayan) kenarlarda normal değişimi p95 / maks (istek 18°) | 4.91° / 12.0° | 6.42° / 17.5° | 6.28° / 16.8° |
| ortogonal kalite min; < 0.1 hücre | 0.200; 0 | 0.154; 0 | 0.179; 0 |
| checkMesh -allGeometry başarısız denetim | 3 | 3 | 3 |

Okuma: yerel alan, eğriliğin gerektirmediği yerde (dönüş yüzlerinin düz kısmı) hücreyi azaltıp kanala taşır; aynı bütçede kanalda
karşı duvar aralığı boyunca boyut sayısı artar (D/h min 2.86 -> 4.10). **Kötüleşenler:** dönüş bölgesinde komşu boyut geçişi
(çokgen r_L p95 1.33 -> 1.51), kısa kenar p5 (0.681 -> 0.58–0.61), altı valanslı düğüm payı (0.835 -> 0.70); ortogonal kalite
minimumu 0.200 -> 0.154–0.179 (0.1 altı hücre yok). `narrowFaceCells` olmadan şerit üçgenleri kötüleşir (0.328 -> 0.275).

---

## 1. Taban çizgisi (adım 1)

`docs/yuzey_sonuc/taban/` — backend git `411c833` üzerindeki kaynakla derlenen ikili (sha256 `8d88f0ee…`), cfg `run/new3ar.cfg`
(sha256 `86d992a8…`), geometri `run/geometry.step` (sha256 `16d56d33…`), Gmsh 4.15.2. 40908 üçgen, 101955 hücre: faz 1 ile aynı.
Aynı araçlar (`tools/yuzey_temel.py`, `yuzey_olcum.py`), aynı dört bölge (`docs/yuzey_temel/bolgeler.json`). Ek araçlar:

- `tools/yuzey_egrilik.py`: son üçgenlerin yerel eğrilik şartını **sonuç üzerinde** ölçer (bölüm 2).
- `tools/yuzey_hizli.py`: aynı formüllerle hızlı özet + ince şerit yüzlerinin ayrı satırı (`--alan-alti`), çokgenler dahil
  (tam ölçümle aynı sayıyı verir: kanal uzama p95 8.871, r_L p95 2.022).
- `tools/yuzey_akis.py`: tam koşu loglarından aşağı akış tablosu.

Adım koşuları (her biri tabana göre yalnız yazılan anahtarlar): `a2` surfaceCurvature on · `a3` local + surfaceGrowth off ·
`a4` local · `a5` local + gapCells 5 · `a5n` + narrowFaceCells 1 · `b6` featureEdges wall · `b7` surfaceImprove on · `b67` ikisi ·
`rec` hepsi. Tam tablolar: `docs/yuzey_sonuc/tablolar.md` (üç yüzey ayrı: (i) üçgen, (ii) BL kapağı, (iii) duvar çokgeni),
`akis.md`, `akis_checkmesh.json`, `<ad>/hizli_serit_ayrimi.json`, `<ad>/egrilik.json`, `dogrulama.md`.

## 2. Son geçişte eğrilik (adım 2) — `surfaceCurvature on`

- **[KOD]** Önceki davranış: `auto`/`uniform` modda ikinci geçişten önce Gmsh eğriliği ve sınırdan yayılma kapatılır; eğri yüzde
  yüz başına tek sayı kalır (`docs/yuzey_denetim.md` A.1–A.2; satırlar bugünkü kodda `polyMesher.cpp` "One size per CAD face" bloğu).
- **[MAT]** Daire: `h_kiriş = 2 R sin(θ/2)`, `sehim = R (1 − cos(θ/2))`.
- **[TERCİH]** Genel yüzeyde aynı kiriş bağıntısı `R = 1 / max(|k1|, |k2|)` (CAD yüzünün ana eğrilikleri, taşıyıcı düğümde) ile
  **izotrop** uygulanır; CAD eğrisinde eğrinin kendi eğriliği de kullanılır. Değerler birinci geçiş düğümlerinde hesaplanır ve o CAD
  yüzünün / eğrisinin birinci geçiş üçgeninde / parçasında doğrusal ara değerlenir (konuma göre). `curvatureAngle` ile `featureAngle`
  ayrı parametre olarak kalır (boyut alanı `featureAngle`'ı hiç okumaz).
- **[KOD]** `auto`/`uniform`/`graded` modda sonuç = `min(mevcut boyut, yerel istek)`; düzlemsel yüzlerin büyüme kaynakları da aynı
  düğüm değerleriyle küçültülür. `minSize` altındaki istek `minSize`'a yükseltilir ve **sayılır** (`[SURF] egrilik ... minSize_altinda=`).

**Ölçüm (boyut alanı değil, sonuç üçgenleri; `tools/yuzey_egrilik.py`).** φ = bir yüz içi kenarın iki ucundaki CAD normalleri
arasındaki açı; "serbest" = iki ucunda da eğrilik isteği ≥ minSize olan kenar.

| durum | eğri yüz kenarı | minSize'a bağlı | serbest φ p95 / p99 / maks [°] | serbest φ > 18° payı | tüm kenarlarda φ maks |
|---|---|---|---|---|---|
| taban | 30760 | 4398 | 4.91 / 6.24 / 12.0 | 0 | 68.0 |
| a2 | 30899 | 4462 | 4.81 / 6.28 / 11.5 | 0 | 67.0 |
| a4 | 14565 | 4476 | 8.53 / 11.5 / 19.0 | 0.0003 | 70.7 |
| a5 | 21008 | 4476 | 6.42 / 9.19 / 17.5 | 0 | 70.7 |
| rec | 22010 | 4476 | 6.28 / 9.05 / 16.8 | 0 | 70.7 |

- Taban, 18° isteğine göre serbest kenarlarda **gereğinden ince** (p95 4.9°): yüz başına P25 sayısı ve yüzler arası 1.5 oranı
  boyutu eğriliğin istediğinden küçük tutuyor. Örnek: kanal silindirleri R = 14.0 mm, taban θ = 3.33° (108 eleman/daire, istek 20)
  (`taban/olcum.json` `daire`).
- 18°'yi aşan kenarların tamamı `minSize`'a bağlıdır (R < 1.79 mm bölgeler: `2 R sin 9° < 0.559`); hiçbir boyut alanı `minSize`
  küçültülmeden bunu sağlayamaz. `[SURF] ... minSize_altinda=2328` (birinci geçiş düğümü) olarak raporlanır.
- Bu cfg'de adım 2 tek başına neredeyse etkisizdir (40908 -> 41044 üçgen): mevcut alan zaten her yerde yerel istekten küçük.
- Silindir testi (`run/kutu_silindir.step`, R = 4, `minSize 0.05`, `maxSize 4`, `faceSizing local`): uç dairede 21 eleman (istek 20),
  θ maks 17.15° ≤ 18°, kiriş 1.193 ≤ 1.2515, sehim 0.0447 ≤ 0.0493; yüz içi çapraz kenarlarda φ maks 20.2° (kenarların %0.8'i 18°
  üstünde, 1.25×18° üstü yok). `auto` aynı testte 21 eleman, φ maks 20.1°.
- Geometrik sapma: (i) köşeler CAD üzerinde; kanal çokgen köşelerinin **herhangi bir** CAD yüzüne en büyük uzaklığı 5·10⁻⁹ mm
  (a4, a5n; 2600 / 5870 köşe). `tablolar.md`'deki a4 "CAD köşe maks 0.991 mm" değeri ölçüm aracının çokgene tek bir CAD yüzü
  atamasından kaynaklanır (köşe komşusu yüz hesaba girmiyor), gerçek sapma değildir.

## 3. Eğri yüzlerde yerel alan (adım 3) — `faceSizing local`

- **[TERCİH]** Boyut, her CAD yüzünde ve eğrisinde **konuma göre** değerlendirilir; yüz başına sayı ve `faceSizeRatio` kullanılmaz.
  Düğüm isteği = `min(eğrilik, yüzün yamasının faceSize değeri, yakınlık, dar yüz genişliği)`, `[minSize, maxSize]` aralığına kırpılır,
  sonra yüz içi büyüme sınırı (bölüm 4). Geri çağrıda Gmsh arka plan alanlarıyla (`bodySize`, `boi`) ve BOI gövdeleriyle minimum
  alınır, taban `minSize`. Birleştirme kuralı = **kısıtların minimumu**; küçük istek hiçbir aşamada büyütülmez [KOD: `limitGrowth`
  yalnız azaltır; birim testi "growth: no request enlarged"].
- **[KOD]** Yüz başına tek sayı yöntemi `faceSizing auto` (varsayılan) olarak aynen durur; bayt özdeşliği bölüm 9.
- **[KOD]** `local` modda hacim tarafı `auto` gibi davranır (tet boyutu son yüzey ağından büyür); bütün yüzler "graded" sayılır
  (eski yöntem BL'de yüz başına kalınlık kuralı için).
- Periyodik: eş düğümler sıfır uzunluklu bağlarla birleştirilir, iki yan aynı değeri alır (`[SURF] periyodik dugum_cifti=`).

[ÖLÇÜM] `a4` (yalnız local): 22550 üçgen / 57311 hücre (taban 40908 / 101955); dönüş 8158 -> 5085 üçgen. Tek başına **yeterli
değil**: kanal D/h min 2.86 -> 1.94, şerit q p5 0.328 -> 0.205, ortogonal kalite min 0.089 (1 hücre < 0.1), pozitif olmayan
duvar-normal izdüşümü 80 -> 223, PLANAR üstü kalan 5815 -> 9754. Yakınlık ve dar yüz kaynaklarıyla birlikte kullanılmalıdır.

## 4. Yüz içi geçiş denetimi (adım 4) — `surfaceGrowth`

- **[MAT]** `h(v) = min_s [ istek(s) + α · d_yüzey(s, v) ]`, `α = surfaceGrowth − 1`, `d_yüzey` = taşıyıcı (birinci geçiş) kenar
  grafı üzerindeki yol uzunluğu; Dijkstra ile tam çözüm. Kenar boyunca `|h_a − h_b| / l ≤ α`.
- **[KOD]** Düz çizgi 3B uzaklık kullanılmaz: değer yalnız kendi CAD yüzünün / eğrisinin taşıyıcı elemanından okunur, yayılma yalnız
  yüzey bağlantısı üzerinden olur. İnce katı duvarın öbür yüzüne boyut taşınmaz (birim testi: 0.1 aralıklı iki bağlantısız levha;
  B tarafı 4.0 kalır; kenardan bağlıysa yol 5 + 5 üzerinden 2.1).
- **Keskin kenar:** kenar **boyunca** süreklilik = eğri düğümleri iki yüz için tek değerlidir; kenarın **iki yanında** her yüz aynı
  yüz içi kuralla o değerlerden uzaklaşır. Ayrı yüzler arası oran (`faceSizeRatio`) yalnız `auto`/`uniform` moduna aittir.
- **Adlar:** `surfaceGrowth` bir **uzunluk** oranı sınırıdır. Komşu iki yüzey elemanı için uzunluk oranı `r_L`, **alan** oranı
  `r_A = r_L²`; **hacim** oranı hacim ağının özelliğidir (`pm_volratio.hpp`, SC). Üçü ayrı raporlanır.
- Bölge sınırları: `boi` kutuları / gövdeleri ve `bodySize` kendi (kasıtlı) hacimsel tanımlarıyla minimuma girer; `faceSize`
  yalnız kendi yamasının düğümlerine istek koyar ve yüzey üzerinden yayılır.

[ÖLÇÜM] (i) yüz içi komşu uzunluk oranı r_L p95 / maks, `faceSizing local`, başka kaynak yok:

| surfaceGrowth | üçgen / hücre | sonuç | dönüş r_L | dik_düz r_L | dönüş q p5 | dönüş çokgen r_L p95 |
|---|---|---|---|---|---|---|
| off | 9928 / – | **MESH INVALID** | – | – | – | – |
| 1.4 | 16088 / 41509 | **MESH INVALID** | 1.35 / 1.92 | 1.50 / 3.64 | 0.813 | 1.72 |
| 1.2 (= growthRate) | 22550 / 57311 | geçerli | 1.29 / 1.86 | 1.27 / 3.05 | 0.851 | 1.52 |
| 1.1 | 34480 / 85794 | geçerli | 1.21 / 1.53 | 1.22 / 2.19 | 0.883 | 1.42 |
| (taban, auto) | 40908 / 101955 | geçerli | 1.14 / 1.38 | 1.28 / 2.07 | 0.900 | 1.33 |

Geçiş sınırı olmadan ya da gevşek sınırla yerel alan BL / kalite aşamasında geçersiz ağ veriyor: adım 3, adım 4 olmadan
kullanılamaz. `[SURF] yuz_ici_buyume` satırı sınır öncesi / sonrası en büyük eğimi ve azaltılan düğüm sayısını yazar.

## 5. Yüzey yakınlık denetimi (adım 5) — `gapCells N`, `gapAngle`, ve dar yüz — `narrowFaceCells N`

- **[TERCİH]** `h_yakınlık = max(minSize, D / N)`. Referans formül değildir. D = duvar taşıyıcı üçgeninin merkezinden **akışkan
  tarafı** normali boyunca ilk çarpılan yüzey üçgenine uzaklık; yalnız şu durumda kabul: hedef bir **duvar**, akışkan normalleri
  `gapAngle` (45°) içinde karşılıklı, ışın hedefe akışkan tarafından giriyor.
- **Eşleştirme [KOD + birim testleri]:** aynı yüzün komşu üçgeni karşı duvar sayılmaz (yalnız gerçekten karşı bakıyorsa: boru içi);
  ince katı duvarın öbür yüzü sayılamaz (ışın akışkana gider: 0.2 kalınlıklı levhada D = 4 ve 5.8, asla 0.2); CAD yüz merkezleri
  kullanılmaz. Akışkan tarafı, yüz başına ışın paritesiyle belirlenir (kapalı yüzey, tek sayıda kesişim = iç) [MAT].
- **Kaynak türü ve kapsam kaydı:** `[SURF] yakinlik N= aci= kapsam=butun_duvarlar|secili_yamalar kaynak_ucgen= | karsi_duvar= egik=
  acik_sinir= isabet_yok= gecersiz= | istek_dugum= D_min=`. `gapCells N patches a b` kaynak duvarları sınırlar. Arama boyu
  `N · maxSize` (ötesi boyutu etkilemez).
- **h_min engeli:** `D / N < minSize` olan düğümler sayılır ve erişilebilen `D / minSize` yazılır
  (`[SURF] yakinlik h_min_engeli dugum=369 ... en az D / minSize = 5.85`, N = 6 örneği); N sağlanmış gibi gösterilmez.
- BL aralık sıkıştırması bu denetimin yerine geçmez ve bu kod onu çağırmaz; ama **etkileşir** (bölüm 9, açık nokta 1).
- **Dar yüz genişliği [TERCİH]:** kenarı bir CAD eğrisinde, karşı düğümü o eğriye **değmeyen başka** bir CAD eğrisinde olan
  birinci geçiş üçgeni yüzü kat ediyordur; yüksekliği yerel genişliktir, `h = max(minSize, genişlik / N)`. Köşe üçgenleri sayılmaz.
  Swirler: `genislik_min=0.17285`, 235 düğümde `genişlik < minSize` (raporlanır).

[ÖLÇÜM] kanal, (i) üçgenler (`tablolar.md`): D/h p10 / min — taban 4.22 / 2.86; a4 2.86 / 1.94; a5 5.02 / 4.10; a5n 5.65 / 3.94.
Swirler'de `D_min = 3.27 mm`; N = 5 için h_min engeli 0 düğüm, N = 6 için 369 düğüm. N = 4 / 5 / 6 -> 33050 / 40794 / 49604 üçgen.
N = 5'in gerçekleşen D/h min değeri 4.10'dur (5 değil): boyut alanı düğümde D/N ister, gerçekleşen kenar ve ışın ölçümü farklıdır.
Şeritler: `narrowFaceCells 1` ile üçgen q p5 0.328 -> 0.499, şerit çokgeni uzama medyanı 8.87 -> 5.64 (şerit 0.173 mm, kenar
0.559 mm iken daha iyisi `minSize` küçültülmeden mümkün değil [MAT: en-boy ≥ 3.2]).

## 6. Üçgen kalitesi ve özgün özellik kenarları (adım 6) — `featureEdges wall`

- **Ölçüm (dual'dan önce):** üçgen açıları, kenar oranı, alan, yerel boyuta uyum, valans `yuzey_olcum.py` / `yuzey_hizli.py` ile
  (i) yüzeyinde. Taban: iç düğümlerin valans 5–7 payı kanal 1.00, dönüş 1.00, dik_düz 0.995; valans 6 payı 0.59 / 0.84 / 0.69.
  Altıgen zorlanmaz. Bu yüzden **kenar çevirme / böl / birleştir uygulanmadı**: ölçülen bir ihtiyaç yok (valans 5–7 dışı ≤ %2).
- **[KOD] Önce:** dual, özellik kenarını kaldırılmış kapak üçgenlerinin açısından karar veriyordu; BL üreteci aynı kuralı duvar
  normalleriyle ayrıca uyguluyordu (iki bağımsız karar).
- **[KOD] `featureEdges wall`:** karar **özgün duvar yüzeyinde bir kez** verilir (`pmsf::classifyEdges`: yama farkı **veya** duvar
  üçgen normalleri arası açı > `featureAngle`; BL üretecinin kuralıyla aynı), kenar anahtarıyla dual'a taşınır; kapak açısına
  bakılmaz. Her kenarla özgün **CAD eğri kimliği** (`edgeCurve0`; yüz içi: −1) taşınır ve raporlanır. Sonuçlar (v33.1, yani
  `cadFeatures off`): aynı yamadaki pürüzsüz CAD dikişi özellik olmaz (`puruzsuz_dikis=`); yama içindeki keskin CAD eğrisi kapakta
  yumuşasa da özellik kalır; yüz içi kenar yalnız açıyla özellik olur (çözülememiş eğrilik istisnası, `yuz_ici_aci_ozelligi=`).
- **[KOD] v33.2 (`cadFeatures on`, varsayılan):** yukarıdaki `classifyEdges` kuralına dördüncü bir sebep eklendi: iki üçgenin CAD
  yüzü farklıysa kenar özelliktir (açı eşiği yok; teğet dikişler dahil; tek yüzün kendi dikişi değil). Böylece "aynı yamadaki
  pürüzsüz CAD dikişi özellik olmaz" artık yalnız `cadFeatures off` için doğrudur; varsayılanda bu dikişler özellik olur ve duvar
  çokgeni CAD yüz sınırını aşmaz (`puruzsuz_dikis` kenarları `cad_siniri` olarak sayılır). İğne koruması: yükseklik / kenar < 0.25 ve
  karşı düğüm yüz sınırında ise kenar yalnız CAD sebebiyle özellik olmaz (iç sabit). Karar `featureEdges cap | wall | union`
  üçünde de geçerlidir ve katmansız / legacy yolda tet ağının sınır üçgenlerinden aynı kuralla verilir.
- **[ÖLÇÜM]** swirler taban yüzeyi: 61362 kenar, 2705 özellik (yama sınırı 460, açı 2245), CAD eğrisi üstünde 4075 (özellik 2705,
  pürüzsüz dikiş 1370), yüz içi açı özelliği 0. Kapak açısı farklı karar verirdi: **51 kenar yalnız kapakta** (26'sı yüz içi, kalanı
  2'şer kenarla eğri 87, 170, 177, ...), **32 kenar yalnız duvarda** (hepsi CAD eğrisi 275: kapak bu keskin eğrinin kimliğini
  kaybediyordu). Dual'da tutulan özellik kenarı 2803 -> 2784. Kimlik listesi her koşuda `[SURF] ozellik_kenari ...` satırlarında.
- Eğri geçen çokgen (kanal, `tablolar.md`): taban 96, a5 106, a5n 96; en uzun 10 çokgen kimlikleriyle `olcum.json`
  `en_uzun_10` (yüz indisi, CAD yüzü). Köşe yakını uzun / sivri hücre için ayrı bir rapor **eklenmedi** (bkz. KESİNLEŞMEYEN).
- Etki [ÖLÇÜM, `b6`]: hücre 101955 -> 101981; yüzey üçgenleri aynı; kanal şerit hariç çokgen uzama p95 2.17 -> 2.31, kısa kenar p5
  0.355 -> 0.377; PLANAR üstü kalan 5815 -> 5557, PLANAR en kötü W 0.58 -> 0.80; katmansız duvar yüzü 220 -> 267.

## 7. BL öncesi CAD'e kısıtlı yüzey iyileştirme (adım 7) — `surfaceImprove on`

- **[TERCİH]** İkinci geçişten hemen sonra, BL'den önce (kolon yokken). CAD yüzü içi düğüm: halka ortalamasına doğru **teğetsel**
  hareket, sonra **kendi** CAD yüzüne izdüşüm; CAD eğrisi düğümü: eğri üzerindeki iki komşusunun ortasına, **kendi** eğrisine
  izdüşüm; CAD köşesi sabit; periyodik yüz ve eğri düğümleri sabit (iki yan görüntü kalır). Bağlantı değişmez.
- **Geri alma nedenleri (sayılır):** izdüşüm başarısız / adımdan uzağa düştü (başka tabaka); üçgen normali 20°'den fazla döndü
  (ters dönme dahil); sıfır alan; kenar önceki en kısa kenarın 0.5 katından kısa; eğri yüzde üçgen merkezinin CAD'e uzaklığı
  `max(önceki, 0.02 · halka kenarı)` üstüne çıktı; en kötü komşu üçgen kalitesi `surfaceImproveGain` (%1) kadar artmadı (dokunulan
  her üçgen testte olduğu için komşuya zarar da bu testle reddedilir).
- **[MAT / sınır]** Düğüm kendi CAD varlığında kalır ve halka üçgenleri 20° içinde kalır; halka boyundan yakın **başka** bir yüzey
  parçasıyla öz-kesişim bu testle görülmez (ölçümde `kesisen_cift = 0`, bölüm 8).
- BL var olduktan sonra yüzeye dokunan hiçbir yeni işlem eklenmedi.
- **[ÖLÇÜM]** swirler taban yüzeyi: 5 tur, 89364 aday, 4467 taşıma (4212 yüz içi, 255 eğri üstü); geri alınan: izdüşüm 2700, sapma
  298, kazanç yok 81899, ters dönme / sıfır alan / kısa kenar 0. Süre 0.14–0.16 s. Üçgen q: tüm ağ p5 0.889 -> 0.911, min 0.328
  (şerit, değişmez). Bölge (`b7`): dönüş q p5 0.900 -> 0.937, q min 0.699 -> 0.766; kanal şerit hariç q p5 0.886 -> 0.912; dönüş
  çokgeni uzama p95 1.32 -> 1.25, kısa kenar p5 0.681 -> 0.737. Hücre 101955 -> 101987. Aşağı akış: sıkıştırılan kolon 323 -> 235,
  katmansız 220 -> 242, pozitif olmayan izdüşüm 80 -> 93, PLANAR en kötü W 0.58 -> 0.80 (kötü), SC maks 129 -> 112.

## 8. Aşağı akış ve geçerlilik (swirler `new3ar`) [ÖLÇÜM]

`docs/yuzey_sonuc/akis.md` (log), `akis_checkmesh.json` (checkMesh v1912 `-allGeometry -allTopology`, `tools/poly_denetim.py`):

| ölçü | taban | a4 | a5 | b67 | rec |
|---|---|---|---|---|---|
| hücre | 101955 | 57311 | 102998 | 101965 | 109592 |
| swirler_wall duvar yüzü / tam katman / katmansız | 17712 / 17492 / 220 | 10348 / 10064 / 284 | 19700 / 19407 / 293 | 17734 / 17482 / 252 | 21153 / 20842 / 311 |
| sıkıştırılan kolon / sonlandırılan | 323 / 0 | 614 / 0 | 330 / 0 | 235 / 0 | 324 / 0 |
| BL d1 / T [mm] (aspectRatio: yüzey boyutuna bağlı) | 0.127 / 0.464 | 0.149 / 0.542 | 0.131 / 0.478 | 0.128 / 0.471 | 0.129 / 0.470 |
| pozitif olmayan duvar-normal izdüşümü | 80 | 223 | 32 | 90 | 80 |
| PLANAR tolerans üstü kalan / en kötü W | 5815 / 0.58 | 9754 / 1.24 | 5126 / 0.57 | 5540 / 0.80 | 4978 / 0.56 |
| non-ortho maks [°] | 67.5 | 68.7 | 66.4 | 66.4 | 69.8 |
| ortogonal kalite min; < 0.1 hücre | 0.200; 0 | 0.089; 1 | 0.154; 0 | 0.200; 0 | 0.179; 0 |
| SC (hücre) p50 / p99 / maks | 3.05 / 19.6 / 129 | 3.22 / 24.4 / 205 | 3.07 / 19.3 / 154 | 3.03 / 19.5 / 246 | 3.13 / 18.3 / 258 |
| BL-çekirdek arayüz R p50 / p90 / p99 (poly_denetim) | 2.69 / 8.30 / 17.5 | – | 2.66 / 7.21 / 16.4 | 2.70 / 8.44 / 17.7 | 2.67 / 7.13 / 16.1 |
| checkMesh başarısız denetim (face tets / concave cells / low vol-ratio) | 3 (372 / 24140 / 5) | – | 3 (70 / 25719 / 5) | 3 (366 / 23692 / 7) | 3 (260 / 26620 / 6) |
| checkMesh yüz düzlüğü min / warped yüz | 0.663 / 96 | – | 0.620 / 76 | 0.631 / 92 | 0.689 / 69 |
| poly_denetim sert denetimler | geçti | – | geçti | geçti | geçti |

checkMesh `-allGeometry` taban dahil her durumda 3 denetimde başarısızdır (yeni değil). (i) yüzeyinde: manifold olmayan / açık
kenar 0, yön tutarsız kenar 0, boş yüz 0, örneklenmiş öz-kesişim çifti 0 (taban, a4, a5, rec; `olcum.json` `gecerlilik`). SC maks tek
hücrenin değeridir ve koşudan koşuya büyük oynar; yüzdeliklerle okunmalıdır.

## 9. Doğrulama

- **Bayt özdeşliği (özellikler kapalı):** kutu (28242 hücre), sektör (8100), `new3ar` (101955), `new4` (123862): OpenFOAM
  `points/faces/owner/neighbour/boundary` ve Fluent `.msh`, `polyMesher_ref` ile aynı. Kapalı yazılan anahtarlar = hiç yazılmamış
  (pytest). Koşu kaydına yeni anahtarlar yalnız biri açıkken yazılır.
- **Belirlenimcilik:** seri ve OpenMP 1 / 2 / 4 iş parçacığı, bütün özellikler açık: kutu `10b97cf0…`, sektör `8ee2c2b4…`, swirler
  (`rec`) `80937636…` — dördü de aynı karma. Boyut geri çağrısı salt okunurdur.
- **Kabul testleri** (`tools/kabul_testi.py --hepsi --checkmesh`): son ikili, `first` ve `mevcut`: **339 geçti / 0 zorunlu / 2 zorunlu
  olmayan** (öncekiyle aynı). Deneme derlemeleri (varsayılanlar geçici değiştirilerek, depoya girmedi):
  `featureEdges wall + surfaceImprove on` (W) -> 339 / 0 / 2 (iki varyant); W + `faceSizing local` -> 339 / 0 / 2 (`first`);
  W + `narrowFaceCells 1` -> 339 / 0 / 2 (`first`); **W + `gapCells 5` -> 338 / 2 zorunlu / 1** (`first`; `aralik_2x`: BL üstleri
  0.745 + 0.751 = 1.496 > 1.456 mm; `kama_aralik`: en kötü dilim oranı 1.215); W + local + gapCells 5 + narrowFaceCells 1 -> 338 / 2 / 1
  (1.481 mm; 1.251). `ar` varyantı koşulmadı.
- **mm / cm:** kabul `birim_esdegerligi` deneme derlemelerinde geçti (wall + improve: 2966 / 2965 hücre; local + gap + narrow:
  2877 / 2835, %1.5 fark, tolerans %2). Birim testlerinde bütün kararlar mm ve m için aynı. Eşikler görelidir (`κ·köşegen < 1e-9`
  düz sayılır; halka kenarına göre oranlar).
- **Yapılandırma matrisi** (`rec` takımıyla, hepsi "mesh valid"): katmansız (41808 hücre), `boi` kutusu (111169), `faceSize
  chamber_wall 3.0` (135726), `maxCellSize 20` (109423), `new4.cfg` (132965), kutu (27750), periyodik sektör (5176; backend bu
  durumda kendisi `legacy` katmana geçer; periyodik eşleşme 596 / 596 yüz, `tools/chkmsh.py` geçti), swirler `layerMethod legacy`
  + `transition` katman (115815). Diğer modlarla: `auto + surfaceCurvature + gapCells + narrowFaceCells` (130997), `uniform +
  surfaceCurvature` (388543), `graded + gapCells` (114905), `local + surfaceCurvature off + gapCells` (79977).
- **Testler:** `pytest tests` 245 geçti, 1 atlandı (5'i yeni: `tests/test_yuzey_alani.py`); `tests/cpp/*.cpp` hepsi geçti
  (yeni `surf_tests.cpp`: 108 denetim — daire kiriş / sehim, şerit üzerinde yüz içi büyüme kapalı biçimi, ince duvar, periyodik bağ,
  paralel plaka aralığı, ince katı levha, açık sınır, dar şerit, kapağa taşınan özellik kimliği, iyileştirme geri almaları, mm / m);
  `bench/test_periodic.py` ALL PASSED (xvfb altında).
- **Resimler** (gerçek duvar çokgenleri, aynı kamera 25° / −35°, sektör 0–40°, düz gölgeleme): `docs/yuzey_sonuc/resim/
  kanal_taban_a5_rec.png`, `kanal_taban_a4_b67.png`, `donus_taban_a5_rec.png`. Bakıldı: `rec`'te kanal yan duvarı ve şerit çevresi
  daha küçük, daha düzgün çokgenlerle kaplı; dönüşte yüzün düz orta kısmında çokgenler büyüyor, kenarlara doğru küçülüyor (yüz içi
  yerel alan). Görsel benzerlik kanıt değildir; sayılar bölüm 0 ve 8'dedir.

## 10. `faceSizing uniform` geçersiz ağı (faz 1 gözlemi)

[ÖLÇÜM] `docs/yuzey_temel/uni/log_tam.txt`: yüzey geçerli ve kaliteli (178580 üçgen); hata BL / çekirdek birleştirmesinden sonra:
"after the join ... 6 cells below the limits (6 layer cells), invalid faces 2", ortogonal cilada geri alma, sonuçta non-ortho maks
92°, 2 negatif yüz piramidi. [HİP] Neden yüzey boyutlandırması değil, çok ince düzgün yüzeyde BL birleştirme / kalite aşamasıdır;
nedeni **belirlenmedi** ve kapsam dışı olduğu için düzeltilmedi. Not: `uniform + surfaceCurvature on + maxSize 2` koşusu geçerli
(388543 hücre) — bu, hatanın kendisini açıklamaz.

## 11. Cfg anahtarları ve log satırları (GUI için)

| anahtar | varsayılan | anlam |
|---|---|---|
| `faceSizing auto\|uniform\|graded\|local` | `auto` | `local`: konuma göre yerel alan (bölüm 3) |
| `surfaceCurvature on\|off` | `off` (`local` ile `on`) | son geçişte yerel CAD eğrilik sınırı |
| `surfaceGrowth <g>\|off` | `growthRate` | yüz içi büyüme (uzunluk oranı) |
| `gapCells <N> [patches a b ...]` | `0` (kapalı) | yakınlık: aralık boyunca N boyut |
| `gapAngle <derece>` | `45` | karşı duvar sayılma açısı |
| `narrowFaceCells <N>` | `0` (kapalı) | dar CAD yüzünde genişlik boyunca N boyut |
| `featureEdges cap\|wall` | `cap` | özellik kenarı kararının verildiği yüzey |
| `cadFeatures on\|off` (v33.2) | `on` | iki CAD yüzü arasındaki her kenar özelliktir (teğet dikişler dahil, iğne korumalı); `off` = v33.1 |
| `surfaceImprove on\|off` | `off` | BL öncesi CAD'e kısıtlı düğüm düzenleme |
| `surfaceImproveSweeps <n>` / `surfaceImproveGain <x>` | `5` / `0.01` | tur sayısı / kabul için en küçük göreli kazanç |

Sabit proje seçimleri (cfg'de değil, `pm_surf.hpp` `ImproveOptions`): dönme sınırı 20°, kısa kenar oranı 0.5, sapma payı 0.02.

Log satırları (hepsi `[SURF]` ile başlar; mevcut `[STAGE]`, `[BL]`, `[SIZE]`, ... biçimleri değişmedi):
`periyodik dugum_cifti=` · `egrilik kaynak= aci= dugum= h_istek= minSize_altinda=` · `yakinlik N= aci= kapsam= kaynak_ucgen= |
karsi_duvar= egik= acik_sinir= isabet_yok= gecersiz= | istek_dugum= D_min=` · `yakinlik h_min_engeli dugum= ...` · `dar_yuz N=
yuzu_kateden_ucgen= istek_dugum= genislik_min= h_min_engeli_dugum=` · `yuz_ici_buyume g= ... azaltilan_dugum= egim_maks once= sonra=
alfa_ustu_kenar_once=` · `alan dugum= ucgen= egri_parcasi= h=..  minSize_altindaki_istek=` · `iyilestirme ... tur= aday= tasinan=
... geri_alinan: izdusum= ters_donme= sifir_alan= kisa_kenar= sapma= kazanc_yok= | sabit: kose= periyodik=` · `iyilestirme
ucgen_kalite ... min a -> b, p5 a -> b` · `ozellik_kenari kaynak=duvar kenar= ozellik= (yama_siniri= aci=) CAD_egrisi_uzerinde=
(ozellik= puruzsuz_dikis=) yuz_ici_aci_ozelligi= | kalkmis_kenar= kapak_acisi_farkli: yalniz_kapakta= yalniz_duvarda=` ·
`ozellik_kenari yalniz_kapakta_ozellik_olurdu|yalniz_duvarda_ozellik (CAD egri kimligi:kenar) ...`.
Koşu kaydı (`polyMesher_kayit.json` ayarlar): yukarıdaki anahtarlar, yalnız biri açıkken.

## 12. Sınırlar ve KESİNLEŞMEYEN noktalar

1. **Yakınlık × BL aralık payı.** `gapCells` yüzeyi inceltince `L_b` ve onunla `c = 0.5 L_b` küçülür; aralık ≈ 2 × istenen BL
   kalınlığı olan kabul geometrilerinde iki BL üstünün toplamı aralığı aşıyor (2 zorunlu hata). [HİP] aralık payının yüzey
   boyutuna bağlı olması; BL tarafında doğrulanmadı ve düzeltilmedi. Bu çözülmeden `gapCells` varsayılan olamaz.
2. **Şeritler (0.173 mm) ve `minSize`.** Kanalın başlık istatistiklerini belirleyen şeritlerde en-boy ≥ 3.2 kalır; iyileşme
   `minSize`'ı küçültmek ya da şeridi geometride / sanal topolojide ele almakla olur. İkisi de bu işte yapılmadı.
3. **Yerel alan dönüş bölgesinde geçişi büyütüyor** (çokgen r_L p95 1.33 -> 1.51). `surfaceGrowth 1.1` azaltır (1.42) ama hücre
   artar; uygun değer ürün kararı.
4. **Eğrilik izotrop** (en büyük ana eğrilik): küçük eğrilik yönünde gereğinden ince. Yönlü (anizotrop) boyut yok.
5. **Taşıyıcı = birinci geçiş ağı:** D ve genişlik kaba üçgen merkezlerinden ölçülür; dışbükey köşe yakınında ışın karşı duvarı
   kaçırabilir (eğik sınıfı), kama kanalda ışın D'si en kısa uzaklıktan en çok 1/cos 45° büyük olabilir. Dar yüz ölçütü yalnız
   birinci geçişte üçgenlerin kat ettiği yüzleri görür.
6. **Kenar çevirme / böl / birleştir / yerel yeniden ağ** uygulanmadı (ölçülen ihtiyaç yok). Keskin CAD eğrisinin açı ölçütü
   altında kaldığı durumda zorla özellik yapılması (`cad` sınıflaması) bu adımda uygulanmadı (v33.1); v33.2'de `cadFeatures on`
   ile uygulandı (CAD yüzü farklı kenar özelliktir, açı eşiği yok; bkz. §6 v33.2 maddesi), `cadFeatures off` bu adımın davranışıdır.
7. **Köşe yakını uzun / sivri hücrelerin kimlikli ayrı raporu** eklenmedi; mevcut `en_uzun_10` ve `egri_gecen_cokgen` kullanıldı.
8. `featureEdges wall` yalnız `layerMethod first` + katman varken etkilidir (kapak yalnız orada duvardan ayrışır).
9. Süreler paylaşımlı 2 çekirdekli makinede; 3 tekrar verildi, fark gürültü düzeyinde (±1 s). `a2`–`a5n` tam ölçümleri adım 6–7
   eklenmeden önceki ikiliyle (sha `d756955a…`) alındı; boyut alanı kodu aynıdır ve son ikiliyle üçgen / hücre sayıları yeniden
   doğrulandı (a2, a4, a5, a5n).
10. Sahibin 40 açılı eski resmi için hiçbir sayı üretilmedi (dosyaları yok). `c40` yeniden koşulmadı. Fluent referans ağı ölçülmedi.
11. İkinci kanat halkası (yüz 69..92) dört bölgenin dışında; ölçülmedi.
