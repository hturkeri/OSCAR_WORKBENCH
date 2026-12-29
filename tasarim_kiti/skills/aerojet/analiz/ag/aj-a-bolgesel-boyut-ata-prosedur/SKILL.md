---
name: aj-a-bolgesel-boyut-ata-prosedur
description: "Bölgesel boyut atama: Prosedür. Yanma odası bölge tablosundan (delik çapı, swirler geçidi, yarık yüksekliği, liner yüksekliği) polyMesher genel ve yerel ağ boyutlarını (minSize, maxSize, faceSize, boiBody, boi, narrowFaceCells) kuralla türetip cfg'ye yazar."
---

# Bölgesel boyut atama — Prosedür

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-bolgesel-boyut-ata-amac`, `aj-a-bolgesel-boyut-ata-kural-tablosu-boyu`, `aj-a-bolgesel-boyut-ata-kontroller`, `aj-a-bolgesel-boyut-ata-sik-yapilan-hatala`, `aj-a-bolgesel-boyut-ata-ornek-gercek-vaka`.

1. Bölge tablosundaki ölçüleri ve seviye N'lerini bir betiğe ver; betik her satır için boyutu hesaplar ve
   `minSize` altında kalanları işaretler. Sayıyı metin içinde elle bölme.
2. `minSize`'ı en küçük yerel boyuta eşitle ya da onun altına al. `faceSize` değeri `minSize`'dan küçükse
   polyMesher onu `minSize`'a yükseltir (sessizce kabalaşır).
3. Yeni vaka: `create_cfg(path, geometry, patches, params={"minSize":..., "maxSize":..., "growthRate":...},
   extra_lines=["faceSize wall_jets 0.3", "boiBody volume 3 0.4", ...])`. `params` yalnız şu anahtarları kabul
   eder: `maxSize, minSize, growthRate, curvatureAngle, faceSizeRatio, featureAngle, maxNonOrtho, maxSkewness,
   volumeSizeScale, maxVolumeRatio, narrowFaceCells` ve `layers_n, layers_growth, layers_firstHeight,
   layers_transition, layers_aspectRatio`; diğerleri `extra_lines` ile gider.
   Mevcut vaka: `edit_cfg(cfg_path, set={...}, append=[...], dry_run=true)` ile önce farkı gör, sonra uygula.
4. `validate_cfg(cfg_path)` → hata yoksa `start_mesh_job(cfg_path, mode="surface")` ile yalnız yüzey ağını üret
   (hızlı). Yüzey ağında delik çevresindeki eleman sayısını ve dar yüzleri kontrol et.
5. Açık pencere varsa (`polymesher-canli`): `project_get` → `settings_set(sizing={...}, local=[{kind:"face",
   zone:"wall_jets", size:0.3}, {kind:"boi", source:"volume", body:3, size:0.4}])` → `ui_screenshot`.
   `local` listesi tümüyle değiştirilir; önce mevcut listeyi oku, sonra tamamını geri yaz.
6. Boyut tablosunu (bölge, ölçü, N, boyut, anahtar) çalışma notuna kaydet.
