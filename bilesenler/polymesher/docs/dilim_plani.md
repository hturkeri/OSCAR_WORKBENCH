# Dilim planı (1-4): envanterden türetilmiş iş kırılımı

Girdi: `docs/ozellik_envanteri.md` (302 satır: 49 MEVCUT, 88 KISMİ, 147 EKSİK, 18 UYGULANAMAZ), `docs/gui_haritasi.md`, `docs/referans_gozlemleri.md`, `docs/onceki_gorunum/` (önceki görünüm ekran görüntüleri). Satır kimlikleri (örn. 3.42) envanterdendir.

Kısaltmalar: `GUI` = `polymesher_gui.py`, `BE` = `polyMesher.cpp`. Kabul harfleri (a)-(j) şartname bölüm 7'deki kabul listesidir: (a) her etkin düğme gerçek iş yapar; (b) non-orthogonality ve OQ ayrı; (c) histogram seçimi doğru entity; (d) clip sonrası orijinal ID; (e) parametre değişimi bağımlıları doğru kirletir; (f) geçersiz repair commit edilmez; (g) Undo önceki geçerli mesh'i geri getirir; (h) screenshot/rapor doğru revision; (i) 1366x768 ve yüksek DPI'da eylemler ulaşılabilir; (j) mevcut hacim/BL/export regresyonları geçer.

## 0. Diğer ajanlarla sınır (bu planın varsayımları)

| Ajan çalışması | Bu plan ona dokunmaz, yalnız bağımlı olur |
|---|---|
| Dilim 1 GUI kabuğu: tema (ThemeTokens), yerleşim, viewer tercihleri, enable/disable kuralları | 1.1-1.5, 1.10-1.21, 1.32, 3.1-3.7, 3.11 kapsamı. Aşağıda Dilim 1 yalnız bunların DIŞINDA kalan işleri listeler. Çakışma riski: aynı `_build_ui` ve `STYLE` bölgesi, birleştirmede çatışır; çalışma sırası: önce onların kabuğu, sonra bu planın WP1.x işleri. |
| `pmgui/quality.py`: metrik çekirdeği (registry + hesaplayıcılar) | 4.40-4.41, 4.26-4.39, 6.1-6.6 kapsamı. Bu plan: veri yükleme, kapsam, diyalog, histogram, seçim, rapor ve doğrulama fixture'larını bağlar. |
| `pmgui/revisions.py`: mesh revision deposu | 2.52, 5.40, 7.37. Dilim 3-4 revision'ı kullanır; kendi ikinci deposunu yazmaz. |

İki değerlendirici riski (0.6): C++ `BE checkQuality` ve Python `pmgui/quality.py`. Çözüm: Python taraf "tek gerçek kaynak" olur; C++ yalnız üretim içi onarım için kalır; her ikisi aynı fixture üzerinde non-orthogonality ve OpenFOAM skewness için karşılaştırılır (WP2.8).

## 1. Motorda karşılığı OLMAYAN Fluent özellikleri (arayüzde "desteklenmiyor" gösterilecek, sahte uygulama yok)

