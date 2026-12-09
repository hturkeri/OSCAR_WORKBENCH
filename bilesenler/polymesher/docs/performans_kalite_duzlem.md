# POLYQUALITY ve PLANAR aşamaları: performans ve bellek çalışması

Kapsam: en pahalı iki aşama — **POLYQUALITY** (kalite iyileştirici, ortogonal kalite cilası, dual temizlik ve
yumuşatma, hacim oranı) ve **PLANAR** (nokta taşıma, artımlı kalite denetimi, yüz kesme).

Bu çalışma **saf optimizasyondur: üretilen ağ değişmez.** Her durum ve her ayar için yazılan dosyalar (`points`,
`faces`, `owner`, `neighbour`, `boundary`, Fluent `.msh`, `bl_kayit.json`, `kap_arayuz.csv`, `duzlem_parcalar.json`)
referans ikilisinin (`polyMesher_ref`, değişiklik öncesi derleme) dosyalarıyla **bayt bayt aynıdır**; günlükteki sonuç
sayıları (süre rakamları dışında) aynıdır; sonuç iş parçacığı sayısından bağımsızdır (seri derleme, OpenMP 1 / 2 / 4).
Son basamağı bile değiştirebilecek hiçbir şey yapılmadı: kayan nokta toplamlarının sırası, dolaşma sırası ve eşitlik
bozucular aynen korundu. Aşağıda her değişiklik için "neden tam (exact)" açıklaması vardır.

Paylaşılan veri yapılarının (ağ kabı `PolyMesh`, yüz / hücre dizileri, `faceGeom` imzası, `Quality`, `RawFace`,
`assemble`) yerleşimi ve arayüzü **değiştirilmedi**. Aşama içinde kullanılan yerel yapılar değişti:
`QualityTracker` / `QualityOptimizer` (polyMesher.cpp), `pmd::Work` içindeki `pf` / `cf` (pm_dual.hpp; artık
`pmd::RowList`), `planarMove` / `planarSplit` yerel dizileri (pm_planarhost.hpp).

## 1. Ölçüm yöntemi

- Makine: 2 çekirdek, **başka bir ajanla paylaşılıyor** (ölçümler sırasında yük ortalaması çoğunlukla 2 – 2,7).
  Duvar saati gürültülüdür; bu yüzden her ölçüm en az 3 kez tekrarlandı, **en küçük değer ve yayılım** verildi ve
  duvar saatinin yanında **kullanıcı + sistem CPU süresi** ölçüldü (`os.wait4` → `rusage`; tepe RSS de buradan).
- `tools/perf_karsilastir.py`: referans ve yeni ikiliyi ayrı geçici dizinlerde koşturur, yazılan bütün dosyaları bayt
  bayt karşılaştırır, günlüğü süre rakamları silinerek karşılaştırır, aşama sürelerini (`[STAGE] ... end <s>s`), CPU
  süresini ve tepe RSS değerini tablolar (`--md`). `--ayar "anahtar değer"` ile varsayılan dışı ayarlar,
  `--is-parcacigi 1,2,4` ile iş parçacığı sayıları, `--tekrar N` ile tekrar sayısı verilir.
- `PM_PROF=1` (yeni tanılama, ağı etkilemez): her aşamanın sonunda o aşamada çalışan zamanlayıcılar (kendi süresi,
  çağrı sayısı), aşamanın CPU süresi ve bellek (anlık / o ana kadarki tepe, `/proc/self/status`); ayrıca 0,02 s'den
  uzun her zamanlayıcı bittiğinde bir satır (süre, CPU, bellek). Tepe belleğin hangi adımda oluştuğu bununla bulundu.
- `PM_VERIFY=1` (yeni öz-denetim, yalnız test için): artımlı kalite denetiminin ve artımlı ortogonal kalitenin her
  sonucu tam taramayla (`checkQuality`, `orthogonalQuality`) bit bit karşılaştırılır, izleyicinin topoloji parmak
  izi denetlenir; fark varsa koşu hata ile durur. Aşağıdaki doğrulama koşularının bir bölümü bu açıkken yapıldı.
- `gprof` (seri derleme, `-pg`), `valgrind --tool=massif` (kutu durumu), kodun kendi zamanlayıcıları.
- Durumlar: kutu `run/kutu.cfg` (38 044 hücre), swirler `run/new3ar.cfg` (127 634 hücre) ve `run/new4.cfg`
  (148 708 hücre), periyodik sektör `run/sec.cfg`, **büyük durum `run/buyuk.cfg`** (new3ar'ın `minSize 0.172`,
  `maxSize 2.75` ile inceltilmişi: 471 372 hücre, 1 915 743 nokta, 2 626 464 yüz).

## 2. Önceki durum (profil)

Görev tanımındaki başlangıç ölçümü (swirler new3ar, OpenMP derlemesi, sakin makine): duvar 31,0 s, CPU 33,1 s, tepe
RSS 630 MB; POLYQUALITY 9,4 s, PLANAR 5,5 s. Koşu neredeyse tümüyle seri.

### 2.1 Aşama içi dağılım (swirler, seri derleme, `PM_PROF=1`, referans kod; makine yüklüyken)

| POLYQUALITY (12,86 s) | süre s | çağrı |
|---|---|---|
| `optimizeQuality` (kendi süresi; izleyici kurulumları dahil) | 3,99 | 4 |
| ortogonal kalite cilası (kendi süresi; her çağrıda yeni izleyici) | 2,23 | 3 |
| `checkQuality` (tam tarama) | 2,08 | 9 |
| `orthogonalQuality` (tam tarama) | 1,66 | 13 |
| yumuşatma (hedef arama / pertürbasyon) | 1,20 | 1 |
| topolojik temizlik (kısa kenar / küçük yüz) | 1,01 | 1 |
| kenar / yüz oranı istatistiği | 0,25 | 2 |

