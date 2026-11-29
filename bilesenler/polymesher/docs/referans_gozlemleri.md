# Referans gözlemleri: Fluent Meshing 2023 R1 ekran görüntüleri (01-15)

Kaynak: `/home/claude/pm/ref/fluent_meshing_review_20261119/`. Her görüntü Read aracıyla tek tek açılıp incelendi.

Etiket kuralı: **GUI** = ekran görüntüsünde görülen. **DOC** = resmi dokümantasyon (v242 / 2024 R2). **REQUIREMENT** = şartnamedeki istek. Bu belgedeki her cümle, aksi belirtilmedikçe GUI'dir. Konumlar yaklaşık piksel değerleridir (görüntü ölçeğinden okunmuştur); ölçülmüş "ekran gerçeği" değildir.

Ortak çerçeve (01-09, 12; 1730x961 tam pencere): (GUI) başlık "Parallel Fluent@DESKTOP-RP34HRB [3d, dp, 4-processes]" (03 ve sonrasında başa "swirler_poly_bl3" eklenir).

## Ortak yerleşim bölgeleri (1730x961 görüntülerden)

| Bölge | Yaklaşık konum / oran | Gözlem |
|---|---|---|
| Başlık çubuğu | y 0-32 | Açık renk, Windows pencere düğmeleri sağda (GUI) |
| Menü çubuğu | y 32-66 (~34 px), koyu mavi | Soldan File, Boundary, Mesh, Display, Report, Parallel, küçük ▲ ok; sağda "Quick Search" kutusu, yardım (?) ve bir araç simgesi, en sağda "Ansys" logosu (GUI). Logo kopyalanmayacak (REQUIREMENT: ürün kendi varlıklarını kullanır). |
| Ribbon | y 66-195 (~130 px; şartname 134 px diyor), açık gri | Sırayla gruplar: Solution, Mesh, Bounds, Clipping Planes, Mouse Probe Function, Display, Examine, Patch Options, Selection Helper (GUI). Gruplar ince dikey ayraçlarla ayrılmış. |
| Sol alan (Workflow) | x 0-495 (~%29 genişlik) | Üstte iki sekme "Workflow" / "Outline View" (y ~203-228); altında açılır liste (örn. "Watertight Geometry") ve 4 küçük simge düğmesi (aç, kaydet, yenile, yardım); sonra iş akışı ağacı; ağacın altında ince ayraç ve seçili görevin ayar paneli; en altta eylem satırı (GUI). |
| İş akışı ağacı | y ~270-600 | Ağaç kökü "Workflow" (daraltılabilir). Görev satırlarında solda durum simgesi, sonra görev ikonu, sonra metin (GUI). |
| Görev ayar paneli | y ~605-930 | Kalın başlık + etiket/alan çiftleri; en altta eylem satırı y ~944 (GUI). |
| Grafik alanı | x ~543-1688, y ~203-742 | Üstte pencere başlığı ("Window 1", sonra "Mesh") ve sağ üstte kapatma ×; alanda üst-alt gradyan (üst mavi-gri, alt beyaza yakın) (GUI). |
| Dikey araç şeritleri | Grafik alanının solunda (x ~505-535) ve sağında (x ~1693-1725) | Her biri çok sayıda küçük simge düğmesi; gruplar noktalı tutamaçlarla ayrılmış (GUI). Simgelerin ne işe yaradığı görüntüden okunamaz. |
| Alt araç satırı | y ~717, x ~513-970 | 12 kadar kare simge düğmesi (bir tanesi basılı/vurgulu, 03'te 5. düğme) (GUI). |
| Konsol | y ~742-961 (~%23 yükseklik) | Başlık "Console", mavimsi gri başlık şeridi; beyaz zemin, monospace metin; sağda kaydırma çubuğu; en altta "Meshing>" istem satırı (01-02) (GUI). |
| Eksen üçlüsü | Sağ alt, x ~1580-1660, y ~600-690 | Y yeşil, X kırmızı, Z mavi; 01'de ayrıca mavi-turkuaz küre ve dairesel ok (GUI). |
| Zemin | Grafik alanı alt yarısı | Perspektif görünüm, açık gri zemin ızgarası; 03'te modelin zeminde yansıması/gölgesi görünüyor (GUI). |

## 01-mesh-menu.jpg: Mesh menüsü açık, boş akış

- (GUI) Pencere başlığında proje adı yok; grafik alanı boş (açık gri-mavi gradyan, "Window 1").
- (GUI) Mesh menüsü (soldan x ~170-333) öğeleri: Auto Mesh..., (ayraç) Prisms..., Thin Volume Mesh..., Pyramids..., Non Conformals..., Tet..., Hexcore..., CutCell..., Rapid Octree..., (ayraç) Create ▸, Tools ▸, (ayraç) Manage..., Cell Zone Conditions..., Domains..., (ayraç) Clear, Check, Selective Check..., Check Quality. Öğelerin çoğu soluk (devre dışı) görünüyor; "Create" ve "Tools" koyu.
- (GUI) Fare imleci Mesh başlığında.
- (GUI) Ribbon'da "Solution" grubu: "Switch to Solution" düğmesi (büyük ikon); "Mesh" grubunun başlığı menünün arkasında kısmen görünür ("M"); Bounds grubunda "Selection" alanı, "Set Ranges", "+/- Delta 0", "Reset", "X Range / Y Range / Z Range" onay kutuları, "Cutplanes"; Clipping Planes grubunda "Insert Clipping Planes", "Show Cut Edges", "Draw Cell Layer", "Freeze Cell Layer", kaydırıcı (ok düğmeleriyle), "Limit in X / Y / Z" radyo düğmeleri, "Flip"; Mouse Probe Function grubunda "Select / Box / Polygon" radyo düğmeleri (Select seçili) ve "Select Visible Entities". Bu grupların çoğu soluk (grafik boşken devre dışı).
- (GUI) Workflow açılır listesinde "Watertight Geometry"; ağaçta 8 görev, hepsinde sarı yıldırım simgesi: Import Geometry (seçili, mavi-gri şerit), Add Local Sizing, Generate the Surface Mesh, Describe Geometry (alt görevler: Enclose Fluid Regions, Create Regions), Update Regions, Add Boundary Layers, Generate the Volume Mesh. Metinler menü yüzünden kısmen kesik ("Import Geome", "Add Local Sizir").
- (GUI) Görev paneli "Import Geometry": File Format = CAD (açılır), Import Type = Single File (açılır), Units = mm (açılır), "Advanced Options" (artı ile genişler), File Name (boş metin alanı + "..." düğmesi). Eylem satırı: "Import Geometry" (koyu çerçeveli düğme), "Revert and Edit" (soluk), "..." açılır düğme.
- (GUI) Konsol: MPI/işlemci tablosu (host, n0*, n1, n2...), "MPI Option Selected: intel", "Cleanup script file is C:\Users\...\cleanup-fluent-...bat", istem "Meshing>".

## 02-mesh-tools.jpg: Mesh > Tools alt menüsü

- (GUI) 01 ile aynı sahne; "Tools" öğesine tıklanmış (imleç etrafında mavi parlama) ve sağda alt menü açık: Tet Improve..., Cell Modify..., Auto Node Move..., Cavity Remesh..., Prism ▸ (Prism'in kendi alt menüsü var). İlk dördü soluk, Prism koyu.
- (GUI) Başka fark yok. Tools listesi tam olarak bu beş öğedir (şartnamedeki "Tet Improve, Cell Modify, Auto Node Move, Cavity Remesh, Prism" ile uyumlu).

## 03-workflow-viewer.jpg: yüklenmiş proje, ağ görünümü

- (GUI) Başlık "swirler_poly_bl3 Parallel Fluent@...". Grafik alanı başlığı "Mesh".
- (GUI) Ağaçta tüm görevlerin solunda yeşil onay (✔). Ağaç: Import Geometry, Add Local Sizing, Generate the Surface Mesh, Describe Geometry (alt: Update Boundaries), Update Regions, Add Boundary Layers (alt: smooth-transition_1), Generate the Volume Mesh. Yani görev listesi 01'den farklı: Enclose Fluid Regions / Create Regions yok, Update Boundaries ve smooth-transition_1 var.
- (GUI) Ribbon "Mesh" grubu artık etkin: iki büyük düğme "Check" (açılır ok) ve "Quality" (açılır ok); "Solution" grubunda "Switch to Solution".
- (GUI) Grafik: perspektif; açık zemin ızgarası; model: dikdörtgen prizma (turkuaz, çokgen/poligon hücre ağı çizgileriyle) + soldaki silindir (kahverengi-turuncu); sağ yüz mor. Modelin zeminde soluk yansıması/gölgesi. Fare imleci prizmanın üst yüzünde, imleç altında mavi vurgu halkası (fare-tıklama göstergesi). Sağ altta eksen üçlüsü.
- (GUI) Konsol: "reading 7 edge zones / 6 face zones / 1 cell zones", "144617 boundary nodes", "38420 boundary faces", "5 boundary face zones", "analyzing boundary connectivity...done."
- (GUI) Sol araç şeridinde ilk iki düğme ikon (küre/ağ ve küp); sonra seçili ok (imleç) düğmesi, döndürme, kaydırma (pan), yakınlaştırma-kutusu, yakınlaştırma; sonra 4-5 görünüm düğmesi; son düğme eksen simgesi (simge anlamları görünümden tahmin; adları ekranda yazmıyor).

## 04-quality-menu.jpg: Quality açılır menüsü

- (GUI) Ribbon'da Mesh grubunda "Quality" ▾ tıklanmış; altında üç öğe: "Evaluate Surface Quality", "Evaluate Volume Quality", "Diagnostics Tools...".
- (GUI) Geri kalan ekran 03 ile aynı.

## 05-diagnostics.jpg: Diagnostics Tools penceresi (ilk durum)

Modelsiz (bağımsız) iletişim penceresi, ~275x660 px, grafik alanı üzerinde x ~815-1090, y ~183-843. Başlık "Diagnostics Tools" (kapat ×). Bölümler yukarıdan aşağı:

| Bölüm | Görünen alanlar (GUI) |
|---|---|
| Scope | İki düğme: "Set...", "Summary" |
| Issue | Açılır liste, değer "Face Quality" |
| (Issue altı) | "Measure" etiketi + açılır liste (değer "Skewness") + "Compute" düğmesi |
| | "Average", "Minimum", "Maximum" salt-okunur alanlar, hepsi 0 |
| | Onay kutusu "Auto Set Range" (işaretli) |
| Range | Etiket "Range"; açılır liste değeri "Set Max"; "Min" alanı 0; "Max" alanı 0 |
| | Geniş düğme "Mark" |
| Details | "Total" salt-okunur alan = 0 |
| Cluster Navigation | "Selected" açılır liste (değer "All"), düğmeler "First", "Next"; "Count" alanı 0, düğmeler "List", "Ignore"; "Restore" (soluk) |
| Graphics Selection | Metin alanı, yer tutucu "Select in Graphics or Paste Name/ID"; düğmeler "Print Details", "Center in Window" |
| Alt satır | "Draw", "Histogram", "Close" (koyu dolgulu, vurgulu), "Help" |

- (GUI) First/Next/List/Ignore/Restore düğmeleri soluk (veri yok). "Previous" düğmesi bu görüntüde yok; yalnız "First" ve "Next" görünür. (Şartname "First/Previous/Next" diyor; bu oturumda Previous görülmedi, bkz. açık sorular.)
- (GUI) Fare Workflow/Outline View sekme alanında (pencere modelsiz).

## 06-diagnostic-issues.jpg: Issue açılır listesi

- (GUI) Aynı pencere, "Issue" listesi açık. Öğeler sırayla: Face Quality (seçili, mavi), Free Faces, Multi Faces, Self Intersections, Self Proximity, Point Contacts, Invalid Normals, Cell Quality, Isolated Cells, Domain Extents. Toplam 10.
- (DOC) v242 dokümanındaki liste daha uzun: ayrıca Cross Intersections, Stair-Step Locations, Exposed Quads, Modified Centroid içerir. 2023 R1 oturumunda bunlar görülmedi; DOC ile GUI sürüm farkı olabilir.
- (DOC) Face Quality için ölçüler: Skewness, Area, Size Change, Aspect Ratio, Dihedral Angle. Cell Quality için: Orthogonal, Skewness, Volume, Size Change, Aspect Ratio, ICEMCFD.

## 07-cell-measures.jpg: Cell Quality + Measure listesi

- (GUI) Issue = "Cell Quality". "Measure" açılır listesi açık: Orthogonal (seçili), Skewness, Volume, Size Change, Aspect Ratio, ICEMCFD (6 öğe).
- (GUI) Pencerenin diğer alanları 05 ile aynı (hepsi 0). "Compute" düğmesinin yanında alan, Measure listesinin altına "Average"/"Minimum"/"Maximum" etiketlerinin bir kısmı gizlenmiş.

## 08-quality-histogram.jpg: Compute sonrası

- (GUI) "Compute" tıklanmış (imleç düğmede). Alanlar: Average = 0.92298, Minimum = 0.20116, Maximum = 1. "Auto Set Range" işaretli; Range açılır liste = "Set Max"; "Min" alanı soluk 0.20116; "Max" alanı 0.25116 (etkin). Yani Auto Set Range, aralığı en düşük değerin yaklaşık 0.05 üstüne kuruyor gibi görünüyor (açık soru 3). "Total" hâlâ 0 (henüz "Mark" yapılmamış).
- (GUI) Grafik alanında başlık "...ell Quality (Orthogonal)" (kısmen pencere arkasında) ve histogram çizgi grafiği: Y ekseni "Cells" 0-180000 (20000 adım), X ekseni "Quality (Orthogonal)" 0.20-1.00, turkuaz basamaklı çizgi; en yüksek basamak 0.92-1.00 arasında ~166 000 hücre.
- (GUI) Konsol: "Minimum = 0.2011593, Maximum = 0.99999955, Average = 0.92297999. Counts: (119 244 656 1416 2491 4722 10936 13869 30074 166773) Total counts in bounds: 231300". Sayımlar toplamı 231300 (119+244+656+1416+2491+4722+10936+13869+30074+166773 = 231300; bu toplam burada hesaplanarak doğrulandı). 10 bin var; bin sınırları ekranda yazmıyor (grafik x ekseni 0.2-1.0, adım 0.08 olabilir ama okunan değil, varsayım).
- (GUI) Pencere kapat düğmesi artık koyu dolgulu değil ("Close" açık).

## 09-volume-task.jpg: Generate the Volume Mesh görevi

- (GUI) Grafikte "Histogram of Cell Quality (Orthogonal)" başlığıyla aynı histogram (pencere kapalı). Ağaçta "Generate the Volume Mesh" seçili, satırın sonunda küçük bir "çizim" (grafik) düğmesi.
- (GUI) Görev paneli "Generate the Volume Mesh": Solver = Fluent (açılır, soluk), Fill With = polyhedra (açılır, soluk), Growth Rate = 1.2 (soluk), Max Cell Length [mm] = 5.97004 (soluk), onay kutusu "Enable Parallel Meshing" (işaretli, soluk), genişleyen "Advanced Options" ve "Global Boundary Layer Settings".
- (GUI) Eylem satırı: "Generate the Volume Mesh" (soluk, görev tamamlanmış), "Revert and Edit", "Draw Mesh" ▾, "..." ▾.
- (GUI) Konsol aynı sayısal özet.

## 10-auto-node-move.jpg: Auto Node Move penceresi (560x498 kırpma)

| Alan | Değer (GUI) |
|---|---|
| Parameters: Quality Limit | 0.1 |
| Max Iter/Node | 50 (döndürme okları) |
| Dihedral Angle | 120 |
| Cell Zones | açılır "All Zones" |
| Boundary Zones [0/5] | liste: chamber_wall, inlet, outlet, plenum_wall, swirler_wall; sağında 3 düğme (hepsini seç, seçimi temizle, daire içinde nokta düğmesi) |
| Restrict Boundary Nodes Along Surface | işaretli |
| Auto Correction: Iterations | 1; düğme "Apply" |
| Semi-Auto Correction | düğmeler "Skew", "Next Skew", "Reset Skew", "Propose", "Accept", "Refuse" (Next Skew, Propose, Accept, Refuse, Reset Skew soluk; Skew etkin) |
| Quality Measure | düğme (açar: bkz. 11) |
| Improve Warp | onay kutusu, işaretsiz |
| Repair Negative Volume Cells | onay kutusu, işaretsiz |
| Alt | "Close" (koyu), "Help" |

## 11-quality-methods.jpg: Quality Measure penceresi (228x448 kırpma)

- (GUI) "Measure" radyo listesi: Orthogonal Quality (seçili), Skewness, Size Change, Edge Ratio, Aspect Ratio, Squish, Warp, Dihedral Angle, ICEMCFD Quality, Ortho Skew, FLUENT Aspect Ratio, Inverse Orthogonal Quality (12 öğe).
- (GUI) "Tet Skewness Method" grubu: "Equilateral Volume Deviation" ve "Normalized Equiangle Deviation" radyo düğmeleri, her ikisi soluk (Skewness seçili olmadığı için). Hangisinin seçili olduğu görünmüyor.
- (GUI) Alt düğmeler: "Apply" (koyu), "Close", "Help".
- (DOC) Tanımlar ve aralıklar için v242 dokümanı (WebFetch ile okundu): Orthogonal Quality aralığı -1..1, 1'e yakın iyi, geçerli hücre için >0; Skewness 0 ideal, 1 dejenere, >1 geçersiz; Aspect Ratio ve Edge Ratio ikisi de en uzun/en kısa kenar olarak anılıyor; Fluent Aspect Ratio birim küp için 1.732; Inverse OQ = 1 - OQ; Warp yalnız dörtgen yüzlere. Enhanced OQ ayrı bir ölçü olarak anılıyor (aralık -1..1, ince prizmalar için); kesin formül sayfa özetinde yoktu.

## 12-display-menu.jpg: Display menüsü

- (GUI) Display menüsü öğeleri: Grid..., Plot ▸, (ayraç) Options..., Views..., Lights..., Scene..., Mouse Probe..., (ayraç) Annotate..., (ayraç) Selection Helper..., (ayraç) Controls... (10 öğe).
- (GUI) Ağaçta "Describe Geometry" satırı ve "Generate the Volume Mesh" satırı vurgulu; Describe Geometry satırının sonunda küçük bir grafik düğmesi. Grafik alanı histogram.

## 13-display-options.jpg: Display Options penceresi (435x383 kırpma)

| Grup | Alan (GUI) |
|---|---|
| Rendering | Line Width = 1; Point Symbol = (+) açılır; Animation Option = All açılır; Double Buffering (işaretli); Outer Face Culling (işaretsiz); Hidden Surface Removal (işaretli) + Removal Method = Hardware Z-buffer; Display Timeout (işaretsiz) + Timeout in seconds = 60 (soluk) |
| Lighting Attributes | Lights On (işaretli); Lighting = Automatic açılır |
| Layout | Logo (işaretsiz), Color = Black (soluk); Colormap (işaretli, soluk), Colormap Alignment = Right (soluk) |
| Alt | "Apply" (koyu), "Info", "Lights...", "Close", "Help" |

## 14-appearance.jpg: Preferences > Appearance (890x514 kırpma)

- (GUI) Sol liste: General, Appearance (seçili), Graphics, Meshing Workflow, Navigation, Turbo Workflow, Simulation, Parametric Study.
- (GUI) Sağ liste (kaydırılabilir): Color Theme = Default; Graphics Color Theme = Gray Gradient; Graphics background style = Top Bottom Gradient; Graphics background color 1 (açık mavi-gri örnek kutu); color 2 (beyaz kutu); Graphics foreground color (siyah); Wall faces color (gri); Edges color (siyah); Surfaces color (beyaz); Model Color Scheme = Classic; Surface specularity for other surfaces = 0.3; Surface specularity for Contours = 0; Application Font Size = 13; Number of files recently used = 4; Graphics view = Perspective (kısmen görünür, kırpık).
- (GUI) Alt düğmeler: "OK" (soluk), "Default", "Cancel", "Help".
- Renk örnekleri şartnamede piksel ölçümüyle verilmiş (menü #334960, viewer #CCD3E3 / #FFFFFF, wall #C0C0C0 ...). Bu belgede yeniden ölçülmedi; görüntüdeki örnek kutularla görsel olarak tutarlıdır (kutu 1 açık mavi-gri, kutu 2 beyaz, wall gri, edge siyah).

## 15-background-styles.jpg: Graphics background style listesi

- (GUI) 14 ile aynı pencere; "Graphics background style" açılır listesi açık: Top Bottom Gradient (seçili), Left Right Gradient, Diagonal Gradient, Uniform (4 öğe).

## Görüntülerden çıkan ürün yerleşimi özeti (REQUIREMENT'a girdi)

- Menü + ribbon üstte; sol dikey kolon iş akışı ağacı + görev ayarı; sağda büyük grafik alanı; altta konsol; grafik alanının iki yanında dikey araç şeridi, altında bir satır seçim-filtre düğmesi (GUI).
- İletişim pencereleri (Diagnostics, Auto Node Move, Quality Measure, Display Options, Preferences) modelsiz, küçük, sabit düzenli; düğmeler kompakt ve açık renk, "Close"/"Apply"/"OK" koyu gri-mavi dolgulu (GUI).
- Durum ikonları: sarı yıldırım (bekleyen), yeşil onay (tamam) (GUI). Çalışıyor/başarısız/bloklu durumları bu oturumda görülmedi.

## Açık sorular (görüntüler belirsiz bırakıyor)

1. Diagnostics penceresinde "First / Next" var, "Previous" yok (05-08). Şartname "First/Previous/Next" diyor; Previous başka bir durumda mı görünüyor (küme seçildikten sonra)? Doğrulanamadı.
2. "Range" açılır listesinin seçenekleri (In Range / Set Min / Set Max) görüntüde yalnız "Set Max" olarak görünüyor; diğer değerler açılmış hâlde görülmedi (şartname adlarını veriyor, ekran vermiyor).
3. 08'de Auto Set Range sonrası Max = 0.25116, Min = 0.20116: fark tam 0.05. Bu sabit bir artım mı, histogram bin genişliği mi, ölçüye bağlı mı? Tek örnekten anlaşılamaz.
4. Histogram bin sınırları ve bin sayısı: 10 sayım var ama eksen 0.2-1.0 aralığında; bin kenarları yazmıyor.
5. 01'deki ve 03'teki Mesh menüsü/ribbon etkinlik durumu: hangi öğelerin neden soluk olduğu (devre dışı kuralları) yalnız boş/dolu duruma göre tahmin edilebilir; kural listesi görüntüden çıkmaz.
6. Dikey araç şeritlerindeki simgelerin işlevleri (ad yazılı değil), yalnız Select/Rotate/Pan/Zoom gibi tahminler yapılabilir; ürün tasarımında bunlar adlandırılmış işlevlerle yeniden tanımlanmalı.
7. Auto Node Move'daki "Skew" ve "Quality Measure" düğmelerinin etkileşimi: Skew düğmesi hangi ölçüyü kullanıyor (Quality Measure penceresindeki seçimi mi)? Görüntü göstermiyor.
8. "Tet Skewness Method" seçenekleri hangi durumda etkin olur (DOC: yalnız tet skewness)? Soluk olması Orthogonal Quality seçili olmasından mı, hücre türünden mi? Belirsiz.
9. Preferences'te "Application Font Size = 13" ile 1730x961 ekranda tüm düzenin ölçeklenme davranışı bilinmiyor.
10. 09'daki "Solver = Fluent" ve "Fill With = polyhedra" soluk: görev tamamlandığı için mi (Revert and Edit gerekir) yoksa seçenek kısıtlı olduğu için mi? Büyük olasılıkla ilki (eylem satırındaki "Revert and Edit" ile uyumlu), ama ekran kanıtı yok.
11. Görüntülerde 2023 R1 GUI'si ile DOC (2024 R2) arasındaki farklar (Issue listesi) şartnamede belirtilmiş; hangi seçeneğin 2023 R1'de olmadığı ancak canlı oturumla doğrulanır.
