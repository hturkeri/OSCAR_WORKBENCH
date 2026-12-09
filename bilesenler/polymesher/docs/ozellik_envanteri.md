# Özellik envanteri: mevcut / kısmi / eksik (şartname bölüm 0 istemi)

Hedef proje: `agentS0` (polyMesher: `polyMesher.cpp` ~6000 satır C++17, `polymesher_gui.py` ~3240 satır PyQt5+VTK). Şartname FoamMesher deposuna bakarak yazılmıştır; aşağıdaki "FoamMesher karşılık tablosu" referans mimarinin bu projedeki karşılığını verir.

Okuma kılavuzu
- Durum: **MEVCUT** (kodda var, okunarak doğrulandı), **KISMİ**, **EKSİK**, **UYGULANAMAZ** (neden belirtilir; motor yok ya da ortam).
- Kanıt: `GUI` = `polymesher_gui.py`, `BE` = `polyMesher.cpp`; ardından fonksiyon/sınıf/cfg anahtarı. Satır numaraları HEAD 712baad.
- Dilim: şartname bölüm 7'ye göre 1-4. Efor: S (<=1 gün), M (2-5 gün), L (>5 gün); GUI/motor işi ayrı yazılmışsa ilki baskın olandır.
- Araç notu (bir kez): `graphify.exe` Windows aracıdır, bu Linux ortamında yok ve projede `graphify-out/`, `AGENTS.md`, `CLAUDE.md` yok; kod doğrudan okunarak ve `grep` ile gezildi.
- Diğer ajanlar Dilim 1 (GUI kabuğu: tema, yerleşim, viewer tercihleri, etkin/pasif kuralları), Dilim 2'nin metrik çekirdeği (`pmgui/quality.py`) ve mesh revision deposu (`pmgui/revisions.py`) üzerinde çalışıyor; bu dosyalar `agentS0`'da henüz yok. İlgili satırlarda "başka ajan" notu var; durum sütunu bu deponun şu anki halini yansıtır.

## FoamMesher karşılık tablosu (şartname 0, "İncelenen FoamMesher eşlemesi")

| FoamMesher öğesi (referans mimari) | polyMesher karşılığı | Not |
|---|---|---|
| `gui/main_window.py` MainWindow, STAGE_ORDER, run_stage | `GUI MainWindow`, `TASKS`/`T_*`, `run_backend` | Workflow/Outline/konsol: dock + splitter |
| `gui/tasks.py` ImportPage...ExportPage | `_panel_import`, `_panel_zones`, `_panel_periodic`, `_panel_local`, `_panel_surface`, `_panel_layers`, `_panel_volume` | Describe/Regions/Poly/Export sayfaları yok |
| `gui/style.py` QSS | `GUI STYLE` (3206), sabit renkler | QSS override tuzağı yok: tek tanım |
| `gui/ribbon.py` build_ribbon | yok (yalnız `addToolBar("View")`) | |
| `gui/viewer.py` GraphicsView (PyVista) | `GUI Viewer` + `_VTKWidget` (saf VTK) | PyVista kullanılmıyor |
| `core/project.py` | `default_state`, `_save_project`, `load_project` (JSON) | Tek sözlük, şema sürümü yok |
| `core/quality_targets.py` QUALITY | `default_state()["volume"]` `maxNonOrtho=70`, `maxSkew=4`; `BE Config.maxNonOrtho/maxSkewness` | OpenFOAM tanımları (Fluent 0-1 skewness değil) |
| `core/poly_quality.py` PolyQualityMesh, repair_poly_mesh | `BE Quality`, `checkQuality`, `QualityTracker`, `QualityOptimizer`, `optimizeQuality`, `collapseTinyBadFaces` | Yalnız üretim hattı içinde; GUI/Python tarafında karşılığı yok |
| `native/quality_metrics.hpp` | `BE faceGeom`, `checkQuality` | Tek dosya |
| `tests/test_volume_workflow.py`, `tests/test_poly_surface_view.py` | `bench/e2e_t.py`, `bench/test_view.py`, `bench/test_periodic.py`, `bench/t_cell.py`, `tools/checkmesh.sh`, `tools/chkmsh.py` | pytest paketi yok; betikler sabit yol içeriyor (`/home/claude/pm/merged`) |

## Özet sayımlar

Sayımlar belgenin en sonundadır (tablo satırlarından betikle üretildi).

## 0. Proje tanıma ve çalışma kuralları (+ KULLANICI GİRDİLERİ)

| id | Gereksinim | Durum | Kanıt | Dilim | Efor |
|---|---|---|---|---|---|
| 0.1 | Aktif proje kökü ve AGENTS.md/CLAUDE.md belirlenir | UYGULANAMAZ: dosyalar yok; kök = `agentS0` | `ls agentS0` | - | S |
| 0.2 | Kullanıcının mevcut değişiklikleri korunur | MEVCUT (süreç): `git status` yalnız izlenmeyen `bench/ run/ scdoc_cad/ polyMesher` gösteriyor | git | - | S |
| 0.3 | FoamMesher yolları hedef sanılmaz; karşılıklar bulunur | MEVCUT | yukarıdaki karşılık tablosu | - | S |
| 0.4 | Mimari yeniden yazılmaz; Qt/VTK masaüstü uygulaması web sitesine dönüştürülmez | MEVCUT (Qt5+VTK) | `GUI` başlık, `run.bat` | - | S |
| 0.5 | graphify ile gezinme, değişiklik sonunda grafik yenileme | UYGULANAMAZ: Windows exe, `graphify-out/` yok | - | - | S |
| 0.6 | Önce mevcut/eksik/kısmi tablo; aynı özellik için ikinci paralel sistem yaratılmaz | KISMİ: bu belge tabloyu veriyor. Risk: `pmgui/quality.py` (Python) ile `BE checkQuality` (C++) iki ayrı değerlendirici olur; çapraz doğrulama gerekir | `BE checkQuality`, başka ajan `pmgui/quality.py` | 2 | M |
| 0.7 | İstenen özellik uygulanmış gibi sunulmaz | MEVCUT (süreç) | bu belge | - | S |
| 0.8 | Referans klasörü yoksa yokluğu belirtilir | MEVCUT: referans `/home/claude/pm/ref/...` altında bulundu (Windows yolu değil) | `docs/referans_gozlemleri.md` | - | S |
| 0.9 | Fluent 2023 R1 gözlemleri ile 2024 R2 dokümanı karıştırılmaz | MEVCUT (etiketlendi) | `referans_gozlemleri.md` (Issue listesi farkı) | - | S |

## 1. GUI yerleşimi ve tasarım sistemi