| PLANAR (6,34 s) | süre s | çağrı |
|---|---|---|
| nokta taşıma | 3,83 | 1 |
| kesme (kendi süresi) | 0,98 | 1 |
| `checkQuality` (tam tarama, kesme turları) | 0,67 | 3 |
| `orthogonalQuality` (tam tarama) | 0,47 | 4 |

Nokta taşıma içinde (11 tarama, `PM_DIAG=1`): geçişlerin toplamı 1,6 s, **doğrulama 2,3 s** (her turda bütün ağ
üzerinde `orthoCells` + referans kopyaları), kalanı kurulum.

### 2.2 Fonksiyon düzeyi (gprof, seri, swirler; yalnız bu iki aşamaya ait satırlar)

| fonksiyon | kendi süresi s | çağrı |
|---|---|---|
| `QualityOptimizer::eval` | 2,20 | 520 831 |
| `planarFaces` (satır içine alınmış `planarMove` geçişi + kesme) | 1,51 | 2 |
| `checkQuality` | 1,41 | 16 |
| `orthogonalQuality` | 1,11 | 18 |
| `QualityTracker::faceEval` | 0,70 | 8 750 291 |
| `pln::measure` | 0,54 | 10 127 186 |
| `planarMove` doğrulama lambda'sı | 0,48 | 57 |
| `QualityTracker` kurucusu (kendi; çocuklarıyla çağrı başına 0,25 s) | 0,37 | 10 |
| `pmd::Work::cellJ` | 0,36 | 1 648 411 |
| `QualityOptimizer::centre` | 0,26 | 3 323 548 |

Sonuç: zamanın büyük kısmı asıl işte (taşıma denemeleri) değil, **aynı ağın tekrar tekrar baştan taranmasında**
gidiyordu: 16 tam `checkQuality`, 18 tam `orthogonalQuality`, 10 izleyici kurulumu (her biri bütün komşuluk
listelerini ve geometriyi yeniden kurar), yumuşatmada her geçişte bütün hücrelerin `cellJ` değeri (1,65 milyon çağrı),
düzlem doğrulamasında her turda bütün hücrelerin ortogonal kalitesi.

### 2.3 Bellek

Swirler, seri, referans kod, `PM_PROF` bellek izleri (MB): BLJOIN sonu 387 → temizlik başındaki `checkQuality` 433 →
**topolojik temizlik 563** → temizlik sonrası 579 → cila 590 (koşunun tepesi). glibc serbest bırakılan belleği geri
vermediği için RSS düşmez; tepeyi **temizlik adımı** belirliyordu: aynı anda eski ağ + düzenlenebilir kopya
(`pmd::Work`: yüz listesi kopyası, nokta→yüz ve hücre→yüz için satır başına bir yığın bloğu, geometri) + yeni yüz
listesi (`RawFace`) + yeni ağ.

massif (kutu, seri): yığın tepesi 169,5 MB, `dualCleanup` içinde. Tepe anındaki en büyük kalemler: `buildDual`
(önceki aşamadan kalan, 19 MB), `dualCleanup` içinde `assemble` 9,4 MB + yeni yüz listesi 17,6 MB + `compact` 6,3 MB,
`pmd::Work::build` (pf / cf / geometri) 20 MB, `dualWork` (kopya) 13 MB, `blJoin` 16 MB.

Büyük durumda (referans kod, OpenMP 2 iş parçacığı) tepe RSS 2264 MB ve yine POLYQUALITY içinde oluşuyordu.

## 3. Yapılanlar ve neden tam oldukları

### 3.1 Aşama boyunca tek, canlı kalite izleyicisi (`QualityTracker`: `sync` / `check` / `orthoCells`)

Önce: POLYQUALITY içindeki her adım (`optimizeQuality`, cila, yumuşatma denetimi, sütun doğrulaması sonrası denetim,
hacim oranı kapısı) ağı baştan `checkQuality` ile tarıyor ve çoğu kendi `QualityTracker`'ını kuruyordu; PLANAR da
ikisini yeniden kuruyordu.

Şimdi: topoloji sabit kaldığı sürece (temizlikten kesmeye kadar) **bir** izleyici yaşar (`main` içindeki `QS`).
- `sync()`: izleyici, verisinin ait olduğu nokta konumlarının bir kopyasını (`seen`) tutar; çağrıldığında ağın
  noktalarını bununla **bit bit** (`memcmp`) karşılaştırır ve yalnız değişen noktaların çevresini günceller. Böylece
  izleyicinin arkasından yapılan her değişiklik (geri alınan sütunlar, `mesh.pts = keep` geri sarmaları, yumuşatma,
  hacim oranı taşımaları) kendiliğinden yakalanır; çağıranın "neyi taşıdım" bilgisini doğru vermesine güvenilmez.
- `check(no, sk)` = `sync` + `setLimits` + `make()`; `checkQuality(ağ, no, sk)` yerine kullanılır.
- `orthoCells()`: hücre başına ortogonal kaliteyi tutar; bir güncellemeden sonra yalnız etkilenen hücreler yeniden
  hesaplanır.

Neden tam:
- `update()` taşınan noktaların hücrelerini, bu hücrelerin yüzlerini ve bu yüzlerin hücrelerini yeniden hesaplar; bir
  yüzün / hücrenin değeri yalnız bu kümelere giren girdilere bağlıdır. Hesaplar `checkQuality` ile aynı ifadeler ve
  aynı toplama sırasıdır (kodun mevcut değişmezi: "`make()` = `checkQuality`"); sayaçlar tamsayıdır.
- Ortogonal kalite: `orthogonalQuality()` yüzleri artan sırada dolaşır, yani her hücre kendi yüzlerini artan sırada
  görür ve sahip tarafında `min(q, cos yüz merkezi)` sonra `min(q, cos komşu merkezi)`, komşu tarafında
  `min({q, cos, cos ters alan})` uygular. `orthoCell(c)` hücrenin yüz listesini (artan) aynı sırayla ve aynı
  işlemlerle dolaşır; hücre merkezleri de aynı toplamlarla (aynı sırada) hesaplanmıştır. Bir hücrenin değeri kendi
  yüzlerinin geometrisine, kendi merkezine ve yüz komşularının merkezine bağlıdır; bunlardan biri değişen her hücre
  `update()`'in üçüncü kümesindedir (`updCells2`), yalnız onlar yenilenir.
