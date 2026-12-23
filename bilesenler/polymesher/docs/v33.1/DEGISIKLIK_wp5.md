# DEGISIKLIK_wp5 — kapak üreten mini kabul vakası + yüzey tarama aracı (WP5, dal fix/gen5-wp5)

Mesher kaynak koduna dokunulmadı; yalnız run/accept, tools, tests, docs.

## Ne eklendi
| dosya | amaç |
|---|---|
| `run/accept/mikro_kose.step` | gen5 `geometry.step` kesiti (x 738–752, y 86–100, z −3–20 mm): 8 yüz (5 düzlem, 3 B-spline), 3 mikro CAD eğrisi, hacim 2865 mm³. 51 KB |
| `run/accept/mikro_kose{,_first,_ar}.cfg` | BL'li (`walls`, transition 0.272, N3), `faceSize walls 5` |
| `run/accept/mikro_kose_bl_yok{,_first}.cfg` | katmansız varyant |
| `run/accept/kabul_listesi.json` | iki yeni test (`"v331": true`, `"kapak": {...}`); eski girdiler bayt eşit |
| `tools/yuzey_kapak_tara.py` | kapak / mikro kenar / iğne / duvara dik tarayıcı (vtk, pmsurf, msh 4.1 ikili+ASCII, klasör); `--json`, `--beklenen-kapak`, `--dik-hata`; yalnız numpy |
| `tools/kabul_kapak_vaka.py` | vakayı bir ikiliyle koşar (yüzey -> kapak sayımı; katmansız; `--bl`), `--bekle v33|v331`, `--is-parcacigi 1,2` |
| `tools/mikro_kose_kes.py` | kesit tarifi (gen5 STEP + kutu -> STEP) |
| `tools/kabul_geometrileri.py` | `hazir` STEP (yeniden yazılmaz), boş yüklem = kalan yüzler, cfg `ek` satırları, iki yeni vaka; `--list` regex'i iki sözcüklü tür (`BSpline surface`) için düzeltildi |
| `tools/kabul_testi.py` | `--hepsi` v33.1 vakalarını atlar, `--v331` ekler; yüklemi olmayan yama CAD denetiminde atlanır |
| `tests/test_yuzey_kapak_tara.py` | 12 test: sentetik ağlar (elle türetilmiş açı/h/u), VTK ve PMYUZEY/MSH okuyucu gidiş-dönüş, CLI çıkış kodları, gen5 pmsurf (4 kapak: 89196, 106865, 187016, 204636), mikro_kose saf Gmsh ve polyMesher yüzey koşusu |
| `docs/kabul_testleri.md` | tablo satırı + §6 |

## Vaka (ölçümler; 2 çekirdek, başka ajanlar yüklü)
* Ham yüzey (v33 `surfaceOnly`, ~0.1 s): **1 kapak** (üçgen 95, yüz 6, 177.30°, h/L 0.0118, u 0.497, tepe (745.0774, 94.859, 3.592)),
  4 mikro kenar, 8 iğne, 1 duvara dik üçgen. faceSize 4.5–6.0 hepsinde aynı (4.5, 4.75, 5, 5.25, 5.5, 5.75, 6 ölçüldü); 3 ve 3.5/4/7: kapak
  3'te var, 3.5 / 4 / 7'de yok (Gmsh 1B bölünmesine bağlı). Saf Gmsh (sabit boyut 5) aynı kapak: aynı yer.
* v33 katmansız tam koşu 0.6 s: `MESH INVALID` (negatif hacim 1, `[TOPOCHECK] cift_yuz=1` — aynı vertex-set (745.078, 94.86, 3.58) 2 yüzlü hücre).
* v33 BL'li (first, tetThreads 1): `MESH INVALID`, 143–171 s (AUTO-SURF 4 geçiş + AUTO-BL yerel onarım ~115 s CPU-yoğun); aynı `cift_yuz`
  kapak yerinde. AUTO-SURF mikro kenarları çökertir ama kapağı bulmaz (v33'te kapak mantığı yok).
* Prototip `/home/claude/wt/arch/pm_arch` (`fix/gen5`): BL'li 20 s `mesh valid, all quality limits met` ("1 cap triangle(s)... 1 split");
  katmansız 1.8 s hâlâ `MESH INVALID` (temizlik yalnız BL açıkken: plan Y4 -> WP2).
* 1 ve 2 iş parçacığı (`PM_THREADS` + `OMP_NUM_THREADS`): yüzey VTK'sı ve katmansız polyMesh bayt eşit.
* MinGW / Windows'ta aynı yüzeyin çıkması denenmedi (Gmsh 4.15.x sabit; kapak Gmsh'in yüzey ağlamasına bağlı): ilk Windows koşusunda
  `kabul_kapak_vaka.py` yüzey satırı bakılmalı.

## Tarayıcı doğrulaması
`yuzey_kapak_tara.py /home/claude/gen5/girdi/surface.pmsurf`: 224908 üçgen; kapak 4 (89196, 106865, 187016, 204636; 178.94° / 178.21°);
24 mikro kenar, 40 iğne; duvara dik 8 (4 kapak + 4 mikro iğne üçgeni); başka > 150° üçgen yok. Aynı sonuç `plan/deney/s/surface.vtk`'de. ~1 s.

## Doğrulama
`python3 -m pytest tests -q --ignore=tests/cpp` (PyQt5'siz ortamda GUI testleri hariç): 294 geçti, 27 atlandı, + yeni 12 geçti.
Generator tam koşusunda eski vakaların cfg'leri ve manifest girdileri bayt eşit (yalnız STEP zaman damgası farkı: eski STEP'ler yeniden yazılmadı).

## Kalan riskler / notlar
* **Sentetik gövde bulunamadı.** Mercek profili (R47, 40 mm, ~50° chine) + BSpline boru + mikro nokta, düzlem / doldurma yüzeyi, açı 60–120°,
  boyut 2–6: yalnız iğne üçgeni, kapak yok. gen5'te kapak, ilk Delaunay üçgenlemeden sonra mikro kenarın iki yanındaki üçgenlerin yeniden
  ağlanmasında (çevrel merkez + boyut) çıkıyor; gen5'in B-spline yüz parametrizasyonuna (köşe ~92.5°, izotropik) ve 1B bölünme oranına bağlı
  görünüyor. Kesit bu yüzden kullanıldı; kesit gen5 geometrisinden türetilmiştir (proje verisi: depoya girmesi sizin kararınız).
* STEP kesiti Gmsh bellek içi OCC şeklinden farklı ağ verir (kesit STEP olarak yazılıp okunmalı; polyMesher zaten böyle okur).
* BL'li v33 koşusu dakikalar sürer (yalnız başarısızlık yolunda); hızlı kontroller yüzey + katmansız.
* v33.1 sonrası `surfaceOnly` çıktısı temizlenmiş yüzey yazarsa `kabul_kapak_vaka.py` yüzey beklentisi `--yuzey-kapak-yok` ile 0'a çekilmeli.
* Çift kapak (aynı segmentin iki yanı, yüz 68 + 78) ve periyodik vaka bu kesitte yok; ikinci kapak (645.04, 95.40, 7.41) kesite alınmadı.
