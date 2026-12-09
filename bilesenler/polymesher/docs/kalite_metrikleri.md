# Mesh kalite ölçütleri (pmgui.quality)

Bu belge `pmgui/quality.py` çekirdeğinin (şartname bölüm 4 "MESH KALİTE ÖLÇÜMÜ", bölüm 6 mimari maddeleri ve
Dilim 2 veri modeli) ölçüt kaydını, tanımlarını, kaynaklarını ve doğrulama durumunu listeler. GUI bağlantısı
bu modülün API'si üzerinden yapılır; modül Qt/VTK içermez, yalnız numpy kullanır (Python 3.10–3.13, Windows dahil).

## 1. Mimari ve API

Kalite hesabı üç ayrı adımdan oluşur (şartname bölüm 6):

1. **Veri hazırlama** — `pmgui.meshio_poly`: ASCII OpenFOAM polyMesh okuyucu (`read_openfoam_polymesh`),
   Fluent `.msh.h5` referans okuyucu (`read_fluent_h5`, h5py yalnız bu fonksiyonda tembel içe aktarılır),
   bağlantı doğrulaması (`validate_mesh`: indis aralıkları, owner<neighbour, patch kapsaması, hücre yüzeyinin
   kapalılığı — hatalar kodlu ve örnek ID'lerle raporlanır), hücre türü sınıflandırması (tet, pyramid, prism,
   hex, polyprism = iki n-gen kapak + n dörtgen (BL hücresi), polyhedron), yüz türü (tri/quad/polygon) ve mesh
   parmak izi `mesh_fingerprint(polymesh_dir)` = `sha256(points ‖ faces ‖ owner ‖ neighbour ‖ boundary)` (dosya
   baytları bu sırayla, akış halinde). `pmgui.quality_geometry.QualityGeometry`: yüz merkezleri / alan
   vektörleri, hücre merkezleri / hacimleri (OpenFOAM v1912 algoritması), cyclic komşu merkezleri ve yüz-köşe
   geçişleri (kenarlar, açılar, düzlemsellik, düğüm uzaklıkları, yüz-tet kalitesi) — mesh başına bir kez,
   tembel ve iş parçacığı güvenli önbellekle.
2. **Ölçüt değerlendirme** — her ölçüt kayıttaki `evaluator(mesh, geom, **seçenekler)`; hücre türüne / yüz
   topolojisine göre doğru formülü seçer, tanımsız türleri **N/A + gerekçe**, dejenere/NaN/negatif hacimli
   varlıkları **geçersiz (invalid)** olarak işaretler (ham değer saklanır, aralığa kırpılmaz, istatistiğe
   girmez). Ortogonal kalite ailesi kendi arayüzündedir: `quality_fluent.OrthogonalQualityEvaluator`
   (OQ, Inverse OQ, Ortho Skew aynı yüz terimlerinden, belgelenmiş tür kurallarıyla türetilir).
3. **Raporlama** — `MetricResult`: ID'lerle hizalı değer dizisi, durum dizisi, `summary()`, `histogram()`,
   `select()`, `select_bin()`, `worst()`, `by_zone()`, `to_json()`, `to_csv()`. Her rapor mesh parmak izi,
   ölçüt kimliği + `definition_version`, birim, kapsam açıklaması ve UTC zaman damgası içerir.

Giriş noktaları:

```python
from pmgui import quality as Q
from pmgui.meshio_poly import read_openfoam_polymesh, validate_mesh

mesh = read_openfoam_polymesh("run/foamCase")        # case, constant ya da polyMesh dizini
rep = validate_mesh(mesh); assert rep.ok, rep.text()
r = Q.evaluate_cells(mesh, "fluent_orthogonal_quality",          # HÜCRE kalitesi girişi
                     Q.Scope(patches=("swirler_wall",)))           # patch'e komşu hücreler
f = Q.evaluate_faces(mesh, "of_non_orthogonality",               # YÜZ / yüzey kalitesi girişi
                     Q.Scope(patches=("internal",)))
s = r.summary()            # count, valid, invalid, na, min/max/mean, p1/p5/p50/p95/p99, beyond_warn/fail
h = r.histogram(10)        # Histogram(edges, counts, below, above, n_valid)
ids = r.select_bin(h, 0)   # histogram kutusu -> varlık ID'leri (highlight zinciri)
ids = r.select(0.2, 0.25)  # kapalı aralık [lo, hi] -> ID'ler
worst_ids, worst_vals = r.worst(20)
r.to_json("oq.json"); r.to_csv("oq.csv")
```

