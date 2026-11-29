# Bileşen arayüz eksikleri (engines adaptörleri)

Bileşen kaynakları değiştirilmedi; her madde için kodda en iyi geçici çözüm uygulandı.

## persistCAD
1. `persistcad_runner` yalnız `.pcapp` kabul eder (`.pcad` değil). Çözüm: `pc_mkapp in.pcad runner out_base --no-exe --name geometry`
   ile `.pcapp` üretilir. pc_mkapp'in adlandırılmış seçimleri (named selections) taşıyıp taşımadığı doğrulanamadı (kılavuz "Uygulama olarak kaydet" için evet diyor).
2. persistcad.exe'de başsız (headless) "parametre ata + STEP dışa aktar" yok; bu iş runner ile yapılır (`--set`, `--export-step`, `--named-selections`).
3. `DESIGNLOOP_SAVE_TO` kancası kullanılır: edit() ortama `workdir/edit_save.json` verir; `param_values` ve `.pcad` yolu okunur.

## polyMesher
1. v30 `polymesher_gui.py`'de `DESIGNLOOP_SAVE_TO` kancası yok (yalnız v27 `mesher/` içinde var). Yedek: proje json'u ("Projeyi kaydet");
   kayıt dosyası ile proje json'undan yeni olan okunur. Durum biçimi tahmini (`extract_state` toleranslı).
2. (Düzeltildi) cfg'de `label` VAR: `patch <ad> [type <tip>] [faces id...] [label lab...]` (polyMesher.cpp ~1242-1256);
   `label`, `getEntityName(2, tag)` STEP yüz adıyla ALT DİZE eşleşmesidir (~8460), satırlar sırayla uygulanır (sonraki ezer),
   eşleşmeyen yüzler `defaultPatch`. Motor varsayılan olarak `patch <ad> type <tip> label <ad>` yazar (ad uzunluğuna göre artan
   sırada; alt dize çakışmasında günlüğe uyarı). `--list` yalnız BBOX/doğrulama için kullanılır; `patch_mode="faces"` eski
   FACE-numarası yolunu verir. `--list` çıktı biçiminin `--tessellate` ile aynı olduğu varsayıldı.
3. Kullanıcı mesher GUI'sinde "Projeyi kaydet"e basmalıdır.

## FoamStudio / OSCAR
1. Başvuru solver kopyasında `foamstudio/fgmengine` yok (paketlemede eşitleniyor); testlerde yalnız içe aktarma için taslak kullanılır.
2. FoamStudio yama alanları pyvista (CaseData) ister; yerine `pmgui.foam_binary` ile alan okunur.
3. Çözücü çıktısı `SolverLogParser` ile ayrıştırılır; `reconstructPar`/`mapFields` hataları uyarı olarak geçilir.

## Çekirdek varsayımları (core sahibi doğrulasın)
- `WorkbenchSettings`'te `foam_root` ve `paraview_exe` alanları yok: motorlar bunları `settings.extra[...]` (ya da env
  `MTAGWB_FOAM_ROOT` / `MTAGWB_PARAVIEW_EXE`) üzerinden okur; alan eklenince `getattr` ile otomatik alınır.
- DX: çekirdek DOE/Opt hücrelerini kendisi yürütür (`dx.run_doe(project, updater, cell_uid)`); `doe`/`direct_opt`
  motorları yer tutucudur (çağrılırsa `project.run_doe/run_optimization(uid)`'e yönlendirir, yoksa açıklayıcı hata).

## 2026-11-28 — boru denemesinde bulunanlar

### persistCAD: Extrude'un `.end` yüzüne verilen ad STEP'e yazılmıyor (HATA)
Düz uzatmada (BRepPrimAPI_MakePrism) `Extrude1.start` ile `Extrude1.end` aynı TShape'i paylaşır, yalnız Location farklıdır.
`exportSTEPNamed` (src/model/NamedSelections.cpp) bu yüzü XCAF alt şekli olarak adlandıramıyor: `--named-selections`
"ok" derken STEP'te `.end` yüzünün adı boş (`ADVANCED_FACE('',...)`), `.start` ve `.side` adlı. Tek bir `outlet` seçimiyle de
aynı. Öneri: dışa aktarmadan önce gövdeyi `BRepBuilderAPI_Copy` ile kopyalayıp ad eşlemesini kopya geçmişiyle taşımak ya da
Regen'de prizma sonucunu kopyalamak. Geçici yol: akış hacmini Revolve ile kurmak (boru örneği böyle; üç yüz de adlı yazılıyor).

### polyMesher/Gmsh STEP yüz adlarını okumuyor
Gmsh 4.15 `occ.importShapes` gövde adını (`Shapes/AkisHacmi`) alıyor, yüz (alt şekil) adlarını almıyor; bu yüzden
`patch <ad> label <ad>` persistCAD STEP'inde hiçbir yüzle eşleşmez. Workbench artık `polyMesher --tessellate` yüz ağını
STEP'teki adlı yüzlerin analitik yüzeyleriyle (düzlem/silindir/koni/küre/torus + sınır kutusu) karşılaştırıp yamaları yüz
numarasıyla yazıyor (`workbench/engines/step_faces.py`). B-spline yüzlü adlı seçimler uyarıyla atlanır.

**Düzeltildi (2026-11-28):** `src/model/Regen.cpp` (Extrude) `BRepPrimAPI_MakePrism(base, vec, Copy=Standard_True, ...)`:
üst yüz artık ayrı TShape; `.end` adı STEP'e yazılıyor. Linux derlemesinde doğrulandı: boru (Extrude) inlet/outlet/yan
üçü de adlı; bracket ve model_flange hacimleri değişmedi; test_model (23), test_named_selection (25), test_pull_face (10),
test_pull_upto (11) geçti. Değişiklik `designLoop\components\persistcad` ve `bilesenler\persistcad\src`'de; Windows exe'leri
yeniden derlenmeli (persistcad\scripts\windows\2_derle.bat), sonra `bilesenler\bilesenleri_guncelle.bat`.

### Kenar seçimi sınır bölgesi olmaz
persistCAD'de "Akıllı" seçim filtresiyle kenara tıklanınca adlandırılmış seçim kenar olur (`1 kenar`). Ağ yalnız yüz
seçimlerinden yama üretir; Geometri hücresi artık bu durumda uyarı yazıyor.
