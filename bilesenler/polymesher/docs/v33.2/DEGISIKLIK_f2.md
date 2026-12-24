# DEGISIKLIK_f2 — CAD yüz sınırı kararının tüketicilere bağlanması, `cadFeatures`, `[FEAT]` kesin sayacı

Dal `feat/f2` (taban `main` = v33.1 c651651; F1 `feat/f1` fe2203a birleştirildi). Plan: `/home/claude/feat/plan/PLAN.md` §2.3, §3 F2.
İkili (bu dosyadaki ölçümler): `/home/claude/feat/f2/pm_f2b` (Linux, `-O2 -fopenmp`). Çalışma dizini: `/home/claude/feat/f2/`.

## Ne değişti (satırlar `feat/f2` ağacına göre)

| Yer | Değişiklik |
|---|---|
| `polyMesher.cpp:170` (belge), `:1043` (`Config::cadFeatures`, varsayılan **on**), `:1267` (ayrıştırma) | `cadFeatures on \| off`; geçersiz değerde `cadFeatures: on \| off` hatası |
| `polyMesher.cpp:9924` `FeatState g_feat` | geçiş başına sayımlar (döngü başında sıfırlanır; `AutoBlPass1` ile saklanır / geri yüklenir: ilk geçiş geri gelince kayıt onun sayılarını yazar) |
| `polyMesher.cpp:9935` `featNoApply()` | test kancası `PM_TEST_HOOKS=1 PM_FEAT_NOAPPLY=1`: sınıflandırır ve sayar ama CAD kenarlarını hiçbir tüketiciye vermez (= v33.1 ağı; olumsuz denetim) |
| `polyMesher.cpp:11326`, `:11431-11458` (BL) | Karar **bir kez**, BL üreticisinden önce `B.sm.s` üzerinde (`classifyEdges(..., EdgeClassOptions{featureAngle, cadFeatures})`, eğri haritası boş). `nCad > 0` ise `featureKeys` → `bl::Params::featureEdges` (`nodeRing`); üretici bitince işaretçi null'lanır (B geçişler arası taşınıyor) |
| `polyMesher.cpp:12175` (`featureEdges cap`) | `cad` kenarları (tmOf ile) `blSplitEdges` = buildDual `extraFeature` listesine, sıralı / tekil |
| `polyMesher.cpp:12195` (katmansız / `layerMethod legacy`) | `tm.triInfo` sınır üçgenlerinden (sıralı) aynı `classifyEdges` → `cad` kenarları `extraFeature` (`featExtra`); `buildDualOnce :2720` **değişmedi**. Günlük: `[FEAT] katmansiz_yuzey kenar=… cad_siniri=… igne_korumasi=…` |
| `polyMesher.cpp:12238` (`featureEdges wall/union`) | ikinci `classifyEdges` çağrısı kaldırıldı; `wallEc` yeniden kullanılır, eğri kimlikleri yalnız günlük sayaçları için eklenir (sayaç anlamları F1 ile aynı: `nInteriorAngle` cad kenarını saymaz). `wallFeature[key] = e.feature` aynen (cad dahil) |
| `polyMesher.cpp:12304` + `pm_dual.hpp:1999` `pmd::cadFaceCrossing` | **Kesin sayaç**: buildDual'dan hemen sonra (mesh `base`'e geçmeden), dual'ın her sınır çokgeninin üçgen-merkezi köşelerinden CAD yüzleri; > 1 ise `asan`; ardışık iki üçgen arasındaki ortak kenar iğne korumasının dışarıda bıraktığı kenarsa `igne`, değilse `diger`. BL'de çekirdek sınırı (kapak) üzerinde sayılır (sektörler = duvar çokgenleri), katmansızda doğrudan duvar. DualGuard turlarında son tur geçerli |
| `polyMesher.cpp:12414` | `[FEAT] cad_siniri duvar_yuzu=N cad_ozellik_kenari=K igne_korumasi=M asan_yuz=A (igne=A1 diger=A2)`; `A2 > 0` ise `WARNING: [FEAT] …` (ilk 4 çokgen merkezi). Yalnız `cad + igne > 0` iken |
| `[SURF] ozellik_kenari …` | sonuna ` cad_siniri=K igne_korumasi=M` (yalnız olay varken) |
| `polyMesher.cpp:14119`, `:14163` (kayıt) | `"cad_ozellik": {"kenar", "igne", "duvar_yuzu", "asan_yuz", "asan_igne", "asan_diger", "igne_noktalari": [[x,y,z],…ilk 32]}` — iğne kenarlarının orta noktaları, **CAD biriminde** (`scale` öncesi; F4 aracı böyle okur). Ayarlarda `"cadFeatures": true/false` yalnız `off` iken ya da olay varken |
| `pm_bl.hpp:1390`, `:2436-2442` | `bl::Params::featureEdges` (sıralı `edgeKey`, sahip değil); `nodeRing`: `feat = eski kural ∨ listede` (null: v33.1). VEYA anlamı bilinçli: liste yalnız `nCad > 0` iken verilir; iki açı hesabının (yüzey üçgen normali / `S.inward`) eşik üstü kararsızlığı v33.1 kenarlarını hiç düşürmez |
| `pmgui/run_log.py` `feature_edge_text` | `cad_siniri` varsa "CAD yüz sınırı: K kenar özellik oldu, iğne koruması M kenar" eki (ayrıştırıcı ek alanı zaten yutuyordu) |
| `tools/perf_karsilastir.py` | `YENI_ANAHTAR`'a `cadFeatures` (`--yeni-ayar "cadFeatures off"` ile karşılaştırma) |
| testler | `bl_gen_tests` v33.2 bölümü (6 denetim: liste ile seam düğümü başına +1 sektör = +3 hücre, listesiz = v33.1, yalnız keskin kenar listesi etkisiz, nt1 = nt2, sütunlar bayt eşit); `dual_tests` v33.2 bölümü (8 denetim: düz duvar iki CAD yüzü — dikiş özellik değil → 5 aşan / hepsi `diger`; özellik → 0 aşan, +5 çokgen; iğne anahtarları → hepsi `igne`; karışık → `diger`; yüz −1 yok sayılır); `test_run_log.py` (cad alanlı satır) |

