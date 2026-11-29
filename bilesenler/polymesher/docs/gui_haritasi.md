# polyMesher GUI haritası (mevcut durum, Dilim 1 başlangıç çizgisi)

Kaynak: `polymesher_gui.py` (3238 satır, PyQt5 + VTK 9; test ortamında VTK 9.7.2). Satır numaraları `agentS0` HEAD (712baad) içindir. Hepsi kod okunarak çıkarıldı; ekran görüntüleri `docs/onceki_gorunum/` altındadır.

Araç notu (bir kez): Windows'a özgü `graphify.exe` bu Linux ortamında yok ve projede `graphify-out/` ile `AGENTS.md` / `CLAUDE.md` bulunmuyor. Kod `grep -n "^class \|    def "` ile ve ilgili aralıklar okunarak gezildi.

## 1. Pencere iskeleti

| Bölge | Sınıf / nesne | Kurulum | Not |
|---|---|---|---|
| Ana pencere | `MainWindow(QMainWindow)` (1269) | `__init__` 1270: başlık "polyMesher - Watertight Geometry Workflow", `resize(1500, 920)` | Boyut/yerleşim saklanmıyor. |
| Merkez | `QSplitter(Vertical)` = `Viewer` (üst) + konsol (alt) | `_build_ui` 1313-1319; `setSizes([700,170])`, stretch 5:1 | Konsol `QPlainTextEdit#console`, salt okunur, `setMaximumBlockCount(5000)`. Komut girişi yok. |
| Sol dock | `QDockWidget("Workflow")` (`self._dock_left`) | 1341-1346; sadece `DockWidgetMovable` (kapatılamaz, yüzdürülemez); `setMinimumWidth(380)` | İçinde dikey `QSplitter`: `task_list` (üst, min yükseklik 262) ve `stack` (alt, `QStackedWidget`). |
| Sağ dock | `QDockWidget("Outline")` | 1388-1392; `setMinimumWidth(290)`; `resizeDocks([left, outline],[400,300])` | Sekme değil; Fluent'te Workflow/Outline aynı solda sekmedir. |
| Menü | `menuBar()` | 1396-1404: yalnız `&File` | Başka menü yok. |
| Araç çubuğu | `addToolBar("View")` (`tb`) | 1405-1419, `setMovable(False)` | Ribbon değil, tek satır metin düğmeleri. |
| Durum çubuğu | `statusBar()` | 1421-1428 | Kalıcı ipucu etiketi (fare yardımı) + `QProgressBar` (`self.progress`, maksimum 7, metinsiz, genişlik ≤220). |

Stil: modül düzeyi `STYLE` dizgesi (3206-3218), `main()` içinde `app.setStyle("Fusion")` + `app.setStyleSheet(STYLE)`. Yazı tipi 10 pt (`QMainWindow, QDockWidget, QWidget`). Renkler: dock başlığı #2f3b4c, görev listesi #f4f6f9, seçili görev #cfe0f5, `#primary` düğme #2b6cb0 (üzerine gelince #2f79c6), konsol #1c2430. Ek sabit renkler: `PALETTE`, `COL_UNASSIGNED`, `COL_SELECTED`, `COL_CUT`, `COL_BOI`, `PER_COL_*` (47-53); durum renkleri satır içinde: 1423, 1838, 2174. Merkezi tema nesnesi yok.

## 2. Menü ve araç çubuğu eylemleri

