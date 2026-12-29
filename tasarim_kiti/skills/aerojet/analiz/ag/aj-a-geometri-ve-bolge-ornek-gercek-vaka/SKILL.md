---
name: aj-a-geometri-ve-bolge-ornek-gercek-vaka
description: "Geometri ve bölge tanıma: Örnek (gerçek vaka: AeroJET-CC-R02, 45° sektör). Yanma odası akış hacmi STEP dosyasındaki yüzleri ve gövdeleri polyMesher ile inceleyip akış bölgelerine (swirler, kubbe/birincil bölge, jet delikleri, soğutma, liner, anülüs, giriş/çıkış, periyodik) eşler ve cfg yamalarını (p"
---

# Geometri ve bölge tanıma — Örnek (gerçek vaka: AeroJET-CC-R02, 45° sektör)

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-geometri-ve-bolge-amac`, `aj-a-geometri-ve-bolge-bolge-sozlugu`, `aj-a-geometri-ve-bolge-prosedur`, `aj-a-geometri-ve-bolge-cfg-karsiligi`, `aj-a-geometri-ve-bolge-kontroller`, `aj-a-geometri-ve-bolge-ag-istegi-geldigin`, `aj-a-geometri-ve-bolge-sik-yapilan-hatala`.

```
patch inlet type inlet faces 1
patch outlet type outlet faces 21
patch periodic_1 type patch faces 5
patch periodic_2 type patch faces 4
patch wall_jets type wall faces 14 26 48 53 ...
patch wall_swirler_blade type wall faces 66 67 68 ...
patch wall_swirler_body type wall faces 59 60 61 ...
defaultPatch walls
periodic periodic_1 periodic_2 rotational 0 0 0 1 0 0 -45
boiBody volume 3 0.4
boiBody volume 2 0.8
```

Eksen x (`1 0 0`), orijin `0 0 0`, açı −45°. Gövde 2 ve 3 BOI'dir; hangisinin hangi bölgeyi sardığını
`inspect_geometry` hacim listesinden (ad ve sınır kutusu) doğrula.
