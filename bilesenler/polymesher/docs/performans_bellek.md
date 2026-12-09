# Performans ve bellek: POLYQUALITY / PLANAR dışındaki aşamalar

Kapsam: bütün koşunun tepe belleği ve SURFACE, boyut alanları, BL, TET / TETREFINE, POLY (`buildDual`), BLJOIN,
CHECK, WRITE aşamalarının süresi. POLYQUALITY (kalite iyileştirici, polish, dual temizlik / yumuşatma) ve PLANAR
aşamalarının içi ayrı bir dalın konusudur; bu dalda `pm_dual*.hpp`, `pm_volratio.hpp`, `pm_planar*.hpp`,
`QualityTracker`, `QualityOptimizer`, `optimizeQuality`, polish ve paylaşılan ağ kabı (`PolyMesh`, `RawFace`,
`Quality`, `faceGeom`) **değiştirilmedi**.

Kural: saf optimizasyon. Yazılan ağ (points, faces, owner, neighbour, boundary, Fluent `.msh`), `bl_kayit.json`,
`kap_arayuz.csv`, `duzlem_parcalar.json` referans ikili `./polyMesher_ref` ile bayt bayt aynıdır; logun süre dışındaki
bütün satırları aynıdır; sonuç iş parçacığı sayısından bağımsızdır (seri derleme, OpenMP 1 / 2 / 4).

Bütün sayılar bu depoda ölçülmüştür (2026-11-20 / 21, 2 çekirdek, 7 GB; makine başka bir ölçümle paylaşıldığı için
duvar süreleri gürültülüdür: CPU süresi ve 3 tekrarın en küçüğü verilir; tepe RSS yükten etkilenmez).

## 1. Ölçüm araçları

| Araç | Ne verir |
|---|---|
| `PM_MEM=1` (ya da `PM_DIAG=1`) | Her aşama sonunda `[MEM] stage=<AD> rss=<MB> tepe=<MB>` (Linux: `/proc/self/status` VmRSS / VmHWM). `PM_MEM=2`: aşama içi noktalar (`[MEM] nokta=...`). Anahtar yokken hiçbir şey okunmaz ve yazılmaz: başka çıktı değişmez. Windows / MinGW: `K32GetProcessMemoryInfo` (çalışma kümesi / tepe; bkz. `docs/olcekleme_temel.md`). |
| `tools/perf_bellek.py` | İki ikiliyi ayrı dizinlerde koşturur, dosyaları bayt bayt ve logu (süreler ayıklanarak) karşılaştırır; aşama süreleri, CPU, duvar, tepe RSS, MB / bin hücre tablosu. `--varyantlar`: varsayılan dışı ayarlar. |
| `tools/olcekleme.py` | `run/bench/` ölçekleme vaka setini (kutu 35k / 300k / 1M, swirler) koşturur: süre, tepe RSS, ms/hücre, KB/hücre, aşama payları, doğrusal tahmin. |
| `tools/massif_ozet.py` | `valgrind --tool=massif` çıktısında seçilen anlık görüntüde belleği tutan çağrı zincirleri (Gmsh / OCC ayrı işaretlenir). |
| `run/buyuk.cfg` | `new3ar.cfg`, `minSize 0.17`, `maxSize 2.7`: 467 640 hücre (ürün sahibinin çalıştığı boyut). |

Zaman profili için ayrıca `callgrind` (kutu), geçici sayaç / CPU saati ölçümleri (boyut geri çağrısı) kullanıldı.
`gprof` bu ikilide güvenilir sonuç vermedi (satır içi / yerel simgeler yanlış eşleniyor), kullanılmadı.

## 2. Bellek zaman çizelgesi — önce

### 2.1 Aşama sonu RSS (referans kaynak + yalnız `[MEM]` satırı, 1 iş parçacığı, MB: anlık / o ana kadarki tepe)

| Durum | SURFACE | BL | TET | TETREFINE | POLY | BLJOIN | POLYQUALITY | PLANAR | WRITE |
|---|---|---|---|---|---|---|---|---|---|
| kutu (38 044) | 38 | 46 | 85 | 85 | 148 | 152 | 210 | 210 | 210 |
| new3ar (127 634) | 50 | 82 | 226 | 226 | 356 | 387 | 601 | 601 | 601 |
| buyuk (467 640) | 83 | 187 | 706 | 706 | 1135 / 1348 | 1296 / 1394 | 2064 / 2112 | 2102 / 2160 | 2102 / 2160 |

