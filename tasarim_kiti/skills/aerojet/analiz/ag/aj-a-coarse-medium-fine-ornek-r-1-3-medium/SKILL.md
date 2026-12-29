---
name: aj-a-coarse-medium-fine-ornek-r-1-3-medium
description: "Coarse / medium / fine seviyeleri: Örnek (r = 1.3; medium gerçek AeroJET ayarı, coarse ve fine ondan ölçeklenmiş örnek değerlerdir, mm). Yanma odası ağı için coarse, medium ve fine seviyelerini sayısal ölçütlerle (delik çapı başına hücre, swirler geçidi boyunca hücre, BL katmanı, büyüme oranları, to"
---

# Coarse / medium / fine seviyeleri — Örnek (r = 1.3; medium gerçek AeroJET ayarı, coarse ve fine ondan ölçeklenmiş örnek değerlerdir, mm)

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-coarse-medium-fine-amac`, `aj-a-coarse-medium-fine-seviye-olcutleri`, `aj-a-coarse-medium-fine-olcekleme-kurali`, `aj-a-coarse-medium-fine-prosedur`, `aj-a-coarse-medium-fine-kontroller`, `aj-a-coarse-medium-fine-sik-yapilan-hatala`.

| Anahtar | Coarse | Medium | Fine |
|---|---|---|---|
| `minSize` | 0.13 | 0.1 | 0.077 |
| `maxSize` / `maxCellSize` | 2.6 | 2 | 1.54 |
| `faceSize wall_swirler_blade` | 0.26 | 0.2 | 0.154 |
| `faceSize wall_swirler_body`, `wall_jets` | 0.39 | 0.3 | 0.231 |
| `faceSize walls` | 1.3 | 1 | 0.77 |
| `boiBody volume 3` | 0.52 | 0.4 | 0.308 |
| `boiBody volume 2` | 1.04 | 0.8 | 0.615 |
| `growthRate` | 1.2 | 1.15 | 1.1 |
| `layers` | `n 3 growth 1.2 transition 0.272` (üçünde aynı) | | |

Not: `transition` kipinde h1 yerel yüzey boyuna bağlıdır ve seviyeyle birlikte değişir; bağımsızlık çalışması
yapılacaksa `firstHeight` ya da `lastRatio` kipine geçip h1'i sabitle.
