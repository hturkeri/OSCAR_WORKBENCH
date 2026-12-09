> **v25 notu:** Bu belge v20 tabanındaki çalışmayı (dal `yerel_gun23`) anlatır; ölçümler o tabanda yapılmıştır. v24'e taşınan kısımlar, taşımada değişenler ve v24 üzerindeki ölçümler: `SURUM_NOTLARI_v25.txt`.

# Tet sonrası aşamaların çok çekirdekte ölçeklenmesi (POLY, BLJOIN, POLYQUALITY, PLANAR, CHECK, WRITE)

Çıkış noktası: ürün sahibinin swirler ağı (13,8 milyon hücre, 94,5 milyon yüz, 24 fiziksel çekirdek, `threads 0`)
53 dakika sürdü; tet sonrası ~25 dakika bizim kodumuzdu ve büyük ölçüde tek çekirdekte çalışıyordu (POLY 6 dk 23 s,
BL birleşimi 32 s, POLYQUALITY 8 dk 29 s, PLANAR 7 dk 24 s, CHECK 2 dk 24 s, yazma 42 s). Önceki çalışmalar
(`docs/performans_kalite_duzlem.md`, `docs/performans_bellek.md`) aşamaların yaptığı işi azaltmıştı; bu çalışma aynı
işi **birden çok çekirdeğe yayar**.

İki sınıf değişiklik vardır ve ayrı tutulmuştur:

* **(A) Tam (exact):** üretilen ağ ve bütün dosyalar referans ikiliyle (`polyMesher_ref`) **bayt bayt aynıdır**, her iş
  parçacığı sayısında ve seri derlemede. Paralel yapılan her şey ya bağımsız eleman başına iştir (yüz / hücre /
  nokta başına değer) ya da sonucu birleştirme sırasından bağımsız olan bir birleştirmedir (tamsayı sayaçlar, min /
  max, sıralanmış küme). Kayan nokta **toplamları** asla bölünmedi: ya seri döngü olarak eski sırasıyla kaldılar
  ya da her hücrenin kendi toplamı, seri döngünün o hücreye eklediği sırayla (yüzlerin artan sırası) hesaplanır.
* **(B) Algoritmik:** doğası gereği sıralı (Gauss-Seidel tarzı) nokta taşıma geçişlerinde ziyaret sırası
  değiştirilerek paralel yapıldı; sonuç her iş parçacığı sayısında **aynıdır**, ama eski derlemenin ağından farklıdır.
  Her biri bir cfg anahtarının arkasındadır.

Paylaşılan veri yapılarının yerleşimi (`PolyMesh`, yüz / hücre dizileri, `faceGeom` imzası, `Quality`, `RawFace`)
**değiştirilmedi**. Yerel eklemeler: `TimerEntry::par` (yalnız `PM_PROF`), `pmd::Work::threads` ve
`pmd::Work::buildFlags()` / `RowList::assign()` (pm_dual.hpp; `build()` aynı kaldı, `tests/cpp/dual_tests.cpp`
değişmeden geçer), `pmv::sortHook()` (pm_volratio.hpp; ayarlanmazsa `std::sort`).

## 1. Ölçüm araçları (yeni)

| Araç | Ne verir |
|---|---|
| `[STAGE] <AD> end <s>s ... cpu_s=<s> is_parcacigi=<n>` | Her aşamanın sonunda (her koşuda, anahtarsız): aşama boyunca sürecin **CPU süresi** (bütün iş parçacıkları; Linux `CLOCK_PROCESS_CPUTIME_ID`, Windows `GetProcessTimes`) ve programın kendi döngülerinin iş parçacığı sayısı. `cpu_s / süre` ≈ o aşamada kullanılan çekirdek sayısı. Mevcut anahtarlar değişmedi, yalnız sona iki anahtar eklendi; `pmgui/bl_log.py` bunları `info` sözlüğüne sayı olarak okur. |
| `PM_PROF=1` → `[PROF] <AD> paralel_bolge_s=... kucuk_bolge_s=... seri_s=... paralel_oran=...` | Aşama süresinin paralel bölgelerde (`ParScope`: büyük bir `#pragma omp parallel` bölgesinin hemen önüne konan sayaç) geçen kısmı ve geri kalan seri kod. 1 iş parçacığıyla koşulunca Amdahl'ın p (paralelleşebilen) ve s (seri) payını verir. "küçük bölge": eleman sayısı tek iş parçacığına düşecek kadar az olan bölgeler. |
| `PM_PROF=1` → `[PROF] <AD>   <zamanlayıcı> ... self ... self_seri <s>` | Her zamanlayıcının kendi süresinin paralel bölge dışında kalan kısmı: kalan seri sıcak noktalar buradan okunur. |
| `PM_PROF=1` → `[PROF] <AD> sirali_tarama gecis=... ziyaret=... kritik_yol=... paralellik_ust_siniri=...` | Sıralı (`runOrdered`, iyileştirici taramaları) geçişlerin bağımlılık grafiğinin en uzun zinciri: `ziyaret / kritik_yol`, tam sıralı paralel yürütmenin herhangi bir çekirdek sayısında verebileceği hızlanmanın üst sınırıdır. |
| `tools/amdahl.py <PM_PROF günlüğü> --n 24 [--olcek K]` | Aşama başına W / P / O / S ve Amdahl tahmini `T(N) = S + O / min(N, B) + P / N` (iyimser alt sınır; **tahmindir**). `--olcek`: K kat büyük ağ için doğrusal ölçek. |
| `tools/is_parcacigi_esitligi.py --durum X.cfg --is-parcacigi 1,2,4,8,24 [--ikinci seri_ikili] [--ayar ...]` | Aynı ikili, farklı `PM_THREADS`: bütün çıktı dosyaları bayt bayt, günlük (süreler ve `cpu_s` / `is_parcacigi` hariç) ilk koşuyla karşılaştırılır. |
| `tools/b_kalite.py --durum X.cfg --varyant "anahtar değer" --checkmesh` | (B) anahtarlarının kalite karşılaştırması: ortogonal kalite (min, 0,1 / 0,2 altı), non-ortho / skewness max, PLANAR sayıları, duvar yaması başına BL kalınlığı, `[CAPTRANS]` q p50 / p90 / p99, checkMesh'in kalan denetimleri. |
| `tools/perf_karsilastir.py ... --yeni-ayar "planarColoring off"` | Yalnız yeni ikiliye verilen satırlar (referansın tanımadığı anahtarın eski davranışı); kayıttaki karşılığı ve cfg özeti karşılaştırmaya girmez. `[STAGE]` satırının yeni anahtarları da karşılaştırmaya girmez. |

## 2. Tam paralel yapı taşları (A)

`polyMesher.cpp`, "exact parallel building blocks":

* `forBlocks(n, nT, fn)`: indeks aralığını iş parçacığı başına sabit bitişik bloklara böler. Blok başına kısmi
  sonuçlar çağıranın tarafında **blok sırasıyla** birleştirilir: listeler sırayla eklenince seri döngünün listesi
  çıkar; tamsayı sayaçlar ve min / max her gruplamada aynıdır (bu değerlerde -0 yok; NaN her iki yolda atlanır:
  `std::min(acc, NaN) = acc`).
* `rowsAscending(...)`: "satır → artan öğeler" CSR'ı (hücre → yüzler, nokta → yüzler, düğüm → tetler, ...). Sonuç
  tektir (bir küme, artan sırada), bu yüzden atomik sayaçlarla doldurulup satır satır sıralanması seri doldurma
  döngüsüyle aynı satırları verir. Bir öğe aynı satıra iki kez giriyorsa iki kez, yan yana durur.
