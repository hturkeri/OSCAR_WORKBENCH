# Düzlem yüzler (PLANAR aşaması)

Bu belge polyMesher'ın yüz düzlemselliği aşamasını anlatır: ölçüt, tolerans, yöntem, ölçülen etki, sınırlar.
Kod: `pm_planar.hpp` (saf geometri), `pm_planarhost.hpp` (ağ düzeyi), `polyMesher.cpp` (aşama çağrısı, cfg, rapor).
Bağımsız denetim: `tools/duzlem_denetim.py`. Birim testleri: `tests/cpp/planar_tests.cpp`, `tests/test_duzlem.py`.

**Sıfır toleranslı düzlemsellik iddia edilmez.** Düzlemden sapma ölçülür, denetimli adımlarla azaltılır ve kalite
ölçüleriyle *yan yana, ayrı ayrı* raporlanır. Toleransın üstünde kalan yüzler sayılır ve gizlenmez.

Etiketler: **PROJE KARARI** = polyMesher'ın kendi seçimi (gerekçeli, test edilmiş, cfg ile değiştirilebilir);
**NETLEŞMİŞ YEREL KURAL** = yayımlanmış belgelerden gelen, tek bir dal için açık olan kural (bütün akışlar için kanıt
değildir); **KESİNLEŞMEYEN** = açık konu. Hiçbir ölçü ya da kural başka bir yazılımın ölçüsü/eşdeğeri olarak
sunulmaz.

## 1. Ölçüt: eğrilik W = d / D_h  — PROJE KARARI

Köşeleri p_0 … p_{n-1} olan yüz için:

- `avg` = köşe ortalaması; `t_i = ½ (p_i − avg) × (p_{i+1} − avg)` (yelpaze üçgenleri, **işaretli**: içbükey köşenin
  katkısı diğerlerine ters yöndedir ve işaretiyle toplanır); `S = Σ t_i`, `A = |S|`, `n = S / A`.
- Ortalama düzlem: `avg`'den geçen, normali `n` olan düzlem; `h_i = n · (p_i − avg)`.
- `d = (max h_i − min h_i) / 2` — bütün köşeleri içeren, `n`'ye dik en ince dilimin yarı kalınlığı.
- `D_h = 4A / P` (P = çevre; yüzün hidrolik çapı).
- **`W = d / D_h`**. Üçgende `W = 0` (tanım). `n > 3` ve `A = 0` (alan vektörü yok: doğrusal ya da kendini kesen
  yüz) ise `W = 1e30` atanır; böyle bir yüz kazara "düzlem" sayılmaz.

**W = 0 yüzün geçerli olduğunu kanıtlamaz.** Sıfır alan, kendini kesme ve ters yön ayrı denetimlerdir (alan,
işareti ters yelpaze sayısı `negFan`, yüz piramidi / hücre hacmi denetimleri, checkMesh).

Neden bu ölçü: ölçekten bağımsız (mm / m aynı karar; test edildi), köşeler üzerinde en büyük değer (ortalama içinde
kaybolmaz), çok kısa kenarlara duyarsız (yelpaze normali açısı kısa kenarda patlar), ve `D_h` sayesinde ince uzun
yüzlerin (sınır tabakası yan dörtgenleri) burulmasını küçümsemez: kısa kenarları arasında θ kadar burulmuş L×h
dörtgende büyük en-boy oranında `W ≈ θ/8`, karede `W ≈ θ/4`; `d/√A` ise `θ·√(h/L)/4` ile en-boy oranıyla söner.