- Topoloji değişen yerlerde izleyici atılır: temizlik yeni ağ kurduğunda, eski katman yönteminde ağ değiştiğinde,
  **periyodik yüz eşlemesinden önce** (`matchPeriodicFaces` periyodik yamaların yüzlerini yeniden sıralar — sayılar
  aynı kaldığı için ilk denemede gözden kaçtı ve sektör durumunda fark verdi; düzeltildi ve `PM_VERIFY` altında
  topoloji parmak izi denetimi eklendi), kesmeden önce.
- `PM_VERIFY=1` ile her `check` / `orthogonalQuality(izleyici)` sonucu tam taramayla bit bit karşılaştırıldı (bkz. 5).

### 3.2 İyileştirici izleyicinin geometrisi üzerinde yerinde çalışır

Önce: her `QualityOptimizer` kurulumunda yüz merkezi / alan vektörü / düzlük / hücre merkezi dizileri kopyalanıyordu
(yüz başına 56 B + hücre başına 24 B) ve tarama sonrası izleyici aynı yüzleri yeniden hesaplıyordu.

Şimdi: iyileştirici izleyicinin dizilerine başvuru tutar. Bir ziyaret, noktasının yüzlerine deneme değerleri yazar ve
ziyaret bitince bunları **son konumun** değerleriyle bırakır: kabulde son `eval` zaten o konumdadır; rette nokta yerine
konur ve yüzleri yeniden hesaplanır (`restore`). `commit`, kabul edilen `eval`'in hesapladığı hücre merkezlerini
(`sc.lC`) yazar. İzleyicinin `update(taşınanlar, geomCurrent=true)` çağrısı yalnız hacim, açı, çarpıklık, bayrak ve
sayaçları yeniler.

Neden tam: `faceGeom` ve hücre merkezi hesabı girdilerinin belirlenimci fonksiyonudur (aynı girdi → aynı bitler;
derleme `-ffast-math` / FMA kullanmaz). Eski kodda reddedilen bir noktanın yüzleri "geçersiz" işaretlenip ilk
gerektiğinde yeniden hesaplanıyordu; şimdi hemen hesaplanıyor — okunan her değer iki durumda da "şimdiki noktaların
`faceGeom`'u"dur. Kabul edilen adımda `eval` sonuna kadar çalışmıştır (aşağıdaki erken çıkış yalnız retlerde olur),
dolayısıyla `sc.lC` = `centre()`'nin yeniden vereceği değerlerdir. Paralel taramada bir ziyaretin yazdığı küme
değişmedi (noktanın hücrelerinin yüzleri), bağımlılık sıralaması aynen geçerlidir.

### 3.3 `eval`: ziyaret başına bir kez yüz listesi, çizgi aramasında erken çıkış

- Bir noktanın etkilediği yüz listesi (`touched`: hücrelerinin yüzleri, sıralı ve tekil) yalnız topolojiye bağlıdır;
  her `eval`'de değil ziyaret başına bir kez kurulur (`prepare`). Tam: aynı liste, aynı sıra.
- Çizgi aramasında adım yalnız `F1 < F0 (1 − 1e-4)` ise alınır. Cezanın bütün terimleri ≥ 0'dır ve negatif olmayan
  terimlerin kayan nokta toplamı azalmaz (yuvarlama monotondur); kısmi toplam eşiğe ulaştığında tam toplam da eşiğin
  altında olamaz, kalan yüzler hesaplanmadan dönülür. Karar (ret) tam toplamın vereceği karardır; NaN terimli durumda
  her iki yolda da karşılaştırma yanlıştır. Gradyan değerlendirmeleri ve kabul edilen adım her zaman tam hesaplanır.

### 3.4 İzleyici güncellemesi: yalnız taşınan noktaların yüzlerinin geometrisi

`update()` taşınan noktaların hücrelerinin **bütün** yüzleri için `faceGeom` çağırıyordu (nokta başına ~40 yüz).
Yüz merkezi / alan vektörü / düzlük yalnız yüzün kendi köşelerine bağlıdır: artık yalnız taşınan noktayı içeren
yüzler (~6) yeniden hesaplanır; diğerleri için aynı sayılar çıkacaktı. Hücre geometrisi ve yüz değerlendirmesi
(açı, çarpıklık, bayraklar) eskisi gibi bütün küme için yapılır. Ayrıca çağrı başına üç `std::vector` ayırma ve
`reflag` içindeki `iota` dizisi kaldırıldı.

### 3.5 Ortogonal kalite cilası

`polishOrthogonal` her çağrıda yeni izleyici + iyileştirici kuruyor ve **her taramada** bütün ağ için
`orthogonalQuality` hesaplıyordu. Şimdi canlı izleyiciyi ve `orthoCells()`'i kullanır (3.1). Sonrasındaki
`checkQuality` / `orthogonalQuality` çağrıları da artımlıdır.

### 3.6 Topolojik temizlik (`dualCleanup`, `dualCleanupStage`)

- **Bellek serbest bırakma sırası** (koşunun tepe noktası buradaydı): düzenlenebilir kopyanın komşuluk ve geometri
  dizileri yeni yüz listesi kurulmadan önce bırakılır (`releaseDerived`), köşe listeleri yeni listeye kopyalanmaz,
  **taşınır** ve yerinde yeniden numaralanır, kopyanın kalanı `assemble`'dan önce bırakılır. İçerik aynıdır.
