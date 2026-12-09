# Yüzey ağı denetimi (faz 1: bugün ne doğru?)

Kapsam: swirler duvarında dar kanal, eğri duvar ve kanal dönüşlerinde dengeli yüzey çokgenleri, kontrollü boyut geçişi ve
CAD'e sadakat. Bu belge **yalnız ölçüm ve kod denetimi**dir; backend'e (`polyMesher.cpp`, `pm_*.hpp`) dokunulmamıştır.

Her ifade dört kategoriden biriyle etiketlidir ve karıştırılmaz:

- **[KOD]** doğrulanmış kod davranışı (dosya:satır alıntılı)
- **[MAT]** matematiksel sonuç
- **[HİP]** olası neden (hipotez; kanıtlanmış neden değildir)
- **[YÖNTEM]** proje için seçilen yöntem (bir referans/ticari araç algoritması değildir)

Hiçbir yerde ticari bir aracın iç algoritması varsayılmaz veya iddia edilmez.

Satır numaraları bu klondaki commit `b71b236` üzerindeki `polyMesher.cpp` / `pm_bl.hpp` / `pm_blhost.hpp` içindir.

---

## Bölüm A. Kod denetimi (salt okunur)

### A.0 Yüzey boyut alanı nasıl kuruluyor (özet, [KOD])

Cfg anahtarları: `minSize`, `maxSize` (varsayılan `bbMax/1024`, `bbMax/40`, `polyMesher.cpp:5093-5094`), `curvatureAngle`
(varsayılan 18, `:453`), `featureAngle` (40, `:453`), `growthRate`, `faceSizing auto|uniform|graded` (varsayılan **auto**, `:486`),
`faceSizeRatio` (1.5, `:488`), `faceSize <yama> <h>`, `bodySize`, `boi`, `boiBody`.

Yüzey iki Gmsh geçişiyle üretilir (`:5532` civarı "two passes"):

| aşama | Gmsh seçenekleri | boyutu kim belirliyor |
|---|---|---|
| Geçiş 1 (`:5215-5262`, `generate(2)` `:5469`) | `MeshSizeMin/Max` = minSize/maxSize; **`MeshSizeFromCurvature = max(4, round(360/curvatureAngle))`** (`:5219`); `MeshSizeExtendFromBoundary = 1` (`:5220`); `MeshSizeFromPoints` Gmsh varsayılanı (1); arka plan alanı = `Min`{ faceSize için `Distance+Threshold` (`:5226-5240`), bodySize `Constant`, `boi` `Box` } | Gmsh'in eğrilik boyutu, sınırdan içeri yayılma, kullanıcı alanları, global sınırlar |
| Geçiş 2 (`:5679-5694`) | auto/uniform'da: **`MeshSizeFromCurvature = 0`, `MeshSizeExtendFromBoundary = 0`, `MeshSizeFromPoints = 0`** (`:5687-5689`) | tek bir **boyut geri çağrısı** (`gmsh::model::mesh::setSizeCallback(baseSize)`, `:5679-5684`; Gmsh alanı değil) |

Geri çağrı `baseSize` (`:5659-5678`), auto modda:

- eğri CAD yüzü (`!planar`): `max(minSize, min(lc, faceH[yüz]))` — **yüz başına tek sayı**;
- CAD eğrisi: `curveH[eğri]` (eğri komşu yüzlerinin `faceH` en küçüğü / düzlem-eğri eğrisi için `curveP`);
- düzlemsel yüz: `max(minSize, min(lc, graded(x,y,z, maxSize)))`, `graded` = `GradedSize` kd-ağacı, kaynaklardan
  `h(x) = min_i (h_i + slope*|x - p_i|)`, `slope = max(growthRate-1, 0.01)` (`:4389-4440`, `:5673`);
- hacim: `hCellMax` ile sınırlanan aynı `graded`.
Sonuç BOI (`boiField`) ile en küçüğe indirilir (`:5681-5684`).

Kullanıcı yüz boyutları (`faceSize`): geçiş 1'de `Distance+Threshold` alanı (yalnız `!uniformFaces`, `:5228`); geçiş 2'de curved yüzde
`faceH = min(faceH, size)` (`:5551`), düzlemsel yüzde geri çağrıdaki `lc` (arka plan alanı) üzerinden (kodda ayrıca
düzlemsel kaynak yapılmaz). Global sınırlar: `minSize` her aşamada tabandır, `maxSize` tavan.

### A.1 İfade 1: "eğri CAD yüzünde yüz başına tek boyut = örneklerin 25. yüzdeliği" — **KESİNLEŞTİ (CONFIRMED)**

[KOD] `polyMesher.cpp:5532-5553`:

```
// One size per CAD face: what curvature asks for on most of the face (lower quartile of the pass-1 sizes) ...
gmsh::model::mesh::getNodes(nt, c, p, 2, f.tag, false, false);          // yüzün İÇ düğümleri (sınır hariç)
if (nt.size() < 3) gmsh::model::mesh::getNodes(nt, c, p, 2, f.tag, true, false);   // <3 ise sınır dahil
for (auto t : nt) if (id.count(t)) hs.push_back(sH[id[t]]);
std::sort(hs.begin(), hs.end());
const double h = hs.empty() ? cfg.maxSize : hs[size_t(0.25 * (hs.size() - 1))];
faceH[f.tag] = std::max(cfg.minSize, std::min(cfg.maxSize, h));
```

- Örnek `sH[i]` (`:5501`; kenar ortalaması `:5485-5500`) = geçiş-1 yüzey ağında i düğümüne bağlı **kenar uzunluklarının ortalaması** (düğüm başına).
  Geçiş 1'de `ExtendFromBoundary = 1` olduğundan, bir yüzün iç düğümlerindeki boyut yalnız o noktanın eğriliğini değil,
  sınır eğrilerinden yayılan boyutu da içerir [KOD]; hangisinin baskın olduğu bu koddan çıkmaz.
- Dizin `size_t(0.25*(n-1))` = **aşağı yuvarlanan sıra istatistiği**; interpolasyonlu yüzdelik değildir (ufak ayrıntı).
- Kırpma `[minSize, maxSize]` (`:5548`) ✔.
- Komşu yüz oranı: `faceH[t] > faceSizeRatio * min(komşu faceH)` ise düşürülür (`:5578-5584`) ✔. Bu yalnız **yüz-yüz** ilişkisidir,
  yüz içi değişim yaratmaz ✔ ("sınır oranı yüz içi değişimi geri getirmez" doğru: geri çağrı `faceH[tag]` tek sayıdır, `:5663-5667`).
- Ek: `faceSize` yaması varsa `faceH = min(faceH, size)` (`:5551`); periyodik eşler eşitlenir (`:5586`).
- Ek: düzlemsel yüzler (Plane tipi ya da geçiş-1 üçgenleri 1° içinde eş düzlemli ve `1e-6*diag` içinde, `:5502-5525`) bu kuralın DIŞINDADIR;
  onlar `GradedSize` ile yüz içinde büyür. İfade yalnız **eğri** yüzler için doğrudur ✔ (ifadenin kendisi de öyle diyor).
- **İfadenin eksik bıraktığı:** (a) örnekler geçiş-1'in sonucudur ve geçiş 1'de yüzler arası boyut zaten Gmsh tarafından yayılmıştır,
  yani P25 "eğrilik ihtiyacı" ile "komşu sınırdan yayılan boyut"un karışımıdır. (b) Dar kanal + dönüş + geniş kısım aynı CAD yüzündeyse
  tek sayıya iner; P25 geniş kısımda gereksiz ince, dar kısımda yetersiz boyut verebilir (yönü örnek dağılımına bağlıdır) — bu **[MAT/HİP]**:
  `tools/yuzey_olcum.py gecis1` komutu yüz başına örnek dağılımını (min/p10/p25/medyan/p90/maks) ve `faceH` ile oranını ölçer (Bölüm C).

### A.2 İfade 2: "ikinci geçişten önce eğrilik ve sınırdan yayılma kapatılıyor, boyut özel alana bırakılıyor" — **KESİNLEŞTİ, küçük düzeltmeyle (PARTLY → CONFIRMED)**

[KOD] `:5685-5690`:

```
if (cfg.uniformFaces || cfg.autoFaces) {
    gmsh::option::setNumber("Mesh.MeshSizeFromCurvature", 0);
    gmsh::option::setNumber("Mesh.MeshSizeExtendFromBoundary", 0);
    gmsh::option::setNumber("Mesh.MeshSizeFromPoints", 0);
}
```