Yanında ayrı ayrı raporlanan (yöneten ölçüt değil): `flatness` = `|S| / Σ|alan merkezi etrafındaki üçgen alanları|`
(OpenFOAM checkMesh'in yazdığı oran; 1 = düz), `d/√A`, yelpaze normali ile `n` arasındaki en büyük açı.

Not: bir çözücünün "eğri yüz gradyan düzeltmesi" çözüm doğruluğu özelliğidir; geometrik düzlemsellik hakkında bir
şey söylemez ve bu aşamanın yerine geçmez.

## 2. Tolerans ve anahtarlar — PROJE KARARI

| cfg anahtarı | varsayılan | anlamı |
|---|---|---|
| `planarFaces on\|off` | `on` | aşama açık / kapalı (`off`: çıktı önceki sürümle bayt bayt aynı) |
| `facePlanarTol <W>` | `0.05` | tolerans; `W > tol·(1 − 1e-6)` olan yüz işlenir (**tam eşitlik işlenir**; test edildi) |
| `planarSweeps <n>` | `30` | nokta taşıma taraması üst sınırı (0: yalnız kesme) |
| `planarSplit on\|off` | `on` | taşımadan sonra toleransın üstünde kalan yüzleri kes |
| `planarMinPieceArea <o>` | `0.02` | bir kesimin oluşturabileceği en küçük parça alan payı |
| `planarStrict on\|off` | `off` | `on`: parçaları kalite sınırını aşsa da kes (yalnız hücreyi geçersiz kılan kesim yapılmaz) |

Sınır tabakası korunması, kalite sınırlarına öncelik verilmesi ve toleransa bağlı çalışma biçimi de proje kararıdır
(bkz. 3 ve 6). `1 − 1e-6` payı, bellekte kabul edilen bir parçanın 15 haneli yazılmış koordinatlardan yeniden
ölçüldüğünde toleransı aşmaması içindir.

Varsayılan 0.05'in gerekçesi 5. bölümdeki ölçümdür: 0.05'te düzeltmenin çoğu nokta taşımayla yapılır ve yüz sayısı
%0.7–8 artar; 0.02'de %15–41, 0.01'de %54–66 artar, kalite sınırı nedeniyle kesilemeyen yüz sayısı da büyür.

## 3. Yöntem

Aşama, noktaları oynatan her şeyden (kalite iyileştirme, BL birleşimi, cila) **sonra**, son denetim ve yazıcılardan
**önce** çalışır: `[STAGE] PLANAR begin|end|skip` (POLYQUALITY ile CHECK arasında).

### 3.1 Nokta taşıma

- **Hangi düğümler:** yalnız çekirdeğin iç düğümleri. **Sınır düğümleri hiç taşınmaz** (CAD yüzeyinde dururlar;
  eğriliği azaltmak için serbestçe ya da sınıra geri izdüşürülerek taşıma *uygulanmadı* — PROJE KARARI; kenara
  `t = clamp(((x'−a)·(b−a))/|b−a|², 0, 1)` ile geri çekme kuralı bu yüzden kodda yoktur). Sınır tabakası yapısının
  düğümleri (duvar, ara katmanlar, tepe/arayüz) ve periyodik yamaya dokunan hücrelerin düğümleri de taşınmaz —
  PROJE KARARI. Rapor: "preserved points … moved among them: 0".
- **Ne zaman:** düğümün yüzlerinden en az biri toleransın üstündeyse; komşuluğu tolerans içindeyse hiç hareket yok —
  NETLEŞMİŞ YEREL KURAL.
- **Düzeltme yönü:** yüzün **alan normali** `n = S/|S|` (en küçük kareler düzlem uydurması *değil*; dörtgenler için
  karşı köşeyi kullanan özel dal **uygulanmadı**, bütün çokgenlerde alan normali kullanılır — PROJE KARARI /
  KESİNLEŞMEYEN). Tek yüz için `s = n·(x − c_f)`, `x' = x − s_lim·n` — NETLEŞMİŞ YEREL KURAL. Düğümün birden çok
  yüzü olduğundan bu yüz-başı kuralların en küçük kareler anlamında ortak çözümü alınır (tek yüzde aynı formül) —
  PROJE KARARI.
- **Adım sınırı:** düğümün, hücrelerinin diğer köşelerine en küçük uzaklığının yarısı — NETLEŞMİŞ YEREL KURAL.
  Sınıra takılan düğüm düzleme bir adımda varmaz; yinelenir ve **ölçülür**, varsayılmaz (test: sapma 0.2, d_min 1 →
  tek adımda 0; sapma 2 → 1.5).
- **Kabul:** `W_old` = düğümün yüzlerinin hareketten önceki en büyük eğriliği; her yüz için `W_new < W_old` —
  NETLEŞMİŞ YEREL KURAL. (Bu, "her yüz kendi eski değerinden iyi" kuralı *değildir*; fark test edilir.) Ek koşul —
  PROJE KARARI: hiçbir yüz toleransın üstünde ve eskisinden kötü bitemez. Reddedilirse koordinat aynen geri konur.
- **Hücre kalitesi:** tarama sonunda artımlı kalite denetimi; bir hücre geçersiz olursa, (payla ölçekli)
  diklik-dışılık / çarpıklık sınırını aşar ya da aşmışken kötüleşirse, yeni kötü ayrışma tetrahedronu ya da çok
  bükük yüz kazanırsa, orthogonal quality eşiğin (orthoPolish, yoksa 0.1) altına düşerse çevresindeki düğümler
  taramadan önceki yerlerine konur; üç kez geri alınan düğüm dondurulur. Geri alma **nedenleri sayılarıyla**
  raporlanır. Başarısız yerel düzeltme önceki geçerli ağı bozmaz.
- Tarama düğüm sırasıyla, tek iş parçacığında yapılır: sonuç iş parçacığı sayısından bağımsızdır — PROJE KARARI.

### 3.2 Kesme

- **Adaylar:** taşımadan sonra `W ≥ tolerans` olan yüzler (sınır değeri — PROJE KARARI).
- **Aday köşegenler:** her başlangıç köşesinden yelpaze üçgenlerinin işaretli alanı toplanır; toplam, alanın
  yaklaşık yarısına ulaştığı köşegen ve bir önceki aday olur (kabaca dengeli kesimler; bütün köşegenler taranmaz) —
  NETLEŞMİŞ YEREL KURAL. Adaylardan `max(W(f1), W(f2))` en küçük olan seçilir — NETLEŞMİŞ YEREL KURAL.
- Parçaların üçgen, sıfır eğrilikli ya da tolerans içinde olduğu **varsayılmaz**: her parça ölçülür, gerekirse
  yeniden kesilir ve bu sayılır ("second or later cuts").
- **Güvenlik:** bir parçanın işaretli alan payı `planarMinPieceArea`'nın altındaysa (küçük, boş ya da katlanmış
  parça) kesim reddedilir; hiçbir dengeli aday uymazsa pozitif alanlı bütün köşegenler denenir (sayılır). Parçalar
  yalnız köşegeni paylaşır: her özgün kenar tam bir parçada, her köşegen iki parçada ters yönde (testte bağımsız
  kenar sayımıyla denetlenir). Sonuç parçalarından biri yüzün kendi eğriliğinden iyi değilse yüz hiç kesilmez —
  PROJE KARARI.
