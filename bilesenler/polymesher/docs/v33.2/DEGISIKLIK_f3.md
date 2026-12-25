# DEGISIKLIK_f3 — kabul vakası `cad_dikis` (F3)

Dal `feat/f3` (main c651651 tabanlı). Mesher kaynağına dokunulmadı; yalnız `run/accept`, `tools`, `tests`, `docs/kabul_testleri.md`.

## Değişen / eklenen dosyalar
* `tools/kabul_geometrileri.py`: `g_cad_dikis(serit, pim_r)`; 3 vaka (`cad_dikis`, `cad_dikis_bl_yok`, `cad_dikis_dar`);
  vaka adı verilince manifest yalnız o kayıtları değiştirir (tam yeniden üretim mevcut STEP'leri bayt olarak değiştirir ve
  `kutu_silindir` `kopya` yolu bu depoda kırık; bu yüzden seçili üretim eklendi); manifest anahtarları `v332`, `ozellik`,
  `hacim_bagil_tol`.
* `tools/kabul_testi.py`: `--v332` (`--hepsi` v332 vakalarını yalnız bununla ekler), `--feat-ihlal`, yeni denetimler
  `ozellik_ihlali`, `sure`, `asan_diger`, `igne_korumasi` (son ikisi yalnız v33.2 günlüğünde alan varsa), manifestte
  `hacim_bagil_tol`.
* `run/accept/`: `cad_dikis.step`, `cad_dikis_dar.step`; cfg: `cad_dikis{,_first,_ar,_bl_yok,_bl_yok_first}.cfg`,
  `cad_dikis_dar{,_first,_ar}.cfg`; `kabul_listesi.json` (+3 kayıt, diğerleri bayt aynı).
* `tests/test_kabul_cad_dikis.py` (manifest/cfg, üreteç yüz numaraları, koşu: nt1 = nt2, ihlal sınırı).
* `docs/kabul_testleri.md`: tablo satırı, `ozellik_ihlali` denetimi, §7.

## Geometri (18 yüz; yeniden üretimde yüz numaraları aynı — testle doğrulandı)
50×10×10 kanal. Alt duvar: düz | 0° | 0.5 mm şerit (yüz 3) | 0° | düz | 20° | 12° | 8° | 35° | 35° | düz | R = 6 teğet yay
(14) | 25° eğik düz (15). Üst duvar (6): sivri uçlu şerit (7; taban 0.6, boy 12 mm, ~2.9°). Pim Ø6 × 3 mm (17 yan, 18 kapak):
tek yüzün kendi dikişi. Giriş 2, çıkış 16, kalan 16 yüz `walls`. `_dar`: şerit 0.3 mm.

## Ölçümler (geçici `feat_ihlal.py`; 1 / 2 iş parçacığı polyMesh bayt eşit: 8 cfg × {v331, prototip} hepsinde)
| vaka | v33.1 (`pm_v331`) | prototip (`PM_FEAT_CAD=0 PM_FEAT_GUARD=0.25 pm_arch2`) |
|---|---|---|
| cad_dikis, _first, _ar (katmanlı) | 157 = keskin 9 + yumuşak 69 + teğet 79 | 13 = keskin 9 + yumuşak 0 + teğet 4 (sivri uç); iğne koruması 11 kenar |
| cad_dikis_bl_yok, _first | 158 = 9 + 70 + 79 | 158 (prototip katmansız yolu düzeltmez; F2 adım 5) |
| cad_dikis_dar (+ _first, _ar) | 213 = 11 + 71 + 131 | 46 = 11 + 0 + 35 (31'i 0.3 mm şeritte) |
Süre 1–5 s (makine yük altında). Ağ her koşuda `mesh valid, all quality limits met`.

## Sapmalar / dürüst notlar
1. **Plandaki "prototip → 0" bugünkü araçla tutmuyor.** Eski tanım 139 → 0'dı; bugünkü `feat_ihlal.py` ile çekirdek vaka
   (0.3 mm şerit, pim yok) v33.1'de 152, prototipte 33 (31 teğet 0.3 mm şeritte + 2 keskin köşe). 0.3 mm şerit prototipte de
   çözülmüyor (minSize 0.1 / 0.15 denendi, aynı). 0.5 / 0.6 / 0.8 / 1.2 mm şeritte teğet sıfıra iniyor. Bu yüzden ana vaka 0.5 mm,
   0.3 mm istenen şerit ayrı `cad_dikis_dar` vakasında ("bilinen sınır", beklenen teğet ≤ 35). F2'nin kesin sayacı 0.3 mm'de de
   0 çıkarsa fark araç/mesh kaynaklıdır; çıkmazsa F2 sınır vakası bulmuştur.
2. **Kalan 4 teğet = sivri uç** (6-7 çifti, rel. derinlik 0.14); iğne koruması bunun için tasarlandı. Kalan **keskin 9** (v33.1 ile
   prototipte aynı, 90° kenarlar: pim kenarı 3, çıkış ucunda üst/yan kenar 3 + 3): ölçüm tabanı. Pim yarıçapı 2 → 3 mm
   (2'de 10, 1.5'te 25: eğri kenar kiriş artefaktı gibi; F4 `olcum_belirsiz` bunu ele almalı). Manifestte `keskin_taban_en_cok`.
3. Şerit 0.6 mm iken `bl[walls]_izdusum_pozitif` her iki ikilide de 1 / 77352 kalıyor (−1.4 µm); 0.5, 0.7, 0.8 temiz → 0.5 seçildi.
4. Katmansız cfg'de prototip ihlali düşürmez; kabul `--v332` beklentisi yalnız F2 ikilisi içindir.
5. `hacim_cad` analitik tolerans 1e-6 eğri yüzlü (yüklemsiz) vakaya uymadığından manifest `hacim_bagil_tol` 5e-3.
6. `--hepsi` v332 vakalarını atlar (`--v332` ekler); REG-A'ya girmez.

## Koşma
`python3 tools/kabul_testi.py --backend <ikili> [--v332] cad_dikis.cfg` (3–5 s; v33.1: ihlal ≥ 100 BİLGİ satırı; `--v332`: yumuşak+teğet ≤ 4).
`PM_BACKEND=<ikili> [PM_FEAT_EXPECT=v332] python3 -m pytest -q tests/test_kabul_cad_dikis.py`.
Yeniden üretim: `python3 tools/kabul_geometrileri.py --backend <ikili> cad_dikis cad_dikis_bl_yok cad_dikis_dar` (STEP bayt değişir, yüz numaraları aynı).
