# SPEC notları — eklemeler ve yorum kararları

Bu dosyaya her ajan kendi bölümünü ekler. SPEC.md'yi bozan değişiklik yok; yalnız ekleme ve netleştirme var.

## Çekirdek (`workbench/core/*`)

### Kimlik ve harfleme
- **Hücre uid'leri 1'den başlar, sistem başlığı hücre değildir**: fluid_flow `A1 Geometry, A2 Mesh, A3 Setup,
  A4 Solution, A5 Results`. (Görev metnindeki "A2 Geometry, A3 Mesh" örneği ANSYS'in başlık satırlı numaralandırmasıydı;
  açık kural "A1..A5" uygulandı.)
- uid numarası = hücrenin **sahibi sistemin** `cell_ids` listesindeki sırası (+1). Paylaşan sistem B, paylaşılan
  `A1, A2`'yi listesinde taşır; kendi hücreleri satır numarasıyla `B3, B4, B5` olur. Transferle kurulan sistemde
  alıcının üstündeki hücreler oluşturulmadığından alıcı `B1` olur (ör. Mesh → oscar: `B1 Setup`).
- **Kalıcı kimlik**: `System.sid` (uuid hex 8) ve `Cell.cid` (`"<sid>:<şablon-indeksi+1>"`). `Link.src_ref/dst_ref`
  ve `Parameter.owner_cid` bunları kullanır. `System.id`, `Cell.uid`, `Cell.system`, `Cell.shared_by`, `System.cells`,
  `Link.src/dst`, `Parameter.owner` **görüntü alanlarıdır** ve her yapısal değişiklikten sonra yeniden hesaplanır.
- **Silmede yeniden harfleme (ANSYS gibi)**: sistemler oluşturulma sırasıyla A, B, C… olarak yeniden harflenir.
  Olay: `renamed` `{relettered: True, mapping: {eski_uid: yeni_uid}, systems: {eski: yeni}}`.
- Kamu API'si hem uid/harf hem cid/sid kabul eder (`get_cell`, `get_system`).
- Hücre dizini kalıcıdır: `Cell.dirname` = `"<oluşturan-sistem-dizini>/<tip>"` (ör. `FFF/mesh`, ikinci akış sistemi
  `FFF-1/setup`); yeniden harfleme ve sahiplik devri dizini değiştirmez. Dizin adları yeniden kullanılmaz.
  `cell_dir(uid, dp)` = `<proje>_files/<dp>/<dirname>` (paylaşılan hücre → sahibinin dizini).