- **Kalite:** parça diklik-dışılığı / çarpıklığı (payla ölçekli sınır), orthogonal quality eşiği, ayrışma
  tetrahedronu, enterpolasyon ağırlığı (< 0.05) sınırlarını bozacaksa kesim yapılmaz (yüz toleransın üstünde kalır
  ve sayılır); kesilmiş ağ gerçek hücre merkezleriyle yeniden denetlenir, zarar veren kesimler geri alınır —
  PROJE KARARI. `planarStrict on` bu önceliği tersine çevirir.
- Yeni nokta eklenmez. Parçalar yüzün yerine, aynı sahip/komşu (ya da yama) ve aynı yönle konur: OpenFOAM üst-üçgen
  sırası ve yama aralıkları korunur; hücre ve düğüm sayısı değişmez; RCM yeniden numaralama sonra çalışır.
- **Periyodik:** çift birlikte değerlendirilir (iki taraftaki eğriliğin büyüğü), kesim eş köşelerle karşı tarafa
  aynalanır, A'nın i. parçası B'nin i. parçasıyla yeniden eşlenir (ilk köşe ortak, sıra ters) — test edildi
  (`run/periodic/b_twist`, tol 0.005: 162 çift; uyum denetimi "conformal", Fluent (18) bölümü denetimi geçti).
