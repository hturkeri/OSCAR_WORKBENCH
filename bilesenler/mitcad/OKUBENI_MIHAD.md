# MitCad (MiHAD kopyası)

Bu klasör [github.com/mitcad/Mitcad](https://github.com/mitcad/Mitcad) deposunun **0.100.0** sürümünün
(commit `f4765105`, MIT lisansı, `LICENSE`) kaynak kopyasıdır. Değiştirilmemiş kopya ayrı bir commit'tir; MiHAD
eklemeleri onun üzerindedir, `git diff <o commit> -- bilesenler/mitcad` ile tam olarak görülür. MitCad'in kendi
kuralları (`CLAUDE.md`, `docs/development.md`) bu klasörde de geçerlidir: kod, yorum ve arayüz metinleri İngilizce.

## MiHAD eklemeleri

### 1. Yüz adlandırılmış seçimleri (SpaceClaim "Named Selection" karşılığı)

MitCad'in Seçim Kümeleri (Selection Sets) artık **yüz** de tutar:

- Görünümde bir ya da birkaç yüz seç, sağ tık > **Create Selection Set**; Browser'daki *Selection Sets*
  klasöründe kümenin adını değiştir (ör. `inlet`, `outlet`, `wall_swirler`). Var olan kümeye yüz eklemek /
  çıkarmak için kümenin satır menüsü.
- Yüz, **topolojik adıyla** (`F2:end`, `F4:side(c1[...])` gibi) saklanır, yüz numarasıyla değil. Sonraki CAD
  işlemleri (parametre değişikliği, uzatma, kesme, delik, kenar yuvarlatma, desen, gövde birleştirme...)
  sonrasında ad aynı yüzde kalır; bir işlem yüzü böldüyse bütün parçalar adı taşır, yüz tamamen yok olduysa
  üye "etkin değil" görünür ve geri gelince yeniden çözülür. Tasarım dosyası (`.mitcad`) kümeleri saklar.
- **STEP dışa aktarımı** her kümedeki yüzlere kümenin adını yazar: `ADVANCED_FACE('inlet', ...)`. Bir yüz birden
  çok kümedeyse ilk kümenin adı yazılır. Yüz kümesi olmayan tasarımın STEP'i eskisiyle aynıdır. IGES ve ağ
  biçimleri adları yazmaz. STEP içe aktarımı bu adları seçim kümesi olarak geri okur.
- **0.81 (G1, *Named Faces*) ile uyum:** eski tasarımlardaki `named_faces` listesi açılışta seçim kümelerine çevrilir
  ve kaydederken dosyaya yine yazılır; betikler listeyi okuyup düzenleyebilir (dosyada ikisi de varsa `named_faces`
  geçerlidir). `name_faces`, `rename_named_face`, `delete_named_face`, `clear_named_faces` komutları, `named_faces`
  sorgusu, `report` ve STEP `export` yanıtlarındaki `named_faces` alanı eskisi gibi çalışır. `name_faces` yüzü öteki
  kümelerden alır: bir yüzün tek adı olur. Kod: `core/model/src/document/named_faces.rs`,
  `core/model-api/src/named_faces.rs`. Belge: `core/model-api/src/reference/mihad-additions.md` > *Named faces*.

Kod: `core/model/src/document/selection_sets.rs` (yüz üyesi), `core/model/src/exchange/face_names.rs`
(dışa aktarımda yüz adı), `geometry/io/src/xcaf.cpp` `add_face_names` + `step.cpp` (`WriteSubshapeNames`),
arayüz `app/browser/SelectionSets.*`, `BrowserController.cpp`, `BrowserPanel.cpp`.
Belge: `core/model-api/src/reference/mihad-additions.md` > *Named faces*.

### 2. Yüz gizle / gizlenen yüzleri göster

- Görünümde yüz(ler) seç, sağ tık > **Hide > Hide Face** (ya da *Hide n Faces*). Gövde bozulmaz, yalnız görünüm
  o yüzleri çizmez; arkasındaki iç yüzler görünür ve seçilebilir.
- Görünümde sağ tık > **Show Hidden Faces** gizlenen bütün yüzleri geri getirir. Başka bir tasarım açılınca
  gizleme sıfırlanır.

Kod: `app/OcctViewer.cpp` (`hideFaces`, `showHiddenFaces`, `updateVisiblePart`), `app/MainWindowContextMenu.cpp`.

### 3. Workbench'ten açılınca Kaydet hep etkin

MitCad, kaydedilmemiş değişiklik yokken Kaydet'i kapatır ("no unsaved changes"). Workbench Geometri hücresi MitCad'i
`MITCAD_WORKBENCH_SAVE=1` ortam değişkeniyle açar; bu derlemede Kaydet o zaman da etkindir ve tasarımı dosyasına
yazar (Workbench dosyayı izler). Kod: `app/files/MainWindowFiles.cpp` (`workbenchSave`, `runs.saveEnabled`).
Windows derlemesi gerektirir; eski derlemede Workbench yine de açılan tasarımı canlı bağlantıyla alır (aşağıda).

### 4. SpaceClaim belgesi açma (.scdoc, .scdocx, .dsco)

Dosya > Aç / İçe Aktar ve `import_file` komutu SpaceClaim belgesini SpaceClaim kurulu olmadan okur. Gövdeler
(adları, gövde ve yüz renkleriyle), bileşenler (kopya yerleşimleriyle) ve adlandırılmış seçimler gelir; yüz
seçimleri MitCad seçim kümesi olur, böylece `inlet`, `outlet` gibi adlar STEP'e de yazılır (1. madde). SpaceClaim
dosyasında işlem geçmişi yoktur; gövdeler MitCad'de ölçüsüz (temel gövde) gelir. Eskizler, kirişler, ölçüler,
montaj koşulları, malzemeler ve gizlilik durumu okunmaz; "lightweight" belgelerin gövdeleri dosyada tam olmadığı
için uyarıyla atlanır.

Kod: `core/scdoc` (paket), `core/scxt` (.scdocx gövdeleri), `core/asm` (.scdoc gövdeleri),
`core/ffi-kernel/src/kernel/scdoc.rs`, `core/model/src/exchange/design_import.rs`. Biçim notları: `core/scdoc/README.md`.

### 5. STEP'ten parametrik geometri (Make Parametric)

**Solid › Modify › Make Parametric** (`solid.make_parametric`; komut satırı `mitcad-cli import-parametric dosya.step
--save tasarim.mitcad --report rapor.json`; model komutları `import_parametric`, `make_parametric`) STEP'ten gelen
geçmişsiz gövdeleri ölçülü eskiz, özellik ve adlı parametre olarak yeniden kurar. Ters akışlı yanma odası için
yazıldı: liner ve delik sıraları (radyal, eksenel, eğik), kubbe, deflector, radyal ve eksenel swirler kanatları,
kanatlı diffuser, gövde, dönüş kanalı; tam halka ya da sektör; kenar yuvarlatmaları.

- Parametre adları `<gövde>_<sıra>_<değer>`: `Liner_Hole1_D` (çap), `Liner_Hole1_N` (adet), `Swirler_Vane1_T` (kanat kalınlığı).
- Yeni özellik türleri: pah (`_Chamfer`), kaynak dikişi (`bead`), dış hat boyunca tekrarlayan oluk / kaburga / diş
  tek adetle (`_Groove_N`, `_Rib_N`, `_Tooth_N`), dalgalı bant (`_Wave_N`), itilmiş taban üzerinde doğrusal delik
  sıraları ve ızgara, kesişen delikler. Akış hacmi (yanma odasının akışkanı) için iki ad: `_Jet<n>` iki duvar
  arasındaki yuvarlak çubuk, yani duvardaki deliğin içindeki akışkan (`_D`, `_N`, `_X`, `_Angle`); `_Group<n>`
  (`turned group`) kendi ekseni etrafında dönel, içinden bir sıra eksik geçit, yani swirler kanalının akışkanı
  (`…_Group1_Vane1_N` kanat adedi, `…_T` kalınlık). Gruplu gövde her zaman iki gövdenin boolean işlemiyle denetlenir.
- Sektör gövdesi (halkanın bir dilimi) `<gövde>_Sectors` alır; ekseni etrafındaki sıra `…_N_Sector` (dilimdeki adet)
  ile sürülür, `…_N = …_N_Sector * <gövde>_Sectors`. Diğer yeni adlar: `_Ring_N` (duvar boyunca delik halkaları),
  `_Margin` / `_Span` (itilmiş tabanda ortalanmış sıra), `_Twist_Hub`, `_Twist_Tip`, `_Chord_Hub`, `_Chord_Tip`,
  `_Thickness` (burulmuş kanat, loft), `_Chord` (kanat profili), `…_Arc<n>` (başka bir yuvarlatmanın üzerinden geçtiği
  dönel dış hat yayı, yuvarlatma özelliği olarak). Rapor her yarıçap için kaç kenarın geri geldiğini, kaçının keskin
  kaldığını nedeniyle yazar; grup satırının altında grubun sıraları (`groups[]`) listelenir.
- Yapılmayanlar raporda not olarak yazılır: desenli grup üzerinde çok kenarlı yuvarlatmalar keskin kalabilir
  ("stay sharp"), serbest biçimli kanatlar ölçüyle sürülmez. Tam liste: `core/recognize/README.md`, "What it does not make".
- Tanınmayan malzeme kaybolmaz: düz katı olarak eklenir ve raporda yazılır; %1'den fazla fark eden gövde içe
  aktarıldığı gibi kalır, nedeni yazılır. Eksik malzeme düz katı olarak eklenemezse içe aktarılan gövde yanında durur.
- Her gövde içe aktarılanla hacim farkı üzerinden karşılaştırılır (`difference`).
- Kod: `core/recognize` (yöntem README'sinde), `core/ffi-imports/src/parametric.rs`, `app/files/MainWindowParametric.cpp`.
  `combine` özelliğine `tool_features` eklendi: birleştirme bir desenin bütün kopyalarını izler, kanat adedi
  sonradan değiştirilebilir.
- Süre: dönüştürme model işçisinde iş olarak koşar; ilerleme penceresi gövdeyi, aşamayı ve geçen süreyi gösterir
  (`Liner_Outer: looking for its features, 42 of 600 s (3 of 12)`), İptal tasarımı olduğu gibi bırakır. Pencerede
  süre sınırı 600 s'dir (`MITCAD_MAKE_PARAMETRIC_SECONDS` ile değişir, 0 sınırsız); komut satırında `--seconds <s>`
  (tüm dönüştürme) ve `--body-seconds <s>` (tek gövde), model komutunda `seconds`, `body_seconds`. Süre dolunca
  gövde o ana dek tanınanla bitirilir (kalanı düz katı) ya da içe aktarıldığı gibi kalır; rapor bunu gövde gövde
  yazar (`out_of_time`, `budget`, `fallbacks`). `--jobs <n>` (model komutunda `jobs`) çok gövdeli dosyada gövdeleri
  n belgede yan yana planlar; özellikler tek belgede kurulur. Süre verilmezse iki sabit sınır geçerlidir:
  yuvarlatmaların sökülmesi ilk denemeden 40 s sonra biter, 150 s'den sonra yeni yuvarlatma başlatılmaz.
- Tek başına araç `mitcad-recognize`, aynı işi `mitcad-cli mcp` üzerinden yapar (aynı `--seconds`,
  `--body-seconds`, `--jobs`; ilerlemeyi hata çıkışına yazar, `--quiet` susturur).
- Sınama: `core.recognize`, `cli.parametric`.

### 6. Sol tuşla sürükleyince görüntü döner

- Görünümde **sol tuş + sürükleme** görüntüyü döndürür (model üstünde de boşlukta da). Sol tık yine seçer;
  4 pikselden kısa hareket tık sayılır, görüntü oynamaz.
- Pencereyle seçim: **Shift (ya da Ctrl) + sol sürükleme**. Orta tuş kaydırır, tekerlek yakınlaştırır.
- Eklemleriyle hareket edebilen bileşen sol sürüklemeyle yine taşınır; hareket edemeyen gövdede sürükleme artık
  görüntüyü döndürür. Eskizde sol tuş eskizindir (çizim, nokta sürükleme).
- Windows ve Linux'ta varsayılandır; eski ayarda kayıtlı "Middle pans" bir kez buna geçer. Eski davranış:
  Tools > Preferences > Navigation > Mouse mapping > *Middle pans, Shift + middle orbits*. Özel tabloda (*Custom*)
  *Left drag* satırı da artık seçilebilir.

Kod: `app/view/Navigation.hpp` (`LeftOrbit`, `leftOrbitByDefault`), `app/OcctViewer.cpp` (`m_leftNavigation`),
`app/view/ViewController.cpp`. Test: `app/tests/navigation_settings.cpp`. Upstream UI betikleri düz sol sürüklemeyle
pencere seçimi yaptığı için `MITCAD_TEST_INPUT` altında varsayılan eskisi gibi kalır.

### 7. Kurulum exe'si

Kurulum exe'si (`cmake/Packaging.cmake`, `packaging/windows`) varsayılan olarak yalnız geçerli kullanıcıya,
`%LOCALAPPDATA%\Programs\Mitcad` klasörüne kurar ve yönetici izni istemez. Upstream'den farkı: açılıştaki
güncelleme denetimi kapalı başlar (`MitcadUpdateCheckOff`), çünkü denetim upstream sürümünü önerir ve o sürümde bu
dosyadaki eklemeler yoktur. Kullanıcının var olan ayarına dokunmaz; Preferences > Updates'ten açılabilir.

### 8. Yüzey modelleme eklemeleri

- **G3 süreklilik:** Match Surface ve Blend Surface'te G3 (eğriliğin değişimi de aynı); Continuity Analysis G3'ü ayırır.
- **Edit Surface, Refit Surface:** yüzün denetim noktalarını taşıma; yüzü verilen derece ve parça sayısıyla yeniden
  kurma (aşağıdaki geçiş notuna bakın).
- **Budanmış yüzlerde Match ve Fair**, kenar boyunca yasayla (law) değişen Ruled Surface, **Variable Offset**, **Section Surface**.
- **Face Blend** (yuvarlanan bilye ile yüz yuvarlatma), **Deform Body** (bütün gövdeyi biçimlendirme).
- **Loft uçları:** Surface Loft'un uçları kenar zincirinin yanındaki yüzü teğet ya da eğrilikçe sürdürür.
- **İnceleme:** Highlight Lines, Section Curvature, Surface Deviation (sapma haritası).
- Taramaya serbest biçimli yüzey oturtma (`mesh_fit_surface`, `freeform`), yüzey gövdesinin katıyla kesilmesi, Thicken
  düzeltmeleri.

Belge: `core/model-api/src/reference/mihad-additions.md`, `docs/user-guide/mihad-additions.md`,
`app/command-notes/mihad-additions.md`.

## 0.86.0'dan 0.100.0'a geçişte değişenler

- **Refit Surface:** MiHAD'ın *Rebuild Surface* komutu artık *Refit Surface* (`refit_surface`) adını taşır, çünkü upstream
  0.100 kendi *Rebuild Surface* komutunu aynı adla (`rebuild_surface`) getirdi. İkisi de menüdedir. Eski tasarım
  dosyalarındaki ve betiklerdeki `rebuild_surface` kaydı açılışta `refit_surface` olarak okunur.
- **Boundary Surface ağının kenar sürekliliği:** önce upstream'in yöntemi denenir. O yöntem yüzeyi kuramazsa ya da sınırları
  (0,001 mm, 0,05°, eğrilikte %1) tutturamazsa bizim yöntemimiz devreye girer (`geometry/src/even_network.cpp`,
  `network_borders.cpp`). Böylece kapalı eğriler ve dalgalı açıklıklar yeni sürümde de dolar.
- **Belgeler** yeni düzene taşındı: `commands.md` yerine `core/model-api/src/reference/` altındaki konu dosyaları.
- Upstream 0.100 `.sldprt`, `.sldasm`, `.x_t`, `.x_b`, `.par`, `.psm`, `.asm` dosyalarını da açar. Upstream'in okuyucusu
  `core/xt`, bizim SpaceClaim için yazdığımız okuyucu `core/scxt` klasöründedir.

## Workbench ve polyMesher

Workbench **Geometri (MitCad)** hücresinde çift tık MitCad'i hücrenin `geometri.mitcad` belgesiyle açar. Workbench
MitCad'in yerel MCP dinleyicisine bağlanır (`workbench/engines/mitcad_live.py`, `document_list` / `document_save`):
pencerede başka bir tasarım açılırsa (Dosya > Aç) içeriği hücre belgesine kopyalanır ve kullanıcı onu her
kaydettiğinde yeniden alınır; STEP / IGES gibi içe aktarılmış, hiç kaydedilmemiş tasarım önce hücre klasörüne
kaydettirilir. Hücre belgesi değişince geometri otomatik güncellenir (STEP + adlı yüzler) ve alt Ağ (polyMesher)
hücresine aktarılır; hücre ayarı `auto_mesh_after_edit: true` ise ağ da üretilir.

Workbench'te **Dış Veri** hücresine bir `.mitcad` dosyası verilir. Güncellemede Workbench arayüzsüz

    mitcad-cli run betik.json --open tasarim.mitcad --query sorgu.json cevap.json

çalıştırır: `geometry.step` (yüz adlarıyla) ve yüz seçim kümelerinin listesi (`named_selections`) çıkar. Bağlı
polyMesher hücresi bu adları yama (patch) adı olarak kullanır (`workbench/engines/mitcad_cad.py`,
`external_data.py`). `mitcad-cli` yolu: Seçenekler > Ek seçenekler `{"mitcad_cli": "...\\mitcad-cli.exe"}`,
`MTAGWB_MITCAD_CLI` ortam değişkeni ya da bu klasörde (`uygulama/`, `bin/` ...) derlenmiş `mitcad-cli.exe`.

## Derleme

MitCad'in kendi talimatları: `README.md` ve `docs/development.md` (Windows: `tools/dev-env/setup-windows.ps1`,
sonra CMake `dev` ön ayarı; Rust 1.99, OCCT 8.0.1 vcpkg ile, Qt 6.12).

Bu sürüm (0.100.0 + MiHAD ekleri) Linux'ta bulutta derlendi: OCCT 8.0.1 kaynaktan 935 yamasıyla, sonra
`mitcad-cli`, geometri testleri, pencere (`mitcad`) ve `test_app`. Render işçisi (Cycles) bulutta derlenmedi, yerine
boş bir parça kondu. Windows derlemesini `.github/workflows/mitcad-windows.yml` GitHub'da yapar; çıktıları
`mitcad_windows` (taşınabilir klasör) ve `mitcad_kurulum` (kurulum exe'si).

- Geometri: `ctest` `geometry` klasöründe (1197 test).
- Rust: `cd core && cargo test -j1 --workspace` (`mitcad-model` derlenirken 7 GB bellek ister; iki tanesi 15 GB'a sığmaz).
- Komut satırı: `ctest -R "^cli\."`; pencere: `ctest -R "^app"` (`QT_QPA_PLATFORM=offscreen` ya da Xvfb).
