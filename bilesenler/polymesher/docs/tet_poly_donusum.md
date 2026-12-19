# Tet → poly dönüşümü ve topolojik temizlik

Kapsam: çekirdek tetlerinin dual çokyüzlü ağa çevrilmesi, dual nokta seçimi, tet bozulma ölçüleri, çokgen
alan/merkez, ortogonal kalite, kısa kenar birleştirme, küçük yüz kaldırma ve nokta yumuşatma. Yüz düzlemselliği
(warp) aşaması bu belgenin konusu değildir (`pm_planar.hpp`, ayrı dal).

Kaynak: `pm_dual.hpp` (kurallar ve düzenlenebilir ağ; yalnız standart kütüphane), `pm_dualhost.hpp`
(`polyMesher.cpp` içine gömülü yapıştırıcı: raporlar, aşamalar), `tests/cpp/dual_tests.cpp` (225 denetim).

Etiketler

- **NETLEŞMİŞ YEREL KURAL**: ürün sahibinin yayımlanmış belgeden aktardığı, tek bir dalın kuralı. Varsayılan
  değer olarak kullanılır; her akışta geçerli olduğunun kanıtı değildir.
- **PROJE KARARI**: polyMesher'ın kendi tercihi; ayarlanabilir, gerekçesi ve ölçümü aşağıda.
- **KESİNLEŞMEYEN**: açık bırakılan nokta; tahmin edilmedi, ne kullanıldığı yazıldı.

Hiçbir kural bir ticari yazılımın davranışı olarak sunulmaz; herhangi bir referans yazılımla eşdeğerlik iddiası
yoktur. Bütün sayılar bu depodaki ölçümlerdir (2026-11-20, seri derleme, `run/` girdileri).

## 1. Denetim: mevcut kod ile gereksinimler arasındaki farklar (değişiklikten önce)

| Konu | Dosya / fonksiyon | Bulgu |
|---|---|---|
| Veri modeli | `PolyMesh`, `RawFace`, `assemble` (`polyMesher.cpp`) | Yüz normali owner → neighbour, sınır yüzü dışa; iç yüzler (owner, neigh) sıralı. Gereksinimle uyumlu. |
| Dual topoloji | `buildDual` | Tet düğümü → hücre, tet kenarı → iç yüz (kenar halkasındaki tetlerin dual noktalarından geçen çokgen), tet → nokta. Keskin iç-bükey kenarda hücre ikiye bölünür (`nSplit`). "Birkaç bütün tetin kümesi" değildir; tet/hücre oranı hedeflenmez. Doğrulandı (bölüm 2). |
| Dual nokta | `tetDualPoint` | Çevrel merkez kapalı formülü gereksinimdekiyle aynı (det = 2D). Güvenli bölge dışındaysa ağırlık merkezine karıştırma: p = c_ağ + α (c_çev − c_ağ), en küçük barisentrik koordinat λ_i < β = 0.04 ise α ≤ (0.25 − β)/(0.25 − λ_i); kalite onarımı (`main`, "repair" döngüsü) kötü hücrelerin tetlerinde α'yı 0.5, sonra 0 ile sınırlar (α = min(α_onarım, sınırlar)). **Fark**: dejenere tetik mutlak toleranstı (`|det| < 1e-300`), birime bağlıydı; negatif D için ayrı dal yoktu; üçgen çevrel merkezi / kenar ortası seçenekleri yoktu. |
| Tet ölçüleri | tet aşaması raporu (`main`) | Yalnız `[TETQ]` (gamma) vardı; S_size / S_shape yoktu. |
| Yüz merkezi/alanı | `faceGeom` | Alan vektörü gereksinimle aynı. Merkez: düğüm ortalaması etrafında yelpaze, **işaretsiz** ağırlık (OpenFOAM v1912 ile aynı). **Fark**: işaretli ağırlık yok; içbükey/katlanmış yelpazeli yüzlerde merkez farklı (bölüm 5). |
| Ortogonal kalite | `orthogonalQuality` (`pm_blhost.hpp`) | q1, q2 tanımı gereksinimle aynı; sınır yüzünde komşu terimi yok. **Fark**: cyclic yüzler sınır gibi (yalnız q1); sıfır payda `+1e-300` ile 0 sayılıyor; tanım/yön/kapsam satırı yoktu. |
| Kısa kenar / küçük yüz | `collapseTinyBadFaces` | Yalnız kalite sınırını aşan küçük iç yüzleri noktaya çökertiyor (alan < 0.05 / 0.3 × hücre ortalama yüz alanı). **Fark**: aday kuralları (kenar oranı, mutlak/göreli alan kapıları), prizma dalı, neden sayaçları, yerel geri alma yok. |
| Yumuşatma | `QualityOptimizer`, `polishOrthogonal`, `blValidateColumns` | Gradyan tabanlı, geri almalı nokta taşıma; sütun doğrulama; OQ cilası. **Fark**: örneklemeli hedef arama, pertürbasyon, BL yol düzeltmesi ve geçiş izdüşümü yok. |

Mevcut özellikler değiştirilmedi; yeni mantık `pm_dual.hpp` içinde, `polyMesher.cpp` değişiklikleri yerel
(include, `Config::dual`, `readConfig` son dalı, `faceGeom` seçeneği, `tetDualPoint` tetiği, rapor/aşama çağrıları).

## 2. Dual topoloji doğrulaması (`dualVerify on`, `[DUAL] dogrulama`, `[DUAL] hacim`)

Her çalıştırmada: (1) hücre sayısı = tet düğümü + bölünme; (2) her tet noktası tam olarak dört köşesinin
hücrelerinde kullanılıyor; (3) her iç yüz bir tet kenarına ait ve noktaları o kenarın halkasındaki tetler;
(4) bilgi olarak V_hücre / Σ(V_tet/4).

| Vaka | tet düğümü | hücre | bölünme | dört köşe hücresinde olmayan tet | halkaya uymayan yüz | Σhücre/Σtet − 1 | iç düğümde V_hücre/Σ(V_tet/4) min / p50 / max | tet/hücre |
|---|---|---|---|---|---|---|---|---|
| kutu | 11193 | 11193 | 0 | 0 | 0 | 5.0e-4 | 0.820 / 1.002 / 1.275 | 4.69 |
| new3ar | 32317 | 33567 | 1250 | 0 | 0 | 1.3e-3 | 0.805 / 1.013 / 1.263 | 3.99 |
| new4 | 31344 | 32566 | 1222 | 0 | 0 | 1.7e-3 | 0.790 / 1.013 / 1.271 | 3.92 |
| sec | 2664 | 2664 | 0 | 0 | 0 | −1.4e-4 | 0.847 / 1.002 / 1.202 | 3.73 |