- **`pmd::RowList`**: `Work::pf` / `Work::cf` (nokta→yüzler, hücre→yüzler) satır başına bir yığın bloğu
  (`vector<vector<int>>`) yerine tek dizidedir. İçerik, satır içi sıra ve işlemler aynıdır (kurulum artan yüz
  sırasıyla doldurur; satır yerinde küçülebilir; yuvasına sığmayan satır — birleşen noktaların yüzlerini devralan
  nokta — kendi bloğuna taşınır). Bütün döngüler aynı diziyi görür. `tests/cpp/dual_tests.cpp` değişmeden derlenir
  (191 / 191; geri sarma testleri `pf` / `cf` eşitliğini `RowList::operator==` ile karşılaştırır).
- Yeni ağın denetimi doğrudan canlı izleyiciyle yapılır (aday ağ yerinde denetlenir: `mesh` ↔ `trial` yer değiştirir,
  reddedilirse geri değiştirilir); ardından `main` aynı izleyiciyle devam eder (bir tam `checkQuality` + bir izleyici
  kurulumu eksilir).

### 3.7 Yumuşatma (`dualSmoothNodes`)

Birkaç bin düğüm taşıyan adımın süresinin çoğu bütün ağın kopyalanması ve bütün hücrelerin tekrar tekrar
değerlendirilmesiydi.
- **Yüz listesi ödünç verilir** (`DualFaceLoan`: `swap`, işlev bitince — istisna geçse de — geri verilir): yumuşatma
  yalnız konum değiştirir, kopya gerekmez.