| id | Gereksinim | Durum | Kanıt | Dilim | Efor |
|---|---|---|---|---|---|
| 1.1 | Üstte ince koyu mavi menü çubuğu | EKSİK: menü çubuğu Fusion varsayılan açık renk | `GUI STYLE` (QMenuBar kuralı yok), `_build_ui` 1396 | 1 | S |
| 1.2 | Menüler Fluent düzeninde (File, Boundary, Mesh, Display, Report) | KISMİ: yalnız `&File` | `GUI _build_ui` 1396-1404 | 1 | M |
| 1.3 | Altında açık renk yoğun ribbon | EKSİK: tek satır metin araç çubuğu | `GUI addToolBar("View")` 1405 | 1 | L |
| 1.4 | Ribbon gerektiğinde yatay kayabilir | EKSİK | - | 1 | M |
| 1.5 | Solda Workflow ve Outline sekmeleri | KISMİ: Workflow solda dock, Outline sağda ayrı dock, sekme yok | `GUI` dock 1341, 1388 | 1 | M |
| 1.6 | İş akışı ağacı (ağaç yapısı, alt görevler) | KISMİ: düz `QListWidget`, alt görev yok | `GUI task_list` 1322, `TASKS` 30 | 1 | M |
| 1.7 | Ağacın altında seçili görevin ayarları | MEVCUT | `GUI left` splitter + `stack` 1325-1339 | 1 | S |
| 1.8 | Sağda geniş 3D alan | MEVCUT | `GUI setCentralWidget(split)` | 1 | S |
| 1.9 | 3D alanın altında konsol | MEVCUT (komut girişi yok) | `GUI console` 1310 | 1 | S |
| 1.10 | Paneller kullanıcı tarafından boyutlandırılabilir | KISMİ: splitter/dock ayracı çalışır; min genişlik 380/290 sabit | `GUI` `setMinimumWidth` 1344, 1391 | 1 | S |
| 1.11 | Panel boyutları oturumlar arası saklanır | EKSİK: `QSettings`/`saveState` yok, `resize(1500,920)` sabit | `GUI __init__` 1273 | 1 | S |
| 1.12 | Görev altındaki eylem satırı kaydırmadan erişilebilir | EKSİK: düğme `QScrollArea` içinde (1366x768 Volume panelinde ekran dışı) | `GUI` 1330-1334; `onceki_gorunum/08_*_1366x768.png` | 1 | M |
| 1.13 | Oran/yoğunluk/min boyut referansı (ribbon ~134 px, sol ~495 px; sabit koordinat değil) | EKSİK: sol dock sabit ~400 px | `GUI` 1393 | 1 | S |
| 1.14 | 1366x768 ve %125/%150 ölçekte içerik kesilmez | EKSİK: panellerde yatay kaydırma ve kesik metin görüntüsü alındı | `onceki_gorunum/*_1366x768*.png`, `*_olcek125/150.png` | 1 | M |
| 1.15 | Yüksek DPI desteği | EKSİK: `AA_EnableHighDpiScaling` yok; yazı tipi pt cinsinden | `GUI main` 3221 | 1 | S |
| 1.16 | Ölçülen renkler (#334960, #F9F9F9, #EDEEF0, #F4F4F4, viewer #CCD3E3/#FFFFFF, wall #C0C0C0, kenar #000) | EKSİK: dock #2f3b4c, görev #f4f6f9, wall/atanmamış (198,204,212) | `GUI STYLE`, `COL_UNASSIGNED` 44 | 1 | S |
| 1.17 | Merkezi ThemeTokens üzerinden renk yönetimi | EKSİK: `STYLE` dizgesi + modül sabitleri + satır içi hex (1423, 1838, 2174) | `GUI` | 1 | M (başka ajan) |
| 1.18 | Viewer arka planı ölçülen referansa geçiş (şartname: mevcut BG_TOP=#cbd2e2) | UYGULANAMAZ: şartname FoamMesher değerine (BG_TOP=#cbd2e2) bakıyor; bu projede BG_TOP/BG_BOTTOM sabiti yok, viewer gradyanı #6b85a8 (üst) / #dce6f2 (alt); doğrudan yeni değere geçilir (bkz. 1.16) | `GUI Viewer.__init__` 747-749 | 1 | S |
| 1.19 | Düğmeler: kompakt dikdörtgen, ince gri çerçeve, 2-4 px yuvarlak, çoğu beyaz/açık gri | KISMİ: `#primary` mavi dolgu, 3 px; diğerleri Fusion varsayılanı | `GUI STYLE` 3215 | 1 | S |
| 1.20 | Odak/varsayılan eylem koyu gri-mavi dolgu + açık yazı | KISMİ: mavi (#2b6cb0) dolgu; renk farklı | `GUI _action_button` 1453 | 1 | S |
| 1.21 | Hover ve pressed ayrı | KISMİ: yalnız `#primary:hover`; pressed yok | `GUI STYLE` 3216 | 1 | S |
| 1.22 | Büyük sarı blok yok | MEVCUT | `GUI STYLE` | 1 | S |
| 1.23 | Kontrol yüksekliği 24-30 px, DPI ile ölçekli | EKSİK | - | 1 | S |
| 1.24 | Ağaç seçimi mavi-gri şerit | MEVCUT | `GUI STYLE` `#tasks::item:selected` | 1 | S |
| 1.25 | Tamamlanan adım yeşil tik | MEVCUT | `GUI _refresh_tasks` 1831 (✔, #1d7a3a) | 1 | S |
| 1.26 | İşlem bekleyen adım sarı yıldırım | KISMİ: ○ gri | `GUI _refresh_tasks` | 1 | S |
| 1.27 | Running/progress durumu ayrı ikon+metin | EKSİK: görev satırında yok; yalnız genel `QProgressBar` | `GUI` 1426 | 1 | M |
| 1.28 | Dirty/stale durumu ayrı ikon+metin | KISMİ: ⚠ turuncu, metin/ipucu yok | `GUI _mark` 2047 | 1 | S |
| 1.29 | Failed durumu | EKSİK: başarısız iş durumu değiştirmez | `GUI _volume_done` 3058 | 1 | S |
| 1.30 | Blocked durumu | EKSİK | - | 1 | S |
| 1.31 | Durum yalnız renkle anlaşılmaz | KISMİ: glif şekilleri farklı, erişilebilir metin yok | `GUI` | 1 | S |
| 1.32 | Pasif kontrolün nedeni tooltip/metinle açıklanır | EKSİK: yalnız 4 `setEnabled` çağrısı, nedensiz | `GUI` 2031-2033, 2045 | 1 | M |
| 1.33 | Türkçe ürün metni (İngilizce terim parantezde) | EKSİK: tüm arayüz İngilizce | `GUI` | 1 | M |
| 1.34 | Sayısal alanlarda birim ve geçerli aralık açık | KISMİ: `_spin` aralık verir; birim yalnız bazı etiketlerde ([deg]), boyutlar "CAD birimi" | `GUI _spin` 1432 | 1 | M |
| 1.35 | Klavye odak sırası | EKSİK: `setTabOrder` yok | - | 1 | S |
| 1.36 | Erişilebilir adlar | EKSİK | - | 1 | S |
| 1.37 | Kısayollar tanımlı | KISMİ: Ctrl+O, Ctrl+S; viewer Z/F/R/Esc | `GUI` 1397-1399, `Viewer._key` 1257 | 1 | S |
| 1.38 | Logo ve ikonlar özgün ürün varlıklarından | EKSİK: ikon/logo yok; pencere ikonu yok | `GUI` (grep `setWindowIcon`) | 1 | M |
| 1.39 | Ansys logo/ikon/görüntüsü kopyalanmaz | MEVCUT | - | 1 | S |

## 2. İş akışı ve bağımlılıklar

| id | Gereksinim | Durum | Kanıt | Dilim | Efor |
|---|---|---|---|---|---|
| 2.1 | İş akışı türü seçimi (Watertight, Fault-tolerant, Create New) | EKSİK: tek sabit akış; başlık "Watertight Geometry Workflow" | `GUI __init__` 1272 | 4 | M |
| 2.2 | Fault-tolerant meshing | UYGULANAMAZ: motor yok (STEP'te hazır katı gerekir) | `BE main` 4794-4796 | - | - |
| 2.3 | Watertight akış sırası: Import, Local Sizing, Surface, Describe Geometry, Enclose/Create Regions, Update Regions, BL, Volume | KISMİ: Import, Zones, Periodic, Local, Surface, BL, Volume | `GUI TASKS` 30 | 4 | M |
| 2.4 | Describe Geometry / Update Boundaries | KISMİ: "Define Boundary Zones" karşılığı | `GUI _panel_zones`, `assign_selection` 2100 | 4 | M |
| 2.5 | Enclose Fluid Regions (Capping) | UYGULANAMAZ: capping motoru yok | - | - | - |
| 2.6 | Create/Update Regions, çoklu bölge | UYGULANAMAZ: tek akışkan bölgesi; Fluent çıktısı tek `fluid` zonu, OpenFOAM'da cellZone yok | `BE writeFluent` 3894, 3913 | - | - |
| 2.7 | BL alt görevi (smooth-transition_1 gibi) | EKSİK: tek global BL ayarı | `GUI _panel_layers` 1692 | 4 | M |
| 2.8 | Ağaç geometri/cevap/işlem durumuna göre değişir | EKSİK: statik `TASKS` | `GUI` | 4 | M |
| 2.9 | Geometri/birim doğrulama | KISMİ: içe aktarmada katı/yüz/bbox/hacim bildirilir; birim makullük kontrolü yok | `GUI _import_done` 2986, `BE tessellate` 4161 | 4 | S |
| 2.10 | Yerel boyutlandırma | MEVCUT: face, body, BOI (kutu/CAD/gövde) | `GUI _panel_local` 1603, `add_local` 2527; `BE` cfg `faceSize`, `bodySize`, `boi`, `boiBody` | - | - |
| 2.11 | Yüzey ağı üretimi | MEVCUT | `GUI generate_surface` 3019; `BE` cfg `surfaceOnly` | - | - |
| 2.12 | Yüzey tanılama/iyileştirme | EKSİK: yüzey kalitesi hesabı yok | - | 2-3 | L |
| 2.13 | Boundary layers | KISMİ (bkz. 2.28-2.34: global ayar, toplam kalınlık yok) | `BE addLayers` 2838 | - | - |
| 2.14 | Hacim ağı üretimi | MEVCUT | `GUI generate_volume` 3042 | - | - |
| 2.15 | Hacim tanılama/iyileştirme | KISMİ: kalite denetimi/onarım üretim içinde, ayrı araç yok | `BE checkQuality` 1640, `optimizeQuality` 2404 | 2-3 | L |
| 2.16 | Dışa aktarma (ayrı görev) | KISMİ: OpenFOAM + Fluent .msh üretimle birlikte yazılır; yeniden dışa aktarma/ayrı görev yok | `BE writeOpenFoam` 3776, `writeFluent` 3879; `GUI` `chk_fluent` | 4 | M |
| 2.17 | İçe alma: CAD/Mesh seçimi | KISMİ: yalnız CAD (STEP/SCDOC); mesh içe aktarma yok | `GUI _browse_geometry` 2876 | 4 | L |
| 2.18 | İçe alma: tek/çok dosya | KISMİ: yalnız tek dosya | `GUI _panel_import` | 4 | M |
| 2.19 | İçe alma: birim | MEVCUT | `GUI cb_unit`, `UNITS` 41 | - | - |
| 2.20 | İçe alma: dosya seçimi | MEVCUT | `GUI _browse_geometry` | - | - |
| 2.21 | İçe alma: Advanced Options | EKSİK | - | 4 | S |
| 2.22 | Yüzey: min/max size | MEVCUT | `GUI sp_min/sp_max`; cfg `minSize/maxSize` | - | - |
| 2.23 | Yüzey: growth | MEVCUT | `sp_growth`; cfg `growthRate` | - | - |
| 2.24 | Yüzey: curvature | MEVCUT | `sp_curv`; cfg `curvatureAngle` | - | - |
| 2.25 | Yüzey: proximity | EKSİK: yüzey boyutlandırmada yakınlık fonksiyonu yok (yalnız BL boşluk sınırı) | `BE` 3022 (layer gap), `layerGapFactor` | 4 | L |
| 2.26 | Yüzey: yerel boyut kaynakları | MEVCUT | `lst_loc` | - | - |
| 2.27 | Yüzey: face sizing modu/oran | MEVCUT (spec dışı) | `cb_face_sizing`, `sp_face_ratio`; cfg `faceSizing`, `faceSizeRatio` | - | - |
| 2.28 | BL: wall seçimi | MEVCUT | `lst_bl_zones`, `_layer_zones` 2740 | - | - |
| 2.29 | BL: layer sayısı | MEVCUT | `sp_bl_n`; cfg `layers n` | - | - |
| 2.30 | BL: first height | MEVCUT (uniform yöntemde) | `sp_bl_first`; cfg `firstHeight` | - | - |
| 2.31 | BL: total thickness girişi | EKSİK | - | 4 | M |
| 2.32 | BL: growth | MEVCUT | `sp_bl_growth` | - | - |
| 2.33 | BL: geçiş stratejisi | KISMİ: smooth-transition/uniform, local/per face; başka strateji yok | `cb_bl_method`, `cb_bl_thick`; cfg `layerThickness` | - | - |
| 2.34 | BL: bölge başına farklı ayar | EKSİK: tek global | `GUI` | 4 | M |
| 2.35 | Hacim: desteklenen fill yöntemleri | KISMİ: yalnız "polyhedra" | `GUI cb_fill` 1733 | - | - |
| 2.36 | Hacim: growth | KISMİ: yüzey paneli growth'u kullanılır, hacim panelinde yok | `GUI` | 4 | S |
| 2.37 | Hacim: max length | MEVCUT (maxCellSize) | `sp_cell_max`; cfg `maxCellSize` | - | - |
| 2.38 | Hacim: gelişmiş kalite ayarları | KISMİ: maxNonOrtho, maxSkew, featureAngle, polish, renumber; `optimizeSweeps/optimizeMargin` cfg'de var GUI'de yok | `BE` header, `readConfig` 496-497 | 3 | S |
| 2.39 | Hacim: sınır tabakası gelişmiş ayarları | KISMİ: `layerBlendSlope`, `layerPinAngle`, `layerGapFactor` yalnız cfg | `BE readConfig` 528-533 | 4 | S |
| 2.40 | Revert and Edit / Edit / Update / Cancel gerçek transaction | EKSİK: yalnız "Update Boundary Layer Settings" düğmesi widget'ları state'e kopyalar | `GUI apply_layers` 2733 | 4 | L |
| 2.41 | Üst adım parametresi değişince yalnız bağımlı sonuçlar stale | KISMİ: `_mark(..., stale_from)` sıraya göre sonrakilerin hepsini kirletir; sizing/volume widget değişimi hiçbir şeyi kirletmez | `GUI _mark` 2047 | 4 | M |
| 2.42 | Kamera değişimi mesh'i kirletmez | MEVCUT | `GUI _redraw` kamera durumuna dokunmaz | - | - |
| 2.43 | Hacim çıktısı eskiyse viewer/export bildirir | EKSİK: yalnız görev listesinde ⚠ | `GUI` | 4 | S |
| 2.44 | Başarısız işte eski geçerli mesh korunur | KISMİ: GUI belleğinde korunur (`_volume_done` 3058 erken döner), ama backend OpenFOAM/Fluent dosyalarını yerinde yazar/üzerine yazar | `BE writeOpenFoam` 3782 (create_directories + doğrudan yazma) | 4 | M |
| 2.45 | Undo/geri yükleme sınırı kullanıcıya görünür | EKSİK: undo yok | - | 3-4 | M |
| 2.46 | İşler GUI iş parçacığını kilitlemez | MEVCUT (backend `QProcess`); GUI tarafı ağır işler (PolyMeshData yükleme, periyodik tespit) senkron | `GUI run_backend` 2772, `detect_periodic_pair` 2291 | - | - |
| 2.47 | İlerleme göstergesi | KISMİ: `[n]` aşama satırlarından 0-7 çubuğu; yüzde/ETA yok | `GUI _proc_output` 2798 | 4 | S |
| 2.48 | Süre | KISMİ: yalnız backend'in konsol satırları (`... 3.2s`, "time" tablosu) | `BE ScopedTimer`, `printTimers` | 4 | S |
| 2.49 | İptal | EKSİK: düğme yok, `QProcess.kill` çağrısı yok, `closeEvent` yok | `GUI` | 4 | M |
| 2.50 | Hata özeti | KISMİ: genel `QMessageBox` + "see the console" | `GUI _error` 2058 | 4 | S |
| 2.51 | İptal geçerli mesh dosyasını yarım yazmaz | EKSİK: geçici dosya + yeniden adlandırma yok | `BE FastOut` kullanımı, `writeOpenFoam` | 4 | M (backend) |
| 2.52 | Başarılı çıktı atomik olarak aktif sürüm | EKSİK | - | 4 | M (başka ajan revisions) |
| 2.53 | Çıktı kaynak parmak izi, parametre, araç sürümü ile ilişkili | KISMİ: `mesh.cfg` (parametreler, her çalıştırmada üzerine yazılır); SCDOC için `geometry_scdoc.json` içinde `source_sha256`/`step_sha256`; mesh parmak izi ve araç sürümü yok | `GUI write_cfg` 2820, `import_geometry` 2906 | 4 | M |
| 2.54 | Fault-tolerant motor yoksa çalışıyormuş gibi sunulmaz | UYGULANAMAZ: motor yok; arayüzde "desteklenmiyor" açıklaması henüz yok (şu an hiç sunulmuyor) | - | 1 | S |
| 2.55 | Aynısı poly-hexcore, enhanced quality, özel remeshing | UYGULANAMAZ: motorda yok; "desteklenmiyor" gösterimi EKSİK | `BE` (grep hexcore: yok) | 1-3 | S |

## 3. 3D viewer ve görsel araçlar

| id | Gereksinim | Durum | Kanıt | Dilim | Efor |
|---|---|---|---|---|---|
| 3.1 | Default theme, Gray Gradient, Top Bottom Gradient | KISMİ: sabit dikey gradyan | `GUI Viewer.__init__` 745-749 | 1 | S |
| 3.2 | Left Right Gradient | EKSİK (VTK 9.7'de `SetGradientMode` var; sürüm bağımlılığı doğrulanmalı) | - | 1 | S |
| 3.3 | Diagonal Gradient | EKSİK (VTK'da yok; doku/özel çizim gerekir) | - | 1 | M |
| 3.4 | Uniform | EKSİK | - | 1 | S |
| 3.5 | İki renk, foreground, wall, edge, surface renkleri kullanıcı tarafından | EKSİK: sabitler (`COL_UNASSIGNED`, `prop.SetEdgeColor`) | `GUI` 44, 764 | 1 | M |
| 3.6 | Tercihler projeden bağımsız saklanır | EKSİK: `QSettings` yok | - | 1 | S |
| 3.7 | Model Color Scheme (Classic) | EKSİK | - | 1 | S |
| 3.8 | Perspektif görünüm | MEVCUT (varsayılan kamera) | `Viewer.ren` | - | - |
| 3.9 | Zemin ızgarası | EKSİK | - | 1 | M |
| 3.10 | Yansıma/gölge, opsiyonel ve performansa duyarlı | EKSİK | - | 1 | M |
| 3.11 | Sağ altta eksen triadı | KISMİ: var, sol altta | `Viewer.__init__` 801-807 (`vtkOrientationMarkerWidget`, viewport 0..0.16 x 0..0.2) | 1 | S |
| 3.12 | Seç/yörünge/kaydır/yakınlaştır/sığdır | KISMİ: fare bağlamaları var (sol sürükle=yörünge, orta/Shift+sol=kaydır, sağ/tekerlek=yakınlaştır, F=sığdır) fakat mod düğmeleri yok | `Viewer._mouse_*`, `_wheel`, `fit` | 1 | M |
| 3.13 | İmleç merkezli yakınlaştırma | MEVCUT | `Viewer.zoom_at` 1040 | - | - |
| 3.14 | Kutu yakınlaştırma | MEVCUT | `Viewer.box_zoom` 1048, `set_box_mode` | - | - |
| 3.15 | ±X/±Y/±Z/izometrik | MEVCUT | `Viewer.view` 942, araç çubuğu | - | - |
| 3.16 | Perspektif/ortografik geçişi | EKSİK (`scale_about` paralel projeksiyonu destekliyor, geçiş yok) | `Viewer.scale_about` 1027 | 1 | S |
| 3.17 | Kamera geçmişi | EKSİK | - | 1 | M |
| 3.18 | Görünürlük: bölge göster/gizle | MEVCUT: outline onay kutusu | `GUI _hidden_zone_names` 1964, `_redraw` | - | - |
| 3.19 | Hide / isolate / show all düğmeleri | EKSİK; yüz düzeyinde gizleme yok | - | 1 | M |
| 3.20 | Yüzey/kenar | KISMİ: yalnız kenar aç/kapa | `chk_edges`, `Viewer.set_edges` | 1 | S |
| 3.21 | Tel-kafes ve global saydamlık | EKSİK (yalnız BOI sabit 0.25) | `BOI_OPACITY` 48 | 1 | S |
| 3.22 | Kalite renklendirme ve legend | EKSİK: hücre/yüz skaleri yok | `Viewer` yalnız doğrudan RGB | 2 | L |
| 3.23 | Zone/object/type renkleri | KISMİ: bölge rengi `PALETTE` indeksinden, kullanıcı düzenleyemez, türe göre renk yok | `GUI _zone_color_by_name` 3074 | 1 | S |
| 3.24 | Kesit: eksen hizalı düzlem, kaydırıcı, flip | MEVCUT (tek düzlem) | `GUI clip_*` 1364-1381 | - | - |
| 3.25 | Çoklu/eğik kesit düzlemi, Show Cut Edges, Draw/Freeze Cell Layer | EKSİK | - | 1-2 | M |
| 3.26 | Entity filtreleri | EKSİK | - | 2 | M |
| 3.27 | Screenshot | EKSİK (grep: `grab`/PNG yok) | - | 1 | S |
| 3.28 | Ribbon Bounds (Selection, Set Ranges, Delta, X/Y/Z Range, Cutplanes) | EKSİK | - | 1 | M |
| 3.29 | Ribbon Clipping Planes (Insert, X/Y/Z, Flip) | KISMİ: Outline'da eşleniği (grup onay kutusu, eksen, kaydırıcı, Flip) | `GUI` 1364-1381 | 1 | S |
| 3.30 | Ribbon Mouse Probe (Select/Box/Polygon, Select Visible Entities) | KISMİ: tek tıkla seçim (Ctrl ekle); kutu/çokgen seçim yok | `Viewer._click` | 2 | M |
| 3.31 | Ribbon Display / Examine / Patch Options / Selection Helper | EKSİK | - | 1 | M |
| 3.32 | Display menüsü (Grid, Plot, Options, Views, Lights, Scene, Mouse Probe, Annotate, Selection Helper, Controls) | EKSİK | - | 1 | M |
| 3.33 | Display Options: line width | KISMİ: sabit 1.0 (VTK karşılığı var) | `Viewer.__init__` 765 | 1 | S |
| 3.34 | Display Options: point symbol, animation option, double buffering, outer face culling, hidden surface removal, display timeout, colormap alignment | EKSİK; çoğu VTK/backend'de karşılıksız olabilir: sahte uygulanmayacak, "desteklenmiyor" notu | - | 1 | S |
| 3.35 | Display Options: lights | EKSİK (VTK ışıkları kullanılabilir) | - | 1 | S |
| 3.36 | Seçimler stable entity ID ile | KISMİ: yüzey/CAD seçimi CAD yüz etiketiyle (`cell_face` = backend VTK "face" dizisi); hacim ağında seçim yok | `Viewer._click` 1238, `GUI _read_vtk` 3016 | 2 | M |
| 3.37 | VTK üçgen ID'si OpenFOAM yüz ID'si sanılmaz | KISMİ: `PolyMeshData.select` yüz indeksi `idx` üretir ama viewer'a verilmez (yalnız bölge); ID eşlemesi yok | `PolyMeshData.select` 234, `GUI _redraw` 3109-3112 | 2 | M |
| 3.38 | Geometri/kaynak yüzey/üretilmiş yüzey/hacim/poly dış yüz ayrı veri ürünleri | MEVCUT: `self.cad`, `self.surf`, `self.mesh` | `GUI` 1284-1286, `_redraw` 3114 | - | - |
| 3.39 | Görsel triangulation hücre bölünmesi diye raporlanmaz | MEVCUT | `GUI lbl_geom`/`lbl_surf` metinleri | - | - |
| 3.40 | Kesit gerçek kesilen hücreleri gösterir | KISMİ: crinkle kesit: kesilen iç yüzler (`keep[owner]!=keep[neigh]`) + tutulan hücrelerin sınır yüzleri çizilir (`COL_CUT`); hücre hacmi/kalite verisi yok | `PolyMeshData.select` 234-251 | 2 | M |
| 3.41 | Kesitte orijinal ID ve kalite verisi korunur | EKSİK: viewer yüz/hücre ID'sini saklamaz | `Viewer.set_polys` 811 | 2 | M |
| 3.42 | Histogramdan aralık seç -> highlight/isolate -> zoom to selection | EKSİK | - | 2 | L |
| 3.43 | Seçim bilgisi: hücre sayısı, ölçüt adı, birim, kapsam, mesh sürümü | EKSİK | - | 2 | M |
| 3.44 | Kamera, bölge görünürlüğü, saydamlık, kesit durumu gereksiz sıfırlanmaz | MEVCUT: kamera yalnız `reset=True` ile; görünür bölge ve kesit korunur; `_new_project` kesit/mod sıfırlamaz | `GUI _redraw` 3086 | - | - |
| 3.45 | Büyük mesh'te azaltma: kalite tam mesh'ten, preview bilgisi açık | KISMİ: azaltma yalnız kamera hareketinde (LOD); kalite hesabı yok; kullanıcıya bildirim yok | `Viewer._fast_begin` 1146, `FAST_MIN_CELLS` 676 | 2 | S |

## 4. Mesh kalite ölçümü ve menüler

| id | Gereksinim | Durum | Kanıt | Dilim | Efor |
|---|---|---|---|---|---|
| 4.1 | Mesh > Quality menüsü: Evaluate Surface Quality | EKSİK | - | 2 | M |
| 4.2 | Evaluate Volume Quality | EKSİK: yalnız üretimde backend raporu | `GUI _volume_done` 3053 | 2 | M |
| 4.3 | Diagnostics Tools penceresi | EKSİK | - | 2 | L |
| 4.4 | Mesh Check ayrı topoloji/geometri kontrolü | KISMİ: backend geçerlilik denetimi (negatif hacim, açıklık, sıralama, yüz piramitleri) üretim sırasında; harici `tools/checkmesh.sh`; GUI'de yok | `BE Quality::valid` 1636, `checkQuality` | 2 | M |
| 4.5 | Scope: object/face zone/cell zone seçimi | EKSİK | - | 2 | M |
| 4.6 | Scope Summary | EKSİK | - | 2 | S |
| 4.7 | Issue: Face Quality | EKSİK (yüz kalitesi yalnız iç hesapta: `badFace`) | `BE Quality.badFace` | 2 | M |
| 4.8 | Issue: Free Faces | EKSİK | - | 2 | M |
| 4.9 | Issue: Multi Faces | EKSİK | - | 2 | M |
| 4.10 | Issue: Self Intersections | EKSİK | - | 3 | L |
| 4.11 | Issue: Self Proximity | EKSİK | - | 3 | L |
| 4.12 | Issue: Point Contacts | EKSİK | - | 3 | M |
| 4.13 | Issue: Invalid Normals | EKSİK (karşılığa yakın: negatif yüz piramidi sayacı `negPyr`) | `BE Quality.negPyr` | 2 | M |
| 4.14 | Issue: Cell Quality | EKSİK (GUI'de); backend sayaçları var | `BE checkQuality` | 2 | M |
| 4.15 | Issue: Isolated Cells | EKSİK | - | 2 | S |
| 4.16 | Issue: Domain Extents | KISMİ: içe aktarmada bbox bildirilir | `GUI _import_done` 2964-2988 | 2 | S |
| 4.17 | Measure seçimi | EKSİK | - | 2 | S |
| 4.18 | Compute | EKSİK | - | 2 | M |
| 4.19 | Average/Minimum/Maximum | KISMİ: backend yalnız nonOrthMax/Avg, skewMax, flatMin, vMin/vMax yazdırır | `BE report` 2567 | 2 | S |
| 4.20 | Auto Set Range, In Range/Set Min/Set Max | EKSİK | - | 2 | M |
| 4.21 | Mark | EKSİK | - | 2 | M |
| 4.22 | Bağlı problem kümeleri: Total, Selected, First/Previous/Next, Count, List | EKSİK | - | 2 | L |
| 4.23 | Ignore / Restore (yalnız inceleme filtresi, kusuru düzeltmiş sayılmaz) | EKSİK | - | 2 | S |
| 4.24 | Graphics Selection: entity adı/ID, Print Details, Center in Window | EKSİK | - | 2 | M |
| 4.25 | Draw ve Histogram düğmeleri | EKSİK | - | 2 | L |
| 4.26 | Cell Quality ölçüsü Orthogonal (Fluent OQ) | EKSİK: yalnız OpenFOAM non-orthogonality açısı | `BE checkQuality` (açı: `acos(dS/(|d||S|))`) | 2 | M |
| 4.27 | Cell Quality ölçüsü Skewness (Fluent: eşkenar/eşaçı) | EKSİK: backend OpenFOAM skewness hesaplar, farklı tanım | `BE checkQuality` (`fT[f]`) | 2 | M |
| 4.28 | Cell Quality ölçüsü Volume | KISMİ: hücre hacmi hesaplanır (`vol[c]`), yalnız vMin/vMax/vTot raporlanır | `BE checkQuality` | 2 | S |
| 4.29 | Cell Quality ölçüsü Size Change | EKSİK | - | 2 | M |
| 4.30 | Cell Quality ölçüsü Aspect Ratio | KISMİ: yalnız global en büyük `aspectMax = sumMagS/6/V^(2/3)` (küpte 1); Fluent/Edge Ratio tanımlarından farklı, hücre başına dışa verilmiyor | `BE checkQuality` | 2 | M |
| 4.31 | Cell Quality ölçüsü ICEMCFD | EKSİK | - | 2 | M |
| 4.32 | Quality Measure: Edge Ratio | EKSİK | - | 2 | M |
| 4.33 | Quality Measure: Squish | EKSİK | - | 2 | M |
| 4.34 | Quality Measure: Warp (yalnız dörtgen yüz) | EKSİK (yakın: yüz düzlemselliği `flat`, `q.warp`, `flatMin`; farklı ölçü) | `BE faceGeom` 856, `Quality.warp` | 2 | M |
| 4.35 | Quality Measure: Dihedral Angle | EKSİK (`featureAngle` başka amaçlı) | `BE Config.featureAngle` | 2 | M |
| 4.36 | Quality Measure: Ortho Skew | EKSİK | - | 2 | S |
| 4.37 | Quality Measure: FLUENT Aspect Ratio | EKSİK | - | 2 | M |
| 4.38 | Quality Measure: Inverse Orthogonal Quality | EKSİK | - | 2 | S |
| 4.39 | Tet skewness yöntemleri (Equilateral Volume Deviation, Normalized Equiangle Deviation) | EKSİK; poly ağda tet yok (yalnız ara tet ağı) | `BE buildDual` | 2 | M |
| 4.40 | Metric registry (metric_id, display_name, family, definition_version, entity_domain, supported_cell_types, units, theoretical_range, good_direction, thresholds, evaluator, provenance) | EKSİK | başka ajan `pmgui/quality.py` | 2 | M |
| 4.41 | Desteklenmeyen ölçüt N/A + gerekçe, sıfırla taklit edilmez | EKSİK | başka ajan | 2 | S |
| 4.42 | Degenerate/NaN/negatif için ayrı invalid sayaç | KISMİ: `negVol`, `negPyr`, `openMax`, `orderErr` ayrı sayılır; NaN sayacı ve ölçüt bazlı invalid yok | `BE Quality` 1625 | 2 | S |
| 4.43 | Fluent skewness ile OpenFOAM skewness ve Fluent OQ ile non-orthogonality ayrı adlandırılır | KISMİ: GUI etiketleri yalnız "Max non-orthogonality [deg]" ve "Max skewness" (OpenFOAM anlamı); Fluent muadili yok | `GUI _panel_volume` 1771-1772 | 2 | S |
| 4.44 | cos(açı) hiçbir hücre türünde "OQ" diye adlandırılmaz | MEVCUT (OQ hiç yok) | - | 2 | S |
| 4.45 | Poly/prism/tet tanımları ve enhanced yöntem bağımsız fixture ile doğrulanır | EKSİK | - | 2 | L |
| 4.46 | Standart OQ yüksek=iyi, skewness düşük=iyi (`good_direction`) | EKSİK | - | 2 | S |
| 4.47 | Enhanced OQ, standart OQ'nun yeniden adı değildir (negatifleri içeren aralık) | EKSİK; belirsiz: kesin formül DOC özetinde yok | DOC (tgd_user_report) | 2 | M |
| 4.48 | Geçersiz değerler 0-1'e kırpılıp saklanmaz | EKSİK (değerler saklanmıyor) | - | 2 | S |
| 4.49 | Aspect Ratio, FLUENT Aspect Ratio, Edge Ratio ayrı doğrulanır | EKSİK | - | 2 | M |
| 4.50 | Başlangıçta mevcut doğru hesaplayıcıları UI'ye bağla | KISMİ: backend rapor metni `lbl_quality`'ye yazılır; yapısal veri yok | `GUI _volume_done` 3053-3055 | 2 | M |
| 4.51 | Rapor: count, invalid count, min/max/mean, percentile, histogram, eşik dışı count | KISMİ: eşik dışı yüz sayıları (`nNonOrtho`, `nSkew`), max/avg; histogram/percentile/mean yok | `BE report` | 2 | M |
| 4.52 | Rapor: zone bazlı özet, worst entity ID'leri | EKSİK | - | 2 | M |
| 4.53 | CSV/JSON rapor, mesh parmak izi ve birimler | EKSİK | - | 4 | M |
| 4.54 | Histogram bin toplamı geçerli örnek sayısıyla tutarlı | EKSİK (histogram yok) | - | 2 | S |
| 4.55 | Canlı doğrulama: `swirler_poly_bl3.msh.h5` (231300 hücre; Orthogonal min 0.2011593, max 0.99999955, mean 0.92297999; histogram 119..166773) | EKSİK: dosya `docs/validation/` altında değil, `/home/claude/pm/ref/fluent_poly_bl3_20261118/` altında mevcut (38 MB; `h5py` kurulu); okuyucu/hesap yok. Değerler hardcode edilmeyecek | `ref/fluent_poly_bl3_20261118/` | 2 | M |
| 4.56 | Fluent .msh/.h5 okuma (karşılaştırma için) | EKSİK: yalnız yazıcı var | `BE writeFluent`; `tools/chkmsh.py` (ASCII .msh denetleyici) | 2 | M |

## 5. Mesh iyileştirme metotları ve etkileşim

| id | Gereksinim | Durum | Kanıt | Dilim | Efor |
|---|---|---|---|---|---|
| 5.1 | Mesh > Tools: Tet Improve | UYGULANAMAZ: poly ağda tet yok (ara tet ağı Gmsh içinde, dışarı verilmiyor) | `BE` | - | - |
| 5.2 | Mesh > Tools: Cell Modify | EKSİK (manuel düğüm taşıma/bölme araçları yok) | - | 3 | L |
| 5.3 | Mesh > Tools: Auto Node Move | KISMİ: motor var (`optimizeQuality`), ayrı araç/arayüz yok | `BE optimizeQuality` 2404 | 3 | L |
| 5.4 | Mesh > Tools: Cavity Remesh | UYGULANAMAZ: yerel poly yeniden ağlama motoru yok | - | - | - |
| 5.5 | Mesh > Tools: Prism | KISMİ: BL üretimde (`addLayers`), mevcut ağa prizma ekleme/ayar aracı yok | `BE addLayers` 2838 | - | - |
| 5.6 | Tet'e özel işlem poly hücrede uygunluk kontrolü olmadan çalışmaz | UYGULANAMAZ (tet işlemi yok); uygunluk denetimi tasarımı EKSİK | - | 3 | S |
| 5.7 | Auto Node Move: Quality Limit | KISMİ: `maxNonOrtho`/`maxSkewness` limitleri var, tek skaler "quality limit" yok | `BE Config` 425 | 3 | S |
| 5.8 | Auto Node Move: Max Iter/Node | KISMİ: `optimizeSweeps` (tarama sayısı, düğüm başı değil) | `BE Config.optimizeSweeps` | 3 | S |
| 5.9 | Auto Node Move: Dihedral Angle | EKSİK | - | 3 | M |
| 5.10 | Auto Node Move: Cell Zones | UYGULANAMAZ: tek hücre bölgesi | - | - | - |
| 5.11 | Auto Node Move: Boundary Zones listesi, Restrict Boundary Nodes Along Surface | KISMİ: tüm sınır düğümleri sabit (`fixed[v]`), yüzey boyunca kayma yok | `BE optimizeQuality` 2427-2430 | 3 | M |
| 5.12 | Auto Node Move: Auto Correction Iterations + Apply | KISMİ: iç tarama döngüsü var, kullanıcıya açık değil | `BE optimizeQuality` 2448 | 3 | M |
| 5.13 | Semi-Auto: Skew/Next Skew/Reset Skew/Propose/Accept/Refuse | EKSİK | - | 3 | L |
| 5.14 | Quality Measure seçimi (Auto Node Move) | EKSİK | - | 3 | S |
| 5.15 | Improve Warp | KISMİ: düzlemselliği 0.5 altı yüzler (`q.warp`) iyileştirilir, hata sayılmaz | `BE Quality.warp`, `optimizeQuality` | 3 | S |
| 5.16 | Repair Negative Volume Cells | KISMİ: negatif piramit/hacim cezası ve katman inceltme/çökertme üretim içinde | `BE optimizeQuality`, `addLayers` onarım turları (5925) | 3 | M |
| 5.17 | Laplace smoothing | EKSİK | - | 3 | M |
| 5.18 | Tet variational smoothing | UYGULANAMAZ (tet yok) | - | - | - |
| 5.19 | Tet skewness-based smoothing | UYGULANAMAZ (tet yok); poly için eşdeğeri: skewness cezalı nokta taşıma (5.12) | `BE QualityOptimizer` 2098 | - | - |
| 5.20 | 2<->3 ve 4<->4 tet swap | UYGULANAMAZ | - | - | - |
| 5.21 | Sliver düzeltme | KISMİ: küçük kötü iç yüzlerin çöküşü | `BE collapseTinyBadFaces` 2499 | 3 | M |
| 5.22 | Edge collapse/split | KISMİ: yüz çöküşü var, bölme yok | `BE collapseTinyBadFaces` | 3 | M |
| 5.23 | Node insertion | UYGULANAMAZ | - | - | - |
| 5.24 | Local cavity remesh | UYGULANAMAZ | - | - | - |
| 5.25 | Improve Surface Mesh (face limit, angle, iterations, collapse limit) | UYGULANAMAZ: yüzey ağı Gmsh'ten çıkar, ayrı iyileştirme motoru yok | `BE` | - | - |
| 5.26 | Improve Volume Mesh (metric, cell limit, min angle, iterations, feature smoothing) | KISMİ: yalnız üretim içinde; `optimizeSweeps` ve limitler cfg'de | `BE` | 3 | L |
| 5.27 | Surface Improve ve Volume Improve görev/menüleri | EKSİK | - | 3 | M |
| 5.28 | Kapsam, ölçüt, eşik yönü, iterasyon/erken durdurma, relaxation, boundary/feature/BL koruma seçenekleri açık gösterilir | EKSİK (UI); motorda erken durdurma (`stall`) iç, relaxation ve BL koruma ayarı yok | `BE optimizeQuality` 2484 | 3 | M |
| 5.29 | Önce kötü bölgeyi işaretle, baseline rapor | EKSİK | - | 3 | M |
| 5.30 | Preview -> Apply -> Compare -> Undo/Restore | EKSİK | - | 3 | L |
| 5.31 | Semi-auto gerçek alternatif düğüm pozisyonu ve komşu hücre kalite farkı | EKSİK | - | 3 | L |
| 5.32 | Sınır düğümleri CAD'e projeksiyon veya kısıtla taşınır | KISMİ: sınır düğümleri hiç taşınmaz; üretimde dual noktaları CAD'e izdüşürülür | `BE buildDual`, `closestPoint` 3994 | 3 | M |
| 5.33 | Keskin kenar/köşe, adlı sınır, zone/region üyeliği korunur | KISMİ: sınır sabit olduğu için örtük korunur; kural/test yok. v33.2: duvar çokgeni CAD yüz sınırını aşmaz (`cadFeatures on|off`, varsayılan on: iki CAD yüzü arasındaki her kenar özelliktir, açı eşiği yok, iğne korumalı; `off` = v33.1); GUI: Yüzey paneli gelişmiş ayarlar | `BE optimizeQuality` | 3 | S |
| 5.34 | BL ilk yükseklik/büyüme/toplam kalınlık korunur | EKSİK: BL noktaları iç nokta sayılıp taşınabilir; koruma kuralı koda yazılı değil, ölçüm gerekir | `BE optimizeQuality` (`fixed` yalnız sınır) | 3 | M |
| 5.35 | Layer sayısı yapılandırması üretildiğinin kanıtı sayılmaz; coverage ve yerel kalınlık doğrulaması | KISMİ: backend "total thickness a..b; limited ... collapsed at N points" satırı yazar (5870); GUI okumaz, coverage metriği yok | `BE` 5870 | 3 | L |
| 5.36 | Geçersiz hacim/ters yüz/self-intersection/topoloji kusuru üreten aday reddedilir | KISMİ: hareket ancak etkilenen yüzlerin cezası azalırsa kabul (negatif piramit 1000x ağırlık); self-intersection denetimi yok | `BE QualityOptimizer` 2098-2106 | 3 | M |
| 5.37 | Bir kötü hücreyi düzeltirken komşular denetlenir | MEVCUT: bölge = kötü hücre + komşuları; ceza tüm etkilenen yüzlerde | `BE optimizeQuality` 2450-2462 | - | - |
| 5.38 | Yalnız ortalamaya bakma: min OQ, max skew, invalid sayısı, kullanıcı koşulları birlikte | KISMİ: kabul = `1000*(negVol+negPyr)+nBadCells` sırası; OQ yok | `BE` 5936 | 3 | M |
| 5.39 | Kabul toleransları açık ve test edilmiş | KISMİ: `optimizeMargin=0.93` cfg'de; birim testi yok | `BE Config` | 3 | M |
| 5.40 | İyileştirme yeni mesh revision üretir; eski rapor/cache invalid | EKSİK | başka ajan `pmgui/revisions.py` | 3 | M |
| 5.41 | Öncesi/sonrası sayımlar, worst değerler, katman/sınır korunumu, süre, parametreler raporlanır | KISMİ: "optimised: N points moved ... faces X -> Y" satırı ve süre tablosu konsolda | `BE` 5938 | 3 | M |
| 5.42 | Başarısız iyileştirmede eski mesh aktif kalır | KISMİ: yüz-tet cilası geri almayı bilir (`mesh.pts = std::move(keep)`); bağımsız iyileştirme akışı yok | `BE` 5941 | 3 | M |
| 5.43 | Hesaplamadan "iyileştirildi" mesajı verilmez | MEVCUT: yalnız sayılarla yazar | `BE` 5938 | - | - |
| 5.44 | Mevcut bir mesh'e (diskten) kalite/iyileştirme çalıştırma | EKSİK: backend yalnız cfg + CAD okur, polyMesh okuyucusu yok | `BE main` 4740, `readConfig` | 2-3 | L (backend) |

## 6. Mimari ve doğrulama talimatları

| id | Gereksinim | Durum | Kanıt | Dilim | Efor |
|---|---|---|---|---|---|
| 6.1 | Hücre kalitesi ve yüz/yüzey kalitesi için ayrı değerlendirme girişleri | EKSİK: tek `checkQuality` | `BE` 1640 | 2 | M (başka ajan) |
| 6.2 | Hücre türü/yüz topolojisi/ölçüte göre hesaplayıcı seçimi | EKSİK: poly için tek yol | - | 2 | M |
| 6.3 | Veri hazırlama / ölçüt değerlendirme / raporlama adımları ayrı | KISMİ: `faceGeom` + `checkQuality` (hesap) + `report` (yazdırma); veri hazırlama ayrı değil | `BE` 856, 1640, 2567 | 2 | M |
| 6.4 | Geometri ve bağlantı doğrulanır; desteklenmeyen türler bildirilir | KISMİ: `valid()`, `PolyMeshData` bildirim-sayı denetimi ("faces: x read, y declared") | `BE Quality::valid`, `GUI PolyMeshData.__init__` | 2 | S |
| 6.5 | Orthogonal kalite ailesi ayrı hesaplayıcı arayüzüyle | EKSİK | başka ajan | 2 | M |
| 6.6 | Sonuçlar hücre/yüz kimlikleriyle, ölçüt adı ve tanım sürümüyle | EKSİK | başka ajan | 2 | M |
| 6.7 | En kötü hücreleri hedefleyen iyileştirme; ön kontrol, yerel yöntem, sonrası yeniden hesap | KISMİ: bölge kötü hücrelerden kurulur, izleyici artımlı yeniden hesaplar; yalnız üretim içinde | `BE optimizeQuality`, `QualityTracker` 1796 | 3 | L |
| 6.8 | Skewness iyileştirmesi seçilen kapsam üzerinde eşik/koşullarla | KISMİ: kapsam = tüm kötü hücreler; kullanıcı kapsamı yok | `BE` | 3 | M |
| 6.9 | Uygunsuz hücrelerde işlem yapılmaz | KISMİ: yalnız limit aşan hücre çevresi işlenir | `BE` 2450 | 3 | S |
| 6.10 | Maddeler uygulama kanıtı değil; belirsiz hesaplar belgelenmiş tanım + bağımsız geometrik testle netleşir | EKSİK: test yok | - | 2 | M |
| 6.11 | Proje veri modeli ve desteklenen motorlar üzerinden geliştirme | MEVCUT ilke | - | - | - |
| 6.12 | GUI davranışı referans görsellerle doğrulanır | KISMİ: bu çalışmayla referans gözlemleri + önceki görünüm alındı | `docs/` | 1-4 | S |
| 6.13 | Sayısal doğruluk bağımsız beklenen sonuçlarla | EKSİK | - | 2 | M |
| 6.14 | Çalışma davranışı gerçek uygulama testleriyle | KISMİ: `bench/*.py` (elle çalıştırılan, sabit yollu, pass/fail değil) | `bench/` | 4 | M |

## 7. Uygulama sırası, test örnekleri ve kabul

| id | Gereksinim | Durum | Kanıt | Dilim | Efor |
|---|---|---|---|---|---|
| 7.1 | Dilim 1: mevcut UI haritası | MEVCUT (bu çalışma) | `docs/gui_haritasi.md` | 1 | S |
| 7.2 | Dilim 1: merkezi tema | EKSİK | başka ajan | 1 | M |
| 7.3 | Dilim 1: resize/DPI | EKSİK | bkz. 1.14, 1.15 | 1 | M |
| 7.4 | Dilim 1: panel yerleşimi | EKSİK | bkz. 1.3-1.13 | 1 | L |
| 7.5 | Dilim 1: viewer tercihleri | EKSİK | bkz. 3.1-3.7 | 1 | M |
| 7.6 | Dilim 1: eylem enable/disable kuralları | EKSİK | bkz. 1.32 | 1 | M |
| 7.7 | Dilim 2: ortak metric/mesh revision modeli | EKSİK | başka ajan | 2 | M |
| 7.8 | Dilim 2: scope tabanlı gerçek kalite hesabı | EKSİK | bkz. 4.x | 2 | L |
| 7.9 | Dilim 2: histogram ve ID bağlantılı seçim | EKSİK | bkz. 3.42 | 2 | L |
| 7.10 | Dilim 3: transactional preview/apply/compare/restore | EKSİK | bkz. 5.30 | 3 | L |
| 7.11 | Dilim 3: ardından desteklenen yeni yöntemler | EKSİK | bkz. 5.17, 5.21-5.22 | 3 | L |
| 7.12 | Dilim 4: workflow persistence | KISMİ: JSON state; görev durumu/mesh/parmak izi yok | `GUI _save_project` 3169 | 4 | M |
| 7.13 | Dilim 4: job progress/cancel | KISMİ (bkz. 2.47, 2.49) | - | 4 | M |
| 7.14 | Dilim 4: rapor/export | KISMİ (bkz. 4.53, 2.16) | - | 4 | M |
| 7.15 | Dilim 4: uçtan uca regresyon | KISMİ: `bench/e2e_t.py` elle | `bench/` | 4 | M |
| 7.16 | Her dilim sonunda uygulamayı açıp gerçek ekran görüntüsü | MEVCUT altyapı: `docs/onceki_gorunum/ekran_goruntusu_al.py` (Xvfb + kök pencere yakalama) | - | 1-4 | S |
| 7.17 | Ekran tasarımı mock veriyle bitmiş sayılmaz | MEVCUT (süreç) | - | - | - |
| 7.18 | Test örneği: ideal ve bozulmuş tetra | EKSİK (poly motorda tet çıktısı yok; analitik fixture olarak Python'da kurulur) | - | 2 | M |
| 7.19 | Test örneği: inverted/degenerate hücre | EKSİK | - | 2 | M |
| 7.20 | Test örneği: küp/hexa | EKSİK (`run/kutu.cfg` poly küp üretir; hexa fixture yok) | `run/kutu.cfg` | 2 | S |
| 7.21 | Test örneği: warped quad | EKSİK | - | 2 | S |
| 7.22 | Test örneği: ince prizma ve üç katmanlı BL | KISMİ: `run/swirler.cfg` 4 katman; Fluent referansı 3 katman (`ref/fluent_poly_bl3_20261118`) | `run/swirler.cfg` | 2 | M |
| 7.23 | Test örneği: mixed/poly mesh | MEVCUT: swirler/sector çıktısı poly+prizma | `run/*.cfg` | 2 | S |
| 7.24 | Test örneği: farklı zone'lar | MEVCUT: swirler 5 bölge, sector 7 bölge | `run/swirler.cfg`, `run/sec.cfg` | - | - |
| 7.25 | Test örneği: boş mesh | EKSİK | - | 2 | S |
| 7.26 | Test örneği: unsupported metric | EKSİK | - | 2 | S |
| 7.27 | Test örneği: iptal edilen/başarısız repair | EKSİK | - | 3 | M |
| 7.28 | Test örneği: kaydet-aç sonrası stale state | EKSİK (durum kaydedilmiyor) | `GUI load_project` 3186 | 4 | M |
| 7.29 | Fixture'lar formülü tekrar etmez; analitik/bağımsız referans içerir | EKSİK | - | 2 | M |
| 7.30 | Kabul (a): her etkin düğme gerçek iş yapar | MEVCUT bugünkü düğmeler için; yeni düğmeler için kural | tüm düğmeler gerçek metoda bağlı | 1-4 | - |
| 7.31 | Kabul (b): non-orthogonality ve OQ ayrı gösterilir | EKSİK: OQ yok, non-ortho yalnız metin | bkz. 4.26 | 2 | M |
| 7.32 | Kabul (c): histogram seçimi doğru entity'leri işaretler | EKSİK | bkz. 3.42 | 2 | L |
| 7.33 | Kabul (d): clip sonrası orijinal ID korunur | EKSİK | bkz. 3.41 | 2 | M |
| 7.34 | Kabul (e): parametre değişimi bağımlı çıktıları doğru kirletir | KISMİ | bkz. 2.41 | 4 | M |
| 7.35 | Kabul (f): repair geçersiz hücre/koruma ihlali üretirse commit edilmez | KISMİ: üretim içi; bağımsız akış yok | bkz. 5.36 | 3 | M |
| 7.36 | Kabul (g): Undo bit düzeyinde ya da belgelenmiş eşdeğerlikle önceki geçerli mesh | EKSİK | bkz. 5.30 | 3 | M |
| 7.37 | Kabul (h): screenshot/raporlar doğru mesh revision'ını gösterir | EKSİK | başka ajan revisions | 4 | M |
| 7.38 | Kabul (i): 1366x768 ve yüksek DPI'da eylemler ulaşılabilir | EKSİK | bkz. 1.12, 1.14 | 1 | M |
| 7.39 | Kabul (j): mevcut hacim/BL/export regresyonları geçer | KISMİ: otomatik süit yok; `bench/` + `tools/` elle. Bu çalışmada yalnız önceki-görünüm betiği (swirler hacim ağı "mesh valid, all quality limits met") koşuldu | `bench/`, `tools/` | 1-4 | M |
| 7.40 | Son teslim: değişen dosyalar, tablo, testler, önce/sonra GUI görselleri, örnek kalite/iyileştirme raporu, çalıştırma komutu, sınırlamalar | KISMİ: önce görselleri ve tablo bu çalışmada; diğerleri sonraki dilimlerde | `docs/onceki_gorunum/` | 1-4 | S |

## Şartnamede geçmeyen ama üründe bulunan (yeniden tasarımda kaybolmamalı)

| Özellik | Kanıt |
|---|---|
| Konformal periyodik sınır: otomatik dönüşüm tespiti (ICP/Kabsch), doğrulama, yan bölgeleri seçimden üretme, önizleme (eşlenmiş yan + eksen), N sektör <-> açı bağı, OpenFOAM `cyclic` + Fluent periodic/shadow | `GUI detect_periodic`, `detect_periodic_pair`, `validate_pair`, `per_use_selection`, `_per_preview`; `BE` cfg `periodic`, `matchPeriodicFaces`, `checkPeriodicConformity`, `cyclicQuality`, `writeFluent` (18) |
| Body of influence: kutu, CAD dosyası, geometri gövdesi; saydam gösterim; sınır dışı BOI | `GUI _panel_local`, `_update_boi_display`; `BE BoiField`, cfg `boi`, `boiBody` |
| SpaceClaim `.scdoc` doğrudan okuma, Named Selections -> sınır bölgeleri, yüz kimlik eşleme | `scdoc_cad/`, `GUI convert_scdoc`, `_zones_from_named_selections`, `BE matchFaces` 4045 |
| Gövde/yüz yerel boyutlandırma, `faceSizing auto/uniform/graded`, `faceSizeRatio`, eğrilik açısı | `BE GradedSize`, cfg anahtarları |
| Fluent tarzı smooth-transition BL (node-yerel), `layerBlendSlope`, `layerPinAngle`, boşluk sınırı, keskin kenarda sarma/çökertme | `BE addLayers` ve cfg |
| Kalite denetimi: non-ortho, skewness, yüz piramidi, face-tet, düzlemsellik, açıklık, sıralama; artımlı izleyici `QualityTracker`; nokta taşıma optimizörü; sliver yüz çöküşü; katman inceltme onarım turları | `BE` 1625-2565, 5925 |
| `maxCellSize`, `tetAlgorithm` (hxt/delaunay), `threads`/`tetThreads`/`surfaceThreads` (OpenMP, bit-özdeş sonuç), `faceTetPolish` | `BE`, `GUI _panel_volume` |
| Reverse Cuthill-McKee hücre yeniden numaralama | `BE renumberCells` 766, cfg `renumber` |
| OpenFOAM polyMesh ve Fluent ASCII `.msh` yazıcıları; harici doğrulama araçları | `BE writeOpenFoam/writeFluent`, `tools/checkmesh.sh`, `tools/chkmsh.py` |
| Zamanlayıcı tablosu (`ScopedTimer`), `PM_DIAG=1` tanılaması | `BE` 149-255, `layerDiag` 3470 |
| Backend alt komutları `--list`, `--tessellate` (CAD tesselasyonu, `FACEVOL`) | `BE main` 4745-4770 |
| İmleç merkezli yakınlaştırma, kutu yakınlaştırma, hızlı LOD modu, hücre konumlayıcı seçimi, birleştirilmiş render | `GUI Viewer` |
| Proje JSON kaydet/aç (eski BOI projeleri için geri uyum), `File > Convert SCDOC to STEP` | `GUI load_project`, `_convert_scdoc_dialog` |
| `run.bat` ile .venv kurulumu, sürükle-bırak açılış | `run.bat` |
| Periyodik test matrisi ve betikleri | `run/periodic/` (`runcase.sh`, `pchk.py`, `cases.txt`) |

## Sayımlar

| Bölüm | MEVCUT | KISMİ | EKSİK | UYGULANAMAZ | Toplam |
|---|---|---|---|---|---|
| 0 Proje tanıma | 6 | 1 | 0 | 2 | 9 |
| 1 GUI yerleşimi/tasarım | 7 | 12 | 19 | 1 | 39 |
| 2 İş akışı | 17 | 19 | 14 | 5 | 55 |
| 3 3D viewer | 9 | 12 | 24 | 0 | 45 |
| 4 Kalite ölçümü | 1 | 9 | 46 | 0 | 56 |
| 5 İyileştirme | 2 | 19 | 13 | 10 | 44 |
| 6 Mimari/doğrulama | 1 | 7 | 6 | 0 | 14 |
| 7 Dilim/kabul | 6 | 9 | 25 | 0 | 40 |
| **Toplam** | 49 | 88 | 147 | 18 | 302 |

Not: durum sütununun ilk sözcüğü sayılmıştır; "(süreç)" notlu satırlar ürün özelliği değil çalışma kuralıdır (0.x, 6.11, 6.12, 7.17 gibi).

