---
name: aj-a-sinir-tabakasi-ve-ornek-gercek-olcum
description: "Sınır tabakası ve y+: Örnek (gerçek ölçüm: AeroJET, h1 0.1 mm, 3 katman, 870 444 hücre, fgmEWTRealizableKEpsilon). Hedef y+ ve duvar modeline göre ilk hücre yüksekliğini check_yplus ile belirler, polyMesher layers satırını (katman sayısı, büyüme, firstHeight/transition, yamalar) ve periyodik eşlemey"
---

# Sınır tabakası ve y+ — Örnek (gerçek ölçüm: AeroJET, h1 0.1 mm, 3 katman, 870 444 hücre, fgmEWTRealizableKEpsilon)

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-sinir-tabakasi-ve-amac`, `aj-a-sinir-tabakasi-ve-girdiler`, `aj-a-sinir-tabakasi-ve-strateji-tablosu`, `aj-a-sinir-tabakasi-ve-layers-satiri`, `aj-a-sinir-tabakasi-ve-prosedur`, `aj-a-sinir-tabakasi-ve-kabul-olcutleri`, `aj-a-sinir-tabakasi-ve-sik-yapilan-hatala`.

| Duvar | h1 medyan | y+ medyan | y+ %95 |
|---|---|---|---|
| wall_jets | 87 µm | 16 | 31 |
| wall_swirler_body | 100 µm | 16 | 34 |
| wall_swirler_blade | 100 µm | 21 | 28 |
| walls | 100 µm | 8.7 | 27 |

Sonuç: ilk hücre ara bölgede. Araç y+ ≤ 5 için h1 ≈ 10 µm, y+ ≤ 1 için ≈ 2 µm verdi. Aynı boyutlarla denenmiş
çözümlü ağ (1.47 milyon hücre, `sharpEdges keep` ile en büyük non-ortho 69.99°):

```
layers n 8 growth 1.3 firstHeight 0.01 patches wall_jets wall_swirler_body wall_swirler_blade walls
layerConstant on lastRatio 0.272 maxGrowth 1.3 sharpEdges keep
```
