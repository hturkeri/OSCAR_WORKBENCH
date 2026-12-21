# DEGISIKLIK_planar — PLANAR aşaması hızlandırma (dal `opt/planar`, taban 0cea563 = v32.1)

Hedef: PLANAR (duvar süresinin %23–35'i) — özellikle 24 çekirdekte baskın olan **seri** kalıntılar (Amdahl: tahmini
24 çekirdek süresinin ~%61'i). Bütün değişiklikler **sınıf A**: varsayılan çıktı bayt bayt aynı, iş parçacığı
sayısından bağımsız. Varsayılan günlük değişmedi; yalnız `diagnostics full` / `PM_PROF=2` (yeni `[PLANARDIAG]`
satırları) ve `PM_PROF` / `PM_DIAG` tanı satırları değişti.

Commit'ler: `ef8504b` (R1a izleyici), `d2ac09b` (R5/R9/PM_PROF self_seri), `21eb312` (R1/R3/R4/R5/R6/R7 PLANAR),
`576e989` (geçici kopyalar, dokümanlar), `63ecdb0` (R4 bellek düzeltmesi), son commit (bu dosya + ölçümler).

## 1. Ne değişti, nerede

Satır numaraları son commit'e göredir.

### R1 — seri bölümler kaldırıldı
- **`QualityTracker::update` → `updateParallel`** (`polyMesher.cpp:3963`, yardımcı `claimAscending` `:3861`,
  çağrı `:4031`): ≥ 2000 taşınan noktada hücre / yüz / geometri yüzü / hücre2 kümeleri blok blok, atomik
  değiş-tokuşla (`__atomic_exchange_n`; GCC yerleşiği, MinGW'de var) işaretlenir; birden çok iş parçacığında az öğe
  → `parallelSort`, çok öğe → damgalardan indeks sırasıyla sayım + ofset + doldurma (kopya yok). Bayrak sayaçları,
  `negVol`, `nBadCells` blok tamsayı toplamları (`countFaces` / `countCells`); `seen`, `oqDirty` blok blok.
  Tüketicilerin hepsi öğe başına çalışır (taranan: `touchUpdated` tek kullanıcı), liste sırası sonucu değiştirmez.
  1 iş parçacığında aynı yapı seri döngüyle (ilk ziyaret sırası) çalışır — `PM_PROF`'un 1 iş parçacığı ölçümü
  böylece bu işi paralel bölge olarak görür. `orthoCells` `oqStale` temizliğini paralel döngüye aldı.
- **`planarMove`** (`pm_planarhost.hpp`): dokunulan yüz / hücre listeleri (`touchAdd` `:350`, sayım + ofset +
  doldurma), referans işaretlerinin temizliği kopyalama döngülerinde, geçiş sonrası taşınan / başlangıç listeleri
  (`:842`), `fixed` / `needC` / korunan nokta sayaçları paralel.
- **`planarSplit`**: nokta → yüz listesi izleyiciden devralınır (`:1472`, `:1480`; iki seri tam geçiş yerine) ve
  ilk turun kesimlerinden sonra bırakılır (`:1792`); `todo`, `tetTarget`, yama boyları, kopya-anahtar toplama,
  `SplitCheck::update`'in geri alınan yüz taraması (`:1228`) ve muhasebe (`:2081`) blok blok, sonuç listeleri blok
  sırasıyla (= seri döngünün sırası).

### R3 — eldeki değerlerin yeniden kullanımı
- c1'in (`planarCount`, taşımadan sonra) yüz başına W / flatness / açı dizileri kesmeye verilir
  (`planarCount(..., flOut, anOut)`, `planarFaces` `:2243`). Kesilemeyecek yüzlerin (todo + periyodik eşleri
  dışındakiler) payı hemen toplanır (`:1506`), adayların değerleri saklanır, muhasebe yalnız parçaları ölçer. Sonuç:
  aşama sonundaki tam `planarCount` (c2) ve muhasebedeki bütün yüzlerin W ölçümü kalktı; kesme yoksa c2 = c1.
  `PM_VERIFY`: `planarCount(sonuç)` ile bit bit karşılaştırma.
- Yapılmadı: `SplitCheck` 0. turunun izleyiciden tohumlanması — izleyici dizileri yuva (slot) düzenine
  taşınmalı; ya bütün izleyici kesme boyunca canlı tutulur (tepe bellek: parçalı ağ + izleyici, büyük ağda GB'lar)
  ya da diziler yerinde, sondan başa kaydırılır (seri O(yüz) bellek trafiği; 24 çekirdekte kazandırdığı paralel
  işten fazla). Kesme hazırlığından önce dönen c0 / c1 ölçümleri de kaldı (flatness / açı yalnız ölçülerek
  bulunur; yüzlerin ~%60'ı taşınan noktalara değiyor, saklamak 16 B/yüz bellek ister).

### R4 — taramalar arasında artımlı etkin küme ve sayım
- İlk taramadan sonra etkin küme = eski küme + W'si W0'dan farklı yüzlerin taşınabilir köşeleri üzerinde aynı
  sınama (`:578`). Aday sayısı önce sayılır; nokta sayısının üçte birini aşarsa eski tam tarama. Tolerans üstü sayısı
  dokunulan yüzlerde `needsWork(W) - needsWork(W0)` farkıyla (`:945`). `PM_VERIFY` her taramada iki tam taramayla
  karşılaştırır. `PM_DIAG` tarama satırı "(incremental)" / "(full scan)" yazar.

### R5 — yanlış paylaşım
- `PassScratch` (`pm_planarhost.hpp:517`) ve `QualityOptimizer::Scratch` (`polyMesher.cpp:4551`) `alignas(64)`.
- `forBlocks` içinde iş parçacığı başına listeler yerel vektörde kurulup sonra takılır: `planarCount` kısmi
  sonuçları, etkin liste, `forAscending`, `hitsAscending`, izleyici `sync` / `setLimits`, `buildTileScheduleCells`,
  `tileOrder`.

### R6 — `stamp(nP)` (iş parçacığı başına)
- `cvList` kurulumu hücre başına sırala + tekilleştir (`pm_planarhost.hpp:249`); hücre içi sıra yalnız en küçük
  uzaklığa ve karo çizelgesine girer (ikisi de sıradan bağımsız; `PM_VERIFY` karo çizelgesini karşılaştırır).
  24 iş parçacığı ve 60–80 M noktada ~6–8 GB geçici bellek kalkar.

### R7 — kısmen
- `planarPieceRuns` (`:2267`): seri `std::map<vector<int>,int>` yerine (hash, indeks) çiftlerinin paralel
  sıralaması + paralel arama; eşit anahtarda sonuncusu (haritanın ataması). `pieceKey` muhasebede blok blok kurulur.
- Yapılmadı: (a) parçalı ağın onarım turlarında bir kez kurulması — `SplitCheck`, geri alma kararları ve
  kopya-anahtar denetimi turun ağının yüz indeksleriyle (`qm.badFace[g]`, `cm.owner[g]`, `cm.faces[g]`) çalışıyor;
  hepsinin yuva düzenine taşınması bu turun riski içinde değildi (ölçülen: kutu_300k'da 2 tur, ağ kurulumu toplam
  0,08 s / 1 iş p.). (b) `pieceKey` yerine yüz permütasyonu: anahtar AUTOREPAIR / `renumberCells` / yazıcılar
  boyunca sağlam; permütasyonun bütün bu yollardan geçirilmesi gerekir ("straightforward" değil).

### R9 ilk adım — eğriliğin kaynağı (tanı)
- `warpDiag` (`polyMesher.cpp:8343`), `ffDiag` işaretlerinde: `[PLANARDIAG] <işaret> yuz= tolerans= ustu= ic_ustu=
  sinir_ustu= en_kotu=`. Yalnız `diagnostics full` ya da `PM_PROF=2`; **`PM_PROF=1` ile değil** (görevde "PM_PROF"
  yazıyordu: `PM_PROF=1`'in aşama süreleri karşılaştırılabilir kalsın diye seviye 2'ye bağlandı; her çağrı bir tam
  W ölçümü). Örnek (keskin_kama): dual 1572 → temizlik 1559 → optimize 1559 → orto-polish 1684 → PLANAR girişi 1681.

### Ölçüm aracı
- `PM_PROF`: her zamanlayıcının kendi süresinin paralel bölge dışında kalan kısmı (`self_seri`,
  `pm_blhost.hpp:158`, `polyMesher.cpp:380/489/606`). `amdahl.py` etkilenmez.

### Dokümanlar
- `docs/paralel_asamalar.md` PLANAR tablosu (3 satır), `docs/performans_kalite_duzlem.md` §3.11,
  `docs/duzlem_yuzler.md` §4 (`[PLANARDIAG]`).

## 2. Ölçümler (2 çekirdek, 7 GB, 4 ajan aynı anda — gürültülü; duvar / CPU oranı koşudan koşuya 1,0–2,0)

### 2.1 Seri pay (`PM_PROF=1 PM_THREADS=1`, `tools/amdahl.py --n 24`)

| vaka (tekrar) | ikili | PLANAR W s | CPU s | P s | S s | S / W | T(24) tahmini s | hızlanma |
|---|---|---|---|---|---|---|---|---|
| kutu_300k (1, yüklü) | ref | 18.00 | 12.01 | 16.65 | 1.35 | %7,5 | 2.0 | 8,8x |
| kutu_300k (1, yüklü) | yeni | 17.49 | 11.58 | 16.86 | 0.62 | %3,5 | 1.3 | 13,2x |
| kutu_300k (2, temiz: W ≈ CPU) | ref | 11.71 | 11.54 | 10.85 | 0.87 | %7,4 | 1.3 | 8,9x |
| kutu_300k (2, temiz) | yeni | 11.74 | 11.62 | 11.38 | 0.36 | %3,1 | 0.8 | 14,0x |
| swirler_255k (1, yüklü) | ref | 24.08 | 12.14 | 22.33 | 1.75 | %7,3 | 2.7 | 9,0x |
| swirler_255k (1, yüklü) | yeni | 24.15 | 11.92 | 23.40 | 0.74 | %3,1 | 1.7 | 14,0x |

Önceki (r3, kutu_300k) iki koşu da aynı yönde: S 1,73 / 1,36 → 0,69 / 0,58 s.

Alt zamanlayıcılar (kutu_300k, temiz koşu, s; yeni ikilide `self_seri`):

| zamanlayıcı | ref | yeni | yeni self_seri |
|---|---|---|---|
| point motion | 8.78 | 9.35 | 0.18 |
| tile colouring | 0.30 | 0.32 | 0.03 |
| split: preparation | 0.067 | 0.028 | 0.012 |
| split: quality of the cut mesh (4) | 1.04 | 1.14 | 0.05 |
| split: bookkeeping | 0.290 | 0.017 | 0.000 |
| splitting (toplam) | 1.61 | 1.40 | |

Nokta taşımanın evreleri (`PM_DIAG`, kutu_300k, 1 iş p., CPU s; ref → yeni): update 3,56 → 3,76 (paralel bölge
dışı duvar 0,40 → 0,02 s), active 0,31 → 0,36, count 0,06 → 0,07, after-pass 0,03 → 0,03 (yüklü koşu).
Nokta taşımanın kalan seri kısmı (~0,2–0,3 s): `violations` uygulama sırası ve geri koyma (neden muhasebesi sıraya
bağlı), `planesAround` toplama, büyük dizilerin sıfırlanması / ilk referans kopyası, sondaki `T.make()`'in seri
kayan nokta toplamları (sıra korunmalı).

### 2.2 Duvar süreleri, 1 ve 2 iş parçacığı (`perf_karsilastir.py`, bayt karşılaştırmasıyla)

Tek koşu (swirler) / iki tekrarın en küçük duvarlı koşusu (kutu_300k); aşama sütunları o koşudan. Diğer ajanların
yükü yüzünden aşamalar arası oynama ±%40 (ör. aynı koşuda SURFACE 3,52 / 2,12 s) — PLANAR'daki fark bu gürültünün
içindedir; tutarlı ölçü bölüm 2.1'deki CPU ve S'dir.

| vaka | iş p. | ikili | duvar s | CPU s | tepe RSS MB | POLYQUALITY s | PLANAR s | dosyalar |
|---|---|---|---|---|---|---|---|---|
| kutu_300k | 1 | ref | 43.95..55.20 | 36.35..36.88 | 760 | 4.97 | 12.07 | |
| kutu_300k | 1 | yeni | 45.27..48.62 | 34.63..35.52 | 762 | 6.96 | 14.52 | özdeş |
| kutu_300k | 2 | ref | 40.08..40.78 | 40.74..40.89 | 784 | 5.25 | 14.35 | |
| kutu_300k | 2 | yeni | 35.34..67.59 | 37.76..40.71 | 762 | 5.14 | 10.04 | özdeş |
| swirler_255k | 1 | ref | 74.94 | 42.77 | 649 | 14.39 | 19.56 | |
| swirler_255k | 1 | yeni | 62.34 | 42.30 | 642 | 11.62 | 17.73 | özdeş |
| swirler_255k | 2 | ref | 71.76 | 49.42 | 668 | 16.18 | 21.66 | |
| swirler_255k | 2 | yeni | 74.48 | 50.05 | 659 | 15.76 | 21.65 | özdeş |
| swirler_255k (ara ikili r4) | 2 | ref / yeni | 130.5 / 115.8 | 52.0 / 50.3 | 672 / 704 | 25.3 / 23.3 | 39.3 / 30.2 | özdeş |

2 iş parçacıklı koşularda `cpu ≈ duvar`: ikinci çekirdek çoğunlukla başka ajandaydı; 1 → 2 hızlanması bu makinede
ölçülemedi. PLANAR aşamasının CPU süresi (1 iş p., `PM_PROF` koşuları, 4'er koşu): ref 12,01 / 11,54 / 12,80 /
12,93 s (ort. 12,32), yeni 11,58 / 11,62 / 12,26 / 11,88 s (ort. 11,84; −%4).

### 2.3 24 çekirdek tahmini (TAHMİN, ölçüm değil)
- Temiz kutu_300k profili, `amdahl.py --n 24 --olcek 47.1` (13,8 M hücre, doğrusal): PLANAR T(24) **62 s → 39 s
  (−%37)**; hızlanma 8,9x → 14,0x. swirler_255k: 2,7 → 1,7 s (−%37).
- Varsayımlar: P/24 ideal (bellek bant genişliği, yük dengesizliği, OpenMP ek yükü yok sayıldı → iyimser); R5
  (yanlış paylaşım) ve R6'nın (24 × nP sıfırlama + 6–8 GB) kazancı bu makinede ölçülemez, tahmine girmedi.

### 2.4 Bellek
- Yığın tepe noktası (LD_PRELOAD sayacı, belirlenimci; `/home/claude/scratch/heapprof/hp.c`): kutu_silindir 1 iş p.
  ref 80,4 MB → yeni 80,7 MB; 2 iş p. 80,3 → 80,0 MB (R6). Ara sürümde etkin küme kopyaları tepeyi 86,2 MB'a
  çıkarmıştı; `63ecdb0` ile giderildi.
- RSS (`tepe_MB`): kutu_300k ref 757 / 777 / 762 / 766, yeni 763 / 770 / 776 / 773 MB; swirler ref 638 / 653
  (aynı ikili, iki koşu: POLYQUALITY tepesi 612 / 652), yeni 696. RSS bu makinede koşudan koşuya ±40 MB oynuyor
  (aynı ikili ve girdiyle); belirlenimci yığın sayacı farkı göstermiyor. Sahibin makinesinde `PM_MEM=1` ile bakılmalı.

## 3. Doğrulama

- Zorunlu küme (kutu_silindir, keskin_kama, kama_aralik, aralik_1x, basamak, boru; 1 ve 2 iş p.): **SONUC: fark yok**
  (12/12 özdeş; son ikili).
- Periyodik (a18, a30, d_shear40, e_rotx, f_pie, g_layface, h_layercyc, c_kink, d_cutcyl, g_boibody; 1 ve 2 iş p.):
  20/20 özdeş.
- Kod yolları (`--ayar`, kutu_silindir + keskin_kama, 1 ve 2 iş p.): `planarColoring off`, `planarTetSplit on`,
  `planarStrict on`, `planarSplit off` (c2 = c1 yolu), `planarSweeps 0` (izleyicisiz kesme yolu): 20/20 özdeş.
- `PM_VERIFY=1` (kutu_silindir 2 iş p., a30 periyodik 2 iş p.): artımlı etkin küme / sayım, kesme sonrası sayımlar,
  `SplitCheck`, ortogonal kalite, karo çizelgesi denetimleri hatasız.
- Bench: kutu_300k 1 ve 2 iş p. ve swirler_255k 1 ve 2 iş p.: özdeş (bölüm 2.2).
- `diagnostics full`: ref'e göre yalnız `[PLANARDIAG]` satırları eklendi; ağ dosyaları özdeş, kayıt JSON'unda yalnız
  süreler farklı.
- Not: `kama_aralik` 2 iş p. bir koşuda farklı çıktı; `pm_base` ↔ `pm_base` de farklı çıkıyor (CAPTRANS tohum
  denetimi `tet=2971/2972`, `OMP_NUM_THREADS=2` ile Gmsh tarafı belirlenimsiz) — bu dalın değişikliği değil; tekrar
  koşuda özdeş.
- `pytest tests -q --ignore=tests/test_buyuk_mesh_gui.py`: 305 geçti, 78 atlandı, 6 hata (hepsi
  `tests/test_yuzey_olcum.py`: `ModuleNotFoundError: gmsh` — ortam); `test_buyuk_mesh_gui.py` toplanamadı (PyQt5
  yok — ortam). `tests/cpp/planar_tests.cpp` yalnız `pm_planar.hpp`'yi kullanır (değişmedi), koşulmadı.
- Windows: `x86_64-w64-mingw32-g++-posix -std=c++17 -fopenmp -fsyntax-only` hatasız (tam derleme / çalıştırma
  yapılmadı). OpenMP'siz derleme tabanda zaten kırık (`omp_get_max_threads`, `polyMesher.cpp:10560`; bu dalın değil).

## 4. Kalan riskler / notlar

- `__atomic_load_n` / `__atomic_exchange_n` (GCC yerleşikleri; projede zaten `__sync_bool_compare_and_swap` ve
  `__atomic_compare_exchange_n` kullanılıyor). MSVC ile derlenmez (hedef değil).
- `QualityTracker::update`'in liste sırası artık iş parçacığı sayısına bağlı (1: ilk ziyaret sırası, >1: artan).
  Bugünkü bütün tüketiciler sıradan bağımsız; ileride `updFaces` / `updCells` / `updCells2` / `oqDirty` sırasına
  bağlı bir kayan nokta toplamı eklenirse sınıf A bozulur (yorumda yazılı).
- 1 iş parçacığında nokta taşıma ~%0–6 yavaş olabilir (ayrı sayım geçişleri; gürültü düzeyinde). Paralel
  yapıyı 1 iş parçacığında da çalıştırmak `PM_PROF` ölçümünün doğru olması için seçildi.
- `[PLANARDIAG]` `PM_PROF=2`'ye bağlandı (görev "PM_PROF" diyordu) — gerekçe bölüm 1 R9.
- 24 çekirdek kazancı tahmindir; sahibin makinesinde `PM_PROF=1` ile `self_seri` ve `[PROF] PLANAR paralel_bolge_s`
  bakılmalı.
- Öneri (uygulanmadı): parçalı ağın tek kurulumu ve `SplitCheck` 0. turunun tohumlanması (R3/R7 kalanları);
  büyük ağda ölçüp karar verilmeli.
