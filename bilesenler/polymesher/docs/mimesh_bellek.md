# MiMesh ile tepe bellek: ölçüm, tepeyi tutanlar, yapılan azaltma

Kapsam: `mesher mimesh` yolunda bütün koşunun tepe RSS'i; Gmsh çekirdeğiyle karşılaştırma; tepe anında yığını kimin
tuttuğu; MiMesh depo / oturum dosyalarında (`mimesh/mm_store.hpp`, `mimesh/mm_pure.hpp`) yapılan güvenli azaltma;
başka dosyalarda kalanlar ve öneriler. Gmsh'siz yolun dışındaki eski çalışma: `docs/performans_bellek.md`.

Bütün sayılar bu depoda 2026-12-22'de ölçüldü (4 çekirdek, 15 GB, makine iki başka ajanla paylaşımlı: duvar süreleri
gürültülü, bu yüzden CPU süresi verilir; tepe RSS yükten etkilenmez). "önce" = ana dalın ikilisi `/tmp/pm/pm_yeni`,
"sonra" = bu değişiklikle derlenen ikili. Yol haritası hedefi: < 1,5 KB/hücre.

## 1. Araçlar

| Araç | Kullanım |
|---|---|
| `PM_MEM=1` / `PM_MEM=2` | aşama sonu / aşama içi `[MEM] ... rss= tepe=` (VmRSS / VmHWM) |
| `tools/perf_olcum.py --referans` | önce / sonra: tepe RSS (`ru_maxrss`), CPU, yazılan `polyMesh` dosyalarının bayt bayt eşitliği (`ayni`) |
| `valgrind --tool=massif` + `tools/massif_ozet.py` | seçilen anlık görüntüde yığını tutan çağrı zincirleri (1 iş parçacığı, küçültülmüş vaka) |
| `tests/gercek_kapi.py` | vaka başına `tepe_rss_mb`, `kb_hucre`, `bellek.<AŞAMA>`; `mimesh / gmsh` oranı sınırı |

Vakalar: `kutu_300k` = `run/accept/kutu_silindir.cfg` + `minSize 0.25`, `maxSize 0.5` (3 katman; 169 793 hücre mimesh,
191 285 hücre gmsh); `aerojet_orta_bl` = `temel.cfg` + `minSize 0.6`, `maxSize 4`, `faceSize swirler 0.9` + 3 katman
(351 323 / 370 180 hücre); `aerojet_kaba` (perf seti) = `temel.cfg` + `minSize 1.0`, `maxSize 5` (71 014 / 63 153 hücre);
`aerojet` = `temel.cfg` (579 774 hücre, 2 605 812 tet).

## 2. Aşama zaman çizelgesi — önce (4 iş parçacığı, MB: aşama sonu RSS / o ana kadarki tepe)

### 2.1 `kutu_300k` (katmanlı)

| Çekirdek | SURFACE | BL | TET | TETREFINE | POLY | BLJOIN | POLYQUALITY | PLANAR | WRITE | tepe | KB/hücre |
|---|---|---|---|---|---|---|---|---|---|---|---|
| mimesh (652 090 tet) | 63 | 91 | 280 / 341 | 186 / 341 | 412 | 240 / 412 | 517 | 412 / 520 | 417 / 520 | 520 | 3,13 |
| gmsh (796 826 tet) | 68 | 100 | 226 / 250 | 115 / 250 | 404 | 207 / 404 | 557 | 529 / 586 | 533 / 586 | 586 | 3,14 |

Tet çıkarımından ve ağ bırakıldıktan sonra (`[MEM] nokta=gmsh-ag-birakildi`): mimesh 183 MB, gmsh 113 MB. MiMesh daha az
tet ve hücre ürettiği hâlde 70 MB fazla tutuyordu (bkz. § 4.1).

### 2.2 `aerojet_orta_bl` (katmanlı gerçek geometri)

| Çekirdek | SURFACE | BL | TET | POLY | BLJOIN | POLYQUALITY | PLANAR | AUTOREPAIR | WRITE | tepe | KB/hücre |
|---|---|---|---|---|---|---|---|---|---|---|---|
| mimesh (746 478 tet) | 104 / 106 | 192 | 301 / 449 | 617 | 392 / 616 | 953 | 842 / 952 | 1126 / 1362 | 1129 / 1362 | 1362 | 3,97 |
| gmsh (895 463 tet) | 134 | 231 | 360 / 705 | 599 / 705 | 327 / 705 | 853 / 865 | 804 / 961 | 804 / 961 | 741 / 961 | 961 | 2,66 |

