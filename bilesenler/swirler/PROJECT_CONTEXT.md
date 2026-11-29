# Radial-Radial Swirler CAD — kalıcı proje bağlamı

## Referans ve amaç

- Kaynak: https://github.com/hturkeri/swirlerDesignWorkbench, dal: `radial-swirler-cad`.
- İncelenen başlangıç commit'i: `eb5c10e955928b79fe590fa9d10566fa5b434630`; bağlam tarihi: 2026-11-07.
- Aktif proje: `C:\Users\hasret\Downloads\CADDesign\radial-swirler-cad`. Üst klasörde ayrıca eski bir uygulama kopyası vardır; değişiklikler klonlanan projede yapılmalıdır.
- 2026-11-29: araç MTAG Workbench'e "Swirler Designer" bileşeni olarak gömüldü: `designLoop\components\cad` → Workbench `bilesenler\swirler\` (`.venv`, `__pycache__` hariç). Bağlayıcı sözleşme Workbench `docs/SWIRLER_ENTEGRASYON.md` (§1–§4 bu araç, §5 Workbench tarafı). Bu klasördeki değişiklikler (isterler, köprü, Workbench kipi) kaynağa da taşınmalıdır; bileşen eşitleme kaynağı esas alır.
- Amaç: gaz türbini yanma odası swirl cup / radial-radial swirler için literatür temelli ön boyutlandırma, parametrik katı CAD, teknik resim ve CFD geometrisi hazırlama.
- Masaüstü mühendislik aracı; Python, PyQt5, VTK, NumPy, Matplotlib ve cadquery-ocp/OpenCASCADE kullanır. Giriş noktası `app.py`.

## Mühendislik yöntemi ve değişmezler

- Uzunluk mm, açı derece; +X akış yönü, x=0 primer kanat ön yüzü. r=sqrt(y²+z²). Dönüş +1 aşağı akımdan bakışta CCW, -1 CW. Kanat çıkış açısı radyale göredir.
- `swirler/params.py`: ParamSpec, SPECS, GROUPS, varsayılanlar, sınırlar, birimler, ipuçları, JSON. Parametre paneli buradan otomatik üretilir; yeni parametreler aynı kaynağa eklenir.
- `swirler/design.py`: OCC'den bağımsız hesaplar, istasyonlar, ortak meridyen profilleri ve kontroller. 2B çizim ve 3B model aynı profil tanımını kullanır.
- Zarf dış meridyen profilin eksen etrafında döndürülmesiyle oluşur. İç akış venturi/sekonder kanal/kap/flare ve kanat halkalarının boşluklarından oluşur. Donanım = zarf − iç akış. Donanım ve iç akış tamamlayıcıdır; V_donanım + V_akış = V_zarf kontrolü korunur.
- CFD alanı plenum, iç akış ve yanma odasının birleşimi; donanım/nozul gibi engeller çıkarılır. Donanım, nozul, liner, iç akış ve CFD alanı ayrı gövdelerdir.
- Kanat türleri: düz, kavisli, dikdörtgen kanal, dairesel delik. Venturi çan ağzı/konik giriş, boğaz, diverjan ve dudak; kap/flare ve ayrı köşe yuvarlatmaları parametriktir.
- Ön boyutlandırma: düz/kavisli A=N*b*(2πRi/N*cosα−t); slot A=N*b*w; delik A=N*πd²/4. Debi m_dot=Cd*A*sqrt(2ρΔP). Lefebvre kayıp bağıntısıyla karşılaştırma sunulur.
- Geometrik swirl S=Ae*Ri*sinα/(A_boğaz*Re); kütle ağırlıklı mutlak toplam ve işaretli net açısal momentum ayrı değerlendirilir. Hesaplar sıkıştırılamaz yaklaşım ve ideal hız profili varsayımlarına dayanır.
- Literatür ön ayarları yaklaşık yeniden kurgulanmış başlangıç geometrileridir. Kaynaklar `literature.py`, hazır tasarımlar `presets.py` içinde tutulur.
- Geometrik hatalar, uyarılar ve bilgi mesajları ayrıdır. Geometrik hata varken yeni 3B model oluşturulmaz. Geçerli katı, hacim, katı sayısı ve oluşturma süresi raporlanır.
- İsterler (`G_REQ = "İsterler"`, `req_*`): tasarım girdisi değil, tasarımın sağlaması gereken sınırlardır. Geometrik zarf: en büyük dış çap D_max, en büyük eksenel uzunluk L_tot, en küçük venturi boğaz çapı D_t, en küçük cidar (plakalar, venturi duvarı, kap, flare, kap–flare yuvarlatma eti, kanat t veya iç yarıçapta kanallar arası et p·cos α − w/d, jetliyse liner; venturi dudağı hariç), en küçük geçit genişliği. Çalışma zarfı: tasarım debisi ± tolerans (g/s, `m_t` ile aynı birim), tasarım debisi için gereken ΔP/P3 = ΔP/P3·(ṁ_tasarım/ṁ)² ≤ sınır (%; `op_dp` ile aynı birim), kütle ağırlıklı geometrik S_top aralığı, primer hava payı aralığı. Her isterin `…_on` etkinlik anahtarı vardır (`REQ_FLAGS`). `design.evaluate_requirements` her `compute()` sonunda `DesignReport.requirements` (Requirement: değer, sınır, tür max/min/range, pay, ok) üretir; ölçümler `wall_min`, `gap_min`, `dp_req`, paylar `<ister>_margin`, özet `req_all_ok`/`req_n_viol` `rep.values` içindedir. İhlal **uyarıdır** (geometrik hata değil, CAD üretimini engellemez). Varsayılanlar varsayılan tasarımı sağlar; ön ayarlar gerektiğinde kendi ister değerlerini taşır (ODTÜ ṁ = 12.9 g/s, Wang 880 g/s ve t_min 0.2 mm, DLR S_min 0.5). `req_` anahtarı içermeyen eski JSON'lar açılırken tüm isterler devre dışı gelir.
- Uygulama hacim ağı üretmez; harici ağ üreticisine CAD veya yamalara ayrılmış yüzey verir.

