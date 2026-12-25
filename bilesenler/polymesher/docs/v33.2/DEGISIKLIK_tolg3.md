# DEGISIKLIK_tolg3: yüzey denetim toleransı ölçekten bağımsız (dal fix/tol-g3, taban v33.1)

## Sorun
gen5 uçağının yalnız uzak alan kutusu büyütüldü (STEP: ±1.36 m → ±25 m, uçak aynı). v33.1 REGIONS'ta durdu:
`degenerate triangles 8, coincident nodes 4` → `[AUTO-SURF] cleanup ... refused: the surface is not a closed, oriented
2-manifold` → `REGIONS fail ... heal the CAD model` (`surfaceCleanup onFail` ile de aynı).
Kök sebep: `mergeTol = 1e-9 × köşegen` (polyMesher.cpp eski :10981). Köşegen 6139 → 86602 mm, tolerans 6.1e-6 → 8.66e-5 mm;
uçaktaki 5.6e-5 mm'lik CAD mikro kenarları artık `checkSurface`'te "çakışık düğüm" / "bozuk üçgen". Temizliğin kapısı
(`surfClean`, bozuk üçgen onarımı) `nCoincidentNodes == 0` istediği için tam da bu kenarları çökertecek temizlik reddediliyordu.
Ayrıca (birim testte bulundu) tolerans mikro kenardan büyükken `repairDegenerateTriangles` ardışık çökertmenin ara
adımını ("M → P"den sonra P-Q kenarı henüz duruyor) "komşu üçgen bozulur" diye reddediyordu: kapı açılsa da temizlik
yarım kalırdı.

## Tasarım kararı (öneriler a/b/c'nin değerlendirmesi)
Seçilen: **(a) + (c), (b)'nin tavan biçimiyle birlikte**; son denetim (`ok()`) aynen sıkı.

* **(a) Çakışık düğümleri sınıfla** — seçildi, asıl düzeltme. Bir ağ kenarıyla bağlı çakışık çift = toleranstan kısa
  kenar = mikro kenar (temizliğin işi); bağlı olmayan çakışık çift (iki yaprak değiyor, dikiş birleşmemiş) topoloji
  kusuru. Bu ayrım hiçbir ölçeğe dayanmaz: hangi tolerans seçilirse seçilsin, CAD mikro kenarları (OCC toleransı ~1e-7)
  bir ölçekte toleransı aşar; sınıflandırma kapıyı her ölçekte doğru karar verdirir.
* **(c) Doğrulama sırası** — seçildi. Kapı `SurfaceCheck::topologyOk()` (kapalı, yönlü, manifold, yinelenen üçgen yok,
  bağlı olmayan çakışık düğüm yok, hacim > 0). Bozuk üçgen + bağlı çakışık düğüm varken önce mikro temizlik / bozuk üçgen
  onarımı çalışır, yüzey Gmsh'ten yeniden çıkarılıp **baştan denetlenir** ve `ok()` (tüm sayımlar 0) şartı değişmedi.
  Gerçek topoloji kusurlarında eskisi gibi durulur.
* **(b) Yerel ölçek** — yalnız tavan olarak: `mergeTol = min(1e-9 × köşegen, 1e-4 × minSize)`. Tamamen yerel (üçgen
  kenarı, kabuk köşegeni) tolerans reddedildi: v33.1 değerini küçük kutulu modellerde de değiştirir (sınıf A riski,
  gen5'te 2 bozuk üçgenin sayımı tolerans eşiğine yakın) ve tek başına yetmez (mikro kenar her zaman bir eşiğin altına
  düşebilir). Tavanın anlamı: `1e-4 × minSize` = mikro kenar sınırının (`1e-3 × minSize`) onda biri, yani denetimin
  "toleranstan kısa" dediği her kenar temizliğin çökerttiği bir mikro kenardır; uzak alan ne kadar büyürse büyüsün
  tolerans bu değeri geçmez. Tavan yalnız köşegen / minSize > 1e5 iken devreye girer (bugüne kadarki tüm vakalar
  altında: değer v33.1 ile aynı). g3'te (86602 / 1) devrede değil; g3'ü (a)+(c) çözer.