- İç yüzlerde "kötü hücrenin tarafında yerel seçenek" **uygulanmadı**.

## 4. Çıktı

- Günlük: `[PLANAR] yuz= tolerans= olcut= ustu_once= tasinan_nokta= tasima_sonrasi_ustu= bolunen_yuz= eklenen_yuz=
  ucgenlenen_yuz= ustu_sonra= en_kotu= en_kotu_once= min_flatness_once= min_flatness= geri_alinan=
  kesilemeyen_alan= kesilmeyen_kalite= kalite_siniri_asan=` ve tür bazında (çekirdek / arayüz / katman kapağı /
  katman yan yüzü / sınır) döküm; son raporda bir satır; kayıt JSON'unda `"duzlem"` nesnesi.
- `<vaka>/duzlem_parcalar.json`: kesilen her yüzün parçaları `[ilk yüz, parça sayısı]`. `tools/bl_olcum.py` ve
  `tools/kabul_testi.py` bununla bir yüzün parçalarını BL prizma topolojisi için yeniden **tek yüz** sayar; BL
  ölçütleri gevşetilmez.
- GUI: aşama listesinde "Yüz düzleştirme", sonuç özetinde `[PLANAR]` satırı; toleransın üstünde yüz kaldıysa uyarı.
- Eğriliğin kaynağı (v33, yalnız tanı; sınıf A, ağı değiştirmez): `diagnostics full` ya da `PM_PROF=2` ile her ara
  aşama işaretinde (`ffDiag`: `POLY(cekirdek)` = dual'ın kendisi, `BLJOIN`, `TOPO-temizlik`, `optimize+onarim`,
  `katman-duzeltme`, `face-tet-polish`, `orto-polish`, `smooth+volratio` = PLANAR girişi) bir satır:
  `[PLANARDIAG] <işaret> yuz= tolerans= ustu= ic_ustu= sinir_ustu= en_kotu=`. Varsayılan (`diagnostics light`) ve
  `PM_PROF=1` günlükleri değişmez (`PM_PROF=1`'in aşama süreleri karşılaştırılabilir kalsın diye). PLANAR'a giren
  eğriliğin dual kurulumundan mı, sonraki nokta taşımalarından mı geldiğini ayırır (ör. keskin_kama: dual 1572 yüz,
  temizlik sonrası 1559, orto-polish sonrası 1684, PLANAR girişi 1681).

## 5. Ölçülen etki (2026-11-20, OpenMP derlemesi, 2 çekirdek; süreler paylaşılan makinede, ±%50 oynar)

`bench/duzlem_karsilastirma.py` ile; "üstü" bağımsız denetimle (yazılan dosyalardan) doğrulanmıştır. Hücre ve düğüm
sayısı hiçbir koşuda değişmedi. Bütün koşularda `checkMesh` (seçeneksiz) "Mesh OK.", sonuç "mesh valid, all quality
limits met".

| vaka | tol | yüz (artış) | tol üstü: önce → taşıma → son | en kötü W | min flatness | flat<0.8 | non-ortho maks / ort | skew maks | OQ min / <0.1 / <0.25 | PLANAR süresi |
|---|---|---|---|---|---|---|---|---|---|---|
| kutu | kapalı | 142846 | – | 0.445 | 0.757 | 4 | 64.69 / 8.20 | 2.085 | 0.233 / 0 / 9 | – |
| kutu | 0.05 | 143887 (+0.7%) | 21512 → 955 → 36 | 0.340 | 0.838 | 0 | 64.98 / 8.12 | 3.198 | 0.210 / 0 / 26 | 1.5 s |
| kutu | 0.02 | 164792 (+15%) | 47198 → 17215 → 298 | 0.373 | 0.832 | 0 | 65.18 / 9.36 | 3.720 | 0.200 / 0 / 283 | 3.2 s |
| kutu | 0.01 | 219701 (+54%) | 70395 → 56755 → 696 | 0.373 | 0.832 | 0 | 65.04 / 10.70 | 3.725 | 0.200 / 0 / 590 | 2.4 s |
| sektör (periyodik) | kapalı | 39054 | – | 0.556 | 0.642 | 11 | 61.49 / 12.34 | 1.607 | 0.203 / 0 / 2 | – |
| sektör | 0.05 | 42201 (+8.1%) | 6639 → 2806 → 185 | 0.494 | 0.761 | 2 | 65.08 / 13.53 | 3.435 | 0.201 / 0 / 89 | 0.8 s |
| sektör | 0.02 | 54973 (+41%) | 15744 → 13141 → 555 | 0.494 | 0.761 | 3 | 65.93 / 15.33 | 3.729 | 0.200 / 0 / 430 | 0.8 s |
| sektör | 0.01 | 65005 (+66%) | 20777 → 19644 → 850 | 0.494 | 0.730 | 4 | 65.91 / 15.65 | 3.713 | 0.200 / 0 / 758 | 0.2 s |
| swirler new3ar | kapalı | 487829 | – | 0.692 | 0.531 | 462 | 65.08 / 11.28 | 3.277 | 0.200 / 0 / 615 | – |
| swirler | 0.05 | 511653 (+4.9%) | 91580 → 25476 → 5725 | 0.588 | 0.537 | 86 | 66.32 / 11.89 | 3.728 | 0.200 / 0 / 1562 | 7.2 s |
| swirler | 0.02 | 639909 (+31%) | 182117 → 127652 → 10387 | 0.620 | 0.537 | – | 66.23 / 13.53 | 3.740 | 0.200 / 0 / 3609 | 9.7 s |
| swirler | 0.01 | 788312 (+62%) | 250005 → 228103 → 12884 | 0.692 | 0.531 | – | 66.56 / 14.00 | 3.862 | 0.200 / 0 / 6186 | 17 s |
| swirler, `planarStrict on` | 0.05 | 519296 (+6.5%) | 91580 → 25476 → 1123 | 0.470 | 0.537 | – | **87.39** / 12.28 | **5.955** | **0.00004 / 1832** / 4741 | 8.5 s |

Swirler, varsayılan (0.05), türe göre (yüz / tol üstü / taşımadan sonra / kesilen / eklenen / üstünde kalan özgün yüz):
çekirdek 191263 / 78439 / 12335 / 11263 / 13931 / 1313; arayüz 22796 / 1695 / 1695 / 1226 / 1575 / 637; katman kapağı
45592 / 2666 / 2666 / 893 / 1070 / 2100; katman yan yüzü 204123 / 8622 / 8622 / 7028 / 7028 / 1594; sınır 24055 / 158 /
158 / 157 / 220 / 1. Flatness < 0.99 olan yüz: 67580 → 6117; < 0.9: 3004 → 510.

`checkMesh -allGeometry -allTopology` farkları (kapalı → 0.05): kutu — içbükey açılı yüz 269 → 110, flatness<0.8
4 → 0, içbükey hücre 3709 → 3568; sektör — 165 → 72, 11 → 2, **1110 → 2343**; swirler — yüz tet hatası 684 → 385,
içbükey açılı yüz 5397 → 2718, flatness<0.8 462 → 86, **içbükey hücre 16386 → 23960**, küçük hacim oranı 9 → 6.
"Concave cells (using face planes)" sayısı **artar**: kesilen yüzün parçaları ayrı düzlemler olduğu için hücre bu
denetime göre içbükey sayılır. Üst-üçgen sıralaması bütün koşularda "OK".

**Kötüleşenler (açıkça):** yüz sayısı ve süre artar; en büyük çarpıklık parça başına ölçüldüğü için yükselir (kutu
2.09 → 3.20, sektör 1.61 → 3.44; sınır 4, pay 0.93); OQ < 0.25 hücre sayısı artar (615 → 1562); ortalama
diklik-dışılık swirler ve sektörde biraz artar; içbükey hücre sayısı artar. Parça başına ölçülen değerler, aynı
geometride yüz bütünken ortalama normalin gizlediği eğriliği görünür kılar.

**Korunanlar (swirler, `tools/duzlem_denetim.py --karsilastir`):** taşınan sınır noktası 0 / 47076; yama adları ve
tipleri aynı; yamaların vektör alanı farkı ≤ 4e-17; skaler alan yalnız kesilen swirler_wall'da +1.1e-4 (eğri yüz →
düzlem parçalar); hacim bağıl farkı 6.3e-7.

