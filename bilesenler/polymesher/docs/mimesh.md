# MiMesh: polyMesher'ın özgün ağ çekirdeği

polyMesher iki ağ çekirdeğiyle çalışacak şekilde kuruludur. Seçim cfg'deki `mesher` anahtarıyla yapılır:

| `mesher` | Ne yapar | Durum |
| --- | --- | --- |
| `gmsh` (varsayılan) | CAD içe aktarma, yüzey ağı ve çekirdek tet Gmsh 5.0'da | Bugünkü davranış, bayt bayt aynı |
| `mimesh` | Özgün çekirdek MiMesh | Faz 2: eğri ve yüz ağları (periyodik eşler dahil) MiMesh'te; CAD, ağ deposu, tet ve kutuplu yüzler henüz Gmsh'te |

Gmsh seçeneği kaldırılmayacak: MiMesh hazır olduğunda da `mesher gmsh` çalışmaya devam eder.

Plan ve gerekçe: [Gmsh'siz özgün mesher planı](https://claude.ai/artifact/UYHod2Ls5pEEwvfakh4fZ1).

## Çekirdek katmanı (Faz 0)

polyMesher'ın Gmsh'e yaptığı her çağrı `pm::kern` arayüzlerinden geçer. Kaynakta doğrudan `gmsh::` çağrısı kalmamıştır.

| Arayüz | Erişim | Kapsam |
| --- | --- | --- |
| `Session` | `pm::kern::session()` | başlatma/kapatma, seçenekler, günlük, model yönetimi, `merge` / `write` |
| `Geom` | `pm::kern::geom()` | STEP içe aktarma, topoloji (varlık, sınır, komşuluk), izdüşüm, parametre, eğrilik, kütle |
| `MeshStore` | `pm::kern::store()` | düğüm ve eleman deposu (aşamalar arası veri), periyodik düğüm eşleri |
| `Mesher` | `pm::kern::mesher()` | boyut geri çağrısı ve alanları, gömme, periyodik kısıt, `generate(1/2/3)` |

Dosyalar:

- `pm_kernel.hpp`: dört arayüz. Gmsh başlığını içermez; imzalar gmsh.h 5.0.0'dakilerle aynıdır (varsayılan değerler dahil).
- `pm_kernel_gmsh.hpp`: Gmsh uygulaması; her yöntem aynı adlı Gmsh işlevine birebir iletir.
- `pm_kernel_select.hpp`: etkin çekirdeğin seçimi (`mesher` anahtarı) ve `session()`, `geom()`, `store()`, `mesher()`.
- `tools/kernel_uret.py`: ilk iki dosyanın üreticisi. Yeni bir Gmsh işlevi gerekirse önce bu betiğin `M` tablosuna eklenir:
  `python3 tools/kernel_uret.py <gmsh-sdk>/include/gmsh.h .`

Çalışma günlüğünde `[MESHER] cekirdek: gmsh` satırı, `polyMesher_kayit.json` ayarlarında `"mesher"` alanı yer alır.

## Faz 0 doğrulaması (2026-12-09)

`tests/a0_regresyon.sh` ile `run/accept` altındaki 58 vaka (swirler hariç; geometrisi depoda yok) ve `ornek/sektor`,
eski (v33.6) ve yeni ikiliyle koşuldu: 290 çıktı dosyasının SHA-256'sı birebir aynı, bütün vakalar `rc=0`. Taban ikilisinin
1 ve 4 iş parçacığında da aynı çıktıyı verdiği ayrıca doğrulandı. `-Wall -Wextra` uyarı sayısı değişmedi (7).

## Faz 1: geometri çekirdeği (OCCT)

`mimesh/mm_geom.hpp`, `pm::kern::Geom` arayüzünü OpenCASCADE (OCCT) ile uygular. Yalnız OCCT'ye bağlanır
(LGPL-2.1 + OCCT istisnası); Gmsh başlığı ve kodu kullanılmaz. Gmsh ile aynı sonucu vermesi gereken davranışlar Gmsh'in
belgelenmiş API'sinden ve çıktılarının karşılaştırılmasından kuruldu.

- STEP (XCAF ile, adlarla birlikte) ve BREP okuma. Varlık numaraları Gmsh seçeneğindekilerle aynıdır: `--list`
  çıktısındaki yüz numaraları ve cfg'lerin patch tanımları iki çekirdekte de geçerlidir.
- Topoloji: varlıklar, yönlü / birleşik / özyinelemeli sınır, komşuluklar, silme.
- Geometri: kütle, ağırlık merkezi, sınır kutusu, tür adı, izdüşüm, parametre, parametreden konum, eğrilik, asal eğrilikler;
  Faz 2'de eklenenler: birinci türev, yüzey normali, eğri / köşe → yüzey parametresi (pcurve; dikiş kenarında iki taraf).
- MiMesh'e özgü: STEP'te ad taşıyan yüzlerin adları (`stepFaceNames()`); Gmsh bunları okumaz.
- Henüz yok: `addPoint` / `fragment` (periyodik köşe işleme, Faz 5) ve IGES. Çağrılırsa açık hatayla durur.

Doğrulama: `mimesh/tools/mimesh_geom_karsilastir.py`, her modeli Gmsh 5.0.0 ve MiMesh ile açıp karşılaştırır
(topoloji tam eşit, sayılar göreli 1e-9, eğrilik 1e-6). CI'daki `mimesh-geom` işi bunu 21 modelde koşar:
`run/accept` (14), `ornek` (3), persistCAD örnekleri (enjektör, 5 hacim ve 129 yüz dahil 4 model). 2026-12-09 sonucu:
21 / 21 eşit. Endüstriyel modellerde 209 izdüşümde Gmsh yerel bir en yakın noktada kalırken MiMesh gerçek en yakın
noktayı buldu; karşılaştırma bunu MiMesh'in noktası Gmsh'inkinden uzak değilse kabul eder.

Derleme ve karşılaştırma (Linux):

```
sudo apt-get install libocct-data-exchange-dev libocct-modeling-algorithms-dev libocct-foundation-dev \
    libocct-modeling-data-dev libocct-ocaf-dev libocct-visualization-dev
pip install gmsh==5.0.0
bash mimesh/derle.sh /tmp/mm_geom_dump
python3 mimesh/tools/mimesh_geom_karsilastir.py /tmp/mm_geom_dump run/accept/*.step ornek/*.step
```

OCCT geometri çekirdeği henüz polyMesher ikilisine bağlı değil (Faz 2'de geometri sorguları Gmsh üzerinden gider), bu
yüzden polyMesher'ın Windows derlemesi OCCT gerektirmez.

## Faz 2: yüzey ağı (2026-12-09)

`mesher mimesh` artık çalışır. Eğri (1B) ve yüz (2B) ağlarını MiMesh üretir ve ağ deposuna yazar; tet (3B) ve MiMesh'in
henüz yapamadığı yüzler geçici olarak Gmsh'tedir. Her `generate` çağrısı ne yapıldığını yazar:

```
[MIMESH] 1B: 15 egri MiMesh, 10 nokta   0.00s
[MIMESH] 2B: 7 yuz MiMesh, 1 periyodik kopya (3836 ucgen)   0.02s
```

Dosyalar (hepsi bağımsız yazıldı, Gmsh kodu kullanılmadı):

- `mimesh/mm_tri2d.hpp`: parametre düzleminde metrik tabanlı üçgen ağ üreticisi. Bowyer-Watson Delaunay ekleme
  (anizotrop metrikte boşluk testi), sınır kenarlarının kenar çevirmeyle geri kazanılması, cepheden ilerleyen Delaunay
  nokta yerleştirme (Rebay 1993), kötü üçgenlere kurtarma noktası, kenar çevirme ve Laplace düzgünleştirme. Kurtarma
  noktası iki sınır kenarlı üçgene (dar köşe: kalite köşe açısıyla sınırlı, bölmek kötüleştirir) ve ağırlık merkezi en
  uzun kenara metrikte 0.3'ten yakın olan üçgene (boydan dar şerit) eklenmez. Sınır
  noktalarına dokunmaz, sınıra nokta eklemez (komşu yüzlerin eğri ağları ortaktır). Tekrarlanabilir (aynı girdi, bit bit
  aynı ağ).
  Kenar çevirme ve düzgünleştirme turlarında sonucu önceki denemeyle aynı olacak denemeler atlanır (ilgili noktalar ve
  üçgenler değişmemişse; ağ bit bit aynı, `MIMESH_TRI2D_ATLAMA=0` kapatır; ölçüm: `docs/yuzey_iki_gecis.md`).
- `mimesh/mm_surfmesh.hpp`: boyut alanı, eğri ve yüz ağı.
  - Boyut: `Mesh.MeshSizeMin/Max/Factor`, `MeshSizeFromCurvature` (2π'de N eleman), `MeshSizeExtendFromBoundary`
    (sınır boylarının yüz içine doğrusal aktarımı), `MinimumCircleNodes` / `MinimumCurveNodes`, boyut geri çağrısı ve
    alan türleri Distance / Threshold / Constant / Box / Min / Max; anlamları Gmsh kılavuzundaki gibi.
  - Eğri: boyut alanının yay boyunca integrali (∫ ds / h) ile düğüm sayısı ve yerleri; uyarlanır örnekleme.
  - Yüz: sınır eğrileri yönlü sırayla döngülere bağlanır, düğümler yüzün pcurve'leriyle (u, v)'ye taşınır (dikiş
    kenarında döngüyü sürdüren taraf seçilir); metrik = birinci temel form / h²; üçgenler yüzün normaline göre yönlenir
    (Gmsh ile aynı).
  - Boolean sonrasında bir telin kenarları karışık sırada gelebilir (ör. dikişi bir delikten geçen gömlek). Dikişli yüzde
    zincir (u, v)'de atlıyorsa döngüler pcurve uçları izlenerek yeniden kurulur (`rechainInUV`); sürekli zincire dokunulmaz.
- `mimesh/mm_hybrid.hpp`: `pm::kern::Mesher` uygulaması. `generate(d)` yalnız ağsız varlıkları ağlar (polyMesher her
  geçişten önce depoyu temizler). 3B için MiMesh'in ağladığı varlıklar Gmsh'ten gizlenir (`Mesh.MeshOnlyVisible`; Gmsh
  onları yeniden ağlamaz ama tet üreticisi üçgenlerini kullanır). Düğüm numaraları kullanılan en büyük numaradan sürer
  (Gmsh'in `getMaxNodeTag`'i temizlikten sonra eski değeri verir; boşluk kalırsa Gmsh sonraki generate'te bütün
  düğümleri yeniden numaralar ve polyMesher'ın aşamalar arası tuttuğu numaralar bozulur). Periyodik / gömülü kısıtlar,
  boyut alanları ve MiMesh'in ağladığı varlıklar model başına tutulur (`HybridSession` model yaşam döngüsünü bildirir:
  `addModel` yeni durum, `removeModel` / `clearAll` / `finalize` siler, `merge` Gmsh'in adsız modele verdiği yeni adı
  izler: `surfaceLoad` modeli yeniden adlandırır ve durum kaybolursa 3B'de Gmsh takılır); BOI gövdesinin geçici modeli
  ana modelin kısıtlarını görmez.
- Periyodik yüz eşleri (`setPeriodic(2, ...)`, dönme ve öteleme): ana yüz MiMesh'te ağlanır, eş yüz onun dönüşümle
  kopyasıdır. Eş yüzün her eğrisi ana yüzün bir eğrisinin görüntüsü olmalı (uç ve 7 ara noktada denetlenir, parametre
  doğrusal eşlenir, yön ters olabilir); eğriler de kopyalanır. Ağ yazıldıktan sonra Gmsh'e `setPeriodic` yeniden
  verilir ("ağdan sonra çağrılırsa düğüm eşlerini üretir", Gmsh API belgesi), böylece `getPeriodicNodes` dolu kalır.
  Eşleşmeyen eşler (zincir, dejenere eğri, karşılığı olmayan eğri) Gmsh'e kalır; Gmsh'siz çekirdekte hata verir ve
  günlüğe `[MIMESH] periyodik yuz <eş> (ana <ana>) kopyalanamadi: <neden>` yazılır. 2026-12-11'den beri MiMesh şunları
  da kopyalar (önceden Gmsh'siz çekirdekte "1B ag uretilemedi (... periyodik egri ...)" hatasıyla duruyordu):
  - iki yüzün ortak eğrisi dönüşümle kendi üzerine gidiyorsa (eksenden geçen dilim: eksen eğrisi) bir kez ağlanır;
  - kapalı eğriler (periyodik yüzde delik);
  - birden çok yüzlü periyodik yamalarda iki eş yüzün ortak eğrisi ve çift periyodik kanalda köşe eğrisi (kopyanın
    kopyası: eğriler ana eğrileri ağlandıkça sırayla kopyalanır; bir ana eğri farklı çiftlerde kullanılabilir);
  - doğrusal parametre eşlemesi tutmayan aynı eğri (farklı kırpılmış B-spline): uçlar eşlenir, 7 ara nokta eş eğriye
    sırayla izdüşer; kopya düğümlerinin parametresi izdüşümle bulunur.
  Kapı vakaları `tests/data/periyodik/` (`pasta`, `delikli_kanal`, `cift_periyodik`, `parcali_sektor`; üretici `uret.py`). `fragment` gerekmedi. Arka uca giden `MeshOnlyEmpty` / `MeshOnlyVisible` seçenekleri hata olsa da geri yüklenir.

Gmsh'e bırakılanlar: eşleşmeyen periyodik yüz eşleri, dejenere kenarlı (kutup) yüzler, yüze gömülü nokta / eğri taşıyan
yüzler ve MiMesh'in başaramadığı yüzler.

### Faz 2 doğrulaması

- `mesher gmsh`: 18 kabul vakasında çıktılar Faz 1 ikilisiyle bayt bayt aynı (`tests/a0_regresyon.sh`).
- `mesher mimesh`, 16 kabul vakası: hepsi `RESULT: mesh valid, all quality limits met`. Hücre sayıları Gmsh seçeneğinin
  -%9 ile +%0.3 arasında (çoğu -%1..-%3); en büyük non-ortogonallik 54-68° (Gmsh 58-69°), en kötü ortogonal kalite
  çoğunda Gmsh'e yakın.
- `sektor` periyodik arayüz non-ortogonalliği (cyclic, en büyük değer): neden MiMesh üçgenleri değil. Bütün eğri ve yüzler
  hibrit akışta Gmsh'e bırakıldığında da 34.6° (tek çağrılı Gmsh 21.8°). En kötü yüzler kanat (yüz 6) ile periyodik
  düzlem arasındaki dar aralıkta (3.46°, r = 20'de ~1.2 birim) göbek-kanat-periyodik köşesindeki eski yöntem (legacy) BL
  prizma yüzleri; değer yüzey ağına çok duyarlı. maxSize 2.8 / 2.9 / 3.0 / 3.1 / 3.2 ile: Gmsh 21.8 / 28.1 / 21.8 /
  23.4 / 17.6°; MiMesh (Gmsh'te periyodik) 40.6 / 31.4 / 39.7 / 36.1 / 31.5°; MiMesh periyodik kopyayla 33.3 / 20.4 /
  25.9 / 21.5 / 43.3°. Kalıcı çözüm polyMesher tarafında: periyodik yamalar için BL-önce yöntemi (değerlendirme
  belgesindeki plan). Öteleme periyodiği (kutu, yüz 3-4): MiMesh 14.7°, Gmsh 16.2°.
- Onarım öncesi kapı (`tests/mimesh_kapi.sh`, CI'da): polyMesher'ın onarım adımı kötü yüzey ağını gizleyebildiği için
  `[STAGE] POLYQUALITY end sinir_alti_hucre=` (onarım öncesi sınır altı hücre) iki çekirdekte karşılaştırılır; MiMesh
  yolu Gmsh yolundan kötüyse hata. Vakalar: sektor, boru, kutu_silindir_bl_yok, aralik_1x, cad_dikis, cad_dikis_dar,
  keskin_kama, keskin_kama_ar. İlk sürümde 4 dar köşe / şerit vakası 99 / 18 / 4 / 4 hücre veriyordu (Gmsh 0; onarım
  38.6 s'ye kadar): 10° kama ucunda ve 0.04-0.6 genişlikli şerit yüzde kurtarma noktası kalitesiz üçgen üretiyordu.
  Düzeltmeden sonra 18 kabul vakasının hepsinde 0.
- Geliştirme yardımı: `MIMESH_ARKA_YUZ="3,7"` ortam değişkeni bu yüzleri arka uca (Gmsh) bırakır (eğriler MiMesh'te
  kalır); hangi yüzün ağı sonraki aşamalarda farka yol açıyor, ikiye bölerek bulmak için.
- Yüzey ağı karşılaştırması (`mimesh/tools/mm_surf_test.cpp`, aynı boyut ayarlarıyla, h = köşegen / 40, eğrilikten 24,
  21 model): MiMesh 2 kutuplu yüz dışında bütün yüzleri ağlıyor. Üçgen sayıları çoğu modelde Gmsh'in ±%5'i içinde (en
  büyük farklar: `swc_rr_001` +%23, `enjektor_09DB01_akis` -%26). En kötü üçgen kalitesi 15 / 20 modelde Gmsh'ten iyi; ince
  açılı CAD köşeleri olan 5 modelde (`cad_dikis`, `cad_dikis_dar`, `keskin_kama`, `atm_ps_001`, `swc_rr_001`) kötü. Yüzey
  ağı süresi Gmsh'in 1/3 - 1/15'i (tek iş parçacığı). Gmsh 4.15.2 `enjektor_09DB01` modelinde bu ayarla yüzey ağı
  sırasında çöküyor (segmentation fault); MiMesh aynı modeli ağlıyor (128 / 129 yüz, biri kutuplu).
- `tests/cpp/mimesh_tri2d_tests.cpp`: 51 denetim (ters üçgen yok, sınır korunur, Euler karakteristiği, kalite, metrik
  kenar boyu, tekrarlanabilirlik, kesişen döngü reddi, 10° kama ucu bölünmez, dar şeride iç nokta eklenmez).


## Faz 2c: OCCT geometri çekirdeği polyMesher'da (2026-12-09)

`-DPM_OCCT` ile derlenen polyMesher'da `mesher mimesh` yolunun bütün CAD sorguları (topoloji, değer, türev, normal,
eğrilik, izdüşüm, parametreleme) OCCT'de (`mimesh/mm_dualgeom.hpp`, sorgu kodu Faz 1'in `mm_geom.hpp`'si). Ağ deposu ve tet
henüz Gmsh'te olduğu için CAD iki çekirdeğe de aktarılır; her `synchronize`'dan sonra iki modelin varlık listeleri ve
sınır kutuları karşılaştırılır. Eşitlik bozulursa (OCCT tarafında henüz olmayan `fragment` / `addPoint`: periyodik köşe
izdüşürme, ya da beklenmeyen fark) o modelin sorguları Gmsh'e döner ve günlüğe bir kez yazılır:

```
[MIMESH] geometri: OCCT (7 yuz; Gmsh modeli depo ve tet icin es tutuluyor)
[MIMESH] geometri: OCCT modeli Gmsh ile es degil (fragment (OCCT tarafinda henuz yok)); sorgular Gmsh'te
```

OCCT başlıkları ayrı derleme biriminde (`mimesh/mm_occ.cpp`): `<unistd.h>`'nin `R_OK` makrosu polyMesher'ın adlarıyla
çakışıyor. Modeller HybridSession'ın model yaşam döngüsünü izler (BOI geçici modeli, `surfaceLoad` yeniden adlandırması).
captrans'ın depoya eklediği ayrık noktalar (`addDiscreteEntity`) OCCT modelinde yoktur; bunlar zaten ağlı olduğu için
MiMesh'i etkilemez.

Doğrulama (Linux, OCCT 7.6): 18 kabul vakasının hepsi geçerli, hepsinde OCCT devrede; 15'inde ölçütler Gmsh geometrili
MiMesh ile aynı, `kama_aralik` / `keskin_kama` küçük farklı (izdüşümler: Gmsh yerel minimumda kalabiliyor), `sektor`
periyodik arayüzü 41.0° (yukarıda: bu ölçüt çok gürültülü). Kapı (onarım öncesi sayaçlar + surfaceLoad) geçiyor. CI:
`mimesh-geom` işi OCCT'li polyMesher'ı derleyip kapıyı koşar (OCCT 7.9). Windows: `polymesher-windows-occt.yml` (MSYS2).

## Faz 2d: sağlam geometrik predikatlar (2026-12-09)

`mimesh/mm_predicates.hpp`: `orient2d`, `incircle`, `orient3d`, `insphere`. Bağımsız yazıldı; yöntem Shewchuk 1997
makalesinden (Discrete & Computational Geometry 18): önce çift duyarlıklı değer ve makalenin statik hata sınırı, sınırın
altında kalırsa genişleme aritmetiğiyle (Two-Sum, FMA ile Two-Product, Grow-Expansion) açılmış determinantın tam işareti.
Makalenin uyarlamalı ara aşamaları yok (tam yol nadir). `mm_tri2d.hpp`'nin bütün yön testleri (yer bulma, çevirme
geçerliliği, kesişme, yıldız biçimi) ve boşluk (cavity) testi bunlarla: metrik boşluk testi noktalar eklenen noktanın
metriğiyle eşlendikten sonra tam `incircle` (eşçemberli = dışarıda; eski 1e-12 paylı yarıçap karşılaştırması kalktı).
Tet çekirdeği (Faz 3) `orient3d` / `insphere`'i kullanacak.

Testler (`tests/cpp/mimesh_predicates_tests.cpp`, 10 denetim): tamsayı koordinatlarla `__int128` üzerinden kesin
determinantla karşılaştırma (20000 rastgele yapılandırma, 4 predikat), 2^50 civarında neredeyse doğrusal noktalar, düz
çift duyarlık formülünün 20000 girdinin 11730'unda işareti yanlış verdiği durum (predikat 0 hata), eşçemberli /
eşküresel / eşdüzlemli noktalarda tam 0, işaret kuralları. 18 kabul vakası geçerli; kapı (onarım öncesi sayaçlar) geçiyor.

## Faz 3a: özgün ağ deposu ve tet girdi arayüzü (2026-12-09)

`mimesh/mm_store.hpp` (`pm::mimesh::Store`): `kern::MeshStore`'un özgün uygulaması. Davranış Gmsh API belgesinden ve
Gmsh ile aynı çağrıların sonuçları karşılaştırılarak kuruldu (Gmsh kodu okunmadı). Gözlenen ve uygulanan kurallar:

- düğüm / eleman numarası verilmezse en büyük + 1; en büyük numara temizlemede küçülmez;
- `addDiscreteEntity` numarası: o boyuttaki var olan varlıkların en büyüğü + 1 (silinenin numarası yeniden kullanılır);
- `getNodes(..., includeBoundary)`: varlığın kendi düğümleri, ardından kapanış: doğrudan sınır geometrinin verdiği sırayla
  ve tekrarlarıyla (dikiş eğrisi iki kez, kapalı eğrinin noktası iki kez), daha derin boyutlar ilk görülme sırasıyla bir
  kez, noktalar numara sırasıyla; `getNodes(-1,-1)` parametre döndürmez;
- `getElements`: tür numarasına göre artan, her türde varlıklar (boyut, numara) sırasıyla;
- `getElementsByType`: tam boyutta ayrılmış dizi "önceden ayrılmış" sayılır ve yalnız o doldurulur (yalnız düğüm dizisi
  ayrılmışsa numara dizisi boş kalır); `numTasks > 1`'de her görev `i*N/numTasks` dilimini doldurur;
- periyodik düğüm çiftleri: ana / bağımlı varlık ve dönüşüm verilir, çiftler konumla (dönüşüm altında) eşlenir.

Doğrulama modu: `mesher mimesh` + `MIMESH_DEPO_DENETIM=1`. Her depo çağrısı iki depoya gider (`mm_store_mirror.hpp`):
sonuç Gmsh'ten döner (çıktı aynı), MiMesh deposunun sonucu karşılaştırılır, farklar `[MIMESH-DEPO] fark ...`, özet
`[MIMESH-DEPO] ozet` / `cagrilar` satırlarında. Gmsh deposu üretim, periyodik tanım, model veya varlık değişince kendi
kendine değiştiği için gölge o anda Gmsh'ten baştan kurulur. Sonuç: 17 kabul vakası + sektor kaydet/yükle (periyodik
düğüm çiftleri dahil) 0 fark; OCCT derlemesinde de 0 fark. Kapı betiği (`tests/mimesh_kapi.sh`, CI) MiMesh koşularını
bu modda yapar ve fark varsa hata verir. Birim testleri: `tests/cpp/mimesh_store_tests.cpp` (31 denetim).
Depo henüz üretimde kullanılmıyor: Gmsh'in tet üreticisi kendi deposuna yazdığından değişim tet çekirdeğiyle birlikte olacak.

`mimesh/mm_tet_input.hpp`: tet çekirdeğinin girdi / çıktı yapıları. `collectTetInput` depodan hacim sınırlarını (yüz
üçgenleri ve düğümleri, depo numaralarıyla), gömülü yüz / eğri / noktaları toplar; `orientVolume` yüz yönlerini CAD yön
kurallarından bağımsız kurar (paylaşılan kenarlar üzerinden tutarlı kabuklar, dış kabuk pozitif, boşluk kabukları
negatif hacim; Gmsh'in `getBoundary` işaretleri ile üçgen yönleri her zaman uyuşmuyor, örnek: kutudan silindir çıkarılmış
katıda delik yüzü); `checkClosed` kapalılığı denetler (hata hasadının ilk kaydı, `TetFailure`); `storeTetOutput` yeni
düğümleri ve tetleri depoya yazar. Gmsh'in yüzey ağıyla denendi (kutu - silindir + ikinci kutu: iki hacim kapalı, hacimler
doğru). Birim testleri: `tests/cpp/mimesh_tet_input_tests.cpp` (14 denetim; boşluklu küp, rastgele ters yüzler, açık kabuk).

## Faz 3 başlangıcı: 3B Delaunay ve sınır uygunluğu hasadı (2026-12-09)

`mimesh/mm_tet.hpp`: `Delaunay3`, bağımsız yazılmış Bowyer-Watson artımlı Delaunay (komşuluk üzerinden yürüyerek nokta
bulma, Morton sıralı BRIO ekleme sırası, tam işaretli `orient3d` / `insphere`; boşluk yıldız biçimli değilse
genişletilir). Testler (`tests/cpp/mimesh_tet_tests.cpp`, 12 denetim): rastgele, ızgara (eşdüzlemli / eşküreli,
tekrarlanan nokta), küre yüzeyi; yapı geçerli, Delaunay ihlali 0, hacim korunuyor. 20 000 rastgele nokta 0,24 s.

Hasat (`mesher mimesh` + `MIMESH_TET_HASAT=1`): her `generate(3)`'te tet girdisi depodan toplanır (BL kapak yüzeyi +
captrans gömülü eğrileri dahil), sınır noktalarının Delaunay'i kurulur ve girdi üçgenlerinin / kenarlarının kaçının
kendiliğinden bulunduğu `[MIMESH-TET]` satırına yazılır (ağ Gmsh'te üretilmeye devam eder). 17 kabul vakası:

| vaka | nokta | eksik üçgen | eksik kenar | gömülü kenar eksik |
|---|---|---|---|---|
| boru, boru_bl_yok, kutu_* (6), sektor | 1 218 - 2 258 | 0 | 0 | 0 |
| basamak, l_kanal | 1 566 - 2 066 | %0,3 | %0,1 | 0 |
| cad_dikis, cad_dikis_dar, kutu_silindir | 6 946 - 8 839 | %0,5 | %0,2 | 0 |
| ince_plaka | 1 428 | %1,4 | %0,5 | 0 |
| aralik_1x | 549 | %3,5 | %1,2 | 0 |
| keskin_kama | 862 | %7,6 | %2,6 | 0 |
| kama_aralik | 913 | %11,5 | %4,2 | 0 |

Bütün hacimler kapalı, Delaunay her vakada geçerli (≤ 0,12 s). Eksik üçgen sayısı eksik kenarın hemen hep iki katı:
eksikler büyük ölçüde tek köşegen değişimi (yüzeydeki bir dörtgenin öbür köşegeni), en çok dar kama / aralık
geometrilerinde. Sınır kurtarma (Faz 3b) bunları yüzeyi değiştirmeden geri getirmeli (BL kapak yüzeyi sabit).

### Sınır kurtarma (Faz 3b, yüzey sabit; kişinin seçimi 2026-12-09)

Yüzey ağı değişmez (BL kapak yüzeyi ve düğüm numaraları korunur). Sıra: (1) uzak tetler atılır, dışbükey örtünün
tetlemesi kalır (örtü üzerindeki kenarların halkası açık); (2) var olan girdi kenarları / üçgenleri korunur, hiçbir
takas onları silemez; (3) eksik kenar için onu kesen tet yüzleri 2-3 takasıyla, kesen kenarlar kenar silmeyle
(halka çokgeninin s'yi t'den ayıran üçgenlemesi, dinamik programlama: 3-2, 4-4 ve genel n -> 2(n-2) takası; açık halkada
örtü yüzleri değişebilir) kaldırılır; her takas yalnız kesişme sayısını azaltırsa tutulur; (4) kalan kenarlar için
alana iç Steiner noktası: kenarın ortasından iki girdi üçgeninin iç normaline doğru kenar boyunun %25'i (olmazsa %12,
%45) kaydırılmış nokta, kısıtlı Bowyer-Watson ile (boşluk korunan yüzü geçmez, korunan kenarı silmez) eklenir ve
takaslar tekrarlanır. Üçgenler kenarları gelince kendiliğinden geliyor.

17 kabul vakası (`MIMESH_TET_HASAT=1`): 16'sında bütün sınır kurtarıldı; kama_aralik'ta 103 eksik kenardan 1'i ve
2 üçgen kaldı. İç Steiner noktası: kama_aralik 41, keskin_kama 7, aralik_1x / ince_plaka / l_kanal 1, diğerleri 0.
Süre ≤ 0,6 s. Yapı her vakada geçerli. Sırada: kalan durum, alan içi / dışı ayrımı, boyut alanına göre iç nokta
ekleme, kalite iyileştirme ve depoya yazma (Gmsh tet yerine, başaramayan hacim Gmsh'e).

### MiMesh ve Gmsh karşılaştırması sonrası düzeltmeler (2026-12-09)

- **OCCT yüzey izdüşümü:** `GeomAPI_ProjectPointOnSurf` her çağrıda global extrema araması yapıyordu (B-spline yüzeyde ~0,6 ms). Serbest biçimli yüzeylerde artık yüzün uv kutusundaki 17x17 örneğin en yakınından Newton ile iniliyor; başarısız olursa eski global arama devreye giriyor. Eğri ve yüzey projektörleri iş parçacığı başına önbellekte. linkrods'ta dual aşamasındaki CAD closestPoint süresi 37,6 sn'den 0,12 sn'ye, toplam süre 41 sn'den 4,5 sn'ye indi (Gmsh 14 sn). Hücre sayıları değişmedi ve geometri karşılaştırması 21/21 eşit kaldı.
  - Büyük modelde (NASA CRM, koordinatlar 1e4 mm) sorguların %11'i yine global aramaya düşüyordu: ölçüt `1e-9 |r| |S|`, yüzeye yakın noktada koordinat yuvarlama hatasından küçük kalıyordu. Ölçüte yuvarlama payı eklendi; kötü başlangıçta (kutup, uv sınırına takılma) sonraki en yakın 6 örnekten yeniden başlanıyor. Kaydedilmiş 52.326 yavaş CRM sorgusundan 1.047'lik örnekte hepsi hızlı yoldan ve OCCT ile aynı uzaklıkta (1e-6 mm içinde) bulundu: 11 ms yerine 10 µs. CRM (4 katman, 2,2 M hücre, 2 iş parçacığı) POLY aşaması 589 sn'den 57 sn'ye indi (589 sn'lik koşu sorguları da kaydediyordu).
- **Dar bant hizalaması (`alignNarrowBands`):** iki kapalı eğri arasında kalan ve genişliği düğüm aralığının 0,3 katından küçük olan yüzlerde (kısa silindir veya koni şeridi, varsa bir dikiş eğrisiyle) karşı eğri, daha çok düğümlü eğrinin düğümlerinin en yakın noktalarını alıyor. Aksi halde şeritte 150-180° açılı "ayakta" üçgenler oluşuyordu. enjektor_akis'teki yüz 44 (0,02 genişlikte) bunun örneği. Tanı için `MIMESH_BANT_DEBUG=1`.
- **Dar açılı köşeler (denendi, alınmadı):** bir yüzün iki eğrisi küçük açıyla bir noktada buluşunca eğriler ayrı ayrı bölümlendiği için düğümler karşı karşıya gelmiyor. Tur 12 kaba ağında onarım öncesi 79 kötü yüzün 56'sı gerçekten böyle 16 köşede: kanat uçlarında, açı 5° ve 10°, hepsi katman hücresi. Buna rağmen 1D bölümlemeyi değiştirmek kazandırmadı. Onarım öncesi sınır altı hücre 118 iken: yalnız 5°'lik köşelerde düğümleri karşılıklı dizince 123, ikisinde birden 139, ilk aralığı 1,4 katına çıkarınca 159, 0,6 katına indirince 278 oldu; 40°'ye kadar bütün köşeleri dizince tet ağı kurulamadı. Sorun köşedeki katman sütunlarının kendisinde. Yerel onarım bu hücrelerin hepsini bugün de sınırların içine alıyor (118 → 0).
- **enjektor_akis:** düzeltmeden sonra onarım öncesi kötü hücre sayısı 7'den 4'e indi. Boyut taramasında (maxSize x 0,90-1,15, 8 nokta) toplam kötü hücre MiMesh'te 50'den 23'e düştü; Gmsh'te bu sayı 31. Geçersiz kalan koşular MiMesh'te 3/8'den 2/8'e indi, Gmsh'te 1/8. Kalan kötü hücreler 12,4 mm civarındaki yarık bölgesinde (koni + düzlem kesişimleri, hiperbol kenarları, minSize'dan kısa daireler) ve küçük bozulmalara çok duyarlı: tek tek eğrileri Gmsh'e göndermek de sonucu 0'a çekiyor. Bu yüzden belirli bir hata değil, sınırda bir model; kapıya eklenmedi.

### İşlem bazında MiMesh / Gmsh karşılaştırması (2026-12-09)

- **Profil katmanı:** `MIMESH_PROFIL=<dosya>` etkin çekirdeğin (gmsh ya da mimesh) önüne `pm::kern` arayüzlerinin her yöntemi için çağrı, süre ve öğe sayacı takar; dosya program sonunda yazılır. Katman `mimesh/tools/profil_uret.py` ile `pm_kernel.hpp`'den üretilir (`mimesh/mm_profile.hpp`). Toplama aracı: `mimesh/tools/profil_ozet.py <kök>`.
- **İşlem ölçüm aracı:** `mimesh/tools/mm_islem_karsilastir.cpp`; derleme `bash mimesh/tools/islem_derle.sh <gmsh-sdk>`. Bir STEP modelinde şunları ölçer: STEP okuma, eğri ve yüzey sorguları (tek noktalı çağrı, polyMesher gibi), sınır kutusu ve kütle, eğri ve yüzey ağı (alan hatası, sapma, açılar), aynı yüzey ağı üzerinde tet ağı (MiMesh `meshTets` ve Gmsh `generate(3)`), ağ deposu yazma ve okuma. Özet: `mimesh/tools/islem_ozet.py`.
- **Bu ölçümle bulunan ve düzeltilen sorunlar:**
  - B-spline yüzeyde parametreleme çağrı başına 1-8 ms sürüyordu. Nedeni, yüzey üzerindeki noktada Newton'un yakınsama ölçütünün sağlanamamasıydı; şimdi 1-20 µs.
  - Eğri izdüşümü uç noktaları da karşılaştırıyor.
  - `getAdjacencies` önbellekli: 107 µs'den 1,8 µs'ye indi.
  - `Delaunay3::locate`, `dropFar` sonrasında içbükey kalan kabukta yürüyüşü bırakıp tam taramaya geçiyor (as1'de takılma). Kabuk dışındaki nokta eklenmiyor.
- **Kalanlar:**
  - Tet sınır kurtarma 21 modelin 18'inde tam; as1 (çok parçalı montaj), atm_ps ve enjektor_akis'te kurtarma tamamlanmıyor, bu hacimler Gmsh'e gidecek.
  - MiMesh tet ağı aynı h ile Gmsh'ten yaklaşık 2 kat fazla tet üretiyor; Gmsh iç boyutu sınırdan büyütüyor, MiMesh'te bu boyut dereceleme yok.
  - screw modelinde sınır kutusu farkı var (bilinen OCCT / Gmsh model uyuşmazlığı).

### Poly dönüşümüne yatkın tet ağı (Faz 3c, 2026-12-09)
`MIMESH_TET=1` ile 3B MiMesh'te (`mm_hybrid.hpp` ownTets; başarısız hacim Gmsh'e gider). polyMesher'ın dual noktası, çevrel
merkez tetin içinde güvenli bölgedeyse (tüm barisentrik ≥ 0.04) çevrel merkezdir; Delaunay + çevrel merkezi içte tetler
dik (Voronoi) dual yüzler verir. Bu yüzden:
- **ODT turları** (`TetMeshOptions::odtRounds`, varsayılan 3): iç noktalar tetlerinin hacim ağırlıklı çevrel merkezlerine
  taşınır, Delaunay yeniden kurulur ve sınır yeniden kurtarılır. Kurtarma Steiner noktaları sabit kalır.
- Takas yok (Delaunay bozulur); yalnız kalite < `sliverFix` (0.3) tetlerde yerel takas/taşıma (kapak tohumları ile yüzey
  arasındaki ince tetler, yoksa polyMesher tohumları geri alıp çekirdeği yeniden örüyor).
  Kısa bir sınır kenarının (boyut alanının çok altında iki sınır düğümü) tuttuğu ince tete kenarın yanına nokta
  ekleme adımı vardır ama varsayılan KAPALI (`Delaunay3::needleSplit`, `MIMESH_TET_IGNE=1` açar;
  `docs/tet_rezervasyon.md` bölüm 5); tek tek inceltmede bölgeler eklemeyle taşınır (bölüm 6, ağ aynı).
- İnce tet bölmesi (`sliverSplit`) kapalı: polyMesher girdisinde iç noktaların yarısını oluşturuyordu.
- Yoğunluk: çevrel yarıçap > 1.2 h olan tet inceltilir; h = tepe noktalarındaki boyutların ortalaması (Gmsh ile ±3% hücre).
- Ortam değişkenleri: `MIMESH_TET_ODT`, `MIMESH_TET_INCE`, `MIMESH_TET_SLIVER`, `MIMESH_TET_BOLME`, `MIMESH_TET_ZAMAN` (faz
  süreleri), `MIMESH_DUAL_TAHMIN=1` (her hacmin dual tahmini, `mm_dualest.hpp`; Gmsh tetleri için de).

Ölçüm (polyMesher, son ağ, Gmsh / MiMesh tet): non-ortho ort. boru 6.01 / 5.11, kutu_silindir 6.14 / 4.96, cad_dikis 9.19 /
8.26, l_kanal 11.51 / 10.85, basamak 12.11 / 11.95, ince_plaka 13.05 / 12.79, keskin_kama 10.40 / 10.06; hücre sayısı ±3%;
kötü hücre 0; kapı (`MIMESH_TET=1 tests/mimesh_kapi.sh`) geçer. CAD: as1 8.69 / 6.95 (18 hacmin hepsi MiMesh), linkrods
7.29 / 6.13. Açık: screw ve t20'de hücre 1.6-2.8 kat (BL yok, ince yüzey ayrıntısı), tet aşaması Gmsh HXT'den 3-8 kat yavaş
(Delaunay eklemesi ~10 µs/nokta, inceltme ve ODT yeniden kurulumları). Yüzey üçgenleri zaten uygun (geniş açılı ≤ %1.2).

### Tet aşamasının hızlandırılması (Faz 3d, 2026-12-09)
Kişi: "Meshleme süresinin uzun olması kabul edilemez". Değişiklikler (`mm_tetmesh.hpp`, `mm_tet.hpp`, `mm_predicates.hpp`,
`mm_tri2d.hpp`):
- **Izgara doldurma** (`fill=1`, `latticeScale` 2.2, `latticeGap` 0.9): iç noktalar tek seferde, boyuta göre bölünen
  sekizli ağaç hücrelerinden (hücre başına bir sarsılmış nokta, sınır noktalarına `latticeGap`·h'den yakın olanlar
  atılır); kurtarılmış ağa `addSteiner` ile eklenir (yeni Delaunay ve kurtarma yok), ardından 2 inceltme turu.
- **Yerinde ODT** (`odtInPlace`, varsayılan 4 tur): nokta yıldızı pozitif kaldıkça taşınır, sonra yerel Lawson 2-3/3-2
  Delaunay takasları; her turda yeniden kurulum yok.
- **Çevrel küre önbelleği** (`Delaunay3::inSphere`): iyi koşullu pozitif tetin merkezi/yarıçapı saklanır; nokta 1e-6
  bağıl payla açıkça içte/dışta değilse kesin predikat. Sonuç birebir aynı, ~%15 daha az işlem.
- Kesin predikatlarda hızlı yol: farklar kesinse determinant farklardan (≈4x ucuz).
- Delaunay3: damga tabanlı boşluk/yıldız işaretleri, açık adresli kenar eşleme, korunmuş öğeler için tepe ön süzgeci,
  kurtarma taramaları yalnız sınır tepelerinde.
- **Yüzey metriği** (`Options::sizeMean`): köşe metriklerinin ortalaması biçim (birim determinant) ve uzunluk
  (det^-1/4) ayrı ortalanır; eski M = F/h² ortalaması en küçük h'ye kayıyor, dar şerit yüzleri aşırı inceltiyordu
  (screw, t20 hücre patlaması). Eskisi: `MIMESH_METRIK_ORT=1`.
- Yeni ortam değişkenleri: `MIMESH_TET_IZGARA`, `_IZGARA_OLCEK`, `_IZGARA_BOSLUK`, `_IZGARA_INCE`, `_IZGARA_EKLE`,
  `_ODT_YERINDE`, `_ODT_IC`; `MIMESH_YUZ_DUMP=<etiket>`; polyMesher `PM_YUZ_BOYUT_DEBUG`.

Ölçüm (polyMesher, MIMESH_TET=1, PM_THREADS=2, 2-3 tekrarın en küçüğü; tet aşaması s / toplam s / hücre / non-ortho ort.):

| vaka | Gmsh | MiMesh önce (4639a0f) | MiMesh sonra |
|---|---|---|---|
| boru | 0.09 / 0.55 / 7378 / 6.01 | 0.39 / 0.79 / 7404 / 5.11 | 0.14 / 0.45 / 6728 / 5.09 |
| kutu_silindir | 0.44 / 2.54 / 35033 / 6.14 | 2.70 / 4.35 / 35636 / 4.96 | 0.92 / 2.32 / 33537 / 4.91 |
| cad_dikis | 0.27 / 1.82 / 22781 / 9.19 | 1.12 / 2.36 / 23460 / 8.26 | 0.44 / 1.47 / 22512 / 8.51 |
| l_kanal | 0.05 / 0.55 / 6934 / 11.51 | 0.25 / 0.61 / 6784 / 10.85 | 0.09 / 0.41 / 6633 / 11.04 |
| basamak | 0.05 / 0.49 / 5223 / 12.11 | 0.15 / 0.48 / 5114 / 11.95 | 0.08 / 0.38 / 5015 / 12.02 |
| ince_plaka | 0.04 / 0.40 / 4757 / 13.05 | 0.21 / 0.60 / 4676 / 12.79 | 0.05 / 0.34 / 4521 / 12.59 |
| keskin_kama | 0.04 / 0.84 / 2434 / 10.40 | 0.08 / 1.07 / 2380 / 10.06 | 0.03 / 0.92 / 2379 / 9.88 |
| screw | 0.05 / 0.56 / 1978 / 7.94 | 0.76 / 1.35 / 5605 / 5.80 | 0.12 / 0.44 / 2574 / 6.86 |
| t20 | 0.09 / 1.75 / 4403 / 8.30 | 1.27 / 2.13 / 7021 / 5.87 | 0.20 / 0.74 / 3981 / 5.74 |
| linkrods | 0.83 / 10.35 / 27400 / 7.29 | 3.79 / 7.46 / 22552 / 6.13 | 1.22 / 4.23 / 18930 / 6.09 |
| as1 | 0.33 / 9.53 / 19960 / 8.69 | 2.17 / 4.74 / 22878 / 6.95 | 0.97 / 3.49 / 20056 / 7.57 |
| toplam | 2.28 / 29.4 | 12.9 / 25.9 | 4.26 / 15.2 |

Toplam süre 11 vakanın 10'unda Gmsh'ten kısa (keskin_kama ölçüm gürültüsü içinde); non-ortho hepsinde Gmsh'ten düşük;
kötü hücre 0; iki kapı (`tests/mimesh_kapi.sh`, varsayılan ve `MIMESH_TET=1`) geçer. Açık: tet aşaması tek başına hâlâ
HXT'nin ~1.9 katı (HXT çok iş parçacıklı; MiMesh tek); screw hücresi Gmsh'in 1.3 katı (dar yüzlerin küçük daire uçları).

### Paralel MiMesh ve büyük modeller: CRM_R6 (Faz 3e, 2026-12-09)

**Paralel çalışma** (`mimesh/mm_parallel.hpp`):

- `par::run` görevleri maliyete göre sıralar ve LPT ile rank'lere dağıtır.
- Rank içinde OpenMP dinamik zamanlama kullanılır; sonuçlar `MPI_Allgatherv` ile paylaşılır ve görev sırasıyla saklanır.
- Bu yüzden çıktı iş parçacığı ve rank sayısından bağımsızdır.
- 2B yüzler ve 3B hacimler bu yolla dağıtılır.
- MPI derlemesi: `PM_MPI=1 mimesh/derle_polymesher_occt.sh`, çalıştırma: `mpirun -np N`.

**CRM_R6'da Gmsh'e düşme nedenleri ve çözümleri:**

- **Yüzey:**
  - 12/22 yüzlerinde uv halkasında 0.26 mm 3B boşluk vardı; yerel boyutun 0.2 katından küçük boşluk artık kabul ediliyor.
  - Kutup (dejenere eğri) yüzlerinde sıfır uzunluklu segmentler boyutu yaklaşık 1e-12 yapıyordu; bu düzeltildi.
- **Hacim sınır kurtarma:** Mevcut adaylardan sonra:
  - takılı kenar etrafında halka Steiner noktaları denenir;
  - Delaunay boşluğu korunan bir kenarı yutacaksa yalnız içeren tet bölünür (`splitSteiner`, 1-4);
  - başarısız bir strateji, üçgenleştirmenin kopyası üzerinde denendiği için geri alınır. Yüzeyin iki yanına bırakılan noktalar yüzey üçgenlerini kesen kenarlar üretiyordu.
  - CRM girdisinde (880k nokta) sonuç 0 takılı kenar ve 0 takılı üçgen.

**Büyük ağ tuzakları:**

- Izgara doldurma, merkezdeki boyuta göre n³ hücreye bölüyordu. Artık n>4 olduğunda octree ile bölünüyor ve çok çekirdekli çalışıyor; sonuç deterministik.
- Yakınlık sorguları uzak alan yarıçapıyla ince ızgarada milyonlarca boş hücre arıyordu. Bu üç yerde vardı: ızgara aralığı, inceltme, `pm_captrans` Grid/TriGrid. Çözüm `MultiGrid` ve dolu blok tablosu; sonuçlar aynı.
- İnceltmede aday tetin yuvası yeniden kullanılınca yürüyüş ağın öbür ucundan başlıyordu. Yürüyüş artık bir köşe tetinden başlıyor ve 200 adımla sınırlı. Uzak çevrel merkezli (yassı) adaylar atlanıyor.
- CAPTRANS tohum geri alımı, yalnız Gmsh'te olan gömülü eğriyi siliyordu. Bu OCCT modelini devre dışı bırakıyor ve CAD sorgularını Gmsh'e düşürüyordu; artık bu tür varlıklar OCCT tarafında atlanıyor.

**CRM_R6 süreleri** (BOI 400 mm, 4 çekirdek): yüzey 37 s (MiMesh payı 3 s), BL 5 s. Bir çekirdek tet örgüsü yaklaşık 14 dk sürüyor ve 30.7M tet, 4.7M iç nokta üretiyor:

| Adım | Süre |
|---|---|
| Doldurma | 45 s |
| Ekleme | 50 s |
| İnceltme | 4 dk |
| ODT | 7 dk |

Kişinin cfg'si BOI'de 100 mm istiyor. Bu yaklaşık 70M hücre demek ve 16 GB bellekte yapılamaz.

## Faz 4: Gmsh'siz çekirdek (2026-12-10)

Kişinin isteği: "tek bir yerden seçim yapılsın, açılan kutu seçici, mimesh seçildiğinde gmsh hiçbir yerde kullanılmasın";
"default mimesh seçili gelsin".

- `mesher mimesh` artık Gmsh'siz çekirdektir (`mimesh/mm_pure.hpp`, yalnız `PM_OCCT` derlemesinde; OCCT'siz derlemede açık
  hatayla durur). Dört arayüzün hepsi MiMesh:
  - Session: seçenek tablosu (Gmsh adları ve belgelenmiş varsayılanları), modeller, günlük. `surfaceSave` / `surfaceLoad`
    için `.msh` yazma / okuma MiMesh deposunun kendi ikili kaydıdır (`Store::dump` / `load`), CAD görünümü için `.stl`
    yazma OCCT üçgenlemesidir (BRepMesh, bütün yüzler tek seferde: ortak kenarlar aynı noktalar).
  - Geom: OCCT (`mm_geom.hpp`) + depoya `addDiscreteEntity` ile eklenen varlıklar (CAPTRANS tohum eğrileri / noktaları).
    `addPoint` + `fragment` (periyodik eşlerin eksik köşeleri) OCCT genel birleştirmesiyle (`BRepAlgoAPI_BuilderAlgo`):
    görüntüsü tek olan varlık numarasını korur.
  - Store: `mm_store.hpp`, model başına.
  - Mesher: `HybridMesher` sıkı kipte: eğri, yüz, periyodik kopya ve tet MiMesh'te; arka uç yok. MiMesh'in ağlayamadığı
    varlık `MiMesh: ... ağ üretilemedi (...); mesher mimesh Gmsh'e düşmez` hatasıyla durur.
- polyMesher Gmsh'i çekirdek seçildikten sonra başlatır (`kernelStart`): `mesher mimesh` koşusunda `gmsh::initialize` hiç
  çağrılmaz, kaçak bir Gmsh çağrısı hemen "Gmsh has not been initialized" hatası verir. Günlük:
  `[MESHER] cekirdek: mimesh (Gmsh kullanilmiyor)`. `--tessellate` / `--list` ortam değişkeni `PM_MESHER=mimesh` ile
  aynı çekirdeği kullanır (GUI seçiciye göre ayarlar).
- Eski karma yol yalnız geliştirme içindir: `MIMESH_HIBRIT=1` (OCCT sorguları + Gmsh deposu; `MIMESH_DEPO_DENETIM=1` depo
  denetimi, `MIMESH_TET` vb.). `mimeshTet` cfg anahtarı yalnız bu kipte etkilidir; Gmsh'siz çekirdekte tet her zaman MiMesh.
- GUI: "Ağ üretici" tek açılır seçici, varsayılan MiMesh; ayrı "tet de MiMesh" kutusu kalktı. Gmsh'e özgü "Tet algoritması"
  ve "Tet iş parçacığı" MiMesh seçiliyken kapalı ve cfg'ye yazılmaz.
- Tet sınır kurtarma, son çare: kenar boyunca, en yakın başka girdi noktasından daha yakın bir sıra Steiner noktası, içe dönük
  yönün çevresinde 15°'lik yelpazede (dışa dönük dahil), anlık kopya üzerinde denenir. enjektor_akis (0.02 mm'lik basamak,
  kenara 0.044 L uzaklıkta tepe noktalı yassı üçgen) ve swc_rr (aynı düzlemdeki iki yüzün ortak kenarı) artık MiMesh'te.

Sonuç (21 vaka, 2 iş parçacığı): hepsi geçerli ağ, Gmsh hiç başlatılmadan; hücre sayıları karma yolla (OCCT sorguları + Gmsh
deposu) aynı (screw +2: Gmsh / OCCT sorgu farkı). surfaceSave → surfaceLoad aynı dosyaları yazar.

## 35 katmanlı uçakta takılma (2026-12-23)

Vaka: yarım uçak, 548 bin yüzey üçgeni (duvarda yaklaşık 1 mm), uzak alan yüzünde 150 mm, 35 katman. Tet aşaması çıktı vermeden
kalıyordu. Sonsuz döngü değil, iki yavaş arama:

- Izgara doldurma: "yakında sınır noktası var mı" sorgusunun yarıçapı bütün sınırın en büyük boyutuyla (150 mm) bulunuyordu;
  duvar yakınındaki her aday yaklaşık 70 mm içindeki bütün duvar noktalarını okuyordu. `SizedPointSearch`: noktalar boyut
  sınıflarına (2 kat) ayrılır, yarıçap sınıfın en büyük boyutundan gelir. Cevap aynı, ağ aynı.
- Sınır kurtarmanın son taraması: kenar başına `hasEdge` / `hasFace` (uzak alan noktasının yıldızı çok büyük) ve artık teti
  olmayan kurtarma noktaları için `star()` (her biri bütün tetleri okur). Yerine tetler üzerinde tek geçiş (`rescan`, `liveFrom`).

### Aynı ağda sınır dışı katman hücreleri

İlk tamamlanan ağ geçersizdi: 169 sınır dışı katman hücresi (hepsi burnun ilk 13 mm'sinde, simetri düzleminde) ve kapanmayan iki
hücre. İki ayrı neden, ikisi de çekirdekten bağımsız (polyMesher tarafı):

- Katman ile komşu sınırın birleşim kenarı (`blEntityPoint`): duvardaki kenar ortası CAD eğrisine taşınıyor, üstündeki katman
  noktaları taşınmıyordu. Kenarın sehmi (burunda 0,010 mm) h1'den (0,005 mm) büyük olunca ilk katmanlar duvarın arkasında
  kalıyordu. Artık her düzey aynı kaymayı alır. Test: `tests/test_ince_h1_birlesim.py` (110 → 0 hücre).
- Keskin kenarda bölünen hücrenin ortak yüzü (`buildDual`): yönü, yüzün alan vektörü ile iki tet kümesinin ortalama noktalarından
  tahmin ediliyordu; parçalar yan yana durunca tahmin ters çıkıyordu. Yön artık tetin pozitif sırasından gelir; harman katsayısı
  değişince (`redualPoints`) dönmez.

### Katlanan duvar yüzleri (CRM, 2026-12-23)

Vaka: NASA CRM, 35 katman, h1 0,025 mm, kapak kalınlığı duvar üçgenlerinden büyük. Duvarda 901 çokgen katlanmış (iç açı 320
dereceye kadar) ve bunların %73'ünün ilk katman hücresi sınır dışıydı. Neden: `featureEdges union` özellik kenarını duvardan
**ve** kaldırılmış kapaktan alıyordu. Kapak, sütun yükseklikleri ve yönleri farklı olduğu için düzgün CAD yüzünün üstünde de
kırışır; bu kenarlar yüzey üçgenlerini zikzak izler ve düğümün duvar çokgenini 50 / 310 derece gibi iki parçaya böler. Artık
CAD yüzünün içinde kalan ve duvarda keskin olmayan kenar, kapakta kırışsa da özellik değildir. CAD eğrisi ve yama sınırı
üstündeki kenarların kuralı değişmedi. Eski davranış: `capCreases on`. Test: `tests/test_kapak_kirisigi.py`.

### Kalan sınır dışı katman hücreleri (CRM, 2026-12-24)

Yukarıdaki düzeltmeden sonra CRM'de (h1 0,025 mm, yüzey hücresi 30-600 mm) 5.548 hücre kalıyordu. İki ayrı neden; ikisi de
hücrenin çok yassı olmasından (kalınlık / en ≈ 1/1000) gelir ve yalnız nokta oynatarak onarılamaz:

- **Bombeli duvar çokgeni** (`layerWarpSplit on`, varsayılan). Eğri duvarda dual çokgeni düzlemsel değildir. Sütun yönleri
  çokgen üzerinde döndüğü için kalınlık değişir ve hacim merkezi yaklaşık bombe × θ²/2 kadar normal yönünde kayar; bu h1/2'yi
  geçince merkez hücrenin dışındadır (negatif yüz piramidi). Bombesi 1 mm'den az 160.723 duvar yüzünde geçersiz ilk katman hücresi
  yok, 10 mm'nin üstünde oran %13. Artık böyle bir sütun birleştirmeden önce çokgeninin köşegeni boyunca, duvardan çekirdeğe
  kadar bütün katmanlarıyla daha düz sütunlara bölünür; nokta eklenmez, komşu sütunlar değişmez (`blSplitWarpedPolygons`).
  Test: `tests/test_bombeli_duvar.py`.
- **Komşu sütunların farklı büyümesi** (yüzey ağı ayarı). Sıkışan sütun (bıçak kenarı) katmanlarını 1,0 oranıyla, komşusu 1,1
  ile dizer. Oran farkı dr, ardışık iki hücrenin merkezini duvar boyunca yaklaşık d dr / 12 kaydırır (d: çokgen boyu); 25
  mm'lik çokgende bu 0,1 mm, katman ise 0,025 mm: aradaki yüzün açısı 88 dereceyi bulur. dr de d ile büyüdüğü için etki
  d²'yle artar; kenarda yüzey hücresini küçültmek (`boi`) yeter: 27 derecelik kamada 25 mm → 12 mm, 70 dereceyi aşan yüz
  103 → 0. Denenip bırakılan: komşu sütunların oran farkını t / d ile sınırlamak. Yerel tutulmazsa kaba yüzeyde bütün
  tabakayı inceltir (CRM: 182.701 sütunun 121.367'si), halkadan halkaya gevşetilince CRM'de hatalı hücreyi 3.271'den
  8.771'e çıkardı. `layerWarpSplit` bu tür yüzleri de açı ölçütüyle böler, ama küçük yüzeyin yerini tutmaz.

Sonuç (tam CRM, 35 katman, 251.724 sütunun hepsinde): sınır dışı hücre 5.548 → 505, geçersiz yüz 2.428 → 0. Bunun için
pilonun bıçak kenarı ve ön ucu, gövde kuyruğu 12 mm, kanat kökünün önü 10 mm yüzey hücresiyle örüldü. Kalanların çoğu gövde
kuyruğunun iki sivri ucundadır: kama açısı orada 17 derecenin altına iner ve sırtın iki yanındaki hücrelerin merkezlerini
birleştiren doğru ortak yüzün uzağından geçer (çarpıklık). Yüzey hücresi 6-60 mm arasında denendi, hiçbiri sıfırlamadı.

**Açı tavanı** (`maxNonOrthoCap 80`, varsayılan 0: kapalı). Kuyruk uçlarında açı ve çarpıklık sınırı birlikte tutmaz. Son yerel
onarımın açı cezası 90 dereceye doğru doyduğundan arama çarpıklığı açıya çeviriyordu: 505 hücreli ağda en büyük açı onarımdan
önce 81,5, sonra 90,0 dereceydi. Tavan verilince üstündeki yüzler 1000 kat ağır cezalanır ve onarımın kabulünde sınır dışı
hücre sayısından önce gelir. Aynı onarım bölgesinde (12 mm kuyruk) tavanı aşan yüz 120 → 0, ama en büyük çarpıklık 11,5 → 16,7:
tavan tek başına çarpıklığı artırabilir. Kuyruk kesitinde yüzey boyutu tavanla yeniden tarandı; 21-22 mm belirgin biçimde en
iyisi (70 dereceyi aşan 5-7 yüz, çarpıklık 6,2-6,4; 12 mm'de 170 ve 16,3). Tam CRM, kuyrukta 22 mm ve tavan 80: 248.514 sütunun
hepsinde 35 katman, en büyük açı 79,5 derece, 70 dereceyi aşan yüz 261 → 65, çarpıklık 12,1 → 6,2 (183 → 50 yüz), sınır dışı
hücre 505 → 185. Bedeli: kuyruk ucunda son katman / çekirdek hacim oranı 1.300-1.900'e çıktı (oranı 20'yi aşan yüz bütün ağda
4.071 → 4.138). Test: `tests/test_aci_tavani.py`.

## Sonraki fazlar

1. Faz 2b: kutuplu yüzler, MiMesh yüzey ağının paralel çalışması.
2. Faz 3-4: `Mesher::generate(3)` için özgün tet çekirdeği (`mm_tet_input.hpp` arayüzüyle) ve iyileştirme.
3. Faz 5: Gmsh'siz kurulum (Gmsh kitaplığı olmadan derleme); Gmsh seçeneği şimdilik duruyor (kişinin kararı 2026-12-09).
