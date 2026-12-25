# DEGISIKLIK_wp12 — WP1 (kapak tespiti genelleştirme) + WP2 (yüzey hijyeni ilk geçişte, `surfaceCleanup`)

Dal `fix/gen5` (worktree `/home/claude/wt/gen5fix`), taban prototip 8630428. Commit'ler:
`b998e12` WP1 (bu commit'te varsayılan `onFail` = v33 akışı), `a758195` WP2 (varsayılan `first`, doküman, GUI şeması, testler).
Push yok. Koşu dizinleri: `/home/claude/gen5/wp12/`.

## 1. Ne değişti, nerede

### WP1 — `pm_bl.hpp`
* `MicroOptions` (544): `capApexes` (çift kapak tepeleri: kanat çökertmesine girmez), `capCollapses` (b → a çökertme listesi).
* `DegenerateRepair` (~530): ayrı yer değiştirme büyüklükleri `maxMicroMove` (geometri sapması), `maxFinMove`, `maxCapMove`
  (yüz içi düğüm taşıması; R5), `nCapCollapse`, `nCapCollapseLeft`, `capLeftWhy`.
* Kapak tanımı (yorum bloğu ~655): `CurveClosest`, `CapOptions` (`maxDist` = 1e-2 × minSize, `relDist` = 1e-3, ön eleme
  `preRelHeight` = 0.05, `splitLo` = 0.1, `closest` geri çağrısı, `periodicCurves/Faces`), `CapAction {Split, Collapse, Report}`,
  `CapTri` (eğri, δ, u, eğri noktası/parametresi, `doubleCap`, eylem, `keep`).
* `curveEdgeKeys`, `capApex` (704): ön eleme kiriş yüksekliği ≤ 0.05 |ab| ve u ∈ [0,1]; sonra δ = c'nin **eğriye** uzaklığı
  ≤ min(maxDist, 1e-3 |ab|) (Y3, R6). Geri çağrı yoksa kiriş eğri yerine geçer (testler).
* `findCaps` (725): yeni imza `(s, et, curves, CapOptions)`; şart "(a,b) bir CAD eğrisi çizgi elemanı" — iki yanın farklı yüz
  olması aranmaz → dikiş eğrisi görülür (R1). Eylem: [0.1, 0.9] → Split; uca yakın / eğri ya da karşı yüz periyodik /
  c–d zaten bağlı → Collapse (yakın uca); kapağın kendi yüzü periyodik → Report (R2, R3). Çift kapak işaretlenir.
* `capApexNodes`, `finOfCaps` (776): çift kapak = kanadın iki tepesi de kapak tepesi. (İlk denemede kenar anahtarıyla
  yapıldı; mikro kenar çökertmesi kenarın ucunu yeniden adlandırdığı için gen5'te kanat yolu yine yakaladı → düğümle.)
* `countStandingTriangles` (796): en büyük açı > 150° ve normali tüm kenar komşularından > 60° sapan üçgen (değişmez).
* `scanMicroFeatures` (878): isteğe bağlı `curves`, `CapOptions`, `capsOut`; kapakları aynı tanımla sayar (Y3'teki
  "sayılan ama onarılmayan" tutarsızlığı biter), çift kapağı kanat değil 2 kapak sayar.
* `repairDegenerateTriangles`: kanat döngüsü çift kapağı atlar (1187); (3) kapak çökertmeleri kanatlardan sonra, aynı kabul
  kurallarıyla (1235).

### WP1 — `pm_blhost.hpp`
* `BlFirst::standingNodes` (BL tanısı için).
* `gmshCapOptions` (439): Gmsh `getClosestPoint` geri çağrısı (istisna → aday değil) + `getPeriodic` ile periyodik eğri/yüz kümeleri.

### WP1 + WP2 — `polyMesher.cpp`
* Anahtar: başlık yorumu (~120), `Config::surfaceCleanup` (976), ayrıştırma (1160; hatalı değer `dosya:satır: surfaceCleanup: first | onFail | off`).
* `SurfFixState`: `nCapCollapse`, `nCapLeft`, `rounds`, `nStanding`.
* REGIONS (10766–11040):
  * census `(onFail && B.active) || first` iken (10773…); `first`'te mikro özellik varsa `g_sf` geçişte sıfırlanıp `on`,
    log `[AUTO-SURF] surface cleanup at the first pass (...)`. `first`'te yüzey kapalı/manifold değilse temizlik reddi açıkça yazılır.
  * temizlik turları (10877): her tur `surfaceCurveEdges` → ham yüzeyde kapaklar (çift kapak tepeleri, çökertmeler) →
    `repairDegenerateTriangles` (mikro + kanat + kapak çökertme + bozuk) → `applyMergesToGmsh` → temizlenmiş yüzeyde bölünecek
    kapaklar → `applyCapSplitToGmsh` → `applyCapSplits` → `finishRepair` (yeniden çıkar, planla birebir karşılaştır, denetle).
    Bir tur bir şey değiştirdiyse ve kapak kaldıysa (first'te ayrıca yeni mikro/kanat) en çok 3 tur. `onFail`'de mikro/kanat-only
    yüzeyde tek tur (v33 baytları). Sonraki bir tur uygulanamazsa önceki turların yüzeyi tutulur.
  * v31 bozuk üçgen onarımı aynı koşullarla (10983); `finishRepair` lambda'sı iki yolun ortak sonu (log satırları aynı sırada).
  * Değişmez (11006): `first`'te temizlikten sonra dik üçgen sayımı; > 0 ise `[SURF] WARNING N standing triangle(s) left at ...`.
  * Log: `onFail` v33 biçimi; `first` mikro satırı geometri sapması ile yüz içi taşımayı ayrı yazar; kapak satırı
    `N split ..., M collapsed ..., K to the next round, left ...`.
* Test kancası `PM_STOP_REGIONS` (11048, yalnız `PM_TEST_HOOKS=1`): REGIONS'tan sonra durur (tarama için).
* BL tanısı (11187): dik üçgen düğümünde invalid-prism ile biten sütun → `[BL] note: ...` (yalnız olay varken).
* AUTO-SURF yargı bloğu yalnız `onFail` (13269); "pass fails" satırı kapak yoksa v33 metni (prototip metni kapak sayısını
  her zaman yazıyordu → v33 baytlarını bozuyordu).
* Kayıt / özet (13620…): kapak alanlarına `cokertilen_kapak`, `kalan_kapak`; `first`'te `mod`, `tur`, `dik_ucgen_kalan`.
* `PM_AUTOSURF_START` kancası yalnız `onFail`'de anlamlı (first'te temizlik zaten ilk geçişte).

### Diğer
* `tests/cpp/surf_repair_tests.cpp` bölüm 6 (WP1 kabul testleri, Gmsh'siz; konak tur döngüsünün taklidi).
* `tests/test_run_settings.py`: `test_surface_cleanup_modes` (kutu-silindir, BL'li ve BL'siz: üç mod aynı polyMesh, `[AUTO-SURF]` yok;
  hatalı değer hata), açık varsayılan listesine `surfaceCleanup first`.
* `pmgui/rev_deps.py`: `surfaceCleanup: V` (yalnız cfg, GUI'de yok — plana göre kullanıcıdan istenmez).
* `tools/perf_karsilastir.py`: `surfaceCleanup` "yeni anahtar" (kayıttaki cfg metninde yok sayılır; `--yeni-ayar` ile karşılaştırma için).
* `DERLEME.txt` ([AUTO-SURF] maddesi + `surfaceCleanup` satırı), `docs/bl_once_mimari.md` (yüzey hijyeni maddesi).

## 2. Ölçümler

### gen5 yüzey taraması (REGIONS'ta durdurularak; `s/first2/<faceSize>/log.txt`, `s/first2.txt`)
| faceSize walls | 2 | 2.25 | 2.5 | 2.75 | 3 | 3.25 | 3.5 | 3.75 | 4 | 4.5 | 5 | 6 | 8 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| census kapak (çift = 2) | 4 | 6 | 2 | 4 | 4 | 4 | 2 | 4 | 2 | 4 | 0 | 5 | **2** |
| bölünen | 2 | 4 | 2 | 2 | 4 | 2 | 2 | 4 | 2 | 4 | – | 3 | **2** |
| tur | 2 | 2 | 1 | 2 | 1 | 2 | 1 | 1 | 1 | 1 | 1 | 2 | 1 |

13 boyutun hepsinde: kalan kapak 0, dik üçgen 0, "left" yok, red yok; mikro kenar 24 → 20 çökertme (kalan 4'ü köşe birleşimiyle
gider), kanat 0. **faceSize 8 yanlış negatifi kapandı** (prototip: census'ta kapak yok, 17 geçersiz yüz). Çift kapaklı boyutlarda
(2, 2.25, 2.75, 3.25, 6) prototipin kanat çökertmesi yüz düğümünü 0.98…**2.954** taşıyordu; şimdi bölme + 2. turda mikro kenar
çökertmesi: en büyük taşıma 2.5e-4 (kapak δ), geometri sapması ≤ 1.004e-3 (mikro kenar).

### gen5 walls 3 katmansız (kilit altında, `wp12/nobl/log.txt`, 2 iş parçacığı, yüzey STEP'ten yeniden üretildi = pmsurf ile aynı 224 908 üçgen)
v33: MESH INVALID (3 negatif hacim, açıklık 0.99). Yeni: census 24 mikro / 4 kapak → 20 çökertme + 4 bölme, tek tur →
`RESULT: mesh valid, all quality limits met` (169.6 s), `[TOPOCHECK] ... sonuc=gecti`, negatif hacim 0, `dik_ucgen_kalan=0`.

### WP5 mini vaka (`/home/claude/wt/wp5/run/accept/mikro_kose*`, kopyası `wp12/mk/`)
| cfg | v33 | yeni (first) | yeni (onFail) |
|---|---|---|---|
| mikro_kose (BL) | MESH INVALID 40.9 s | valid, limits met 0.4 s | valid, limits met 17.7 s (v33 akışı: geçiş 1 başarısız → AUTO-SURF) |
| mikro_kose_first | MESH INVALID 33.9 s | valid, limits met 0.4 s | – |
| mikro_kose_bl_yok | MESH INVALID 1.9 s | valid, limits met 0.3 s | MESH INVALID (v33 gibi: onFail BL'siz temizlemez) |
1 ve 2 iş parçacığı: polyMesh bayt eşit (yalnız kayıttaki süreler farklı).

## 3. Doğrulama

| kontrol | sonuç |
|---|---|
| `tests/cpp/surf_repair_tests` | 119/119 (yeni bölüm 6: tek / çift / dikiş / uca yakın u=0.05 / sarkma 0.03 |ab| eğri / zararsız yassı + iç şerit / periyodik eğri, periyodik kapak yüzü, periyodik karşı yüz; hepsinde kapalı, yönlü, hacim 1, kalan kapak 0, dik üçgen 0) |
| `bl_gen_tests`, `surf_tests` | 76/76, 146/146 |
| REG-A (9 vaka, nt 1,2, ref `/home/claude/pm_v33`), varsayılan first | **SONUC: fark yok** (18/18 OZDES; iki derlemede de) |
| REG-A, `--yeni-ayar "surfaceCleanup onFail"` | **SONUC: fark yok** (18/18) |
| ek kabul: boru/kutu/kutu_silindir/l_kanal `_bl_yok`, kutu_silindir/boru/keskin_kama/ince_plaka `_first`, nt 1,2 | **SONUC: fark yok** (16/16) |
| onFail ↔ v33, mikro kenarlı ama kapaksız yüzey (mikro_kose faceSize 2 / 4 / 8, BL; v33 AUTO-SURF yolu) nt 1,2 | **SONUC: fark yok** (6/6, log dahil) |
| kutu_300k, swirler_255k (nt 2) | **SONUC: fark yok** (swirler 9 dosya + günlük) |
| pytest (PyQt5'li 5 GUI dosyası hariç) | 322 geçti, 14 atlandı, 4 hata: `test_yuzey_alani.py` `run/kutu.cfg` yok (ortam: dosya hiçbir worktree'de yok; ilgisiz). Yeni `test_surface_cleanup_modes` geçti. |
| MinGW `x86_64-w64-mingw32-g++-posix -fsyntax-only -fopenmp -std=c++17` | temiz |
| gen5 walls 3 BL tetThreads 1 / 20 (kilitle) | bkz. §4 |

## 4. Tam gen5 koşuları (kilit altında; kullanıcı cfg'si, surfaceLoad yerine yüzey STEP'ten = aynı 224 908 üçgen; ikili `wp12/pm_wp12` = a758195)

| koşu | sonuç | geçiş | süre (2 çekirdek) |
|---|---|---|---|
| walls 3, BL, tetThreads 1 (`wp12/w3_t1`) | **mesh valid, all quality limits met**; TOPOCHECK gecti; non-ortho max 70.00, skewness 3.795 | 2 (geçiş 1 yerel onarımdan sonra 6 hücre sınır dışı → AUTO-BL inceltme, puan 0, tutuldu) | 815 s (prototip f2: 3 geçiş, 1331 s) |
| walls 3, BL, tetThreads 20 (`wp12/w3_t20`) | **mesh valid, some cells exceed the quality limits**: non-ortho max 70.87 (> 70: 2 yüz, 3 hücre); negatif hacim 0, TOPOCHECK gecti | 2 (geçiş 1 puanı 1000001020: açık hücre + 1 geçersiz yüz → AUTO-BL inceltme, puan 3, tutuldu) | 641 s |

Kayıt (`w3_t1`): `yuzey_mikro = {..., "kapak_ucgeni": 4, "bolunen_kapak": 4, "cokertilen_kapak": 0, "kalan_kapak": 0, "mod": "first",
"tur": 1, "dik_ucgen_kalan": 0, "tutulan": "temiz"}`; `[BL] note` yok (dik üçgen kalmadı). Her iki koşuda kapak noktaları temiz:
tetThreads 20'deki marjinal sınır aşımı kapak bölgesinde değil (kaba yerinde arama: en kötü yüzler x ≈ 302, 917–973 —
plan Y6 / WP9'daki ayrı BL birleşim / dar yüz ucu sınıfı); HXT çok iş parçacığında tekrarlanamaz. Kapı ölçütü
(plan §5.2: tetThreads 20'de de "all quality limits met") bu koşuda sağlanmadı; ikinci koşu sağladı:

### 4.1 İkinci tetThreads 20 koşusu (`wp12/w3_t20b`, aynı ikili / cfg)
**mesh valid, all quality limits met** (572 s; geçiş 1: 2 hücre sınır dışı → AUTO-BL inceltme puan 0; non-ortho max 69.99).
Özet tetThreads 20: 2 koşunun 2'si geçerli (plan §4 risk tablosundaki ölçüt), 1'i tüm sınırlar içinde; kalan marjinal aşım
kapak dışı, HXT tekrarlanamazlığından. tetThreads 1: kesin, tüm sınırlar içinde.

## 5. Kalan riskler / açık

* **Sınıf B**: mikro özellikli yüzeylerde varsayılan çıktı değişir (ilk geçişte temizlik). Geri dönüş `surfaceCleanup onFail`
  (kapaksız yüzeyde v33 ile bayt eşit; kapaklı yüzeyde v33.1 kapak tespitiyle v33 akışı — v33'te kapak hiç yoktu, bayt eşitliği
  orada tanım gereği yok) ya da `off`.
* Periyodik: `applyMergesToGmsh` bir turda periyodik varlığa dokunan tek bir birleştirme varsa turun tamamını reddeder (v32'den
  beri). Katmansız periyodik vakada (swirler sektörü) mikro özellik periyodik yüzdeyse temizlik raporla reddedilir; kapağın
  kendi yüzü periyodikse yalnız rapor (WP6).
* Uca yakın kapak çökertmesi yüz düğümünü ≤ 0.1 |ab| taşır (kabul kuralları dönme ≤ 60° vb. korur); gen5'te hiç gerekmedi.
* `[SURF] WARNING` (dik üçgen) yalnız `first`'te; temiz yüzeyde 0 bulunduğu REG-A / kutu_300k / swirler ile doğrulandı, ama başka
  bir müşteri yüzeyinde kapak dışı bir "dik üçgen" yalnız uyarı üretir (log değişir, ağ değişmez).
* WP4 aynı AUTO-SURF puan bloğuna (`topoPen`) dokunuyor: birleştirmede çakışma beklenir; bu dalda blok yalnız `onFail`'de çalışır.
* WP5'in araçları (`tools/yuzey_kapak_tara.py`, `kabul_kapak_vaka.py`) bu dala kopyalanmadı (WP5 dalından birleşecek); vaka
  doğrudan WP5 worktree'sinden kullanıldı.
* Gmsh `getClosestPoint` MinGW'de aynı noktayı vermezse δ farklı olur; eşikler (δ ≤ 1e-3 |ab|, kapakta δ/|ab| ≈ 1e-4) bol paylı.