- **Hücre başına J = 1 − Q saklanır** (`Work::cacheJ` / `refreshJ` / `cellJkept`): her geçişteki seçim taraması,
  `worstAll` ve eşik altı sayımları saklanan değerleri okur. Bir düğüm kalıcı taşındığında hücrelerinin ve onların yüz
  komşularının değeri yenilenir (bir hücrenin J'si kendi yüzlerine / merkezine ve komşu merkezlerine bağlıdır). Geri
  alınan deneme konumu geometriyi bit bit eski haline getirir (`setPoint` geometriyi geri konan koordinatlardan
  yeniden hesaplar), bu yüzden saklanan değer her an `cellJ`'nin o anki değeridir. Taramalar aynı sırayla yapılır.
- Yumuşatma öncesi / sonrası `orthogonalQuality` ve `checkQuality` artımlıdır (3.1).

### 3.8 PLANAR — nokta taşıma (`planarMove`)

- POLYQUALITY'nin izleyicisi devralınır (yeni kurulum yok; periyodik durumda eşlemeden sonra yeniden kurulur).
- Doğrulamadaki ortogonal kalite artımlıdır (3.1): önce her doğrulama turunda ve her taramanın başında bütün
  yüzler üzerinden hesaplanıyordu. Diğer denetimler (bayrak / açı / çarpıklık karşılaştırmaları, neden sayaçları)
  aynı döngülerle, aynı sırada yapılır; yalnız `oq` dizisinin kaynağı değişti.
- Geçiş, sıralı döngünün sonucunu veren biçimde **paralel çalışabilir** (`PM_PLANAR_PARALLEL=1`, varsayılan kapalı;
  bkz. 3.10 ve 6).

### 3.9 PLANAR — kesme (`planarSplit`)

- `const PolyMesh orig = pm` kopyası kaldırıldı (başvuru): `pm` yalnız en sonda değiştirilir.
- Hücre merkezleri, yüz bayrakları ve hücre ortogonal kalitesi canlı izleyiciden alınır (yeni izleyici ve tam
  `orthogonalQuality` yerine), sonra izleyici bırakılır (kesilmiş ağların topolojisi farklıdır).
- Onarım turlarında kesimi duran yüzlerin kesimi yeniden hesaplanmaz: girdiler (ağ, hücre merkezleri, eşikler)
  turlar arasında değişmez, aynı sonuç çıkardı.
- Tutulan turun muhasebesi (sayaçlar, `kindLeft`, parça anahtarları) yalnız son tur için yapılır; önceki turlarınki
  zaten tümüyle üzerine yazılıyordu.
- Önceki turun ağı yeni tur başlarken bırakılır (bellek).

### 3.10 Sıralı sonucu veren paralel yürütme (`runOrdered`)

İyileştirici taramasındaki bağımlılık sıralı zamanlayıcı ayrı bir şablona alındı ve düzlem geçişinde de kullanılabilir.
Düzlem geçişinde p düğümünün ziyareti şunları okur: p'nin hücrelerinin köşe koordinatları, p'nin yüzlerinin düzlem /
eğrilik değerleri, bu yüzlerin köşelerinin değişim işaretleri; şunları yazar: p'nin koordinatı ve işaretleri, p'nin
yüzlerinin düzlem / eğrilik değerleri. İki ziyaret ancak düğümleri bir hücreyi paylaşıyorsa ortak veriye dokunur; bu
ziyaretler düğüm sırasıyla çalıştırılır (her ziyaret, hücrelerinin her biri için o hücrenin önceki son düğümünü
bekler; zincir aynı hücrenin herhangi iki düğümünü sıralar). `lastChange` / `lastFail` işaretleri yalnız olayların
sırasını taşır: geçişin a. ziyaretine `tick + a + 1` verilir (sıralı döngü aynı olayları aynı sırada numaralar; bütün
karşılaştırmalar aynı sonucu verir). Ret sayaçları ve taşınanlar listesi geçişten sonra düğüm sırasıyla toplanır.
1 / 2 / 4 iş parçacığıyla bayt özdeşliği doğrulandı (bkz. 5).

### 3.11 v33 (dal `opt/planar`): PLANAR'ın seri kalıntıları, yeniden ölçümler, bellek (hepsi sınıf A)

24 çekirdekte PLANAR süresinin çoğu paralel olmayan koddu (Amdahl: tahmini sürenin ~%61'i). Yapılanlar:

- **İzleyici güncellemesi** (`QualityTracker::update` → `updateParallel`, ≥ 2000 taşınan nokta): hücre / yüz /
  hücre2 kümeleri blok başına atomik değiş-tokuşla işaretlenir; birden çok iş parçacığında küme sıralanır (az öğe)
  ya da damgalardan indeks sırasıyla okunur (çok öğe; sayım + ofset + doldurma, kopya yok). Bayrak sayaçları,
  `negVol`, `nBadCells` blok tamsayı toplamları; `seen` ve `oqDirty` blok blok. Listelerin tüketicileri öğe başına
  çalışır, sıra sonucu değiştirmez. 1 iş parçacığında eski seri döngü (ilk ziyaret sırası) çalışır.
- **Etkin düğüm kümesi / tolerans üstü sayısı** (R4): ilk taramadan sonra W yalnız W0'dan (taramanın başındaki
  kopya) farklı yüzlerde değişir ve `frozen` yalnız taramanın etkin düğümlerinde kurulur; yeni küme = eski küme +
  değişen yüzlerin taşınabilir köşeleri üzerinde aynı sınama. Sayım: dokunulan yüzlerde `needsWork(W) -
  needsWork(W0)` toplamı. `PM_VERIFY` her taramada tam taramayla karşılaştırır.
- **Taramadaki seri döngüler**: dokunulan yüz / hücre listeleri, referans işaretlerinin temizlenmesi, geçiş
  sonrası taşınan / başlangıç listeleri (blok sayımı + ofset + doldurma), sabit nokta / `needC` / sayaçlar paralel.
- **Kesme**: nokta → yüz listesi izleyicinin listesinden devralınır (iki seri tam geçiş yerine) ve ilk turun
  kesimlerinden sonra bırakılır; `todo`, `tetTarget`, yama boyları, kopya-anahtar toplama, `SplitCheck::update`'in
  geri alınan yüz taraması ve muhasebe blok blok (sonuç listeleri blok sırasıyla = seri döngünün sırası).
- **Yeniden ölçüm yok** (R3): c1'in yüz başına W / flatness / açı değerleri kesmeye verilir; hiç kesilemeyecek
  yüzlerin payı hemen toplanır, aday yüzlerin değerleri saklanır, muhasebe yalnız parçaları ölçer. Böylece
  aşama sonundaki tam `planarCount` (c2) ve muhasebedeki tüm yüzlerin W ölçümü kalktı (kesme yoksa c2 = c1).
  Toplamlar tamsayı / min / max: her gruplamada aynı; `PM_VERIFY` `planarCount(sonuç)` ile bit bit karşılaştırır.
- **Bellek** (R6): `cvList` kurulumundaki iş parçacığı başına `stamp(nP)` dizisi kalktı (hücre başına sırala +
  tekilleştir; 24 iş parçacığı ve 60 – 80 M noktada 6 – 8 GB geçici bellek).
- **Yanlış paylaşım** (R5): `PassScratch` ve iyileştiricinin `Scratch`'i `alignas(64)`; `forBlocks` içindeki
  iş parçacığı listeleri yerel vektörlerde kurulup sonra takılır (komşu vektör başlıklarına her `push_back` yazılmaz);
  `planarCount` kısmi sonuçları yerel.
- **Parça grupları** (`planarPieceRuns`, R7'nin bir kısmı): seri `std::map<vector<int>, int>` yerine (hash, indeks)
  çiftlerinin paralel sıralaması; eşit anahtarlarda sonuncusu (haritanın atamasıyla aynı).
- Yapılmayanlar (gerekçe `DEGISIKLIK_planar.md`): kesme turlarının parçalı ağı bir kez kurması, `SplitCheck` ilk
  turunun izleyiciden tohumlanması, `pieceKey` yerine yüz permütasyonu.

## 4. Önce / sonra

Koşullar: 2 çekirdekli makine, ölçümler sırasında diğer ajan da çalışıyordu (yük ortalaması ~2 – 2,5; 2 iş
parçacıklı koşularda duvar süresi ≈ CPU süresi, yani pratikte tek çekirdek kullanılabildi). Her satır **3 koşunun en
küçüğü**; duvar ve CPU için en küçük..en büyük verilmiştir. Aşama süreleri `[STAGE] ... end` satırlarından (3 koşunun
en küçüğü). "önce" = `polyMesher_ref` ile aynı kaynak (seri derleme için aynı kaynağın `build.sh` derlemesi), "sonra" =
bu çalışmanın son hâli; ikisi aynı oturumda art arda ölçüldü. Düzlem geçişi varsayılan (seri) kipte.

### kutu (38 044 hücre)

| derleme | ikili | POLYQUALITY s | PLANAR s | toplam duvar s (en küçük..en büyük) | CPU s (en küçük..en büyük) | tepe RSS MB | dosyalar |
|---|---|---|---|---|---|---|---|
| seri derleme | önce (referans) | 1.52 | 1.20 | 5.84..5.94 | 5.76..5.88 | 212 |  |
| seri derleme | sonra | 0.54 | 1.00 | 4.34..4.88 | 4.31..4.78 | 190 | özdeş (10 dosya + günlük) |
| seri derleme | **değişim** | -64 % | -17 % | -26 % | -25 % | -10 % | |
| OpenMP, 1 iş parçacığı | önce (referans) | 1.34 | 1.39 | 5.77..5.95 | 5.71..5.87 | 212 |  |
| OpenMP, 1 iş parçacığı | sonra | 0.52 | 1.02 | 4.43..5.04 | 4.35..5.01 | 191 | özdeş (10 dosya + günlük) |
| OpenMP, 1 iş parçacığı | **değişim** | -61 % | -27 % | -23 % | -24 % | -10 % | |
| OpenMP, 2 iş parçacığı | önce (referans) | 1.62 | 1.97 | 6.56..6.69 | 6.46..6.69 | 218 |  |
| OpenMP, 2 iş parçacığı | sonra | 0.67 | 1.65 | 5.26..5.41 | 5.20..5.35 | 196 | özdeş (10 dosya + günlük) |
| OpenMP, 2 iş parçacığı | **değişim** | -59 % | -16 % | -20 % | -20 % | -10 % | |
| OpenMP, 4 iş parçacığı | önce (referans) | 1.24 | 1.16 | 5.23..5.45 | 5.82..6.03 | 227 |  |
| OpenMP, 4 iş parçacığı | sonra | 0.49 | 0.82 | 4.09..4.19 | 4.49..4.63 | 200 | özdeş (10 dosya + günlük) |
| OpenMP, 4 iş parçacığı | **değişim** | -60 % | -29 % | -22 % | -23 % | -12 % | |

### swirler new3ar (127 634 hücre)

| derleme | ikili | POLYQUALITY s | PLANAR s | toplam duvar s (en küçük..en büyük) | CPU s (en küçük..en büyük) | tepe RSS MB | dosyalar |
|---|---|---|---|---|---|---|---|
| seri derleme | önce (referans) | 13.28 | 7.41 | 34.38..35.25 | 34.04..34.83 | 592 |  |
| seri derleme | sonra | 6.35 | 5.92 | 25.72..26.56 | 25.43..26.28 | 515 | özdeş (10 dosya + günlük) |
| seri derleme | **değişim** | -52 % | -20 % | -25 % | -25 % | -13 % | |
| OpenMP, 1 iş parçacığı | önce (referans) | 14.02 | 8.16 | 36.15..37.15 | 35.74..36.67 | 589 |  |
| OpenMP, 1 iş parçacığı | sonra | 6.91 | 5.79 | 26.37..28.64 | 26.02..28.45 | 516 | özdeş (10 dosya + günlük) |
| OpenMP, 1 iş parçacığı | **değişim** | -51 % | -29 % | -27 % | -27 % | -12 % | |
| OpenMP, 2 iş parçacığı | önce (referans) | 14.35 | 8.14 | 36.22..37.65 | 35.95..37.10 | 618 |  |
| OpenMP, 2 iş parçacığı | sonra | 7.25 | 6.98 | 28.06..28.98 | 27.84..28.81 | 539 | özdeş (10 dosya + günlük) |
| OpenMP, 2 iş parçacığı | **değişim** | -49 % | -14 % | -23 % | -23 % | -13 % | |
| OpenMP, 4 iş parçacığı | önce (referans) | 9.31 | 5.71 | 27.29..28.86 | 33.20..35.15 | 649 |  |
| OpenMP, 4 iş parçacığı | sonra | 4.71 | 4.79 | 22.75..24.34 | 27.18..28.98 | 558 | özdeş (10 dosya + günlük) |
| OpenMP, 4 iş parçacığı | **değişim** | -49 % | -16 % | -17 % | -18 % | -14 % | |

### büyük (471 372 hücre)

| derleme | ikili | POLYQUALITY s | PLANAR s | toplam duvar s (en küçük..en büyük) | CPU s (en küçük..en büyük) | tepe RSS MB | dosyalar |
|---|---|---|---|---|---|---|---|
| seri derleme | önce (referans) | 43.03 | 27.33 | 132.09..133.45 | 129.71..131.07 | 2228 |  |
| seri derleme | sonra | 15.39 | 21.51 | 99.08..101.00 | 97.75..99.81 | 1992 | özdeş (10 dosya + günlük) |
| seri derleme | **değişim** | -64 % | -21 % | -25 % | -25 % | -11 % | |
| OpenMP, 1 iş parçacığı | önce (referans) | 44.02 | 28.77 | 136.52..143.77 | 134.61..141.85 | 2182 |  |
| OpenMP, 1 iş parçacığı | sonra | 15.63 | 22.25 | 103.94..106.77 | 102.74..105.29 | 1992 | özdeş (10 dosya + günlük) |
| OpenMP, 1 iş parçacığı | **değişim** | -64 % | -23 % | -24 % | -24 % | -9 % | |
| OpenMP, 2 iş parçacığı | önce (referans) | 44.51 | 30.07 | 138.04..145.05 | 136.40..143.10 | 2264 |  |
| OpenMP, 2 iş parçacığı | sonra | 15.88 | 22.83 | 101.58..105.91 | 99.92..103.95 | 1954 | özdeş (10 dosya + günlük) |
| OpenMP, 2 iş parçacığı | **değişim** | -64 % | -24 % | -26 % | -27 % | -14 % | |
| OpenMP, 4 iş parçacığı | önce (referans) | 36.28 | 23.40 | 118.31..125.02 | 137.20..145.43 | 2311 |  |
| OpenMP, 4 iş parçacığı | sonra | 13.05 | 16.94 | 89.15..93.67 | 101.08..105.39 | 2056 | özdeş (10 dosya + günlük) |
| OpenMP, 4 iş parçacığı | **değişim** | -64 % | -28 % | -25 % | -26 % | -11 % | |

### Aşama süreleri (OpenMP, 2 iş parçacığı; her aşamanın 3 koşudaki en küçük süresi, s)

| durum | ikili | SURFACE | BL | TET | TETREFINE | POLY | BLJOIN | POLYQUALITY | PLANAR | CHECK | WRITE |
|---|---|---|---|---|---|---|---|---|---|---|---|
| kutu (38 044 hücre) | önce | 0.36 | 0.10 | 0.67 | 0.20 | 0.81 | 0.07 | 1.62 | 1.97 | 0.39 | 0.12 |
| kutu (38 044 hücre) | sonra | 0.36 | 0.10 | 0.69 | 0.21 | 0.75 | 0.07 | 0.67 | 1.65 | 0.39 | 0.12 |
| swirler new3ar (127 634 hücre) | önce | 2.39 | 0.68 | 3.32 | 0.76 | 3.62 | 0.29 | 14.35 | 8.14 | 1.44 | 0.51 |
| swirler new3ar (127 634 hücre) | sonra | 2.31 | 0.65 | 3.36 | 0.75 | 3.57 | 0.35 | 7.25 | 6.98 | 1.57 | 0.51 |
| büyük (471 372 hücre) | önce | 7.04 | 2.37 | 19.23 | 5.52 | 16.88 | 1.48 | 44.51 | 30.07 | 6.37 | 1.89 |
| büyük (471 372 hücre) | sonra | 6.98 | 2.34 | 18.96 | 5.43 | 16.16 | 1.60 | 15.88 | 22.83 | 6.71 | 2.04 |

swirler new4 (148 708 hücre; tek koşu, yalnız özdeşlik denetimi sırasında ölçüldü): seri 45,0 → 33,3 s duvar, CPU 44,4 →
32,8 s, tepe RSS 624 → 540 MB, POLYQUALITY 21,3 → 11,2 s, PLANAR 8,5 → 7,2 s; OpenMP 2 iş parçacığı 46,3 → 35,4 s,
658 → 563 MB; OpenMP 4 iş parçacığı 35,7 → 26,8 s, 690 → 575 MB.

Not: görev tanımındaki sakin makine ölçümünde (new3ar, OpenMP) POLYQUALITY 9,4 s ve PLANAR 5,5 s idi; yukarıdaki
"önce" değerleri aynı ikilinin paylaşılan makinedeki ölçümüdür ve daha yüksektir. Oranlar aynı koşullarda art arda
ölçülen çiftlerden hesaplanmıştır.

### Tepe belleği belirleyen adım

Swirler, seri, `PM_PROF` (MB): önce BLJOIN 387 → temizlik 563 → tepe 590. Sonra BLJOIN 385 → temizlik başındaki tam
`checkQuality` 431 → temizlik 458 → izleyici 485 → yumuşatma 516 → nokta taşıma 525 → kesme 534. Temizlik artık tepe
değildir; kalan artış canlı izleyici (yüz başına ~150 B), yumuşatmanın çalışma kopyası ve düzlem adımının dizileridir.
Aşamalardan önce tutulan bellek (BLJOIN sonunda 385 MB; büyük durumda ~1350 MB) bu çalışmanın kapsamı dışındadır.

## 5. Doğrulama

Bütün karşılaştırmalar `tools/perf_karsilastir.py` ile, referans ikiliye karşı yapıldı (yazılan bütün dosyalar bayt
bayt + süreleri silinmiş günlük + çıkış kodu). **Hiçbir koşuda fark yok.**

| küme | derleme / iş parçacığı | karşılaştırma | sonuç |
|---|---|---|---|
| kutu, swirler new3ar, büyük (her biri 3 tekrar) | seri; OpenMP 1, 2, 4 | 12 | özdeş |
| swirler new4, periyodik sektör `sec.cfg` | seri; OpenMP 1, 2, 4 | 8 | özdeş |
| kutu × 12 ayar | OpenMP 2 (`PM_VERIFY=1`); seri; OpenMP 4 | 36 | özdeş |
| sektör × 12 ayar | OpenMP 2 (`PM_VERIFY=1`) | 12 | özdeş |
| swirler new3ar × 12 ayar | OpenMP 2 | 12 | özdeş |
| `run/periodic/*.cfg` (50 durum; 12'si beklenen hata durumu, çıkış kodu 1) | OpenMP 2 (`PM_VERIFY=1`); seri | 100 | özdeş |
| `run/accept/*.cfg` (55 durum) | OpenMP 2 (`PM_VERIFY=1`) | 55 | özdeş |
| kutu, sektör, new3ar, `PM_PLANAR_PARALLEL=1` | OpenMP 2 ve 4 | 6 | özdeş |

Ayarlar: `layerMethod legacy`, katmansız (`layers` satırı silinmiş), `planarStrict on`, `facePlanarTol 0.02`,
`capSeed off`, `edgeMerge off`, `smallFace off`, `smoothTarget off`, `smoothPerturb off`, `maxVolumeRatio 10`,
`edgeMerge off` + `smallFace off`, `smoothTarget off` + `smoothPerturb off`. (new3ar ile `layerMethod legacy` her iki
ikilide de aynı hata iletisiyle hemen durur — bu cfg'nin `aspectRatio` katman tanımı eski yöntemde yok; eski yöntem
yolu kutu ve sektörde sınandı.) Aynı matris bir önceki gün de aynı kaynakla koşuldu (174 karşılaştırma + 55 kabul
geometrisi, fark yok).

İş parçacığı bağımsızlığı: her derleme / iş parçacığı sayısı referansın aynı koşusuyla özdeş; referans da kendi
içinde iş parçacığından bağımsız olduğundan seri = OpenMP 1 = 2 = 4.

Testler (son ikili ile): kabul kümesi (`kabul_testi.py --hepsi --varyant first --checkmesh`) 339 geçti / 0 zorunlu kaldı / 2 zorunlu olmayan kaldı; `pytest tests`: 314 geçti, 1 atlandı; `tests/cpp/*.cpp`: 8 dosyanın hepsi geçti (51, 95, 109, 191, 83, 83, 108, 75 denetim; 0 hata);
`bench/test_periodic.py`: ALL PASSED.

## 6. Denenip bırakılanlar

- **Düzlem geçişinin varsayılan olarak paralel çalışması — bırakıldı (isteğe bağlı kaldı).** Sonuç bit bit aynıdır
  (kutu, sektör, new3ar; 2 ve 4 iş parçacığı), ama ölçülen bir kazanç yok, tersine yavaş. Geçişin bağımlılık zinciri
  uzundur: swirler'de ilk taramada 236 271 etkin düğüm **4003 düzeye** dağılır (düzey başına ortalama 59 düğüm;
  256'dan geniş düzeylerde yalnız 47 173 düğüm), bu yüzden düzey düzey `parallel for` işe yaramaz, sıralı zamanlayıcı
  gerekir; onun defter tutması tek iş parçacığında bile geçişi yavaşlatır (aynı koşuda üç tarama için düz döngü
  0,712 / 0,337 / 0,062 s, zamanlayıcıyla 0,775 / 0,341 / 0,087 s). Son ölçüm (new3ar, OpenMP 2 iş parçacığı, iki
  tekrar, art arda): 11 geçişin toplamı seri 1,92 / 2,03 s, paralel 2,91 / 2,93 s; PLANAR 4,99 / 7,31 s'ye karşı
  8,08 / 8,24 s. Büyük durumun bir ön sürümünde (402 285 hücre) paralel kipte PLANAR 21,4 s (referans) → 26,9 s ve
  tepe RSS 1918 → 2025 MB çıkmıştı. Ölçümlerde makine diğer ajanla paylaşılıyordu (iki çekirdek boş değildi); boş
  çekirdekli bir makinede ölçülemedi. Bu yüzden varsayılan seri geçiştir; `PM_PLANAR_PARALLEL=1` paralel geçişi açar.
- **Dondurulmuş durumdan paralel aday hesabı + sıralı işleme**: ilk taramada etkin düğümlerin yarısından fazlası
  taşınır (236 271'in 135 904'ü), her düğümün hücrelerini paylaştığı onlarca komşusu vardır; hemen her adayın
  girdisi kendisinden önce değişir ve yeniden hesap gerekir. Kazanç beklenmediği için kodlanmadı.
- **Bağımsız küme renklendirmesi**: sıralı düğüm sırasının sonucunu vermez (ziyaret sırası değişir), ağı değiştirir —
  yasak.
- **Yumuşatma / temizlik için yalnız etkilenen bölgenin alt ağı**: seçilen hücrelerin çevresi geçiş başına iki-üç
  komşuluk halkası büyür ve genel istatistikler (bütün hücrelerin J'si) yine tam ağ geometrisi ister; karmaşıklığına
  değecek kazanç görülmedi. Yerine 3.7'deki ödünç yüz listesi + saklanan J yapıldı.
- **Düzlem doğrulamasındaki referans dizilerinin (açı / çarpıklık / bayrak / W) seyrek tutulması**: ilk taramalarda
  yüzlerin çoğuna dokunulduğu için tepe bellekte kazanç yok; yapılmadı.
- **Derleyici bayrakları**: değiştirilmedi (`-O2`, `-ffast-math` / `-Ofast` / `-march` yok). `-O3` ve `-march=native`
  denenmedi: FMA daralması kayan nokta sonuçlarını değiştirebilir ve Windows derlemesi `-O2` ile MinGW çapraz
  derlemesidir.

## 7. Kalan sıcak noktalar

Swirler, seri, `PM_PROF` (son hâl; POLYQUALITY ~6,2 s CPU, PLANAR ~5,3 s CPU):

| kalem | süre s | not |
|---|---|---|
| düzlem nokta taşıma | ~3,3 | geçişler ~1,5 s (düğüm başına iş; seri), doğrulama ~1,4 s (taşınan nokta başına ~50 yüz değerlendirmesi + ~16 hücre ortogonal kalitesi; OpenMP'de paralel), kurulum ~0,4 s |
| yüz-tet cilası (`optimizeQuality`) | ~1,7 | `eval` (sayısal gradyan: adım başına 6 tam değerlendirme) |
| düzlem kesme | ~1,5 | her onarım turunda kesilmiş ağın tam `checkQuality` + `orthogonalQuality` taraması (tur başına ~0,3 s) ve ağın yeniden kurulması |
| ortogonal kalite cilası | ~1,2 | `eval` |
| ilk `optimizeQuality` | ~0,8 | `eval` |
| topolojik temizlik | ~0,6 | çalışma kopyası 0,20 s, kısa kenar adayları 0,29 s (iki tam tarama) |
| yumuşatma | ~0,5 | çalışma kopyası 0,21 s, geçişler 0,27 s |
| kenar / yüz oranı istatistiği (2 çağrı) + temizlik başındaki tam `checkQuality` | ~0,5 | rapor / denetim |
| izleyici kurulumu (1 kez; periyodikte 2) | ~0,25 | komşuluk listeleri + geometri |

Büyük durumda (seri) düzlem nokta taşıma ~14 s'dir (geçişler 6,7 s, doğrulama 6,3 s) ve tek başına en büyük kalemdir.

Yapılmayanlar (ileride, hepsi tam yapılabilir):
- Kesme turlarında kesilmiş ağın kalitesini, kesilen yüzlerin hücreleri dışında yeniden hesaplamamak.
- Temizliğin ikinci turunda kenar / yüz adaylarını yalnız birleştirmelerin çevresinde yeniden aramak.
- `planarMove` dizilerinde bellek (düzlem noktası / normali yalnız taşınabilir yüzler için; büyük durumda ~50 MB).
- `pmd::Work` geometrisinin izleyicininkiyle paylaşılması (aynı değerler iki kez tutuluyor).
- Düzlem geçişinin paralel kipinin boş çekirdekli (≥ 4) bir makinede ölçülmesi.

## 8. Yeniden üretme

```
sh /home/claude/pm/build_omp.sh                      # ./polyMesher (OpenMP);  build.sh: seri
python3 tools/perf_karsilastir.py --ref ./polyMesher_ref --yeni ./polyMesher \
    --durum run/kutu.cfg --durum run/new3ar.cfg --durum run/buyuk.cfg --is-parcacigi 1,2,4 --tekrar 3 --md /tmp/olcum.md
python3 tools/perf_karsilastir.py --durum run/kutu.cfg --ayar "planarStrict on" --ayar "-layers" --ayar "maxVolumeRatio 10"
PM_PROF=1 ./polyMesher new3ar.cfg | grep PROF        # aşama içi süre / CPU / bellek
PM_VERIFY=1 ./polyMesher new3ar.cfg                  # artımlı denetimlerin tam taramayla öz-denetimi
PM_PLANAR_PARALLEL=1 PM_THREADS=4 ./polyMesher ...   # düzlem geçişi paralel (sonuç aynı)
```