RSS hiç düşmüyordu: hiçbir şey erken bırakılmıyor, glibc de boşalan sayfaları geri vermiyordu.

### 2.2 Tepe anında yığını kim tutuyor (massif, new3ar, seri derleme)

Tepe: PLANAR aşaması (`planarSplit`), yığın 580.9 MB (527.9 yararlı + 53.1 ayırıcı ek yükü).

| Sahip | MB | Not |
|---|---|---|
| PLANAR'ın kendi çalışma verisi (`planarSplit`: ağ kopyası 46.0, yüz kayıtları 75.8 + 22.9 + 8.4 + 8.4 + 5.4, içindeki `checkQuality` 42.4 + 11.1 + 5.5, `Quality` kopyaları, `planarCount`, tracker) | ≈ 250 | diğer dalın konusu |
| Son ağ `mesh` (yüzler 25.2 + 4.2 + 4.2, noktalar 16.3 + 11.5) | ≈ 61 | gerekli |
| `DualOut d` (dual noktaları, ham yüzler, bölme kayıtları) | 43.5 | POLY'den sonra okunmuyor |
| `base` (çekirdek dual ağı; `mesh = base` kopyası sonra BLJOIN ile eziliyordu) | 33.2 | BLJOIN'den sonra yalnız `base.nCells` |
| Gmsh ağı (yüzey + tetler) | 20.7 | tet çıkarımından sonra sorgulanmıyor |
| BL birleştirme verisi `J` | ≈ 20 | gerekli (CHECK'e kadar) |
| BL sütun kayıtları `B.res.col` | 16.1 | gerekli (son ölçüm) |
| Tet ağı `tm` (+ `triInfo0`, `edgeCurve0` haritaları) | ≈ 11 | POLY / BLJOIN'den sonra okunmuyor |
| eşik altı küçük ayırmalar | ≈ 45 | |

TET aşamasında RSS 226 MB'a çıkıyor (HXT'nin geçici çalışma belleği); yığın ölçümünde kalıcı Gmsh ağı yalnız ≈ 21–23 MB.
`bl_kayit.json` (13 MB) ve `kap_arayuz.csv` `fprintf` ile akıtılarak yazılıyor: bellekte kurulmuyor, kazanç yok.
Yazıcılar (`FastOut`) zaten 1 MB tamponla akıtıyor.

## 3. Yapılan değişiklikler ve neden tam (bit-özdeş)

### Bellek

1. **Gmsh ağı tet çıkarımından hemen sonra bırakılır** (`gmsh::model::mesh::clear()`, TETREFINE içinde). Sonraki
   bütün Gmsh çağrıları yalnız CAD'e gider (`closestPoint`, `occ::getMass`); ağ bir daha sorgulanmaz. Boyut geri
   çağrıları Gmsh çağırmaz. Tam: veri okunmadığı için sonuç değişemez.
2. **POLY sonunda dual kurulum verisi bırakılır**: `d` (`DualOut`), `alpha`, `wallFeature`, `blSplitEdges`; legacy
   katman yöntemi dışında `tm` de. BL yoksa `triInfo0` / `edgeCurve0` ve Gmsh modeli (`gmsh::clear()`) de: dual'den
   sonra CAD izdüşümü yok.
3. **`mesh = base` kopyası kaldırıldı**: BL-first akışta `mesh` doğrudan `blJoin` sonucudur ve `base`, `tm`,
   `triInfo0`, `edgeCurve0`, Gmsh modeli `blJoin`'den (son CAD izdüşümü) hemen sonra bırakılır; katmansız akışta
   `base` taşınır; yalnız legacy yöntem kopyayı tutar ve kendi bloğunun sonunda bırakır. Sonradan gereken tek bilgi
   `nBaseCells` olarak saklanır.
4. **`malloc_trim(0)`** büyük bırakmalardan sonra (yalnız glibc, `#ifdef __GLIBC__`; başka sistemde boş işlev).
   Sonuçla ilgisi yok; HXT'nin parça parça boşalttığı sayfaları sisteme geri verir (new3ar: 509 → 484 MB).
