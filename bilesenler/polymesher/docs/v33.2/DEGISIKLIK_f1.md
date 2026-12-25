# DEGISIKLIK_f1 — özellik kenarı kuralı: "CAD yüzü farklı" + iğne koruması (`pmsf::classifyEdges`)

Dal `feat/f1` (taban `main` = v33.1 c651651). Plan: `/home/claude/feat/plan/PLAN.md` §2.1, §3 F1.
Bu paket yalnız **kuralı** uygular. Tüketicilere bağlama (`cadFeatures` anahtarı, `wallFeature`, `cap`, katmansız, `nodeRing`,
günlük / kayıt, kesin sayaç) F2'nin işi. `polyMesher.cpp` ve `pm_bl.hpp` dosyalarına dokunulmadı: bu dal tek başına
derlendiğinde çıktı v33.1 ile bayt bayt aynı.

## Ne değişti

`pm_surf.hpp`:
* `:781-797` yorum bloğu kuralın tek tanımı oldu (yamaFarki / aci / yuzFarki / igne / cad / ozellik). `(void)triFace` kalktı.
* `:800-806` `EdgeClass`: yeni alanlar `faceDiffer`, `cad`, `needle` (varsayılan 0).
* `:807-812` `EdgeClassOptions { featureAngleDeg = 40; cadFeatures = false; needleRatio = 0.25; }`.
* `:813-818` `EdgeClassResult`: yeni sayaçlar `nFaceDiffer`, `nCad`, `nNeedle`.
* `:820-886` yeni imza `classifyEdges(x, tri, triPatch, triFace, curveOf, const EdgeClassOptions&)`:
  * `faceDiffer = triFace[t0] >= 0 && triFace[t1] >= 0 && triFace[t0] != triFace[t1]` (−1 etiket hiçbir zaman farklı sayılmaz:
    kalkmış / bilinmeyen üçgenler).
  * Yalnız `cadFeatures && faceDiffer && !patchDiffer && !aci` olan kenarda iğne testi: t0 ya da t1'in karşı düğümü kendi CAD
    yüzünün sınırında (düğüme değen üçgenlerin ≥ 0 yüz etiketlerinin min ≠ max; O(üçgen) ön geçiş, yalnız `cadFeatures`
    açıkken) **ve** `|n| < needleRatio · |e|²` (= yükseklik / kenar < oran; kesin `<`). `|e| = 0` → iğne.
    `needle = 1` ise `cad = 0`, aksi hâlde `cad = 1`.
  * `feature = patchDiffer || aci || cad`. Açı ya da yama özelliği olan kenarda iğne koruması **uygulanmaz**.
  * Sayaç anlamları: `nFeature` bütün özellikler, `nAngle = !patchDiffer && aci`, `nCurveSmooth = eğri üzerinde && !feature`
    (değişmedi). `nInteriorAngle` = eğri kimliği bilinmeyen kenarlarda **yama / açı** özellikleri (`!cad`): F2 sınıflandırmayı
    eğri haritası olmadan (`curve = -1`) çağırınca `cad` kenarları bu sayacı şişirmesin diye. `cadFeatures` kapalıyken
    `cad = 0` olduğundan v33.1 ile aynı.
  * Eğri kimliği kurala girmez (yalnız günlük için taşınır).
* `:887-895` eski imza `classifyEdges(..., double featureAngleDeg)` = `{featureAngleDeg, cadFeatures = false}` ince sarmalayıcı.
* `:896-904` `featureKeys(const EdgeClassResult&)` → sıralı `edgeKey` listesi (F2: `bl::Params::featureEdges`, `extraFeature`).

`tests/cpp/surf_tests.cpp`: `:72-114` v33.1 gövdesinin birebir kopyası `classifyEdgesV331` (geri dönüş referansı),
`:116-179` fikstürler (`foldStrip`, `needleFix`), `:539-` 40 yeni denetim (bkz. aşağı). Mevcut 4 `classifyEdges` testi
(eski imza) değişmedi.

## Doğrulama

| Ne | Komut | Sonuç |
|---|---|---|
| Birim testleri | `g++ -O1 -std=c++17 -Wall -Wextra -I. tests/cpp/surf_tests.cpp -o surf_tests && ./surf_tests` | **186 geçti, 0 kaldı** (146 eski + 40 yeni), uyarısız |
| Diğer ilgili birimler | `bl_gen_tests`, `dual_tests`, `surf_repair_tests`, `captrans_tests` | 76 / 225 / 119 / 118, hepsi geçti |
| MinGW sözdizimi | `x86_64-w64-mingw32-g++ -std=c++17 -Wall -Wextra -fsyntax-only -I. tests/cpp/surf_tests.cpp` | uyarısız |
| Geri dönüş (REG-A + `mikro_kose`) | `perf_karsilastir.py --ref /home/claude/pm_v331 --yeni <bu dal> --durum run/accept/{kutu_silindir,keskin_kama,kama_aralik,aralik_1x,basamak,boru,l_kanal,ince_plaka,kutu_tum_duvar,mikro_kose}.cfg --is-parcacigi 1,2` | **SONUC: fark yok** (10 vaka × nt 1, 2; 8 dosya + günlük). Günlük: `/home/claude/feat/f1/rega.log`, tablo `rega.md` |
| Süre | `/home/claude/feat/f1/tara` (gen5 yüzeyi 224 908 üçgen) | `cadFeatures` açık **0.094 s** (ölçüt < 0.3 s); swirler 0.022 s; 80 k üçgenlik birim ızgarası 0.02 s |

