# DEGISIKLIK_poly — POLY (tet → dual) ve BLJOIN: hız ve bellek (dal opt/poly, sınıf A)

Taban: 0cea563 (v32.1). Bütün değişiklikler sınıf A: varsayılan çıktı bayt bayt aynı, iş parçacığı sayısından bağımsız.
Commit'ler (sırayla): P4 → P3 → P1+P2 → P6+P7 → P8 → P3b.

## 1. Ne değişti, nerede

| Adım | Ne | Nerede (polyMesher.cpp / pm_blhost.hpp) |
|---|---|---|
| P4 | Halka döngüsünde hash araması ve yüz başına bellek ayırma yok. `bedges` (`unordered_map<uint64_t,BEdge>`) yerine küçük düğüme göre satır CSR'ı `BEdgeTab` (satır taraması; iç düğümlerde boş satır). `btriId` (`unordered_map<Tri,int>`) kaldırıldı: (a,b,x) sınır üçgeni ⇔ x, (a,b) kenarının iki üçgeninin üçüncü düğümü (`BEdge::opp`). `cutPt.find` yalnız a, b ya da halka düğümü bölünmüş düğümse (`splitV`). `trans`/`poly`/`p2` iş parçacığı tamponları. | `BEdgeTab` :2521; halka/yelpaze döngüleri |
| P3 | `collapseTinyBadFaces` paralel + erken çıkış: kötü iç yüz yoksa hemen 0. Hücre alanları yalnız kötü yüzlerin hücreleri için (her hücrede artan yüz sırası = seri toplam). Union-find SERİ ve yüz sırasıyla kaldı, yalnız kötü yüzler üzerinde (kökler bu sıraya bağlı; paralel bağlı bileşen başka kök seçer → bayt farkı). Noktalar, yeni numaralar (blok sayımı + önek), yeni yüzler (boyut → önek → yuva) paralel; girdi zaten assemble sırasında olduğundan `assemble` yok. P3b: birleşen noktası olmayan ve noktaları farklı yüzler yalnız yeniden numaralanır (tekrar birleştirme / despike adımlarının sonucu), `newId` köke düzleştirildi. `despikeLoopBuf`: `pmd::despikeLoop`'un tamponlu kopyası (pm_dual.hpp'ye dokunulmadı). | :5150, :5186 |
| P1+P2 | `buildDual` iç yüzleri doğrudan son (sahip, komşu) sırasında kurar: sayım geçişi (bölünme noktası olmayan "düz" kenarda boyut halka kurulmadan bilinir: n, sınırda n+2(+1); "karmaşık" kenarlar burada bir kez kurulur ve saklanır), parça önek toplamları, doldurma geçişi (her parça kendi yuvalarına). Bölünmüş hücreli yüzler (bölme yüzleri + karmaşık kenarların yüzleri) küçük S listesinde benzersiz anahtarla sıralanır ve alt hücrelerinin satırından sonra yerleşir (assemble'ın (lo, hi, liste) sırası). Sınır yelpazeleri yama başına kararlı sayımla. `appendRawFaces`, `assemble` çift listesi/sıralaması/kopyası ve `DualOut::faces` kalktı. POLY sürücüsü: `base = dualMeshOf(d, patches)` (noktalar ve yüzler taşınır); `redualPoints` `base.pts`'i ve bölme yüzlerini yerinde günceller; yön dönerse izleyici bırakılır (eski "same" karşılaştırmasının sonucu). Hata sırası korunur: sayımda hata olursa ondan önceki düz kenarlar seri olarak kurulup denenir. `diagnostics full` (dualVerify / dualRingReport) için `rawMap` (ham konum → son yüz, ters çevrilmişse -1-f) ile ham liste `rawDualFaces` geri kurulur. | :3181–3560, `redualPoints` :3561, `dualMeshOf` :3596, `rawDualFaces` :3613, sürücü :11470 |
| P6 | `tetCell` (tetlerin tam kopyası, 16 B/tet) yerine yalnız bölünmüş tetlerin değişen köşeleri (`cellOver`, sıralı; arama yalnız bölünmüş düğümde). | :2863 |
| P7 | Tet başına dual nokta dalı (1 B, `DualOut::branch`) `buildDual`/`redualPoints`'te saklanır; `[DUAL]` sayımı bütün tetlerde `tetDualPoint`'i yeniden hesaplamaz. Nokta dizisi tam boyutlu: `reserve(2·nT)` + `shrink_to_fit` kopyası yerine tet noktaları, sonra ek noktalar (`X`) bir kez eklenir; bölme noktaları için kabul edilen kesimlerin fan üçgeni sayısı kadar yer. | :2212, :2405, :11569 |
| P8 | BLJOIN: çekirdek iç yüzleri 2x rezervli ham listeye kopyalanıp `assemble` ile yeniden sıralanmaz. Yeni iç yüzlerin hepsinin büyük hücresi katman hücresi (≥ nCore): yalnız onlar `(anahtar, ham indeks)` ile `parallelSort`; yeni yüz (lo, hi), sahibi ≤ lo olan çekirdek yüzlerinden sonra (ikili arama); çekirdek yüzünün kayması = lo < sahip olan yeni yüz sayısı (blok yürüyüşü). Sınır yüzleri parça/yama sayımıyla kararlı. Boyutlar → blok önek → her yüz bir kez kopya. `base.pts` taşınır (blJoin artık `PolyMesh&` alır; çağıran zaten hemen bırakıyordu). Yığın başına `std::map<int,int>` yerine sıralı tampon (aynı "ilk nEnt kez sayılan en küçük düğüm"). `wallFaceKey` anlamı (ham liste indeksi) aynı. | pm_blhost.hpp :933, :1145, :1201 |
| Doküman | docs/paralel_asamalar.md: `collapseTinyBadFaces` satırı koda uyduruldu (v32.1'de tamamen seriydi; doküman paralel diyordu), buildDual / assemble / "copy faces" / BLJOIN satırları. docs/performans_bellek.md §3 madde 6. | |

P5 (4t+f komşuluğuyla halka yürüyüşü) yapılmadı (süre). P9–P12 kapsam dışı.

## 2. Ölçümler

Makine: 2 çekirdek, 7 GB, aynı anda 3 başka ajan (yük ortalaması ölçümler sırasında 1.4–6.6). Her ölçüm ref (pm_base)
ve yeni art arda, 2 tekrar. `PM_PROF=1 PM_MEM=1`. Süreler gürültülü: ilk tur yük ≈ 6 iken alındı, aşağıdaki tablo
ikinci turdur (son ikili, yük ≈ 1.5–3). Bütün koşularda çıktı dosyalarının özeti ref = yeni.

Aşama süreleri [s] (iki tekrar):

| Vaka | nt | POLY ref | POLY yeni | BLJOIN ref | BLJOIN yeni |
|---|---|---|---|---|---|
| kutu_300k (1,27 M tet) | 1 | 6.23 / 5.55 | 6.59 / 4.30 | 0.44 / 0.37 | 0.43 / 0.25 |
| kutu_300k | 2 | 5.87 / 5.65 | 4.76 / 4.59 | 0.49 / 0.44 | 0.31 / 0.30 |
| swirler_255k (0,83 M tet) | 1 | 5.97 / 6.34 | 4.87 / 4.99 | 0.32 / 0.41 | 0.22 / 0.22 |
| swirler_255k | 2 | 6.92 / 7.79 | 5.79 / 5.89 | 0.40 / 0.46 | 0.31 / 0.35 |

Alt zamanlayıcılar (aynı koşular):
- `buildDual`: kutu 1 is. 3.17/2.76 → 2.79/1.93 s; 2 is. 2.84/2.73 → 1.98/1.93; swirler 1 is. 2.12/2.14 → 1.23/1.44;
  2 is. 2.11/2.35 → 1.36/1.43. İçinde "ic yuzler" (kutu, 1 is.): 1.71 → 0.91 s.
- `assemble` (+ "dual: copy faces for assemble"): kutu 1 is. 0.27+0.11 s, swirler 2 is. 0.42+0.18 s → yeni ikilide
  koşu boyunca hiç çağrılmıyor (0).
- `collapseTinyBadFaces` (swirler'da 5 yüz çöker): 1 is. 0.35/0.42 → 0.17/0.16 s; 2 is. 0.47/0.45 → 0.27/0.26 s.
  kutu'da kötü iç yüz yok: 0.01–0.02 → 0.00 (erken çıkış).
- "BL join: polygonal prism layers": swirler 1 is. 0.31/0.38 → 0.20/0.21 s; kutu 2 is. 0.47/0.41 → 0.29/0.28 s.

Tepe bellek (VmHWM, POLY sonu = POLY'nin tepe noktası; koşunun tepesi PLANAR/POLYQUALITY'de):

| Vaka | nt | POLY tepe ref [MB] | yeni [MB] | fark | tet başına |
|---|---|---|---|---|---|
| kutu_300k | 1 | 628.7 / 632.0 | 526.6 / 532.8 | −100 MB | ≈ 79 B/tet |
| kutu_300k | 2 | 664.7 / 665.4 | 551.4 / 551.8 | −114 MB | ≈ 89 B/tet |
| swirler_255k | 1 | 500.8 / 483.9 | 407.6 / 403.3 | −87 MB | ≈ 105 B/tet |
| swirler_255k | 2 | 498.1 / 499.5 | 432.1 / 419.7 | −73 MB | ≈ 87 B/tet |

POLY'nin bellek tepesi tet başına ≈ 80–105 B düşer (beklenen: `DualOut::faces` ≈ 42 B/tet + `d.pts` kopyası 24 B/tet
+ assemble çift listesi/birleştirme tamponu + `tetCell` 16 B/tet). Koşunun genel tepesi (PLANAR) bu dalda
değişmez: kutu 1 is. 753–765 → 745–761, 2 is. 778–800 → 777–794, swirler 1 is. 636–642 → 647–654, 2 is. 659–666 → 698–705 MB. Swirler'daki
artış canlı veri değil: POLYQUALITY'deki RSS glibc'nin dinamik mmap eşiğiyle oynuyor; `MALLOC_MMAP_THRESHOLD_=131072`
ile sabitlenince swirler 2 is.: POLY tepe 485.6 → 401.1, koşu tepesi 625.9 → 613.9 MB (yeni daha düşük).

24 çekirdek tahmini (ölçülmedi): kaldırılan kısımların çoğu seri ya da bellek bant genişliğine bağlıydı —
`assemble`'ın son birleştirme düzeyi tek iş parçacığı (parallelSort'un `inplace_merge` ağacı), `collapseTinyBadFaces`'in
tamamı seri (sahip vakasında 81.7 s), BLJOIN'de çekirdek kopyası + tam sıralama. Bunlar artık ya yok ya da yüz başına
paraleldir; seri kalan: union-find (yalnız kötü yüzler), S listesinin sıralanması (bölünmüş hücreli yüzler, < %1),
sınır yelpazelerinin yuva ataması (sınır yüzleri). Sahibin 13.8 M ölçümüne göre (assemble 61 s / 4 çağrı, collapse
81.7 s) POLY'de birkaç on saniyelik kazanç beklenir [TAHMİN].

## 3. Doğrulama

- `tools/perf_karsilastir.py` (ref /home/claude/pm_base), nt 1,2: kutu_silindir, keskin_kama, kama_aralik, aralik_1x,
  basamak, boru, ince_plaka, l_kanal_bl_yok (+ l_kanal, kutu_tum_duvar) → "fark yok". Bölünme yolu: basamak (8),
  l_kanal (8), ince_plaka (18), l_kanal_bl_yok (8 bölünme + onarımlar). Onarım döngüsü: keskin_kama, kama_aralik,
  aralik_1x, ince_plaka. Katmansız yol: l_kanal_bl_yok.
- `--ayar "diagnostics full"` (dualVerify + dualRingReport: ham liste `rawDualFaces` ile geri kurulur), `--ayar
  "maxNonOrtho 50"`, `--ayar "maxSkewness 1.5"` (çökertme yolunu tetikler) × basamak, ince_plaka, l_kanal_bl_yok,
  keskin_kama, l_kanal, aralik_1x, boru, nt 1,2 → fark yok. nt=4: basamak, ince_plaka, keskin_kama → fark yok.
- Çökertme için süreç içi karşılaştırma (geçici, commit'lenmedi): v32.1 `collapseTinyBadFaces` ile yenisi aynı girdiyle
  (relArea ×1 ve ×20) çağrılıp PolyMesh (noktalar memcmp, yüzler, owner/neigh, yamalar) ve `newId` karşılaştırıldı:
  keskin_kama (23 ve 66 yüz), aralik_1x (95), basamak (10, iki geçiş), boru (1, 5) — nt 1,2: hepsi aynı.
- kutu_300k ve swirler_255k: 16 koşu × 2 tur, bütün çıktı dosyalarının (polyMesh, .msh, json, csv; kayit.json hariç)
  özeti ref = yeni.
- pytest: 305 geçti, 78 atlandı, 7 hata = ortam (PyQt5 ve gmsh python modülü yok: test_buyuk_mesh_gui,
  test_yuzey_olcum::TestSilindirDaire/TestEgriGecenCokgen). tests/cpp: değişen koda ait test yok (dual_tests
  pm_dual.hpp'yi sınar, ona dokunulmadı).

## 4. Riskler / notlar

- **Ref ikilisinin kendisi kama_aralik'te kararsız** (bu dalla ilgisiz): ≈ 1/15 koşuda CAPTRANS tohum denetimi
  (`hacim_farki=-6.66e-16` yerine `-9.99e-16`, POLY'den önceki aşama) farklı çıkar ve ağ değişir; nt=1'de de görüldü.
  perf_karsilastir bu yüzden ara sıra "FARK" verir (günlük satırı 57). İki ikilinin bu alternatif çıktısı da birbiriyle
  bayt bayt aynı (yalnız kayit.json süreleri farklı). TET/CAPTRANS sahibine bildirilmeli.
- Hata durumları: düz kenarın halkası artık doldurma geçişinde kurulur; ilk hata sırası sayım hatası durumunda seri
  ön-doğrulamayla korunur. `btriId.at`/`bedges.at` hataları aynı türde (`std::out_of_range`) atılır.
- `collapseTinyBadFaces` hızlı yolu "noktaları farklı ve birleşen noktası olmayan yüz" için sonuç eşitliğine dayanır
  (kanıt: birebir yeniden numaralamada tekrar birleştirme/despike hiçbir şey yapmaz; diğer yüzler eski yoldan).
- Düşük olasılıklı: `buildDual`'ın `rawMap`'i yalnız tanı açıkken tutulur (4 B/yüz); `diagnostics full` + halka raporu
  ayrıca dual noktalarının ve ham listenin bir kopyasını POLY sonuna kadar tutar (eski davranış gibi).
- Windows/MinGW: yeni Linux API'si yok; glibc'ye özgü mmap eşiği gözlemi Windows yığınında farklı olacaktır.
- P5 yapılmadı: deney (exp_poly C varyantı) halka kurmayı ≈ 2x daha hızlandırır; şimdi düz kenarlar `buildRingL`'yi
  yalnız bir kez çağırdığından (sayımda halka yok) kalan iş tek doldurma geçişidir — sonraki adım için uygun.