5. Tet uyum denetimlerinde (`capSeedCheck`, "core tets: boundary conformity") yüz sayımı için `unordered_map<Tri,int>`
   yerine sıralı 64-bit anahtar dizisi (`TetFaceCount`), Gmsh etiket → indis için yoğun tablo (`TagIndex`). Yalnız
   tamsayı sayımlar ve üyelik sorguları okunur (sıradan bağımsız): aynı sayılar. Tet yüzü başına 8 bayt (harita
   düğümü + kova yerine).
6. **POLY / BLJOIN (v33): çekirdek dualin tek kopyası.** `buildDual` ağı doğrudan son (sahip, komşu) sırasında kurar
   (sayım → önek toplamı → doldurma); parça listeleri + `appendRawFaces` hedefi, `assemble`'ın çift listesi ve
   birleştirme tamponu ve `DualOut::faces` ile `base`'in yan yana yaşaması kalktı: `d.pts` ve yüzler `base`'e taşınır,
   onarım noktaları ve bölme yüzlerini yerinde günceller. `tetCell` (tetlerin tam kopyası, 16 B/tet) yerine yalnız
   bölünmüş tet köşeleri; nokta dizisi tam boyutlu (2·nT rezerv + `shrink_to_fit` kopyası yok); `[DUAL]` sayımı tet
   başına saklanan dal baytını okur. `collapseTinyBadFaces` ham liste + `assemble` kurmaz. BLJOIN çekirdek iç
   yüzlerini 2x rezervli ham listeye kopyalayıp yeniden sıralamaz; yalnız yeni katman yüzleri sıralanır ve birleştirilir.
   Ölçüm (2 çekirdekli paylaşılan makine, `PM_MEM=1`, POLY sonu VmHWM): kutu_300k (1,27 M tet) 628–632 → 527–533 MB
   (1 iş parçacığı, ≈ 79 B/tet), 665 → 551 MB (2 iş parçacığı, ≈ 89 B/tet); swirler_255k (0,83 M tet) 484–501 → 403–408
   MB (≈ 105 B/tet), 498–500 → 420–432 MB (≈ 86 B/tet). Koşunun tepesi PLANAR/POLYQUALITY'de olduğundan değişmez;
   swirler 2 iş parçacığında POLYQUALITY RSS'i glibc'nin dinamik mmap eşiği yüzünden koşudan koşuya ±40 MB oynar
   (`MALLOC_MMAP_THRESHOLD_=131072` ile sabitlenince yeni ikilinin tepesi 614, referansın 626 MB). Çıktılar bayt bayt aynı.

### Süre

6. **`GradedSize`** (zarf boyut alanı `min_i (h_i + eğim |x − p_i|)`, yüzey ve tet üreticisinin boyut geri çağrısı):
   ön-sıra dizilmiş, 8'li yapraklı kd-ağacı + bir önceki sorgunun en küçükleyeni ilk üst sınır olarak. Tam: sonuç,
   düz döngüyle **aynı** kayan nokta değerlerinin en küçüğüdür; en küçük, ziyaret sırasına bağlı değildir; bir alt
   ağaç yalnız alt sınırı `hmin + eğim · kutu_uzaklığı ≥ en_iyi` ise atlanır ve bu sınırın her işlemi (çıkarma, kare,
   aynı x-y-z sırasıyla toplam, karekök, eğim ≥ 0 ile çarpım, `hmin ≤ h_i` ile toplam) kayan noktada monotondur, yani
   sınır kutudaki hiçbir kaynağın değerinden büyük olamaz. İpucu en küçüğün adaylarından biridir; çıktıya ulaşmaz
   (atomik, Gmsh iş parçacıkları için).
7. **Kap boyut katsayısı** (`capSizeScale`): iki ayrı alan (`capDist`, `capDistH`) yerine tek alan; önce en yakın
   tohumlu kap düğümü (`nearest`: eski `capDist` değeri, `0 + 1·|x − p|`), sonra gerekirse tam en küçük. Uzak alan
   kısayolu: `dh ≤ v` (en yakın düğümün değeri) olduğundan `h_kap = dh − d ≤ u = v − d`; `capSizeFactor`,
   `h_kap ≤ 0` ya da `d / h_kap ≥ reach1` (ve `> reach0`) iken tam 1 döndürür; `0 < h_kap ≤ u`, `d ≥ 0` için
   `d / h_kap ≥ d / u`. Dolayısıyla `d / u ≥ reach1` iken katsayı tam 1.0'dır ve ikinci arama yapılmaz. (Ölçüm:
   kısayol bu durumlarda sorguların yalnız ≈ %2'sinde devreye giriyor; kazanç tek alan ve ipucundan geliyor.)