* **Onarımın ara adımı** (yeni bulgu): `repairDegenerateTriangles::admissible` içinde "komşu üçgen bozulur" testi, yeni
  üçgen yalnız toleranstan kısa bir kenarı (çakışık çift) yüzünden bozuksa reddetmez: bu, aynı onarımda sonra
  çökertilecek mikro kenardır; kalırsa sondaki "a degenerate triangle is left" testi ve yeniden denetim yakalar.
  Çakışık düğümü olmayan yüzeyde böyle kenar oluşamaz (çökertme düğümü yalnız başka bir düğümün yerine taşır), yani
  v33.1'in kabul ettiği her yüzeyde kural aynıdır.

## İkinci bulgu: uzak alan büyüyünce kapak tohum planı bellek taşması (TET başında)
REGIONS geçtikten sonra g3 tam koşusu TET başında (`[SIZE] volumeSizeScale ...` satırından hemen sonra, `capSeedPlan`)
**OOM** ile öldü (dmesg: pm 6.26 GB RSS, 7.8 GB'lık cgroup; rc=137). Sebep: `pct::planSeeds` sınır üçgenlerini
`detail::TriGrid`'e (hücre = 2 × medyan h_kap ≈ 10 mm) sınır kutularının kapladığı **her hücreye** koyuyor; 50 m kutunun
1250 mm'lik uzak alan üçgenleri tek başına ~1e8 girdi. Eski kutuda (125 mm üçgen) önemsiz. Bu da aynı "yalnız uzak alanı
büyüt" gerilemesi; kullanıcının 128 GB makinesinde muhtemelen geçer ama yavaş ve bellek açısından ölçeksiz.
Düzeltme (`pm_captrans.hpp:429-484`, `:514`): 4096'dan çok hücre kaplayan üçgen 64 kat iri ikinci bir ızgaraya konur,
sorgu iki ızgarayı da tarar. Karar (`yuz_yakin`) "herhangi bir üçgen r'den yakın mı" sorusudur ve kesin uzaklık testiyle
verilir; sorgu kutusuna değen her üçgen yine aday olduğu için sonuç sıra ve tekrar ziyaretten bağımsız, **bayt bayt aynı**.
Test: `tests/cpp/captrans_tests.cpp:293-328` (4000 h'lik üçgen levhanın 0.5 h üstünde: 144/144 `yuz_yakin`; uzakta: plan aynı).

## Üçüncü bulgu: küçük yüz eşiği A_lim uzak alanla büyüyordu (POLYQUALITY 869 s)
İkinci düzeltmeden sonraki g3 tam koşusu geçerli bitti (`mesh valid, all quality limits met`, 1119 s) ama POLYQUALITY
869 s sürdü (eski küçük kutu: ~63 s). Sebep: `pmd::sliverArea = 1e-8 × L_min² / N`, L_min = sınır kutusunun en küçük boyutu;
kutu ±1.36 m → ±25 m iken A_lim 0.0496 → **25 mm²**; 5 mm'lik duvar ağının 2.1 milyon yüzü "mutlak" aday, 494 bin
kaldırma, `GERI ALINDI`, kısmi kabul turları. Düzeltme (`pm_dual.hpp:495-505`, `pm_dualhost.hpp:965-966, 1001`):
`A_lim = min(1e-8 L_min², (minSize/4)²) / N`. Tavan yalnız L_min / minSize > 2500 iken devrede; ölçülen en büyük oran
gen5 küçük kutu 2227 (A_lim/minSize²: gen5 0.0496, kutu_300k 0.020, swirler_255k 0.0018, diğerleri < 1e-4; 61 cfg
pm_v331 ile koşturulup okundu). Devrede değilken ifade v33.1 ile aynı sırada hesaplanır (bit bit). g3: A_lim 0.0625
(küçük kutu: 0.0496). Testler: `tests/cpp/dual_tests.cpp:360-365`.

## Değişiklikler (file:line)
* `pm_bl.hpp:318-321` `SurfaceCheck::nCoincidentLinked` (çakışık çiftlerden ağ kenarıyla bağlı olanlar).
* `pm_bl.hpp:335-343` `SurfaceCheck::topologyOk()`; `ok()` değişmedi.
* `pm_bl.hpp:344-355` `bl::surfaceMergeTol(diag, minSize)`, `bl::surfaceMergeTolCapped`.
* `pm_bl.hpp:393-416` çakışık tarama çiftleri toplar (`omp critical`, yalnız bulunduğunda; sayım iş parçacığından
  bağımsız); `:426-431` kenar sıralamasından sonra ikili arama ile bağlı/bağsız ayrımı.
* `pm_bl.hpp:1061-1067` onarımın ara adım kuralı (yukarıda).
* `polyMesher.cpp:10981-10988` tolerans `bl::surfaceMergeTol`, `linkedNote` yardımcı lambda.
* `polyMesher.cpp:10995-11004` günlük: `coincident nodes N (M of them joined by a mesh edge: micro edges)` yalnız M > 0;
  tolerans satırı tavan devredeyse `1e-4 x minSize: below 1e-9 x bounding-box diagonal`; M > 0 ve topoloji sağlamken
  açıklama satırı. M = 0 ve tavan yokken günlük bayt bayt v33.1.
* `polyMesher.cpp:11057` mikro temizlik kapısı `c.topologyOk()`; `:11228` bozuk üçgen onarımı kapısı `c.topologyOk()`;
  hata mesajı (`:11277`) ve "after the repair" satırı (`:11105`) `linkedNote`.
* `tests/cpp/surf_tol_tests.cpp` (yeni, 83 denetim): aynı gövde (birim küp + 5.6e-5 mikro eğri), uzak alan kenarı
  3 .. 3e6: her boyutta `topologyOk`, bağsız çakışık 0, aynı mikro census, temizlik planlanır, sonrası `ok()`, temizlenmiş
  gövde yüzeyi tüm boyutlarda aynı üçgen kümesi; v33.1 toleransıyla da kapı sınıflandırmayla açık; karşı örnekler
  (köşede değen iki gövde = bağsız çakışık, manifold dışı kenar) her boyutta kapıyı kapatır; 1 / 4 iş parçacığı aynı sayım.
  Değişiklik öncesi kodla bu testin 9 denetimi düşüyordu (onarımın ara adım reddi).
* `pm_captrans.hpp:429-484` `detail::TriGrid` iki düzeyli (ince + iri), `TriGrid::any`; `:514` `faceNear` onu kullanır.
* `tests/cpp/captrans_tests.cpp:293-328` iri üçgen testi (3 denetim).
* `pm_dual.hpp:495-505` `sliverArea(L_min, N, minSize)` tavanlı, `sliverAreaCapped`; `pm_dualhost.hpp:965-966, 1001`
  çağrı ve günlük etiketi (`(minSize/4)^2/N < 1e-8 Lmin^2/N` yalnız tavan devredeyken).
* `tests/cpp/dual_tests.cpp:360-365` tavan testleri (5 denetim).
* `docs/kap_gecisi.md` kurallar tablosu (üçgen ızgarası satırı); `docs/tet_poly_donusum.md` (A_sliver kuralı ve anahtar tablosu).
* `docs/bl_once_mimari.md` §2 (tolerans, sınıflandırma, onarım ara adımı), `docs/yuzey_denetim.md` ek (v33.2 maddesi).

## Doğrulama
Kanıt dizini `/home/claude/g3/fix/` (ikililer `pm_tolg3c` = son hâl; `dog/` karşılaştırma çıktıları).

| Vaka | Sonuç |
|---|---|
| g3 REGIONS (kullanıcı cfg, surfaceLoad'suz; `reg/`) | `coincident nodes 4 (4 of them joined by a mesh edge: micro edges)` → temizlik: 20 çökertme (10 CAD köşesi birleşmesi), 40 üçgen; sonra tüm sayımlar 0, kenar 0.0856 .. 1568 |
| g3 REGIONS, kullanıcının `surface.pmsurf`'ü (hash yamalı; `reg_pmsurf/`) | yüzey yeniden kullanıldı, aynı temizlik, geçti |
| g3 REGIONS `surfaceCleanup onFail` (`reg_onfail/`) | v31 bozuk üçgen onarımı: 8 üçgen, 4 kenar; sayımlar 0 |
| Yerel temizlik g3 ↔ gen5 küçük kutu (v33.1 `w3_t1`) | 20 `collapse:` satırı CAD varlıkları ve kenar uzunluklarıyla **birebir aynı** (24 mikro kenar census'u iki modelde de) |
| **g3 tam koşu, tetThreads 1, son ikili** (`tam3/`) | **RESULT: mesh valid, all quality limits met (322 s)**; tek geçiş; POLYQUALITY 92 s; 471 962 hücre. (v33.1: REGIONS fail. Ara ikililer: `tam/` OOM rc=137 kapak tohum ızgarası; `tam2/` geçerli + limitler tamam ama 1119 s, POLYQUALITY 869 s — A_lim) |
| gen5 küçük kutu REGIONS, v33.1 ↔ yeni (`reg_old/gen5`, `reg_old/feat`) | günlük (zaman hariç) **0 satır fark** |
| gen5 küçük kutu tam koşu, v33.1 ↔ yeni (`old_tam/v331`, `old_tam/new`, `old_tam/new_c`) | **fark yok**: 8 polyMesh/kayıt dosyası bayt bayt (kayıt süreleri hariç) + günlük (zaman hariç) aynı; hem ara ikili hem son ikili (`new_c`, 645 s); RESULT: mesh valid, all quality limits met |
| REG-A 9 vaka × nt 1,2 (ref /home/claude/pm_v331, son ikili; `dog/regA_c.txt`) | **SONUC: fark yok** (18/18 OZDES) |
| Kabul varyantları *_first/_ar/_bl_yok + mikro_kose 5 cfg (`dog/kabul_c.txt`) | **SONUC: fark yok** (88/88 OZDES; swirler_* 6 cfg geometrisiz, iki ikilide kod=1, v33.1 matrisindeki gibi) |
| kutu_300k, swirler_255k nt 2 (`dog/bench_c.txt`) | **SONUC: fark yok** (2/2 OZDES) |
| tests/cpp (14 paket, `dog/ut.txt`) | hepsi geçti; yeni `surf_tol_tests` 83/83, `captrans_tests` 121/121 (+3), `dual_tests` 230/230 (+5) |
| pytest (`dog/pytest.txt`) | 325 geçti, 82 atlandı, 1 toplama hatası (`test_buyuk_mesh_gui.py`: bu ortamda PyQt5 yok) |
| MinGW-w64 GCC 13 posix `-fsyntax-only -fopenmp` | temiz (0 satır); `-Wall` ile yalnız önceden var olan uyarılar |

Süreler gürültülü (2 çekirdek, başka ajanın tam koşuları aynı makinede); bayt eşitliği esas.

## Kalan riskler
* Bağlı çakışık çift sayımı "kenar ≤ tolerans" ile eş değil: kenarla bağlı ama aralarında başka bir kenar olmayan
  çakışık çiftleri de sayar (ör. bir üçgenin iki köşesi). Sınıflandırma için yeterli; sayılar yalnız günlükte.
* Kapı artık bağlı çakışık düğümlü yüzeyde temizliği çalıştırıyor. Temizlik bir mikro kenarı çökertemezse (CAD
  köşesi kuralı vb.) son `ok()` denetimi eskisi gibi durdurur; mesaj "the repaired surface still fails the checks".
* `surfaceCleanup off` + katmanlar: yalnız v31 bozuk üçgen onarımı çalışır (kapı `topologyOk`); g3'te denenmedi.
* Tavan `1e-4 × minSize`: minSize'ı model ölçeğinin 1e-5'inden küçük veren bir kullanıcıda (köşegen / minSize > 1e5)
  tolerans v33.1'den küçük olur (daha sıkı); bu durumda ölçülmüş bir vaka yok.
* Köşegene bağlı başka toleranslar kaldı, g3 yolunda değiller: periyodik eşleme `tolCom = 1e-3 × köşegen`,
  `tolVert = 1e-5 × köşegen` (polyMesher.cpp:10354), yüzey yeniden kullanım karşılaştırması `1e-9 × köşegen`
  (:10495), düzlemsellik `1e-6 × köşegen` (:10648). Periyodik modelde uzak alan büyütülürse aynı sınıftan gerileme
  olabilir; ayrıca ele alınmalı.
* A_lim tavanı (minSize/4)² seçimi: v33.1'de ölçülen en büyük A_lim/minSize² 0.0496 (gen5 küçük kutu); tavan 0.0625
  bu vakayı %26 payla dışarıda bırakıyor. L_min / minSize 2227..2500 aralığındaki bir modelde davranış v33.1'dir,
  üstünde tavanlıdır (sürekli).
* Windows exe yeniden derlenmedi (yalnız MinGW `-fsyntax-only`); kullanıcının 24 çekirdek / tetThreads 20 koşusu
  burada denenmedi (yalnız tetThreads 1).