Değişmeyenler (plan §2.3, doğrulandı): PLANAR / edgeMerge / smallFace / collapse, `pm_blhost` duvar düzeyi izdüşümü, `pm_dualhost` nokta koruması, `buildDualOnce` açı satırı.

## Doğrulama

| Ölçüt | Komut / yer | Sonuç |
|---|---|---|
| REG-A 9 vaka, nt 1,2, **on** (varsayılan) | `perf_karsilastir --ref pm_v331 $(cat /home/claude/feat/f2/rega_args) --is-parcacigi 1,2` → `rega_on.log` | **SONUC: fark yok** (günlük + kayıt dahil; yeni satır / alan yok) |
| REG-A, nt 1,2, **off** | aynı + `--yeni-ayar "cadFeatures off"` → `rega_off.log` | **fark yok** |
| Kabul varyantları (46 cfg, swirler_* hariç), nt 1, on | `var_on_0{0..3}.log` | fark yok; **yalnız `mikro_kose*` (5 cfg) farklı** = beklenen sınıf B (4 kenar, `asan_diger=0`, valid) |
| Aynı, off | `var_off_0{0..3}.log` | **fark yok** (mikro_kose dahil) |
| kutu_300k nt 2, on / off | `k300.log`, `k300_off.log` | ikisi de **OZDES** |
| swirler_255k off (nt 2, kilitle) | `sw_off.log` | **fark yok** |
| swirler_255k on (nt 2, kilitle) | `sw/on/run.log` | `mesh valid, all quality limits met`; cad 2183, iğne 0, `asan_diger=0`; non-ortho 66.64 (≤ 68), skewness 3.721 (≤ 3.9), hacim oranı > 20 yüz 50 (≤ 56), hücre 261 267 (+%2.6), BL katmansiz 0, sıkıştırılan 85 / sonlandırılan 0 (ref ile aynı). polyMesh **prototip `sw_0` ile bayt eşit** |
| Mini vaka (deney `dikis`), mod matrisi | `dikis/matris.sh` → `dikis/m1/*` | BL, katmansız, cap, wall, layerCellCheck on, layerSectorSplit on, legacy: hepsi `asan_yuz=0 diger=0`, valid; nt1 = nt2 bayt eşit (BL ve katmansız); BL union çıktısı **prototip `b_new` ile bayt eşit**; off ve kanca çıktıları **v33.1 (`b_ref`, `n_ref`) ile bayt eşit** |
| F3 `cad_dikis{,_first,_ar,_bl_yok,_bl_yok_first}` + cap / wall / cellcheck / legacy | `f3/*/run.log` | hepsi `cad=137 igne=11 asan=12 (igne=12 diger=0)`, valid; nt1 = nt2 bayt eşit (5 cfg); F3 pytest `PM_FEAT_EXPECT=v332`: 5 passed |
| BL kısmi (katmanlı / katmansız yama sınırında CAD dikişi) | `f3/kismi1` (yüz 14-15 ayrı katmansız yama), `f3/kismi2` (yalnız iğne şeridi 6-7 katmanlı) | `diger=0`, valid ("642 / 1032 side faces lie on neighbouring boundaries") |
| Olumsuz denetim (sayaç gerçekten sayıyor) | kanca `PM_FEAT_NOAPPLY`: mini BL / katmansız; `f3/hook*` | sayaç 137 / **139**; ince ölçüm (olc.py hmax 0.2) BLJOIN dökümünde **137**, son ağda 139 (+2 = PLANAR'ın böldüğü iki çokgen; `PLANAR_oncesi` 137 → `PLANAR` 139); katmansız 139 = 139. F3: kanca 154 / 157 ↔ F4 aracı tum_asan 152 / 153 |
| Aşama izi (T7 ön kanıt) | `PM_STAGE_DUMP`, `dikis/sd/dump` | BLJOIN, TOPO_temizlik, optimize_onarim, katman_duzeltme, face_tet_polish, smooth_volratio, orto_polish, PLANAR_oncesi, PLANAR: ince ölçüm hepsinde **0** (POLY_cekirdek_ kalkmış kapak: CAD'de değil, anlamsız) |
| F4 aracı (`/home/claude/wt/f4/tools/feat_ihlal.py`) | `cad_dikis`, `cad_dikis_bl_yok`, gen5 katmansız | `keskin+yumusak+teget = 0`; `igne` 4 / 4 / 20 (kayıttaki `igne_noktalari` okunuyor), bağımsız `cizgi_icinden=0` |
| gen5 katmansız (`layers` satırları çıkarılmış, tetThreads 1, kullanıcının pmsurf'u yamalı; kilitle) | `g5k/run.log` | `mesh valid, all quality limits met` (60 s); cad 5395, iğne 30 (plan ile aynı), `asan_yuz=42 (igne=42 diger=0)`; non-ortho 66.03, skewness 3.716, 409 058 hücre |
| `tests/cpp` (13 paket) | `g++ -O1 -fopenmp` | hepsi geçti (bl_gen 82, dual 233, surf 186 …) |
| pytest | `python3 -m pytest tests -q --continue-on-collection-errors` | 326 passed, 82 skipped, 1 hata = `test_buyuk_mesh_gui.py` PyQt5 yok (ortam, önceden de) |
| MinGW | `x86_64-w64-mingw32-g++-posix -std=c++17 -fopenmp -Wall -fsyntax-only polyMesher.cpp` (`mingw.log`) | hata yok; 5 uyarı, hepsi `main`'de de olan eski satırlar (`nF/nP` 5522/9668, `nGapNear` 7037); yeni kodda uyarı yok |

## Açık noktalar / riskler
* Kesin sayaç dual kurulduğu anda sayar; PLANAR sonradan aşan bir çokgeni ikiye bölerse araç +1/+2 görür (kanca vakasında 137 → 139). `cadFeatures on` ile aşan çokgen zaten yalnız iğne noktalarında var; T3'teki "fark ≤ 2" bununla açıklanır.
* `featureEdges cap`'te `[SURF] ozellik_kenari` satırı (v33.1'de de) yazılmaz; `[FEAT]` satırı yazılır.
* Belgeler (`docs/bl_once_mimari.md` §5–6, `docs/tet_poly_donusum.md`, GUI anahtarı) F5'e bırakıldı (plan).
* `pm_new` depoda izlenen bir dosya; commit'e alınmadı.
* Tam gen5 (2) BL koşusu (T3/T4) test ajanında; katmansız gen5 burada geçti.
