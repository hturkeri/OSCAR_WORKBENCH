---
name: aj-a-bolgesel-boyut-ata-ornek-gercek-vaka
description: "Bölgesel boyut atama: Örnek (gerçek vaka: AeroJET-CC-R02 medium ağı, uzunluklar mm). Yanma odası bölge tablosundan (delik çapı, swirler geçidi, yarık yüksekliği, liner yüksekliği) polyMesher genel ve yerel ağ boyutlarını (minSize, maxSize, faceSize, boiBody, boi, narrowFaceCells) kuralla türetip cfg"
---

# Bölgesel boyut atama — Örnek (gerçek vaka: AeroJET-CC-R02 medium ağı, uzunluklar mm)

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-bolgesel-boyut-ata-amac`, `aj-a-bolgesel-boyut-ata-kural-tablosu-boyu`, `aj-a-bolgesel-boyut-ata-prosedur`, `aj-a-bolgesel-boyut-ata-kontroller`, `aj-a-bolgesel-boyut-ata-sik-yapilan-hatala`.

```
scale 0.001
minSize 0.1
maxSize 2
maxCellSize 2
growthRate 1.15
curvatureAngle 18
faceSizing local
narrowFaceCells 2
narrowFaceSpread 3
faceSize wall_swirler_blade 0.2
faceSize wall_swirler_body 0.3
faceSize wall_jets 0.3
faceSize inlet 1
faceSize outlet 1
faceSize periodic_1 1.2
faceSize periodic_2 1.2
faceSize walls 1
boiBody volume 3 0.4
boiBody volume 2 0.8
maxVolumeRatio 10
volumeSizeScale 0.7
```

Bu ayarlarla 3 BL katmanlı ağ yaklaşık 0.87 milyon hücredir (45° sektör).