MiMesh yolunda AUTOREPAIR boru hattını ikinci kez koşturur (logda aşamalar yinelenir): ikinci geçiş 842 MB'tan başlar
(ilk geçişin ağı tutulur), kendi POLYQUALITY'sinde 1213 / 1231 MB'a, AUTOREPAIR sonunda 1362 MB'a çıkar. İlk geçişin
tepesi 953 MB'tır (2,78 KB/hücre); farkın (409 MB) sahibi AUTOREPAIR'dir (§ 5, 1. sıra). Gmsh yolunda onarım
gerekmediği için (`yerel_onarim=gerekmedi`) bu kat yoktur.

### 2.3 `aerojet` (katmansız, 579 774 hücre, mimesh)

| | SURFACE | TET | TETREFINE | POLY | POLYQUALITY | PLANAR | WRITE | tepe | KB/hücre |
|---|---|---|---|---|---|---|---|---|---|
| önce | 212 / 231 | 545 / 1124 | 339 / 1124 | 1175 / 1814 | 1302 / 1814 | 994 / 1814 | 925 / 1814 | 1814 | 3,20 |

Tepe POLY aşamasının içindedir (aşama sonu 1175 MB, içeride 1814 MB): katmansız yolda dual kurulumu + temizlik.

## 3. Tepe anında yığını kim tutuyor (massif, 1 iş parçacığı)

### 3.1 `kutu_300k`, mimesh: koşunun tepesi (PLANAR başı), yığın 403,6 MB + 2,7 MB ayırıcı ek yükü

| Sahip (çağrı zinciri) | MB |
|---|---|
| `dualCleanup` + `dualDirectMesh` + `pmd::Work::build` (`pm_dualhost.hpp:941`, `:785`; temizlikten çıkan ağ ve çalışma verisi) | 54,1 + 36,7 + 9,5 |
| `SmoothLend::reclaim` (`pm_dualhost.hpp:1127`; yumuşatmadan geri alınan ağ dizileri) | 47,8 + 28,6 |
| `planarMove` (`pm_planarhost.hpp:173`) + `buildTileScheduleCells` + `planarCount` + `QualityTracker::make` | 28,1 + 27,7 + 10,9 + 9,0 + 8,2 + 8,2 |
| `QualityTracker::QualityTracker` (`polyMesher.cpp:4369`) | 25,5 + 13,5 + 4,2 |
| `bl::Generator::build` (BL sütun kayıtları) | 16,1 |
| `blPrepareJoin` + `blJoin` (`pm_blhost.hpp:966`) | 8,5 + 4,8 + 2,7 |
| `Quality::Quality` | 8,2 |
| massif eşiği altı küçük ayırmalar | ≈ 37 |
| **MiMesh (depo, yüzey, tet çekirdeği, OCC)** | **0,0** |

Koşunun tepesinde MiMesh'in kendi verisi yoktur: tepe, çekirdekten bağımsız POLYQUALITY / PLANAR verisidir.

### 3.2 `kutu_300k`, mimesh: TET aşaması