## GUI stili ve düzeni

- Türkçe, yoğun ama işlev odaklı yerel masaüstü arayüz. Qt Fusion stili, yüksek DPI desteği; özel web arayüzü veya kapsamlı özel tema yoktur.
- Başlangıç pencere boyutu 1600×960. Yatay, yeniden boyutlandırılabilir üç panel: sol parametreler (~390), orta görünümler (~760), sağ sonuçlar (~470). Sol minimum 360, sağ minimum 430 piksel.
- Sol üst: literatür ön ayarı, Uygula, açıklama; altında on QToolBox grubu ve kaydırılabilir formlar. Altında kalın 3B modeli oluştur (F5) düğmesi ve varsayılan açık otomatik güncelleme.
- Gruplar: primer, sekonder, venturi, gövde/flare, köşe yuvarlatmaları, yakıt nozulu, çalışma koşulları, CFD alanı/çıktı, yanma odası jetleri, İsterler (son grup; ister kapalıyken sınır alanları devre dışı).
- Girişler veri tipine göre checkbox, combobox, integer/decimal spinbox; birimler alan üzerinde, aralık ve literatür açıklamaları tooltip içinde. Seçime bağlı ilgisiz alanlar devre dışıdır.
- Orta sekmelerin sırası: 3B model, Teknik resim, Meridyen kesit, Kanat kaskadı, Yanma odası, Literatür.
- Sağ: Büyüklük/Değer/Birim sütunlu gruplu ağaç; altında İsterler tablosu (İster/Değer/Sınır/Pay/✓✗; başlıkta "n / m sağlanıyor"; ✓ yeşil #1e7b34, ihlal ✗ ve negatif pay uyarı turuncusu #b06000, devre dışı gri "–"); en altta Kontroller (ister ihlalleri "İster sağlanmıyor — …" uyarısı olarak da listelenir). Hata kırmızı #b3261e, uyarı turuncu #b06000, bilgi mavi #2b5fa8, başarı yeşil. Grup açılma durumları korunur.
- Sabit görünüm araç çubuğu, gövde görünürlükleri, yarım kesit, kenarlar ve standart kamera görünümleri; alt durum çubuğunda ilerleme ve model bilgisi.
- VTK trackball kamera ve eksen işaretçisi. Arka plan gradyanı RGB (0.80,0.84,0.90) → (0.97,0.97,0.98).
- Donanım gri metal (0.72,0.74,0.78), nozul bronz (0.85,0.52,0.18), liner sıcak metal (0.78,0.66,0.50); iç akış ve CFD mavi (0.25,0.55,0.95), opaklıkları 0.35/0.18. Başlangıç görünürlüğü donanım ve nozul. Kenar çizgileri açıktır.

## İş akışı ve etkileşim davranışı

1. Ön ayar seç/Uygula, varsayılanlarla başla veya JSON tasarım aç.
2. Gruplu parametreleri düzenle; hesap, sonuç ve 2B görünümler 120 ms zamanlayıcıyla güncellenir.
3. Otomatik güncelleme açıksa 700 ms bekleme sonrası CAD üretimi tetiklenir; kullanıcı F5 ile de başlatabilir. İlk model açılıştan 200 ms sonra istenir.
4. CAD ve görüntü üçgenleme BuildWorker/QThread içinde çalışır; arayüz ilerleme sinyalleriyle güncellenir. Çalışma sürerken en son bekleyen iş tutulur.
5. Parametre değişimi modeli kirli işaretler; eski modelin bilgileri güncelmiş gibi sunulmaz. Yarım kesit mümkünse mevcut modelden yeniden üçgenlenir. Kamera ilk yüklemede ayarlanır; sonraki güncellemelerde kullanıcı görünümü korunur.
6. Sonuçlar ve kontroller incelenir; 3B/2B/teknik resim üzerinden tasarım değerlendirilir ve yinelenir.
7. Parametre JSON, metin raporu, ekran görüntüsü, 2B çizimler veya seçili gövdelerin CAD dosyaları dışa aktarılır. Dışa aktarım öncesi güncel model sağlanır.

## Çıktılar ve modül haritası

- `geometry.py`: OCC katı üretim, boolean, kesit, üçgenleme, yüzey sınıflandırma. `occ_compat.py`: OCP sürüm uyumluluğu.
- `export.py`: isimli STEP AP214, IGES, STL, BREP; OpenFOAM yüzey paketi ve README/locationInMesh bilgileri. `write_step(..., face_names=)` yüzleri XCAF alt şekil adıyla yazar (`write.stepcaf.subshapes.name = 1` → `ADVANCED_FACE('<yama>', …)`); CFD STEP'leri (köprü `swirler_cfd.step`, OpenFOAM paketi `swirler_fluid.step`) yüz adı olarak `classify_patches` yama adlarını taşır.
- OpenFOAM yamaları: inlet/outlet/wall_swirler/wall_plenum/wall_chamber/wall_nozzle; yapılandırmaya göre inlet_primary/inlet_secondary.
- `drawing.py` + `gui/drawing_tab.py`: üç sayfalık A3 teknik resim; kesitler, ölçüler, toleranslar, notlar, antet. PDF, sayfa başına DXF R12, SVG/PNG. Mevcut tolerans ve imalat notları ön boyutlandırma önerileridir.
- `jets.py`: yanma odası jet geometrisi, momentum oranı J, penetrasyon Y_max, Holdeman C ve kontroller.
- `gui/main_window.py`: akış ve işçi yönetimi; `param_panel.py`: veri tanımlı giriş; `viewer3d.py`/`vtk_utils.py`: görünüm; `plots2d.py`: ortak tasarımdan çizimler; `results_panel.py`: rapor.
- `tools/build_cli.py`: GUI'siz ön ayar/JSON/parametre değiştirme, CAD/OpenFOAM/çizim çıktıları ve parametre taraması CSV.
- `tools/wb_bridge.py`: MTAG Workbench köprüsü (`describe` / `build` / `init`, şema `swirler-wb/1`; çıkış 0 başarılı, 2 geometrik hata, 1 beklenmeyen/kullanım hatası). `build` → `params.json`, `swirler_cfd.step` (tek katı `fluid_cfd`, yüz adları = OpenFOAM yamaları; yazımdan sonra STEP'teki adlar yama sayılarıyla doğrulanır), `swirler_hardware.step` (isimli donanım/nozul/liner), `results.json` (NaN → null). Yayın listeleri `PUBLISH_INPUTS` / `PUBLISH_OUTPUTS` (tüm ister sınırları, ölçümleri ve payları dahil).
- Workbench düzenleme kipi: `app.py --wb-save PATH [--wb-cell AD]` veya `SWIRLER_WB_SAVE` (/`SWIRLER_WB_CELL`). Başlık "— Workbench: <hücre>[*]", araç çubuğunda yeşil "Workbench'e Kaydet" (Ctrl+S; bu kipte "Parametre kaydet" kısayolsuzdur), atomik JSON + `<ad>.wb_stamp.json` (`saved_at`, `sha` = dosya SHA-256), kapanışta kaydedilmemiş değişiklik sorusu (Kaydet/Kaydetme/Vazgeç). `--params` verilmezse kayıt dosyası varsa o açılır. Normal kip ve designLoop kipi (`DESIGNLOOP_SAVE_TO`) değişmedi.
- Workbench İsterler kilidi (docs/ISTERLER.md §6): `app.py --wb-requirements PATH` veya `SWIRLER_WB_REQUIREMENTS`; JSON `{"source", "values": {req_*…}, "ids": {…}}`. `ParamPanel.lock_requirements`: değerler uygulanır, tüm `req_*` alanları devre dışı, grup başlığı "İsterler · Workbench'ten — <source>", ipuçlarında ister kimliği; `set_params` (ön ayar, JSON açma) kilitliyken `req_*` değerlerini kilit değerleriyle ezer. `values`'ta olmayan `_on` anahtarı: sınırların hepsi varsa etkin, yoksa devre dışı. Sonuçlar İsterler tablosuna başa "Kimlik" sütunu eklenir (`ResultsPanel.set_requirement_ids`); canlı kontrol aynen sürer. Okunamayan dosya: stderr + durum çubuğu iletisi, araç kilitsiz açılır. "Workbench'e Kaydet" kilitliyken meta'ya `requirements_locked: true` (+ `requirements_source`) yazar (hem `meta` hem `meta.workbench` altında); JSON'daki `req_*` değerleri kilit değerleridir, Workbench yok sayar.
- `wb_bridge.py describe` → `requirements` listesi (ister başına `key`, `value_key`, `label`, `unit`, `kind` max|min|range, `limit_keys`, `limit_units`, `enable_key`, `margin_key`, `ok_key`, `format` single|bounds|tolerance; debi = `tolerance`: `req_mdot` nominal + `req_mdot_tol` yüzde). Yeni 1/0 çıktıları `<ister>_ok` (describe'da yayınlanmayan çıktı); `tests/test_wb_requirements.py` bu kipi sınar.
- `tests/test_core.py`: geometri geçerliliği, tamamlayıcı hacimler, Pappus, STEP gidiş-dönüş vb.; `tests/test_drawing.py`: çizim ve çıktı kontrolleri; `tests/test_requirements.py`: isterler, ölçümler, ihlal = uyarı, eski JSON; `tests/test_wb_bridge.py`: describe şeması, build çıktıları, STEP yüz adları, `--no-cad`, çıkış kodları; `tests/test_wb_gui.py`: Workbench kipi (ayrı süreç, `QT_QPA_PLATFORM=offscreen`). Değişen davranışa uygun kontroller seçilir.

## Yerel çalıştırma bağlamı

- 2026-11-07 tarihinde üst klasördeki mevcut `.venv` ortamında PyQt5, VTK, OCP, NumPy ve Matplotlib importları doğrulandı; klonlanan uygulama bu ortamla başlatıldı.
- Kullanılan yorumlayıcı: `C:\Users\hasret\Downloads\CADDesign\.venv\Scripts\pythonw.exe`; çalışma klasörü klonlanan proje, argüman `app.py`.
- Klonun kendi `.venv` ortamı henüz kurulmadı. `run_windows.bat` normalde yerel ortam kurar ve ardından açar. Mevcut ortam Microsoft Store Python 3.11.9 tabanlıdır; kısıtlı işlem erişiminde çalıştırma başarısız görünürken normal masaüstü erişiminde başarılı oldu.
- 2026-11-29 Linux bulut ortamı (Python 3.13, cadquery-ocp 8.0.1, VTK 9.6, PyQt5 5.15) ile `bilesenler/swirler` altında 40 test geçti (16 çekirdek + 4 çizim + 20 yeni).
- Bu belge kaynak kodu incelemesinden hazırlanmıştır; tüm GUI ekranlarının görsel denetimi veya testlerin çalıştırılması yapıldığı anlamına gelmez. Ayrıntılar için README ve kaynak dosyaları referans alınır.

## Sonraki geliştirmelerde temel tercih

Kullanıcı farklı bir yön istemedikçe mühendislik modeli, birimler/yönler, tek parametre kaynağı, ortak 2B/3B profil, Türkçe Fusion arayüz, üç panelli düzen, gövde renkleri, ön ayar → parametre → hesap/kontrol → CAD → çıktı akışı ve arka planda üretim yaklaşımı korunur. Yeni istek bunlarla çelişirse kapsam kullanıcı isteğine göre belirlenir ve değişen bağlam buraya işlenir.
