---
name: aj-a-workbench-ag-hucre-hucre-ayarlari-ve
description: "Workbench ağ hücresi: Hücre ayarları ve parametreler. polyMesher ağını MiHAD Workbench projesindeki Ağ (mesh) hücresi üzerinden kurar; cfg'yi hücre ayarına yazar, boyutları parametreleştirir, güncellemeyi başlatıp izler ve çıktı parametrelerini okur."
---

# Workbench ağ hücresi — Hücre ayarları ve parametreler

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-workbench-ag-hucre-amac`, `aj-a-workbench-ag-hucre-araclar`, `aj-a-workbench-ag-hucre-prosedur`, `aj-a-workbench-ag-hucre-kontroller`, `aj-a-workbench-ag-hucre-sik-yapilan-hatala`.

Gerçek projede (AeroJET) Ağ hücresi ayarlarında şu alanlar görülür; kesin alan listesini her zaman
`get_cell(cell="A:mesh")` ya da `mihad-canli` `settings_catalog(cell)` ile doğrula:

- `cfg_text`: cfg gövdesi (geometri ve yama satırları hariç; onları Workbench ekler). Katman yamaları için
  `layers ... patches @walls` yer tutucusu bütün `wall` yamalarına açılır.
- `cfg`: hücrenin yazdığı dosya, ör. `@files/dp0/Mesh/mesh/mesh.cfg`.

Workbench parametresi olarak açılabilen cfg anahtarları (parametre adı = cfg anahtarı):

| Girdi parametresi | Anlamı |
|---|---|
| `maxSize`, `minSize` | azami / asgari hücre boyutu (mm) |
| `growthRate`, `curvatureAngle`, `faceSizeRatio`, `featureAngle` | boyut geçişi ve özellik açıları |
| `maxNonOrtho`, `maxSkewness` | kalite sınırları |
| `volumeSizeScale`, `maxVolumeRatio`, `narrowFaceCells` | hacim ölçeği, komşu hacim oranı, dar yüz |
| `layers_n`, `layers_growth`, `layers_firstHeight`, `layers_transition`, `layers_aspectRatio` | sınır tabakası |

| Çıktı parametresi | Anlamı |
|---|---|
| `cells` | hücre sayısı |
| `orthogonal_quality_min` | en kötü ortogonal kalite |
| `non_orthogonality_max` | en büyük non-ortogonallik (derece) |
| `skewness_max` | en büyük çarpıklık |
| `tet_quality_min` | en kötü tet kalitesi |

`faceSize` ve `boiBody` satırları parametre değildir; `cfg_text` içinde düzenlenir.