Yeni birim denetimleri (kabul ölçütü (i) ile eşleşme):
* düz iki CAD yüzü (0°, tek yama, teğet) → `cad = 1`; her dikiş kenarı ve yalnız onlar yükselir; `nFaceDiffer`, `nAngle`, `nInteriorAngle` anlamları;
* yumuşak kırık 8°, 20°, 39.9° → `cad = 1`; 50° → `cad = 0, feature = 1` (açı), `nAngle` = 3, `nCad` = 0;
* iki yama → `patchDiffer`, `cad = 0`;
* tek yüzün kendi dikişi (iki yan aynı yüz, eğri kimliği 9) → `feature = 0`, `nCurveSmooth` = 3;
* teğet dikiş düzlem → R = 1 yay (dikişte 5°): `cad = 1`; yayın kendi 10° kenarları (tek yüz) özellik değil;
* iğne (h/e = 0.1, karşı düğüm yüz sınırında) → `needle = 1, feature = 0`, `nNeedle` = 1; aynı iğne 60° → `feature = 1, needle = 0`;
  iki yamalı iğne → yama özelliği korunur; karşı düğüm yüz içinde → `needle = 0, cad = 1`;
* eşik sınırları: h/e 0.249 → iğne, 0.25 → iğne değil (kesin `<`), 0.251 → `cad`; oran 0.15 / h/e 0.2 → `cad`; oran 0.40 /
  h/e 0.39 → iğne; oran 0 → koruma kapalı; ölçek ×1e-3 / ×1e3 aynı karar; dejenere kenar (|e| = 0) → iğne;
* yüz etiketi −1 → `faceDiffer = cad = needle = 0`;
* `cadFeatures = false` (eski imza **ve** seçenekli imza) → 7 fikstürde v33.1 kopyasıyla alan alan + sayaç sayaç aynı;
  `cadFeatures = true` ama yüz sınırı yok → v33.1 ile aynı (sınıf A);
* 5 rastgele permütasyon (düğüm numarası, üçgen sırası, üçgen içi döndürme) → kenar başına aynı `feature / cad / needle / faceDiffer`;
* `featureKeys` sıralı ve tam olarak özellik kenarları.

## Eşik duyarlılık taraması (`needleRatio`)

Araç: `/home/claude/feat/f1/tara.cpp` (depo dışı; `g++ -O2 -std=c++17 -I/home/claude/wt/f1 tara.cpp -o tara && ./tara <surface.vtk> 5 40`),
tam çıktı `/home/claude/feat/f1/tara.out`. Yüzeyler: gen5 `/home/claude/feat/kok/yuzey/surface.vtk`; swirler ve mini vaka
(`dikis/cad_dikis.step`) `pm_v331` `surfaceOnly` ile üretildi (`/home/claude/feat/f1/{sw,dk}/`). Not: `surfaceOnly` yüzeyi
boru hattındaki `B.sm.s` ile birebir değil (gen5'te CAD aday kenarı 5417, prototip koşusunda 5425; swirler'da 2183 = prototip).
Site = 5 mm yarıçaplı açgözlü küme (gen5 mm).

| oran | gen5 nCad | gen5 nNeedle | gen5 site (aile) | swirler nNeedle | mini nNeedle |
|---|---|---|---|---|---|
| 0.10 | 5401 | 16 | 10 (5 × ±y) | 0 | 0 |
| 0.15 | 5393 | 24 | 10 (5 × ±y) | 0 | 0 |
| 0.20 | 5389 | 28 | 14 (5 × ±y) | 0 | 0 |
| **0.25** | **5385** | **32** | **14 (5 × ±y)** | **0** | **0** |
| 0.30 | 5377 | 40 | 16 (**6** × ±y) | 0 | 0 |
| 0.40 | 5367 | 50 | 20 (6 × ±y) | 0 | 0 |
| 0.54 | 5357 | 60 | 24 (6 × ±y) | 0 | 0 |

