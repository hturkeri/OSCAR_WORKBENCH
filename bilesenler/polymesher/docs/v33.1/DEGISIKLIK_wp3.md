# WP3 — Dual güvenlik ağı: yansıyan kenar bölmesinde dejenere parça reddi (K3)

Dal `fix/gen5-wp3` (taban 8630428). Push yok. Plan: `/home/claude/gen5/plan/MIMAR_PLANI.md` §2.4, §3 WP3.

## 1. Yeniden üretim (adım 1)

`PM_WP3DIAG` geçici tanı kodu (commit edilmedi; yama `/home/claude/gen5/wp3/diag_patch.diff`) ile her kabul edilen
bölmenin iki parçasının hacmi (bitmiş dualde, CHECK ile aynı `faceGeom`), yüz sayısı ve yelpazesi yazdırıldı.

* gen5 walls 3 **katmansız** (kullanıcının `surface.pmsurf`'ü, temizliksiz; `/home/claude/gen5/wp3/nobl`): 2453 bölmeden
  9'u dejenere. İki aile:
  * **mikro kenar (609.456, ±96.45, 7.245)**: "ortak kanat üçgeni" dalı (`xp == am && xm == ap`, yelpaze = tek iç üçgen
    (a, ap, am)), ikinci grup **tek tet**; parça V = −2.4e-7 … 2.3e-10 (komşu ~1): ters / sıfır.
  * **kapak taban düğümü (745.077, ±96.4466, 2.027) ve (645.04, ±96.4466, 6.376)**: yol dalı (`xp == xm`), 5–6 tetli köşe;
    bir parça ters (V −0.035 … −1.3e-4). Kapak tepe düğümü (745.077, ±95.406) bölmeleri sağlıklı (V/ref 0.012–0.026).
* WP5 `mikro_kose_bl_yok` (230 tet): kapak tetinin (kapak üçgeni + karşı üçgen, iki sınır yüzlü yassı tet) üç köşesi de
  bölünüyor, her birinde ikinci grup bu tek tet; v33'te 2 yüzlü hücre (`cift_yuz=1`) + negatif hacim 1.
* Kapak tepe düğümündeki 2 yüzlü hücre (BL'li r1, geçiş 3) aynı yapı: parça yalnız kapak tetinin köşesi.

## 2. Ne değişti (dosya:satır, dal ucu)

| Yer | Değişiklik |
|---|---|
| `pm_dual.hpp` 1956–1990 (yeni bölüm 8) | `kSplitPieceRelVol = 1e-6`, `closedCellVolume`, `splitPieceDegenerate` (kural: yüz < 4 / aynı nokta kümeli iki yüz / V ≤ 1e-6 × ref ya da ters / NaN) |
| `polyMesher.cpp` 2450–2475 | `struct DualGuard`; eski `buildDual` gövdesi → `buildDualOnce(..., DualGuard*)` |
| `polyMesher.cpp` 2583–2595, 2928–2943 | yeniden kurulumda sınır üçgeni merkezleri / özellik kenarı ortaları / köşe noktaları ilk kurulumdan (CAD `closestPoint` yeniden çağrılmaz) |
| `polyMesher.cpp` 2993 | `decide`: reddedilen köşe bölünmez |
| `polyMesher.cpp` 3645–3705 | `dualDegenerateSplitsOf` (şablon: DualOut ya da PolyMesh), `dualDegenerateSplits`: bölünmüş her hücrenin iki parçası, seri, salt okuma |
| `polyMesher.cpp` 3707–3760 | yeni `buildDual` sarmalayıcısı (aynı imza + `preRefuse`): bir kez kur → denetle → dejenere varsa reddet ve yeniden kur (en çok 2 ek tur); log satırı yalnız ret varsa |
| `polyMesher.cpp` 11957–12050 | POLY: onarım döngüsü (α gevşetme) bittikten sonra aynı denetim; dejenere olan parça varsa dual (gevşetilmiş α ile) reddederek yeniden kurulur, onarım tekrarlanır (en çok 2 tur) |
| `polyMesher.cpp` 13690–13703 | kayıt `"dual": {"reddedilen_bolme", "kalan_dejenere_parca", "gecis", "konum"}` — yalnız ret varsa |
| `tests/cpp/dual_tests.cpp` bölüm P | 34 yeni denetim (225/225): yarım küp, 1e-9 dilim, 1e-3 ince parça, ters parça, 2 yüzlü hücre, aynı nokta kümeli yüz, NaN, gen5'te ölçülen değerler; m / mm / km ölçek bağımsızlığı |
| `tests/test_dual_guard.py` | uçtan uca (WP5 `mikro_kose_bl_yok`): ret satırı, negatif hacim 0, `cift_yuz=0`, hücre başına ≥ 4 yüz; `PM_TEST_HOOKS=1 PM_DUAL_GUARD=0` ile v33 sonucu (2 yüzlü hücre); 1 / 2 iş parçacığı bayt eşit. WP5 dosyaları yoksa atlanır |
| `docs/tet_poly_donusum.md` §2a, §13.9 | kural, uygulama, marj, ölçümler, sınırlar |

Test kancası: `PM_TEST_HOOKS=1 PM_DUAL_GUARD=0` ağı kapatır (yalnız karşılaştırma).
Log (yalnız ret olduğunda): `    [DUAL] reflex splits refused (degenerate piece): N at (x, y, z) ...` ve
`    [DUAL] N reflex split(s) with a piece made degenerate by the repair: built again without them`.

Tasarım kararı: plan "decide sonunda tet hacim payı" önermişti. Kapak taban düğümünde tet payı (1.5e-4) ile dual parça
hacmi (−0.035) arasında 240× fark var; parçanın gerçek hacmi ancak yüzler kurulunca bilinir. Bu yüzden karar bitmiş
dual üzerinde (CHECK ile aynı geometri) verilir, ret olursa dual yeniden kurulur. Dejenere parçasız ağda ek iş yalnız
okuma (bölünmüş hücrelere değen yüzlerin geometrisi; gen5'te < 0.1 s) → sınıf A. Ret olduğunda ek maliyet bir dual
kurulumu (izdüşümsüz; gen5 katmansız: buildDual 20.7 s → 27.2 s, 2 çağrı, 2 iş parçacığı, yüklü makine). Onarım sonrası ret olursa CAD izdüşümleri yeniden
yapılır (yalnız kusurlu ağda).

## 3. Doğrulama

| Ölçüt | Sonuç |
|---|---|
| REG-A (9 vaka × nt 1, 2; ref `/home/claude/pm_v33`) | 18/18 OZDES, "SONUC: fark yok" (rega1, ilk sürüm); son ikiliyle 16/18 + kama_aralik boş makinede 2 × "fark yok". Son ikiliyle tekrarlarda yalnız `kama_aralik` ara ara farklı: fark TET aşamasında (`[CAPTRANS] tohum aday_denetimi tet=2971` ↔ `2972`), POLY'den önce; **v33 kendisi** yük altında aynı şekilde değişiyor (pm_v33 25 koşunun 2'sinde 2972; rega3'te nt=2'de ref 2972 / yeni 2971). Plan R10 / WP8 konusu, bu değişiklikle ilgisiz. Diğer 16 satır her seferinde OZDES |
| kutu_300k, swirler_255k (nt=2) | OZDES, "fark yok" (son ikili) |
| Reddedilen bölme, regresyon + swirler + kutu_300k | 0 (log / kayıt bayt eşit). Ölçülen en küçük sağlıklı parça V/ref: swirler 0.072 (1649 bölme), basamak 0.40, l_kanal 0.42 (keskin_kama, kama_aralik, kutu_silindir: bölme yok) — eşik 1e-6 ile ≥ 4 basamak marj |
| İş parçacığından bağımsızlık (ret olan vaka) | mikro_kose_bl_yok nt 1 ↔ 2: polyMesh bayt eşit (kayıtta yalnız süreler) |
| (ii) gen5 walls 3 katmansız, temizliksiz (`nobl`, nt 2) | v33/taban: negatif hacim 3, ters piramit 55, açıklık 0.99, > 70° 49 yüz, max 100.7 → WP3: **9 bölme reddedildi; negatif hacim 0, < 4 yüzlü hücre 0, `cift_yuz` 0, açıklık 1.8e-16**; ters piramit 27, > 70° 28 yüz (max 105.9). Sonuç yine `MESH INVALID` (ters piramit) |
| WP5 mikro_kose_bl_yok | v33: negatif hacim 1, `cift_yuz=1` (2 yüzlü hücre), ters piramit 6 → WP3: 2 ret, negatif hacim 0, `cift_yuz=0`, ters piramit 8 (`MESH INVALID`) |
| WP5 mikro_kose (BL) | geçiş 1'de 2 ret; AUTO-SURF geçiş 2: `mesh valid, all quality limits met` (taban ile aynı son) |
| gen5 walls 3 BL'li, tetThreads 1, geçiş 1 (ham kapaklı yüzey; `/home/claude/gen5/wp3/bl1`, kilitle) | 4 ret (kapak taban düğümleri 745 / 645 ±96.45) + onarım sonrası 1 ret (609.456, −96.45: gevşetmeyle dejenere olan mikro kenar parçası), dual yeniden kuruldu. POLY(çekirdek) sonunda: **< 4 yüzlü hücre 0, 2 yüzlü / aynı nokta kümeli hücre yok**; kalan: bölünmeden kalan iki kapak taban hücresi ters (V −0.010, −0.0045; V1 + V2 zaten < 0), 609.58 ±96.06'da 2 açık hücre (açıklık 0.99, biri V −6.8e-7) — bunlar dual denetiminden **sonra**, POLY'nin kısa yüz çökertmesinde (`collapseTinyBadFaces`) oluşuyor (onarım sonrası denetim ikinci turda temiz). Geçiş 1 yine başarısız (open cells, AUTO-SURF geçiş 2'ye geçiyor; temizlenmiş yüzeyli geçiş koşulmadı) |
| tests/cpp | 12 test programı, hepsi geçti (dual_tests 225/225) |
| pytest (PyQt5 isteyen 7 dosya hariç; `./polyMesher` = pm_new, WP5 dosyaları geçici kopyalı) | 297 geçti, 23 atlandı, 4 kaldı: `test_yuzey_alani.py` — `run/kutu.cfg`, `run/sec.cfg` depoda yok (FileNotFoundError; ikiliden bağımsız, ön koşul eksik). `test_dual_guard.py` 3/3 |
| MinGW `x86_64-w64-mingw32-g++-posix -fsyntax-only` | polyMesher.cpp ve dual_tests.cpp temiz |

## 4. Kalan riskler / açıklar

1. **Ağ geçerliliği sağlamaz**: reddedilen kapak taban hücresi bölünmeden 270° sarar, içbükeydir; yüz piramitleri
   negatif kalır (gen5 katmansız 27, mikro_kose 8) → CHECK yine geçersiz. Bazı kapak taban hücrelerinde bölünmemiş
   hacim de negatif (V1 + V2 < 0); katmansız yolda sonraki aşamalar düzeltti, BL'li geçiş 1'de POLY sonunda
   kalabiliyor (bkz. BL satırı). Kapağı yalnız K1 (yüzey hijyeni, WP1/WP2) giderir; K3 yalnız sıfır kalınlıklı / 2
   yüzlü / ters parça üretilmesini engeller. Alternatif bölme yüzeyi arama yapılmadı.
2. Eşik 1e-6 seçildi (plan 1e-9 önermişti): gen5'te mikro kenar parçası 4.1e-10 / 7e-10 (1e-9'un hemen altı) ve
   2.2e-6 (yakalanmıyor; pozitif, CHECK'ten geçiyor) ölçüldü. 1e-9 bir parçayı kaçırırdı.
3. Onarım sonrası denetim ret bulursa dual gevşetilmiş α ile yeniden kurulur (α sıfırlanmaz) ve CAD izdüşümleri
   yeniden yapılır: yalnız kusurlu ağlarda, deterministik.
4. Kayıt `dual` alanı son kurulan POLY'ye aittir (`gecis` ile); AUTO-BL / AUTO-SURF daha önceki bir geçişi geri
   yüklerse o geçişin sayısı değil son kurulanınki yazılır.
5. BL'li gen5 geçiş 1'de mikro kenar noktasında (609.58, ±96.06) açık hücreler POLY kısa yüz çökertmesinde doğuyor
   (dual denetiminden sonra); çökertmenin hücreyi açmasını engelleyen bir kapı ayrı iş (WP4 / POLY).
6. Bölünmemiş (bölme ürünü olmayan) küçük hücreler (gen5 BL geçiş 1: 609.53'te 4 yüzlü V 5e-11 hücreler) WP3 kapsamı
   dışında (K4 / WP4 raporu).
7. Yan gözlem: mikro_kose BL geçiş 1'de AUTO-BL yerel onarımı 230 tetlik ağda 80 s sürdü (margin stage; taban ikilide
   aynı geçişte geri alınıp kısa sürmüştü). Geçiş zaten atılıyor; yerel onarımın küçük ağdaki maliyeti ayrıca bakılmalı.