| An | Yığın MB | Tutanlar |
|---|---|---|
| tet üretimi tepesi (671 151 tet) | 229,7 | `Delaunay3::blockRound` 109,4 + 52,0 + 4,2 (`mimesh/mm_tet.hpp:1960`); `bl::Generator::build` 16,1; `MultiGrid::add` 7,9; `Delaunay3::protectFace` / `protectEdge` 3,1 + 2,1; depo (yüzey ağı) 3,2 |
| tet üretimi, iyileştirme düzlüğü | 228,1 | `blockRound` 106,3 + 4,2; `meshTets` 63,5; `addSteiner` 3,5 |
| tet depoya yazıldı, polyMesher okudu | 95,2 | `Store::addElementsByType` 29,3 + 1,4; `Store::addNodes` 8,7 + 1,2; `tetCompact` (polyMesher'ın `tm` kopyası) 10,4 + 3,1 + 0,5 |
| depo bırakıldı (`clearMesh`) | 60,8 | `Store::addNodes` **5,6 + 0,8 + 0,4** hâlâ ayrılmış (bırakılan vektörlerin kapasitesi; § 4.2) |

Depo tet başına 40 bayt tutar (`size_t` etiket 8 + 4 × `size_t` düğüm 32; 652 090 tet → 26,1 MB) ve yalnız tet
çıkarımı boyunca yaşar; TET aşamasının tepesi (tet çekirdeği) anında depoda yalnız yüzey ağı vardır.

### 3.3 `aerojet_kaba` benzeri (minSize 1.0, maxSize 5, faceSize swirler 1.5; 46 422 hücre), mimesh: tepe 136,7 MB

| Sahip | MB |
|---|---|
| `dualCleanup` + `dualDirectMesh` + `pmd::Work::build` | 32,8 + 10,7 + 2,4 |
| `collapseTinyBadFaces` (`polyMesher.cpp:5884`) | 16,8 |
| `QualityTracker` (kurucu + `make`) | 14,1 + 3,8 + 2,4 + 2,4 |
| **`pm::mimesh::SizeField::prepare`** (`mimesh/mm_surfmesh.hpp`: Distance alanlarının örnek noktaları + kd-ağaçları; sahibi `HybridMesher::ModelState::sf`, `mimesh/mm_hybrid.hpp:140`) | **14,4** |
| `closestPoint < buildDualOnce` (CAD izdüşüm önbelleği) | 4,9 |
| `Store::addNodes` (bırakılmış deponun kapasitesi) | 1,5 + 0,6 |
| OCC (`Standard_MMgrRaw::Allocate`) | 1,9 |

## 4. Yapılan azaltma (yalnız `mimesh/mm_pure.hpp`, `mimesh/mm_store.hpp`)

### 4.1 Sabit mmap eşiği (`PureSession::heapTuning`, yalnız glibc, yalnız `mesher mimesh`)

Bulgu: `kutu_300k`, tet çıkarımı + `clearMesh` + `malloc_trim` sonrası RSS

| Ayar (ana dal ikilisi) | ağ bırakıldıktan sonra RSS | koşu tepesi |
|---|---|---|
| mimesh, 4 iş parçacığı | 182,9 MB | 519,5 MB (başka koşularda 539 – 560 MB) |
| mimesh, 1 iş parçacığı | 96,6 MB | 470,0 MB |
| mimesh, 4 iş parçacığı, `MALLOC_ARENA_MAX=1` | 96,8 MB | 465 – 488 MB |
| mimesh, 4 iş parçacığı, `MALLOC_MMAP_THRESHOLD_=131072` | 96,7 MB | 428,3 – 440 MB |
| gmsh, 4 iş parçacığı | 112,6 MB | 585,6 MB |

Yığın aynı (massif: 60,8 MB) ama 4 iş parçacığında 86 MB fazla RSS: fark ayırıcıdadır. glibc'nin dinamik mmap eşiği
bırakılan her büyük blokla 32 MB'a kadar büyür; ondan sonra MiMesh iş parçacıklarının büyük geçici dizileri iş parçacığı
arenalarından ayrılır ve bırakılınca (`malloc_trim` sonrası bile) sisteme dönmez. Aynı etki POLY / POLYQUALITY'nin büyük
geçici dizilerinde de vardır (aşama sonu RSS'leri aşağıda).

Değişiklik: `PureSession::initialize` (Gmsh'siz çekirdek seçildiğinde bir kez, tek iş parçacıklı evrede)
`mallopt(M_MMAP_THRESHOLD, 1 MB)` çağırır: 1 MB ve üstü her blok kendi eşlemesidir, `free` ile hemen geri verilir.
Sonuca etkisi yoktur (yalnız belleğin nereden alındığı değişir). Gmsh yolunda uygulanmaz: orada HXT'nin okuduğu
ilklenmemiş yığın içeriği için `M_PERTURB` koruması vardır (`polyMesher.cpp`, `HxtHeapFill`) ve mmap'lenen blok sıfır
dolu gelir. Kullanıcının `MALLOC_MMAP_THRESHOLD_` ayarı varsa dokunulmaz; `PM_MMAP_ESIK=0` kapatır, `PM_MMAP_ESIK=<bayt>`
başka eşik verir.

Eşik taraması (`kutu_300k`, 4 iş parçacığı, yeni ikili, tek koşu): kapalı 547 MB (sistem süresi 0,83 s); 1 MB 440 MB
(2,37 s); 4 MB 441 MB (1,87 s); 16 MB 462 MB (1,64 s).

### 4.2 `Store::clearMesh` kapasiteyi de bırakır

`vector::clear()` kapasiteyi, `unordered_map::clear()` kova dizisini tutar; polyMesher tet çıkarımından sonra bütün ağı
sildiğinde düğüm dizileri (düğüm başına 8 + 24 bayt + parametre) koşunun sonuna kadar boş duruyordu: `kutu_300k`'da
6,8 MB (massif, § 3.2 son satır), kaba Aerojet'te 2,1 MB. Artık boş kapla takas edilir. Varlık kayıtları aynıdır.

### 4.3 Önce / sonra (`tools/perf_olcum.py --referans /tmp/pm/pm_yeni`, tek koşu)

| Vaka | Çekirdek | İş parç. | Hücre | Tepe RSS önce → sonra (MB) | KB/hücre önce → sonra | CPU kullanıcı + sistem önce → sonra (s) | `ayni` |
|---|---|---|---|---|---|---|---|
| sektor | mimesh | 4 | 9 166 | 73 → 71 | 8,16 → 7,93 | 5,8 + 0,1 → 6,2 + 0,1 | True |
| sektor | gmsh | 4 | 9 227 | 80 → 80 | | | True |
| kutu_20k | mimesh | 4 | 21 359 | 105 → 98 | 5,03 → 4,70 | 9,0 + 0,1 → 8,1 + 0,1 | True |
| kutu_20k | gmsh | 4 | 22 470 | 115 → 115 | | | True |
| kutu_300k | mimesh | 1 | 169 793 | 456 → 429 | 2,75 → 2,59 | 32,6 + 0,7 → 37,5 + 2,2 | True |
| kutu_300k | mimesh | 4 | 169 793 | 539 → 430 | 3,25 → 2,59 | 51,3 + 0,8 → 54,9 + 2,6 | True |
| kutu_300k | gmsh | 1 / 4 | 191 285 | 543 → 542 / 571 → 564 | | | True / True |
| aerojet_kaba | mimesh | 4 | 71 014 | 312 → 254 | 4,50 → 3,66 | 42,1 + 0,5 → 39,7 + 1,0 | True |
| aerojet_kaba | gmsh | 4 | 63 153 | 291 → 291 | | | True |
| aerojet | mimesh | 4 | 579 774 | 1814 → 1577 | 3,20 → 2,79 | 249,3 + 5,5 → 246,1 + 9,1 | True |

Aşama sonu RSS / tepe, sonra (MB): `kutu_300k` mimesh 4 iş parçacığı — TET 136 / 273, TETREFINE 94, POLY 174 / 315,
BLJOIN 160, POLYQUALITY 333 / 406, PLANAR 180 / 430, WRITE 183 / 430 (önce: 344, 201 / 353, 428, 255, 535, 474 / 539,
478 / 539). `aerojet` — TET 440 / 1009, TETREFINE 208, POLY 569 / 1577, POLYQUALITY 1039, PLANAR 558, WRITE 559 / 1577.

Bedel: sistem süresi artar (kutu_300k + 1,5 – 1,8 s, aerojet + 3,6 s; toplam CPU'nun %1 – 4'ü). Kullanıcı süresi
farkları makine yükünün gürültüsü içindedir (aynı koşuda − 3 ile + 5 s arası). `tests/mimesh_kapi.sh` yeni ikiliyle
çıkış kodu 0 (14 vaka × 2 çekirdek + depo denetimi + `surfaceLoad`).

Gmsh çekirdeğinin RSS'i değişmez (azaltma yalnız `mesher mimesh` yolundadır).

## 5. Kalanlar: başka dosyalardaki sahipler (düzenlenmedi; MB sırasıyla, öneriyle)

| # | Sahip | Ölçülen | Yer | Öneri |
|---|---|---|---|---|
| 1 | AUTOREPAIR ikinci geçişi: ilk geçişin ağı, `J`, `B`, `q` tutulurken bütün boru hattı yeniden koşar | `aerojet_orta_bl`: + 409 MB (953 → 1362 MB tepe; ikinci geçiş 842 MB RSS ile başlar) | `polyMesher.cpp:10469` (`struct AutoBlPass1`), AUTOREPAIR `:14590 – 14973` | İkinci geçiş başlamadan ilk geçişin yalnız CHECK / WRITE'ın okuduğu verisi tutulsun (dizilere `shrink_to_fit`, gerisi bırakılsın) ya da ilk geçiş geçici dosyaya yazılıp ikinci geçiş kabul edilmezse geri okunsun; taşımadan sonra `malloc_trim`. Gmsh yolunda da aynı yapı var (o vakada onarım tetiklenmedi). |
| 2 | POLY aşamasının içindeki geçici veri (katmansız yol: dual + `collapseTinyBadFaces` + temizlik) | `aerojet`: aşama içi tepe 1577 MB, aşama sonu 569 MB (sonra); kaba Aerojet massif: `dualCleanup` 45,9 + `collapseTinyBadFaces` 16,8 + `QualityTracker` 22,7 MB / 136,7 MB | `pm_dualhost.hpp:941`, `:785`; `polyMesher.cpp:5884`, `:13503` | `collapseTinyBadFaces`'in çıktı ağı kurulurken girdi ağı ve `QualityTracker` aynı anda yaşıyor: tracker'ı çöküşten önce bırak (`Tb.reset()` zaten var, girdi ağı için de aynısı), `dualDirectMesh`'e noktaları kopya yerine taşı. |
| 3 | POLYQUALITY / PLANAR çalışma verisi (çekirdekten bağımsız) | `kutu_300k` massif tepe 403,6 MB'ın 320 MB'ı (§ 3.1'in ilk dört satırı + `Quality`) | `pm_dualhost.hpp:1127` (`SmoothLend::reclaim`), `pm_planarhost.hpp:173`, `polyMesher.cpp:4369` | `docs/performans_bellek.md` § 2.2 ile aynı sonuç: PLANAR başlarken temizlik / yumuşatma aşamalarından kalan çalışma verisi bırakılmalı; hangi dizilerin hâlâ okunduğu massif'in zincirlerinden değil kaynaktan belirlenmeli (bu çalışmada incelenmedi). |
| 4 | Tet çekirdeği yuva dizileri | `kutu_300k`: `blockRound` 165,6 MB / 671 151 tet = 247 bayt/tet (TET tepesi 229,7 MB yığın) | `mimesh/mm_tet.hpp:2059 – 2062`: blok başına `8 × nokta + 64` yuva; yuva başına `alive_` 1 + `tv_` 16 + `tn_` 16 + `owner_` 4 + `cs_` 32 bayt | `cs_` (çevrel küre önbelleği, yuvanın 32 / 69 baytı) yalnız canlı tetler için ya da istek üzerine; blok yuva payı tur sonunda sıkıştırılsın; son turdan sonra diziler `shrink_to_fit`. TET aşaması koşunun tepesi değil (341 / 520 MB), ama tet-tabanlı tepe (aerojet: 1009 MB) buradan gelir. |
| 5 | Tet aktarımında üç kopya: çekirdek → depo (40 bayt/tet) → `getNodes` / `getElements` çıktısı (`size_t`) → `tm` (16 bayt/tet) | `kutu_300k`: depo 29,3 + 8,7 MB, `tm` 14,0 MB aynı anda (95,2 MB yığın) | `mimesh/mm_hybrid.hpp` `storeTetOutput`; `polyMesher.cpp` tet çıkarımı (`tetCompact`), `clearMesh` `:13161` | Depoyu atlayan doğrudan aktarım (çekirdek → `tm`) ya da deponun eleman dizilerini 32 bit tutması (20 bayt/tet). TET aşamasının tepesini değil, çıkarım anını düşürür. |
| 6 | `SizeField` Distance alanları: örnek noktaları + kd-ağaçları koşu boyunca yaşar | kaba Aerojet: 14,4 MB (ağ boyutundan bağımsız, CAD yüz sayısıyla büyür) | `mimesh/mm_surfmesh.hpp` `SizeField::prepare`; sahibi `mimesh/mm_hybrid.hpp:140` | Son `generate(3)`'ten sonra `HybridMesher` alan ağaçlarını bıraksın (`f.tree.reset()`); bırakma anını yalnız `HybridMesher` / polyMesher bilir, bu yüzden bu çalışmada yapılmadı. |
| 7 | mmap eşiği yalnız mimesh yolunda | gmsh yolu: `kutu_300k` 564 – 586 MB değişmedi | `polyMesher.cpp` `main` | Gmsh yolunda `M_PERTURB` etkileşimi (mmap'lenen blok sıfır dolu) çözülürse aynı ayar orada da uygulanabilir; önce HXT tekrar üretilebilirliği sınanmalı. |

## 6. Hedefe uzaklık

Ölçülen en iyi değerler (sonra): `aerojet` 2,79 KB/hücre, `kutu_300k` 2,59 KB/hücre, `aerojet_kaba` 3,66 KB/hücre. Hedef
< 1,5 KB/hücre bu çalışmayla **karşılanmadı**; kalan tepe MiMesh dosyalarında değil, § 5'in 1 – 3. sıralarındadır.
`aerojet_bl` (1 738 184 hücre, 3 945 MB) ve kanat vakası yeni ikiliyle ölçülmedi.

## 7. POLYQUALITY süresi ve tepe belleği (4. dalga, `kalite`)

Ölçüm: `PM_PROF=1`, `PM_MEM=1`, ana iş parçacığında gdb örneklemesi. Referans ikili `/tmp/pm/pm_d3`. Makine ölçüm
sırasında başka işlerle paylaşılıyordu (yük ortalaması 4 – 9); 4 iş parçacıklı duvar süreleri koşudan koşuya ± 15 s
oynar, 1 iş parçacıklı koşular en temiz olanlardır. Bütün değişiklikler ağı bayt bayt aynı bırakır.

### 7.1 Zaman ve bellek nereye gidiyordu (`aerojet_bl`, 1 738 191 hücre, 4 iş parçacığı, referans)

| Kalem (POLYQUALITY içi) | Süre |
|---|---|
| `optimizeQuality` (11 çağrı) | 20,6 s |
| temizlik (`dualCleanupStage`, 2 tur; 1. tur reddedildi: sınır dışı 407 → 409, 20 hücre bloke) | 15,3 s |
| dikgenlik cilası (`polishOrthogonal`, 4 çağrı) | 6,3 s |
| yumuşatma (`dualSmoothStage`) | 6,3 s |
| `checkQuality` | 4,95 s |
| `QualityTracker` kurulumu (2 kez) | 4,3 s |

Aynı koşuda aşama 59,0 s duvar / 105,8 s işlemci sürdü (yüklü makine). Tepe (3 801 MB) temizliğin 2. turunda
oluşuyordu: eski ağ + reddedilen 1. tur adayı + çalışma kopyası + yeni ağ aynı anda yaşıyordu.

Nokta ziyaretleri (aynı vaka): 310 331 ziyaretin 81 656'sı "hareket yok", 65 543'ü "takıldı", 111 086'sı nokta oynattı;
yeni kayıt düzeniyle yaklaşık 52 046'sı hiç hesaplanmadan atlanır.

### 7.2 Yapılanlar

| # | Ne | Yer | Anahtar |
|---|---|---|---|
| 1 | Ziyaret kaydı: bir noktanın son ziyareti "hareket yok / takıldı" bittiyse ve o zamandan beri çevresindeki hiçbir hücre değişmediyse (hücre başına 64 bit damga, `QualityTracker::optStamp`) ziyaret aynı sonucu verir, atlanır | `polyMesher.cpp` `QualityTracker` (`optStampCells`), `QualityOptimizer` (`recordsBegin/End`, `changedSince`, `visit`, `commit`) | `PM_OPT_KAYIT=0` kapatır |
| 2 | Ziyaret içi yüz önbelleği: noktayı içermeyen dokunulan yüzlerin düzlük terimi, alanı, normali ve en iyi tet ayrıştırması aday konumdan bağımsızdır, ziyaret başına bir kez hesaplanır | `QualityOptimizer::prepare`, `evalImpl`, `faceTetBestCached` | `PM_OPT_ONBELLEK=0` kapatır |
| 3 | Temizlik: `q0` kopyası yerine başvuru; reddedilen tur adayı sonraki turdan önce bırakılır; adayın izleyicisi "yalın" kurulur (nokta → hücre listesi, işaret dizileri ve `seen` kopyası eski ağ bırakıldıktan sonra `complete()` ile tamamlanır) | `pm_dualhost.hpp` `dualCleanupStage`; `QualityTracker(…, lean)`, `complete()` | — |
| 4 | Yumuşatma: ödünç alınan diziler çalışma kopyası doldurulmadan önce alınır; katmansız yolda geri alma seyrek (yalnız oynayan noktalar) | `pm_dualhost.hpp` `dualSmoothNodes`, `dualSmoothStage`, `dualWorkFill` | — |
| 5 | `dualDirectMesh`: yüz listesi ikinci bir kopya yerine yerinde sıkıştırılır (satırlar taşmadıysa; taştıysa eski yol) | `pm_dual.hpp` `RowList::compactable`, `compactInto`; `pm_dualhost.hpp` | — |
| 6 | `Quality::faceArea` dizisi artık doldurulmaz (tek okuyan `collapseTinyBadFaces` alanı yerinde hesaplar) | `polyMesher.cpp`, `pm_planarhost.hpp` | — |

`PM_VERIFY=1` ile 1 ve 2 kendini denetler: atlanacak ziyaret yine de koşulur, önbellekli değerlendirme önbelleksizle bit
bit karşılaştırılır; fark varsa koşu hata ile durur. `PM_PROF=1` süpürme başına `[PROF] m optimizeQuality/supurme` ve
`…/ziyaret` satırlarını yazar.

### 7.3 Önce / sonra (referans `pm_d3` → yeni, art arda, mimesh)

| vaka | iş p. | süre s | işlemci s | POLYQUALITY s (işlemci s) | tepe MB | hücre | KB/hücre | aynı |
|---|---|---|---|---|---|---|---|---|
| `kutu_300k` | 4 | 18,0 → 17,9 | 26,3 → 28,2 | 2,6 (3,7) → 2,3 (3,7) | 439 → 425 | 173 346 | 2,59 → 2,51 | evet |
| `kutu_1M` | 4 | 69,7 → 61,2 | 84,5 → 82,2 | 6,0 (7,0) → 4,9 (7,1) | 1 100 → 1 060 | 464 815 | 2,42 → 2,34 | evet |
| `aerojet` | 4 | 103,7 → 96,2 | 144,0 → 136,6 | 4,8 (6,6) → 4,1 (6,0) | 1 475 → 1 439 | 579 774 | 2,61 → 2,54 | evet |
| `aerojet_bl` | 4 | 214,0 → 219,2 | 331,8 → 328,3 | 51,3 (87,0) → 54,0 (84,8) | 3 802 → 3 653 | 1 738 191 | 2,24 → 2,15 | evet |
| `aerojet_bl` | 1 | 294,5 → 275,7 | 290,4 → 266,0 | 66,8 (66,4) → 52,7 (51,6) | 3 800 → 3 662 | 1 738 191 | 2,24 → 2,16 | evet |
| kanat-gövde | 4 | 536,7 → 430,2 | — | 231,1 (209,6) → 175,1 (152,6) | 4 713 → 4 330 | 2 865 723 | 1,68 → 1,55 | evet |

`aerojet_bl` 4 iş parçacıklı satırı makine yükünün içinde kalıyor (aynı ikili çifti bir önceki art arda koşuda
53,4 → 37,7 s vermişti); kazancı 1 iş parçacıklı satır gösterir: POLYQUALITY − 21 %. Kanat-gövde iki koşusu art arda
değildir (referans daha yüklü bir anda koşuldu); işlemci süresi − 27 %.

POLYQUALITY aşamasının kendi tepesi: `aerojet_bl` 3 801 → 3 069 MB, kanat-gövde 4 713 → 3 776 MB.

### 7.4 Kalan: koşunun tepesi artık PLANAR nokta hareketi

POLYQUALITY tepesi düşünce koşunun tepesini PLANAR belirliyor (`aerojet_bl` 3 651 MB, kanat-gövde 4 330 MB):
`QualityTracker` (≈ 1 500 MB) + `planarMove` dizileri (≈ 450 MB) + başvuru kopyaları (`ang0`, `skew0`, `W0` …, ≈ 270 MB).
Hedef < 1,5 KB/hücre **karşılanmadı** (kanat-gövde 1,55; `aerojet_bl` 2,15 KB/hücre). Sonraki adımlar, ölçülmedi:
başvuru kopyalarını yalnız dokunulan hücreler için tutmak, `seen` kopyasını bırakmak, izleyicinin yüz başına dizilerini
(`flat`, `ang`, `skew`) 32 bit tutmak (ağı değiştirebilir). İşlem başına yerel kabul (fırsat raporu 3.3) ve
reddedilen temizlik turunu günlükten geri alma yapılmadı.