`Q.evaluate(mesh, id)` alanı kayıttan seçen ince ortak giriştir. Hatalı alan çağrısı `WrongDomainError`,
bilinmeyen ölçüt `UnknownMetricError` verir. Kapsam (`Scope`): `patches` (yüz ölçütünde patch üyeliği,
`"internal"` = iç yüzler; hücre ölçütünde o patch'e komşu hücreler), `cell_types`, `ids`, `boundary_layer`
(patch'lerden büyüyen katı prizma zinciri BL hücreleri, `boundary_layer_cells()`), `predicate(mesh, geom, ids)`.
Kesişim olarak uygulanır. Varlık kimlikleri OpenFOAM yüz/hücre indisleridir (VTK üçgen ID'si değil); Fluent
dosyasında özgün Fluent ID'leri `native_face_ids` / `native_cell_ids` ile korunur ve raporlarda `native_id`
sütunundadır.

**Histogram kenar kuralı:** kutu k, `e_k <= v < e_{k+1}`; son kutu kapalıdır (`v == hi` son kutuda).
Aralık dışındaki geçerli örnekler `below` / `above` sayaçlarındadır; `sum(counts) + below + above == n_valid`
her zaman sağlanır (testli). `lo == hi` ise aralıktaki tüm örnekler ilk kutudadır. Varsayılan aralık
geçerli değerlerin [min, max]'ıdır (Fluent "Auto Set Range" ile aynı).

**UI listeleri:** `UI_CELL_QUALITY_MEASURES` (Orthogonal, Skewness, Volume, Size Change, Aspect Ratio,
ICEMCFD), `UI_QUALITY_MEASURE_PANEL` (11-quality-methods.jpg'deki 12 ad), `UI_TET_SKEWNESS_METHODS`
(Equilateral Volume Deviation, Normalized Equiangle Deviation), `UI_FACE_QUALITY_MEASURES`,
`UI_DIAGNOSTIC_ISSUES` (05/06 görsellerindeki Issue listesi) ad → `metric_id` eşlemesi verir. Uygulanmayan
ölçütler kayıtta `implemented == False` ve `provenance["na_reason"]` ile durur; GUI bunları gri ve gerekçeli
gösterebilir. Aynı formül hiçbir zaman iki farklı ada bağlanmaz (testli).

CLI: `python -m pmgui.quality <case> [--metric id ...] [--scope patch=AD|type=hex|bl=PATCH ...] [--bins N]
[--json out.json] [--csv out.csv] [--list]` — Türkçe özet tablo, N/A ve geçersiz dökümü, checkMesh eşdeğer
değerleri, tek ölçütte histogram yazar.

## 2. Ölçüt kaydı

Kaynak erişimi hakkında: Fluent 2024 R2 yardım sayfalarının metni okunabildi; denklemler (Eq. 6-1 … 6-7)
yalnız SVG görsel olarak yayınlanmış ve bu ortamdan indirilemedi. Bu nedenle her uygulanan Fluent formülü
sayfa **metninin** açıkça tarif ettiği tanıma dayanır; metinden çıkarılamayan tanımlar (Warp, ICEM CFD Quality,
Fluent Meshing tür bazlı Aspect Ratio, Enhanced OQ) N/A olarak kaydedilmiştir. OpenFOAM tanımları v1912
kaynak kodundaki fonksiyonlardır ve kurulu checkMesh v1912 çıktısıyla (dizi düzeyinde) doğrulanmıştır.

| metric_id | Ad | Aile / tanım sürümü | Alan | Desteklenen türler | Birim | Teorik aralık | İyi yön | Eşikler (kaynak) | Tanım | Kaynak | Doğrulama |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `of_non_orthogonality` | Yüz ortogonal olmama açısı (non-orthogonality) | openfoam / `openfoam-v1912` | face | tri, quad, polygon | deg | 0 … 180 | düşük | uyarı 70, hata 90 (OpenFOAM primitiveMesh::nonOrthThreshold_=70 (severe), >90 hata; ürün hedefi <=70 (foammesher/core/quality_targets.py QUALITY)) | theta = acos( d.S / (‖d‖‖S‖) ), d = C_N - C_P (cyclic: dönüştürülmüş komşu merkezi). checkMesh ortalaması = acos(mean cos) (internal+master yüzler, sınır yüzleri cos=1). *Not: Sınır (coupled olmayan) yüzleri N/A. aggregates['checkmesh_average_deg'] checkMesh ile aynı.* | [OpenFOAM v1912](https://develop.openfoam.com/Development/openfoam/-/tree/OpenFOAM-v1912/src/OpenFOAM/meshes/primitiveMesh) — primitiveMeshTools::faceOrthogonality, polyMeshTools::faceOrthogonality, polyMeshCheck::checkFaceOrthogonality | fixture + OpenFOAM checkMesh (max, ortalama, hücre alanı nonOrthoAngle) |
| `of_cell_non_orthogonality` | Hücre maks. ortogonal olmama açısı (cell non-orthogonality) | openfoam / `openfoam-v1912` | cell | tet, pyramid, prism, hex, polyprism, polyhedron | deg | 0 … 180 | düşük | uyarı 70, hata 90 (of_non_orthogonality ile aynı) | hücrenin tüm yüzleri üzerinden maks(theta); sınır yüzü 0 | [OpenFOAM v1912 checkMesh -writeFields](https://develop.openfoam.com/Development/openfoam/-/tree/OpenFOAM-v1912/applications/utilities/mesh/manipulation/checkMesh) — writeFields.C nonOrthoAngle (maxFaceToCell) | OpenFOAM alan karşılaştırması |
| `of_skewness` | Yüz çarpıklığı (OpenFOAM skewness) | openfoam / `openfoam-v1912` | face | tri, quad, polygon | - | 0 … ∞ | düşük | hata 4 (OpenFOAM primitiveMesh::skewThreshold_=4; ürün hedefi <=4) | ‖sv‖/fd; sv = Cpf - (S.Cpf/S.d) d; fd = max(0.2‖d‖ (sınırda 0.4‖d‖, d = n(n.Cpf)), max_v ‖svHat.(x_v - x_f)‖) *Not: Fluent 0-1 skewness ölçeğiyle karıştırılmamalı.* | [OpenFOAM v1912](https://develop.openfoam.com/Development/openfoam/-/tree/OpenFOAM-v1912/src/OpenFOAM/meshes/primitiveMesh) — primitiveMeshTools::faceSkewness / boundaryFaceSkewness, polyMeshTools::faceSkewness | fixture + OpenFOAM checkMesh (max, hücre alanı skewness) |
| `of_cell_skewness` | Hücre maks. OpenFOAM çarpıklığı | openfoam / `openfoam-v1912` | cell | tet, pyramid, prism, hex, polyprism, polyhedron | - | 0 … ∞ | düşük | hata 4 (of_skewness ile aynı) | hücrenin tüm yüzleri üzerinden maks(skewness) | [OpenFOAM v1912 checkMesh -writeFields](https://develop.openfoam.com/Development/openfoam/-/tree/OpenFOAM-v1912/applications/utilities/mesh/manipulation/checkMesh) — writeFields.C skewness | OpenFOAM alan karşılaştırması |
| `cell_volume` | Hücre hacmi (cell volume) [Fluent 'Volume'] | geometry / `openfoam-v1912` | cell | tet, pyramid, prism, hex, polyprism, polyhedron | uzunluk^3 | 0 … ∞ | yüksek | hata 0 (hacim <= 0 geçersiz (OpenFOAM checkCellVolumes)) | V = sum_f S_f.(x_f - C_est)/3 (yüz-piramit ayrışımı) | [OpenFOAM v1912 primitiveMeshCellCentresAndVols](https://develop.openfoam.com/Development/openfoam/-/tree/OpenFOAM-v1912/src/OpenFOAM/meshes/primitiveMesh) — primitiveMeshCellCentresAndVols.C; Fluent Diagnostics 'Volume' ölçüsü aynı büyüklüktür | fixture + OpenFOAM checkMesh (min/max/toplam, hücre alanı cellVolume) |
| `face_area` | Yüz alanı (face area) | geometry / `openfoam-v1912` | face | tri, quad, polygon | uzunluk^2 | 0 … ∞ | yüksek | hata 0 (alan 0 dejenere) | ‖S_f‖, S_f = 1/2 sum (p_i+1 - p_i) x (c_est - p_i) | [OpenFOAM v1912](https://develop.openfoam.com/Development/openfoam/-/tree/OpenFOAM-v1912/src/OpenFOAM/meshes/primitiveMesh) — primitiveMeshFaceCentresAndAreas.C | fixture + OpenFOAM checkMesh (min/max) |
| `of_face_flatness` | Yüz düzlemselliği (face flatness) | openfoam / `openfoam-v1912` | face | tri, quad, polygon | - | 0 … 1 | yüksek | uyarı 0.8 (OpenFOAM checkFaceFlatness warnFlatness=0.8) | ‖S_f‖ / sum ‖tri(p_i, p_i+1, x_f)‖; üçgen = 1 | [OpenFOAM v1912](https://develop.openfoam.com/Development/openfoam/-/tree/OpenFOAM-v1912/src/OpenFOAM/meshes/primitiveMesh) — primitiveMeshTools::faceFlatness | fixture + OpenFOAM checkMesh (min, ortalama, <0.8 sayısı) |
| `of_face_concavity` | Yüz içbükeyliği (face concavity, maks sin) | openfoam / `openfoam-v1912` | face | tri, quad, polygon | - | 0 … 1 | düşük | hata 1e-15 (OpenFOAM checkFaceAngles (maxDeg=10): > SMALL) | içbükey köşelerde maks ‖e_prev x e_next‖ (‖.‖ >= sin10) | [OpenFOAM v1912](https://develop.openfoam.com/Development/openfoam/-/tree/OpenFOAM-v1912/src/OpenFOAM/meshes/primitiveMesh) — primitiveMeshTools::faceConcavity | OpenFOAM checkMesh (sayı, maks açı) |
| `of_cell_determinant` | Hücre determinantı (cell determinant) | openfoam / `openfoam-v1912` | cell | tet, pyramid, prism, hex, polyprism, polyhedron | - | 0 … ∞ | yüksek | hata 0.001 (OpenFOAM checkCellDeterminant minDet=0.001) | ‖det( sum_f (S_f/Abar)(S_f/Abar) )‖ / 8, yalnız iç ve coupled yüzler (iç küp = 1) *Not: 1/8 normu checkMesh v1912 çıktısıyla (cellDeterminant alanı) doğrulandı.* | [OpenFOAM v1912](https://develop.openfoam.com/Development/openfoam/-/tree/OpenFOAM-v1912/src/OpenFOAM/meshes/primitiveMesh) — primitiveMeshTools::cellDeterminant | fixture + OpenFOAM checkMesh (min, ortalama, hücre alanı) |
| `of_face_weight` | Yüz enterpolasyon ağırlığı (face weight) | openfoam / `openfoam-v1912` | face | tri, quad, polygon | - | 0 … 0.5 | yüksek | hata 0.05 (OpenFOAM checkFaceWeight minWeight=0.05) | min(dN,dP)/(dN+dP), dP = ‖S.(x_f-C_P)‖, dN = ‖S.(C_N-x_f)‖ | [OpenFOAM v1912](https://develop.openfoam.com/Development/openfoam/-/tree/OpenFOAM-v1912/src/OpenFOAM/meshes/polyMesh) — polyMeshTools::faceWeights | OpenFOAM checkMesh (min, ortalama, <0.05 sayısı, hücre alanı) |
| `of_volume_ratio` | Komşu hacim oranı (volume ratio) | openfoam / `openfoam-v1912` | face | tri, quad, polygon | - | 0 … 1 | yüksek | hata 0.01 (OpenFOAM checkVolRatio minRatio=0.01) | min(V_P,V_N)/max(V_P,V_N) | [OpenFOAM v1912](https://develop.openfoam.com/Development/openfoam/-/tree/OpenFOAM-v1912/src/OpenFOAM/meshes/polyMesh) — polyMeshTools::volRatio | OpenFOAM checkMesh (min, ortalama, hücre alanı) |
| `of_aspect_ratio` | En-boy oranı (OpenFOAM aspect ratio) | openfoam / `openfoam-v1912` | cell | tet, pyramid, prism, hex, polyprism, polyhedron | - | 1 … ∞ | düşük | hata 1000 (OpenFOAM primitiveMesh::aspectThreshold_=1000) | max( max_k Sk/min_k Sk, (1/6) sum_k Sk / V^(2/3) ), Sk = sum_f ‖S_f,k‖ | [OpenFOAM v1912](https://develop.openfoam.com/Development/openfoam/-/tree/OpenFOAM-v1912/src/OpenFOAM/meshes/primitiveMesh) — primitiveMeshTools::cellClosedness | fixture + OpenFOAM checkMesh (maks, hücre alanı) |
| `of_cell_openness` | Hücre açıklığı (cell openness) | openfoam / `openfoam-v1912` | cell | tet, pyramid, prism, hex, polyprism, polyhedron | - | 0 … 1 | düşük | hata 1e-06 (OpenFOAM primitiveMesh::closedThreshold_=1e-6) | max_k ‖sum_f ±S_f,k‖ / sum_f ‖S_f,k‖ | [OpenFOAM v1912](https://develop.openfoam.com/Development/openfoam/-/tree/OpenFOAM-v1912/src/OpenFOAM/meshes/primitiveMesh) — primitiveMeshTools::cellClosedness | OpenFOAM checkMesh (maks) |
| `of_face_pyramids` | Yüz piramit hacmi (min, yönlü) | openfoam / `openfoam-v1912` | face | tri, quad, polygon | uzunluk^3 | -∞ … ∞ | yüksek | hata 0 (OpenFOAM checkFacePyramids: negatif hacim hata) | min( S.(x_f-C_P)/3, S.(C_N-x_f)/3 ) | [OpenFOAM v1912](https://develop.openfoam.com/Development/openfoam/-/tree/OpenFOAM-v1912/src/OpenFOAM/meshes/primitiveMesh) — primitiveMeshCheck::checkFacePyramids | fixture (ters hücre) + OpenFOAM checkMesh |
| `of_face_tets` | Yüz-tet ayrışımı kalitesi (face tets) | openfoam / `openfoam-v1912` | face | tri, quad, polygon | - | -∞ … ∞ | yüksek | hata 1e-15 (OpenFOAM polyMeshTetDecomposition::minTetQuality=1e-15) | min( yüz merkezi ayrışımı tet kalitesi (p_i, p_i+1, x_f, C), en iyi taban noktası fan tetlerinin min kalitesi ); quality = V/(8/(9√3) R^3), pozitif = geçerli | [OpenFOAM v1912](https://develop.openfoam.com/Development/openfoam/-/tree/OpenFOAM-v1912/src/OpenFOAM/meshes/polyMesh) — polyMeshTetDecomposition::checkFaceTets + findSharedBasePoint | OpenFOAM checkMesh (hatalı yüz sayısı) |
| `of_concave_cells` | İçbükey hücre bayrağı (concave cell) | openfoam / `openfoam-v1912` | cell | tet, pyramid, prism, hex, polyprism, polyhedron | - | 0 … 1 | düşük | hata 0.5 (OpenFOAM checkConcaveCells (planarCosAngle=1e-6)) | 1: bir başka yüz merkezi bir yüzün düzleminin dış tarafında veya üzerinde | [OpenFOAM v1912](https://develop.openfoam.com/Development/openfoam/-/tree/OpenFOAM-v1912/src/OpenFOAM/meshes/primitiveMesh) — primitiveMeshCheck::checkConcaveCells | OpenFOAM checkMesh (sayı) |
| `fluent_orthogonal_quality` | Ortogonal kalite (Orthogonal Quality) | fluent-orthogonal / `fluent-oq-2024R2-v1` | cell | tet, pyramid, prism, hex, polyprism, polyhedron | - | -1 … 1 | yüksek | uyarı 0.25, hata 0.1 (Fluent UG 2024R2 6.3.3.4 bantları (0-0.25 bad/sliver); Fluent 2023R1 hacim raporu 'cells (quality < 0.10)') | orth = min_i min(A_i.f_i/(‖A_i‖‖f_i‖), A_i.c_i/(‖A_i‖‖c_i‖)) (sınır yüzünde c_i yok); tet/prizma/piramit: OQ = min(orth, 1 - skewness); hex/çokyüzlü: OQ = orth *Not: Aralık -1..1, 0-1'e kırpılmaz. cos(açı) tüm türler için OQ olarak kullanılmaz: tür bazlı kural.* | [ANSYS Fluent User's Guide 2024 R2 6.2.2 + 6.3.3.4; ICEM CFD help 'Orthogonal Quality'](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/flu_ug_GridQuality.html) — 6.2.2 Mesh Quality; 6.3.3.4 Quality Measure (Inverse Orthogonal Quality, Ortho Skew) | fixture + Fluent canlı gözlem (swirler_poly_bl3.msh.h5) |
| `fluent_inverse_orthogonal_quality` | Ters ortogonal kalite (Inverse Orthogonal Quality) | fluent-orthogonal / `fluent-oq-2024R2-v1` | cell | tet, pyramid, prism, hex, polyprism, polyhedron | - | 0 … 2 | düşük | uyarı 0.75, hata 0.9 (OQ eşiklerinin tümleyeni (1-OQ), Fluent UG 6.3.3.4) | IOQ = 1 - OQ (tet/prizma/piramit: max(skewness, 1 - orth); hex/çokyüzlü: 1 - orth) | [ANSYS Fluent User's Guide 2024 R2 6.3.3.4](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/tgd_user_report.html) — Inverse Orthogonal Quality | fixture |
| `fluent_ortho_skew` | Orto çarpıklık (Ortho Skew) | fluent-orthogonal / `fluent-oq-2024R2-v1` | cell | tet, pyramid, prism, hex, polyprism, polyhedron | - | 0 … 2 | düşük | uyarı 0.75, hata 0.9 (Fluent skewness bantları (6.3.3.4)) | max_i max(1 - cos(A_i,f_i), 1 - cos(A_i,c_i)) (sınırda c_i yok); piramit: max(skewness, .) *Not: Hex/çokyüzlüde belgelenmiş olarak IOQ ile sayısal eşittir; tet/prizmada skewness terimi yoktur.* | [ANSYS Fluent User's Guide 2024 R2 6.3.3.4](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/tgd_user_report.html) — Ortho Skew, Eqs. 6-5, 6-6 | fixture |
| `fluent_skewness` | Çarpıklık (Fluent Skewness) | fluent-skewness / `fluent-2024R2-ug-text-v1` | cell | tet, pyramid, prism, hex | - | 0 … 1 | düşük | uyarı 0.75, hata 0.9 (Fluent UG 6.3.3.4 bantları (0.75-0.9 poor, 0.9-1 bad)) | tet: (V_opt - V)/V_opt (seçenek: equiangle); piramit/prizma/hex: maks yüz eşaçı skewness *Not: Seçenek tet_method='equivolume'‖'equiangle' (Tet Skewness Method). Çokyüzlü N/A.* | [ANSYS Fluent User's Guide 2024 R2 6.3.3.4](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/tgd_user_report.html) — Skewness (Eq. 6-1 tet varsayılanı, Eq. 6-2 diğerleri) | fixture |
| `fluent_equivolume_skewness` | Eşhacim sapması (Equilateral Volume Deviation) | fluent-skewness / `fluent-2024R2-ug-text-v1` | cell | tet | - | 0 … 1 | düşük | uyarı 0.75, hata 0.9 (Fluent UG 6.3.3.4 bantları) | (V_opt - V)/V_opt, V_opt = 8√3 R^3/27 (aynı çevrel yarıçaplı eşkenar tet) | [ANSYS Fluent User's Guide 2024 R2 6.3.3.4](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/tgd_user_report.html) — Equilateral-Volume-Based Skewness (Eq. 6-1) | fixture |
| `fluent_equiangle_skewness` | Normalize eşaçı sapması (Normalized Equiangle Deviation) | fluent-skewness / `fluent-2024R2-ug-text-v1` | cell | tet, pyramid, prism, hex | - | 0 … 1 | düşük | uyarı 0.75, hata 0.9 (Fluent UG 6.3.3.4 bantları) | max((θmax-θe)/(180-θe), (θe-θmin)/θe), θe=60 (üçgen), 90 (dörtgen); hücre: yüzlerin maks. | [ANSYS Fluent User's Guide 2024 R2 6.3.3.4](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/tgd_user_report.html) — Normalized Equiangle Skewness (Eq. 6-2) | fixture |
| `fluent_face_skewness` | Yüz çarpıklığı (Fluent face skewness) | fluent-skewness / `fluent-2024R2-ug-text-v1` | face | tri, quad | - | 0 … 1 | düşük | uyarı 0.75, hata 0.9 (Fluent UG 6.3.3.4 bantları) | Eq. 6-2, θe=60/90; çokgen N/A | [ANSYS Fluent User's Guide 2024 R2 6.3.3.4](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/tgd_user_report.html) — Normalized Equiangle Skewness (Eq. 6-2), yüzler | fixture |
| `fluent_face_orthogonal_quality` | Yüz ortogonal kalitesi (surface Orthogonal Quality) | fluent-orthogonal / `fluent-2024R2-ug-text-v1` | face | tri, quad, polygon | - | -1 … 1 | yüksek | uyarı 0.25, hata 0.1 (hücre OQ bantlarıyla aynı (Fluent UG 6.3.3.4)) | min_i A_i.e_i/(‖A_i‖‖e_i‖), A_i = kenar x yüz normali (düzlem içi dış normal) | [ICEM CFD help 'Orthogonal Quality' (2D/yüzey), Fluent UG 6.3.3.4 Fig. 6.21](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/icm_help/iedit_fluentortho.html) — 2D surface meshes: edge normal A_i, face centroid -> edge centroid e_i | fixture |
| `fluent_aspect_ratio` | Fluent en-boy oranı (FLUENT Aspect Ratio) | fluent / `fluent-2024R2-ug-text-v1` | cell | tet, pyramid, prism, hex, polyprism, polyhedron | - | 1 … ∞ | düşük | uyarı 35 (Fluent 6.3 UG 6.2.2: enerji çözümünde < 35:1 önerisi) | max/min { ‖n_f.(x_f - C)‖ } ∪ { ‖x_v - C‖ }; birim küp 0.866/0.5 = 1.732 | [ANSYS Fluent User's Guide 2024 R2 6.2.2 ve 6.3.3.4 (Fig. 6.22)](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/flu_ug_GridQuality.html) — Aspect ratio (solution mode) / Fluent Aspect Ratio (meshing mode) | fixture (birim küp = √3) |
| `fluent_aspect_ratio_meshing` | En-boy oranı (Fluent Meshing Aspect Ratio) | fluent / `fluent-2024R2-ug-text-v1` | cell | — (N/A) | - | 1 … ∞ | düşük | — | **N/A** (gerekçe aşağıda) | [ANSYS Fluent User's Guide 2024 R2 6.3.3.4](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/tgd_user_report.html) — Aspect Ratio | none |
| `fluent_edge_ratio` | Kenar oranı (Edge Ratio) | fluent / `fluent-2024R2-ug-text-v1` | cell | tet, pyramid, prism, hex, polyprism, polyhedron | - | 1 … ∞ | düşük | — | en uzun kenar / en kısa kenar (hücrenin tüm yüz kenarları) | [ANSYS Fluent User's Guide 2024 R2 6.3.3.4](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/tgd_user_report.html) — Edge Ratio | fixture |
| `fluent_face_edge_ratio` | Yüz kenar oranı (face Edge Ratio) | fluent / `fluent-2024R2-ug-text-v1` | face | tri, quad, polygon | - | 1 … ∞ | düşük | — | en uzun / en kısa kenar | [ANSYS Fluent User's Guide 2024 R2 6.3.3.4](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/tgd_user_report.html) — Edge Ratio | fixture |
| `fluent_size_change` | Boyut değişimi (Size Change) | fluent / `fluent-2024R2-ug-text-v1+pm-reduction` | cell | tet, pyramid, prism, hex, polyprism, polyhedron | - | 1 … ∞ | düşük | — | maks_n max(V_n/V, V/V_n) (yüz komşuları) *Not: Kılavuz hücre hacminin her komşuya oranını tanımlar; hücre başına indirgeme (simetrik maks, >= 1) bu ürünün seçimidir ve Fluent ile birebir aynı olduğu doğrulanmadı.* | [ANSYS Fluent User's Guide 2024 R2 6.3.3.4](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/tgd_user_report.html) — Size Change | fixture (BL büyüme oranı) |
| `fluent_face_size_change` | Yüz boyut değişimi (surface Size Change) | fluent / `fluent-2024R2-ug-text-v1+pm-reduction` | boundary-face | tri, quad, polygon | - | 1 … ∞ | düşük | — | maks_n max(A_n/A, A/A_n), kenar komşusu sınır yüzleri *Not: indirgeme ürün seçimi* | [ANSYS Fluent User's Guide 2024 R2 6.3.3.4](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/tgd_user_report.html) — Size Change | fixture |
| `fluent_squish` | Hücre squish indeksi (cell squish) | fluent / `fluent-2024R2-ug-text-v1` | cell | tet, pyramid, prism, hex, polyprism, polyhedron | - | 0 … 2 | düşük | hata 0.99 (Fluent 6.3 UG 6.2.2: maks. hücre squish < 0.99) | maks_i (1 - A_i.f_i/(‖A_i‖‖f_i‖)) *Not: Vektörler (yüz birim alan vektörü, hücre->yüz merkezi) metinde; '1 - cos' biçimi Fluent 6.3 metninden ('1'e yakın = en kötü') ve Ortho Skew tanımından çıkarıldı (Eq. 6-3 görseli alınamadı).* | [ANSYS Fluent User's Guide 2024 R2 6.3.3.4 (Eq. 6-3) ve Fluent 6.3 UG 6.2.2](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/tgd_user_report.html) — Squish | fixture |
| `fluent_face_squish` | Yüz squish indeksi (face squish) | fluent / `fluent-2024R2-ug-text-v1` | face | tri, quad, polygon | - | 0 … 2 | düşük | hata 0.99 (Fluent 6.3 UG 6.2.2) | 1 - A.c/(‖A‖‖c‖), c = komşu hücre merkezleri arası *Not: squish ile aynı biçim varsayımı* | [ANSYS Fluent User's Guide 2024 R2 6.3.3.4 (Eq. 6-3)](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/tgd_user_report.html) — Squish (face) | fixture |
| `fluent_warp` | Çarpılma (Warp) | fluent / `fluent-2024R2-ug-text-v1` | face | — (N/A) | - | 0 … 1 | düşük | — | **N/A** (gerekçe aşağıda) | [ANSYS Fluent User's Guide 2024 R2 6.3.3.4](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/tgd_user_report.html) — Warp (Eq. 6-4) | none |
| `fluent_dihedral_angle` | Dihedral açı (Dihedral Angle) | fluent / `fluent-2024R2-ug-text-v1` | boundary-face | tri, quad, polygon | deg | 0 … 180 | düşük | — | yüz başına maks açı(n_f, n_g), g = kenar komşusu sınır yüzleri *Not: 'Komşu yüz' kenar paylaşan sınır yüzü olarak yorumlandı (tüm zone'lar).* | [ANSYS Fluent User's Guide 2024 R2 6.3.3.4](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/tgd_user_report.html) — Dihedral Angle | fixture |
| `fluent_icemcfd_quality` | ICEM CFD kalitesi (ICEMCFD Quality) | fluent / `fluent-2024R2-ug-text-v1` | cell | — (N/A) | - | 0 … 2 | düşük | — | **N/A** (gerekçe aşağıda) | [ANSYS Fluent User's Guide 2024 R2 6.3.3.4](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/tgd_user_report.html) — ICEM CFD Quality | none |
| `fluent_enhanced_orthogonal_quality` | Gelişmiş ortogonal kalite (Enhanced Orthogonal Quality) | fluent-orthogonal / `fluent-2024R2-ug-text-v1` | cell | — (N/A) | - | -∞ … 1 | yüksek | — | **N/A** (gerekçe aşağıda) | [ANSYS Fluent User's Guide 2024 R2 6.2.2 / 6.3.3.4](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/flu_ug_GridQuality.html) — enhanced-orthogonal-quality | none |
| `issue_free_faces` | Serbest yüzler (Free Faces) | issue / `pm-issue-v1` | boundary-face | tri, quad, polygon | kenar sayısı | 0 … ∞ | düşük | hata 0.5 (kapalı yüzeyde serbest kenar olmamalı) | yalnız 1 sınır yüzünce kullanılan kenar sayısı | kapalı sınır yüzeyi topolojisi — Diagnostics: Free Faces | fixture |
| `issue_multi_faces` | Çoklu bağlı yüzler (Multi Faces) | issue / `pm-issue-v1` | boundary-face | tri, quad, polygon | kenar sayısı | 0 … ∞ | düşük | hata 0.5 (manifold yüzeyde kenar en çok 2 yüzce paylaşılır) | > 2 sınır yüzünce paylaşılan kenar sayısı | kapalı sınır yüzeyi topolojisi — Diagnostics: Multi Faces | fixture |
| `issue_invalid_normals` | Geçersiz normaller (Invalid Normals) | issue / `pm-issue-v1` | boundary-face | tri, quad, polygon | bayrak | 0 … 1 | düşük | hata 0.5 (sınır normali alan dışına bakmalı) | S.(x_f - C_P) <= 0 | [OpenFOAM yönelim kuralı (normal owner dışına)](https://develop.openfoam.com/Development/openfoam/-/tree/OpenFOAM-v1912/src/OpenFOAM/meshes/primitiveMesh) — Diagnostics: Invalid Normals | fixture |
| `issue_isolated_cells` | Yalıtılmış hücreler (Isolated Cells) | issue / `pm-issue-v1` | cell | tet, pyramid, prism, hex, polyprism, polyhedron | bayrak | 0 … 1 | düşük | hata 0.5 (her hücrenin en az bir yüz komşusu olmalı) | iç/cyclic yüzü olmayan hücre; aggregates['regions'] = bağlı bölge sayısı | hücre-yüz bağlantısı — Diagnostics: Isolated Cells | fixture |
| `issue_domain_extents` | Alan sınırları (Domain Extents) | issue / `pm-issue-v1` | cell | tet, pyramid, prism, hex, polyprism, polyhedron | - | 0 … 0 | düşük | — | kullanılan noktaların sınır kutusu (aggregates) | nokta koordinatları — Diagnostics: Domain Extents | OpenFOAM checkMesh bounding box |
| `issue_self_intersections` | Öz kesişimler (Self Intersections) | issue / `pm-issue-v1` | boundary-face | — (N/A) | - | 0 … ∞ | düşük | — | **N/A** (gerekçe aşağıda) | Fluent Meshing Diagnostics Tools — Diagnostics: Öz kesişimler (Self Intersections) | none |
| `issue_self_proximity` | Öz yakınlık (Self Proximity) | issue / `pm-issue-v1` | boundary-face | — (N/A) | - | 0 … ∞ | düşük | — | **N/A** (gerekçe aşağıda) | Fluent Meshing Diagnostics Tools — Diagnostics: Öz yakınlık (Self Proximity) | none |
| `issue_point_contacts` | Nokta temasları (Point Contacts) | issue / `pm-issue-v1` | boundary-face | — (N/A) | - | 0 … ∞ | düşük | — | **N/A** (gerekçe aşağıda) | Fluent Meshing Diagnostics Tools — Diagnostics: Nokta temasları (Point Contacts) | none |

### N/A (uygulanmayan) ölçütler ve gerekçeleri

- **`fluent_aspect_ratio_meshing`** — En-boy oranı (Fluent Meshing Aspect Ratio): Fluent Meshing 'Aspect Ratio' her eleman türü için ayrı tanımlanır (tri, tet, quad, hex) fakat tür bazlı formüller yalnız denklem görsellerinde; metin yalnız 'en uzun / en kısa kenar' der. Bu genel ifade Edge Ratio ile aynı formül olur; iki farklı ada aynı formülü bağlamamak için N/A. Çokyüzlü hücre için tanım yok. Belgelenmiş alternatif: 'FLUENT Aspect Ratio'.
- **`fluent_warp`** — Çarpılma (Warp): Warp (Eq. 6-4) yalnız dörtgenler için; denklem yalnız görsel olarak yayınlanmış (simgeler: en iyi düzlemden sapma ve kenar orta noktalarını birleştiren doğru parçalarının uzunlukları) ve birleşim biçimi metinden çıkarılamıyor. Tahmin edilmiş formül Fluent Warp olarak sunulmadı. Düzlemsellik için OpenFOAM 'of_face_flatness' kullanılabilir.
- **`fluent_icemcfd_quality`** — ICEM CFD kalitesi (ICEMCFD Quality): ICEM CFD Quality, ICEM'e özgü determinant / max orthogls / max warpgls bileşenlerinin birleşimidir; bu bileşenlerin formülleri Fluent kılavuzu metninde yok (yalnız aralık 0-2 ve tür bazlı bileşen adları) ve çokyüzlü hücre için tanım yok. Belgelenmiş tanım olmadan uygulanmadı.
- **`fluent_enhanced_orthogonal_quality`** — Gelişmiş ortogonal kalite (Enhanced Orthogonal Quality): Enhanced Orthogonal Quality: kılavuz yalnız üç bileşeni (yüz ortogonalliği, yerel kenar şekli, yüz normallerinin değişimi) sayar ve aralığı negatif değerleri de içerir; birleşim formülü yayınlanmamış. Standart OQ'nun yeniden adlandırılması değildir; uygulanmadı.
- **`issue_self_intersections`** — Öz kesişimler (Self Intersections): Yüzey ağı kesişim/yakınlık kontrolü: üçgen-üçgen kesişim ve mesafe sorguları için uzamsal arama yapısı gerekir; bu modülde doğrulanmış bir uygulama yok.
- **`issue_self_proximity`** — Öz yakınlık (Self Proximity): Yüzey ağı kesişim/yakınlık kontrolü: üçgen-üçgen kesişim ve mesafe sorguları için uzamsal arama yapısı gerekir; bu modülde doğrulanmış bir uygulama yok.
- **`issue_point_contacts`** — Nokta temasları (Point Contacts): Yüzey ağı kesişim/yakınlık kontrolü: üçgen-üçgen kesişim ve mesafe sorguları için uzamsal arama yapısı gerekir; bu modülde doğrulanmış bir uygulama yok.

## 3. Fluent skewness ↔ OpenFOAM skewness, Orthogonal Quality ↔ non-orthogonality

| | OpenFOAM | Fluent |
|---|---|---|
| Diklik | **non-orthogonality açısı** θ (derece, yüz başına, düşük iyi): θ = acos(d·S/(‖d‖‖S‖)), d hücre merkezlerini birleştirir. Sınır yüzlerinde tanımsız (N/A). Ürün hedefi θ ≤ 70°. | **Orthogonal Quality** (hücre başına, −1…1, yüksek iyi): hücrenin tüm yüzleri üzerinden min( cos(A_i, f_i), cos(A_i, c_i) ); f_i hücre merkezi→yüz merkezi, c_i hücre merkezi→komşu merkezi (sınırda yalnız f_i). Tet/prizma/piramitte ayrıca min(·, 1 − skewness). Fluent bantları: <0.25 kötü, ~0 dejenere. |
| Çarpıklık | **skewness** (yüz başına, 0…∞, düşük iyi, hedef ≤ 4): merkezleri birleştiren doğrunun yüzü kestiği nokta ile yüz merkezi arasındaki uzaklık / yüz boyutu. | **Skewness** (hücre/yüz, 0…1, düşük iyi): şekil bozukluğu — tet'te eşhacim sapması (V_opt−V)/V_opt, diğerlerinde normalize eşaçı sapması. Çokyüzlüde tanımsız (N/A). |

Ölçekler ve yönler farklıdır; kayıtta ayrı `metric_id`, ayrı eşik ve ayrı `good_direction` taşırlar
(`of_non_orthogonality` 70°/90°, `of_skewness` 4; `fluent_orthogonal_quality` 0.25/0.1, `fluent_skewness`
0.75/0.9). cos(θ) hiçbir yerde "Fluent OQ" diye adlandırılmaz: OQ hücre türüne göre farklı kural kullanır ve
yüz–merkez (f_i) terimlerini de içerir.

**Çalışılmış örnek 1 — kesmeli hex çifti** (test `test_sheared_hex_pair`): iki birim küp x yönünde
yan yana, y' = y + x·tan30° kesmesi. Paylaşılan yüz x = 1 düzleminde kalır (normal (1,0,0)); merkezler
(0.5, 0.5+0.5t), (1.5, 0.5+1.5t) → d = (1, t, 0):

- OpenFOAM non-orthogonality = 30.000° ; OpenFOAM skewness = 0 (d doğrusu yüz merkezinden geçer).
- Fluent OQ = cos30° = 0.8660 her iki hücrede (tüm yüzlerde cos(A,f) = cos(A,c) = cos30°; hex kuralı).
- Fluent equiangle skewness = 1/3 (yan yüzler 60°/120° paralelkenar: max((120−90)/90, (90−60)/90)).

Aynı hücre için OpenFOAM "çarpık değil" (skewness 0) derken Fluent skewness 0.333 verir: iki aile farklı
şeyi ölçer.

**Çalışılmış örnek 2 — merkez kayması** (test `test_skewness_by_construction`): ikinci hücrenin uzak yüzü
δ = 0.4 kaydırılmış (küpün afin görüntüsü, merkez (1.5, 0.5+δ/2, 0.5)). Elle: d = (1, δ/2, 0), doğru x = 1
düzlemini y = 0.5+δ/4'te keser, |sv| = δ/4, fd = 0.5 → OpenFOAM skewness = δ/2 = **0.200**; açı =
atan(δ/2) = **11.31°**. Fluent OQ: 0.9806 (küp) ve 0.9285 (çarpık hücre), Fluent equiangle skewness 0 ve
0.242.

## 4. Non-orthogonality ortalaması farkı (polyMesher 13.56° ↔ checkMesh 17.98°)

checkMesh v1912 (`polyMesh::checkFaceOrthogonality`) ortalamayı **açılar** üzerinden değil **kosinüsler**
üzerinden alır ve sonra açıya çevirir: `average = acos( mean(cos θ_f) )`; toplam iç yüzler + cyclic çiftlerin
ana (owner) tarafı üzerindendir, cyclic olmayan sınır yüzleri sayılmaz. polyMesher'in kendi raporu ise
`mean(θ_f)` yazar. acos [0,1] aralığında içbükey olduğundan (Jensen) acos(mean cos) ≥ mean(acos) olur; fark
dağılımın genişliğiyle büyür. Doğrulama (pmgui `of_non_orthogonality` aggregates):

| mesh | mean(θ) (polyMesher) | acos(mean cos) (pmgui) | checkMesh |
|---|---|---|---|
| kutu (29 760 hücre) | 10.74 | 15.0572 | 15.0572 |
| sektör, cyclic (8 100) | 12.11 | 16.1563 | 16.1563 |
| swirler (129 832) | 13.56 | 17.9847 | 17.9847 |
| swirler büyük (438 866) | 8.575 | 13.8087 | 13.8087 |

Cyclic olmayan sınır yüzlerini cos = 1 ile ortalamaya katmak swirler'de 17.62° verir (checkMesh ile uyuşmaz);
bu da ortalama kümesinin "iç + ana coupled yüzler" olduğunu gösterir. Her iki büyüklük raporda ayrı adla
durur: `checkmesh_average_deg` ve `mean_angle_deg`. polyMesher raporunun checkMesh ile karşılaştırılabilmesi
için C++ tarafında da acos(mean cos) yazılmalıdır (bu ajan polyMesher.cpp'yi değiştirmedi).

## 5. Doğrulama

### 5.1 Analitik fikstürler — `tests/test_quality_fixtures.py` (24 test, hepsi geçti)

`python3 -m unittest tests.test_quality_fixtures` (pytest de çalışır). Beklenen değerler formülün yeniden
uygulanmasıyla değil, fikstür geometrisinden elle türetilmiştir (yorumlarda türetme):

| fikstür | doğrulanan |
|---|---|
| düzenli tet (kenar 2√2) | equivolume = equiangle = 0, OQ = 1, V = 8/3, Fluent AR = R/r = 3, edge ratio 1 |
| eksen üzerinde basıklaştırılan tet (h → 0.02) | equivolume = 1 − V/V_opt, R = (h²+1/3)/(2h) kapalı biçimden; monoton artış; tet OQ = 1 − skew (min kuralı), IOQ = skew, Ortho Skew ≠ IOQ |
| sliver tet | equiangle = 0.25 (45/45/90 yüzler) iken equivolume ≈ 1 − (4e/6)/V_opt → tet varsayılan yönteminin gerekçesi |
| birim küp | V = 1, Fluent AR = √3 (kılavuz örneği 0.866/0.5), OpenFOAM AR = 1, OQ = 1, açıklık 0 |
| 3×3×3 küp bloğu | merkez hücre determinantı = 1 (2I → det 8 → /8), iç açı 0 |
| kesmeli hex çifti 30° | açı 30°, OpenFOAM skewness 0, OQ = cos30° |
| uzatılmış hex 1×1×10 | OpenFOAM AR = 10, Fluent AR = √102, edge ratio = 10 (üç farklı sayı) |
| merkez kaymalı çift δ = 0.4 | OpenFOAM skewness = δ/2, açı = atan(δ/2) |
| eğer (saddle) dörtgen w = 0.5 | düzlemsellik = 1/√(1+w²), alan 4, equiangle = (90−θ)/90, cos θ = w²/(1+w²); Fluent Warp N/A |
| ince üçgen prizma t = 0.01 | OpenFOAM AR = 1/(2t) = 50, Fluent AR = √(1/3+(t/2)²)/(t/2), equiangle 0, OQ 1 |
| 3 katmanlı altıgen prizma (büyüme 1.2) | polyprism sınıfı, size change = 1.2, hacim oranı 1/1.2, BL kapsamı katman 1-2-3, Fluent skewness N/A (sıfır değil, NaN + gerekçe), OQ 1 |
| ters çevrilmiş hex | hacim −1 ham saklanır, invalid sayacı 1, istatistik/histogram/select dışı, piramit hacimleri negatif, 6 geçersiz normal |
| sıfır yükseklikli prizma | 3 dejenere yüz (invalid), hücre ölçütleri invalid |
| karma mesh hex+pyramid+tet+polyhedron | tür sınıflandırması, Fluent skewness N/A yalnız çokyüzlüde, equivolume yalnız tet'te, by_zone, yalıtılmış hücreler ve 3 bölge |
| desteklenmeyen / bilinmeyen ölçüt, yanlış alan | N/A + gerekçe (değer NaN, asla 0), `UnknownMetricError`, `WrongDomainError` |
| boş mesh, boş kapsam | sayaçlar 0, histogram/rapor hatasız |
| zone'lar, kapsam, predicate | patch üyeliği / komşuluk, by_zone anahtarları |
| histogram korunumu | 4 aralıkta `sum + below + above == n_valid`, `select_bin` sayıları = kutu sayıları |
| rapor kimliği | yazılan polyMesh'in parmak izi = sha256(dosyalar), JSON/CSV başlığında parmak izi, tanım sürümü, birim, kapsam, zaman |
| iş parçacığı | 4 eşzamanlı değerlendirme bit düzeyinde aynı |
| doğrulama | açık hücre (`cell_not_closed`) + 4 serbest yüz, aralık dışı neighbour, patch boşluğu |
| kayıt | iki UI listesindeki tüm adlar + iki tet yöntemi kayıtlı, hiçbir evaluator iki ada bağlı değil |

### 5.2 OpenFOAM checkMesh v1912 çapraz kontrolü

`tests/test_quality_openfoam_crosscheck.py <case>…` (unittest olarak `PM_CROSSCHECK_CASES` ile). Mesh'ler
`./polyMesher` ile üretildi; checkMesh `-allGeometry -allTopology -writeAllFields` ile çalıştırıldı.
Tüm büyüklükler checkMesh'in yazdığı 6 anlamlı basamağa kadar aynıdır (sol checkMesh / sağ pmgui):

| büyüklük | kutuCase checkMesh / pmgui | secCase checkMesh / pmgui | foamCase checkMesh / pmgui | bigCase checkMesh / pmgui |
|---|---|---|---|---|
| max_non_ortho | 62.375 / 62.375 | 61.495 / 61.495 | 64.8889 / 64.8889 | 64.9723 / 64.9723 |
| avg_non_ortho | 15.0572 / 15.0572 | 16.1563 / 16.1563 | 17.9847 / 17.9847 | 13.8087 / 13.8087 |
| max_skewness | 1.48665 / 1.48665 | 1.60741 / 1.60741 | 3.52239 / 3.52239 | 3.54965 / 3.54965 |
| min_volume | 1.70859e-11 / 1.70859e-11 | 6.79075e-11 / 6.79075e-11 | 6.21917e-13 / 6.21917e-13 | 3.95624e-13 / 3.95624e-13 |
| max_volume | 2.89701e-09 / 2.89701e-09 | 6.64166e-08 / 6.64166e-08 | 1.59988e-06 / 1.59988e-06 | 2.37977e-07 / 2.37977e-07 |
| total_volume | 1.50004e-05 / 1.50004e-05 | 1.78492e-05 / 1.78492e-05 | 0.00105659 / 0.00105659 | 0.00105659 / 0.00105659 |
| max_aspect | 7.10281 / 7.10281 | 9.28597 / 9.28597 | 30.6326 / 30.6326 | 23.4714 / 23.4714 |
| min_det | 0.189856 / 0.189856 | 0.0708914 / 0.0708914 | 0.00243016 / 0.00243016 | 0.0018267 / 0.0018267 |
| avg_det | 12.1108 / 12.1108 | 6.99226 / 6.99226 | 7.49726 / 7.49726 | 7.77176 / 7.77176 |
| min_weight | 0.207013 / 0.207013 | 0.159543 / 0.159543 | 0.0332278 / 0.0332278 | 0.0310483 / 0.0310483 |
| avg_weight | 0.460508 / 0.460508 | 0.440635 / 0.440635 | 0.440902 / 0.440902 | 0.451998 / 0.451998 |
| n_weight_fail | 0 / 0 | 0 / 0 | 4 / 4 | 2 / 2 |
| min_volratio | 0.0802999 / 0.0802999 | 0.0498118 / 0.0498118 | 0.0116507 / 0.0116507 | 0.0083531 / 0.0083531 |
| n_concave_cells | 2039 / 2039 | 1110 / 1110 | 10090 / 10090 | 28511 / 28511 |
| n_face_tets | 0 / 0 | 0 / 1 (*) | 73 / 74 (*) | 34 / 35 (*) |
| min_flatness | 0.734321 / 0.734321 | 0.641607 / 0.641607 | 0.620698 / 0.620698 | 0.555203 / 0.555203 |
| avg_flatness | 0.996049 / 0.996049 | 0.995583 / 0.995583 | 0.99384 / 0.99384 | 0.995614 / 0.995614 |
| n_warped | 8 / 8 | 11 / 11 | 839 / 839 | 1252 / 1252 |
| n_concave_faces | 332 / 332 | 165 / 165 | 8653 / 8653 | 14406 / 14406 |
| min_edge | 1.63442e-05 / 1.63442e-05 | 3.50148e-05 / 3.50148e-05 | 3.87914e-06 / 3.87914e-06 | 3.56346e-06 / 3.56346e-06 |
| polyMesher-style mean(angle) | 10.74 | 12.11 | 13.56 | 8.575 |
| face-tet roundoff band | 0 | 1 | 2 | 4 |
kutuCase 29760 152825 {'nonOrthoAngle': '1.9e-05', 'skewness': '4.9e-06', 'cellVolume': '5.0e-06', 'aspectRatio': '3.9e-06', 'cellDeterminant': '4.9e-06', 'cellVolumeRatio': '4.4e-06', 'faceWeight(owner-side)': '1.7e-06'} {'read_s': 0.10310011699993993, 'eval_s': 1.2265983829997822}

(*) Yüz-tet sayısı: pmgui owner tarafı yüz-merkezi ayrışımı + `findSharedBasePoint` taban noktası
araması uygular (swirler'de 51 + 23 yüz, checkMesh kümesinin 73 yüzünün tamamını içerir). Fark eden yüzler
yalnız kalite değeri |q| ≤ 1e-15 olan yüzlerdir (yuvarlama bandı: neredeyse sıfır hacimli tet, işaret iki kodda
tekrarlanamaz; sırasıyla 1, 2, 4 yüz). Bu bant `n_failed_roundoff_band` olarak raporlanır.

Hücre alanı karşılaştırması (checkMesh `-writeAllFields`, maks. bağıl fark; checkMesh 6 basamak yazar):
nonOrthoAngle, skewness, cellVolume, aspectRatio, cellDeterminant, cellVolumeRatio ve (owner-tarafı
enterpolasyon ağırlığı olarak) faceWeight alanlarının tümü dört mesh'te ≤ 2.6e-5 (çoğu ≤ 5e-6). Bulgular:
checkMesh'in yazdığı `cellDeterminant` |det|/8'dir (her hücrede oran tam 8; kayıt bu normu kullanır),
`faceWeight` alanı checkMesh raporundaki min(dN,dP)/(dN+dP) değil, hücre yüzleri üzerinden owner-tarafı
dN/(dP+dN) ağırlığının minimumudur; checkMesh düzlemsellik ortalaması yalnız >3 köşeli yüzler üzerindendir.

### 5.3 Fluent Orthogonal Quality — canlı gözlem karşılaştırması

`tests/fluent_oq_reference_check.py swirler_poly_bl3.msh.h5 --spec SARTNAME.txt` (referans değerler kodda
değil, şartname metninden okunur). Panel ayarı (07/08 görselleri): Diagnostics Tools, Issue = Cell Quality,
Measure = Orthogonal, Auto Set Range, tüm hücreler (tek hücre zonu `component1-fluid_cfd`, 231 300 hücre);
dosyadaki tüm hücreler `elementType 7` (polyhedron) olduğundan Fluent kuralı OQ = orthogonality'dir.

| | Fluent 2023 R1 (canlı) | pmgui (belgelenmiş tanım) | fark |
|---|---|---|---|
| min | 0.2011593 | 0.2006228 | −5.4e-4 |
| max | 0.99999955 | 0.99999955 | 1e-9 |
| mean | 0.92297999 | 0.92298217 | +2.2e-6 |
| hücre | 231 300 | 231 300 (invalid 0, N/A 0) | 0 |

| kutu | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
|---|---|---|---|---|---|---|---|---|---|---|
| Fluent | 119 | 244 | 656 | 1416 | 2491 | 4722 | 10936 | 13869 | 30074 | 166773 |
| pmgui, Fluent aralığı [0.2011593, 0.99999955] | 118 | 244 | 657 | 1417 | 2487 | 4719 | 10938 | 13868 | 30074 | 166775 |
| pmgui, kendi [min, max] aralığı | 119 | 242 | 650 | 1415 | 2490 | 4706 | 10942 | 13856 | 30069 | 166811 |

Aynı aralıkta toplam mutlak kutu farkı 15 hücre / 231 300 (2 hücre Fluent min'inin altında). Belgelenmiş
varyant matrisi (yüz merkezi: alan merkezi / köşe ortalaması; hücre merkezi: hacim merkezi / yüz merkezleri
ortalaması / köşe ortalaması; sınır: f-terimi / yok sayma) içinde en iyi uyum açık farkla belgelenmiş
varsayılandadır (L1 = 15; ikinci en iyi 337, diğerleri 28 000–52 000; min 0.003–0.15). Kalan fark açıklanamamış
olarak raporlanır: en kötü hücre (ID 123537, Fluent 123538) bir üçgen yüzün f-teriminden gelir; komşu yüzleri
düzlemsel değildir (düzlemsellik 0.97), dolayısıyla fark hücre hacim merkezinin düzlemsel olmayan yüzlerde
farklı ayrıştırılmasından kaynaklanıyor olabilir (üçgen-fan ayrışımlı hacim merkezi denendi: min 0.1957,
L1 95, daha kötü). Hiçbir referans sayısı koda yazılmamış, belgelenmemiş bir düzeltme katsayısı kullanılmamıştır.

## 6. Örnek rapor (swirler, `fluent_orthogonal_quality`, kapsam `patch=swirler_wall`)

`python -m pmgui.quality run/foamCase --metric fluent_orthogonal_quality --scope patch=swirler_wall --json oq.json --csv oq.csv`

JSON (kısaltılmış):

```json
{
 "header": {
  "mesh_fingerprint": "cbf807f1a1e947fbd4a037ab34fa392187a3f4d24778c7cee668cb81026eb5e6",
  "fingerprint_definition": "sha256(points|faces|owner|neighbour|boundary)",
  "length_unit": "m",
  "metric_id": "fluent_orthogonal_quality",
  "display_name": "Ortogonal kalite (Orthogonal Quality)",
  "family": "fluent-orthogonal",
  "definition_version": "fluent-oq-2024R2-v1",
  "entity_domain": "cell", "units": "-", "good_direction": "high", "theoretical_range": [-1.0, 1.0],
  "thresholds": {"warn": 0.25, "fail": 0.1, "source": "Fluent UG 2024R2 6.3.3.4 bantları ...; Fluent 2023R1 hacim raporu 'cells (quality < 0.10)'"},
  "scope": "patch=swirler_wall",
  "timestamp_utc": "2026-11-19T18:17:36+00:00",
  "provenance": {"source": "ANSYS Fluent User's Guide 2024 R2 6.2.2 + 6.3.3.4; ...", "url": "https://ansyshelp.ansys.com/...", "...": "..."}
 },
 "summary": {"count": 17495, "valid": 17495, "invalid": 0, "na": 0,
             "min": 0.04895, "max": 0.99996, "mean": 0.85602,
             "percentiles": {"p1": 0.350495, "p5": 0.522775, "p50": 0.936158, "p95": 0.999091, "p99": 0.999743},
             "beyond_warn": 107, "beyond_fail": 34, "na_breakdown": {}, "invalid_breakdown": {}},
 "histogram": {"edges": [0.048952, 0.144053, "...", 0.999962],
               "counts": [52, 48, 58, 211, 524, 770, 1845, 2304, 1771, 9912],
               "below": 0, "above": 0, "n_valid": 17495, "edge_convention": "[e_k, e_k+1), son kutu kapalı"},
 "worst": [{"id": 25828, "value": 0.048952}, {"id": 11674, "value": 0.049197}, {"id": 7062, "value": 0.049482}],
 "by_zone": {"type:hex": {"count": 130, "min": 0.2423, "mean": 0.6549, "...": "..."},
             "type:polyprism": {"count": 13472, "min": 0.04895, "mean": 0.9050, "...": "..."}, "...": "..."}
}
```

CSV (ilk satırlar):

```
# mesh_fingerprint: cbf807f1a1e947fbd4a037ab34fa392187a3f4d24778c7cee668cb81026eb5e6
# fingerprint_definition: sha256(points|faces|owner|neighbour|boundary)
# mesh_source: .../foamCase/constant/polyMesh
# metric_id: fluent_orthogonal_quality
# display_name: Ortogonal kalite (Orthogonal Quality)
# definition_version: fluent-oq-2024R2-v1
# entity_domain: cell
# units: -
# length_unit: m
# scope: patch=swirler_wall
# timestamp_utc: 2026-11-19T18:17:36+00:00
id,native_id,value,status,reason,zone
0,0,0.9971841906426767,valid,,polyprism
1,1,0.9693942514424739,valid,,polyprism
```

## 7. Performans (2 çekirdek, başka işlerle paylaşımlı; saniye)

| mesh | hücre / yüz | okuma | geometri | 10 varsayılan ölçüt | tüm uygulanan ölçütler (ek) |
|---|---|---|---|---|---|
| swirler | 129 832 / 606 889 | 0.36 | 0.56 | 1.8 | +4.3 |
| swirler büyük (`faceSizing uniform`, maxSize 4.4) | 438 866 / 2 043 875 | 1.36 | 1.84 | 5.9 | +13.1 |
| Fluent h5 (231 300 / 1 216 458) | | 1.8 | — | OQ dahil 2.9 | |

Varsayılan set: `of_non_orthogonality, of_skewness, cell_volume, of_aspect_ratio, of_face_weight,
of_volume_ratio, of_cell_determinant, fluent_orthogonal_quality, fluent_aspect_ratio, fluent_skewness`.
En pahalı isteğe bağlı ölçütler `of_face_tets` (taban noktası araması, ~6 s / 2M yüz) ve `of_concave_cells`
(~3.7 s). Bağlantı doğrulaması (`validate_mesh`, hücre kapalılığı dahil) 2M yüzde 2.5 s; parmak izi 0.1 s.
Yüz-köşe geçişleri 300 000 yüzlük parçalarla yapılır (bellek sınırlı); sonuçlar mesh başına önbellektedir,
kapsam değiştirmek yeniden hesap gerektirmez.

## 8. Sınırlamalar

- Yalnız 3-B mesh (empty/wedge patch'li 2-B mesh'lerde OpenFOAM 2-B dallanması uygulanmadı).
- ASCII polyMesh okunur; binary polyMesh açıkça `MeshFormatError` verir.
- Fluent `Size Change` hücre başına indirgemesi (simetrik maks oran) ürün seçimidir; Fluent ile birebir
  karşılaştırılmadı. Squish'in "1 − cos" biçimi Fluent 6.3 metninden çıkarılmıştır (Eq. 6-3 görseli alınamadı).
- Fluent `Dihedral Angle` için "komşu yüz" kenar paylaşan sınır yüzü olarak yorumlandı.
- Self intersection / proximity / point contact kontrolleri uygulanmadı (N/A).
- Prizma/tet/piramit hücreleri olan mesh'lerde OQ'ya giren skewness terimi Fluent Meshing'in tür bazlı
  skewness'idir (tet: seçilen tet yöntemi); bu kombinasyon Fluent'te bağımsız olarak karşılaştırılmadı (h5
  referansı tamamen polyhedral).


## 9. polyMesher CHECK kuralları (C++, v33.1)

pmgui ölçütlerinden bağımsız, `polyMesher.cpp` CHECK aşamasının (`checkQuality`, `QualityTracker`, `report`) geçerlilik kuralları:

| kural | tanım | etki |
|---|---|---|
| negatif hacim / negatif yüz piramidi / açıklık / sıra | `Quality::valid()` (v33'ten beri) | geçersiz |
| **4'ten az yüzlü hücre** (`Quality::nFewFaces`) | hücrenin yüz sayısı < 4: kapalı çokyüzlü değil (2 yüzlü hücre = sıfır kalınlıklı levha; hacmi 0 ya da yuvarlama artığı olduğundan pozitif-hacim kuralı görmez) | geçersiz; hücre `bad[]` işaretli; `[CHECK] yuz_az_hucre=N` + hücre numarası ve konumu |
| `[TOPOCHECK]` (çift yüz, manifold dışı / ters yönlü sınır kenarı, tekrarlı nokta) | `pm_topocheck.hpp` (v33.1'de report'tan taşındı, aynı sayım) | geçersiz (eskisi gibi) |
| göreli sıfır hacim | `V / köşegen³` ve `V / A_max^1.5` en küçükleri | **yalnız rapor**: `[CHECK] hacim_goreli_min=… hucre=… hacim_alan_orani_min=…` |

* Onarım puanı (AUTO-SURF, AUTO-BL, JT): `1000 × (negVol + negPyr + nFewFaces + topoloji kusuru)`. Topoloji sayımı artık puandan önce
  yapılır (v33'te `[TOPOCHECK]` puandan sonra çalıştığından tek kusuru çift yüz olan ağ puan 0 alırdı). Çift yüzün hücreleri,
  AUTO-BL'nin "katmana değen başarısız hücre" ölçütüne dahildir.
* Göreli hacim neden kural değil: yüksek en-boy oranlı geçerli BL hücreleri `V / köşegen³` ölçeğinde 1e-4 … 1e-9 aralığına iner
  (boru kabul vakası: 4e-7), gen5'teki kusurlu hücre 6e-11. Arada ölçülmüş güvenli eşik yok; eşik kararı regresyon + CRM + gen5
  dağılımından sonra (WP7).
* Yeni log satırları ve kayıt alanları (`kalite_ek`, `gmsh_gecersiz_eleman`) yalnız kusur varken ya da `diagnostics full`'da yazılır:
  geçerli ağda log ve kayıt v33 ile bayt bayt aynıdır.
* Gmsh `N elements remain invalid in surface S` uyarısı yüzey üretiminde yakalanır (`gmsh::logger`), konsola aynen basılmaya devam
  eder; `[SURFACE] gmsh_gecersiz_eleman yuz=S adet=N gecis=P` satırı ve kayıt alanı eklenir. **Tetikleyici değildir** (aynı geometrinin
  13 yüz boyutunda uyarı kusurlu iki koşuda yoktu, kusursuz koşularda vardı).
* Testler: `tests/cpp/topocheck_tests.cpp` (hücre yüz sayısı, çift yüz, açık kenar, bölge sayısı, Gmsh uyarı ayrıştırma),
  `tests/test_quality_fixtures.py::test_cells_with_fewer_than_four_faces_are_invalid` (pmgui `validate_mesh`, aynı kural).
