# Yüzey ağının yeniden kullanılması (`surfaceSave` / `surfaceLoad`)

Ürün sahibinin isteği: *"Hacim ağı adımında, yüzey ağı ayarları değişmediyse mevcut yüzey ağını kullan."*

GUI iki arka uç işi çalıştırır: yüzey adımı (`surfaceOnly`: SURFACE aşaması, `surface.vtk` yalnız gösterim için) ve
hacim adımı (tam koşu; yüzey STEP dosyasından yeniden örülür). `surface.vtk`'nin CAD bağı olmadığı için olduğu gibi
kullanılamaz. Bu değişiklikle yüzey adımı ikinci yüzey geçişinin ağını CAD varlıklarına bağlı olarak kaydeder, hacim
adımı da ayarlar aynıysa onu yükler. **Ağ değişmez**: yükleyen koşunun yazdığı bütün dosyalar, yüzeyi kendisi ören
koşununkilerle bayt bayt aynıdır (doğrulama: bölüm 8).

## 1. Anahtarlar

| anahtar | anlamı |
|---|---|
| `surfaceSave <dosya>` | İkinci yüzey geçişinden hemen sonra (surfaceImprove'dan önce) yüzey ağı `<dosya>`'ya yazılır. `surfaceOnly` ile (GUI'nin yüzey adımı) ve tam koşuda çalışır. Yazılamazsa `WARNING: surfaceSave ...` yazılır, koşu sürer. |
| `surfaceLoad <dosya>` | İkinci yüzey geçişi yerine kayıtlı ağ yüklenir — yalnız parmak izi eşitse, dosya sağlamsa ve yüklenen ağ kayıttakiyle aynıysa. Aksi halde yüzey normal örülür ve nedeni günlüğe yazılır. Dosyanın olmaması hata değildir. |

* Yol satırın geri kalanıdır (boşluk olabilir; `"..."` içinde verilebilir), UTF-8'dir ve çalışma dizinine göredir
  (`geometry` gibi). Windows'ta dosyalar geniş karakterli yollarla, ikili kipte açılır; Gmsh'e UTF-8 yol verilir
  (`C:\Users\hasret\Downloads\...` gibi ASCII dışı karakterli klasörler). `#` yorum başlattığı için yolda kullanılamaz.
* Bu iki anahtar yoksa hiçbir şey değişmez: çıktı ve günlük önceki sürümle (`polyMesher_ref`) bayt bayt aynıdır.
* Aynı dosya hem `surfaceLoad` hem `surfaceSave` olabilir. Yükleme başarılıysa `surfaceSave` yüklenen dosyayı kopyalar
  (aynı ağ, aynı parmak izi); değilse yeni örülen ağı yazar. GUI'nin hacim adımı böylece kaydı tazeler.

## 2. Ne kaydedilir, neden yeterli

SURFACE aşaması yüzeyi iki kez örer: **1. geçiş** (Gmsh eğrilik + arka plan alanları) ikinci geçişin boyut alanının
taşıyıcısıdır — yüz / eğri başına boyutlar (`faceSizing auto|uniform`), düz yüzlerin büyüyen kaynakları, yerel alan
(`faceSizing local`, `surfaceCurvature`, `gapCells`, `narrowFaceCells`), periyodik eşleme, BOI sınırı: hepsi bizim kodun
1. geçiş ağından hesapladıklarıdır. **2. geçiş** son üçgenleri verir (swirler'de aşamanın yaklaşık üçte ikisi).

Yükleyen koşu 2. geçişi (`mesh::clear() + generate(2)`) kayıtlı ağla değiştirir. 1. geçiş de büyük modellerde 2.
geçiş kadar sürer (taşıyıcısı son ağ kadar incedir: 2.14 M hücrede 10.9 s / 12.8 s), ama 2. geçişten sonra ondan
yalnız şunlar okunur: düzlem yüz kümesi (`cfg.gradedFaces`), günlük satırları ve `faceSizing uniform|graded`'da hacim
(dim 3) boyut geri çağrısının taşıyıcı boyutları (`sPts`, `sH`). Yüzey geri çağrıları (dim 0..2) SURFACE'tan sonra hiç
çağrılmaz (ölçüldü; yine de çağrılırsa TET'ten sonra `WARNING: surfaceLoad: the surface size callback was called ...`
yazılır). Bu yüzden kayıt dosyası **1. geçiş kaydını** da taşır ve yükleyen koşu (v27'den beri) 1. geçiş yerine
**kaba bir tam 2B ağ** örer (L = max(maxSize, 0.1 × köşegen); Gmsh bütün boyutları [MeshSizeMin, MeshSizeMax] = L'ye
kırpar), kayıtlı 2. geçiş ağını hemen yükler ve 1. geçiş sonuçlarını kayıttan alır. 2. geçişten sonraki her şey
(surfaceImprove, tet boyut alanı, sonraki bütün aşamalar) yüklenen ağ üzerinde değişmeden çalışır. Neden yeterli
(ölçüldü, `/tmp` deneyleri, Gmsh 4.15.2 kaynağı):

* Gmsh, bir 2B örgüden sonra varlık düzeyinde (ağ nesnelerinin dışında) durum bırakır ve tet örücüsü (Delaunay ve
  HXT) buna bağlıdır: aynı yüzey ağı, hiç 2B örgü görmemiş bir modele yüklendiğinde tetler farklı çıkar (örnek kutu:
  2214 / 2218 düğüm) ya da tet örücü **takılır** (yalnız 1B örgü: 120 s zaman aşımı); herhangi bir tam 2B örgüden
  sonra (kaba bile olsa) yüklendiğinde aynı çıkar. Bu durum API'den okunamaz. Kaba ağ bu yüzden denetlenir: Gmsh hata
  iletisi yoksa ve her CAD yüzünde üçgen varsa kullanılır; değilse ağ silinir ve 1. geçiş normal koşar
  (`[SURFACE] gecis1=normal neden="kaba 2B ag kullanilamadi: ..."`). Kaba ağdan sonra yükleme başarısız olursa da ağ
  silinir, 1. ve 2. geçiş normal koşar (`neden="kayitli ag yuklenemedi: ..."`). Takılma yerine her durumda açık geri
  dönüş vardır.
* Gmsh'in düğüm / eleman numara sayaçları (yeni tetlerin numaraları buradan başlar; `capSeed` de
  `getMaxNodeTag` kullanır) yalnız artar; kayıttaki değerlere getirilir (tek düğüm / elemanlı geçici bir ayrık nokta
  varlığı eklenip silinir) ve doğrulanır.
* `gmsh::merge` periyodik bölümü okurken yardımcı (slave) düğümleri ana (master) düğümlerin dönüşümüyle yeniden
  hesaplar; son bitlerde örülen koordinatlardan farklıdır. Periyodik modellerde kayıt tam düğüm tablosunu da taşır ve
  yüklemeden sonra koordinatlar / parametreler `setNode` ile kayıttakine döndürülür.

Kayıt dosyası (`PMYUZEY 1`, metin başlık + ikili veri):

| parça | içerik |
|---|---|
| başlık | `msh_bayt`, `tablo_bayt`, `gecis1_bayt`, `veri_sha256` (MSH + tablo + 1. geçiş kaydı), `en_buyuk_dugum`, `en_buyuk_eleman` (Gmsh sayaçları), `ag_ozeti`, `dugum`, `ucgen` |
| `anahtar k=v` satırları | parmak izi (bölüm 3) |
| MSH | 2. geçiş ağı: Gmsh MSH 4.1, ikili (double'lar bit bit), `Mesh.SaveParametric 1`, `Mesh.SaveAll 1`; aynı STEP içe aktarılıp `gmsh::merge` edilince ağ aynı varlık numaralarına bağlanır |
| düğüm tablosu | yalnız periyodik modellerde: her varlığın düğüm numaraları, koordinatları, parametreleri |
| 1. geçiş kaydı (`PMGECIS1 1`) | 1. geçiş ve boyut alanının yazdığı günlük satırları (`[SURF] ...`, `auto/uniform face sizing ...`; yükleyen koşu bunları aynen yazar), düzlem yüzler, `gradedFaces`, `faceSizing uniform|graded`'da taşıyıcı düğümleri ve boyutları (double, bit bit). Parmak izinde `bicim=polyMesher.yuzey/2` |

`ag_ozeti` sonraki aşamaların Gmsh'ten okuduğu her şeyin SHA-256'sıdır: boyut 0..2 her CAD varlığı için (Gmsh
sırasıyla) düğüm numaraları, koordinatlar, parametrik koordinatlar, eleman türleri / numaraları / düğümleri ve
periyodik düğüm çiftleri (numaraya göre sıralı; Gmsh onları adres sırasıyla tutar). Kaydeden koşu bu özeti yazmadan
önce ve sonra hesaplar (yazmanın ağı değiştirmediğini denetler); yükleyen koşu yükledikten sonra hesaplar ve kayıttakiyle
karşılaştırır.

## 3. Parmak izi

Etkin değerlerden kurulur (`readConfig` sonrası; varsayılan değer ile aynı değerin açıkça yazılması aynı izi verir).
Yorumlar, boşluklar ve ilgisiz satırların sırası izi değiştirmez; `patch`, `faceSize`, `bodySize`, `boi`, `boiBody`,
`periodic` satırlarının kendi aralarındaki sıra değiştirir (sonraki satır öncekini geçersiz kılabilir). Liste SURFACE
aşamasının kodundan çıkarıldı (`polyMesher.cpp` `stages.begin("SURFACE")` … `stages.end("SURFACE")`,
`pm_surfhost.hpp`, `buildBoiRegion`, `readConfig`); kuşkulu durumda anahtar listeye alındı.

| anahtar | neden |
|---|---|
| `program.sha256` | çalışan yürütülebilir dosyanın SHA-256'sı (Linux `/proc/self/exe`, Windows `GetModuleFileNameW`): yeni bir derleme eski kaydı kullanmaz |
| `program.gmsh` | `General.Version` (DLL / kütüphane sürümü) |
| `mesher` | yalnız `mesher mimesh` iken (Gmsh varsayılanında eski kayıtlar geçerli kalsın diye yazılmaz); MiMesh kaydı Gmsh deposunun değil MiMesh deposunun kendi ikili kaydıdır, `program.gmsh` = `MiMesh-1` |
| `geometry.sha256` | geometri dosyasının içeriği (yol değil) |
| `scale` | yüzeyi etkilemez (yalnız yazmada çarpan); ürün sahibinin listesinde olduğu için temkinle alındı |
| `minSize`, `maxSize`, `maxCellSize` | Gmsh sınırları, boyut alanı; `maxCellSize < maxSize` yüzey en büyük boyutunu da düşürür |
| `growthRate`, `curvatureAngle`, `faceSizing`, `faceSizeRatio` | boyut alanı, 1./2. geçiş seçenekleri |
| `surfaceCurvature`, `surfaceGrowth` (etkin değer), `gapCells` (+ `patches`), `gapAngle`, `narrowFaceCells` | yerel yüzey alanı (pm_surfhost) |
| `surfaceImprove`, `surfaceImproveSweeps`, `surfaceImproveGain` | kayıt surfaceImprove'dan önce alınır ve iyileştirme yüklemeden sonra yine koşar; yine de temkinle alındı |
| `surfaceThreads` | `Mesh.MaxNumThreads1D/2D` |
| `tetThreads` | `General.NumThreads` yüzey geçişlerinden önce ayarlanır |
| `defaultPatch`, `patch` (ad, tür, yüzler, label, near) | yüz → yama; `faceSize` yamaya göre uygulanır |
| `faceSize`, `bodySize`, `boi` | Gmsh arka plan alanları / yüz boyutları |
| `boiBody` | `volume <id>` ya da dosyanın **içeriğinin** SHA-256'sı + boyut |
| `periodic` | eşleme, CAD noktası basma, ana yüzün kopyalanması |

Bilerek dışarıda bırakılanlar (yüzey koduna girmezler; testlerle doğrulandı, bölüm 8):

| anahtar | neden |
|---|---|
| `threads` (OpenMP, `PM_THREADS`) | sonuç iş parçacığı sayısından bağımsızdır; 1 iş parçacığıyla kaydedilip 4'le yüklenen koşu da aynıdır |
| `tetAlgorithm` | yalnız `Mesh.Algorithm3D`; 2B örgüye girmez. GUI'nin yüzey adımı bu satırı yazmaz, ürün sahibinin `mesh.cfg`'si `delaunay` der: listeye girseydi sahibin asıl durumunda hiç yeniden kullanım olmazdı. HXT ile kaydedip Delaunay ile yükleyen koşu taze Delaunay koşusuyla aynıdır |
| `featureEdges`, `featureAngle` | dual / BL aşamasında kullanılır, yüzeye dokunmaz (`featureEdges wall` + `surfaceImprove on` durumu da doğrulandı) |
| `layers`, `layer*`, `cap*`, `size*` (hacim alanı), kalite, düzlemsellik, dual, `output`, kayıt dosyaları | SURFACE'tan sonra; `layers ... patches` içindeki periyodik yama SURFACE'ta yalnız **hata** verir |

GUI'nin yüzey anahtarları (`pmgui/rev_deps.py`, CFG_RULES'ta türü `surface` olanlar) bu listenin alt kümesidir:
`tests/test_yuzey_yeniden.py` bunu `pm_surfreuse.hpp`'den listeyi okuyarak denetler. Bu iş sırasında GUI'de bir
tutarsızlık düzeltildi: `maxCellSize` yalnız hacim ayarı sayılıyordu; arka uçta `maxSize`'ı düşürdüğü için artık yüzey
+ hacim ayarıdır (`STATE_RULES` `volume.maxCellSize`, `CFG_RULES` `maxCellSize`; `tests/test_revisions.py` buna göre
güncellendi).

## 4. Güvenlik denetimi (arka uçta)

`surfaceLoad` verilince sırayla (ilk başarısız denetim nedeni verir, yüzey normal örülür):

1. dosya var mı, okunuyor mu (`dosya yok`, `dosya okunamadi`)
2. biçim (`PMYUZEY 1`), başlık, `msh_bayt + tablo_bayt` dosya boyuna uyuyor mu (`dosya bozuk (kesik veya fazla veri)`),
   `veri_sha256` tutuyor mu (`dosya bozuk (ag verisi SHA-256 tutmuyor)`)
3. parmak izi: önce kayıt biçimi, program (`program farkli ...`), geometri (`geometri dosyasi degismis`), sonra farklı
   anahtarların adları (`ayar degismis: minSize,patch`)
4. 1. geçiş kaydı varsa ve okunuyorsa 1. geçiş yerine kaba 2B ağ (bölüm 2; kullanılamazsa 1. geçiş normal koşar);
   2. geçiş yerine `clear()` + `gmsh::merge` (geçici `.msh`, kayıt dosyasının yanında)
5. Gmsh model kutusu (`General.Min/Max X/Y/Z`, Gmsh'in `lc`'si) yüklemeyle değişmedi mi
6. periyodik modelde düğüm tablosu uyuyor mu, Gmsh sayaçları kayıttakine getirildi mi
7. `ag_ozeti` kayıttakiyle aynı mı

1–3 hiçbir Gmsh çağrısından önce yapılır; o durumda koşu `surfaceLoad`'suz koşuyla tam olarak aynıdır. 5–7 yalnız
Gmsh'in kendisi değişmişse başarısız olabilir (program izi bunu zaten yakalar); bu durumda da yüzey yeniden örülür,
fakat yükleme denemesi Gmsh sayaçlarını ilerletmiş olabileceği için neden satırına bu yazılır
(`... (yuklemeden sonra yeniden uretildi: Gmsh numara sayaclari normal kosudan farkli olabilir)`). Test edilen hiçbir
yapılandırmada bu yol oluşmadı. Bayat bir dosya hiçbir durumda sessizce kullanılmaz.

## 5. Günlük

```
[3] surface mesh, pass 2 (curved: size per face, planar: graded)   2.2s
[SURFACE] yeniden_kullanim=evet dosya="surface.pmsurf" dugum=57969 ucgen=116010 neden="ayarlar, geometri ve program ayni"
[STAGE] SURFACE end 2.023s yeniden_kullanim=evet
```
```
[SURFACE] yeniden_kullanim=hayir dosya="surface.pmsurf" neden="ayar degismis: maxSize"
[STAGE] SURFACE end 6.912s yeniden_kullanim=hayir
```
Kaydeden koşu: `[SURFACE] kayit dosya="..." dugum=.. ucgen=.. boyut_MB=..` (yüklenen dosyanın kopyasıysa
`kaynak=yuklenen_dosya`). `polyMesher_kayit.json`'a `"yuzey_yeniden_kullanim": {"istendi", "dosya", "kullanildi",
"neden"}` eklenir (yalnız `surfaceLoad` verildiğinde). `surfaceLoad`'suz koşunun günlüğü değişmez.

Tanı: `PM_YUZEY_TANI=1` ortam değişkeniyle her CAD varlığının özet satırı (`[SURFACE] tani ...`) yazılır (kaydeden ve
yükleyen koşunun satırları karşılaştırılarak hangi varlığın farklı yüklendiği görülür; ağı etkilemez).

## 6. GUI

* Yüzey adımı: çalışma kopyasına (`.pm_stage/surface.cfg`) `surfaceSave .pm_stage/surface.pmsurf`; başarıyla bitince
  kayıt `surface.vtk`'nin yanına (`<çalışma klasörü>/surface.pmsurf`) taşınır. Kullanıcının `surface.cfg` kopyası
  değişmedi (yalnız gösterim içindir).
* Hacim adımı: çalışma klasöründe `surface.pmsurf` varsa `mesh.cfg`'ye `surfaceLoad surface.pmsurf` eklenir (karar arka
  ucundur). Çalışma kopyasına ayrıca `surfaceSave .pm_stage/surface.pmsurf` eklenir: ayarlar değiştiği için yüzey
  yeniden örüldüyse yeni yüzey kaydedilir ve sonraki hacim koşuları (ör. yalnız BL ayarı değişince) onu kullanır.
  Kayıt, hacim koşusunun sonraki bir aşaması başarısız olsa da taşınır (kendi kendini doğrular).
* Sonuç Türkçe gösterilir: aşama listesinde `Yüzey  bitti 0.27 s (yeniden kullanıldı)` / `(yeniden üretildi)`, listenin
  altındaki notta ve konsolda `Yüzey ağı yeniden kullanıldı (10556 üçgen, kayıtlı yüzey ağı ayarlarla aynı)` ya da
  `Yüzey ağı yeniden üretildi: yüzey ayarları değişti: maxSize` (nedenler `pmgui/bl_log.py` `reuse_reason_tr`).
  Ekran görüntüleri: `docs/yuzey_yeniden_kullanim/01_hacim_yuzey_yeniden_kullanildi.png`,
  `02_hacim_yuzey_yeniden_uretildi.png`.
* Arka uç bu anahtarları tanımıyorsa (eski bir `polyMesher(.exe)`: bilinmeyen anahtar hatadır) GUI onları hiç yazmaz;
  bunu arka uç dosyasında `surfaceLoad` dizgesini arayarak anlar (yol + değişiklik zamanı + boyuta göre önbellekli).
* Elle çalıştırılan `mesh.cfg` kayıt yoksa da çalışır (`neden="dosya yok"`). Proje dosyaları değişmedi; kaydı olmayan
  eski projeler yüzeyi yeniden örer (`surfaceLoad` satırı yazılmaz).
* Uçtan uca test: `xvfb-run -a -s "-screen 0 1600x1000x24" python3 bench/e2e_yuzey_yeniden.py` (yüzey → hacim yeniden
  kullanır; yüzey ayarı değişir → yeniden üretir, neden `maxSize`; yalnız BL ayarı değişir → yeniden kullanır;
  yeniden kullanan koşu taze koşuyla bayt bayt aynı).

## 7. Yeniden kullanımın reddedildiği yapılandırmalar

Yalnız parmak izi farkı, bozuk / eksik dosya ya da başka bir program sürümü. Ölçülen hiçbir yapılandırmada
"yüklenebilir ama sonuç farklı" durumu bulunmadı; bu yüzden yapılandırmaya göre bir yasak yok. Yüklemeden sonraki
denetimler (bölüm 4, 5–7) böyle bir durumu yakalayıp yüzeyi yeniden örer.

## 8. Doğrulama

Araçlar: `tools/yuzey_yeniden_karsilastir.py` (A = tam koşu, S = yüzey koşusu + `surfaceSave`, B = `surfaceLoad`'lu tam
koşu; A ile B'nin bütün dosyaları bayt bayt, günlüğün sonuç satırları süreler ve yeniden kullanım satırları dışında
satır satır; B'nin kararı beklenenle), `tools/yuzey_yeniden_matris.sh` (aşağıdaki tablo).

### 8.1 Bayt özdeşliği (son derleme)

Her satır: A ile B'nin yazdığı bütün dosyalar (`constant/polyMesh` points / faces / owner / neighbour / boundary,
Fluent `.msh`, `bl_kayit.json`, `kap_arayuz.csv`, `duzlem_parcalar.json`; `polyMesher_kayit.json` süre, cfg metni ve
yeniden kullanım alanı dışında) ve günlüğün sonuç satırları. `OZDES` = hepsi aynı. `karar` B'nin kararıdır ve her satırda
beklenenle aynıdır (`evet`: yeniden kullanıldı, `hayir`: yeniden üretildi; B o zaman da A ile, yani kendi ayarlarıyla
taze koşuyla aynıdır).

| durum | ayar (Y: yalnız S, H: yalnız A ve B) | karar | neden | sonuç |
|---|---|---|---|---|
| kutu | + A surfaceSave'li == A | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| new3ar | - | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| new4 | - | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| sec | - | evet | ayarlar, geometri ve program ayni | OZDES (8 dosya + gunluk) |
| kutu | faceSizing local; surfaceGrowth 1.2 | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| kutu | featureEdges wall; surfaceImprove on | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| kutu | boi 5 2 2 15 10 10 0.3 | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| kutu | boiBody file "run/accept/kutu.step" 0.4 | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| kutu | gapCells 3 | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| kutu | -layers | evet | ayarlar, geometri ve program ayni | OZDES (8 dosya + gunluk) |
| kutu | layerMethod legacy | evet | ayarlar, geometri ve program ayni | OZDES (8 dosya + gunluk) |
| kutu | tetAlgorithm delaunay | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| kutu | faceSizing uniform | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| kutu | faceSizing graded | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| kutu | surfaceCurvature on; narrowFaceCells 2 | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| kutu | maxCellSize 0.8 | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| kutu | PM_THREADS 1 | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| kutu | PM_THREADS 2 | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| kutu | PM_THREADS 4 | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| kutu | PM_THREADS 4; S PM_THREADS 1 | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| kutu | S: GUI surface.cfg | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| kutu | H:layers n 2 growth 1.2 transition 0.272 patches walls | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| kutu | H:capSeed off | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| kutu | H:maxNonOrtho 65 | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| kutu | H:tetAlgorithm delaunay | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |
| kutu | Y:minSize 0.05 | hayir | ayar degismis: minSize | OZDES (10 dosya + gunluk) |
| kutu | Y:curvatureAngle 12 | hayir | ayar degismis: curvatureAngle | OZDES (10 dosya + gunluk) |
| kutu | patch giris type inlet faces 1; Y:patch giris type inlet faces 1 2 | hayir | ayar degismis: patch | OZDES (10 dosya + gunluk) |
| kutu | Y:scale 0.01 | hayir | ayar degismis: scale | OZDES (10 dosya + gunluk) |
| kutu | Y:surfaceImprove on | hayir | ayar degismis: surfaceImprove | OZDES (10 dosya + gunluk) |
| kutu | Y:tetThreads 2 | hayir | ayar degismis: tetThreads | OZDES (10 dosya + gunluk) |
| kutu | geometri degisti | hayir | geometri dosyasi degismis | OZDES (10 dosya + gunluk) |
| kutu | bozma kes | hayir | dosya bozuk (kesik veya fazla veri) | OZDES (10 dosya + gunluk) |
| kutu | bozma boz | hayir | dosya bozuk (ag verisi SHA-256 tutmuyor) | OZDES (10 dosya + gunluk) |
| kutu | bozma sil | hayir | dosya yok | OZDES (10 dosya + gunluk) |
| kutu | bozma bos | hayir | dosya bicimi taninmadi | OZDES (10 dosya + gunluk) |
| kutu | S: baska ikili | hayir | program farkli (baska bir polyMesher / Gmsh surumuyle kaydedilmis) | OZDES (10 dosya + gunluk) |
| mesh | S: GUI surface.cfg | evet | ayarlar, geometri ve program ayni | OZDES (10 dosya + gunluk) |

`mesh` = ürün sahibinin `run/sahip/mesh.cfg`'si (Delaunay), S'nin cfg'si GUI'nin `surface.cfg`'si gibi (`tetAlgorithm`,
`tetThreads`, katman satırları yok). Önceki derlemeyle (yalnız geçici dosya adı ve bellek bırakma farkı) ayrıca:
`run/sahip/hxt.cfg` (HXT + kap tohumları) ve `run/buyuk.cfg` (3 tekrar) `OZDES`, karar `evet`.

`surfaceLoad`'suz koşu `polyMesher_ref` ile (`tools/perf_karsilastir.py --ref ./polyMesher_ref`): kutu, new3ar, sec,
kutu + `faceSizing local; surfaceGrowth 1.2`, + `featureEdges wall; surfaceImprove on`, + `boi ...`, + `layerMethod
legacy` → hepsi `OZDES`.

### 8.2 Süre (en küçük / 3 koşu, 2 çekirdekli paylaşılan makine)

| durum | SURFACE A s | SURFACE B s | duvar A s | duvar B s | CPU A s | CPU B s | tepe RSS A MB | tepe RSS B MB |
|---|---|---|---|---|---|---|---|---|
| swirler `run/sahip/mesh.cfg` | 6.93 | 2.24 | 84.35 | 77.02 | 99.11 | 91.47 | 1056 | 1095 |
| `run/buyuk.cfg` | 7.59 | 2.39 | 99.81 | 93.63 | 115.33 | 109.47 | 1460 | 1428 |

SURFACE aşaması swirler'de 4.7 s, büyük durumda 5.2 s kısalır (kalan ~2 s: STEP okuma, 1. geçiş, boyut alanı, tet boyut
alanı). Tek koşuda ayrıntı (swirler, son derleme): 2. geçiş `clear + generate(2)` 4.77 s, yerine yükleme 0.13 s; 1.
geçiş 1.78 s. Toplam duvar / CPU farkları SURFACE kazancından büyük çıktı: geri kalanı makinedeki gürültüdür (aynı ağ,
aynı aşamalar). Tepe RSS farkı işaret değiştiriyor (+39 / −32 MB), sistematik bir artış görülmedi. Kayıt dosyası
swirler'de 6.37 MB (57969 düğüm, 116010 üçgen).

### 8.3 Diğer testler

* `bench/e2e_yuzey_yeniden.py` (Xvfb, gerçek arka uç): 21 denetim geçti (bölüm 6).
* `tests/test_yuzey_yeniden.py`: GUI yüzey anahtarları ⊂ arka uç parmak izi, günlük ayrıştırıcı ve Türkçe metinler,
  GUI cfg satırları (eski arka uca yeni anahtar yazılmaz: GUI, arka uç dosyasında `surfaceLoad` dizgesini arar).
