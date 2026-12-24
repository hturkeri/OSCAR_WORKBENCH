# DEGISIKLIK_autobl: [AUTO-BL] birleşim inceltme geçişinde gereksiz tam yeniden ağ üretiminin kaldırılması

Dal: `opt/autobl` (taban 0cea563 = v32.1). Sınıf A: varsayılan çıktı bayt bayt aynı. AUTO-BL yollarında ağ dosyaları
ve kayıtlar (`polyMesher_kayit.json`, `bl_kayit.json`, polyMesh, `duzlem_parcalar.json`, ...) da bayt bayt aynı;
yalnız **log** değişir (aşağıda satır satır).

## Ne değişti

### R1: 1. geçiş üçüncü kez üretilmiyor (bellekte tutulur)
Önce: 1. geçiş AUTOREPAIR'dan sonra hâlâ başarısızsa `JtRestart` ile 2. geçiş (birleşim inceltme) CAD'den başlıyordu;
2. geçiş kesin daha iyi değilse 1. geçiş **üçüncü kez** CAD'den yeniden üretiliyordu (`replay`).
Şimdi:
- `polyMesher.cpp:8788` `struct AutoBlPass1` + `g_autoBlPass1`: CHECK / WRITE / çalışma kaydının AUTOREPAIR
  kararından sonra okuduğu her şey: `cfg, B, J, mesh, links, q, planarInf, planarStale, arRan, arKept, cellIsBl,
  capTopo, capData, capSeeds, cadVol, boiField, run (RunInfo), stages (StageLog), g_autoBl, g_sf` ve CHECK'ten önce
  yazılan dosyaların baytları (`preCheckFiles`, `:8812`: `bl_kayit.json`, `keepStages` ile `stage_bl_prisms.vtk`,
  `stage_core_tets.vtk`).
- `:12313` 2. geçiş başlarken bunlar holder'a **taşınır** (`std::move`, kopya yok; 1. geçiş zaten bitiyor).
- `:12340` 2. geçiş daha iyi değilse geri taşınır, dosyalar geri yazılır, `g_jt` sayaçları eskisi gibi ilerletilir
  (`pass` 3, `replay` true, `autoPass` false: kayıttaki `otomatik_bl.gecis` = 3 aynı kalır) ve 1. geçiş doğrudan
  `AUTOREPAIR end` -> CHECK -> WRITE'a gider. 2. geçiş tutulursa holder bırakılır.
