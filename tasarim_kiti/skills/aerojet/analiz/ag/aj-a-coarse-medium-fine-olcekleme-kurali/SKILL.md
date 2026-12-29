---
name: aj-a-coarse-medium-fine-olcekleme-kurali
description: "Coarse / medium / fine seviyeleri: Ölçekleme kuralı. Yanma odası ağı için coarse, medium ve fine seviyelerini sayısal ölçütlerle (delik çapı başına hücre, swirler geçidi boyunca hücre, BL katmanı, büyüme oranları, toplam hücre aralığı) tanımlar ve bir cfg'yi seviyeler arasında tutarlı ölçekler."
---

# Coarse / medium / fine seviyeleri — Ölçekleme kuralı

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-coarse-medium-fine-amac`, `aj-a-coarse-medium-fine-seviye-olcutleri`, `aj-a-coarse-medium-fine-prosedur`, `aj-a-coarse-medium-fine-kontroller`, `aj-a-coarse-medium-fine-sik-yapilan-hatala`, `aj-a-coarse-medium-fine-ornek-r-1-3-medium`.

Medium cfg'den diğer seviyeler, bütün boyut anahtarları aynı çarpanla ölçeklenerek üretilir:

| Anahtar | Coarse | Fine |
|---|---|---|
| `minSize`, `maxSize`, `maxCellSize` | × r | ÷ r |
| her `faceSize <yama> <boyut>` | × r | ÷ r |
| her `boiBody ... <boyut>` ve `boi ... <boyut>` | × r | ÷ r |
| `growthRate` | tablodaki değer | tablodaki değer |
| `volumeSizeScale` | aynı | aynı |
| `layers` (h1, N, r_BL), `periodic`, `patch` satırları | aynı | aynı |

`volumeSizeScale` ile "ucuz" inceltme yapma: yalnız hacmi ölçekler, yüzeyi ve jet boğazını değiştirmez; seviye
tanımını bozar.