8. **`reportRealisedGrowth`**: kenar anahtarları `parallelSort` (yalın tamsayılar), düğüm başına en yakın sınır
   düğümü + hedef boyut paralel, düğüm başına yuvaya; satırlar ve bütün toplamlar seri, düğüm sırasında.
9. **`orthogonalQuality`** (`pm_blhost.hpp`; CHECK'te 1, polish içinde çok kez çağrılır): yüz merkezi / alan vektörü
   ve yüz başına üç kosinüs paralel, yüz başına yuvaya; hücrelere her birikim (toplam, min) seri ve yüz sırasında.
   Sıralama `std::sort` olarak bırakıldı (eşit değerlerde ±0 sırası değişmesin diye). İmza ve sonuç yapısı aynı.

Boyut geri çağrısı ölçümü (new3ar, tet üretimi, 509 436 çağrı, hepsi farklı nokta): geri çağrıda geçen duvar süresi
1.72 s → 0.98 s (ilk iki adım); sayaçla: sorgu başına ≈ 45–70 sınır + ≈ 30 kaynak değerlendirmesi kalıyor.

## 4. Bellek zaman çizelgesi — sonra

Aşama sonu RSS, 1 iş parçacığı, MB (anlık / o ana kadarki tepe):

| Durum | SURFACE | BL | TET | TETREFINE | POLY | BLJOIN | POLYQUALITY | PLANAR | WRITE |
|---|---|---|---|---|---|---|---|---|---|
| kutu | 38 | 46 | 85 | 56 / 85 | 139 | 72 / 139 | 161 | 161 | 161 |
| new3ar | 50 | 81 | 224 | 100 / 224 | 324 | 158 / 323 | 472 | 472 | 472 |
| buyuk | 83 | 185 | 394 / 675 | 278 / 675 | 1020 / 1215 | 485 / 1215 | 1578 / 1592 | 1548 / 1607 | 1548 / 1607 |

massif (new3ar, seri): tepe yığın 580.9 → 434.9 MB (398.9 + 36.0). Tepe anında kalanlar: PLANAR'ın kendi verisi
≈ 250 MB, son ağ ≈ 61 MB, `J` ≈ 20 MB, BL sütunları 16 MB, kap verisi 2.8 MB, eşik altı ≈ 30 MB. `d`, `base`, `tm`,
Gmsh ağı artık yok (Gmsh / OCC payı 0.0 MB). Yani kalan tepe diğer dalın aşamalarının geçici verisi + ağın kendisidir.

## 5. Önce / sonra tabloları

3 tekrar; süreler en küçük (aşamalar) ya da en küçük – en büyük. "önce" = `polyMesher_ref`.

| durum | iş parçacığı | duvar s | CPU s | tepe RSS MB | MB / bin hücre | SURFACE | BL | TET | TETREFINE | POLY | BLJOIN | POLYQUALITY | PLANAR | CHECK | WRITE |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| kutu önce | 1 | 5.0 – 8.7 | 4.9 – 5.6 | 213 | 5.59 | 0.28 | 0.08 | 0.54 | 0.17 | 0.57 | 0.06 | 1.32 | 1.38 | 0.44 | 0.12 |
| kutu önce | 2 | 6.9 – 7.3 | 6.9 – 7.2 | 222 | 5.84 | 0.38 | 0.10 | 0.70 | 0.20 | 0.74 | 0.07 | 1.75 | 2.18 | 0.41 | 0.13 |
| kutu önce | 4 | 5.8 – 6.1 | 5.7 – 6.0 | 231 | 6.06 | 0.41 | 0.11 | 0.73 | 0.22 | 0.81 | 0.07 | 1.41 | 1.43 | 0.34 | 0.10 |
| kutu sonra | 1 | 7.3 – 8.2 | 5.3 – 5.4 | 163 | 4.29 | 0.55 | 0.16 | 0.80 | 0.19 | 1.01 | 0.13 | 2.12 | 1.37 | 0.39 | 0.10 |
| kutu sonra | 2 | 6.4 – 8.9 | 6.3 – 6.6 | 169 | 4.45 | 0.40 | 0.10 | 0.46 | 0.14 | 0.76 | 0.09 | 1.82 | 2.06 | 0.35 | 0.10 |
| kutu sonra | 4 | 5.1 – 6.0 | 5.0 – 5.3 | 177 | 4.65 | 0.36 | 0.10 | 0.45 | 0.12 | 0.58 | 0.07 | 1.39 | 1.42 | 0.32 | 0.10 |
| new3ar önce | 1 | 32.7 – 33.2 | 31.6 – 32.2 | 603 | 4.73 | 2.40 | 0.69 | 3.13 | 0.68 | 3.33 | 0.33 | 12.54 | 6.82 | 1.25 | 0.52 |
| new3ar önce | 2 | 34.9 – 38.8 | 34.6 – 38.2 | 630 | 4.93 | 1.95 | 0.53 | 2.89 | 0.86 | 3.48 | 0.33 | 13.53 | 8.52 | 1.34 | 0.40 |
| new3ar önce | 4 | 35.9 – 37.2 | 35.4 – 36.7 | 656 | 5.14 | 2.50 | 0.69 | 3.58 | 0.82 | 3.56 | 0.32 | 13.92 | 7.12 | 1.39 | 0.43 |
| new3ar sonra | 1 | 30.9 – 32.3 | 30.2 – 31.8 | 474 | 3.71 | 2.03 | 0.51 | 2.02 | 0.51 | 3.10 | 0.38 | 12.53 | 7.00 | 1.48 | 0.46 |
| new3ar sonra | 2 | 37.1 – 38.1 | 35.6 – 36.9 | 495 | 3.88 | 2.10 | 0.71 | 2.32 | 0.53 | 3.74 | 0.40 | 14.14 | 8.20 | 1.45 | 0.55 |
| new3ar sonra | 4 | 26.5 – 32.6 | 32.5 – 32.8 | 514 | 4.02 | 2.13 | 0.61 | 2.30 | 0.36 | 2.88 | 0.38 | 9.36 | 5.91 | 1.32 | 0.44 |
| buyuk önce | 1 | 149.1 – 219.2 | 146.7 – 152.7 | 2173 | 4.65 | 6.55 | 2.29 | 36.68 | 4.92 | 15.78 | 1.44 | 39.93 | 30.36 | 5.95 | 2.14 |
| buyuk sonra | 1 | 134.4 – 155.0 | 126.5 – 132.7 | 1607 | 3.44 | 6.83 | 2.00 | 22.00 | 2.35 | 16.32 | 1.55 | 37.61 | 30.97 | 5.55 | 1.59 |
| buyuk sonra | 2 | 127.7 – 131.0 | 126.3 – 130.5 | 1732 | 3.70 | 6.37 | 2.15 | 20.85 | 2.47 | 16.17 | 1.52 | 36.79 | 30.23 | 5.75 | 1.95 |
| buyuk sonra | 4 | 136.1 – 190.0 | 134.4 – 139.9 | 1802 | 3.85 | 6.41 | 2.14 | 21.59 | 2.82 | 16.95 | 1.78 | 40.77 | 30.96 | 6.32 | 2.14 |

`buyuk` için "önce" 2 iş parçacığında tek ölçüm: 2236 MB, 134.7 s duvar, 134.9 s CPU (4 iş parçacığında ölçülmedi).

Okuma:

- **Tepe bellek**: new3ar 603 → 474 MB (−%21; 4.73 → 3.71 MB / bin hücre); buyuk 2173 → 1607 MB (−%26; 4.65 → 3.44);
  kutu 213 → 163 MB (−%23). Bellek hücre sayısıyla doğrusal ölçekleniyor (3.4–3.7 MB / bin hücre, 1 iş parçacığı).
  İş parçacığı sayısı tepeyi artırıyor (new3ar 474 / 495 / 514): POLYQUALITY / PLANAR'ın iş parçacığı başına
  çalışma alanları.
- **Süre**: kazanç TET ve TETREFINE'da. buyuk: TET 36.7 → 22.0 s, TETREFINE 4.9 → 2.4 s, toplam CPU 146.7 → 126.5 s
  (−%14). new3ar: TET 3.13 → 2.02 s, TETREFINE 0.68 → 0.51 s, toplam CPU 31.6 → 30.2 s (−%4). Diğer aşamalardaki
  farklar ölçüm gürültüsü içinde (paylaşılan makine); bu dalda SURFACE, BL, POLY, BLJOIN, WRITE için ölçülebilir bir
  kazanç **iddia edilmiyor**.
- buyuk'ta TET'in pahalı olmasının nedeni: kap tohumu aday denetimi kötü tet bulup çekirdeği ikinci kez ördürüyor
  (2 × `generate(3)`, ≈ 4.9 milyon geri çağrı).

## 6. Bayt-özdeşlik ve determinizm

`tools/perf_bellek.py` ile, hepsi referansla bayt-özdeş (dosyalar + logun süre dışı satırları + çıkış kodu):

| Küme | Derleme / iş parçacığı |
|---|---|
| kutu, new3ar, new4, sec, buyuk | OpenMP 1, 2, 4 ve seri derleme |
| periodic/a30, b_twist, g_boibody (`boiBody`), g_boibox (`boi`) | OpenMP 1, 2, 4 (a30 ayrıca seri) |
| kutu + `layerMethod legacy`, katmansız, `capSeed off`, `capSeedLayers 2`, `sizeSources cap` + `capStart on`, `sizeGrowth graph`, `faceSizing local` + `surfaceGrowth 1.2`, `featureEdges wall` + `surfaceImprove on`, `boi`, `maxCellSize 1.2`, `renumber off`, `tetAlgorithm delaunay`, `blRecord off`, `keepStages bl tet` | OpenMP 2; legacy, katmansız, graph, boi, delaunay ayrıca seri |
| new3ar + katmansız, `capSeedLayers 2`, `sizeGrowth graph`, `featureEdges wall`, `tetAlgorithm delaunay` | OpenMP 2 |
| new4 + legacy, `renumber off`, `blRecord off` | OpenMP 2 |

new3ar + legacy: iki ikili de aynı cfg hatasıyla durur (aspectRatio legacy'de yok); legacy new4 ve kutu ile denetlendi.
Yeniden derlenen ikililer doğrulanan ikililerle bayt bayt aynıdır (`cmp`).

Testler: kabul kümesi 339 geçti / 0 zorunlu kaldı / 2 zorunlu olmayan kaldı; `pytest tests` 314 geçti, 1 atlandı;
`tests/cpp` 8 dosya, hepsi geçti (51 + 95 + 109 + 191 + 83 + 83 + 108 + 75); `bench/test_periodic.py` ALL PASSED.

Taşınabilirlik: `malloc_trim` yalnız `__GLIBC__`, `/proc` okuması yalnız `__linux__` altında. Dosya
`x86_64-w64-mingw32-g++-posix -c -O2 -std=c++17 -fopenmp` ile nesne dosyasına derlendi (bağlama ve Windows'ta
çalıştırma denenmedi). Windows'ta `[MEM]` satırı yazılmaz, `malloc_trim` çağrılmaz; erken bırakmaların kendisi
(madde 1–3, 5) platformdan bağımsızdır, ancak Windows'taki tepe bellek ölçülmedi.

## 7. Denenen ve vazgeçilenler

- `gprof`: bu ikilide yanlış simge eşlemesi; kullanılmadı.
- İki kap en küçüğünü tek ağaç yürüyüşünde hesaplamak (`pair`): tamdı, ama en yakın düğüm + tohumlu tam arama daha
  yalın ve aynı hızda; çıkarıldı.
- Geri çağrı sonuçlarını koordinata göre saklamak: HXT aynı noktayı iki kez sormuyor (509 436 çağrı, 509 436 farklı
  nokta); yararsız.
- Yüzey geçişleri: ikinci geçişte geri çağrımızın payı ≈ 0.17 s / 1.6 s (new3ar); süre Gmsh'nin içinde. Gmsh
  seçeneklerini değiştirmek ağı değiştirir: yapılmadı.
- Yüz sayımında `Tri` üçlülerini `std::sort` ile sıralamak: küçük durumda haritadan hızlı değildi; 64-bit anahtar +
  taban sıralaması kullanıldı (new3ar: aday denetimi 0.25 → 0.08 s, uyum denetimi 0.20 → 0.06 s).
- OpenFOAM ve Fluent dosyalarını eşzamanlı yazmak: beklenen kazanç toplamın < %1'i, `ScopedTimer` iş parçacığı
  güvenli değil; yapılmadı.
- Derleme bayrakları (`-O3`, `-march`): **ölçülmedi**, öneri yok.

## 8. Yüz depolaması: düz CSR (`FaceList`) — uygulandı

`PolyMesh::faces` artık `FaceList` ([pm_facelist.hpp](../pm_facelist.hpp)): tek düz CSR dizisi, yüz f'nin düğümleri
`nodes[start[f] .. start[f+1])`; `faces[f]` salt-okunur bir görünüm (`FaceView`) ya da yerinde değiştirilebilir bir
görünüm (`FaceRef`) verir. Eski yapı `std::vector<std::vector<int>>` idi: yüz başına 24 bayt başlık + ayrı yığın
bloğu. Ölçüm (massif, new3ar, 691 590 yüz, eski yapıda): yüz içerikleri 25.2 MB + başlık dizisi 16.6 MB ≈ 42 MB,
yani ≈ 61 bayt / yüz. CSR: `start` 4 bayt + düğümler 4 bayt × ortalama ≈ 5 düğüm ≈ 25 bayt / yüz ≈ 17 MB; ayrıca yüz
başına ayırma / bırakma ortadan kalktı (eski kutu callgrind: `malloc` + `free` + `operator new/delete` toplam
komutların ≈ %7–8'i) ve yüz döngüleri önbellek dostu.

Kural: yüzün boyutu yerinde değişmez; topolojiyi değiştiren adımlar (çökertme, yüz kesme, dual kurulumu) yeni liste
kurar (`push_back` / `append` yüz sırasıyla; kurucu listenin kendisidir). Görünüm, aynı liste büyüyene (`push_back`,
`append`, `reserve`) ya da temizlenene kadar geçerlidir: aynı listeye eklerken görünüm tutulmaz. v33.3'ten beri yüz
ofsetleri (`start`) 64 bittir: bir listedeki toplam düğüm sayısı 2^31'i aşabilir (yüz başına 8 bayt; düğüm ve hücre
indisleri yine 32 bit; ayrıntı `SURUM_NOTLARI_v33.3.txt`). Eski tahminler (ağ kopyası başına ≈ 25 MB azalma, tepe
anında ≈ 90–100 MB, büyük vakada ≈ 350 MB) bu uygulamadan önce yapılmış **ölçülmemiş** tahminlerdi; güncel bellek
sayıları için bkz. §1-§7 ve [olcekleme_temel.md](olcekleme_temel.md).

Aynı türden ikinci aday: `Quality` (hücre / yüz başına 5 dizi) her `checkQuality` çağrısında yeniden ayrılıyor ve
kopyalanıyor (tepe anında ≈ 60 MB); çağıranın verdiği çalışma alanına yazmak bunu kaldırır (diğer dalın alanı).

## 9. Kalan sıcak noktalar (bu kapsamda)

- TET: süre artık çoğunlukla HXT'nin içinde; geri çağrı new3ar'da ≈ 0.7–1.0 s. Kap tohumu geri alma turu çekirdeği
  yeniden ördürüyor (buyuk); yalnız etkilenen bölgeyi yeniden örmek ağı değiştirir.
- SURFACE: iki Gmsh geçişi (new3ar 0.7 + 1.6 s), bizim kodumuz değil.
- POLY (new3ar ≈ 3 s, buyuk ≈ 16 s): `buildDual` (0.85 / 4.0 s), `checkQuality`, `dualVerifyReport` (1.0 / 4.4 s,
  `pm_dualhost.hpp`), `optimizeQuality`; `buildDual` satır düzeyinde profillenmedi.
- CHECK: `volumeTransition` raporu, `capReport` (CSV), `dualFinalReport`; her biri toplamın %1–2'si.
- WRITE: `to_chars` ile akıtılıyor; toplamın ≈ %1.5'i.
- BL sütun kaydı (`bl::Column` ≈ 700 bayt / sütun; new3ar 16 MB, tepenin ≈ %3'ü): küçültülmedi.
