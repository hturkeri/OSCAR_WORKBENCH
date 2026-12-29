---
name: aj-a-geometri-ve-bolge-cfg-karsiligi
description: "Geometri ve bölge tanıma: cfg karşılığı. Yanma odası akış hacmi STEP dosyasındaki yüzleri ve gövdeleri polyMesher ile inceleyip akış bölgelerine (swirler, kubbe/birincil bölge, jet delikleri, soğutma, liner, anülüs, giriş/çıkış, periyodik) eşler ve cfg yamalarını (patch) üretir."
---

# Geometri ve bölge tanıma — cfg karşılığı

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-geometri-ve-bolge-amac`, `aj-a-geometri-ve-bolge-bolge-sozlugu`, `aj-a-geometri-ve-bolge-prosedur`, `aj-a-geometri-ve-bolge-kontroller`, `aj-a-geometri-ve-bolge-ag-istegi-geldigin`, `aj-a-geometri-ve-bolge-sik-yapilan-hatala`, `aj-a-geometri-ve-bolge-ornek-gercek-vaka`.

```
defaultPatch walls
patch <ad> type wall|inlet|outlet|symmetry|patch|cyclic faces <no ...>     # ya da: label <STEP-adı>
periodic <A> <B> rotational ox oy oz ax ay az <açıDerece>
boiBody volume <hacim-no> <boyut>
```

`create_cfg(patches=[{name, type, faces|labels}], ...)` bu satırları yazar; bir yamada `faces` ve `labels`
birlikte verilmez.