| Özellik | Gerekçe (kanıt) | Arayüz davranışı |
|---|---|---|
| Fault-tolerant meshing | `BE main`: STEP'te hazır katı yoksa hata ("contains no solid"); onarım/sızdırmazlık motoru yok | İş akışı seçiminde pasif seçenek + açıklama (2.1, 2.2, 2.54) |
| Poly-hexcore, Hexcore, CutCell, Rapid Octree, Tet, Auto Mesh, Thin Volume, Pyramids, Non Conformals | Yalnız "polyhedra" dolgusu (`GUI cb_fill`) | Fill listesinde yalnız polyhedra; Mesh menüsünde ilgili öğeler pasif + neden |
| Enhanced quality (meshing seçeneği), özel remeshing seçenekleri | Motorda yok | Pasif + neden |
| Enclose Fluid Regions (capping) | Capping motoru yok | Görev gösterilmez ya da pasif |
| Create/Update Regions, çoklu hücre bölgesi | Tek `fluid` zonu (`BE writeFluent` 3913), OpenFOAM'da cellZone yok | Tek bölge bilgisi; Diagnostics Scope'ta "Cell Zones: 1" |
| Tet Improve (2<->3, 4<->4 swap, variational/skewness smoothing, sliver araçları) | Çıktı poly; ara tet ağı Gmsh içinde, dışarı verilmiyor | Pasif; eşlenebilen karşılık Volume Improve (poly nokta taşıma) |
| Cavity Remesh | Yerel poly yeniden ağlama yok | Pasif |
| Node insertion, edge split | Yok (`BE collapseTinyBadFaces` yalnız çöker) | Pasif |
| Improve Surface Mesh (face limit, angle, collapse limit) | Yüzey ağı Gmsh çıktısı; ayrı iyileştirme motoru yok | Surface Improve görevi: yalnız yüzey kalitesi tanılaması; iyileştirme pasif |
| Yüzey proximity boyutlandırma | Yalnız BL boşluk sınırı (`layerGapFactor`) | Surface panelinde seçenek yok / pasif |
| Auto Node Move: sınır düğümlerini yüzeye yaslı kaydırma, Dihedral Angle, Cell Zones, Improve Warp (dörtgen) | Sınır düğümleri sabit (`BE optimizeQuality` 2427-2430) | Seçenek pasif + "sınır sabit" notu |
| Cross Intersections, Stair-Step Locations, Exposed Quads, Modified Centroid (yalnız DOC'ta) | 2023 R1 canlı listede yok; motorda anlamı yok | Listeye alınmaz |
| Display Options: point symbol, animation option, double buffering, display timeout, colormap alignment, hidden surface removal yöntemi | VTK/ürün karşılığı yok ya da anlamsız | Gösterilmez ya da "desteklenmiyor" |
| Fluent `.msh.h5` yazma | Yazıcı yok (yalnız ASCII `.msh`) | Dışa aktarma listesinde yok |

Not: DOC (2024 R2) bazı öğeleri 2023 R1'de olmayabilir; yukarıdaki liste canlı GUI gözlemlerine (01-15) dayanır.

## 2. Dilim 1: GUI kabuğunun kalanı (tema/yerleşim/tercih/enable-disable dışı)

Hedef: arayüz Türkçe, ulaşılabilir, ekran görüntüsü alınabilir, viewer araçları tamamlanmış.

| WP | İş | Dosya/sınıf | Envanter | Efor |
|---|---|---|---|---|
| 1.1 | Metin kaynakları: tüm arayüz metinleri `pmgui/strings_tr.py` (TR + parantezde EN terim); `tr()` sarmalayıcısı | `GUI` tüm `_panel_*`, `_build_ui`, `TASKS`, ipuçları | 1.33, 1.34 | M |
| 1.2 | Görev durumu modeli: `TaskState` enum {todo, running, done, stale, failed, blocked} + simge+metin+ipucu | `GUI _refresh_tasks`, `_mark`, `_proc_finished` | 1.27-1.31 | M |
| 1.3 | "Desteklenmiyor" kaydı: `UNSUPPORTED` sözlüğü (bölüm 1 tablosu) + pasif öğe üretici (neden tooltip'i) | yeni `pmgui/unsupported.py`; menü/araç oluşturucuları | 2.1, 2.2, 2.54, 2.55, 1.32 | S |
| 1.4 | Viewer araçları: perspektif/ortografik, kamera geçmişi (geri/ileri), hide/isolate/show all, wireframe, global saydamlık, zemin ızgarası, Left-Right ve Uniform arka plan, screenshot (PNG) | `GUI Viewer` (`view`, `set_*`), `vtkWindowToImageFilter` | 3.2, 3.4, 3.9, 3.16, 3.17, 3.19, 3.20, 3.21, 3.27 | L |
| 1.5 | Diagonal gradyan (özel doku) ve yansıma/gölge (opsiyonel, kare süresi eşiğiyle kapanır) | `GUI Viewer` | 3.3, 3.10 | M |
| 1.6 | Çoklu/eğik kesit düzlemi, Show Cut Edges | `GUI clip_*`, `PolyMeshData.select` genelleme | 3.25 | M |
| 1.7 | Klavye odak sırası, erişilebilir adlar, kısayol tablosu | `GUI _build_ui` | 1.35-1.37 | S |
| 1.8 | Özgün logo/ikon seti (SVG, projeye ait) | yeni `assets/` | 1.38 | M |
| 1.9 | Ekran görüntüsü otomasyonu: `ekran_goruntusu_al.py`'ı parametrik hâle getir (öncesi/sonrası aynı karelerle) | `docs/onceki_gorunum/ekran_goruntusu_al.py` | 7.16 | S |
| 1.10 | Birim/geçerlilik: `_spin` yerine `QuantitySpin` (birim soneki + min/max ipucu) | `GUI _spin` 1432 | 1.34 | M |

Bağımlılık: 1.2 -> Dilim 4 (WP4.2); 1.3 -> Dilim 3 pasif menüler. Diğer ajanın kabuğu bitmeden 1.1 ve 1.10 başlatılmaz (aynı satırlar).

Kabul eşlemesi: (a) yeni her etkin düğme gerçek metoda bağlı, pasifler nedenli; (i) 1366x768 ve %125/%150'de ekran görüntüsü (önce-görünümlerle karşılaştırılır; mevcut: yatay kaydırma, ekran dışı Volume düğmesi); (j) `ekran_goruntusu_al.py` swirler akışı "mesh valid" sonucuyla bitiyor (regresyon kapısı).

Riskler: (1) `STYLE` ve `_build_ui` iki ajanın ortak yüzeyi; (2) VTK 9.7'de `SetGradientMode` var, ama `run.bat` pip'ten en yeni `vtk` kuruyor, sürüm farkı olabilir; sürüm denetimi + geri dönüş (dikey gradyan); (3) Windows %125/%150 testi bu ortamda yalnız `QT_SCALE_FACTOR` ile benzetildi, gerçek Windows DPI'ı doğrulanamadı.

## 3. Dilim 2: kalite ölçümü, histogram, ID bağlantılı seçim

Karar: değerlendirme Python'da (numpy) `PolyMeshData` üzerinde yapılır (backend ağı diskten okuyamıyor, 5.44). Böylece "Evaluate Quality" üretim hattından bağımsız ve her mesh revision'ı için çalışır.

| WP | İş | Dosya/sınıf | Envanter | Efor |
|---|---|---|---|---|
| 2.1 | Mesh yükleme/bağlantı doğrulama: `PolyMeshData`'yı `pmgui/meshio.py`'a taşı, hücre başına yüz listesi, hücre merkezi/hacmi doğru (şu an yüz merkezi ortalaması), bbox, birim (`to_cad_units`) | `GUI PolyMeshData` | 6.4, 4.42 | M |
| 2.2 | Ölçüt hesapları (başka ajan çekirdeği) + bağlama: ölçü -> girdi alanı (hücre/yüz), hücre türü ayrımı (poly/prizma/tet), N/A gerekçesi | `pmgui/quality.py`, `pmgui/metrics_ui.py` | 4.26-4.41, 6.1-6.6 | M |
| 2.3 | Kapsam modeli: object/face zone (patch'ler = `PolyMeshData.patches`), cell zone (tek `fluid`), Summary; kapsam sayıları | `pmgui/scope.py` | 4.5, 4.6 | M |
| 2.4 | Diagnostics Tools penceresi: Scope, Issue, Measure, Compute, Average/Min/Max, Auto Set Range, In Range/Set Min/Set Max, Mark, Total, küme gezinme (First/Previous/Next, Count, List, Ignore, Restore), Graphics Selection, Draw, Histogram, Close, Help. Yalnız hesaplanabilen Issue'lar etkin: Face Quality, Cell Quality, Domain Extents (bbox), Isolated Cells (bağlantı), Invalid Normals (yüz piramidi); Free Faces/Multi Faces (sınır/iç yüz topolojisi, hesaplanabilir); Self Intersections, Self Proximity, Point Contacts: önce "desteklenmiyor", sonra Dilim 3'te yüzey için | `pmgui/diagnostics.py` | 4.3, 4.7-4.25 | L |
| 2.5 | Mesh > Quality menüsü: Evaluate Surface Quality (`surface.vtk` üçgenleri: skewness, en-boy, alan), Evaluate Volume Quality, Diagnostics Tools; Mesh Check ayrı (topoloji/geometri geçerlilik) | `GUI _build_ui`, `pmgui/meshcheck.py` | 4.1, 4.2, 4.4 | M |
| 2.6 | Histogram bileşeni (Qt çizim): bin toplamı = geçerli örnek sayısı, invalid ayrı sayaç, aralık seçimi (sürükleme) -> seçim kümesi | `pmgui/histogram.py` | 4.51, 4.54, 3.42 | M |
| 2.7 | Viewer'da ID taşıma: `set_polys(..., entity_ids)`; `PolyMeshData.select` `idx` (yüz ID) ve sahip hücre ID'sini saklar; kesitte aynı ID'ler; hücre/yüz seçimi (kutu/çokgen); highlight/isolate/zoom to selection; seçim bilgisi (hücre sayısı, ölçüt, birim, kapsam, revision) | `GUI Viewer.set_polys`, `PolyMeshData.select`, `_redraw`, `_click` | 3.36, 3.37, 3.40-3.43, 3.30 | L |
| 2.8 | Kalite renklendirme + legend (hücre kalitesini kesit yüzlerine/sınır yüzlerine eşle) | `GUI Viewer` (scalar LUT) | 3.22 | M |
| 2.9 | Rapor: count, invalid, min/max/mean, percentile, histogram, eşik dışı, zone özeti, worst ID'ler; JSON + CSV; mesh parmak izi (points/faces/owner/neighbour SHA-256) ve birimler | `pmgui/report.py` | 4.51-4.53 | M |
| 2.10 | Doğrulama fixture'ları (formülü tekrar etmeyen analitik beklentili): ideal/bozulmuş tetra, küp/hexa, warped quad, ters/dejenere hücre, ince prizma + 3 katman, poly, boş mesh, desteklenmeyen ölçüt | `tests/fixtures/*.py`, pytest | 4.45, 4.49, 7.18-7.21, 7.25, 7.26, 7.29 | L |
| 2.11 | Çapraz doğrulama: Python non-orthogonality ve OpenFOAM skewness değerleri ile backend raporu (`nonOrthMax`, `nonOrthAvg`, `skewMax`) aynı mesh'te. Not: backend rapor sayıları RCM yeniden numaralamasından ÖNCEki ağa aittir, ID değil yalnız toplu değer karşılaştırılır | `bench` -> pytest | 4.43, 0.6 | M |
| 2.12 | Fluent referans karşılaştırması: `ref/fluent_poly_bl3_20261118/swirler_poly_bl3.msh.h5` (h5py ile oku, mm) üzerinde bağımsız OQ hesabı; hedef değerler (min 0.2011593, max 0.99999955, mean 0.92297999, histogram sayıları) yalnız kapsam ve formül eşleşince karşılaştırılır, kod içine sabit gömülmez | `tests/test_fluent_ref.py` | 4.55, 4.56 | M |
| 2.13 | Backend rapor ayrıştırma: `lbl_quality` metnini `Quality` benzeri yapıya çevir (yapısal değerler) | `GUI _volume_done` | 4.50 | S |

Bağımlılık: 2.4-2.8 -> 2.1, 2.2, 2.7; 2.12 -> 2.2 (OQ hesaplayıcı) ve Dilim 3'ten bağımsız. `revisions.py` hazır olunca 2.9 rapora `revision_id` eklenir.

Kabul eşlemesi: (b) Diagnostics'te Cell Quality > Orthogonal ve ayrı bir "Non-orthogonality (OpenFOAM, derece)" ölçüsü yan yana; (c) histogram aralığı seçimi -> seçilen hücre ID kümesi == bağımsız `numpy` maskesi (test); (d) kesit sonrası yüz/hücre ID'leri `PolyMeshData` ile birebir (test); (h) rapor ve ekran görüntüsünde `revision_id` ve parmak izi; (j) mevcut `[7] final mesh` raporu ayrıştırması bozulmaz.

Riskler: (1) hücre merkezi ve hacim doğruluğu: mevcut `PolyMeshData.cc` yüz merkezi ortalaması; OQ ve skewness için backend `checkQuality` ile aynı (yüz-piramit tabanlı) hesap gerekir, aksi hâlde sayılar kayar; (2) büyük ağlarda (400k hücre, 600k yüz; swirler 130k hücre) numpy bellek/süre; ölçüm gerekir; (3) Fluent OQ tanımı DOC'ta belirtilmiş, ancak bu çalışmada okunan sayfa özeti formülü vermedi: uygulamadan önce resmi tanım sayfasından doğrulanmalı; Enhanced OQ formülü belirsiz; (4) h5 okuma için Fluent `.msh.h5` düzeni (yüz-hücre bağlantıları) `audit_h5.py` ile çözülebilir ama hücre sırası/yüz yönü doğrulanmalı; (5) viewer ID taşıma `Viewer.set_polys` imzasını değiştirir, `bench/test_view.py` ve `_redraw` etkilenir.

## 4. Dilim 3: iyileştirme (preview/apply/compare/restore)

Önkoşul: Dilim 2 değerlendirici ve `revisions.py`.

Engelleyici mimari boşluk (5.44): backend mevcut bir polyMesh'i okumaz. İki yol: (A) C++ tarafına `--improve <mesh dizini> <cfg>` alt komutu: polyMesh okuyucu (`assemble` ile `PolyMesh` kurar), `optimizeQuality`'yi parametreli çağırır, yeni polyMesh + JSON rapor yazar; (B) Python'da yeniden uygulama. Plan (A)'yı önerir: mevcut, ölçeklenebilir (OpenMP), "güvenilir iyileştirme motoru" (şartname bölüm 7 Dilim 3) o. Bu değişiklik `polyMesher.cpp`'e dokunur; bu belgeyi yazan çalışma buna dokunmaz.

| WP | İş | Dosya/sınıf | Envanter | Efor |
|---|---|---|---|---|
| 3.1 | Backend `--improve` alt komutu: polyMesh okuyucu, `optimizeQuality` parametreleri (iterations, limitler, margin, kapsam = hücre kümesi dosyası), JSON rapor (önce/sonra sayımlar, worst değerler, süre, taşınan nokta sayısı) | `BE main`, yeni `readPolyMesh`, `optimizeQuality` | 5.44, 5.3, 5.12, 5.41 | L |
| 3.2 | Koruma bayrakları: sınır sabit (mevcut), BL noktaları için etiket (katman bilgisi polyMesh'te yok: `pointZones`/yan dosya `layers.json` yazılmalı) | `BE addLayers` çıktısı, `writeOpenFoam` | 5.33, 5.34, 5.35 | L |
| 3.3 | Kabul/ret mantığı: aday revision'ı kabul için ek koşullar: invalid sayısı 0, negatif piramit 0, katman/sınır koruma ihlali yok, min OQ/max skew/invalid sayısı birlikte; self-intersection denetimi eklenmeli (şu an yok) | `pmgui/improve_accept.py`, `BE` rapor | 5.36, 5.38, 5.39, 7.35 | M |
| 3.4 | Volume Improve görevi + Mesh > Tools menüsü: kapsam, ölçüt, eşik yönü, iterasyon/erken durdurma, margin; baseline raporu; kötü bölgeyi işaretle | `pmgui/improve_panel.py` | 5.26-5.29 | L |
| 3.5 | Preview -> Apply -> Compare -> Undo/Restore: işlem yeni revision olarak üretilir, Compare iki revision raporunu yan yana verir (önce/sonra sayımlar, worst, süre, parametreler), Restore önceki revision'ı aktif yapar | `pmgui/revisions.py` (başka ajan) + panel | 5.30, 5.40-5.42, 2.45 | L |
| 3.6 | Semi-auto (Propose/Accept/Refuse): `QualityOptimizer` içinden tek düğüm için aday konum ve komşu hücre kalite farkı döndüren API; panel gerçek alternatif konum + fark gösterir | `BE QualityOptimizer::eval` açığa çıkarılır | 5.13, 5.31 | L |
| 3.7 | Yeni yöntemler (yalnız motorca desteklenenler): Laplace yumuşatma (poly), kenar/yüz çöküşü (`collapseTinyBadFaces` parametreleri), Improve Warp | `BE` | 5.15, 5.17, 5.21, 5.22 | L |
| 3.8 | Yüzey tanılama (Self Intersections, Self Proximity, Point Contacts) yüzey üçgen ağı için | `pmgui/surfcheck.py` | 4.10-4.12 | L |
| 3.9 | Bağımsız test: bozulmuş mesh'i (sentetik hücre bozma) iyileştir; iptal/başarısız repair; BL koruma ihlalinde ret | `tests/test_improve.py` | 7.27, 5.36 | M |

Kabul eşlemesi: (f) 3.3 + 3.9: BL/sınır ihlali olan aday commit edilmez, aktif revision değişmez; (g) 3.5: Restore sonrası mesh dosyalarının SHA-256'sı önceki revision ile aynı (bit düzeyi) ya da belgelenmiş eşdeğerlik; (b) Compare raporunda OQ ve non-orthogonality ayrı sütun; (h) Compare ve ekran görüntüsü revision etiketli.

Riskler: (1) BL koruması için katman etiketi şu an hiçbir çıktıda yok (Fluent referans meshinde de "layer_provenance_labels_found: false", `h5_topology_audit.json`); katman sayısı kanıtı için prizmatik zincir analizi (audit_h5 yaklaşımı) gerekir; (2) optimizör yalnız OpenFOAM skewness ve non-orthogonality'yi cezalandırır, OQ'yu değil; "OQ iyileştir" iddiası için optimizör maliyet fonksiyonunun OQ terimiyle genişletilmesi gerekir (araştırma işi); (3) sınır düğümü hareket etmediği için yüzey-yaslı kayan düğüm istekleri karşılanamaz; (4) 3.6 semi-auto `eval` iç durumu (`Scratch`, izleyici) dışarı açmayı gerektirir, bit-özdeşlik/OpenMP garantisini bozabilir; (5) polyMesh okuyucusunun ters yüz/periyodik (cyclic) yama uyumunu koruması (`matchPeriodicFaces`) ayrıca doğrulanmalı.

## 5. Dilim 4: kalıcılık, iş yönetimi, rapor/export, uçtan uca regresyon

| WP | İş | Dosya/sınıf | Envanter | Efor |
|---|---|---|---|---|
| 4.1 | Proje v2: durum, görev durumları, revision listesi, parmak izleri, araç sürümü; v1 (mevcut JSON) geri uyumlu; kaydet-aç sonrası stale durumun korunması ve mesh'in (diskteki aktif revision) yeniden yüklenmesi | `GUI _save_project`, `load_project`, `default_state` | 7.12, 7.28, 2.53 | M |
| 4.2 | Bağımlılık grafiği: görev -> girdi anahtarları; `_mark` yerine alan düzeyinde kirletme (sizing/volume/layers alanları dinlenir, kamera/görünüm dinlenmez) | `GUI _mark`, `_collect_widgets` | 2.41, 7.34 | M |
| 4.3 | Transaction (Revert and Edit / Edit / Update / Cancel): görev başına durum anlık görüntüsü, Cancel = geri yükleme | `GUI` panel taban sınıfı | 2.40 | L |
| 4.4 | İş yöneticisi: `QProcess` sarmalayıcı: ilerleme (aşama + süre), İptal (terminate sonra kill), hata özeti (stderr "error:" + `RESULT`), iptalde geçici çıktının silinmesi; pencere kapanışında süreç sonlandırma | `GUI run_backend`, `_proc_finished`, yeni `closeEvent` | 2.47-2.50 | M |
| 4.5 | Atomik çıktı: backend geçici dizine (`cfg output openfoam <tmp>`, `output fluent <tmp>`) yazar; başarıda `os.replace` ile aktif revision; GUI tarafında yapılır (backend değişmez) | `GUI generate_volume`, `revisions.py` | 2.44, 2.51, 2.52 | M |
| 4.6 | Stale çıktı bildirimi: viewer üst şeridi "Hacim ağı eski (parametre X değişti)" + export uyarısı | `GUI Viewer` overlay, export | 2.43 | S |
| 4.7 | Dışa aktarma görevi: OpenFOAM, Fluent `.msh`, kalite raporu (JSON/CSV); yeniden dışa aktarma üretimi tekrarlamadan | `pmgui/export_task.py`; backend yazıcı komutu gerekebilir (mesh -> .msh dönüştürücü yok) | 2.16, 4.53 | M-L |
| 4.8 | Dinamik iş akışı ağacı (alt görevler, geometri/cevaba göre), iş akışı türü seçimi (desteklenmeyenler pasif) | `GUI TASKS` -> ağaç modeli | 2.1, 2.3, 2.7, 2.8 | L |
| 4.9 | Çok dosya, mesh içe aktarma (OpenFOAM polyMesh) ve Advanced Options | `GUI import_geometry` | 2.17, 2.18, 2.21 | L |
| 4.10 | BL ek seçenekleri: toplam kalınlık girişi, bölgeye özel ayar, gelişmiş BL ayarları (`layerBlendSlope`, `layerPinAngle`, `layerGapFactor`) | `GUI _panel_layers`, `write_cfg` | 2.31, 2.34, 2.39 | M |
| 4.11 | Uçtan uca regresyon: `bench/*.py` -> pytest (sabit `/home/claude/pm/merged` yolları kaldırılır), xvfb ekran görüntüsü karşılaştırması, `tools/chkmsh.py` ve `tools/checkmesh.sh` kapıları | `tests/` | 7.15, 6.14, 7.39 | L |

Kabul eşlemesi: (e) 4.2: sizing/layers/volume alanı değişince yalnız bağımlı görev stale (test: `maxSize` -> surface/volume stale, `maxNonOrtho` -> yalnız volume), kamera hareketi hiçbir şeyi kirletmez; (g) 4.5 + revizyon deposu; (h) rapor ve ekran görüntüsü revision etiketi; (i) tüm dilimlerde ekran görüntüsü kontrolü; (j) 4.11.

Riskler: (1) iptal sırasında backend süreç ağacı (OpenMP/Gmsh iş parçacıkları) Windows'ta `terminate` ile temiz kapanmayabilir; geçici dizin yaklaşımı bu yüzden şart; (2) 4.7 Fluent `.msh` dönüştürücü yok: yalnız üretim içinde yazılıyor, revision'dan yeniden yazmak için backend alt komutu gerekir (3.1 ile birlikte yapılabilir); (3) proje v2 ile v1 JSON uyumu: `load_project` mevcut `default_state` üzerine bindirme davranışına dayanıyor, şema sürümü anahtarı eklenmeli.

## 6. Şartnamenin üründeki durumla çatıştığı / belirsiz kaldığı yerler

1. **Arka plan renkleri (bölüm 1):** "Mevcut projenin BG_TOP=#cbd2e2, BG_BOTTOM=#ffffff" FoamMesher değeridir. Bu üründe viewer #6b85a8 (üst) / #dce6f2 (alt) ve bu isimde sabit yoktur (`Viewer.__init__` 747-749).
2. **PyVista (bölüm 0):** hedef saf VTK (`QVTKRenderWindowInteractor`), PyVista yok; "GraphicsView" karşılığı `Viewer`.
3. **Görev sırası (bölüm 2):** Fluent akışında Local Sizing, Zones'tan önce gelir; ürün zone seçimini önce yapar çünkü `faceSize` bölge adıyla tanımlanır (`add_local` 2527). Sıra değişikliği için yüz seçimiyle doğrudan boyutlandırma gerekir.
4. **Metrik adları:** backend "skewness" OpenFOAM tanımlıdır (`BE checkQuality`); Fluent "Skewness" ile aynı ad altında gösterilirse yanıltır (bölüm 4 uyarısı). Arayüzde "Skewness (OpenFOAM)" ve "Skewness (Fluent, eşaçı/hacim sapması)" ayrı olmalı.
5. **Dilim 3 "mevcut güvenilir iyileştirme motoru":** motor yalnız üretim içinde çalışır; mevcut mesh üzerinde çalışması için backend'de yeni alt komut şarttır (5.44). Şartname bunu belirtmiyor.
6. **Hücre/yüz kimliği:** backend raporu RCM yeniden numaralamasından önceki ağa aittir (`BE` 5953: renumberCells, 5963: report; `q` yeniden numaralamadan önce hesaplanmıştır), yazılan polyMesh sonradan numaralanmıştır. Kimlik bağlantılı sonuçlar yalnız yazılan mesh'i yeniden değerlendirerek elde edilir.
7. **Birimler:** polyMesher OpenFOAM'ı metre, GUI görüntüsünü CAD birimi ile (`to_cad_units`), Fluent referansı mm ile verir. Raporlar birimi açık yazmalıdır.
8. **Diagnostics Previous:** ekran görüntüsünde First/Next var, Previous yok (açık soru 1, `referans_gozlemleri.md`).
9. **Enhanced OQ:** resmi tanım özetinde formül yok; uygulanmadan önce tanım okunmalı.
10. **Fluent referans yolu:** şartname `docs/validation/fluent_poly_bl3_20261118/...` diyor; bu depoda dosya `ref/fluent_poly_bl3_20261118/` altında ve projeye kopyalanmamış.
11. **Dil:** ürün metni Türkçe isteniyor; mevcut arayüz tamamen İngilizce, Türkçe yalnız `run.bat` mesajlarında.

## 7. Çalışma sırası özeti

Dilim 1 (diğer ajan kabuğu) -> WP1.2/1.3 -> WP2.1-2.3, 2.7 -> WP2.4-2.6 -> WP2.10-2.12 -> WP3.1-3.3 -> WP3.4-3.5 -> WP4.1-4.6 -> kalan. Her dilim bitiminde `ekran_goruntusu_al.py` ile 1366x768, 1730x961 ve %150 ölçek görüntüleri alınır ve `onceki_gorunum` ile karşılaştırılır.