| Eylem | Tuş | Metot |
|---|---|---|
| File > New project | - | `_new_project` (3155): durumu sıfırlar (`clip_box` ve görüntü modu sıfırlanmaz) |
| File > Open project... | Ctrl+O (`QKeySequence.Open`) | `_open_project` -> `load_project` (3186) |
| File > Save project | Ctrl+S | `_save_project` (3169): `_collect_widgets`, `json.dump(self.state)` |
| File > Save project as... | - | `_save_project(True)` |
| File > Convert SCDOC to STEP... | - | `_convert_scdoc_dialog` (2749) |
| File > Set backend executable... | - | `_choose_backend` (2767) |
| File > Exit | - | `close` (kapanışta çalışan süreç sonlandırılmıyor: `closeEvent` yok) |
| Toolbar "Fit" | - | `viewer.view("iso")` (izometrik görünüm + sığdır, kamera yönünü de sıfırlar) |
| Toolbar +X, -X, +Y, -Y, +Z, -Z | - | `viewer.view(ad)` (942) |
| Toolbar "Box zoom" (işaretlenebilir) | Z (viewer odaklıyken) | `act_box` <-> `Viewer.set_box_mode` (1174), tek seferlik |
| Toolbar "Clear selection" | - | `_clear_selection` (2071) |

## 3. Görev listesi ve paneller

`TASKS` (30-38) ve indeksler `T_IMPORT..T_VOLUME` (39): 0 Import Geometry, 1 Define Boundary Zones, 2 Set Up Periodic Boundaries, 3 Add Local Sizing, 4 Generate the Surface Mesh, 5 Add Boundary Layers, 6 Generate the Volume Mesh. Liste düz `QListWidget#tasks` (ağaç değil, alt görev yok); `currentRowChanged` -> `_task_changed` (1993): `stack.setCurrentIndex(row)` ve `_per_preview()`. Her panel `QScrollArea(widgetResizable)` içinde; eylem düğmesi panel içeriğinin parçasıdır, sabit bir eylem satırı yoktur.

### 3.1 Import Geometry (`_panel_import`, 1468)
- `ed_geom` (QLineEdit) + `...` (`_browse_geometry`, 2876: *.step *.stp *.scdoc *.scdocx).
- `cb_unit` (mm, m, cm, in; `UNITS` 41).
- `ed_workdir`: boşsa `<dosya>_polyMesher`.
- Düğme "Import Geometry" (`#primary`) -> `import_geometry` (2883): SCDOC ise `convert_scdoc` + `write_face_identities`; `geometry.step` çalışma klasörüne kopya; `run_backend(["--tessellate", "geometry.step", "cad.vtk", ...])` -> `_import_done` (2957).
- `lbl_geom`: katı/yüz sayısı, sınır kutusu, hacim.
- Tüm alanlar her zaman etkin.

### 3.2 Define Boundary Zones (`_panel_zones`, 1496)
- `lbl_sel` seçili yüz etiketi; `cb_zone_name` (düzenlenebilir), `cb_zone_type` (`ZONE_TYPES`: wall, inlet, outlet, symmetry, patch).
- "Assign Selection to Zone" -> `assign_selection` (2100); `tbl_zones` (Zone/Type/Faces; satır tıklama -> `_zone_row_clicked` 2092); "Delete Selected Zone" -> `_delete_zone` (2124).
- Atanmayan yüzler "walls" (`DEFAULT_ZONE`) bölgesidir (`unassigned_faces` 1849).

### 3.3 Set Up Periodic Boundaries (`_panel_periodic`, 1531)
- Zone 1 / Zone 2 (`cb_per_a/b`), "Use selection as side 1/2" (`per_use_selection` 2426), Type (rotational/translational), origin/axis (`_vec_row`), açı, "Number of sectors N" (`sp_per_n`), translation; "Detect transformation" (`detect_periodic_pair` 2280); durum etiketi `lbl_per_status` (renkli, `_per_set_status` 2173); "Add Periodic Pair" (`add_periodic` 2372, `validate_pair` 2318); `lst_per`; "Remove Selected Pair" (`_remove_from`).
- Otomatik: bölge seçilince `_per_zones_changed` -> `_per_auto_timer` -> `_per_auto_detect` (2275); alanlar elle düzenlenince `_per_touched`; önizleme `_per_preview` (2481) yalnız bu görev açıkken: iki yan renkli (`PER_COL_A/B`) + yarı saydam eşleşmiş yan + dönme ekseni çizgisi (`viewer.set_overlay`).
- Açı <-> N bağlı (`_per_angle_edited`, `_per_n_edited`); tür değişince alan görünürlüğü `_per_kind_visibility` (2178).