- Gmsh: CHECK/WRITE Gmsh kullanmaz (model BLJOIN'de `gmsh::clear()` ediliyor); geri yüklemede Gmsh durumu gerekmez.

### R2: aynı ağı üretecek 2. geçiş hiç kurulmaz
Otomatik modda 2. geçiş 1.'den yalnız iki yerde ayrılır: BL doğrulama turlarında `squeezeEnd` ve hacim geçişi
iyileştirmesinin kapısında `strictLimits`. İkisi de bir şey değiştiremiyorsa 2. geçiş aynı ağı kurar, puanı eşit
çıkar ve kural gereği (eşitlikte 1. geçiş) 1. geçiş üçüncü kez üretilirdi. Şimdi:
- `pm_bl.hpp:1102` `Params::squeezeCount`, `:1208` `Result::nSqueezeWouldEnd`, `:1654` salt okunur sayım:
  `squeezeEnd` kuralının uygulanacağı turda (geçersiz prizma / ters yan üçgen / kesişim 0 olan ilk tur) kuralın
  sonlandıracağı sütunlar sayılır; hiçbir şey değiştirilmez.
- `polyMesher.cpp:10107` otomatik modda (`jtMode 0`, `optimizeSweeps > 0`) 1. geçişte `squeezeCount = jtEnd`.
- `:11755, :11802` `vrStrictMatters`: hacim geçişi kapısı (`gateNonOrtho`, `gateSkew`) kullanıcı sınırlarının üstünde
  mi. `bad[c]` eşiklere göre monoton (yüz açısı > eşik ya da çarpıklık > eşik ya da eşikten bağımsız ölçütler);
  kapı ≤ sınır ise `strictLimits`'in reddedeceği her hücre zaten `qt.bad` ile reddedilir (aynı `worse`, aynı sayım).
- `:12292` karar: `jtEnd <= 0 || nSqueezeWouldEnd == 0` ve `!vrStrictMatters` (ve test kancası seviyesi < 2) ise
  2. geçiş kurulmaz; `g_jt.pass += 2`, `replay = true` (kayıt eskisiyle aynı) ve 1. geçiş CHECK'e devam eder.
- Kod yorumları güncellendi (`:62-72` anahtar açıklaması, `JunctionThinningState`, AUTO-BL bloğu).

### Test kancası, GUI, testler
- `PM_AUTOBL_FORCE=1` (yalnız `PM_TEST_HOOKS=1` ile): 2 gibi 1. geçişi başarısız sayar, ama R2 kısayolu koşulları
  sağlanırsa uygulanır (sonuç = 3'teki gibi 1. geçiş). 2 ve 3 her zaman gerçek 2. geçişi kurar (R1 yolu).
- `pmgui/bl_log.py:181-190`: "[AUTO-BL] ... built again" satırında 1. geçişin özetleri (BL istek, TETQ, POLYQ,
  PLANAR, BL final) bir kenara alınır; "pass 1 is restored" satırında geri gelir (eskiden 3. geçiş bunları yeniden
  basıyordu). Kısayol satırı "built again" içermez: hiçbir özet silinmez.
- `tests/test_bl_log.py::test_auto_bl_pass1_restored`, `tests/cpp/bl_gen_tests.cpp` (3 yeni denetim: `squeezeCount`
  hiçbir sütunu değiştirmez, sayım = `squeezeEnd`'in sonlandırdığı, sayım istenmezse -1). 76/76.

## Log farkları (tek fark; dosyalar ve kayıt aynı)
- R1 (2. geçiş daha iyi değil): karar satırının sonu
  `not better, pass 1 is built again` -> `not better, pass 1 is restored (kept in memory, not meshed again)`.
  Ardından eskiden gelen 3. geçişin `[DIAG]`'den `[STAGE] AUTOREPAIR begin`'e kadar tüm satırları (kutu_silindir'de
  100, swirler'de 129) yok; `[STAGE] AUTOREPAIR end`'den sonrası satır satır aynı. `AUTOREPAIR` aşama süresi (log ve
  kayıtta `sure_s`) artık 2. geçişin süresini de içerir (süreler karşılaştırma dışı).
- R2 (kısayol): `[AUTO-BL] pass N fails after the local repair (...): junction thinning on, the mesh is built again`
  yerine
  `[AUTO-BL] pass N fails after the local repair (...), but a junction-thinning pass would build the same mesh (no
  layer column squeezed below 0.65 x its request by the BL validity rounds; no volume-transition improvement |
  volume-transition gate within the limits): not built, pass N is kept`; 2. ve 3. geçişin tüm satırları ile
  `[AUTO-BL] junction-thinning pass: ... not better ...` satırı yok. Sonrası aynı.
- 2. geçiş tutulduğunda (daha iyi) log dahil hiçbir fark yok.
- Kayıtta `otomatik_bl.gecis` ve `[AUTO-BL] ozet ... gecis=3` eski numaralamayı korur (sınıf A için); anlamı artık
  "eski şemadaki geçiş numarası" (R2'de yalnız 1 geçiş kurulduğu halde 3). SURUM_NOTLARI_v33'e not düşülmeli.

## Ölçüm (Linux, 2 çekirdek, 4 ajan aynı anda: gürültü yüksek, duvar süreleri ±%30)
| Vaka | Yol | ref (v32.1) | yeni | Fark |
|---|---|---|---|---|
| keskin_kama + `maxNonOrtho 30` (doğal tetik; 2. geçiş 0 sütun sonlandırıyor, puan eşit) | R2 kısayol | 1300.7 s, 3 geçiş | 354.3 s, 1 geçiş | -%73, 8 dosya AYNI |
| aynı + `layerJunctionThinning auto end 0.9` (doğal) | R2 kısayol | 742.5 s | 224.5 s | -%70, AYNI |
| swirler_255k, `PM_AUTOBL_FORCE=3` (2. geçiş reddedilir) | R1 | 150.7 s, 3 geçiş, tepe RSS 670 MB | 98.2 s, 2 geçiş, 831 MB | -%35, 9 dosya AYNI; RSS +161 MB |
| kutu_silindir, keskin_kama `FORCE=3` | R1 | 10.0 / 3.4 s (nt=1) | 6.4 / 2.3 s | ~-%33, AYNI |
| kutu_silindir, keskin_kama, boru, basamak `FORCE=1` vs ref `FORCE=3` | R2 | 23.6 / 8.6 / 5.7 / 8.2 s | 8.3 / 2.9 / 2.6 / 2.5 s | ~-%65, AYNI |
| kutu_silindir, keskin_kama `FORCE=2` (2. geçiş tutulur) | R1 holder | 13.3 / 4.9 s, RSS 125 / 48 | 14.4 / 4.9 s, RSS 149 / 49 | süre gürültü içinde; RSS +24 MB, log dahil AYNI |
| kutu_300k (varsayılan, 2 tekrar) | - | 73.7 s, cpu 41.0, 797 MB | 59.1 s, cpu 40.5, 788 MB | CPU aynı (gürültü), AYNI |
| swirler_255k (varsayılan) | - | 76.4 s, cpu 51.5, 672 MB | 55.7 s, cpu 49.7, 680 MB | CPU aynı (gürültü), AYNI |
Varsayılan yolda ek iş yalnız BL'de bir sütun taraması (O(sütun), ms altı); duvar farkları makine yükü.
Beklenen kazanç (hedef makine): R1 her reddedilen otomatik geçişte 1 tam geçiş (2 -> eskiden 3 geçiş); R2 eşit puanla
sonuçlanacak durumlarda 2 tam geçiş. Amdahl'a bağlı değil (seri/paralel oranından bağımsız, geçiş sayısı azalıyor).

## Doğrulama
- Standart set (brief): `perf_karsilastir ... kutu_silindir keskin_kama kama_aralik aralik_1x basamak boru --is-parcacigi 1,2`
  -> `SONUC: fark yok`.
- `PM_TEST_HOOKS=1 PM_AUTOBL_FORCE=2` (2. geçiş tutulur) kutu_silindir, keskin_kama, nt 1,2: `SONUC: fark yok` (log dahil).
- `FORCE=3` (2. geçiş reddedilir, 1. geçiş geri yüklenir) kutu_silindir, keskin_kama nt 1,2 + swirler_255k: tüm
  dosyalar aynı, kayıt (süreler dışında) aynı, log yalnız yukarıdaki satırlarda farklı.
- `FORCE=1` (yeni) vs ref `FORCE=3`: kutu_silindir, keskin_kama, boru, basamak, kama_aralik, kutu_silindir/keskin_kama
  + `maxVolumeRatio 20` (hacim geçişi iyileştirmesi açık, kapı sınır içinde): dosyalar ve kayıt aynı.
- Kısayolun öncülü ("2. geçiş = 1. geçiş"): ref ikilisinde `FORCE=2` (2. geçişin ağı yazılır) ile kancasız koşu (1.
  geçişin ağı): kutu_silindir, keskin_kama, ikisi de `maxVolumeRatio 20` ile: polyMesh, `bl_kayit.json`,
  `duzlem_parcalar.json` aynı (yalnız çalışma kaydının `otomatik_bl` alanları farklı).
- Doğal tetik: keskin_kama + `maxNonOrtho 30` (yukarıda): ref 3 geçiş, 2. geçiş "0 columns ... end their layers",
  puan 15026201 = 15026201 -> 1. geçiş yeniden üretiliyordu; yeni 1 geçiş, 8 dosya aynı, çıkış kodu 1/1.
- İkinci doğal tetik: keskin_kama + `maxNonOrtho 30; layerJunctionThinning auto end 0.9`: ref 742.5 s (3 geçiş; 2.
  geçiş yine 0 sütun sonlandırıyor: sıkıştırılan sütunların doğrulama nedeni yok, yalnız boşluk sıkıştırması), yeni
  224.5 s (1 geçiş), 8 dosya aynı.
- 2. geçişin gerçekten farklı olduğu R1 yolu (geri yüklenen `bl_kayit.json` 2. geçişinkinden farklı): aralik_2x ve
  ince_plaka + `layerCellCheck on; layerJunctionThinning auto end 0.99` (14 / 8 sütun sonlandırılıyor, kısayol
  uygulanmıyor), nt 1,2: `FORCE=3` -> tüm dosyalar ve kayıt aynı, yalnız log; `FORCE=2` -> log dahil `fark yok`.
  Doğal (kancasız) bir "2. geçiş farklı ve reddedildi" vakası bulunamadı (keskin_kama maxNonOrtho 30 / 35 / 40,
  kama_aralik 50 / 60, kutu_silindir 15 / 30 denendi: ya yerel onarım düzeltiyor ya 2. geçiş 0 sütun sonlandırıyor
  ya da koşu > 10 dk); kanca yalnız puan sayılarını değiştirir, taşıma / geri yükleme kodu aynıdır.
- `tests/cpp/bl_gen_tests.cpp` 76/76, `surf_repair_tests` 55/55; `pytest tests`: 306 geçti, 78 atlandı, 7 hata
  (PyQt5 ve python `gmsh` modülü bu ortamda yok: test_buyuk_mesh_gui, test_yuzey_olcum; değişiklikten bağımsız).
- SSAM-Gen5 koşulmadı: v32.1'de bu vaka [AUTO-SURF] yolunu (temiz yüzey geçişi) izliyor, [AUTO-BL] 2. geçişine
  girmiyor (SURUM_NOTLARI_v32: "gecis 2 (ham + temiz)"); 2 çekirdekte 11+ dk. Doğal [AUTO-BL] tetiği keskin_kama ile
  sağlandı.

## Yapılmayanlar / öneriler (sınıf A gerekçesiyle)
- **2. geçişi BL'den başlatmak (Gmsh modelini yeniden kullanmak) yapılmadı.** TET, 2B ağı taşıyan aynı Gmsh modelinde
  `generate(3)` yapar; BL `setNode` ile duvar düğümlerini taşır; model BLJOIN'de `gmsh::clear()` edilir; Gmsh düğüm /
  eleman numara sayaçları yalnız artar (pm_surfreuse.hpp `raiseMaxTags`). BL başındaki modele dönmek için ya modelin
  silinmemesi + 3B ağın ve düğüm konumlarının geri alınması (sayaçlar geri alınamaz: tet numaraları değişir) ya da CAD
  içe aktarma + OCC işlemleri + kaba 2B ağ + kayıtlı yüzey birleştirme (surfaceLoad yolu) gerekir. İkincisi yalnız
  Gmsh yüzey üretimini atlar: swirler'de SURFACE 5.1 s / geçiş ~75 s (%7); karşılığında her varsayılan BL koşusunda
  yüzeyi diske yazmak (+0.15 s, geçici dosya) ve pass-1 log yakalama / kayıt satırlarını bastırma gerekir. Kazanç /
  risk oranı düşük olduğu için uygulanmadı.
- **POLYQUALITY anlık görüntüsünden başlatma** (squeeze 0 ama `vrStrictMatters`): POLYQUALITY başındaki durumun
  (birleşik poly ağ, J, B, QualityTracker...) her BL koşusunda kopyalanmasını gerektirir (karar AUTOREPAIR'da
  veriliyor); 5 M hücreye kadar GB'larca ek bellek. Öneri: `vrStrictMatters` durumunda kopya yalnız hacim geçişi
  iyileştirmesinin başında alınabilir (POLYQUALITY'nin optimizasyon kısmı geçişler arasında aynı); maliyet/ fayda
  ölçülmeli.
- Daha ince R2: `vrStrictMatters` iken her süpürmede kullanıcı sınırlarıyla salt okunur bir sayım (strict'in ek olarak
  reddedeceği hücre var mı) kapıyı birebir sınayabilir; ancak `checkQuality` izleyicinin sınırlarını değiştirir, 1.
  geçişe ek çağrı sınıf A riski taşır; yapılmadı.
- `layerJunctionThinning on` (geri besleme geçişleri, en iyi geçişin yeniden üretimi) ve [AUTO-SURF] "temiz geçiş
  kötü -> ham yüzey yeniden" yolları aynı holder ile kısaltılabilir; kapsam dışı bırakıldı.

## Riskler
- Bellek: R1 yolunda 2. geçiş boyunca 1. geçişin son ağı + BL/J/kap verisi tutulur. swirler_255k: tepe RSS 670 ->
  831 MB (+%24); kutu_silindir +24 MB. Otomatik geçiş 5 M hücrede kapalı; 5 M hücrede ek ~GB mertebesi beklenir
  (hedef 128 GB). Gerekirse holder diske yazılabilir.
- R2 kısayolu "aynı girdi -> aynı ağ" belirlenimciliğine dayanır (eski `replay` tasarımı da 3. geçişin 1. ile aynı
  olduğunu varsayıyordu). **Mevcut belirlenimsizlik bulundu:** kama_aralik'te TET aşaması aynı ikili / aynı girdiyle
  koşudan koşuya 2971 ya da 2972 tet veriyor (nt=1 ve nt=2'de, geçişten bağımsız; `[CAPTRANS] tohum aday_denetimi
  tet=...` ilk fark). Bu v32.1'de de var: standart setteki kama_aralik karşılaştırması ara sıra FARK verebilir ve
  eski kodda 2. / 3. geçiş rastgele farklı ağ verebilir. Kısayol (ve R1) burada 1. geçişin kendisini tutar (yeniden
  zar atmaz). Ayrıca incelenmeli (HXT + kap tohumları, tetThreads 1 iken).
- R2 öncülü `squeezeEnd` ve `strictLimits` dışında geçişe bağlı bir fark olmamasına dayanır (bugün `g_jt.autoPass`
  yalnız bu iki yerde ve kayıtta okunuyor). İleride `autoPass`'a bağlı yeni bir davranış eklenirse
  `polyMesher.cpp:12292` koşulu güncellenmeli.
- Log metni değişti (GUI ayrıştırıcısı güncellendi); log'u başka araçla okuyan varsa "pass 1 is built again" yerine
  "pass 1 is restored" / "not built, pass N is kept".
