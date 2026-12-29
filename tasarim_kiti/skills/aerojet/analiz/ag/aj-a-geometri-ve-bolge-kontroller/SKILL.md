---
name: aj-a-geometri-ve-bolge-kontroller
description: "Geometri ve bölge tanıma: Kontroller. Yanma odası akış hacmi STEP dosyasındaki yüzleri ve gövdeleri polyMesher ile inceleyip akış bölgelerine (swirler, kubbe/birincil bölge, jet delikleri, soğutma, liner, anülüs, giriş/çıkış, periyodik) eşler ve cfg yamalarını (patch) üretir."
---

# Geometri ve bölge tanıma — Kontroller

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-geometri-ve-bolge-amac`, `aj-a-geometri-ve-bolge-bolge-sozlugu`, `aj-a-geometri-ve-bolge-prosedur`, `aj-a-geometri-ve-bolge-cfg-karsiligi`, `aj-a-geometri-ve-bolge-ag-istegi-geldigin`, `aj-a-geometri-ve-bolge-sik-yapilan-hatala`, `aj-a-geometri-ve-bolge-ornek-gercek-vaka`.

- Her yüz tam bir yamada mı? (`read_cfg` yamaları ve yüz sayılarını listeler.)
- Periyodik iki yan aynı sayıda yüz ve aynı alanda mı? Açı işareti yanlışsa polyMesher ters açıyı dener, ama
  eksen/orijin yanlışsa sonuç "periodic patches not conformal" olur.
- Delik sayısı CAD'deki sıra × adet ile tutuyor mu? Periyodik düzlemin kestiği yarım delikler var mı? (Varsa not et;
  hem jet hem periyodik ağı zorlar.)
- Giriş ve çıkış yüzleri gerçekten açık sınır mı, yoksa kapak yüzü mü?