### Bağlantı kuralları
- **share_from** (#2): hedef şablonda kaynak tipinin indeksi k; şablonun `0..k` hücrelerinden kaynak hücrenin sahibi
  sistemde (kaynak dahil, üstündekiler) aynı tipte olanlar paylaşılır, olmayanlar **oluşturulmaz**; `k+1..` yeni
  hücrelerdir. Yeni sistemin kendi hücresi kalmayacaksa (ör. geometry şablonu → Geometry) geçersiz. EXTERNAL_DATA ve
  DX hücreleri paylaşılamaz.
- **transfer_from** (#3): alıcı = şablonda `CONNECTION_RULES[kaynak.tipi]`'ne giren ilk hücre; **farklı tip önceliklidir**,
  aynı tip yalnız başka aday yoksa (ör. Results→results, Mesh→mesh şablonu). Alıcının üstü oluşturulmaz.
  Böylece "aynı tipteki hücreye bırakma = share, sonraki tipe bırakma = transfer" (GUI bırakma bölgesine göre seçer).
  Motor kayıtlıysa (`project.engines`) alıcı motorunun `accepts(src)` sonucu da dikkate alınır.
- `valid_drop_targets(template_id)` → `{"share":[uid], "transfer":[uid]}`; DX şablonları ve dış veri kaynağı
  bırakma ile bağlanmaz (boş döner; DX otomatik `dx` bağı alır).
- **Örtük (iç) bağlantı**: bir hücrenin girdisi, sahibi sistemin listesindeki bir önceki hücredir (paylaşılan olabilir)
  + gelen `transfer` bağları. `share` bağı veri kenarı değildir; yalnız çizimdir.
- `can_connect(src, dst, kind="transfer")` — **ek parametre `kind`** (`"transfer"|"share"|"dx"`). Kurallar: kendine yok,
  aynı sistemde (görünen) yok, döngü yok, CONNECTION_RULES, yinelenen bağ yok, tek-kaynaklı hücreye ikinci kaynak yok
  (**örtük girdi de kaynak sayılır**), motor `accepts()`. Çoklu kaynak: `registry.CELL_INFO[t].multi_input`
  (Setup, Results). `connect(..., kind="share")`: aynı tip hücreler; hedef sistemin hedef ve üstündeki kendi hücreleri
  kaynağın zinciriyle değiştirilir (dışa giden transferler yeni hücreye taşınır). `connect("PARAMS", doe_uid, "dx")`.
- **Link.share**: `src` = paylaşan sistemde **en alttaki paylaşılan hücre** (sahip sistem başına bir bağ), `dst` =
  paylaşan **sistemin harfi** (hücre değil). `param`: `src`=hücre uid, `dst`="PARAMS" (hücre başına bir bağ).
  `dx`: `src`="PARAMS", `dst`=DX hücresi. share/param bağları veriden otomatik kurulur (kimlikleri korunur).
- `transfer_to_new(cell, tmpl)`: transfer alıcısı varsa transfer, yoksa paylaşım. `transfer_from_new(cell, tmpl)`:
  şablonun hedefe akabilen **son** hücresi kaynak olur. Menü yardımcıları: `transfer_to_new_templates(uid)`,
  `transfer_from_new_templates(uid)`; vurgu: `connection_targets(src_uid, kind)`.
- `duplicate_system`: paylaşılan hücreler paylaşımda kalır, kendi hücreleri ayarları derin kopyalanarak yeni hücre
  olur (UPDATE_REQUIRED), parametreleri yeni P-id alır (DP değerleri kopyalanır), dışarıdan gelen transfer bağları
  kopyalanır; başlık `"Kopya - <başlık>"`.
- `replace_cell_source(uid, tmpl="external_data")`: hücrenin sistemindeki üst hücreler sistemden çıkarılır
  (paylaşılıyorsa sahiplik devredilir, değilse silinir), gelen transferler silinir, yeni sistem transferle bağlanır.
- `delete_system`: **sahiplik devri** seçildi — sistemin paylaşılan hücreleri ilk paylaşan sisteme geçer (ANSYS gibi),
  paylaşılmayanlar ve parametreleri silinir; bu hücrelere bağlı transferler silinir, alt hücreler UNFULFILLED olabilir.
- `delete_link(share)`: paylaşan sistem, o sahibin paylaşılan hücreleri yerine **ayarları kopyalanmış kendi
  hücrelerini** alır (UPDATE_REQUIRED; girdisi yoksa UNFULFILLED). `delete_link(param)` = o hücrenin tüm
  parametrelerini kaldır. `delete_link(dx)` → DX hücresi UNFULFILLED.
- Ek: `move_system(sys, pos)` (olay `system_moved`), `rename_parameter`, `set_parameter_expression`,
  `set_current_design_point(name)` (DP girişlerini DP0'a kopyala).

### Durumlar
- **UNFULFILLED**: girdisi yok (ve kök olamaz) ya da bir girdisi UNFULFILLED. Kök olabilen tipler (Geometry, External
  Data) girdisizken `settings`'te `file|path|pcad|step|source_file|fluent_msh|foam_case` anahtarlarından biri doluysa
  karşılanmış sayılır (persistCAD motoru `pcad`, dış veri motoru `path` kullanıyor). DX hücresi `dx` bağı yoksa UNFULFILLED.
- Yayılım: `set_cell_settings`/`mark_changed`/`reset_cell` → hücre UPDATE_REQUIRED, alt hücrelerden UP_TO_DATE veya
  INTERRUPTED olanlar REFRESH_REQUIRED (ATTENTION/FAILED/UPDATE_REQUIRED korunur). Yapısal değişiklik ve ayar
  değişikliği tüm DP'leri `"update"` yapar; `set_parameter` yalnız DP0'ı.
- `set_cell_settings(uid, settings, replace=False)` **birleştirir** (replace=True tamamen değiştirir).
- `reset_cell`: ayarlar, çıktılar ve dp0 hücre dizini silinir; parametreler korunur.

### Parametreler / DP
- `Parameter` ve `DesignPoint` `core/params.py`'de tanımlı, `core/project.py`'den de dışa aktarılır.
  Ek alanlar: `Parameter.owner_cid, description`; `DesignPoint.source` (üreten DX hücresinin cid'i), `message`.
- Çıkış parametrelerinin değeri, güncellemeden önce `None` olabilir (float|str|None).
- `out_params` anahtarları, hücrenin `direction="output"` parametrelerinin `key`'iyle (boşsa `name`) eşlenir. Tüm
  out_params `Cell.last_out_params`'ta saklanır (GUI "çıkış parametresi olarak aç" listesi için).
- Türetilmiş ifade: P-id, sayı, `+ - * / ** % ( )`, math fonksiyonları (`sin cos tan … sqrt exp log abs min max`),
  `pi`, `e`; AST ile güvenli değerlendirme (eval yok), döngü tespiti.
- Giriş parametresi değeri sayıya çevrilebiliyorsa float'a çevrilir.

### Updater
- `log(level, text)`, level ∈ `info|warning|error`; motor `ctx.log(text)` → `log("info", "[uid] text")`.
  Updater proje olayı (`message`) **yayınlamaz**; GUI log geri çağrısını mesaj paneline bağlar.
- `engines` argümanı registry ya da sıfır argümanlı fabrika (tembel); `None` ise
  `MTAGWB_ENGINE_FACTORY="modül:işlev"` ya da `workbench.engines.default_registry(fake=MTAGWB_FAKE_ENGINES=="1")`.
  Updater ilk erişimde `project.engines`'i (boşsa) aynı registry'ye ayarlar (accepts kontrolleri için).
- `update_cell/update_system/update_project(dp="dp0", cancel=None)`; `update_project(include_dx=False)` — DX
  hücreleri varsayılan olarak Proje Güncelle'de çalışmaz; `update_cell(<DOE/Opt uid>)` DX'i çalıştırır
  (`dx.run_doe/run_optimization`; engines'taki `doe`/`direct_opt` motorları çekirdek tarafından çağrılmaz).
- ATTENTION/FAILED/UNFULFILLED hücrelerin alt hücreleri güncellenmez. İptal: çalışan hücre INTERRUPTED, kalanlar
  değişmez. `cancel` verilmezse `updater.cancel_event` (`updater.cancel()`).
- `update_design_points(names=None, cancel=None, keep_files=None)`: DP0 normal güncellenir; diğer her DP için
  durum anlık görüntüsü alınır, tüm (karşılanmış, DX dışı) hücreler `dpN/` dizininde zorla çalıştırılır, çıktı
  parametreleri DP'ye yazılır, ardından DP0 durumu/çıktıları/parametre değerleri geri yüklenir. `keep_files=None` →
  `settings.keep_dp_files`; False ise `retain=False` DP dizinleri silinir.
- Ek: `run_design_point(dp)`, `evaluate(values, name)` (tabloya eklemeden geçici DP; dizin `dp_<ad>`),
  `make_context(cell, dp)` (GUI "Düzenle" için EngineContext), `refresh_project()` (motorda isteğe bağlı
  `refresh(ctx)` varsa çağırır; REFRESH_REQUIRED → UPDATE_REQUIRED).
- Thread-güvenliği: tüm Project değiştiricileri `project.lock` (RLock) altında; Updater durum değişikliklerini kilit
  altında yapar, motor çağrısı kilit dışındadır. **Dinleyiciler çağıran iş parçacığında (güncellemede işçi
  iş parçacığında) çağrılır** — GUI Qt sinyaliyle ana iş parçacığına aktarmalıdır.

### Günlük (journal) / batch
- Her `@journaled` Project yöntemi ve Updater kamu yöntemi, en dış çağrıda tek satır yazılır
  (`sysB = wb.add_system('mesh', pos=(300, 0), transfer_from='A2')`, `update_project()`). İç içe çağrılar ve DX'in
  ürettiği DP'ler yazılmaz (iş parçacığı başına derinlik). `project.journal.lines`, `journal.listeners` (satır olayı).
  Kayıtta `<ad>_files/journal.py` yazılır; açılışta önceki satırlar yüklenir (eklenerek devam).
- Betik ad alanı: `wb`/`project`, `updater`, `update_project`, `update_cell`, `update_system`, `refresh_project`,
  `update_design_points`, `set_parameter`, `save(path=None)`, `archive`, `run_doe(uid)`, `run_optimization(uid)`,
  `CellType`, `CellState`.
- `python run_workbench.py -B -R betik.py [proje.wbpj] [--fake]` (çıkış kodu 0/1; -B için -R zorunlu → 2).
  GUI kipi: `workbench.ui.mainwindow.main([sys.argv[0], *args])` (argümanlar -R dahil aynen geçer).

### DX (`core/dx.py`) — hücre ayarları
- DOE: `{"method": "full_factorial"|"lhs"|"ccd", "ranges": {"P1": [min,max]}, "levels": 3|{"P1":3},
  "samples": 10, "seed": 0, "replace": true, "run": true}`. Üretilen DP'ler `source=<DOE cid>`; tekrar çalıştırmada
  aynı kaynaklı DP'ler değiştirilir. Çıktı: `outputs={"design_points":[ad], "table":[{name,state,P1..}]}`.
- Optimizasyon: `{"objective": "P3", "goal": "min"|"max", "variables": {"P1": [min,max]}, "constraints":
  [{"pid","op":"<="|">="|"==","value"}], "method": "nelder-mead"(scipy varsa, yoksa saf)|"nelder-mead-py"|"scan",
  "max_evals": 60, "tol": 1e-4, "x0": {...}, "scan_levels": 5, "insert_best": true}`. Kısıtlar ceza ile.
  Çıktı: `outputs={"history":[...], "best":{...}, "evaluations", "objective", "goal", "best_design_point"}`.
  Değerlendirmeler geçici DP (`opt1`, `opt2`… dizinleri `dp_opt1`; `keep`: best/all/none, varsayılan best); en iyi nokta isteğe bağlı DP olarak eklenir. İzleme/kayıt/sürdürme: docs/DX_IZLEME.md.
- Saf yardımcılar: `full_factorial`, `latin_hypercube`, `central_composite` (yüz merkezli), `doe_points`,
  `generate_doe(project, ...)`, `nelder_mead(f, x0)`.

### Dosya biçimi
- `.wbpj` JSON: `format`, `counters`, `used_dirnames`, `systems[sid, template_id, title, pos, cell_ids, dirname]`,
  `cells[cid, type, system_sid, engine_id, state, settings, outputs, last_out_params, shared_sids, message, dirname,
  title]`, `links[id, kind, src_ref, dst_ref]`, `parameters`, `design_points`. `_files` altındaki mutlak yollar
  `"@files/<göreli>"` olarak saklanır (settings + outputs); dışarıdaki yollar mutlak kalır. Açılışta PENDING → INTERRUPTED.
- Kaydedilmemiş proje geçici `…/Unsaved_files` dizini kullanır; `save(path)` dizini `<ad>_files`'a kopyalar ve yolları
  yeni konuma çevirir. `archive()` önce kaydeder (kaydedilmemişse ValueError). `restore()` zip yol güvenliğini denetler.

### Ayarlar
- `WorkbenchSettings` ek alan `extra: dict` (motorlara özgü). Konum: Windows `%APPDATA%/MTAGWorkbench/settings.json`,
  diğer `$XDG_CONFIG_HOME|~/.config/MTAGWorkbench/settings.json`; `MTAGWB_SETTINGS` ortam değişkeni geçersiz kılar.

### Olaylar (SPEC adlarına ek)
`cell_changed {cell, cid}` (ayar/sıfırlama), `system_moved {system, sid, pos}`; `renamed` iki biçimde:
`{system, sid, title}` (yeniden adlandırma) ve `{relettered, mapping, systems}` (yeniden harfleme).
Diğerleri: `system_added {system, sid}`, `system_removed {system, sid}`, `link_added {link, kind}`,
`link_removed {link}`, `cell_state {cell, cid, state, message}`, `parameters {}`, `design_points {}`,
`message {level, text}`, `project_loaded {path}`.

## Arayüz (`workbench/ui/*`, `workbench/app.py`)

- Tüm şema/parametre işlemleri `ui/controller.py::ProjectController` üzerinden geçer: hata yakalama + durum çubuğu,
  **UI tarafı geri al/ileri al** (her işlemden önce `project.to_dict()` json anlık görüntüsü; geri yükleme aynı Project
  nesnesine `_load_dict` + `project_loaded` olayı — dinleyiciler, dizin ve günlük korunur; en çok 50 adım).
- Project dinleyicisi → `ProjectController.projectEvent` Qt sinyali (AutoConnection: işçi iş parçacığından gelenler
  ana iş parçacığına kuyruklanır). Updater `log(level, "[uid] metin")` → Mesajlar (Kaynak sütunu) ve İlerleme paneli.
- Güncellemeler `UpdateThread(QThread)` içinde, iptal `threading.Event`; güncelleme sürerken şema işlemleri reddedilir.
- Hücreden hücreye sürüklemede tür: aynı tip Geometri/Ağ/Kurulum → önce `share`, değilse `transfer`; diğer aynı tipler
  (Çözüm, Sonuçlar) → önce `transfer`. Vurgu `can_connect(src, dst, kind)` ile.
- Birim sistemi seçimi (Birimler menüsü) yalnız arayüz tercihidir: `WorkbenchSettings.extra["units"]`; son projeler
  `extra["recent"]`. Çekirdekte birim dönüştürme yok.
- Parametre birimi düzenlemesi için çekirdekte ayrı API yok; UI alanı doğrudan yazar ve `parameters` olayı yayar.
- `main(argv)`: ilk öğe program adıysa atılır; `.wbpz` argümanı arşivin yanındaki `<ad>/` dizinine açılır.

## QA turu (bağımsız doğrulama)
- `tests/qa_scenarios.py`: SPEC §5'in 15 yöntemini gerçek UI nesneleriyle (MainWindow, sahne bırakma bölgeleri +
  QDropEvent, sağ tık QAction'ları, fare sürükleme, araç çubuğu eylemleri) uçtan uca dener. Açıkça çalıştırılır:
  `QT_QPA_PLATFORM=offscreen python -m pytest tests/qa_scenarios.py -q` (`pytest tests` yalnız `test_*.py` toplar).
- `tests/test_qa_regressions.py`: bu turda düzeltilen hataların regresyon testleri (araç çıktısı cp1254 çözümü, iptalde
  boru-kilitlenmesi, `@files/` göreli yol dönüşümü `/` ve sürücü harfi büyük/küçük, cp1254 konsolda `-B` çökmesi).
- Geometri hücresi sahte motorla bile `pcad` ayarı (kaynak dosya adı) ister; yoksa UNFULFILLED ("?") kalır (ANSYS'te boş
  Geometri hücresi gibi). Betiklerde `wb.set_cell_settings(<A1>, {"pcad": "x.pcad"})` gerekir.

## Gömülü bileşenler ve projeye ait geometri (2026-11-28)
- Uygulama kökü = `run_workbench.py` klasörü (`settings.app_root()`, testlerde `MTAGWB_APP_ROOT`). Varsayılan
  `persistcad_dir / mesher_dir / solver_dir` = `<kök>/bilesenler/{persistcad,polymesher,oscar}` (varsa; yoksa eski
  Downloads yolları). `WorkbenchSettings.migrate()` (yüklemede) ve `base.tool_setting` boş, eski varsayılan
  (herhangi bir kullanıcı adı) ya da artık var olmayan `.../bilesenler/<ad>` değerlerini gömülü klasöre çevirir;
  başka yollara dokunmaz. `mesher_python` varsayılanı boş (otomatik); eski `.venv` varsayılanı boşa çevrilir.
- persistCAD exe arama: `<dir>/bin`, `build-clang64/bin`, `build/bin`, `<dir>`. `_env` MSYS2 `clang64|ucrt64/bin`'i
  PATH'e ekler; Windows'ta bulunamaz ve exe yanında `Qt6Core.dll` yoksa `EngineError`.
- Geometri belgesi projeye aittir: `pcad_owned=True`, `pcad` = hücre dizinindeki `geometri.pcad` (şablon
  `engines/templates/bos.pcad`) ya da İçe Aktar ile kopyalanan dosya. dp0'da doğrudan kullanılır (`model.pcad`
  çalışma kopyası yalnız eski dış belgeler ve DP dizinleri için). Tasarımcı `--set`'i yalnız belgedekinden farklı
  değerler için alır.
- `edit` belgenin mtime_ns/boyutunu ve içerik özetini `.pcad_edit_stamp.json`'a yazar (silme: `end_edit`);
  `collect_edit` damga değiştiyse ya da DESIGNLOOP_SAVE_TO yazıldıysa ve İÇERİK değiştiyse ayar döndürür, yoksa None. `CellEngine.auto_update_after_edit=True` olan motorda
  denetleyici ayarları uygular, açığa çıkarılmış giriş parametrelerini belgedeki değerlere eşitler
  (`_sync_parameters`) ve hücreyi arka planda günceller (güncelleme sürüyorsa kuyruğa alır). Güncelleme sürerken
  kapanan yazılımın sonucu güncelleme bitince alınır.
- Düzenleme sonucunun benimsenmesi (2026-12-01): `CellEngine.edit_outcome(ctx, new) -> EditOutcome | None`
  (`engines/base.py`), `edit_settings_changed(ctx, new)` (varsayılan: `edit_volatile_keys` / `settings_exclude`
  dışındaki anahtarların eşitliği) ve `Project.adopt_cell_result(uid, settings, outputs, out_params, message)` (motor
  çalıştırmadan hücre GÜNCEL; alt hücreler ≥ REFRESH, DP0 dışı DP'ler `update`). Denetleyici `_collect`:
  `EditOutcome.adopt` -> önce `_sync_parameters`, sonra `adopt_cell_result` (aynı `edit_result_key` + ayar
  değişmedi + güncel -> hiçbir şey); `adopt=False` -> ayarlar değiştiyse `set_cell_settings`, değişmediyse
  `mark_update` ise `mark_changed`; otomatik güncelleme yok. Sonuç yoksa ve ayarlar anlamca aynıysa durum değişmez.
  polyMesher: `live_collect`, `.pm_edit_stamp.json` (proje/kayıt dosya damgaları, açılış ayar özeti, STEP SHA-256,
  GUI ağ damgası); benimseme GUI proje dosyasındaki `workflow` kaydından (görev durumu, ağ parmak izi = GUI
  `_fingerprint('volume')`, `polyMesh/faces` boyut/mtime) + `<gui>/foamCase/polyMesher_kayit.json` (`sonuc`,
  `girdi.sha256`). Açılışta son GUI durumu aynı cfg'yi veriyorsa AYNEN yazılır, workflow taşınır (proje taşındıysa
  parmak izi yeni geometri yoluna çevrilir). persistCAD: `live_collect`; `collect_edit` belge içerik özeti
  (`json_content_sha256`) değişmediyse None; `update` çıktısında `pcad_sha`.
- Denetleyici: `create_geometry_document`, `import_geometry`, `cell_folder`, `open_cell_folder`. Hücre menüsü:
  `act_import_geometry` ("Geometri İçe Aktar (.pcad)…"), `act_open_folder` ("Dosya Konumunu Aç").
- polyMesher arayüz Python'u: ayar > Workbench ortamı (PyQt5+vtk `find_spec`) > `<mesher_dir>/.venv` >
  `~/Downloads/Claude_Mesher_BL/.venv` > EngineError. GUI ortamına `QT_API=pyqt5`. FoamStudio: ayar > `<solver_dir>`
  ortamları > Workbench ortamı (PySide6+vtk+pyvista) > OSCAR_v2106 / OSCAR Setup > FoamStudio.exe.

## Tasarım Araçları / Swirler Designer (2026-11-29)
Ayrıntı: `docs/SWIRLER_ENTEGRASYON.md` "Notlar — Workbench". Çekirdek eklemeleri: `CellType.SWIRLER_DESIGN`,
`GROUP_TOOLS`, `CellTypeInfo.self_contained`, `SystemTemplate.feeds_on_drop` + `valid_drop_targets()["feed"]`,
`Project.settings`, motor kancası `init_cell(project, cell)` (`add_system` sonrası), denetleyicide `live_collect`
/ `edit_changed` / `end_edit` / `settings_exclude` motor öznitelikleri, `transfer_from_new(..., pos=)`.
WorkbenchSettings: `swirler_dir`, `swirler_python`.

## İsterler sistemi (2026-11-29)
Ayrıntı: `docs/ISTERLER.md` "Notlar — Workbench". Çekirdek: `CellType.REQUIREMENTS`, şablon `requirements`
(`GROUP_TOOLS`, dizin `REQ`, `feeds_on_drop`), `CONNECTION_RULES[REQUIREMENTS] = {SWIRLER_DESIGN}`,
`REQUIREMENT_CONSUMERS`; `Parameter.role` (`"requirement"`; kayıtta yalnız doluysa yazılır); yeni modül
`core/requirements.py` (kayıt, katalog, araç değerleri, durum, kısıtlar, CSV/XLSX, uygunluk raporu);
`Project.set_requirement / add_requirement / remove_requirement / set_requirements / requirements /
requirements_report`; `_after_structure` sonunda `requirements.sync_links`; Updater `_run` sonunda
`requirements.after_run`; DX optimizasyon ayarı `requirements_as_constraints` (varsayılan True), kısıtlarda `req_id`,
`start` olayında ve status.json'da `requirements: {n, ids}`. Motor: `engines/requirements_engine.py` (gerçek ve sahte
kayıtta aynı).
