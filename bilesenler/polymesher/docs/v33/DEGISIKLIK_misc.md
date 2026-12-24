# DEGISIKLIK_misc (dal opt/misc) - CHECK / TETREFINE / siralama / dokuman, sinif A

Tum degisiklikler sinif A: cikti bayt bayt ayni, is parcacigi sayisindan bagimsiz.

## Degisiklikler
- M1 `orthogonalQuality(const PolyMesh&)` (pm_blhost.hpp ~1438): hucre merkezi / hacim toplamlari artik hucre -> yuz CSR'sinden
  (`cellFacesAscending` + `cellGeomExact`) hucre basina paralel, artan yuz sirasiyla (eski seri yuz-sirali scatter ile ayni
  kayan nokta islem sirasi); hucre min'i de hucre basina (yuz sirasi korunur, cOwn/cCen/cNb dizileri paralel yuz dongusunde
  eskisi gibi); ceyrekler 5 x `nth_element` (tam seri `std::sort` yok), min `min_element`, sayaclar reduction. Yuz geometrisi
  yeniden kullanimi: PLANAR'dan OQ devri PLANAR koduna dokunur -> YAPILMADI (takip: R2, planar_quality.md).
- M2 `GmshTets::fetch` (pm_captranshost.hpp:~28): `preallocateElementsByType` + `getElementsByType(..., task, numTasks)` ile tet
  listesi paralel cekilir (esik 100000 tet / is parcacigi; `PM_GMSH_SERIAL_FETCH=1` eski tek cagri). Yapilmadi: triInfo /
  triInfo0 / edgeCurve / edgeCurve0 duz dizilere cevrilmedi: kutu_300k'da yalniz 58 492 sinir ucgeni, doldurma ~0.03-0.05 s
  ("tet extraction" kendi suresi); `unordered_map` dolasim sirasina bagli dongular (11166, 11197, 11219) ve POLY'nin
  blPrepareJoin imzasi var -> risk > kazanc. `mesh::clear()` baska is parcacigina TASINMADI (Gmsh is parcacigi guvenligi kanitsiz).
- M3 `mergeRunsParallel` (polyMesher.cpp ~600): `parallelSort` ve `sortTotal` birlestirme seviyeleri co-ranking (merge path)
  ile her seviyede butun is parcaciklarina bolunur; son seviye artik tek is parcacigi degil. Disari birlestirme (v ile ayni
  boyutta bir tampon, gecici ek bellek n*sizeof(T), eskiden inplace_merge de tampon ayirirdi). Sonuc std::merge zinciriyle ayni
  (esit elemanlar ozdes). Birim testi: /tmp/mt/t.cpp (300 deneme, nT 2..12, cok kopya) bad=0.
- M4 mimalloc: bkz. DERLEME.txt "Istege bagli" paragrafi; varsayilan degismedi.
- M5 Dokuman: DERLEME.txt ve polyMesher.cpp:~169 `layerBlendSlope` varsayilani (BL-first 0.3; 0.2 yalniz eski tet-first
  `addLayers`, polyMesher.cpp:5466); docs/performans_bellek.md §8 FaceList CSR olarak guncellendi.

## Olcum (makine 2 cekirdek, 4 ajan ile paylasimli, yuk 4-8: SURELER GURULTULU)
- OQ (kutu_300k, 7 cagri toplam, mikro-deney: eski vs yeni ikili): nt=1 ref 3.14/3.55/3.27 s, yeni 3.10/4.25/3.61 s; nt=2 ref
  4.60/4.06/3.38, yeni 2.93/4.45/4.77 -> bu makinede ayirt edilemez (tek cagri ~0.45-0.65 s). Beklenen kazanc 24 cekirdekte
  (CHECK'in seri payinin ~0.5-0.9 s'si kalkar): TAHMIN, olculmedi.
- TETREFINE (kutu_300k, 1.27 M tet): getElements 0.17-0.20 s -> 0.17-0.19 s; kayda deger degil; 13.8 M'de ~2 s seri -> tahmin ~0.2 s.
- mimalloc (LD_PRELOAD, pm_m3, nt=2, kutu_300k): user CPU 42.7/42.3 s -> 38.8/40.5 s, duvar 76.8/82.4 -> 64.6/85.2 s, tepe RSS 793/788 -> 810/858 MB.

## Dogrulama
- perf_karsilastir (kutu_silindir, keskin_kama, kama_aralik, aralik_1x, basamak, boru; nt 1,2) son ikili: "SONUC: fark yok".
  Ara surumde kama_aralik nt=1'de bir kez FARK cikti (aday_denetimi tet=2972 vs 2971): Gmsh tet agi yuk altinda
  kararsiz (pm_base'e karsi pm_base ayni durum 2 tekrarda fark yok, M1 ikilisi ile tekrar fark yok) - benim kodumdan once.
- kutu_300k nt=1,2 (ref, yeni, M1 ikilisi, PM_GMSH_SERIAL_FETCH): polyMesh hash a52f51e1 hepsi ayni. swirler_255k nt=2 ref ve yeni b527ae43.
- Not: tools/olcum betigi `-path '*polyMesh*'` polyMesher_kayit.json'u da icerir (sureler) -> hash icin `*/polyMesh/*` kullanin.
- pytest / C++ birim testleri KOSULMADI (makine yuku); yalniz yukaridaki karsilastirmalar.

## Riskler
- mergeRunsParallel: n*sizeof(T) gecici bellek (dev siralamalarda tepe RSS'ye ek); T varsayilan kurulabilir olmali.
- Gmsh numTasks: veriler Gmsh'in sabit indeks araliklari; kosul bozulursa PM_GMSH_SERIAL_FETCH=1.
- Commit mesajlarinda Co-Authored-By satirlari bos satirla ayrilmadi (gorsel).