- Düzeltme 1: "özel alan" bir Gmsh *alanı* değil **boyut geri çağrısıdır** (`setSizeCallback`, `:5679-5684`).
- Düzeltme 2: `graded` (faceSizing graded) modunda bu kapatma **yapılmaz**; geçiş 2'de Gmsh eğriliği ve yayılımı açık kalır
  (`:5687` koşulu) — ama o modda da geri çağrı `sH`+`slope*d` ile boyutu belirler.
- Düzeltme 3: Gmsh'in kendi `Mesh.MinimumCirclePoints` (7) ve `Mesh.MinimumCurvePoints` (3) seçenekleri kodda **hiçbir yerde ayarlanmaz**
  (grep: yok); bu Gmsh varsayılanları 1B (eğri) ağında geçerli kalabilir. [KOD: değerler `gmsh.option.getNumber` ile sorgulandı: 7 ve 3.]
  Etkisi Bölüm C'de dairesel kenarlarda ölçülür; ayrıca `MeshSizeFromCurvature=0` iken bu alt sınırların uygulanıp uygulanmadığı
  buradan kesin söylenemez (Gmsh iç kodu okunmadı).
- Sonuç: son geçişte yerel eğrilik ihtiyacı **bağımsız olarak korunmaz**: yalnız geçiş-1'den türeyen `faceH` (eğri yüz) ve `curveP/curveH` (eğriler) vardır.
  Tek istisna: düzlemsel yüzlerin yalnız-düzlemsel eğrileri; bunların `curveH` değeri yoktur, ama kaynak olarak (`mark(1, c, ...)`, `:5610`)
  geçiş-1 düğüm boyutu `sH` ile işaretlenir, yani **o eğrilerin eğrilik boyutu geçiş-1'den kaynak olarak taşınır** (kısmi koruma).

### A.3 İfade 3: "eğrilik açısı daire başına eleman sayısına çevriliyor; keskin kenar açısı ayrı" — **KESİNLEŞTİ (CONFIRMED)**

[KOD] `:5219`: `Mesh.MeshSizeFromCurvature = std::max(4.0, std::round(360.0 / cfg.curvatureAngle))`.
40° → round(9.0) = **9**; 18° → round(20.0) = **20**. Alt sınır 4 (açı > 90° için 4). Başka bir yerde kullanılmaz
(`curvatureAngle`: `:453, :565, :5219, :6810` (kayıt)). `featureAngle` ayrı parametredir (`:453`) ve yalnız `buildDual`
(`:1161`) ile BL (`pm_bl.hpp:422, :1286, :1323`) içinde özellik kenarı kararında kullanılır — yüzey boyutunu etkilemez.

[MAT] Bir daire için N eleman/2π ise açı θ = 2π/N ve kiriş `h = 2R sin(θ/2)`, sehim `s = R(1 − cos(θ/2))`. 40° için θ = 40°, `s/R = 0.0603`,
18° için `s/R = 0.0123`. (Genel boyut formülü değildir, yalnız daire.) **[HİP/KONTROL]** Gmsh'in "N eleman / 2π" yorumu burada
belgeden değil, Bölüm C'deki silindir ölçümünden (gerçekleşen eleman/daire) doğrulanır.