* `cellGeomExact` / `cellVolumesExact`: hücre tahmini merkezi, hacmi ve merkezi — `checkQuality`'nin yüz
  döngülerinin **aynı işlemleri, aynı sırayla**: seri döngü yüzleri artan sırada dolaşıp her hücreye ekliyordu; her
  hücre kendi yüzlerini artan sırada (CSR satırı) dolaşınca aynı kayan nokta işlem dizisini görür. Sahip = komşu
  olan (geçersiz) yüzde ilk giriş sahip, ikinci giriş komşu tarafıdır (`cellFaceSign`), seri döngüdeki gibi.
* `sortTotal`: double dizisinin değer, eşitlikte -0 önce sırasına göre paralel birleştirmeli sıralaması. Sıralanmış
  dizi tektir; NaN ve aynı dizide hem -0 hem +0 yoksa `std::sort` ile bit bit aynıdır (raporlanan oran / kalite
  değerlerinde -0 oluşmaz: hepsi `sqrt`, `x / y` (x ≥ +0) ya da +0'dan başlayan toplamlardır).
* `parallelSort` (vardı): eşit elemanları özdeş olan diziler için; şimdi `(anahtar, eski indeks)` çiftleriyle
  `std::stable_sort`'un yerine de kullanılıyor (benzersiz anahtar → tek sıralama).
* `writeItems`: yazıcılar sabit öğe bloklarını paralel olarak kendi tamponlarına biçimlendirir (`std::to_chars`,
  aynı biçim) ve blok sırasıyla dosyaya ekler: dosya seri döngününkiyle bayt bayt aynıdır.

## 3. Aşama aşama yapılanlar

### POLY (tet → dual, onarımlar, CAD izdüşümü, topoloji doğrulaması, halka istatistiği)

| Ne | Sınıf | Nasıl |
|---|---|---|
| `checkQuality` (tam tarama; POLY'de 3, PLANAR kesmede 3 kez, temizlikte 1) | A | Bütünüyle paralel: yüz geometrisi, yüz başına bütün denetimler (piramit, ayrışma teti, açı, çarpıklık, sıra hatası) tek yüz döngüsünde; hücre başına hacim / merkez / kapalılık / en-boy ve bayraklar CSR ile; sayaçlar ve min / max bloklarda; yalnız `vTot` ve ortalama açı toplamı seri (O(n) toplama). |
| `buildDual`: tet yüz listesi ve tet kenar listesi | A | Konumları sabit (`4t+f`, `6t+e`): seri `push_back` döngüsünün dizisi, paralel doldurulur. |
| `buildDual`: iç ve sınır yüzleri (v33) | A | Ağ doğrudan son (sahip, komşu) sırasında kurulur: kenar satırı parçaları başına sayım geçişi (bölünme noktası olmayan "düz" kenarlarda yüz boyu halka kurulmadan bilinir; bölünmeye değen "karmaşık" kenarlar burada bir kez kurulur), parça önek toplamları, doldurma geçişi (her parça kendi yuvalarına). Bölünmüş hücreli yüzler (S listesi, benzersiz anahtarla sıralı) alt hücrelerinin satırından sonra yerleşir; sınır yelpazeleri yama başına kararlı sayımla. Kenar halkası döngüsünde hash araması yok (sınır kenarları satır CSR'ı, `cutPt` yalnız bölünmüş düğüm varsa), yüz başına bellek ayırma yok (iş parçacığı tamponları). Hata sırası: seri döngüdeki ilk hata (sayımda hata çıkarsa ondan önceki düz kenarlar seri doğrulanır). |
| `assemble` | A | Yönlendirme ve yüz taşımaları paralel; `stable_sort`'lar `(anahtar, indeks)` paralel sıralaması. v33'ten beri çekirdek dual için ve BLJOIN'de çağrılmaz (yukarıdaki doğrudan kurulum / aşağıdaki birleştirme). |
| "dual: copy faces for assemble" | A | v33: kopya yok; `buildDual` sonucu (noktalar ve yüzler) `base`'e taşınır. Onarımda `redualPoints` gevşetilen tetlerin noktalarını `base`'te yerinde yazar, yönü dönen bölme yüzünü yerinde ters çevirir (izleyici yalnız o zaman bırakılır: `assemble` karşılaştırmasının sonucu). |
| `dualVerifyReport` (topoloji doğrulaması) | A | Listeler blok başına (sıralandıkları için sıra önemsiz), `parallelSort`, grup / yüz denetimleri blok sayaçlarıyla, düğüm başına tet hacmi toplamı düğüm → tet CSR'ı üzerinden tet sırasıyla; çalışma kopyası `dualBuild` ile. |
| `[DUAL]` dal sayımı, `dualRingReport` | A | Tet / yüz başına değerler paralel, listelere ekleme tet / yüz sırasıyla seri. |
| `collapseTinyBadFaces` (sahipte 81,7 s) | A | (v33; v32.1'de tamamı seriydi) Kötü iç yüz yoksa hemen 0 döner (O(yüz) hazırlık yok). Kötü yüz listesi blok başına paralel; hücre alan toplamı yalnız kötü yüzlerin hücreleri için, her hücrede artan yüz sırasıyla (seri toplamın aynısı). Birleştirme (union-find) yalnız kötü yüzlerde, yüz sırasıyla SERİ kalır: kökler (hangi noktanın kaldığı, yeni numaralama) bu sıraya bağlıdır; paralel bağlı bileşen başka kökler seçer ve bayt eşitliğini bozar. Tek üyeli noktalar paralel (aynı ifade), çok üyeli gruplar seri artan nokta sırasıyla; yeni nokta numaraları blok sayımı + önek toplamı. Yeni yüzler: yüz başına boyut (paralel, iş parçacığı başına tampon; birleşen noktası olmayan ve noktaları farklı yüz yalnız yeniden numaralanır: tekrar birleştirme / despike adımlarının sonucu) → önek toplamı → her yüz kendi yuvasına; girdi zaten assemble sırasında olduğundan (iç yüzler (sahip, komşu), sınır yüzleri yama sırası) sıralama ve `assemble` kopyası yok. |
| `optimizeQuality` (onarım) | A | Bkz. POLYQUALITY. |
| `dualRingReport` / `dualVerifyReport` (yalnız tanı) | – | Paralel ve tam yapıldı (yukarıda); varsayılan açık kaldı. Kapatmak için `dualRingReport off`, `dualVerify off` (vardı; satırlar açıkken aynı). Sahipte 66 s + 36 s idi. |

### BLJOIN

| Ne | Sınıf | Nasıl |
|---|---|---|
| Birleşik ağın kurulması (v33) | A | Çekirdek iç yüzleri ham listeye kopyalanıp (2x rezerv) yeniden sıralanmaz: yalnız yeni iç yüzler (arayüz, kapaklar, yan dörtgenler; hepsinin büyük hücresi bir katman hücresi) `(anahtar, liste indeksi)` ile `parallelSort`; bir yeni yüz (lo, hi) sahibi ≤ lo olan çekirdek yüzlerinden sonra gelir (ikili arama / blok yürüyüşü). Sınır yüzleri parça ve yama başına sayımla kararlı. Boyutlar son yuvalara, blok önek toplamı, her yüz bir kez kopyalanır. `base.pts` kopyalanmaz, taşınır. Yığın başına `std::map` yerine sıralı tampon. |
| Katman sütunlarının kurulması (yan yüz eşleştirmesi, hash tablosu) | — | Seri kaldı (ilk gelen yan yüzün indeksi sonucu belirler). |

### POLYQUALITY

| Ne | Sınıf | Nasıl |
|---|---|---|
| `QualityTracker`: komşuluk listeleri, `make()`, `setLimits`, sayaçlar, `sync` | A | CSR'lar `rowsAscending`; `make()` yüz / hücre başına paralel (toplamlar seri); `setLimits` yüz / hücre başına; `sync` blok listeleri. |
| `orthogonalQuality` (rapor ve artımlı) | A | Hücre başına paralel, aynı `min` dizisi; sıralama `sortTotal`, eşik altı sayıları sıralı dizide konum. |
| İyileştirici (`optimizeQuality`, ortogonal kalite cilası): bölge / etkin nokta kümesi, en kısa kenar | A | Bölge hücre başına (bir küme), etkin noktalar `pointsOfFaces` (sıralı küme), en kısa kenar nokta başına (min); bağımlılık işaretleri artık tarama başına O(hücre) sıfırlanmıyor. |
| İyileştirici taramaları | A (vardı) / B (`optimizeColoring`) | Varsayılan: `runOrdered` (sıralı sonucu veren paralel yürütme, önceki çalışma). B seçeneği için bkz. 4.2. |
| Topolojik temizlik: çalışma kopyası (`dualWork` + `dualBuild`), kısa kenar / küçük yüz adayları | A | Kopya ve geometri paralel; aday listeleri blok sırasıyla (aynı vektör, aynı seri sıralama); küçük yüz alan toplamları hücre başına artan yüz sırasıyla. Birleştirmelerin kendisi (`tryMerge` dizisi) seri kaldı. |
| Yumuşatma: çalışma kopyası | A | `dualBuild`. Geçişler seri kaldı. |
| Topolojik temizliğin kabulü | **B (`cleanupPartial`, varsayılan açık)** | Bkz. 4.3. |
| Hacim geçişi yerel iyileştirmesi (sahipte 81 s, kendi 73 s) | A | Her tarama O(nokta) dizi ayırma / sıfırlama ve tam kopya yerine yalnız taşınan noktalar (seyrek liste, kesin geri yükleme); hacimler paralel (`ImproveOptions::volumesHook` = `pmv::cellVolumes`, bit bit); kalite kapısının hücre / yüz döngüleri paralel. |

### PLANAR

| Ne | Sınıf | Nasıl |
|---|---|---|
| Nokta taşıma doğrulaması: referans kopyaları, `violations()`, sayaçlar, etkin düğüm listesi, son sayımlar | A | Blok listeleri yüz / hücre sırasıyla birleştirilir; "hücre başına ilk neden" muhasebesi bu kısa listeler üzerinde aynı sırayla seri; etkin düğümler sıralı küme. |
| Nokta taşıma geçişi | **B (`planarColoring`, varsayılan açık)** | Bkz. 4.1. |
| Kesme: parçalı ağın kurulması, onarım kararları, muhasebe sayıları | A | Yüz sayıları / ofsetler, sonra yüz başına paralel doldurma; geri alma kararları yüz başına paralel, `noCut` muhasebesi yüz sırasıyla seri; kalan yüz / kalite sayıları blok sayaçları. Kesim adayları zaten paraleldi. |
| v33: izleyici güncellemesi (`QualityTracker::update`, ≥ 2000 taşınan nokta) | A | Hücre / yüz / hücre2 kümeleri blok başına atomik değiş-tokuşla (`__atomic_exchange_n`) işaretlenir, sonra sıralanır (az) ya da işaretlerden indeks sırasıyla okunur (çok); bayrak / hacim / kötü hücre sayaçları blok tamsayı toplamları. Tüketiciler öğe başına çalışır: liste sırası sonucu değiştirmez. Tek iş parçacığında eski seri döngü (ilk ziyaret sırası). |
| v33: etkin düğüm kümesi ve tolerans üstü sayısı | A | İlk taramadan sonra artımlı: eski küme + W'si değişen yüzlerin taşınabilir köşeleri (sıralı, tekil) üzerinde aynı sınama; sayım dokunulan yüzlerdeki farkla. Aday sayısı nokta sayısının üçte birini aşarsa tam tarama. `PM_VERIFY` ikisini de tam taramayla karşılaştırır. |
| v33: kesme hazırlığı / muhasebe | A | Nokta → yüz listesi izleyiciden devralınır (iki seri tam geçiş yerine; ilk turun kesimlerinden sonra bırakılır); `todo`, `tetTarget`, yama boyları, kopya-anahtar toplama, geri alınan yüzler, muhasebe blok blok. Kesimden sonraki sayımlar ve "üstte kalan" muhasebesi c1'in yüz değerlerinden, yalnız parçalar ölçülür (`PM_VERIFY`: `planarCount` ile bit bit). |

### CHECK ve raporlar

| Ne | Sınıf | Nasıl |
|---|---|---|
| `renumberCells` (RCM) | A | Komşuluk CSR'ı + satır sıralaması paralel; çevre düğümü aramasının (en çok 20 BFS) düzeyleri düzey eşzamanlı paralel BFS (düzeyler tektir; son düzeyin en küçük dereceli hücresi sıradan bağımsız); yüz yeniden sıralaması `(sahip, komşu, eski indeks)` paralel sıralaması. **Cuthill-McKee kuyruğu seri kaldı** (sonuç kuyruğun sırasıdır). |
| `volume transition report` / `[VOLRATIO]` / `[IFACE]` | A | Hücre hacimleri hücre başına (`cellVolumesExact` = `pmv::cellVolumes`), tanım farkı sayaçları bloklarda, istatistik listeleri `pmv::sortHook` = `sortTotal` (değerler ≥ 1). `computeStats`'ın yüz döngüsü seri kaldı. |
| `cap transition report` / `[CAPTRANS]` | A | Hacim / merkezler `cellVolumesExact`, taban yüzleri ve BL / çekirdek yüzleri blok listeleri (yüz sırası). Kap başına ölçüm seri kaldı. |
| `[TOPO]` kenar / yüz oranları, `[FACEGEOM]` | A | Yüz başına paralel, hücre başına min / max CSR ile, sıralamalar `sortTotal`, sayaçlar bloklarda. |
| final quality report, ortogonal kalite | A | Yukarıdaki `checkQuality` / `orthogonalQuality`. |

### WRITE

OpenFOAM `points`, `faces`, `owner`, `neighbour`, Fluent noktaları / yüzleri: `writeItems` (bayt bayt aynı dosya).

**Yazma hatası (sağlamlık).** Sahibin ikinci 13,8 M koşusu Fluent `.msh` yazılırken "terminate called after throwing
... write error" ile çöktü (büyük olasılıkla disk doldu). Neden: `FastOut::flush` hata fırlatıyor, yığın çözülürken
yıkıcı yeniden `flush` çağırıp ikinci kez fırlatıyordu → `std::terminate`. Şimdi:
* yıkıcı asla fırlatmaz; hata iletisi dosya adı, sistemin nedeni (`errno`, ör. "No space left on device") ve o
  dosyaya o ana kadar yazılan bayt sayısını içerir; `main` bunu `[STAGE] WRITE fail write error: cannot write
  <dosya>: <neden> (<n> bytes written ...)` satırıyla bildirir ve 1 ile çıkar; `duzlem_parcalar.json` da denetlenir;
* GUI (`polymesher_gui.py` `_volume_done`, `pmgui/bl_log.write_failure*`) yazma hatasını geçersiz ağdan ayırır:
  hiçbir şeyi `_invalid` klasörüne taşımaz, "Ağ üretildi ve denetimden geçti, ancak dosyalar diske YAZILAMADI"
  iletisini, nedeni ve disk alanı / dosya kilidi ipucunu gösterir; önceki geçerli ağ korunur;
* 2 / 4 GB üstü: yazıcılar hiç konumlanmaz (`fseek` / `ftell` yok), yalnız sıralı `fwrite`; sayaç 64 bit.
* Test: `tests/test_yazma_hatasi.py` (Fluent dosyası `/dev/full`: her yazma ENOSPC; çıkış kodu, `[STAGE] WRITE
  fail` satırı, iletideki neden, OpenFOAM dosyalarının önceden yazılmış olması, GUI metni).

## 4. (B) değişiklikleri

### 4.1 `planarColoring on` (varsayılan) — düzlem nokta taşıma geçişi karo renkleriyle

Eski geçiş: etkin düğümler artan numara sırasıyla, sıralı (bir düğümün ziyareti hücrelerindeki köşe koordinatlarını,
yüzlerinin düzlemlerini ve köşelerinin değişim işaretlerini okur; kendi koordinatını, yüzlerinin düzlemlerini ve
işaretlerini yazar). Sıralı sonucu veren paralel kip (`PM_PLANAR_PARALLEL=1`) bağımlılık derinliği yüzünden kazanç
vermiyordu (önceki rapor: 236 271 etkin düğüm, 4 003 düzey).

Yeni geçiş:
1. Taşınabilir düğümler başlangıç konumlarının Morton (Z) eğrisi sırasına dizilir (sınırlayıcı kutu = bu düğümlerin
   kutusu, eksen başına 18 bit; eşitlikte düğüm numarası) ve **512 düğümlük karolara** bölünür. Bölümleme iş
   parçacığı sayısından bağımsızdır.
2. İki karo, birinin bir düğümü ile ötekinin bir düğümü bir hücreyi paylaşıyorsa komşudur ((hücre, karo) çiftleri →
   sıralı, tekil). Karolar karo sırasıyla açgözlü boyanır (komşularının kullanmadığı en küçük renk).
3. Her taramada etkin düğümler (renk, karo, Morton konumu) sırasına dizilir; renkler sırayla, **bir rengin karoları
   paralel**, her karo kendi içinde sırayla ziyaret edilir. Aynı renkteki iki karonun düğümleri hiçbir hücreyi
   paylaşmaz: ziyaretleri ayrık veriye dokunur. Olay numaraları (`lastChange` / `lastFail`) bu sıradaki konumdur.
   Sonuç, sıralı geçişin (renk, karo, Morton) sırasıyla koşulmasının sonucudur — **her iş parçacığı sayısında aynı**.
4. Doğrulama, geri koyma ve kesme değişmedi.

Ziyaret sırası değiştiği için ağ eski derlemeden farklıdır. `planarColoring off` eski sırayı (tek iş parçacığı) geri
getirir ve referansla bayt bayt aynı sonucu verir.

Kalite (OpenMP, 2 iş parçacığı; `tools/b_kalite.py --checkmesh`; aynı ikili, yalnız anahtar farklı):

| durum | geçiş sırası | oq min | oq<0,1 | oq<0,2 | non-ortho max | skewness max | tolerans üstü: taşıma sonrası | tolerans üstü: son | en kötü W | BL T (duvar yamaları) | CAPTRANS q p50 / p90 / p99 | checkMesh'te kalan denetimler |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| kutu | eski sıra (off) | 0.2035 | 0 | 0 | 64.97 | 3.73 | 667 | 52 | 0.172 | 0.68358097 | 1.508 / 2.076 / 2.502 | Concave cells |
| kutu | karo renkleri (on) | 0.2078 | 0 | 0 | 65.01 | 3.627 | 643 | 60 | 0.205 | 0.68358097 | 1.516 / 2.080 / 2.511 | Concave cells |
| new3ar | eski sıra (off) | 0.2 | 0 | 0 | 69.21 | 3.728 | 21664 | 5443 | 0.600 | 1.70538057 / 1.43621852 / 0.464433087 | 1.557 / 2.666 / 4.583 | (aynı) |
| new3ar | karo renkleri (on) | 0.2001 | 0 | 0 | 69.21 | 3.738 | 21714 | 5408 | 0.681 | 1.70538057 / 1.43621852 / 0.464433087 | 1.559 / 2.665 / 4.602 | (aynı) |
| new4 | eski sıra (off) | 0.2002 | 0 | 0 | 69.99 | 3.843 | 33111 | 9228 | 1.074 | 2.10848156 / 1.76501694 / 0.554920641 | 1.555 / 2.637 / 4.546 | face tets (699 yüz), Concave cells, small volume ratio |
| new4 | karo renkleri (on) | 0.2 | 0 | 0 | 69.99 | 3.92 | 32949 | 9187 | 1.074 | 2.10848156 / 1.76501694 / 0.554920641 | 1.554 / 2.646 / 4.577 | face tets (702 yüz), Concave cells, small volume ratio |
| sahip/hxt | eski sıra (off) | 0.1614 | 0 | 3 | 65.96 | 3.718 | 32991 | 6528 | 0.826 | 2.82727397 / 0.921154015 / 0.306834623 | 1.519 / 2.178 / 4.050 | face tets (43 yüz), Concave cells |
| sahip/hxt | karo renkleri (on) | 0.1614 | 0 | 3 | 65.96 | 3.718 | 33006 | 6509 | 0.794 | 2.82727397 / 0.921154015 / 0.306834623 | 1.520 / 2.180 / 4.034 | face tets (42 yüz), Concave cells |
| sahip/mesh | eski sıra (off) | 0.2 | 0 | 0 | 69.8 | 3.681 | 37217 | 7756 | 0.720 | 2.82727397 / 0.921154015 / 0.306901101 | 2.486 / 4.149 / 8.308 | face tets (511 yüz), Concave cells, small volume ratio |
| sahip/mesh | karo renkleri (on) | 0.2 | 0 | 0 | 69.8 | 3.669 | 37387 | 7929 | 0.695 | 2.82727397 / 0.921154015 / 0.306901101 | 2.477 / 4.142 / 8.313 | face tets (506 yüz), Concave cells, small volume ratio |
| buyuk | eski sıra (off) | 0.1807 | 0 | 1 | 66.19 | 3.902 | 22082 | 3234 | 0.564 | 1.85371405 / 0.681957322 / 0.250176605 | 1.517 / 2.162 / 4.058 | face tets (17 yüz), Concave cells |
| buyuk | karo renkleri (on) | 0.1807 | 0 | 1 | 65.89 | 3.902 | 21736 | 3210 | 0.564 | 1.85371405 / 0.681957322 / 0.250176605 | 1.518 / 2.162 / 4.058 | face tets (17 yüz), Concave cells |

Bütün koşular "mesh valid, all quality limits met" ile bitti. new3ar satırları ayrı bir oturumda alındı (checkMesh
çıktısında yalnız "başarısız" bilgisi kaydedildi; iki koşuda aynı).

checkMesh her iki durumda da aynı denetimlerde kalıyor (referans derlemede de kalan, polihedral ağa özgü "Concave
cells" ve bazı durumlarda "face tets" / "small volume ratio"; sayılar birkaç yüz farkla aynı). BL kalınlığı
(her duvar yaması, `[BL] final T`) bütün durumlarda **bit bit aynı** (katman noktaları düzlem adımında sabittir).

Karar: **varsayılan açık.** Kalite tabanı korunuyor (ortogonal kalite min ve 0,1 altı hücre aynı ya da daha iyi,
non-ortho / skewness sınır içinde, checkMesh'te yeni denetim kalmıyor, BL kalınlığı aynı, `[CAPTRANS]` q yüzdelikleri
%1 içinde); kesme sonrası tolerans üstünde kalan yüz sayısı 7 durumun 5'inde azaldı, 2'sinde arttı (kutu 52 → 60,
sahip/mesh 7756 → 7929; +%2,2), yani sıra değişikliğinin gürültüsü düzeyinde. Ölçülen paralel hızlanma bölüm 5'te.

### 4.2 `optimizeColoring on` (varsayılan kapalı) — iyileştirici taramaları karo renkleriyle

Aynı karo düzeni, bu kez her taramanın etkin noktaları üzerinde (iyileştiricinin bir ziyareti noktanın hücrelerine ve
onların yüz komşularına dokunur: iki karo, bu genişletilmiş hücre kümeleri kesişiyorsa komşudur). Sonuç her iş
parçacığı sayısında aynıdır (kutu: 1 / 2 / 4 / 8 iş parçacığı bayt bayt aynı).

| durum | ayar | oq min | oq<0,1 | non-ortho max | skewness max | tolerans üstü: önce | taşıma sonrası | son | en kötü W | BL T swirler / walls | BL d1 swirler / walls | CAPTRANS q p50 / p90 / p99 | checkMesh'te kalan |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| kutu | varsayılan | 0.2078 | 0 | 65.01 | 3.627 | 30023 | 643 | 60 | 0.205 | 0.68358097 | 0.187785468 | 1.516 / 2.080 / 2.511 | Concave cells |
| kutu | optimizeColoring on | 0.203 | 0 | 65.09 | 3.65 | 30335 | 982 | **166** | **0.489** | 0.683699913 | 0.187785468 | 1.513 / 2.079 / 2.533 | Concave cells |
| new3ar | varsayılan | 0.2002 | 0 | 69.21 | 3.728 | 123099 | 21644 | 5445 | 0.617 | 0.464433087 | 0.127069239 | 1.557 / 2.665 / 4.593 | face tets (406), Concave cells |
| new3ar | optimizeColoring on | 0.2001 | 0 | 68.78 | 3.816 | 122952 | 21488 | 5335 | **0.879** | 0.463376926 | 0.127251994 | 1.556 / 2.656 / 4.457 | face tets (380), Concave cells, **Faces with small volume ratio** |

(Son derleme, 2 iş parçacığı, `tools/b_kalite.py --checkmesh`.)

Karar: **varsayılan kapalı.** Ortogonal kalite, non-ortho / skewness ve BL kalınlığı (%0,3 içinde) korunuyor, ama
kutu'da kesme sonrası tolerans üstünde kalan yüz 60 → 166 ve en kötü çarpıklık 0,20 → 0,49; new3ar'da kalan yüz
azalıyor (5445 → 5335) ama en kötü çarpıklık 0,62 → 0,88 ve checkMesh'te yeni bir denetim ("Faces with small volume
ratio") kalıyor. "PLANAR'da tolerans üstü belirgin artmamalı / yeni zorunlu hata olmamalı" koşulları sağlanmıyor.
(Önceki bir ara derlemeyle new3ar'da kalan yüz 5443 → 5796 çıkmıştı: sonuç sıraya duyarlı.) Ayrıca varsayılan sıralı-paralel taramanın (`runOrdered`) ölçülen kritik yolu
geniş (bölüm 5: paralellik üst sınırı ~16–37), yani tam (A) yol da çok çekirdekte ölçeklenebilir.

### 4.3 `cleanupPartial on` (varsayılan) — topolojik temizliğin kısmi kabulü

Eski davranış: kısa kenar / küçük yüz temizliği bütün ağ için tek bir genel denetimden geçer; sınır dışı hücre sayısı
bir artarsa bütün işlemler geri alınır. Sahibin üç koşusunda da (253 k, 2,1 M, 13,8 M) böyle oldu: 13,8 M'de
2 373 kenar + 122 813 yüz işlemi, "sinir disi hucre 167 -> 169" yüzünden atıldı (187 s iş boşa).

Yeni: genel denetim reddederse, sonuçta kötüleşen hücreler (şimdi sınır dışı / geçersiz, önce değil; hücre
numaraları temizlikte korunur) **ve yüz komşuları** engellenir — bu hücrelere dokunan hiçbir birleştirme yapılmaz
(`pmd::Work::blockedCell`) — ve temizlik aynı ağdan yeniden yapılır; en çok 3 tur, olmazsa eskisi gibi tümü geri
alınır. Kabul ölçütü aynıdır (genel denetim). Günlük: `[TOPO] kismi_kabul tur=1: ... engellendi` ve
`[TOPO] kismi_kabul tur=1 engellenen_hucre=.. engellenen_islem=..`. Sonuç her iş parçacığı sayısında aynıdır
(kutu, `maxNonOrtho 60`, 1 / 2 / 4 / 8: bayt bayt aynı).

Ölçülen: `kutu.cfg` + `maxNonOrtho 60` (bu sürümde temizliği reddedilen tek bulduğum durum): eski: "nokta 158559 ->
158418, sinir disi hucre 0 -> 2: GERI ALINDI"; yeni: 1. turda 14 hücre engellendi, 2 işlem yapılmadı, "nokta 158559
-> 158419, sinir disi hucre 0 -> 0: kabul" (141 birleştirmenin 140'ı tutuldu). Son ağ: ortogonal kalite min 0,2039 →
0,2078, 0,25 altı hücre 28 → 25, non-ortho max 55,94 (aynı), tolerans üstü düzlem yüzü 141 → 143, "mesh valid, all
quality limits met". `run/sahip/hxt.cfg`, sahibin 253 k ayarlarına yakın bir cfg (`faceSizing local`,
`narrowFaceCells 1`, `volumeSizeScale 0.8`, `maxVolumeRatio 20`, 3 katman; 260 458 hücre), `buyuk.cfg`, new3ar:
bu sürümde temizlik ilk turda kabul ediliyor ("sinir disi hucre 285 -> 285", "216 -> 216", "166 -> 166",
"175 -> 175"), yani anahtar bu durumlarda hiçbir şeyi değiştirmez (çıktı `cleanupPartial off` ile aynı). Sahibin
reddedilen koşusu bu depodaki kaynakla yeniden üretilemedi (sahibin cfg'si yok; günlükteki ikili farklı).

Karar: **varsayılan açık** — reddedilmeyen durumlarda etkisi yok, reddedilen tek ölçülen durumda kalite tabanı
korundu ve iyileşti. Bedeli: reddedilen durumda temizlik bir (en çok üç) kez daha koşar.

## 5. Ölçümler

Makine: 2 çekirdek, 7 GB; **başka bir ajanla paylaşılıyor**. Ölçümler boyunca diğer ajan sürekli bir çekirdeği
(TET koşularında iki çekirdeği) kullandı; yük ortalaması 2,3 – 3,3 arasıydı. Sonuç: **1 iş parçacıklı koşularda
bile duvar süresi CPU süresinden %10 – 45 uzun**, 2 iş parçacıklı koşularda çoğu aşamada ikinci çekirdek fiilen yoktu
(`cpu_s ≈ süre`). Bu yüzden:

* Paralel pay **1 iş parçacığıyla, `PM_PROF` sayaçlarıyla** ölçüldü (her paralel bölgenin duvar süresi; yük her iki
  pay üzerinde aynı oranda etkili olduğu için oran anlamlıdır).
* 1 → 2 iş parçacığı süreleri aşağıda olduğu gibi verilmiştir; ikinci çekirdeğin gerçekten kullanılabildiği yer
  `cpu_s / süre > 1` ile görülür. Temiz bir 2 / 4 / 24 çekirdek ölçümü bu makinede yapılamadı.
* 24 çekirdek süreleri **tahmindir** (Amdahl, `tools/amdahl.py`), ölçüm değildir.

### 5.1 Paralel pay (1 iş parçacığı, `PM_PROF=1`, son kod, varsayılan ayarlar)

`buyuk.cfg` (471 372 hücre, 2,63 M yüz), ikili = bu dalın son derlemesi:

| aşama | süre W s | paralel bölge P s | sıralı geçiş O s (iyileştirici) | O'nun paralellik üst sınırı B | seri S s | (P+O)/W | 24 çekirdek tahmini s | tahmini hızlanma |
|---|---|---|---|---|---|---|---|---|
| POLY | 15.07 | 12.75 | 0.34 | 27.9 | 1.99 | 0.87 | 2.5 | 6.0x |
| BLJOIN | 1.55 | 0.23 | 0 | – | 1.31 | 0.15 | 1.3 | 1.2x |
| POLYQUALITY | 17.97 | 12.11 | 2.59 | 35.0 | 3.27 | 0.82 | 3.9 | 4.6x |
| PLANAR | 25.18 | 23.62 | 0 | – | 1.56 | 0.94 | 2.5 | 9.9x |
| CHECK | 6.93 | 4.94 | 0 | – | 2.00 | 0.71 | 2.2 | 3.2x |
| WRITE | 2.04 | 1.33 | 0 | – | 0.72 | 0.65 | 0.8 | 2.6x |
| **toplam** | **68.8** | | | | | | **13.3** | **5.2x** |

Sahibin `run/sahip/hxt.cfg` ağı (431 005 hücre, 2,27 M yüz), aynı ölçü (`planarColoring on`; ikili bir önceki ara
derleme, aşağıdaki A değişikliklerinin birkaçı henüz yoktu):

| aşama | W s | P s | O s | B | S s | (P+O)/W | 24 çekirdek tahmini s | tahmini hızlanma |
|---|---|---|---|---|---|---|---|---|
| POLY | 13.12 | 10.20 | 0.74 | 15.8 | 2.17 | 0.83 | 2.6 | 5.0x |
| BLJOIN | 1.66 | 0.14 | 0 | – | 1.52 | 0.08 | 1.5 | 1.1x |
| POLYQUALITY | 18.45 | 10.44 | 4.52 | 36.8 | 3.50 | 0.81 | 4.1 | 4.5x |
| PLANAR | 20.86 | 19.49 | 0 | – | 1.36 | 0.93 | 2.2 | 9.6x |
| CHECK | 5.98 | 4.15 | 0 | – | 1.83 | 0.69 | 2.0 | 3.0x |
| WRITE | 1.78 | 1.11 | 0 | – | 0.67 | 0.63 | 0.7 | 2.5x |
| **toplam** | **61.8** | | | | | | **13.2** | **4.7x** |

Aynı ağda `planarColoring off` (yalnız A değişiklikleri): PLANAR (P+O)/W = 0,63, 24 çekirdek tahmini 8,5 s (2,5x);
eski sıralı geçiş tek başına 6,7 s seri kalıyordu. `planarColoring on` ile PLANAR'ın seri payı 7,9 s → 1,4 s.

`B` = sıralı iyileştirici taramalarının ziyaret sayısı / kritik yol uzunluğu (`[PROF] ... sirali_tarama`):
buyuk'ta POLYQUALITY 37 894 ziyaret, kritik yol 1 082 (B = 35); hxt'de 56 053 / 1 525 (B = 36,8). Yani varsayılan
tam (A) sıralı-paralel yürütme 24 çekirdeği kuramsal olarak doldurabilir; tahmin `O / min(24, B)` kullanır
(zamanlayıcı ek yükü dahil değil).

### 5.2 1 ve 2 iş parçacığı (ölçülen; paylaşılan makine)

`buyuk.cfg`, A değişiklikleri (yeni ikili `planarColoring off` ile; çıktılar referansla bayt bayt aynı), tek koşu,
aşama süreleri s:

| iş parçacığı | ikili | toplam duvar | toplam CPU | POLY | BLJOIN | POLYQUALITY | PLANAR | CHECK | WRITE | tepe RSS MB |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | referans | 129.4 | 95.5 | 20.31 | 2.31 | 19.56 | 34.89 | 7.07 | 1.77 | 1414 |
| 1 | yeni | 117.0 | 102.8 | 15.43 | 1.52 | 18.87 | 32.01 | 10.87 | 3.11 | 1337 |
| 2 | referans | 151.9 | 106.7 | 18.91 | 2.34 | 24.34 | 41.25 | 10.43 | 3.51 | 1697 |
| 2 | yeni | 122.2 | 113.0 | 17.07 | 1.68 | 21.32 | 27.37 | 8.22 | 2.94 | 1521 |

`buyuk.cfg`, son kod, varsayılan (`planarColoring on`), `PM_PROF=1`: 1 iş parçacığı POLY 15.07 / POLYQUALITY
17.97 / PLANAR 25.19 / CHECK 6.93 / WRITE 2.05 s; 2 iş parçacığı 17.97 / 22.17 / 27.66 / 8.34 / 2.84 s — bu koşuda
her aşamada `cpu_s ≈ süre` (ör. PLANAR 27.66 s duvar, 27.85 s CPU): ikinci çekirdek diğer ajandaydı, ölçüm
hızlanma hakkında bilgi vermiyor.

`run/sahip/hxt.cfg` (431 005 hücre), `PM_PROF=1`, iki tekrar (en küçüğü; parantez içinde öteki):

| ölçü | 1 iş p., eski sıra (off) | 2 iş p., eski sıra (off) | 1 iş p., karo renkleri (on) | 2 iş p., karo renkleri (on) |
|---|---|---|---|---|
| PLANAR aşaması s | 21.59 (29.15) | 23.02 (23.29) | 20.86 (24.44) | **13.70** (14.12) |
| PLANAR CPU s | 21.34 | 22.86 | 20.35 | 23.19 |
| düzlem geçişi s (11 tarama) | 6.71 (10.09) | 6.36 (6.54) | 5.35 (7.18) | **2.98** (3.06) |
| POLYQUALITY s | 19.87 (26.51) | 20.48 (21.59) | 18.45 (27.78) | 14.72 (21.77) |
| iyileştirici taramaları s (A, sıralı-paralel) | 6.40 (7.98) | 5.95 (5.95) | 5.26 (8.26) | 3.62 (6.11) |

Okuma: karo renkli düzlem geçişi ikinci çekirdek varken 5,35 → 2,98 s (1,8x), PLANAR aşaması 20,9 → 13,7 s
(1,5x; CPU 23,2 s: iki çekirdek kullanıldı). Tek iş parçacığında karo sırası eski sıradan yavaş değil (5,35 / 6,71 s;
Morton sırası önbelleğe iyi geliyor). Varsayılan (A) iyileştirici taramaları ikinci çekirdekle 5,3 → 3,6 s (1,5x)
ölçüldü; aynı ayarla ikinci tekrar 6,1 s (o sırada çekirdek yoktu). POLY / CHECK / WRITE'ın 2 iş parçacıklı
koşularında `cpu_s ≈ süre` idi (ikinci çekirdek yok), bu yüzden bu aşamalar için temiz bir 1 → 2 hızlanma sayısı yok.

### 5.3 Sahibin ağı için tahmin (24 çekirdek) — TAHMİN

Varsayım: süreler hücre sayısıyla doğrusal (13,8 M / 0,471 M = 29,3 kat), bu makinenin bir çekirdeği sahibinkine
eşit, bellek bant genişliği sınırı yok. `tools/amdahl.py prof_t1.txt --n 24 --olcek 29.3` (buyuk profili):

| aşama | sahibin ölçümü (eski kod, 24 çekirdek) | 1 çekirdek tahmini (yeni kod) | 24 çekirdek tahmini (yeni kod) |
|---|---|---|---|
| POLY | 383 s | 442 s | 74 s |
| BLJOIN | 32 s | 45 s | 39 s |
| POLYQUALITY | 509 s | 527 s | 114 s |
| PLANAR | 444 s | 738 s | 75 s |
| CHECK | 144 s | 203 s | 65 s |
| WRITE | 42 s | 60 s | 23 s |
| **toplam** | **1554 s (25,9 dk)** | **2014 s** | **388 s (6,5 dk)** |

Eski kodun 24 çekirdekteki süresi, yeni kodun 1 çekirdek tahmininin %77'si: eski kod gerçekten büyük ölçüde tek
çekirdekte çalışıyordu (tutarlı). Tahminin en büyük belirsizlikleri: bellek bant genişliği (yüz / hücre döngüleri
belleğe bağlı; 24 çekirdekte P/24 iyimserdir), sıralı-paralel iyileştiricinin zamanlayıcı ek yükü, Windows'ta
OpenMP iş parçacığı başlatma maliyeti, `renumberCells`'in seri CM kuyruğunun büyük ağda önbellek davranışı (sahipte
40,9 s ölçülmüştü; buyuk'ta toplam 0,64 s, 29,3 katı 19 s eder). Sahibin makinesinde ölçüm için bölüm 8.

### 5.4 Sahibin gerçek profili (13,8 M hücre, 24 çekirdek, eski kod; `ref/kullanici_13M_kosulari.log`) ve karşılığı

| zamanlayıcı (sahip, s) | bu çalışmada |
|---|---|
| topological cleanup 187,2 (kısa kenar 80,1; çalışma kopyası 56,5; küçük yüz 18,9) — sonuç GERİ ALINDI | kopya + geometri + aday aramaları paralel (A); birleştirme dizisi seri; reddedilen sonuç artık kısmen tutuluyor (B, 4.3) |
| collapseTinyBadFaces 81,7 (kendi 64,6) | paralel (A) |
| volume transition: local improvement 81,1 (kendi 73,3) | tarama başına O(nokta) işler kaldırıldı + paralel hacim (A) |
| checkQuality 82,7 (7 çağrı) | tamamen paralel (A) |
| optimizeQuality 80,8 | bölge / nokta kümesi paralel, taramalar sıralı-paralel (A) |
| buildDual 74,5 | tet yüz / kenar listeleri paralel (A); iç yüzler zaten paraleldi; sınır kısımları seri |
| volume transition report 74,3 (kendi 45,9) | hacimler ve sıralamalar paralel (A) |
| dual: ring statistics 66,1; topology verification 35,8 | paralel (A); `dualRingReport off` / `dualVerify off` ile kapatılabilir |
| assemble 61,0 (4 çağrı) | paralel (A) |
| smoothing: working copy 55,7; target search 59,7 | kopya ve geometri paralel (A); geçişler seri |
| renumberCells 40,9 | CSR, çevre BFS'leri, yüz sıralaması paralel (A); CM kuyruğu seri |
| orthogonal quality report 33,8 | paralel (A) |
| cap transition report 28,3 | hacim / merkez ve yüz taramaları paralel (A); kap başına ölçüm seri |
| planar faces: splitting 86,9 (kendi 26,1; bookkeeping 18,6; mesh with the pieces 9,6) | parçalı ağ, onarım kararları, muhasebe paralel (A) |
| planar faces: point motion | karo renkli paralel geçiş (B, 4.1) + paralel doğrulama (A) |
| writeOpenFoam 5,0; writeFluent 9,1 | paralel biçimlendirme (A); yazma hatası düzeltmesi |
| not covered by any timer 137 | ölçülmedi |

Çalışma kopyalarının (temizlik, yumuşatma) tümüyle kaldırılması (yerinde çalışma + geri alma kaydı) yapılmadı:
`pmd::Work` kendi geometri / komşuluk dizilerini tutar; kopya ve geometri kurulumu artık paraleldir.

### 5.5 Kalan seri sıcak noktalar (buyuk, 1 iş parçacığı, `self_seri`)

| kalem | seri s | not |
|---|---|---|
| iyileştirici taramaları (POLYQUALITY) | 2.59 | A sıralı-paralel (B = 35); 1 iş parçacığında seri yol |
| temizlik: kısa kenar birleştirmeleri | 1.39 | `tryMerge` dizisi sırayla (her birleştirme sonrakilerin girdisini değiştirir) |
| BL birleşimi: katman sütunları | 1.07 | yan yüz eşlemesi hash tablosuyla, ilk gelen sırası sonucu belirler |
| kap geçişi raporu (kap başına ölçü) | 1.00 | grup döngüsü ortak işaret dizisi kullanıyor |
| düzlem nokta taşıma: doğrulama / geri koyma (seri kısım) | 0.62 | izleyici güncellemesinin işaret / sayaç kısmı |
| hacim geçişi raporu (`computeStats` yüz döngüsü, ortalamalar) | 0.55 | |
| düzlem kesme (seri kısım) | 0.44 | |
| yumuşatma geçişleri | 0.31 | Gauss-Seidel; renklendirilmedi |
| CM kuyruğu (`renumberCells`) | 0.21 | doğası gereği sıralı |


### 5.6 v33 PLANAR seri kalıntıları (dal `opt/planar`; ayrıntı `DEGISIKLIK_planar.md`)

`PM_PROF=1 PM_THREADS=1`, `tools/amdahl.py --n 24` (paylaşılan makine; temiz koşu: duvar ≈ CPU):

| vaka | ikili | PLANAR W s | S s (seri) | S / W | T(24) tahmini s |
|---|---|---|---|---|---|
| kutu_300k | v32.1 | 11.71 | 0.87 | %7,4 | 1.3 |
| kutu_300k | v33 | 11.74 | 0.36 | %3,1 | 0.8 |
| swirler_255k (yüklü) | v32.1 | 24.08 | 1.75 | %7,3 | 2.7 |
| swirler_255k (yüklü) | v33 | 24.15 | 0.74 | %3,1 | 1.7 |

13,8 M hücreye doğrusal ölçekle (`--olcek 47.1`, kutu_300k): PLANAR 24 çekirdek tahmini 62 s → 39 s (TAHMİN).
Kalan seri kısım: geri koyma / neden muhasebesi (sıraya bağlı), sıralı kayan nokta toplamları (`make()`), karo
renklendirmesinin açgözlü döngüsü, büyük dizilerin sıfırlanması. `PM_PROF` artık her zamanlayıcı için `self_seri`
(paralel bölge dışında kalan kendi süresi) yazar.

## 6. Doğrulama

Son kaynakla (son commit'in derlemesi; seri derleme aynı kaynaktan `-fopenmp` olmadan):

| küme | ne | iş parçacığı | sonuç |
|---|---|---|---|
| (A) kutu, sec, new3ar, new4, sahip/hxt, sahibin 253 k ayarına yakın cfg (`maxVolumeRatio 20`, birleştirmeli `collapseTinyBadFaces`) | yeni ikili `planarColoring off; cleanupPartial off` ↔ `polyMesher_ref`: 10 / 8 / 9 dosya + günlük bayt bayt | 1 ve 4 | 12 / 12 özdeş |
| (A) `run/periodic/*.cfg` (50) + `run/accept/*.cfg` (55), `PM_VERIFY=1` | aynı karşılaştırma (12'si beklenen hata durumu, çıkış kodu 1, ikisinde aynı) | 2 | 105 / 105 özdeş |
| (A) seri derleme | kutu, new3ar ↔ referans | – | özdeş |
| (A) buyuk | aynı karşılaştırma (önceki ara derleme) | 1 ve 2 | özdeş |
| (B, varsayılan) kutu, sec, new3ar, sahip/hxt | iş parçacığı bağımsızlığı (`tools/is_parcacigi_esitligi.py`) + seri derleme | 1, 2, 4, 8, 24, seri | 4 × 6 koşu, hepsi özdeş |
| (B, varsayılan) periodic + accept (105) | iş parçacığı bağımsızlığı | 1 ve 3 | 105 / 105 özdeş |
| `optimizeColoring on` | kutu, new3ar | 1, 2, 4, 24 | özdeş (ara derleme) |
| `cleanupPartial` reddedilen durum (kutu + `maxNonOrtho 60`) | iş parçacığı bağımsızlığı | 1, 2, 4, 8 | özdeş |
| `PM_VERIFY=1` (artımlı denetimlerin tam taramayla bit bit karşılaştırması) | periodic + accept (yukarıda), kutu ve sec varsayılan ayarlarla | 2–3 | hata yok |

Testler (son ikili): kabul kümesi `kabul_testi.py --hepsi --varyant first --checkmesh`: 411 denetim, **339 geçti /
0 zorunlu kaldı / 2 zorunlu olmayan kaldı** (öncekiyle aynı); `pytest tests`: **330 geçti, 2 atlandı** (326 + yeni
`test_yazma_hatasi.py` 4); `tests/cpp/*.cpp` 8 dosya: 51, 95, 109, 191, 83, 83, 108, 75 denetim, 0 hata;
`bench/test_periodic.py`: ALL PASSED.

Windows: `x86_64-w64-mingw32-g++-posix -O2 -std=c++17 -fopenmp ... -static` hatasız ve uyarısız derlendi (son
kaynak; `GetProcessTimes` KERNEL32'den bağlandı); çalıştırılarak denenmedi (bu makinede wine yok).

## 7. Yapılmayanlar / sınırlar

* **Temiz çok çekirdek ölçümü yok.** Makine iki çekirdekli ve paylaşımlıydı; 2 iş parçacıklı koşuların çoğunda
  ikinci çekirdek kullanılamadı (bölüm 5.2). 24 çekirdek sayıları Amdahl tahminidir; bellek bant genişliği, OpenMP
  ek yükü ve yük dengesizliği hesaba katılmadı (iyimser).
* **Seri kalanlar** (bölüm 5.4): temizlikteki birleştirme dizisi, BL birleşiminin sütun / yan yüz kurulumu,
  yumuşatma geçişleri, kap geçişi raporunun kap başına ölçümü, `computeStats`'ın yüz döngüsü, Cuthill-McKee
  kuyruğu. Hepsi ya sıraya bağlı (sonuç sırayı içerir) ya da küçük; bir sonraki adım için adaylar: yumuşatma
  geçişlerine aynı karo renklendirmesi (B), BL birleşiminde yan yüzlerin kenar anahtarıyla sıralanıp paralel
  eşlenmesi (A; indeks sırası yeniden üretilmeli), `computeStats`'a hücre → yüz listesi verilmesi (A).
* **`optimizeColoring`** çalışıyor ve iş parçacığından bağımsız, ama düzlem sonucunu kötüleştirdiği için varsayılan
  değil (4.2). Varsayılan iyileştirici yolu tam (A) sıralı-paraleldir; ölçeklenmesi bağımlılık zincirleriyle sınırlı
  (B ≈ 16 – 37).
* **`PM_PROF` bölge sayacı** `pm_dual.hpp` içindeki paralel döngüleri (aday aramaları) görmez (bağımsız başlık): bu
  süreler "seri" sayılır, gerçek paralel pay biraz daha yüksektir. `parallelSort` / `sortTotal`'ın son birleştirme
  adımları paralel bölge olarak sayıldı (tam ölçeklenmez).
* **`sortTotal` ve `std::sort`**: aynı dizide hem -0 hem +0 bulunursa (raporlanan değerlerde oluşmuyor) yüzdelik
  satırında "-0.000" / "0.000" farkı çıkabilirdi; ağ dosyaları bundan etkilenmez.
* **Windows**: MinGW-w64 GCC 13 (posix) ile `-fopenmp` çapraz derlemesi hatasız (bölüm 6); bu makinede Windows
  ikilisi çalıştırılamadı (wine yok), `GetProcessTimes` ve `threads 0` davranışı Windows'ta koşturularak
  doğrulanmadı. Kullanılan OpenMP özellikleri: `parallel`, `for` (`static` / `dynamic`), `barrier`, `single`,
  `atomic` / `atomic capture`, `omp_in_parallel`, `omp_get_thread_num` — GCC 10+ libgomp'ta var. CAS için GCC
  yerleşikleri (`__sync_bool_compare_and_swap`, `__atomic_load_n`).
* Kod biçimi: `ParScope` eklenen bazı paralel bölgeler yeni bir `{ }` bloğuna alındı; girinti otomatik
  biçimlendirilmedi (diğer dalla birleşme çakışmasını büyütmemek için).

## 8. Sahibin makinesinde ölçüm

```
# 1) Aşama süreleri ve kullanılan çekirdek: her [STAGE] ... end satırında cpu_s / süre ~ çekirdek sayısı
grep "\[STAGE\] .* end" log.txt

# 2) Paralel pay ve kalan seri sıcak noktalar (ağ değişmez; birkaç % ek süre)
set PM_PROF=1            (Windows cmd; PowerShell: $env:PM_PROF=1)
polyMesher.exe swirler.cfg > prof.txt
#   [PROF] <AŞAMA> paralel_bolge_s=... seri_s=... paralel_oran=...
#   [PROF] <AŞAMA>   <zamanlayıcı> ... self_seri <s>     (paralel bölge dışında kalan kısım)
#   [PROF] POLYQUALITY sirali_tarama ... paralellik_ust_siniri=...

# 3) Amdahl tahmini (tek iş parçacığıyla alınmış PM_PROF günlüğünden, 24 çekirdek)
set PM_THREADS=1
polyMesher.exe swirler.cfg > prof1.txt
python tools/amdahl.py prof1.txt --n 24

# 4) Gerçek ölçekleme: aynı cfg, PM_THREADS=1, 6, 12, 24; [STAGE] süreleri karşılaştırılır
# 5) İş parçacığı sayısından bağımsızlık
python tools/is_parcacigi_esitligi.py --ikili polyMesher.exe --durum swirler.cfg --is-parcacigi 1,4,24
```

`threads 0` (ya da cfg'de `threads` yoksa) = `omp_get_num_procs()` (Windows'ta mantıksal işlemci sayısı; 24
fiziksel çekirdek + hiper iş parçacığında 48). Hiper iş parçacığı bellek bant genişliğine bağlı döngülerde genelde
kazanç vermez; `threads 24` ile karşılaştırmak yararlı olur (sonuç iki durumda da aynıdır).