0.10–0.25 aralığında iğne kenarlarının hepsi aynı 5 ailede (her biri y'de ayna çifti → simetrik, deterministik):
(917.2, ±66.7, 3.2) yüz 34-35 / 103-104 (Y2'deki (917, −66.8) noktası); (304–310, ±96.4, 0) 51-52 + 57-61 / 120-121 + 126-130
(şerit 51/120'nin sivri ucu, Y2 (304.3, −96.6)); (770–776, ±96.4, 0) 51-52 / 120-121 (Y2 (777.3, −96.6)); (302.7, ±18.5, 45)
43-44, 49-61 / 112-113, 118-130; (609.5, ±95.4, 8.3) 64-65 / 133-134. Oran büyüdükçe aynı şerit uçlarında kenar sayısı uca
doğru uzar (0.15 → 0.25: +8 kenar, yeni aile yok). **0.30'da yeni bir aile** girer: (777.1, ±67.6, 15.1) yüz 31-79 / 100-148
(h/e 0.25–0.30 arası). Swirler ve mini vakada aday kenarların karşı düğümleri ya yüz içinde ya da h/e ≥ 0.54: her oranda 0.

Koruma ölçüsünün (min h/e, karşı düğüm yüz sınırında) gen5 dağılımı, 5417 aday kenar:
`[0, .05) 4 · [.05, .10) 12 · [.10, .15) 8 · [.15, .20) 4 · [.20, .25) 4 · [.25, .30) 8 · [.30, .40) 10 · [.40, .54) 10 · ≥ .54 221 · sınır karşı düğümü yok 5136`.
Yani plan §1.2'deki "iğne 0.05–0.13 / sağlıklı ≥ 0.54" ayrımı Y2 sitelerinde geçerli, ama yüzeyin tamamında 0.15–0.54 arası
boş değil (36 kenar); bunlar aynı şerit uçlarında uca uzak üçgenler + 0.30'da giren 31-79 ailesi.

**Karar: 0.25 kalır.** Gerekçe: aile kümesi 0.10–0.25'te sabit (yalnız uçta kenar sayısı oynuyor), plan §1.6'daki iğne
korumalı gen5 koşusu (`g5_g`, 0.25) kalite kapısını geçti; 0.30 ve üstü ölçülmemiş yeni bir aileyi CAD kuralından çıkarır
(gereksiz ihlal riski), 0.15 ve altı şerit ucunda daha çok ince sektör bırakır. Tam gen5 koşusu bu pakette yapılmadı (plan:
tam koşuları test ajanı yapar); eşiğin kalite etkisi T3 / T4'te ölçülür.

## F2 ile arayüz uyumu

* İmza ve alan adları plan §3 sözleşmesiyle birebir: `EdgeClass{…, faceDiffer, cad, needle}`, `EdgeClassOptions{featureAngleDeg,
  cadFeatures, needleRatio}`, `EdgeClassResult{…, nFaceDiffer, nCad, nNeedle}`, eski imza = `{featureAngleDeg, false}`.
* Ek: `pmsf::featureKeys(r)` (plan F1 adım 4) — `bl::Params::featureEdges` için hazır sıralı liste.
* F2 notları: (1) eğri haritası olmadan çağrı güvenli (kural eğri okumaz; `nInteriorAngle` `cad` saymaz). (2) Kalkmış üçgenlerin
  `triFace = -1` olması `faceDiffer` üretmez; ama plan gereği karar özgün yüzeyden verilmeli. (3) `nNeedle > 0` iken
  iğne kenarlarının konumu `r.edges[k].needle` ile alınır (kayıttaki `igne_noktalari` için). (4) `nFaceDiffer` `cadFeatures`
  kapalıyken de doldurulur (bilgi amaçlı, karar değiştirmez); günlüğe yazılıp yazılmaması F2'nin kuralına (`cad + igne > 0`) bağlı.

## Açık noktalar / riskler

* Eşiğin kalite etkisi yalnız mevcut `g5_g` (0.25) koşusuna dayanıyor; 0.30'daki ek aile (31-79 / 100-148) korumasız kalınca
  sorun çıkarıp çıkarmadığı ölçülmedi (gerekirse test ajanı T3 / T4'te kontrol eder).
* `surfaceOnly` yüzeyi ile boru hattı yüzeyi arasında küçük fark (gen5: 8 aday kenar): tarama sayıları kesin değil, eğilim.
* F3 (`cad_dikis`) ve F4 hazır notları (`/home/claude/feat/notlar/F3_HAZIR.md`, `F4_HAZIR.md`) bu paket kapanırken yoktu; kabul
  vakası üzerinde `nNeedle ≥ 1` (sivri uç) denetimi F2 + F3 birleşince yapılmalı. Mini deney vakasında (`dikis/`) iğne 0.
* Swirler bayt eşitliği (`cadFeatures` kapalı eşdeğeri) bu pakette koşulmadı; kod yolu REG-A + alan alan birim denetimiyle
  kanıtlı (tüketici çağrısı değişmedi, eski imza v33.1 kopyasıyla aynı sonucu veriyor).
* `docs/` güncellemesi (`(void)triFace` dönemi cümleleri) F5'e bırakıldı.