Bulgu: topoloji tanıma uyuyor. Geometrik olarak hücre, ağırlık merkezli alt bölgelerin (24 alt tetin 6'sı = V/4)
birleşimine **eşit değildir**: yüzler kenar ortası / yüz merkezi noktalarını içermez, dual noktalar çevrel
merkeze yakındır; oran 0.79–1.28 arasında dağılır. Σhücre/Σtet farkı sınır noktalarının CAD'e izdüşümünden gelir.
Tet/hücre oranı yalnız bilgidir.

## 2a. Yansıyan kenar bölmesinin güvenlik ağı (`[DUAL] reflex splits refused`, kayıt `dual`; v33.1 WP3)

Keskin iç-bükey (yansıyan, akışkan açısı > `splitAngle`) kenar zincirindeki bir tet düğümünün hücresi, açıortaya yakın
bir tet yüzü yelpazesi boyunca ikiye bölünür (`buildDual`: halka / bölme konumu, `decide`, kabul döngüsü). Yüzey ağında
duvara dik duran bir üçgen (kapak üçgeni, mikro kenar iğnesi; `docs/yuzey_denetim.md`) varsa bölmenin bir parçası
**dejenere** olur: sıfır kalınlıklı 2 yüzlü hücre (duvar yüzü ile bölme yüzü aynı dört nokta), komşularının 1e-10'u
kadar hacimli ya da ters dönmüş hücre. Bu parçaların bütün noktaları sınır noktası olduğundan sonraki aşamalar
(POLYQUALITY, PLANAR, AUTO-BL yerel onarım) onaramaz.

Kural (**PROJE KARARI**, `pmd::splitPieceDegenerate`, `pm_dual.hpp` bölüm 8): bir parça dejeneredir, eğer
(1) yüz sayısı < 4, ya da (2) iki yüzü aynı nokta kümesinde, ya da (3) hacmi V_k ≤ 1e-6 × ref (ref = |V_1| + |V_2|
ile köşenin tet hacim payı Σ V_tet / 4'ün büyüğü; negatif ya da NaN hacim dejeneredir). Hacim CHECK ile aynı
`faceGeom` ile, kapalı parçanın yüzleri üzerinden diverjans toplamıdır; ölçeksizdir (mm / m aynı karar).

Uygulama: dual bir kez kurulur (`buildDualOnce`); bitmiş ağda bölünmüş her hücrenin iki parçası seri olarak
denetlenir (`dualDegenerateSplits`, yalnız okuma: iş parçacığı sayısından bağımsız). Dejenere parça yoksa ağ olduğu
gibi döner (**sınıf A**: log ve kayıt da değişmez). Varsa o köşelerin bölmesi reddedilir (hücre bölünmeden kalır)
ve dual yeniden kurulur; sınır noktalarının CAD izdüşümleri ilk kurulumdan yeniden kullanılır (yeni `closestPoint`
çağrısı yok). En çok iki ek tur; sonda kalan dejenere parça sayısı raporlanır. Test kancası (yalnız karşılaştırma):
`PM_TEST_HOOKS=1 PM_DUAL_GUARD=0` ağı kapatır.

POLY onarım döngüsü (kötü hücrelerin tetlerinde α → 0.5 → 0, `redualPoints`) dual noktalarını taşır; bir parça
ancak bundan sonra dejenere olabilir. Bu yüzden aynı denetim onarım döngüsünün sonunda (kısa yüz çökertmesinden
önce) bir kez daha yapılır: bulunursa o bölmeler de reddedilerek dual (gevşetilmiş α ile) yeniden kurulur ve onarım
döngüsü tekrarlanır (en çok iki tur; log: `    [DUAL] N reflex split(s) with a piece made degenerate by the repair:
built again without them`). Dejenere parça yoksa bu denetim de yalnız okur.

Log / kayıt (yalnız ret olduğunda): `    [DUAL] reflex splits refused (degenerate piece): N at (x, y, z) ...`;
`polyMesher_kayit.json` → `"dual": {"reddedilen_bolme": N, "kalan_dejenere_parca": M, "gecis": p, "konum": [...]}`
(son kurulan POLY'nin; `gecis` AUTO-SURF / AUTO-BL geçişi).

Ölçülen marj (en küçük sağlıklı parça V_k / ref): swirler_255k 0.072 (1649 bölme), run/accept basamak 0.40,
l_kanal 0.42; gen5 katmansız yüzeyinde kusur dışındaki en küçük 0.027, kapak yanındaki ince ama geçerli parçalar
4.2e-5 … 1.7e-4 (kabul). Reddedilenler: mikro kenar −2.1e-7 … −1.5e-7 ve 4.1e-10, kapak taban düğümü −490 … −24
(ters, tet payına göre).

Etkisi (temizliksiz kapaklı yüzey):

| Vaka | v33 | WP3 |
|---|---|---|
| gen5 walls 3 katmansız (`surface.pmsurf`, 2 iş parçacığı) | 2453 bölme; negatif hacim 3, ters piramit 55, açıklık 0.99, > 70° 49 yüz | 9 bölme reddedildi (745 ±96.4, 645 ±96.4, 609.46 ±96.4); negatif hacim 0, < 4 yüzlü hücre 0, `cift_yuz` 0, açıklık 1.8e-16; ters piramit 27, > 70° 28 yüz (kalite sınırı aşımı kalıyor: MESH INVALID) |
| run/accept mikro_kose_bl_yok (WP5) | negatif hacim 1, `cift_yuz` 1 (2 yüzlü hücre), ters piramit 6 | 2 bölme reddedildi; negatif hacim 0, `cift_yuz` 0; ters piramit 8 |

Sınır: ağ dejenere hücreyi önler, kapağı gidermez. Bölünmeden kalan kapak taban hücresi 270° sarar, içbükeydir; yüz
piramitleri negatif kalabilir (ağ yine geçersiz sayılır). Asıl çözüm yüzey hijyenidir (K1: kapak / mikro kenar
temizliği); bu ağ yalnız onun kaçırdığı kusurun sıfır kalınlıklı hücreye dönüşmesini engeller.

### 2a.1 Periyodik yamalar (v33.7, v33.9)

Refleks bölme ve onun zincir ucu devamı, düğümün çevresindeki **çekirdek tetlerinden** karar verir; tetler periyodik
değildir. Periyodik bir çiftin iki yanında farklı karar verilirse sınır noktaları artık birbirinin görüntüsü olmaz ve
`pairPeriodicPoints` durur: `periodic patches A/B do not match under the given transformation: point (...) mapped to
(...), nearest point of B at d (local edge d), already taken by another point`.

- v33.7: periyodik yama üçgenlerinin düğümlerinde hücre bölünmez (`[PERIODIC] refleks_bolme_reddi dugum=N`).
- v33.9: bu düğümler `buildDual`'a ayrı bir maske (`perVertex`) olarak verilir; artık DualGuard listesinden geçmez
  (`[DUAL] reflex splits refused` satırı ve kayıttaki `reddedilen_bolme` yalnız dejenere parçaları sayar; maske
  `PM_DUAL_GUARD=0` ile de geçerlidir).
- v33.9: **zincir ucu yükseltmesi.** Bir refleks kenar zinciri bir duvara bittiğinde (kanat kenarı uç duvara varır),
  bölmeyi duvar boyunca sürdürmek için uç düğümdeki bir duvar kenarı özellik kenarına yükseltilir; kenar halka
  açılarından / açıortaydan, yani yine tetlerden seçilir ve orta noktası bir sınır noktası olur. Zincir ucu periyodik
  yamadaysa (periyodik düzlemden periyodik düzleme uzanan basamak / yay kenarı) iki yan farklı kenarı yükseltebilir;
  yükseltilen kenarın orta noktasının karşı yanda görüntüsü olmaz (saha vakası: 45° sektör, yay eğrisi x = -10,
  r = 67'de; hatalı nokta köşeden 0.5 mm, yükseltilen kenarın orta noktası). Periyodik yamadaki zincir ucu artık
  yükseltilmez, periyodik düğüm de yükseltilen kenarın uzak ucu olamaz: `[PERIODIC] zincir_ucu_atlanan=N (periyodik
  yamada biten refleks kenar zinciri: duvar kenari ozellik kenarina yukseltilmedi)`. Bu, `splitAngle 360` geçici
  çözümünün (refleks haritası boş, yükseltme yok) yerine geçer. Test kancası: `PM_TEST_HOOKS=1 PM_PERIODIC_CHAIN_END=1`
  eski yükseltmeyi geri getirir (yalnız karşılaştırma).
- v33.9: **çakışık noktalar.** CAD sıkışma noktasında (iki akış hacmi parçası tek noktada değiyor) her periyodik
  yanda aynı konumda iki ayrı nokta bulunur. En yakın nokta tek başına kd-ağacının seçimi olur (çapraz eşleşme ya da
  "already taken"). `pairPeriodicPoints` belirsiz noktaları ikinci geçişte, zaten eşlenmiş bir yüz komşusunun
  görüntüsüyle B yanında yüz paylaşan adayla eşler (`    [PERIODIC] cakisik_nokta_eslestirme A/B: N nokta yuz
  komsulugu ile eslendi`); BL-first'ün yüzey düğüm çiftleri (`perPairs`) aynı durumda CAD yüzleriyle eşlenir (`[PERIODIC]
  cakisik_dugum_eslestirme`). Belirsizlik yoksa yol, sıra ve sonuç önceki gibidir.

Periyodik yaması olmayan ağlar bayt bayt aynıdır (maske boş işaretçi). Testler: `tests/test_periyodik_zincir_ucu.py`,
`tests/data/periyodik/basamakli_sektor[_bl].cfg` (`tests/mimesh_kapi.sh`). Nokta teması ve katmanlar için
`layerPinchPoint` (polyMesher.cpp başlığı, `DERLEME.txt`).

## 3. Tet merkezi ve dejenerasyon

Yön: (p0, p1, p2, p3) pozitif ⇔ D = a·(b×c) > 0, a = p1−p0, b = p2−p0, c = p3−p0; V_s = D/6.
`circumcentre` kapalı formül; `circumcentreLinear` bağımsız 3×3 çözüm (kısmi pivotlu Gauss).
Test: 100 000 rastgele tekil olmayan tet, en büyük göreli fark **1.2e-13**, eş-uzaklık hatası 8.6e-14; 92 380'inde
çevrel merkez tetin dışında.

- **NETLEŞMİŞ YEREL KURAL** dejenere tetik: D² ≤ 1.3888858201e-26 · m³, m = (|a|²+|b|²+|c|²)/3 (`dualDegenerate`).
  İki taraf da uzunluk⁶. Test: 198 803 ince tette mm/m/inç ölçeklerinde karar farkı 0; eşiğin %1 yakınındaki 282
  tette ikili ölçeklerde (1024, 1/1024) fark 0. Not: eşikteki |D| üçlü çarpımın birkaç yüz yuvarlama birimidir;
  ikili olmayan ölçekte eşiğin ~%0.1 yakınında yuvarlama kararı değiştirebilir. Tetik tek başına sayısal güvenlik
  sayılmaz. Ölçülen ağlarda tetiğe takılan tet: 0.
- **PROJE KARARI** D ≤ 0 (ters tet) hiçbir zaman çevrel merkez hesabına girmez: ağırlık merkezi, `dejenere_tetik`
  sayacında ve `[DUAL] UYARI` satırında raporlanır.
- **PROJE KARARI** `dualCentre blend` (varsayılan; önceki davranış): çevrel merkez, güvenli bölge β
  (`dualSafeZone 0.04`) dışındaysa ağırlık merkezine doğru çekilir. β koruması kaldırılmadı.
- **PROJE KARARI** `dualCentre staged` (varsayılan **kapalı**): tetik/D≤0 → ağırlık merkezi; S_size > 0.99 →
  ağırlık merkezi; çevrel merkez güvenli bölgede ve S_size ≤ 0.98 → çevrel merkez; aksi halde çevrel merkezin
  en küçük barisentrik koordinatının karşısındaki üçgen seçilir: üçgen çevrel merkezi (yan testlerden
  [(v−u)×(w−u)]·(x−u) geçerse), geçmezse en uzun kenarın ortası; ikisi de tet sınırında olduğu için güvenli
  bölgeye çekilir (sıfır alan/sıfır kenar kabul edilmez). 0.98 / 0.99 eşikleri **NETLEŞMİŞ YEREL KURAL** değerleridir;
  hangi dalda hangisinin kullanıldığı bu projenin kararıdır.
  Ölçüm (diğer yeni özellikler kapalı): kutu maks. non-ortho 64.7 → 55.0, OQ min 0.2326 → 0.2234; new3ar non-ortho
  65.1 → 68.1, kötü ayrışım-teti yüzü 568 → 658, en küçük yüz alanı 6.4e-4 → 9.5e-5; sec OQ min 0.2034 → 0.1965.
  Tutarlı fayda yok → kapalı.

Dal sayıları (`[DUAL] merkez`, blend): new3ar çevrel 44084 / karışım 84721 / ağırlık 5063 (onarımla gevşetilen 5964);
new4 41365 / 81611 / 4694; kutu 22212 / 30305 / 0; sec 3538 / 6386 / 0. Daha az karışım bir hedef değildir.

## 4. Tet bozulma ölçüleri (`[TETD]`, küçük daha iyi; nihai poly OQ sınırından ayrıdır)

- S_size = 1 − V_s/V_ideal, V_ideal = 8/(9√3) R³. **NETLEŞMİŞ YEREL KURAL** negatif oran dalı: q < 0 için
  q' = min(q, −2.220446049250313e-13), S = 1 − q' (> 1; [0,1]'e kırpılmaz). D = 0 → S = 1, ayrı sayılır (`sifir_D`).
- S_shape = 1 − 6√2 V_s / m6^{3/2}; ters tette > 1.
- Test: düzgün tet S_size = S_shape = 0; köşe tet 0.5 ve 1 − √2/1.5^{1.5}.

| Vaka | S_size maks / ort | > 0.98 | > 0.99 | S_shape maks / ort |
|---|---|---|---|---|
| kutu | 0.946 / 0.369 | 0 | 0 | 0.764 / 0.268 |
| new3ar | 0.973 / 0.429 | 0 | 0 | 0.833 / 0.311 |
| new4 | 0.983 / 0.436 | 2 | 0 | 0.861 / 0.317 |
| sec | 0.941 / 0.414 | 0 | 0 | 0.709 / 0.295 |

## 5. Çokgen alanı ve merkezi (`[FACEGEOM]`)

`polyAreaVector`, `polyFanArea`, `polyCentreSigned` (işaretli yelpaze ağırlıkları; payda ≤ 1e-12·Σ|w| ise r).
Gerçek fark: kodun merkezi işaretsiz ağırlık kullanır. Nihai ağlarda yelpazesi katlanan yüz sayısı ve en büyük
merkez farkı / √A: kutu 8 (0.16), new3ar 418 (1.84), new4 535 (1.37), sec 7 (0.35); toplam yüzlerin < %0.1'i.
Bu yüzlerde |A| ile yelpaze alanı toplamı da ayrışır (en çok +%95).

- **PROJE KARARI** `faceCentre openfoam` varsayılan kalır: `checkMesh` v1912 ve `pmgui/quality_geometry.py` aynı
  işaretsiz tanımı kullanır; arka uç, GUI ve checkMesh sayıları tutarlı kalır. `faceCentre signed` seçenektir
  (ölçüm: new3ar/new4 OQ ve non-ortho ±gürültü düzeyinde değişti, tutarlı fayda yok).
- W = 0 olan (net alanı sıfır) katlı çokgende kural gereği bütün ağırlıklar pozitiftir; test edildi.

## 6. Ortogonal kalite (`[OQ]` satırı)

Q = min_yüz(q1, q2), q1 = A·d_f/(|A||d_f|), q2 = A·d_n/(|A||d_n|), A hücreden dışa; büyük daha iyi; kapsam bütün
hücreler; sınır ve cyclic yüzde yalnız q1; baffle yok; sıfır payda 0 sayılır. Yumuşatma/temizlik içindeki yerel
ölçü J = 1 − Q aynı tanımdır; hacim ≤ 0, alan = 0, |d_f| = 0 veya pozitif olmayan piramit → geçersiz (J = 3),
çakışık hücre merkezleri → q2 = −1.

Arka uç ↔ GUI (`fluent_orthogonal_quality`), varsayılan çıktılar: kutu 0.250092 / 0.250092, new3ar 0.233348 /
0.233348, new4 0.0981684 / 0.098168, sec 0.255178 / 0.255178; 0.1 altı hücre sayıları eşit. **Fark (KESİNLEŞMEYEN)**:
GUI cyclic yüzde dönüştürülmüş komşu merkezini kullanır ve tet/prizma/piramit hücrelerde min(orthogonality,
1 − skewness) alır; arka uç almaz. Ölçülen dört vakada sonuç değişmedi.

## 7. Kısa kenar birleştirme (`edgeMerge on`, `[TOPO] kisa_kenar`)

Aday (yalnız aday): aynı yüzün ardışık kenarları için (h_min > 0 ve l < h_min) veya R_c² l1² < l2² veya
R_c² l2² < l1² (kesin eşitsizlik). Genel hücre R_c = max(R0, 2 AR_c); prizma hücresi R0 ve koruma l² < H_min²
(kapak merkezleri arası uzaklık; duvar-normali kalınlık değildir).
Test: R = 20, uzun 1 mm: 0.049 mm aday, 0.05 mm değil (mm ve m'de).

- **PROJE KARARI** `edgeMergeRatio 20`: belgedeki 20–200 önerisi öneridir. Ölçüm: R0 = 20 ile new3ar 91, new4 204
  aday; daha büyük R0 daha az aday verir. `edgeMergeMinLength 0` (kapalı).
- **PROJE KARARI** AR_c = hücre merkezinden {yüz düzlemine normal uzaklık, düğüm uzaklığı} en büyük / en küçük.
- **PROJE KARARI** prizma hücrelerinde yalnız kapak yüzleri incelenir (katman yolu kenarları aday olmaz).
- Uygulama kapıları (`Work::tryMerge`, atomik, başarısızsa önceki ağ aynen döner): koruma (iki sınır noktası
  `sinir`; özellik kenarı/yama sınırı `ozellik_kenari`; BL yapısı noktası `prizma`), bağlantı (hücre ≥ 4 yüz, yüz ≥ 3
  ayrık nokta, her kenar tam iki yüzde ters yönde, aynı noktalı iki yüz yok), geometri (alan ≠ 0, hacim > 0,
  piramit > 0), kalite (etkilenen hücrelerin en kötü J'si max(önceki, 1 − `cleanupMinQuality 0.2`) üstüne çıkamaz).
  Bir korunan nokta varsa serbest nokta onun üzerine taşınır; iki serbest nokta orta noktada birleşir.
- Aşama denetimi: sonuç ağı kapalı, sıralı, hacmi aynı (1e-9), geçersiz/sınır dışı hücre sayısı artmamışsa kabul;
  yoksa tamamı geri alınır. BL-first'te birleşimden sonra, diğer akışlarda çekirdekte (katmanlardan önce) çalışır.

## 8. Küçük yüz adayları ve kaldırma (`smallFace on`, `[TOPO] kucuk_yuz`)

- **NETLEŞMİŞ YEREL KURAL** A_sliver = 1e-8 L_min²/N, L_min = sınır kutusunun en küçük boyutu; N < 1 → 0.
  (v33.2) `minSize` verilmişse tavan: A_sliver = min(1e-8 L_min², (minSize/4)²) / N. Gerekçe: L_min yalnız uzak alanla
  büyür; gen5'te kutu ±1.36 m → ±25 m iken A_lim 0.0496 → 25 mm² oldu, 5 mm'lik duvar ağının 2.1 milyon yüzü "mutlak"
  aday sayıldı (494 bin kaldırma, kalite geri alındı, kısmi kabul turları). Tavan yalnız L_min / minSize > 2500 iken devrede
  (ölçülen en büyük oran gen5: 2227; tüm REG-A / kabul / bench vakalarında değer bit bit aynı). Günlük etiketi tavan
  devredeyse `(minSize/4)^2/N < 1e-8 Lmin^2/N`.
  **KESİNLEŞMEYEN**: N'nin anlamı; `smallFaceSliverCount 1` kullanılır. `smallFaceMinArea` verilirse o geçerlidir.
- **NETLEŞMİŞ YEREL KURAL** göreli kapı: (A_f < f_c S_c ve S_c/A_f > 10γ) veya (A_max/A_f > R_f ve A_max/A_f > 5γ);
  komşu yoksa kabul, prizma komşusu ret, diğer komşu: A_f < f_n S_n veya S_c > 50 S_n.
- **PROJE KARARI** f_c = 1e-3, R_f = 1e3, γ = 20, f_n = 1e-3 (`smallFace...`). Gerekçe: ölçülen hücre başına
  en küçük/en büyük yüz oranı p0.1 ≈ 4e-3; bu değerlerle swirlerde 65–73 yüz (yüzlerin ~%0.015'i) aday olur.
  **KESİNLEŞMEYEN**: γ'nın kullanıcı ayarı karşılığı; iki pozitif hücre skalerinin oranı dalı
  (`scalarRatioExceeds`, test edildi, akışta kullanılmıyor; skaler hacim olarak adlandırılmadı).
- Kaldırma yolları: üçgen → en kısa kenar birleştirilir (sonra diğer kenarlar, sonra noktaya); dörtgen → toplamı
  kısa olan karşılıklı kenar çifti (sonra diğer çift, sonra noktaya); çokgen → noktaya. Hepsi aynı kapılardan
  geçer; yüz listeden silinmez, komşu hücreler yeniden kurulur; geçemezse yüz kalır ve nedeniyle raporlanır.
  Sınır yüzü kaldırılmaz (`sinir yuzu` sayacı).

Ölçüm (birleşimden hemen sonra, varsayılan ayar):

| Vaka | kenar adayı | uygulanan | ret (neden) | yüz adayı | kaldırılan | kalan | <1/20 kenar oranlı yüz | A_min/A_max < 1e-2 hücre | en küçük yüz alanı |
|---|---|---|---|---|---|---|---|---|---|
| kutu | 5 | 5 | 0 | 54 | 54 | 0 | 20 → 10 | 333 → 234 | 1.16e-3 → 1.16e-3 |
| new3ar | 91 (+3) | 88 (+1) | 3 kalite | 65 | 65 | 0 | 223 → 59 (nihai) | 815 → 674 | 6.4e-4 → 1.43e-3 |
| new4 | 204 (+15) | 189 | 14 kalite, 1 hacim | 73 | 72 | 1 prizma | 476 → 147 | 801 → 655 | 1.9e-4 → 6.1e-4 |
| sec | 0 | 0 | 0 | 3 | 3 | 0 | 8 → 9 | 49 → 45 | 4.35e-3 → 6.41e-3 |

Prizma (BL) hücrelerinde aday çıkmadı (0); çıksa bile iki ucu korunan kenar `prizma` nedeniyle reddedilir:
**katman hücrelerinde topoloji değiştiren işlem yapılmıyor** (sınırlama).

## 9. Yumuşatma (`[SMOOTH]`)

Tek bir evrensel ortalama yoktur; her işlem aday üretir, kabul ayrı karardır.

**(a) Hedef arama** (`smoothTarget on`). **NETLEŞMİŞ YEREL KURAL**: t = taşınan düğümü içermeyen (etkilenen
hücrelerin) yüz merkezlerinin ortalaması; x_k = x0 + (k/10)(t − x0), k = 1..10; başlangıç adaydır; yalnız kesin
küçük J; eşitlikte önceki aday. Test: gerçek minimum 0.63'te iken **0.6 örneği** seçilir (aradaki minimum
bulunmaz).

**(b) Pertürbasyon** (`smoothPerturb on`). **NETLEŞMİŞ YEREL KURAL**: δ = min(d_ort/K, d_min/4), uzaklıklar etkilenen
hücrelerin diğer düğümlerinden, tekrar eden düğüm tekrar sayılır; s_{n+1} = (3877 s_n + 29573) mod 139968,
u = s/139968, x'_j = x_j + δ(u_j − 1/2). **KESİNLEŞMEYEN**: K'nin kullanıcı karşılığı; `smoothPerturbK 4`,
`smoothPerturbTries 4`, `smoothPerturbSeed 1` **PROJE KARARI**. Test: 10 000 çekimde aralık [0,1), |dx_j| ≤ δ/2,
|dx| ≤ √3 δ/2, iki koşu aynı.

(a) ve (b) için **PROJE KARARI**: OQ'su `smoothQuality 0.25` altındaki hücrelerin düğümleri seçilir; düğüm
sırası artan kimlik, seri (iş parçacığı sayısından bağımsız); en çok `smoothPasses 10` tur. Amaç: etkilenen
hücrelerin en kötü J'si. Ek korumalar (ölçümle eklendi; korumasız ilk sürüm sınır dışı hücre ürettiği için aşama
geri alınıyordu): non-ortho / skewness sınırını (ve `optimizeMargin` paylı sınırı) aşan yüz sayısı artamaz;
kötü ayrışım-teti yüzü artamaz; yüz düzlüğü min(önceki, `smoothMinFlat 0.75`) altına inemez; katman noktaları
(`smoothLayerPoints on`) için sütun sırası (adım, birleşim sonrası boyunun ≥ %15'i), yer değiştirme ≤ 0.9 ×
sütun yüksekliği ve duvar-normali izdüşümü pozitif olan adım pozitif kalır. Sınır ve periyodik noktalar sabittir.
Aşama denetimi: geçersiz/sınır dışı hücre artmamış, sütun doğrulaması temiz, OQ min ve 0.1 altı sayısı
kötüleşmemişse kabul; yoksa bütün konumlar geri alınır.

Seçim eşiği ölçümü (new3ar, yalnız a+b): 0.20 → değişiklik yok (zaten 0 hücre); 0.25 → 0.25 altı 615 → 1–2;
0.30 → new4'te aşama geri alındı. Tek tek: yalnız (a) new3ar 615 → 60, yalnız (b) 615 → 1; birlikte en iyi.
`smoothLayerPoints off` ile new3ar 615 → 555 (kazanç katman noktalarının hareketine bağlı).

**(c) BL yol düzeltmesi** (`layerPathCorrect`, varsayılan **kapalı**). x' = (d_v u + d_u v)/(d_u + d_v).
**NETLEŞMİŞ YEREL KURAL**: iki yan kenar da iki yol uzaklığından uzunsa ve J_eski > 0.99 ise uygulanır; S_yeni >
J_eski veya (S_yeni > 0.99 ve S_eski < 0.99) ise geri alınır; en çok üç başarılı tur. 0.99 poly bozulma ölçüsüdür.
**PROJE KARARI**: çokgen kapakta "iki yan kenar" = düğümün bütün yan kenarları.

**(d) BL/poly geçiş izdüşümü** (`layerTransitionProject`, varsayılan **kapalı**). n = ilgili prizma üst
kapaklarının **birim** normallerinin toplamının normalize edilmişi; sıfır toplam geçersizdir (sayılır,
normalize edilmez); x' = b + [(x−b)·n] n. **NETLEŞMİŞ YEREL KURAL**: J_eski > 0.99 ise denenir; J_yeni ≤ J_eski ve
J_yeni ≤ 0.99 değilse geri alınır; n·d < 0.15 dalında aday x' = (x + u + H n)/2. **PROJE KARARI**: b = sütunda bir
alt düğüm; H = o kapakların prizmalarındaki en küçük kapak-merkezi uzaklığı; teğet dalında kabul J_yeni < J_eski.

(c)/(d) ölçümü: new3ar'da J > 0.99 hücre 2 → 1 (yol 21 denendi / 14 kabul; izdüşüm 3 / 1; teğet 10 / 3),
new4'te J > 0.99 hücre yok (teğet 19 / 11), keskin_kama'da 15 → 15 (yol 60 / 19, izdüşüm 10 / 0). O aşamada OQ min
ve 0.1 / 0.2 altı sayıları **değişmedi**. Ölçülebilir doğrudan fayda gösterilemedi → kapalı.

BL kalınlığı mutlak korunmaz; ölçüm (`tools/bl_olcum.py`, yama medyanları, önce → sonra):

| Vaka / yama | h1 | T | min izdüşüm | pozitif olmayan izdüşüm | başlangıçtan sapma |
|---|---|---|---|---|---|
| kutu / walls | 0.187785 → 0.187785 | 0.683539 → 0.683539 | 0.102 → **0.031** | 0 → 0 | 0.013 → 0.168 |
| new3ar / plenum_wall | 0.394591 → aynı | 1.436219 → aynı | 0.112 → aynı | 0 → 0 | 0 → 0 |
| new3ar / chamber_wall | 0.468511 → aynı | 1.705381 → aynı | 0.096 → aynı | 0 → 0 | 0 → 0 |
| new3ar / swirler_wall | 0.126911 → 0.126984 | 0.462611 → 0.464411 (+%0.39) | −0.041 → **−0.090** | 98 → 80 | 0.552 → 0.552 |
| new4 / plenum_wall | 0.328826 → aynı | 1.765017 → aynı | 0.093 → aynı | 0 → 0 | 0 → 0.367 |
| new4 / chamber_wall | 0.392787 → aynı | 2.108482 → aynı | 0.052 → aynı | 0 → 0 | 3.3 → 3.3 |
| new4 / swirler_wall | 0.103350 → 0.103219 | 0.554383 → 0.556524 (+%0.39) | −0.203 → −0.158 | 245 → 179 | 0.518 → 0.540 |

Kötüleşenler: kutu'da en küçük duvar-normali izdüşümü 0.102 → 0.031 (pozitif kalıyor), new3ar swirler_wall'da
−0.041 → −0.090. Legacy yöntemde katman noktaları da taşınır ve BL ölçümü bu çalışmada yapılmadı.

## 10. Dual nokta ve yüz çarpıklığı: BL üst arayüzünden uzaklığa göre (`dualRingReport on`, `[DUAL] halka`)

Halka = BL kapak arayüzündeki tet düğümüne tet kenarı sayısıyla uzaklık; tet halkası = düğümlerinin en küçüğü;
dual yüz halkası = kenarının iki düğümünün küçüğü. α = |dual nokta − ağırlık merkezi| / |çevrel − ağırlık|.
Çarpıklık w = 1 − |A| / yelpaze alanı (yalnız bu teşhisin ölçüsü). Dual, nihai α'larla; çökme ve
iyileştirmeden önce.

new3ar:

| halka | tet | çevrel | karışım | ağırlık | onarım | α ort | α p50 | α<1 oranı | iç yüz | w ort | w p95 | w maks | w > 0.03 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 79917 | 21822 | 54307 | 3788 | 4398 | 0.612 | 0.591 | 0.727 | 117797 | 0.0122 | 0.0501 | 0.708 | %11.97 |
| 1 | 32975 | 13415 | 18285 | 1275 | 1566 | 0.729 | 0.824 | 0.593 | 42839 | 0.0075 | 0.0297 | 0.368 | %4.86 |
| 2 | 13518 | 5709 | 7809 | 0 | 0 | 0.758 | 0.861 | 0.578 | 19860 | 0.0065 | 0.0254 | 0.187 | %3.38 |
| 3 | 5132 | 2137 | 2995 | 0 | 0 | 0.759 | 0.858 | 0.584 | 7258 | 0.0064 | 0.0254 | 0.115 | %3.29 |
| 4 | 1928 | 825 | 1103 | 0 | 0 | 0.771 | 0.882 | 0.572 | 2765 | 0.0060 | 0.0242 | 0.144 | %2.50 |
| 5 | 396 | 176 | 220 | 0 | 0 | 0.799 | 0.925 | 0.556 | 732 | 0.0055 | 0.0205 | 0.104 | %1.91 |
| tüm | 133868 | 44084 | 84721 | 5063 | 5964 | 0.664 | 0.687 | 0.671 | 191264 | 0.0102 | 0.0423 | 0.708 | %8.98 |

new4: halka 0: tet 78682, çevrel 21061, karışım 53999, ağırlık 3622, onarım 4595, α ort 0.608, w ort 0.0132,
w p95 0.0541, w maks 0.703; halka 1: 30208 / 12283 / 16856 / 1069 / 1411, α ort 0.730, w ort 0.0076, p95 0.0298;
halka 2: 11969 / 5106 / 6860 / 3 / 3, α ort 0.762, w ort 0.0064; tüm: 127670 / 41365 / 81611 / 4694 / 6009,
α ort 0.660, w ort 0.0110, p95 0.0454.

Okuma: arayüze bitişik halkada α daha küçük (0.61'e karşı iç halkalarda 0.76) ve çarpıklık daha büyük
(w > 0.03 payı %12'ye karşı %3). Kalite onarımıyla gevşetilen tetlerin tamamına yakını 0 ve 1. halkadadır.
Bu bir **birliktelik** ölçümüdür, neden kanıtı değildir: 0. halkadaki yüzler çevrel merkez olmayan kapak
noktalarını (üçgen merkezi, kenar ortası, düğüm; katman tepesine taşınmış) da içerir ve bu noktalar α'dan
bağımsız olarak düzlemselliği bozar.

Ayrı deney (yalnız `dualSafeZone` değişti; diğer her şey varsayılan; boyut alanı değişikliklerinden bağımsız):

| β | halka 0 α ort | halka 0 w>0.03 | halka 1 w>0.03 | tüm w>0.03 | w maks | new3ar nihai OQ min / kötü ayrışım teti / A_min/A_max<1e-2 hücre |
|---|---|---|---|---|---|---|
| 0.01 | 0.648 | %11.94 | %4.81 | %8.93 | 0.864 | 0.2346 / 906 / 915 |
| 0.04 (varsayılan) | 0.612 | %11.97 | %4.86 | %8.98 | 0.708 | 0.2333 / 533 / 674 |
| 0.10 | 0.504 | %11.85 | %6.05 | %9.39 | 0.480 | 0.2445 / 431 / 200 |

β'yı 0.01–0.10 arasında değiştirmek 0. halkadaki çarpık yüz payını değiştirmiyor (%11.9); 1. halkada küçük etki
(%4.8 → %6.1). Bu ölçüyle, ağırlık merkezine kaydırma arayüz yanındaki çarpıklığın baskın nedeni olarak
görünmüyor; olası nedenlerden biri olarak kalır. Kapak yakınında dual nokta yerleşimini düzlemsellik + hacim +
ortogonallik + arayüz uyumunu birlikte tartarak iyileştiren ayrı bir aday **yapılmadı** (KESİNLEŞMEYEN).

## 11. Anahtar sözcükler ve varsayılanlar

| Anahtar | Varsayılan | Etiket |
|---|---|---|
| `dualCentre blend\|staged` | blend | PROJE KARARI |
| `dualSafeZone` | 0.04 | PROJE KARARI (önceki sabit) |
| `dualDegenerate` | 1.3888858201e-26 | NETLEŞMİŞ YEREL KURAL |
| `dualSizeTriangle`, `dualSizeCentroid` | 0.98, 0.99 | değer: NETLEŞMİŞ YEREL KURAL; dal ataması: PROJE KARARI |
| `dualVerify`, `dualRingReport` | on, on | rapor |
| `faceCentre openfoam\|signed` | openfoam | PROJE KARARI |
| `edgeMerge` | **on** | PROJE KARARI |
| `edgeMergeRatio`, `edgeMergeMinLength` | 20, 0 | PROJE KARARI |
| `smallFace` | **on** | PROJE KARARI |
| `smallFaceMinArea`, `smallFaceSliverCount` | −1 (→ min(1e-8 L_min², (minSize/4)²)/N), 1 | kural: NETLEŞMİŞ YEREL KURAL; N: KESİNLEŞMEYEN |
| `smallFaceCellFraction`, `smallFaceMaxRatio`, `smallFaceGamma`, `smallFaceNeighbourFraction` | 1e-3, 1e3, 20, 1e-3 | PROJE KARARI (10γ, 5γ, 50 çarpanları: NETLEŞMİŞ YEREL KURAL) |
| `cleanupMinQuality`, `cleanupPasses` | 0.2, 2 | PROJE KARARI |
| `smoothTarget`, `smoothPerturb` | **on**, **on** | on örnek ve üreteç: NETLEŞMİŞ YEREL KURAL; açık olması: PROJE KARARI |
| `smoothQuality`, `smoothPasses`, `smoothMinFlat`, `smoothLayerPoints` | 0.25, 10, 0.75, on | PROJE KARARI |
| `smoothPerturbK`, `smoothPerturbTries`, `smoothPerturbSeed` | 4, 4, 1 | PROJE KARARI (K: KESİNLEŞMEYEN) |
| `layerPathCorrect`, `layerTransitionProject` | off, off | kurallar: NETLEŞMİŞ YEREL KURAL; kapalı olması: ölçüm |
| `layerDistortionLimit`, `layerTangentLimit` | 0.99, 0.15 | NETLEŞMİŞ YEREL KURAL |

`edgeMerge off`, `smallFace off`, `smoothTarget off`, `smoothPerturb off` ile kutu, new3ar, new4 ve sec çıktıları
(polyMesh dosyaları ve Fluent .msh) önceki derlemeyle (`polyMesher_ref`) bayt bayt aynıdır (seri ve OpenMP 2
iş parçacığı). Varsayılan ayarla seri derleme ile OpenMP 1 / 2 / 4 iş parçacığı çıktıları bayt bayt aynıdır.

## 12. Önce / sonra (önce = `polyMesher_ref`, sonra = varsayılan)

| | kutu | new3ar | new4 | sec |
|---|---|---|---|---|
| hücre | 28242 → 28242 | 101955 → 101955 | 123862 → 123862 | 8100 → 8100 |
| yüz | 142846 → 142792 | 487829 → 487759 | 572198 → 572120 | 39054 → 39051 |
| nokta | 97933 → 97874 | 318669 → 318513 | 358251 → 357989 | 25942 → 25939 |
| OQ min | 0.2326 → 0.2501 | 0.2000 → 0.2333 | 0.0473 → 0.0982 | 0.2034 → 0.2552 |
| OQ < 0.10 hücre | 0 → 0 | 0 → 0 | 3 → 1 | 0 → 0 |
| OQ < 0.20 | 0 → 0 | 0 → 0 | 4 → 3 | 0 → 0 |
| OQ < 0.25 | 9 → 0 | 615 → 1 | 1079 → 15 | 2 → 0 |
| maks. non-ortho [°] | 64.69 → 64.69 | 65.08 → **67.13** | 69.40 → 68.55 | 61.49 → 61.23 |
| maks. skewness | 2.085 → 2.085 | 3.277 → **3.519** | 3.399 → **3.650** | 1.607 → 1.607 |
| en küçük yüz düzlüğü | 0.758 → 0.758 | 0.548 → 0.548 | 0.516 → 0.512 | 0.652 → 0.652 |
| kötü ayrışım-teti yüzü (arka uç) | 0 → 0 | 568 → 533 | 906 → 834 | 0 → 0 |
| kenar oranı < 1/20 olan yüz | 20 → 10 | 223 → 59 | 476 → 147 | 8 → 9 |
| en kısa kenar | 0.0174 → 0.0174 | 0.00802 → 0.01086 | 0.00339 → 0.00385 | 0.0350 → 0.0350 |
| en küçük yüz alanı | 1.16e-3 → 1.16e-3 | 6.39e-4 → 1.43e-3 | 1.88e-4 → 6.14e-4 | 4.35e-3 → 6.41e-3 |
| A_min/A_max < 1e-2 hücre | 333 → 234 | 815 → 674 | 801 → 655 | 49 → 45 |
| `checkMesh` | OK → OK | OK → OK | OK → OK | OK → OK |
| `checkMesh -allGeometry -allTopology` başarısız denetim | 1 → 1 | 3 → 3 | 3 → 3 | 1 → 1 |
| – içbükey hücre | 3709 → 3644 | 16386 → 16219 | 19876 → 19590 | 1110 → 1107 |
| – face tets | – | 684 → 647 | 1046 → 976 | – |
| – küçük hacim oranı yüzü | – | 9 → 7 | 19 → **20** | – |
| süre (arka arkaya, s) | 1.4 → 1.9 | 14.5 → 16.7 | 23.4 → 24.9 | 0.6 → 0.5 |

Kötüleşenler: new3ar maks. non-ortho +2.0° ve skewness +0.24, new4 skewness +0.25 (hepsi 70° / 4 sınırının
içinde; kaynağı kenar birleştirme sonrası iyileştiricinin farklı yolu: yalnız yumuşatma açıkken new3ar 65.08 /
3.23); new4'te küçük hacim oranlı yüz 19 → 20; sec'te < 1/20 kenar oranlı yüz 8 → 9; bölüm 9'daki BL izdüşüm
değerleri. Eklenen süre (zamanlayıcılar): new3ar ≈ 2.0 s, new4 ≈ 2.7 s (yaklaşık yarısı rapor/doğrulama).

Kabul geometrileri (18 vaka, `_first`): OQ < 0.10 toplam 131 → 122, < 0.20 191 → 161, < 0.25 266 → 180; hepsi
"all quality limits met". `layerMethod legacy` new4: OQ < 0.10 39 → 1, < 0.20 140 → 25, min 0.049 → 0.076.
`kabul_testi.py` first ve mevcut: 339 geçti / 0 zorunlu kaldı / 2 zorunlu olmayan kaldı (öncekiyle aynı;
kalan ikisi kama_aralik ve keskin_kama OQ; kama_aralik 0.1 altı 65 → 56).

## 13. Sınırlar ve yapılmayanlar

1. BL (prizma) hücrelerinde kısa kenar / küçük yüz uygulaması yok (aday seçimi ve koruma var, uygulama kapısı reddeder).
2. İki ucu da sınırda olan kenarlar birleştirilmez; sınır yüzü kaldırılmaz.
3. Daralan kama uçlarındaki düşük OQ hücreleri (keskin_kama 66, kama_aralik 56) çözülmedi: düğümleri sınırda
   veya dondurulmuş sütunlarda.
4. mm ↔ m eşitliği karar fonksiyonlarında test edildi; uçtan uca (aynı model iki birimde) eşitlik gösterilmedi:
   cm ve mm kabul vakalarında Gmsh ağı zaten farklı.
5. (c), (d) varsayılan kapalı; `dualCentre staged` ve `faceCentre signed` varsayılan kapalı (tutarlı fayda yok).
6. Kapak yakınında dual nokta yerleşimi için çok ölçütlü aday yok (bölüm 10).
7. Legacy yöntemde yumuşatma sonrası BL kalınlığı ölçülmedi.
8. Cyclic yüzde komşu terimi arka uç OQ raporunda yok (GUI'de var).
9. Yansıyan kenar bölmesinin güvenlik ağı (bölüm 2a) dejenere parçalı bölmeyi reddeder ama alternatif bir bölme
   yüzeyi aramaz; reddedilen hücre içbükey kalır (ters yüz piramidi olabilir).

## Özellik kenarı kuralı ve `cadFeatures` (v33.2)

- **PROJE KARARI** Dual duvar çokgenlerinin sektör sınırları özellik kenarlarıdır. Özellik kenarı: iki üçgen farklı yamada,
  veya yüzler arası açı > `featureAngle`, veya (`cadFeatures on`, varsayılan) iki üçgenin CAD yüzü farklı. CAD yüzü
  kararında açı eşiği yoktur; teğet dikişler dahildir; tek yüzün kendi dikişi özellik değildir. Böylece duvar çokgeni CAD yüz
  sınırını aşmaz. `cadFeatures off` = v33.1 (CAD yüzü kararı yok, bayt eşit).
- **PROJE KARARI** İğne koruması: karşı düğüm kendi CAD yüzünün sınırında ve yükseklik / kenar < 0.25 ise kenar yalnız CAD
  sebebiyle özellik yapılmaz (yüz o noktada ağ boyutunun altındadır). İç sabittir; kullanıcı parametresi yoktur.
- Karar katmansız / legacy yolda da aynı sınıflandırmayla (tet ağının sınır üçgenleri) verilir; `buildDual`'a `extraFeature`
  listesi olarak geçer. Dual nokta ve birleştirme kapıları değişmez: sınır noktaları taşınmaz, özellik kenarı / yama sınırı
  noktaları `edgeMerge` ve `smallFace` tarafından korunur (`ozellik_kenari`).
- Doğrulama sayacı: `[FEAT] cad_siniri duvar_yuzu=N cad_ozellik_kenari=K igne_korumasi=M asan_yuz=A (igne=A1 diger=A2)`;
  `A2 = 0` değişmezdir (yalnız `cad + igne > 0` iken yazılır).
- Ölçülen maliyet (planlayıcı raporu, v33.1'e göre): swirler duvar çokgeni +%6.4, toplam hücre +%2.6; gen5 duvar çokgeni
  +%4.9, toplam hücre +%2.3; kalite aynı. Kalan: iğne korumasıyla dışarıda kalan dar yüz uçlarında birkaç çokgen CAD yüz
  sınırını aşmaya devam eder (kayıtta listelenir); yüzey ağı aşamasında sanal topoloji (dilim yüzü komşuya katılması) yoktur.
