# Aşama A: mimari harita ve baseline

Kaynak: `main` 6ad67b5b (PR 80, 82, 83 dahil). Satır numaraları bu sürümün `polyMesher.cpp` dosyasınadır.

## Akış

| Aşama | Ne yapar | Nerede | Paralel mi |
|---|---|---|---|
| SURFACE, REGIONS | CAD yüzey üçgenlemesi, kapalı kabuk, bölge | `mimesh/`, `pm_surf.hpp` | kısmen |
| BL | Duvar üçgenlerinden prizma sütunları (tetrahedronlardan önce) | `pm_bl.hpp` | evet |
| TET, TETREFINE | Sınır korumalı Delaunay, iyileştirme | `mimesh/`, isteğe bağlı Gmsh 5 | kısmen, ekleme seri |
| POLY | Tet → poly dual: hücre = tet köşesi, köşe = tetin dual noktası | `buildDualOnce` 2906, `tetDualPoint` 2694 | evet |
| POLY onarımı | Kötü hücre çevresinde dual nokta hacim merkezine çekilir (α 1 → 0,5 → 0) | 14620–14720 | evet |
| POLY temizliği | Şerit yüz, kısa kenar, küçük yüz birleştirme | `collapseTinyBadFaces` 6411, `dualCleanupStage` | seri |
| BLJOIN | Prizma sütunları çekirdeğe bağlanır | `pm_blhost.hpp` | evet |
| POLYQUALITY, PLANAR | Nokta taşıma, yüz düzlemselliği | `optimizeQuality` 6276, `QualityTracker` 4565 | evet, artımlı |
| AUTOREPAIR | Yerel onarım, çökmüş hücre birleştirme | `pm_localrepair.hpp`, `pm_cellmerge.hpp` | evet |
| QUALITY core | İçbükey hücre, determinant, tet ayrışımı | 16371, `quality/engine.cpp`, `review15..20` | **çoğunlukla seri** |
| QUALITY finish | Kalan içbükey hücre ve katman bitişi | 16433, `quality/native.cpp` | **çoğunlukla seri** |
| CHECK, WRITE | OpenFOAM ölçütleri, yazma | `ofCheckReport` | evet |

## Ortak satır toplama (gather)

Üç yer aynı deseni kullanır: `rowsAscending` (2285), `RowList::fillAscending` (`pm_dual.hpp`), `itemRows` (`pm_itemrows.hpp`).
Desen: atomik sayaç, önek toplamı, atomik yuva alma, satır içi sıralama. Veri yarışı yoktur ve sonuç belirlenimlidir. Bedeli atomik çekişme ve sıralamadır.

## Profil (4 iş parçacığı, gperftools)

- kutu_300k: örneklerin %26'sı `unified::run` içinde, bunun %16'sı `measure`; `meshfinish::commit` %10, denetim %6, MiMesh tetleri %20.
- aerojet (579.774 hücre): TET 20,6 s, POLY 9,1 s, PLANAR 8,9 s, CHECK 3,7 s.
- POLY içindeki seri kalanlar: temizlik kopyası 1,38 s, izleyici kurma 1,45 s, CAD izdüşümü 1,03 s, kısa kenar ve küçük yüz 0,85 s.
- Kalite motoru yalnız periyodik ya da arayüzlü olmayan ağda çalışır (`protected-interface`). Periyodik swirler ağlarındaki içbükey hücrelerin nedeni budur.
- QUALITY finish ya hep ya hiçtir: tek içbükey hücre kalsa bütün düzeltme geri alınır (`unresolved`, `quality/finish.hpp`).

## Baseline ağları

Hepsinde polyMesher "gecerli=evet". checkMesh `-allGeometry -allTopology` (OpenFOAM v1912).

| Vaka | Hücre | polyMesh SHA-1 | checkMesh | Kalan ölçüt |
|---|---:|---|---|---|
| kup (kutu, katmansız) | 2.122 | 7e7e4b2d5f2f2948 | OK | |
| kutu_bl | 33.148 | 32c89baba9e6404d | OK | |
| boru_bl (eğri yüzey) | 6.787 | 6f8e943149e7aa74 | OK | |
| aralik_bl (dar aralık) | 2.213 | 636dfc1423e23082 | OK | |
| plaka_bl (ince plaka) | 4.614 | 6632383c9b2e45a2 | OK | |
| basamak_bl | 5.064 | a429171f8812ac6a | OK | |
| kutu_300k | 173.346 | 00643fd5f83196bd | OK | |
| kama_bl (keskin kama) | 2.139 | ffde1b6a1206d1d9 | **kaldı** | 271 içbükey hücre, 6 tet yüzü, küçük determinant |
| sektor_bl (küçük swirler, periyodik) | 9.166 | 6ae90c80c12071be | **kaldı** | 1.096 içbükey hücre |
| aerojet_kaba (periyodik) | 71.015 | 00a34f272c35637f | **kaldı** | 4.544 içbükey, 158 tet yüzü, 16 determinant, 4 ağırlık, 284 hacim oranı |
| aerojet (periyodik) | 579.774 | 107e8d2af7e7bd9e | **kaldı** | 29.027 içbükey hücre |

Ham veri: `sonuclar/a_kucuk.json`, `a_olcek.json`, `a_aero.json`.

Ortam: 4 çekirdek Xeon 2,3 GHz, 15 GB bellek, g++ 13.3, `-O2 -ffp-contract=off -std=c++17 -fopenmp -DPM_OCCT`, OCCT 7.6.3, Gmsh 5.0.0. Bulut makinesi; süre gürültüsü vardır.