**İlginç ilişki [MAT, kontrol Bölüm C'de]:** `curvatureAngle 40` ve `featureAngle 40` birlikte kullanılırsa eğri duvarda komşu üçgenlerin
normal açısı (≈ θ) 40° civarındadır ve `buildDual`'ın `dot(n_a,n_b) < cos(40°)` ölçütüne (`:1167`) yaklaşır; yani **eğri-yüz içi kenarlar
özellik kenarı sayılabilir**. Bu bir hipotezdir; ölçüm `ozellik` bölümünde (CAD eğrisi olmayan yerde özellik kenarı sayısı) yapılır.

### A.4 İfade 4: "karşı duvar aralığı + hücre sayısı ile YÜZEY boyutu kontrolü yok" — **KESİNLEŞTİ (CONFIRMED)**, ama kodda "aralık" kavramı BL tarafında var

Arama (`gap|opposite|proximity|narrow|thin`) sonucu [KOD]:

- Yüzey boyut kodunda (`:5190-5700`, `GradedSize`, `BOI`) karşı duvar mesafesi **kullanılmaz**. Tek mesafe: kaynak noktalarına
  (kendi yüzey düğümleri) Öklid uzaklığı.
- Aralıkla ilgili iki mekanizma **yalnız BL kalınlığını** sıkıştırır: eski yol `:3185-3211` (`layerGapFactor`: toplam kalınlık ≤ faktör × boşluk;
  `tree.radius` + `dot(wn[i], in) > 0.3` süzgeci) ve BL-önce yolu `pm_bl.hpp:823-880` (ışın, ilk isabet eden **kendine bakan** üçgen,
  `D` = o üçgene en yakın nokta; `pm_blmath.hpp:318-347 gapCompression`: `T_self+T_opp ≤ D − c` yoksa sıkıştır). Bu ışın-tabanlı
  `D` **yüzey boyutuna geri beslenmez**.
- Sonuç: "boşluk boyunca N hücre" şeklinde bir yüzey boyutu **yoktur**. BL kaydı `bl_kayit.json` `ek.aralik[].D` alanında yüzey-önce
  değil, BL-sonrası D'yi saklar; bu, tasarım önerisinde (Bölüm E, adım 4) aynı ışın kuralının yüzey boyutu için yeniden kullanılabileceğini
  gösterir [YÖNTEM, öneri].
- Mutlak iddia değil: Gmsh'in kendi iç davranışları (örn. küçük eğri uzunluğu) bu kod tarafından kontrol edilmez.

### A.5 İfade 5: "dual noktalar üçgen ağırlık merkezi, uygun koşulda CAD'e izdüşüm; BL duvarı da üçgen tabanlı" — **KESİNLEŞTİ (CONFIRMED)**

[KOD] `polyMesher.cpp:1140-1145`:

```
Vec3 c = (1.0/3.0) * (tm.pts[b.v[0]] + tm.pts[b.v[1]] + tm.pts[b.v[2]]), q = c;
if (project && project(2, b.surf, q) && mag(q - c) < 0.5 * std::sqrt(mag(b.n))) c = q, out.nProjected++;
```

`b.n = 0.5*cross` → `mag(b.n)` = üçgen alanı; koşul: izdüşüm mesafesi < 0.5·√alan (yani ≈ yarım kenar uzunluğu) ve `surf >= 0`.
BL açıkken: BL yaması üçgenlerinin `surf` değeri −1'e çekilir (`:6097-6100`, "raised triangles ... no longer on the CAD") ve CAD izdüşümü
`blPrepareJoin` içinde **duvar seviyesindeki** (seviye 0) üçgen merkezine uygulanır: `pm_blhost.hpp:552-554`
(`cen = (a+b+c)/3`, aynı `0.5*sqrt(alan)` koşulu → `en.delta = q − cen`), ve her seviyede `blEntityPoint` (`:505-520`) =
seviye-k düğümlerinin ortalaması + `delta`. Yani duvar çokgeni köşeleri = seviye-0 üçgen ağırlık merkezleri (+ CAD izdüşümü) ✔.
Özellik kenarı orta noktası: CAD eğrisi biliniyorsa eğriye (`edgeCurve0`, `pm_blhost.hpp:574`), yoksa 2 BL üçgeni varsa yüzeye izdüşer. Köşe düğümleri (tür 2) düğüm
konumunda kalır.

**Eksik:** köşe konumları = ağırlık merkezi olduğundan, çokgen şekli üçgenlerin şekline ve valansına doğrudan bağlıdır [MAT]; düzensiz
üçgen → düzensiz çokgen. Üçgen kalitesini iyileştiren hiçbir adım dual'dan önce yok (bkz. A.6).

### A.6 İfade 6: "hacim kalite eniyileyici sınır yüz noktalarını sabit tutuyor" — **KESİNLEŞTİ (CONFIRMED)**

[KOD] `optimizeQuality`: `polyMesher.cpp:2583-2587`: `for f in [nI, nF): for v in faces[f]: fixed[v] = 1` (nI = iç yüz sayısı, yani tüm sınır yüzlerin
noktaları). Aynı kural `:4915-4919` (yüz tetleri cilası). BL açıkken ek `protectedPts`: `:6200-6211` ("wall points and all boundary points never move
(the optimiser fixes boundary points)"). Yani yüzey çokgenleri **hacim iyileştirmesiyle hiçbir zaman iyileşmez**; iyileştirme
yalnız iç noktaları oynatır. Sonuç: yüzey kalitesi tamamen yüzey üçgenlerinin kalitesine ve ağırlık merkezi kuralına bağlıdır [MAT çıkarımı].
Tet ağı aşamasında Gmsh'in kendi `Mesh.Optimize` (`:5223`) yüzey düğümlerini oynatmaz (Gmsh 3B eniyilemesi sınır düğümlerini
sabit tutar — bu **Gmsh belgesinden hatırlanan** bir davranıştır, burada doğrulanmadı).

### A.7 İfade 7: "dual dönüşümde özellik kenarı kararı; BL açıkken kapak geometrisi; korunacak kenar listesi; CAD kenar/köşe sınıflaması" — **KISMEN (PARTLY)**

[KOD] `buildDual`, `:1160-1168`:

```
be.feature = a.patch != b.patch || dot(a.n, b.n) < cosFeat * mag(a.n) * mag(b.n);
```

- **Ölçüt** = yama farkı **veya** komşu üç­gen normalleri arası açı > `featureAngle` ✔. CAD eğri/köşe kimliği kararda **kullanılmaz**.
- **BL açıkken** karar kapak üçgenleri (tet ağının sınırı) üzerindedir: `a.n, b.n` kapak üçgenlerinin normalleridir; kapak, BL yüksekliğiyle
  kaldırılmış (ve yön yumuşatmalı) geometridir (`:6089-6105`: "The raised triangles ... are no longer on the CAD") ✔. Kapak
  normalleri duvar normallerinden farklı olabilir (dışbükey köşede yayılma, içbükeyde yaklaşma) [MAT/HİP: etkinin büyüklüğü ölçülmedi].
- **Ek kenar listesi** ✔ var: `extraFeature` parametresi (`:1086, :1170-1174`), BL açıkken `blSplitEdges` (`:6107-6115`, `B.splitEdges`)
  — yalnız **keskin katı kenarı etrafında saran çokgenleri bölen** kenarlar (`sectorSplits`, `pm_bl.hpp:1281`, çağrı `polyMesher.cpp:5856`). BL'nin kendi (duvar seviyesi)
  özellik kenarları (`pm_bl.hpp:1239`: aynı ölçüt, duvar normalleri) dual'a **geçirilmez**; yalnız bölme kenarları geçirilir. Yani kapakta
  ve duvarda karar iki kez, bağımsız ve farklı geometri üzerinde verilir (aynı formül, farklı normaller).
- **CAD kimliğinin yolculuğu:** (1) Gmsh düğümü `nodeDim/nodeTag` (0/1/2, CAD varlığı) ile BL'ye girer (`pm_blhost.hpp:173-207`,
  `pm_bl.hpp:211`), kullanım: BL izdüşümü (`pm_bl.hpp:1705-1744`). (2) tet ağında `tm.triInfo` (üçgen → yama, CAD yüz) ve `tm.edgeCurve`
  (kenar → CAD eğrisi) var; BL-önce yolunda kaldırılan düğümlerin üçgenleri için yüz = −1, kenarlar için `edgeCurve` **silinir** (`:6097-6105`),
  özgün hâli `triInfo0/edgeCurve0` olarak saklanıp yalnız duvar seviyesi **konumlandırmada** (izdüşüm) kullanılır (`pm_blhost.hpp:523-600`).
  (3) **Karar** aşamasında CAD sınıflaması yok: özellik kenarı = yama farkı veya açı. [v33.2 notu: bu denetim v33.1 içindir;
  v33.2'de `cadFeatures on` (varsayılan) ile CAD yüz farkı da özellik sebebidir, bkz. `bl_once_mimari.md` §5.]
- **Pürüzsüz CAD dikişleri yanlış keskin mi?** (v33.1 durumu; v33.2'de `cadFeatures on` iken farklı CAD yüzleri arasındaki
  pürüzsüz dikişler de özellik kenarıdır, aşağıdaki "yalnız açı ölçütü" cümlesi `cadFeatures off` için geçerlidir.) İki yönde bakılır [KOD+MAT]:
  - Farklı yamalardaki yüzlerin ortak CAD eğrisi, pürüzsüz (teğet) olsa da **her zaman özellik kenarı** olur (`a.patch != b.patch`).
    Kullanıcı yama bölünmesi (ör. swirler duvarının bir kısmını ayrı yama yapmak) pürüzsüz dikişi keskinleştirir. Bu bir tasarım seçimidir
    (yama sınırı çokgenlerce korunmalı), "yanlış" değil.
  - Aynı yamadaki, teğet CAD yüzleri arasındaki dikiş yalnız açı ölçütüne bakar: ağdaki komşu üçgen normal açısı > featureAngle ise
    (kaba ağ, eğri duvar: açı ≈ eleman açısı θ, bkz. A.3) **dikiş olmayan** yerde de özellik kenarı doğabilir.
  - Ölçüm: `tools/yuzey_olcum.py` `ozellik` bölümü (CAD eğrisi sınıfı puruzsuz/orta/keskin ve çokgen ağda özellik kenarı sayıları).

### A.8 Ek sorular

**Boyut alanı nasıl birleşiyor?** [KOD] Geçiş 1: Gmsh bunların en küçüğünü alır — eğrilik (`MeshSizeFromCurvature`), sınırdan yayılma, Min{faceSize
eşik alanları, bodySize, boi kutuları}, global `[minSize,maxSize]`. Geçiş 2 (auto): eğri yüz = `min(lc, faceH)`, düzlemsel = `min(lc, graded)`,
sonra BOI ile `min`, `minSize` tabanı (`:5661-5684`). Tet için: yüzey düğümlerinden `growthRate` ile büyüyen alan (`:5700-5720`, `cfg.autoFaces` kolu) ve `hCellMax`.

**Düz çizgi 3B uzaklık ince katı duvardan boyut taşır mı?** — **EVET, kodda engel yok** [KOD]: `GradedSize::search` (`:4430-4440`) `mag(p[i]-q)` Öklid;
`sizeTree.nearest` (`:5675`) Öklid en yakın örnek; `faceSize` alanı `Distance` (Gmsh, Öklid) ve tet boyutu (`:5700`) de Öklid. Görünürlük/jeodezik/katı-içi
testi yok. Bir ince duvarın bir yüzündeki ince kaynak, öbür taraftaki **ilgisiz** düzlemsel yüzün boyutunu küçültebilir (yalnız düzlemsel yüzler ve
`graded` modunda; eğri yüzler `faceH` ile sabit). Ölçüm: `gecis1` komutunun `kati_icinden_boyut_tasima` bölümü (Bölüm C).

**Yüz içi ve yüzler arası büyüme denetimi** [KOD]: eğri yüz **içi** büyüme/geçiş denetimi yok (`faceH` sabit; yüz içinde Gmsh frontal-Delaunay'ın
kendi düzgünleştirmesi dışında bir sınır yok). Yüzler **arası**: `faceSizeRatio` (kenar komşusu yüzlerin `faceH` oranı ≤ 1.5, `:5578-5586`) —
boyut oranı = uzunluk oranı. Düzlemsel yüzler: `growthRate`. `graded` modunda: `sH` üzerinde 30 süpürmeli gradyan sınırı (`:5642-5651`).

### A.9 Denetimin özeti

| # | ifade | hüküm |
|---|---|---|
| 1 | P25 ile yüz başına tek boyut (eğri yüz) | **CONFIRMED** (+ düzlemsel yüzler hariç, +geçiş-1 örnekleri sınırdan yayılmış) |
| 2 | ikinci geçişte eğrilik/yayılma kapalı, özel alan | **CONFIRMED** (özel alan = geri çağrı; yalnız auto/uniform; Gmsh MinimumCirclePoints/CurvePoints dokunulmamış) |
| 3 | açı → round(360/açı) | **CONFIRMED** (alt sınır 4; featureAngle ayrı) |
| 4 | yüzeyde boşluk+hücre sayısı kontrolü yok | **CONFIRMED** (aralık yalnız BL sıkıştırmada) |
| 5 | dual noktası = üçgen merkezi, koşullu CAD izdüşümü; BL duvarı üçgen tabanlı | **CONFIRMED** |
| 6 | optimiser sınır noktalarını sabitler | **CONFIRMED** |
| 7 | özellik kenarı kararı; kapak; ek liste; CAD kimliği | **PARTLY**: karar kuralı doğru, ek liste var ama yalnız bölme kenarları; CAD eğri/köşe kimliği kararda hiç yok, yalnız konumlandırmada kullanılıyor |




---

## Bölüm B. Ölçüm aracı `tools/yuzey_olcum.py`

Saf Python + numpy; CAD sorguları (izdüşüm, eğrilik, eğri sınıfı) için Gmsh Python modülü (4.15.2 burada içe aktarılıyor). Türkçe
adlandırma. **Birim:** bütün uzunluklar CAD birimindedir (burada mm); OpenFOAM çıktısı metredir ve `1/scale` ile CAD birimine çevrilir
(`--poly-birim` ile ezilebilir). Doğrulama: `tests/test_yuzey_olcum.py` (24 test, kapalı-form cevaplı yapay yüzeyler; bkz. B.5).

### B.1 Üç yüzey ayrı ölçülür

| yüzey | kaynak | ne olduğu | CAD yüz/yama kimliği |
|---|---|---|---|
| (i) yüzey üçgen ağı | cfg'ye `surfaceOnly <dosya.vtk>` eklenmiş **ayrı** koşu (aynı kod yolu; üçgen sayısı tam koşunun `surface: N triangles` satırıyla karşılaştırılır, `kayit.json: ucgen_sayisi_ayni`) | Gmsh 2. geçiş üçgenleri (BL ve dual'dan önce) | VTK `CELL_DATA face/patch` (backend yazar) |
| (ii) BL kapak yüzeyi | `keepStages tet` ile yazılan `stage_core_tets.vtk` sınır üçgenleri (tet yüzü bir kez kullanılmış = sınır) + `bl_kayit.json` | çekirdek tet ağının sınırı = BL yüksekliği kadar kaldırılmış yüzey | **backend yazmaz**; kapak düğümü, `bl_kayit.json` sütunlarının üst seviye (N) noktası -> seviye 0 noktası -> (i) düğümü eşlemesiyle geri kazanılır; üçgen bağlantısı (i) ile aynı (1:1) |
| (iii) nihai duvar çokgenleri | yazılmış OpenFOAM `polyMesh` sınır yüzleri (Fluent `.msh.h5` okuyucusu kodda var ama bu çalışmada **denenmedi**) | dual çokgenler (köşe = üçgen ağırlık merkezi / özellik kenarı orta noktası) | **yok**; her çokgene, alan merkezine en yakın (i) üçgeninin CAD yüzü atanır (atama mesafesi `girdi_poly.cad_atama_uzakligi` JSON'da) |

Backend'in vermediği, bu yüzden eksik/dolaylı olan: (ii) için patch/CAD yüz kimliği ve (iii) için CAD yüz kimliği. Eşleme
istatistikleri JSON'da (`girdi_kapak.eslesme`: `ucgen_eslesmeyen` = (i)'de karşılığı bulunamayan kapak üçgeni sayısı;
`kapak_dugumu_eslesmeyen` çekirdek tet ağının iç düğümlerini de içerdiğinden tek başına anlamlı değildir).
Bölge seçimi kapak için **duvar seviyesi (i) merkezlerine** göre yapılır (kapak BL yüksekliği kadar kalkmıştır).
(ii) üzerinde CAD sapması / CAD eğri korunumu / daire ölçümü **yapılmaz** (kapak CAD üzerinde değildir; sapma = katman yüksekliği olurdu).