**Sınır tabakası kalınlığı (swirler, `tools/bl_olcum.py`, önce = sonra):** plenum_wall d1 0.394590707 mm, T
1.43621852 mm; chamber_wall d1 0.468511146, T 1.70538057; swirler_wall d1 0.126911197, T 0.462611322; tanınan yüz
2697/2697, 2607/2607, 17492/17492 — düzleştirme öncesi ve sonrası aynı (BL düğümleri taşınmadığı ve parçalar tek yüz
sayıldığı için). Bu, BL yan yüzlerinin hepsinin düzlem olduğu anlamına **gelmez**: 204123 yan yüzden 1594'ü ve 45592
kapaktan 2100'ü toleransın üstünde kalmıştır.

## 6. Sınırlar ve açık konular

- **Her yüz tolerans içinde değildir.** Varsayılan kipte toleransın üstünde kalan yüz: kutu 36 (%0.03), sektör 185
  (%0.4), swirler 5725 (%1.1). Nedenleri raporlanır: kesimi bir kalite sınırını bozacak yüzler (swirler: 5594
  yüz/parça) ve geçerli kesimi olmayanlar (131). En kötü W ve en düşük flatness bu yüzlerde kalır. `planarStrict on`
  sayıyı 1123'e indirir ama 1278 hücre kalite sınırını aşar ve checkMesh çarpıklık denetimi başarısız olur; hücreyi
  geçersiz kılacak kesim o kipte de yapılmaz. — KESİNLEŞMEYEN: bu yüzler için (yeni nokta ekleme, BL sütun yönlerini
  düzlem yan yüz verecek biçimde kurma) başka bir yol.
- İnce katman hücrelerinde kapak yüzünü kesmek parça merkezlerini hücre ekseninden uzaklaştırır ve hücrenin
  orthogonal quality değerini düşürür; bu yüzden eğri duvardaki kapakların çoğu kesilmez (2666'dan 893'ü kesildi).
  Daha ince ilk katmanda (büyük en-boy oranı) bu etki büyür — KESİNLEŞMEYEN.
- Eğri CAD yüzeyindeki sınır yüzleri yalnız kesilerek düzleşir (köşeleri CAD üzerinde kalır).
- Dörtgenler için özel düzeltme yönü dalı ve sınır düğümlerinin sınıra kısıtlı taşınması uygulanmadı.
- Tolerans (0.05), alan payı (0.02), tarama sayısı, durma ölçütü (art arda iki taramada 1/64'ten az iyileşme), geri
  alma / dondurma sayısı (3) bu ölçümlerden türetilmiş proje kararlarıdır; evrensel sayılar değildir.
- Süre: taşıma tek iş parçacıklıdır; swirler'da aşama toplam sürenin yaklaşık üçte biri kadar ek süre getirir.