### 3.4 Add Local Sizing (`_panel_local`, 1603)
- `cb_loc_kind` (Face Size / Body Size / Body Of Influence), `cb_loc_zone`, `cb_loc_body`, `cb_boi_src` (CAD file / Body of the imported geometry / Box), `ed_boi_file` + Browse (`_browse_boi` 2023), `sp_boi_lo/hi` (kutu), `sp_loc_size`.
- Satır görünürlüğü `_loc_kind_changed` (1998) ile türe göre (`_R_*` satır numaraları). İpucu etiketi `lbl_boi_hint`.
- "Add Local Sizing" -> `add_local` (2527); `lst_loc`; "Remove Selected Sizing" -> `_remove_from("local", ...)`.
- BOI: dosya `_import_boi_file` (2570) ile `boi_<n>.step` olarak çalışma klasörüne; gösterim `_update_boi_display` (2645) + arka plan tesselasyonu `_queue_boi`/`_pump_boi` (2682/2692; `--tessellate`).
- Gövde BOI'si yalnız birden fazla katı varsa (`_check_volume_boi` 2554).

### 3.5 Generate the Surface Mesh (`_panel_surface`, 1659)
- `sp_min`, `sp_max` (0 = ayarlanmamış; içe aktarmada sınır kutusu en uzun kenarı/1024 ve /40, `_import_done` 2978-2982), `sp_growth` (1.01-3), `sp_curv` (2-90, "Curvature normal angle [deg]"), `cb_face_sizing` (auto/uniform/graded; ipucu `_FACE_HINTS`), `sp_face_ratio` (auto ve uniform'da etkin, `_face_sizing_changed` 2042).
- "Generate the Surface Mesh" -> `generate_surface` (3019): boyut doğrulaması, `_periodics_ready` (2463), `write_cfg(True)`, `run_backend(["surface.cfg"])` -> `_surface_done` (3029).
- `lbl_surf`: "N triangles on M faces".

### 3.6 Add Boundary Layers (`_panel_layers`, 1692)
- `grp_layers` (işaretlenebilir grup), `cb_bl_method` (smooth-transition / uniform), `cb_bl_thick` (local / per face), `sp_bl_n` (1-50), `sp_bl_growth`, `sp_bl_trans`, `sp_bl_first`, `lst_bl_zones` (işaretli wall bölgeleri; hiçbiri işaretli değilse tüm wall).
- Etkinlik kuralı `_bl_method_changed` (2029): smooth-transition ise `sp_bl_trans` + `cb_bl_thick` etkin, `sp_bl_first` pasif; uniform ise tersi. (Koddaki gerçek "etkin/pasif" kurallarının neredeyse tamamı bu iki metotta: 2029-2033 ve 2045.)
- "Update Boundary Layer Settings" -> `apply_layers` (2733): widget -> state, `_mark(T_LAYERS,"done",T_VOLUME)`.
- Periyodik çiftin bölgeleri wall listesinden çıkarılır (`wall_zone_names` 1863).

### 3.7 Generate the Volume Mesh (`_panel_volume`, 1728)
- `cb_fill` (yalnız "polyhedra"), `sp_nonortho` (30-89, derece), `sp_skew` (0.5-20), `sp_feature` (5-90), `sp_threads`, `cb_tet` (hxt/delaunay), `sp_cell_max` (0 = auto), `sp_tet_threads`, `ed_foam` (OpenFOAM klasörü), `chk_fluent` + `ed_fluent`, `chk_polish`, `chk_renumber`.
- "Generate the Volume Mesh" -> `generate_volume` (3042) -> `_volume_done` (3052): "[7] final mesh" bölümünü `lbl_quality`'ye yazar (ham metin, monospace); `PolyMeshData` yükler; `status[0..5]="done"`; hata kodu varsa "stale".
- Tüm alanlar her zaman etkin; sonuç alanı salt okunur etiket.

## 4. Outline dock (`_build_ui` 1348-1393)

| Widget | Ad | İş |
|---|---|---|
| Combo | `display_mode` Geometry / Surface mesh / Volume mesh | `_redraw` |
| Onay | `chk_edges` "Show mesh edges" | `viewer.set_edges(on and _edges_allowed())` |
| Onay | `chk_boi` "Show bodies of influence" | `viewer.set_boi_visible` |
| Grup (işaretlenebilir) | `clip_box` "Clipping plane (volume mesh)" | `_schedule_redraw` (aynı olay-döngüsü turunda birleştirilir) |
| İçinde | `clip_axis` (X/Y/Z), `clip_slider` (0-100 -> sınır kutusu oranı), `clip_flip` | aynı |
| Ağaç | `outline` (Zone/face, Type, Area) | bölge satırı onay kutusu = görünürlük (`_outline_changed`); tıklama = seçim (`_outline_clicked` 2079); bölge çocukları "Face N" |

`_edges_allowed` (3082): kenarlar yalnız ağ gösteriliyorsa açılabilir. Clip yalnız hacim ağında uygulanır (`_redraw` 3094-3113); display modu "Volume mesh" ve `self.mesh` yoksa görüntü CAD/yüzeye düşer.

## 5. Viewer (`Viewer(QFrame)`, 726; `_VTKWidget`, 695)

Veri: `set_polys` (811; yalnız kullanılan noktalar yüklenir; renk dizisi yerinde güncellenir `set_colors` 848), `set_edges`, `set_boi` (872), `set_overlay`/`clear_overlay` (894/918), `clear`. Arka plan: dikey gradyan, `SetBackground(0.86,0.90,0.95)` (alt) ve `SetBackground2(0.42,0.52,0.66)` (üst), 745-749. Eksen üçlüsü `vtkOrientationMarkerWidget` sol altta (viewport 0..0.16 x 0..0.2). `SetMultiSamples(0)`.

| Giriş | Davranış | Metot |
|---|---|---|
| Sol tuş sürükle | Yörünge (VTK trackball); tıklama CLICK_PX=3 pikselden azsa seçim | `_mouse_press/move/release` (1187-1236) |
| Sol tıklama | Yüz seç; Ctrl: ekle/çıkar. Yalnız CAD ve yüzey ağı (`cell_face` var); hacim ağında seçim yok | `_click` (1238) -> `facePicked` -> `MainWindow._picked` (2063) |
| Orta tuş sürükle / Shift+sol | Kaydır (VTK varsayılanı) | `vtkInteractorStyleTrackballCamera` |
| Sağ tuş sürükle | Yakınlaştır (VTK varsayılanı) | aynı |
| Tekerlek | İmleç merkezli yakınlaştırma, adım `ZOOM_STEP`=1.15 | `_wheel` (1248), `zoom_at` (1040), `scale_about` (1021) |
| Z tuşu veya Ctrl+sağ sürükle, sonra sol sürükle | Kutu yakınlaştırma; sağa = yakınlaştır, sola = uzaklaştır; <5 px yok sayılır; Esc iptal | `set_box_mode` (1174), `box_zoom` (1048), `_key` (1257) |
| F veya R | Sığdır (yön korunur) | `fit` (953) |
| Esc | Kutu modunu iptal | `_key` |
| Diğer VTK tuşları (w, s, e, q, 3, p ...) | Devre dışı | `keyReleaseEvent` boş, `_key` True döner |

Performans: kamera hareketinde yavaş kare (>`FAST_RENDER_MS`=40 ms) ve >`FAST_MIN_CELLS`=20000 çokgen varsa `vtkQuadricClustering` ile kaba kopya çizilir, kenarlar kapatılır (`_fast_begin` 1146, `_build_lod` 1114); durunca tam kalite. Seçim/yakınlaştırma için `vtkStaticCellLocator` (`_get_locator` 974, 400 ms gecikmeli). Render'lar birleştirilir (`render` 1089).

Kamera durumu `_redraw(reset=False)` ile korunur; yalnız içe aktarma/yeni görünüm isteğinde `view("iso")`.

## 6. Durum modeli

### 6.1 `default_state()` (58-71) anahtarları (proje JSON'u = bu sözlüğün kendisi)

| Anahtar | İçerik |
|---|---|
| `geometry`, `unit`, `workdir` | dosya yolu, "mm"..., çalışma klasörü |
| `zones` | `[{name, type, faces:[CAD yüz etiketi]}]` |
| `periodics` | `[{a, b, kind, origin, axis, angle, shift, n, residual}]` |
| `local` | `[{kind: face|body|boi, zone, body, box, size, source: file|volume|box, file}]` |
| `sizing` | `minSize, maxSize, growth, curvAngle, faceSizing, faceSizeRatio` |
| `layers` | `enabled, method, n, growth, transition, firstHeight, thickness, zones` |
| `volume` | `maxNonOrtho, maxSkew, featureAngle, foamCase, fluent, fluentFile, faceTetPolish, renumber, maxCellSize, threads, tetThreads, tetAlgorithm` |

Çalışma-zamanı durumu (`MainWindow.__init__` 1270-1302; projeye YAZILMAZ): `status` (görev başına "todo"/"done"/"stale"), `faces` (etiket -> {type, area, com, label}), `named_selections`, `volumes`, `facevol`, `bbox`, `cad` (pts, tris, face etiketi), `surf`, `mesh` (`PolyMeshData`), `selection`, `_draw_src/_draw_key/_draw_ids` (çizim önbelleği), `proc/_on_done/_out` (arka plan süreci), `_boi_cache/_boi_pending`, periyodik önbellekler (`_side_cache`, `_per_*`).

Kayıt/yükleme: `_save_project` yalnız `state` yazar; `load_project` (3186) `default_state` üzerine bindirir, eski BOI için `source` ekler, ardından (dosya varsa) `import_geometry(keep_setup=True)` ile CAD'i yeniden tesselleştirir. Görev durumları, yüzey/hacim ağı, rapor, parmak izi saklanmaz; yükleme sonrası yalnız Import (ve bölge varsa Define Zones) "done" olur, hacim ağı diskte olsa bile yüklenmez.

### 6.2 Görev durum mantığı

- Değerler: "todo" (○, #5a6472), "done" (✔, #1d7a3a), "stale" (⚠, #b06a00); `_refresh_tasks` (1831) listeyi baştan kurar (satır içeriği ve renk durumdan).
- `_mark(task, status="done", stale_from=None)` (2047): görevi işaretler; `stale_from` verilmişse o indeksten sonuna kadar "done" olanları "stale" yapar (bağımlılığa göre değil, sıraya göre).
- Çağrı noktaları: `assign_selection`/`_delete_zone` -> `_mark(T_ZONES,"done",T_PERIODIC)`; `add_periodic` -> `_mark(T_PERIODIC,"done",T_LOCAL)`; `add_local`, `_remove_from` -> `T_LOCAL`/`T_PERIODIC` ile `stale_from=T_SURFACE`; `apply_layers` -> `T_LAYERS`, `stale_from=T_VOLUME`; `_import_done` tüm durumları "todo" yapıp `T_IMPORT` işaretler; `_surface_done` -> `T_SURFACE`, `stale_from=T_LAYERS` (ve periyodik/local "todo" ise "done"); `_volume_done` -> `T_VOLUME` "done" ya da (geçersiz ağ) "stale".
- Çalışıyor, başarısız, bloklu durumları yok. Sizing/volume widget'larının değişimi hiçbir durumu etkilemez (`valueChanged` bağlantısı yalnız periyodik alanlarda). Kamera, görünüm, kenar, kesit değişimi durumu kirletmez (doğru).
- Arka plan işi: `run_backend` (2772) tek süreç (`QProcess`, `MergedChannels`); ikinci istek "A meshing task is already running." hatası verir; `busy()` (2817); `BusyCursor`; çıktı `_proc_output` (2791): `[n]` satırlarından `progress` değeri; `FACE/VOLUME/BBOX/MATCH/FACEVOL` satırları konsola yazılmaz; `_proc_finished` (2802): başarı = çıkış kodu 0 ve çıktıda "RESULT:" var.

## 7. Hangi widget ne zaman etkin/pasif

Koddaki tüm `setEnabled` çağrıları (grep ile doğrulandı) yalnız şunlardır: 2031-2033 (`_bl_method_changed`) ve 2045 (`_face_sizing_changed`). Ek olarak `clip_box` işaretli değilse içindeki alanlar QGroupBox varsayılanıyla pasiftir. Diğer koşullu davranışlar görünürlük ya da hata iletisi şeklindedir:

| Durum | Davranış |
|---|---|
| Geometri yokken Surface/Volume düğmeleri | Etkin; tıklayınca `_error("Import a geometry first.")` iletişim kutusu |
| Arka plan süreci çalışırken | Düğmeler etkin kalır; ikinci iş "already running" hatası |
| Min/max boyut 0 | Düğme etkin; hata iletişim kutusu |
| Yerel boyut türü | Satırlar gizlenir/gösterilir (`_loc_kind_changed`) |
| Periyodik tür | Rotational/translational alanları gizlenir/gösterilir |
| Hiçbir pasif durum için neden/ipucu metni yok | |

## 8. Klavye ve erişilebilirlik

Kısayollar: Ctrl+O, Ctrl+S (menü); viewer odaklıyken Z, F/R, Esc. `setTabOrder`, `setAccessibleName`, simgeler, `setWindowIcon`, `QSettings`, `saveGeometry` kodda yok (grep). Yüksek DPI için `AA_EnableHighDpiScaling`/`AA_UseHighDpiPixmaps` ayarlanmamış (`main()` 3221).

## 9. Ön yüz dışı bileşenler

- Backend süreci: `find_backend` (74): `POLYMESHER` ortam değişkeni, betiğin klasörü, PATH. Çalışma klasörü içinde `geometry.step`, `cad.vtk`, `surface.cfg`/`surface.vtk`, `mesh.cfg`, `<foamCase>/constant/polyMesh` (OpenFOAM), `mesh.msh` (Fluent) üretilir; hepsi yerinde yazılır, üzerine yazılır.
- `write_cfg` (2820) cfg anahtarlarını state'ten üretir (bkz. `ozellik_envanteri.md` kanıt sütunu).
- Ağ yükleme: `PolyMeshData` (185): ASCII OpenFOAM `points/faces/owner/neighbour/boundary`; `select(hidden, clip)` kesit (crinkle); hücre merkezi yüz merkezlerinin ortalaması.
- `run.bat`: ilk çalıştırmada `.venv` kurar (PyQt5, vtk, numpy), `pythonw.exe polymesher_gui.py` açar; sürükle-bırak STEP/JSON argümanı.
- Test/denetim araçları: `bench/e2e_t.py`, `bench/t_cell.py`, `bench/test_view.py`, `bench/test_periodic.py` (komut dosyaları; pytest paketi yok), `tools/checkmesh.sh` (OpenFOAM checkMesh), `tools/chkmsh.py` (Fluent .msh tutarlılık), `run/periodic/` (periyodik test matrisi, `runcase.sh`, `pchk.py`).

## 10. Kullanıcıya görünen sınırlar (before ekran görüntülerinden)

- 1366x768'de (08, 03 önce-görünüm dosyaları) sol panel sabit ~400 px, içerik yatay kaydırma çubuğu gerektirir; Volume panelinde "Generate the Volume Mesh" düğmesi ilk görünümde ekran dışıdır, Periyodik panelinde alan/düğme metinleri kesilir. %150 ölçekte aynı durum (`08_..._olcek150.png`). 1730x961'de Volume paneli sonuç etiketi (`lbl_quality`) kesik görünür ve yatay çubuk vardır.
- Outline "Area" sütunu varsayılan genişlikte kırpılır.