### B.2 Örnekleme bölgeleri (komut satırında verilir, JSON çıktısına aynen yazılır)

Sözdizimi `ad:tip:anahtar=değer:...`; tip `kutu` (`lo=,hi=`), `silindir` (`o=,a=,t=t0,t1:r=R`), `halka` (`r=r0,r1`), `tum`; ek süzgeç `yama=` ve
`yuz=` (CAD yüz kimliği). Seçim, yüzün **alan ağırlık merkezi** ile yapılır. Dosya: `docs/yuzey_temel/bolgeler.json`. Eksen = +x (swirler
ekseni). Geometri: `run/geometry.step` (mm), CAD yüzleri `polyMesher --list` numaralarıdır.

| bölge | tanım | içerdiği CAD yüzleri / ne olduğu |
|---|---|---|
| `kanal` (swirler kanalı) | `halka o=0,0,0 a=1,0,0 t=5.15..10.85 r=13.5..18.9` + `yuz=13,14,16..61` | x = 5..11 mm arası radyal kanal halkasının kanat yan duvarları (düzlem yüzler 14, 16, 19, 20, ... ve kanal uçlarındaki küçük silindirik yuvarlatmalar 13, 18, 22, ...); kanat yüksekliği 6 mm (x=5 ve x=11 düzlemleri) |
| `donus` (kanal dönüşü) | `halka a=1,0,0 t=11.0..20.9 r=11.4..17.3` + `yuz=8,9,10,11` | radyal kanaldan eksenel çıkışa dönen eğri (devrim yüzeyi) duvar: yüzler 8, 9, 10, 11 (tip "Unknown" = Gmsh'in sınıflamadığı devrim/BSpline yüzü) |
| `dik_duz` (dik düz duvar) | `kutu lo=4.9,-19,-19 hi=5.1,19,19` + `yuz=62` | x = 5 mm düzlemi (yüz 62, eksene dik düzlem, kanal tabanı), 775 mm² |
| `genis_oda` (geniş bölge) | `kutu lo=22,-41,-41 hi=169,41,41` + `yuz=2,3,4,5` | yanma odası (80 x 80 mm kesit) yan duvarları, her biri 12000 mm² düzlem |

Seçilen sayılar (c18, (i)): kanal 2700 üçgen, dönüş 8158, dik düz 1984, geniş oda 1716. Bölgeler elle, yüz tablosundan seçilmiştir; başka bir
geometride yeniden tanımlanmalıdır. **Sınırlama:** bu dört bölge swirlerin yalnız ilk radyal halkasını (x = 5..11) ve onun dönüşünü
kapsar; ikinci halka (x = 0.2..3.3, yüzler 69..92) ölçülmemiştir.

### B.3 Formüller (JSON `tanimlar` alanında da yazılıdır)

- **dagilim**: min, p1, p5, p10, medyan, p90, p95, p99, maks (numpy 'linear' yüzdelik), adet, ortalama
- **kenar_uzunlugu**: benzersiz yüzey kenarları |x_b - x_a| (her kenar bir kez)
- **alan**: A = |S|, S = 0.5 * sum_i (p_i - c) x (p_(i+1) - c), c = köşe ortalaması (yelpaze alan vektörü)
- **yerel_boyut_h**: üçgen: kenar uzunluklarının ortalaması; çokgen: komşu çokgen (ortak kenar) alan merkezlerine ortalama uzaklık (dual aralığı = duvara komşu hacim hücresi merkez aralığı)
- **ucgen_kalite_q**: q = 4 sqrt(3) A / (l1^2 + l2^2 + l3^2)  (eşkenar = 1, dejenere -> 0)
- **ucgen_min_aci**: en küçük iç açı [derece] (kosinüs teoremi)
- **kenar_orani**: l_max / l_min (yüz içinde)
- **valans**: iç düğümün kenar sayısı; iç düğüm = komşu bütün üçgenleri aynı CAD yüzünde (CAD kimliği yoksa: aynı yamada) olan düğüm. 6'ya yakın valans altıgene yakın dual çokgen verir (rapor, zorunluluk değil)
- **cokgen_kenar_sayisi**: çokgenin köşe/kenar sayısı
- **uzama**: sqrt(l2 / l1): l2 >= l1 alan ikinci moment tensörünün düzlem içi özdeğerleri (alan merkezine göre, yelpaze üçgenleriyle tam integral: J = sum A_t/12 (sum v v^T + s s^T), s = v1+v2+v3); düzgün çokgen = 1
- **kisa_kenar_orani**: l_min / l_max (çokgen içinde); ayrıca l_min / sqrt(A)
- **icbukeylik**: ters (reflex) köşe sayısı: ((p_i - p_(i-1)) x (p_(i+1) - p_i)) . n < -1e-9 |..|;  alan açığı = 1 - A / A_dışbükey_zarf (yalnız ters köşeli çokgenlerde hesaplanır)
- **boyut_gecisi**: ortak kenarlı iki yüz için uzunluk oranı r_L = max(s_a, s_b) / min(s_a, s_b), s = sqrt(A); alan oranı r_A = r_L^2 ayrı adla verilir. Hacim oranı yüzey ölçüsü değildir (burada yok). yuz_ici = iki yüz aynı CAD yüzünde
- **normal_degisimi**: ortak kenarlı iki yüzün birim normalleri arasındaki açı [derece]; yuz_ici süzgeci aynı
- **duzluk**: flatness = |S| / sum |S_t| (S_t yelpaze üçgen alan vektörleri; düzlemsel = 1, OpenFOAM tanımına benzer)
- **carpiklik_uzaklik**: max_i |(p_i - g) . n| / sqrt(A)  (g alan merkezi, n alan normali)
- **carpiklik_aci**: max_t aci(S_t, S) [derece]: yelpaze üçgen normallerinin yüz normalinden en büyük sapması
- **cad_sapmasi**: köşe: d = min_F |p - CP_F(p)|, F = kendi CAD yüzü ve ona kenar komşu CAD yüzleri; merkez: alan merkezinin kendi CAD yüzüne uzaklığı; ikisi de mutlak ve /h ile
- **daire**: silindirik CAD yüzü, uç yaylar üzerindeki düğümler açıya göre sıralanır: theta_i = ardışık açı farkı; eleman/daire = 360 / ortalama theta; kiriş modeli h = 2 R sin(theta/2), sehim = R (1 - cos(theta/2)) (theta radyan) -- daire bağıntıları, genel boyut formülü değil; istenen N = max(4, round(360/acı)); h_min sınırı theta_hmin = 2 asin(h_min / 2R)
- **aralik**: kaynak = bölgedeki yüzün alan merkezi; ışın akışkana doğru iç normal yönünde; ilk çarpılan sınır yüzü. karsi_duvar: n_kaynak . n_hedef <= -cos(45 derece) (iç normaller birbirine bakıyor) ve ışın hedef yüze akışkan tarafından giriyor; egik_kose: açı ölçütü sağlanmıyor; acik_sinir: hedef inlet/outlet; isabet_yok: d_maks içinde yok; gecersiz: ışın hedefe katı tarafından giriyor (yönlendirme hatası). D = ışın boyu; D/h = aralık boyunca yerel boyut sayısı; poly ağda ayrıca hücre yürüyüşü ile aralık boyunca geçilen hücre sayısı. katı_kalınlığı: aynı ışın dış normal yönünde (katının içinden) karşı yüze kadar -- ince katı duvarın karşı yüzü aralık sayılmaz
- **ozellik_kenari**: çokgen ağda backend kuralı: iki komşu yüzün yaması farklı ya da normal açısı > featureAngle
- **cad_egri_sinifi**: iki CAD yüzü arasındaki eğri, örneklerde dış normaller arası en büyük açı phi: puruzsuz phi < 10, orta 10 <= phi < featureAngle, keskin phi >= featureAngle
- **egri_korunma**: eğri örneğinin en yakın çokgen özellik kenarına uzaklığı <= 0.1 x o kenarın boyu ise korunmuş; 'kenar_izi' aynı ölçüt herhangi bir çokgen kenarıyla
- **egri_gecen_cokgen**: köşelerinden biri kendi CAD yüzüne 0.05 h'den uzak, başka bir CAD yüzüne bundan yakın olan çokgen
- **gecerlilik**: manifold: her kenar tam 2 yüzde; yön tutarlılığı: ortak kenar iki yüzde ters yönde; boş yüz: A < 1e-12 h^2; kapalı hacim işareti (yönü bilinen ağda > 0); ters yüz AYRI ölçülmez (yönlendirme komşuluktan türetildiği için tek tek ters yüz bu araçla tespit edilemez); öz-kesişim: örneklenen yelpaze üçgenlerinin ortak köşesi olmayan yakın üçgenlerle kenar-üçgen kesişim testi

Her ölçü için dağılım = `min, p1, p5, p10, medyan, p90, p95, p99, maks` (numpy `linear` yüzdelik) + `adet`, `ortalama`. Tablolarda
medyan, üst yüzdelikler ve en kötü değer yan yana verilir.

### B.4 Karşı duvar aralığı D (yakınlık modeli için): nasıl ayırt ediliyor, ne kadar güvenilir

[YÖNTEM, ölçüm tanımı] Kaynak = bölgedeki her yüzün (üçgen ya da çokgen) alan merkezi (bölge başına en çok 3000, düzgün aralıklı alt örnek).
Işın, **akışkana doğru iç normal** yönünde atılır; ışın boyunca ilk çarpılan sınır yüzü hedeftir. Sınıflar:

- `karsi_duvar`: hedefin iç normali ışına karşı bakıyor (`n_kaynak . n_hedef <= -cos 45°`) ve ışın hedefe **akışkan tarafından** giriyor. D = ışın boyu,
  D/h = aralık boyunca yerel boyut sayısı (h: üçgende ortalama kenar, çokgende komşu merkez aralığı).
- `egik_kose`: ışın bir yüze çarpıyor ama açı ölçütü sağlanmıyor (köşe / eğik yüz); D'ye **dahil edilmez**.
- `acik_sinir` (inlet/outlet), `isabet_yok` (`d_maks` = 40 mm içinde yok), `gecersiz` (ışın hedefe katı tarafından giriyor: yönlendirme hatası göstergesi).

Ayırt etme: (a) **aynı yüzün komşu üçgeni** ışın kaynak yüzü hariç tutularak değil, ışının *akışkan içinde ve yüzeye karşı bakarak* çarpması
şartıyla sayılır; düzlem/dışbükey yüzde ışın kendi yüzeyini zaten bulmaz, içbükey eğri yüzde (boru içi) gerçek karşı duvardır. (b) **İnce katı duvarın
öbür yüzü**: ışın akışkan tarafına atıldığından katının arkasına ulaşamaz; ters yönde (katının içine) atılan ikinci ışın katının kalınlığını
(`kati_kalinligi`) verir ve D'ye karışmaz. Yapay testte (akışkan kutusunun içinde 0.2 kalınlıklı levha) levha alt yüzü için D = 4 (tabana), katı kalınlığı = 0.2 çıkıyor;
saf "en yakın karşıt yüz" yöntemi 0.2 verirdi. (c) CAD yüz merkezi uzaklıkları **kullanılmaz**.

Güvenilirlik: [KOD/MAT] yalnız ışın doğrultusundaki ilk çarpma ölçülür; daralan (kama) kanalda normal boyunca D, gerçek en kısa uzaklıktan en çok
1/cos(45°) = 1.41 kat büyük olabilir (ölçüt sınırı); köşeye yakın kaynaklar `egik_kose` olup örneklemden düşer (seçim yanlılığı: dar köşeler eksik
temsil edilir). Yapay testlerle doğrulanan: paralel plaka aralığı, ince katı levha, mm / m ölçek değişmezliği, poly ağda hücre yürüyüşü (ışın yolunda geçilen hücre sayısı =
beklenen). **Doğrulanmayan:** gerçek swirler geometrisinde bağımsız bir "doğru D" yoktur; (ii) kapak D'si BL katman yüksekliği kadar daha küçüktür
(BL hesabı ışınla kendi D'sini `bl_kayit.json ek.aralik[].D` içinde ayrıca saklar; bu araç onu yalnız kendi hesabına karşılaştırma amacıyla anmaz).

### B.5 Doğrulama (tests/test_yuzey_olcum.py, hepsi geçer)

| test | kapalı-form beklenti |
|---|---|
| düzgün üçgen kafesi | q = 1, min açı 60°, kenar oranı 1, ic düğüm valansı 6 (%100), alan = (√3/4)a², komşu oran 1 |
| uzun şerit (a x b dik üçgen) | q = √3 ab/(a²+b²), min açı = atan(b/a), kenar oranı = √(a²+b²)/b |
| L biçimli içbükey çokgen | alan 3, 1 ters köşe, dışbükey zarf 3.5 -> alan açığı 1-3/3.5, kısa kenar oranı 1/2; dikdörtgen uzama = a/b |
| iki paralel plaka (kapalı kutu) | D = aralık g, D/h = g / h |
| ince katı levha | levha alt yüzünden D = tabana uzaklık (4), katı kalınlığı 0.2; ters yüz D'ye girmez |
| silindir R=3, N=20 / N=9 / yarım yay | eleman/daire = N, kiriş 2R sin(π/N), sehim R(1-cos(π/N)) hem formülle hem **ölçülen** kiriş / sehimle; kapalı daire sarma segmenti |
| CAD sapması | köşeler CAD üzerinde: 0; bir köşe 0.05 dışarı: sapma 0.05 (CAD kenarındaki köşe sınırsız komşu düzleme göre ölçüldüğü için hafife alınabilir: bilinen sınırlama) |
| eğrilik boyutu | h_eğri = 2πR/N |
| kutu CAD'inde kenarı aşan çokgen | aşan 1, aşmayan 0 |
| kapak: iki tet | 6 sınır üçgeni, dış normaller (hacim = tet hacimleri toplamı), ters dizili tet |
| kapak/duvar özellik kararı | katlı duvar, düz kapak: kat kenarı yalnız duvarda |
| katı içinden boyut taşınması | ışın-parite testi, kutu üyeliğiyle bağımsız hesapla aynı sayı |
| poly ağ (hex blok, metre, scale 0.001) | D = nz·0.5 mm, hücre yürüyüşü = nz, D/h |
| mm / m ölçek | boyutsuz ölçüler aynı, uzunluk x1000, alan x1e6 |
| bölge tipleri | kutu / silindir / halka maskeleri |

### B.6 Ölçülemeyenler / yapılmayanlar (açık)

- **Ters (tek tek) yüz**: yönlendirme komşuluktan türetildiği için tek bir ters üçgen bu araçla ayırt edilemez; yalnız kapalı hacim işareti (> 0) ve tutarsız yön kenarı sayısı verilir.
- (iii) duvar çokgenlerinde CAD yüz kimliği yok -> CAD sapması çokgenin en yakın (i) üçgeninin yüzüne göre; CAD kenarlarına çok yakın çokgenlerde belirsizdir.
- `oz_kesisim_ornek` (örneklenmiş yelpaze üçgenlerinin kesişimi) (iii)'te sıfırdan farklı çıkıyor; nedeni (gerçek öz-kesişim mi, eş düzlemli yelpaze örtüşmesi mi) **incelenmedi**; yalnız rapor edilir, yorumlanmaz.
- Fluent `.msh.h5` girişi bu çalışmada çalıştırılmadı; referans Fluent ağı (isteğe bağlı sütun) **ölçülmedi** (bkz. Bölüm D).
- BOI / bodySize / periyodik durumlar `gecis1` yeniden kurulumunda yoktur (bu cfg'lerde kullanılmıyor).


---

## Bölüm C. Taban çizgisi: koşu kimliği ve yöntem

[KOD/ÖLÇÜM] Bütün koşular `run/` içinden, `run/new3ar.cfg` + `run/geometry.step` ile, `tools/yuzey_temel.py` sürücüsüyle alındı.
Her koşunun `docs/yuzey_temel/<ad>/kayit.json` dosyasında şunlar vardır: ikili sha256 (`02107508b319…`, tüm koşularda aynı), backend git HEAD `15d83cf`,
`polyMesher.cpp` ve `pm_*.hpp` blob kimlikleri, `kaynak_degisti_mi=false`, Gmsh 4.15.2, geometri sha256 (`16d56d33…`), cfg sha256 (tam ve yalnız-yüzey), koşu süresi ve sonucu.

**Önemli ayrım.** Burada `c18` ve `c40` bizim **ayrı tanımlanmış taban koşularımızdır** (curvatureAngle 18 ve 40, diğer her şey `new3ar.cfg`).
Sahibin daha önceki 40 açılı koşusunun dosyası bizde yok; o resim için hiçbir sayı üretilmedi ve bizim `c40` o koşu **değildir**.
Hücre sayısı oranı açı oranından **türetilmedi**, aşağıdaki sayılar ölçülmüştür.

Ölçülen durumlar (her seferinde tek değişiklik): `c18`, `c40` (curvatureAngle), `grad` (`faceSizing graded`), `r12`/`r30` (`faceSizeRatio` 1.2 / 3.0),
`fs10`/`fs20` (`faceSize swirler_wall:1.0` / `:2.0`), `uni` (`faceSizing uniform`).

Tekrarlanabilirlik: aracın son sürümüyle yeniden üretilen `c18, c40, grad, r12` koşularında yüzey üçgeni ve hücre sayıları önceki koşuyla **aynı** çıktı (`ucgen_sayisi_ayni=true`).
Süreler: **tek koşu**, 2 çekirdekli paylaşımlı makine; gürültülüdür (örnek: `c40` daha az hücreyle `c18`'den yavaş çıktı: 14.2 s ve 13.0 s). Süreler yalnız büyüklük mertebesi içindir; 3 tekrarlı zamanlama **yapılmadı**.
`run/new4.cfg` **koşulmadı**. Fluent referans ağı (`swirler_poly_bl3.msh.h5`) **ölçülmedi** (okuyucu çalıştırılmadı); hedef değil, yalnız isteğe bağlı sütundu.

## Bölüm D. Taban çizgisi sonuçları (swirler kanal bölgesi ağırlıklı)

Tam tablolar: `docs/yuzey_temel/tablolar.md` (otomatik üretilir), ham sayılar `docs/yuzey_temel/<ad>/olcum.json`. Bölgeler `docs/yuzey_temel/bolgeler.json`.
`kanal` = radyal kanal bölgesi (x=5..11, r=14..18.8; yükseklik 6 mm). Birim mm. (i) = yüzey üçgenleri, (iii) = gerçek duvar çokgenleri.

### D.1 Özet (kanal)

| durum | yüzey üçgeni (tüm) | hücre (tüm) | tam koşu [s] | (i) h med | (i) q p5 | (i) min açı p5 [°] | (i) D/h p10 / min | (iii) uzama p95 | (iii) kısa kenar p5 | (iii) çokgen r_L p95 |
|---|---|---|---|---|---|---|---|---|---|---|
| c18 | 40908 | 101955 | 13.0 | 0.978 | 0.433 | 17.9 | 4.22 / 2.86 | 8.87 | 0.17 | 2.02 |
| c40 | 29458 | 74168 | 14.2 | 1.17 | 0.317 | 10.7 | 3.73 / 2.61 | 11.2 | 0.234 | 2.11 |
| grad | 29220 | 69624 | 16.8 | 1.17 | 0.327 | 11.1 | 3.14 / 2.53 | 11.7 | 0.227 | 2.11 |
| r12 | 56980 | 138970 | 15.7 | 0.811 | 0.544 | 23.7 | 5.37 / 2.87 | 7.01 | 0.181 | 1.77 |
| r30 | 31456 | 78026 | 11.0 | 1.17 | 0.371 | 14.5 | 3.46 / 2.17 | 10.3 | 0.159 | 2.09 |
| fs10 | 50292 | 124156 | 25.7 | 0.81 | 0.786 | 37.8 | 5.54 / 3.74 | 6.93 | 0.242 | 1.76 |
| fs20 | 40904 | 101828 | 17.3 | 0.942 | 0.432 | 17.9 | 4.65 / 2.71 | 8.85 | 0.167 | 2.02 |
| uni | 178580 | 396567 | 63.8 | 0.858 | 0.675 | 33.9 | 5.41 / 4.04 | - | - | - |

`uni`: tam koşu **MESH INVALID** döndü; çokgen ölçümü yapılmadı, yalnız (i) yüzey koşusu ölçüldü (178580 üçgen; kanal çevresinde q p5 0.675). Hücre sayısı geçersiz ağa aittir, başarı sayılmaz.
Diğer 7 koşu: "mesh valid, all quality limits met".

### D.2 Bulgular (hepsi [ÖLÇÜM]; nedenler [HİP] olarak ayrı)

1. **Kanal çokgenlerinde uzama ve kısa kenar, kanal üçgen kalitesiyle birlikte kötüleşiyor.** `c18`'de kanal (iii) çokgen uzama p95 = 8.87, `c40`'ta 11.2; (i) q p5 0.433 -> 0.317, min açı p5 17.9° -> 10.7°. Üçgen sayısı 40908 -> 29458, hücre 101955 -> 74168. Yani `c40` daha az hücre verir ama kanalda daha zayıf üçgen ve daha uzamış çokgen verir; **küçük hücre sayısı tek başına başarı değildir**.
2. **Kanal yüksekliği 6 mm; kanalda üçgen kenarı medyanı c18'de 0.98, c40'ta 1.17 mm.** Karşı duvar aralığı D/h: `c18` p10 = 4.22, min 2.86; `c40` p10 = 3.73, min 2.61 (ışın tabanlı D, B.4). Yani D/h hiçbir koşuda 2.17'nin (`r30`) altına inmiyor ama p10 değerleri 3-5.5 aralığında; bu bir hedef değil, tabandır.
3. **Aynı kanalda ince ayar anahtarları, `curvatureAngle`'dan daha etkili olabiliyor:** `fs10` (yalnız `swirler_wall` yaması 1.0 mm) kanalda q p5 0.786, min açı p5 37.8°, çokgen uzama p95 6.93; `r12` q p5 0.544, uzama p95 7.01. Maliyet: hücre `fs10` 124156 (c18'in 101955'ine karşı), `r12` 138970; süre `fs10` 25.7 s (gürültülü tek koşu). Kalite kazancı hücre ve süre artışıyla birlikte okunmalıdır.
4. **`faceSizing graded`** hücre sayısını düşürdü (69624) ama kanalda `c40` ile aynı kalite düzeyi verdi (q p5 0.327, uzama p95 11.7): bu anahtar kanalın eğri/düzlem boyutunu iyileştirmedi.
5. **Dönüş (flare/turn) bölgesi** `c18`'de iyi: (i) q p5 0.9, min açı p5 43°, (iii) uzama p95 1.30, altıgen payı (5-6-7 kenar) 0.999; `c40`'ta üçgen kenarı medyanı 0.715 (c18: 0.558) olmasına rağmen kalite aynı (q p5 0.899). Bu bölgede `r12/r30/fs10/fs20` sonucu `c18` ile **aynıdır** (bu anahtarlar dönüş bölgesinde ölçülebilir etki yaratmadı; nedeni incelenmedi [HİP: bölge eğri yüzlerinin faceH değerleri zaten sınır içinde]).
6. **Eğri yüz boyutu "tek sayı" çökmesi** (`gecis1`, A.1'in sayısal kanıtı; `docs/yuzey_temel/gecis1_c18.json`, `c18`): 34 eğri yüz, 66 düzlemsel yüz; eğri yüz `faceH` aralığı 0.559..2.09 mm. 34 eğri yüzün 26'sında yüz içi örnek maksimumu `faceH`'nin 2 katı veya üstünde (maks/faceH medyan 2.56, en büyük 5.67). Bu, A.1'deki "yüz başına tek sayı yerel yoğunluğu siliyor"un geçiş-1 verisindeki karşılığıdır [KOD+ÖLÇÜM]. Bunun sonuç ağdaki kötü çokgenlerin **nedeni** olduğu kanıtlanmadı [HİP].
7. **Özellik kenarı kararı kapak ve duvarda ayrışıyor** (`ozellik_kapak_duvar`): `c18` kanalda duvar seviyesinde 720 kenar özellik, kapakta 744 (24 kenar yalnız kapakta özellik, 0 kenar yalnız duvarda); `r12`'de 8 kenar yalnız duvarda. Dönüşte fark yok. (A.7 ile uyumlu; tablo `tablolar.md`.)
8. **Ters çokgen köşeleri (içbükey):** `grad` kanalda 13, `r12` 2 çokgende tek ters köşe; diğerlerinde 0. Çokgen düzlük min 0.96-0.986; warp açısı maks 17.8-29.1° (p95 ≤ 1.01°).
9. **Eğri geçen çokgen** (kanalda) sayısı: `c18` 72, `c40` 48, `grad` 45, `r12` 102, `fs10` 84 (CAD merkez sapması p95/h ≤ 0.0064, maks 0.109 mm). CAD sapması en küçük 6e-3 h düzeyinde: yüzey CAD'e sadık, sorun şekil/oran, doğruluk değil.

### D.3 Resimler (gerçek duvar çokgenleri, kanal bölgesi, aynı kamera, düz gölgeleme)

Kamera: elev 25°, azim -35°, sektör 0-40°, eksen sınırları ilk durumdan alınır (hepsinde aynı ölçek). Görüntüler matplotlib ile çizilen `iii_kanal.vtk` çokgenleridir (ekran üçgenleri değil).

- `docs/yuzey_temel/resim/kanal_c18_c40_fs10.png`
- `docs/yuzey_temel/resim/kanal_c18_grad_r12.png`

Resimleri kendim açıp baktım: `c18` ve `c40`'ta kanalın düz yan duvarında uzamış, kenar sayısı 6 olan ama dar çokgenler görülür (`c40`'ta daha belirgin ve daha büyük); `fs10`'da aynı duvar daha küçük ve daha düzenli çokgenlerle kaplı. **Görsel benzerlik kanıt değildir**; bu gözlem yalnız D.1'deki sayılarla (uzama p95 8.87 / 11.2 / 6.93) birlikte anlam taşır.

### D.4 Yapılamayanlar / doğrulanmayanlar (açık)

- Sahibin 40 açılı koşusu elimizde yok: bu çalışmada **onun resmi için sayı üretilmedi**.
- Fluent referans ağı ve `.msh.h5` okuyucusu çalıştırılmadı; `new4.cfg` koşulmadı.
- Süreler tek koşu, gürültülü; 3 tekrarlı ölçüm yok (Bölüm C).
- (iii) çokgenlerde `oz_kesisim_ornek` > 0 (c18: 27 örnek çift) **yorumlanmadı** (B.6).
- İkinci kanat halkası (yüz 69..92) ölçülmedi: bölgeler yalnız ilk halkayı kapsar.
- `uniform` modu bu cfg'de geçersiz ağ verdi; çokgen ölçümü yok.
- Tek tek ters yüzler araçla ayırt edilemez (B.6); "geçerlilik" yalnız kapalı hacim/yönlendirme düzeyindedir.
- Hücre sayısı ve kalite ilişkileri **bu geometri ve cfg için** ölçüldü; başka geometriye genellenmedi.


---

## Bölüm E. Sıralı uygulama önerisi (bir sonraki ajan için) — [YÖNTEM]

Sıra sahibin sırasıdır. Her adım için: değişecek fonksiyonlar, taşınacak veri, riskler, kabul ölçümleri. Kabul ölçümleri
`tools/yuzey_olcum.py` + `tools/yuzey_temel.py` ile **aynı cfg ve aynı bölgelerle** alınır; her değişiklik **hücre sayısı ve süre** ile birlikte raporlanır
(küçük hücre sayısı tek başına başarı değildir). Referans taban: Bölüm D tabloları (`c18`).

### Adım 1. Taban çizgisini kaydet
- Yapılacak: bu çalışmadaki `docs/yuzey_temel/*` bir kez de değişiklik yapılacak kod ile alınır (önce/sonra aynı araç). Backend kimliği (ikili sha256, git blob), cfg sha, geometri sha her koşuda `kayit.json`'a yazılır (hazır).
- Kabul: kod değişmeden aynı sayıları (üçgen sayısı birebir, süre gürültü payıyla) yeniden üretebilmek. Süre ölçümü paylaşımlı makinede (2 çekirdek, başka işler var) gürültülüdür; en az 3 tekrar alın.

### Adım 2. Eğrilik / yakınlık ayarlarını eşitle
- Bulgu (A.3): `curvatureAngle` yalnız geçiş 1'de `max(4, round(360/açı))` olarak Gmsh'e gidiyor; geçiş 2'de kapalı. 40° ve `featureAngle 40` birlikte kullanılınca eğri duvarda komşu üçgen normal açısı ≈ özellik açısı olur (A.3'teki hipotez; Bölüm D'de `c40` ile ölçüldü).
- Değişecek: `polyMesher.cpp` cfg okuma (`:565`) ve geçiş-1 ayarı (`:5219`): türetilen N, θ = 360/N ve `θ >= 0.8 featureAngle` uyarısını **log'a** yaz; (isteğe bağlı) cfg'ye `proximityCells` anahtarı ekle ama adım 4'e kadar etkisiz bırak. Davranışı değiştirmeyen adım.
- Kabul: üçgen sayısı ve düğüm koordinatları değişmeyecek (surfaceOnly VTK'ları birebir aynı).

### Adım 3. Eğri yüzlerde yerel boyut alanı (yüz başına tek sayı ayrı, seçilebilir mod)
- Bulgu (A.1, Bölüm D `gecis1` tablosu): bir eğri yüzde örnek aralığı (min..maks) yüzde 4 kata kadar açılıyor ama tek sayı `faceH` tüm yüze uygulanıyor.
- Değişecek: `polyMesher.cpp:5532-5553` (yüz başına örnek toplama) ve `baseSize` (`:5659-5678`); yeni mod, örn. `faceSizing local`: örnek = geçiş-1 düğüm boyutu `sH`, **yalnız aynı CAD yüzü (ve sınır eğrileri) düğümlerinden** bir kd-ağacı; boyut = yerel örnekten büyüme sınırı (`growthRate`, `GradedSize` mantığı; `:5642-5651` süpürmesi) ile düzgünleştirilmiş alan; `faceSizeRatio` yüzler arası sınır olarak kalır. Mevcut davranış (`auto`: P25) **açıkça seçilebilen alternatif mod** olarak korunur; varsayılanı değiştirmek ayrı karar.
- Taşınacak veri: yüz başına düğüm listesi + boyut (pass-1), yüz kimliği ile süzme. Öklid uzaklığı yalnız aynı yüz içinde (ince katı duvardan taşıma yok, A.8).
- Risk: hücre sayısı artabilir ya da azalabilir (P25 ince uçtan seçildiği için yerel alan çoğu düğümde daha **iri** boyut verir, dar kısımda aynı kalır): sonucu **ölçün**, tahmin etmeyin. Yüzler arası ve yüz içi sıçramalar; periyodik eş yüzlerin aynı boyutu alması (`:5586`); Gmsh frontal-Delaunay'ın çok hızlı değişen alanda kalite kaybı.
- Kabul: `gecis1` tablosunda yüz içi `max/faceH` çökmesi kalkar; yüz içi komşu uzunluk oranı p95 ≤ 1 + büyüme payı; `h/h_eğri` p90 taban değerinden kötü olmaz; kanal/dönüş üçgen kalitesi (q p5, min açı p5) taban değerinden kötü olmaz; hücre sayısı ve süre raporlanır.

### Adım 4. Ayrı yüzey yakınlık denetimi h_prox ≈ D / N (proje modeli, referans formül değil)
- Model [YÖNTEM]: her yüzey düğümü için **akışkan tarafı** iç normal ışınıyla ilk karşı bakan yüze uzaklık D (Bölüm B.4 ile aynı kural; `pm_bl.hpp:823-880` ışın/BVH kodu yeniden kullanılabilir); `h_prox = max(h_min, D / N)`, `N` = `gapCells` (kullanıcı parametresi, öneri 3 ve üstü; ölçüt `D/h`). Nihai yerel boyut = `min(h_yerel, h_prox)`, sonra yüz içi büyüme ve yüzler arası oran sınırlaması. **`h_min` N hücreyi engelliyorsa** (`D / h_min < N`) bu düğümler sayılıp raporlanır (sessiz kırpma yok).
- Değişecek: yeni fonksiyon geçiş 1 ile geçiş 2 arasında (`:5470-5660` arası), girdi geçiş-1 üçgenleri (yaklaşık normaller; kaba ağda D hatası olabilir), çıktı düğüm başına `h_prox` -> `src[]`/`faceH`/`GradedSize` kaynaklarına `min`.
- Risk: geçiş-1 kaba yüzeyinden D (eğri köşede normal hatası), köşede ve kama kanalda ışın-D'nin gerçek en kısa uzaklıktan en çok 1.41 kat büyük olması (B.4); gürültü: D'nin düzgünleştirilmesi gerekir; BL aralık sıkıştırmasıyla (`layerGapFactor`) etkileşim (ince kanalda hem yüzey inceliyor hem katman sıkışıyor); hücre sayısı artışı.
- Kabul: `kanal` bölgesinde `D/h` p10 ≥ N·(1 - tolerans), `h_min` bağlayıcı olan düğümler hariç; hücre sayısı/süre; `kati_kalinligi` ile karışma yok (ince duvarın öbür yüzü boyutu etkilemez: yapay test + gerçek geometri).

### Adım 5. Üçgen kalitesi ve özgün özellik kenarı kimliğinin kapak ve dual'a taşınması
- Bulgu (A.7, Bölüm D `ozellik_kapak_duvar`): özellik kenarı kararı duvarda (`pm_bl.hpp:1239`) ve kapakta (`polyMesher.cpp:1167`) ayrı verilir; sayılar Bölüm D tablosunda.
- Değişecek: `extractSurface` (`pm_blhost.hpp:173`) kenar sınıflaması üretsin: kenar anahtarı -> {CAD eğrisi (varsa), duvar seviyesi özellik bayrağı, düzgün-dikiş bayrağı}; bunu `buildDual` (`:1160-1174`) mevcut `extraFeature` mekanizmasının genelleştirilmiş hâliyle (zorlanmış özellik **ve** zorlanmış "özellik değil") alsın; `blPrepareJoin` (`pm_blhost.hpp:523-600`) `edgeCurve0`'ı zaten taşıyor. Karar tek yerde (`isFeatureEdge`) verilsin, kapak ve duvar aynı sonucu görsün.
- Veri: `std::unordered_map<uint64_t, EdgeClass>` (düğüm-çifti anahtarı kapak/duvar arasında 1:1 çünkü bağlantı aynı: `tmNode`).
- Risk: kapakta özellik olmayıp duvarda olan kenar için dual çokgen topolojisi (BL yığınları) değişir; BL `splitEdges` ile etkileşim; periyodik yüzler.
- Kabul: `ozellik_kapak_duvar`: `yalniz_kapakta = 0` ve `yalniz_duvarda = 0`; keskin CAD eğrisi korunumu %100 kalır; aynı yamadaki düzgün dikişler özellik sayılmaz (yalnız açı ile özellik sayısı).

### Adım 6. BL öncesi ayrı, CAD'e kısıtlı yüzey iyileştirme aşaması
- Yer: `extractSurface`'tan sonra, BL'den önce (`polyMesher.cpp` BL-önce akışı; `bl::Surface` düğüm sınıflaması `nodeDim/nodeTag` zaten var: `pm_bl.hpp:211`).
- Yöntem [YÖNTEM]: iç düğümler (dim 2) kendi CAD yüzünün **teğet düzleminde** hareket eder (ağırlıklı Laplace / açı tabanlı) ve ardından CAD yüzüne izdüşürülür (`closestPoint`, `:4157`); CAD eğrisi üzerindeki düğümler (dim 1) eğri boyunca (parametrik) hareket eder; gerçek köşeler (dim 0) sabit; özellik kenarı kenarları çevrilmez. Her düğüm / her tur için **geri alma**: ters dönen üçgen, minimum kenar eşiği, sıfır alan, öz-kesişim (komşu BVH), CAD sapması > tolerans (sehim sınırı), boyut gradyanı sınırı ihlali. Periyodik çiftlerde eş hareket ya da donma.
- Veri: düğüm sınıfı, eğri parametresi, komşu listesi, yüz başına kalite fonksiyonu (q = 4√3A/Σl²).
- Risk: backend'in sonraki aşamaları (BL kolonları, tet, dual) düğümleri bu aşamadan sonra görür: BL kayıt şeması etkilenmez ama (i) VTK'sı değişir; Gmsh `Mesh.Optimize` zaten bir yumuşatma yapıyor, kazanç ölçülmeden iddia edilmemeli; süre.
- Kabul: `kanal` ve `dik_duz` bölgelerinde üçgen `q` p5 ve min açı p5 artar; iç düğüm valans 5-7 payı bozulmaz; CAD merkez/köşe sapması taban + tolerans içinde; `kisa_kenar_orani` p5 ve `uzama` p95 (çokgen) iyileşir; hücre sayısı ve süre raporlanır. Bu adımın hücre sayısını değiştirmemesi beklenir (aynı bağlantı) — değişiyorsa nedeni açıklanmalı.

---

## Ek (v33.1): yüzey hijyeni ve değişmezler

Bu belgenin yukarısı yalnız ölçümdür; v33.1'de backend'e eklenen yüzey denetimleri (ayrıntı `docs/bl_once_mimari.md`, `docs/v33.1/DEGISIKLIK_wp12.md`):

- **[KOD]** REGIONS'ta salt okuma census: CAD mikro kenarı (|e| <= 1e-3 x minSize ya da |e| <= 1e-2 x minSize ve 1e-3 x ucgenin en uzun kenari),
  kanat ve **kapak üçgeni** (CAD eğrisi çizgi elemanı (a,b) üzerindeki üçgenin yüz düğümü tepesinin eğriye uzaklığı
  <= min(1e-2 x minSize, 1e-3 x |ab|); iki yanı aynı yüz olan dikiş eğrisi dahil). `surfaceCleanup first` (varsayılan) bunları ilk geçişte,
  BL'den bağımsız temizler; `onFail` v33 akışı; `off` hiç dokunmaz.
- **[KOD]** Değişmez: `bl::countStandingTriangles` — en büyük açısı > 150° ve normali tüm kenar komşularından > 60° sapan ("duvara dik")
  üçgen sayısı temizlikten sonra 0 olmalıdır; kalırsa `[SURF] WARNING N standing triangle(s) left at ...` ve kayıtta
  `yuzey_mikro.dik_ucgen_kalan`. Düz iğneler (komşu dihedral 0–3°) bu sayıma girmez.
- **[YÖNTEM]** Bağımsız tarama: `tools/yuzey_kapak_tara.py` (VTK / pmsurf / msh; kapak, iğne, mikro kenar, duvara dik sayımı; `--json`).
- **[KOD]** Gmsh'in "N elements remain invalid in surface S" uyarısı yakalanır: `[SURFACE] gmsh_gecersiz_eleman ...` (yalnız tanı).
- **[KOD]** (v33.2) Denetim toleransı ölçekten bağımsız: `min(1e-9 x köşegen, 1e-4 x minSize)`; çakışık düğümlerden bir ağ kenarıyla bağlı
  olanlar (mikro kenar) ayrı sayılır ve temizliği engellemez, bağlı olmayanlar topoloji kusurudur. Uzak alanı büyütmek uçağın yerel
  temizliğini değiştirmez (gen5 küçük kutu ile ±25 m kutu: aynı 20 çökertme, aynı CAD varlıkları). Ayrıntı `docs/bl_once_mimari.md` §2.
