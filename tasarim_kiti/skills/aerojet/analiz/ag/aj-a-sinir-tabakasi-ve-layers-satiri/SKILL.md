---
name: aj-a-sinir-tabakasi-ve-layers-satiri
description: "Sınır tabakası ve y+: `layers` satırı. Hedef y+ ve duvar modeline göre ilk hücre yüksekliğini check_yplus ile belirler, polyMesher layers satırını (katman sayısı, büyüme, firstHeight/transition, yamalar) ve periyodik eşlemeyi yazar, çözümden sonra y+'ı denetler."
---

# Sınır tabakası ve y+ — `layers` satırı

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-sinir-tabakasi-ve-amac`, `aj-a-sinir-tabakasi-ve-girdiler`, `aj-a-sinir-tabakasi-ve-strateji-tablosu`, `aj-a-sinir-tabakasi-ve-prosedur`, `aj-a-sinir-tabakasi-ve-kabul-olcutleri`, `aj-a-sinir-tabakasi-ve-sik-yapilan-hatala`, `aj-a-sinir-tabakasi-ve-ornek-gercek-olcum`.

```
layers n <N> growth <r> (firstHeight <h1> | firstHeightRel <oran> | aspectRatio <A1> | transition <oran> | lastRatio <h1> <oran>) patches <duvar yamaları ...>
```

| Kip | Anlamı | Kullanım |
|---|---|---|
| `transition <oran>` | son katman = oran × yerel yüzey kenar boyu; h1 = son / r^(N−1) | y+ hedefi yokken düzgün BL→çekirdek geçişi (şablon: `n 3 growth 1.2 transition 0.272`) |
| `firstHeight <h1>` | h1 doğrudan (CAD birimi, mm) | y+ hedefi varken |
| `lastRatio <h1> <oran>` | h1 sabit, son katman = oran × yerel boy, büyüme sütun başına hesaplanır | sabit y+ + düzgün geçiş |
| `aspectRatio <A1>` | h1 = yerel boy / A1 | yüzey boyutuna bağlı h1 |

İlgili anahtarlar (sözdizimini `cfg_key_reference(category="layers")` ile doğrula):

- `layerConstant on [lastRatio <oran>] [maxGrowth <g>] [sharpEdges drop|keep]`: bütün duvarda sabit h1 ve N;
  `firstHeight` / `firstHeightRel` / `lastRatio` ile birlikte varsayılan olarak açıktır.
- `layerKeepFirstHeight off|on|grow`: dar aralıkta h1'i koru (`grow`: önce büyümeyi düşür, sonra üst katmanları at).
- `layerGapFactor <f>`: bir duvarın katmanlarının aralıktan alabileceği en büyük pay (varsayılan 0.3).
- `layers` satırında `patches` yoksa hiçbir duvara katman verilmez. Yalnız `wall` türü yamalar kabul edilir;
  periyodik yamalar katman taşıyamaz.
