---
name: aj-a-coarse-medium-fine-seviye-olcutleri
description: "Coarse / medium / fine seviyeleri: Seviye ölçütleri. Yanma odası ağı için coarse, medium ve fine seviyelerini sayısal ölçütlerle (delik çapı başına hücre, swirler geçidi boyunca hücre, BL katmanı, büyüme oranları, toplam hücre aralığı) tanımlar ve bir cfg'yi seviyeler arasında tutarlı ölçekler."
---

# Coarse / medium / fine seviyeleri — Seviye ölçütleri

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-coarse-medium-fine-amac`, `aj-a-coarse-medium-fine-olcekleme-kurali`, `aj-a-coarse-medium-fine-prosedur`, `aj-a-coarse-medium-fine-kontroller`, `aj-a-coarse-medium-fine-sik-yapilan-hatala`, `aj-a-coarse-medium-fine-ornek-r-1-3-medium`.

Sayılar ders için başlangıç değerleridir (doğrulanmalı); kesin karar bağımsızlık çalışmasıyla verilir.

| Ölçüt | Coarse | Medium | Fine |
|---|---|---|---|
| Kullanım | kurulum denemesi, tarama, başlangıç alanı | tasarım kararları, RANS | bağımsızlık kanıtı, son doğrulama |
| Delik çapı boyunca hücre (birincil/dilüsyon), N_delik | ≥ 5 | ≥ 8 | ≥ 12 |
| Swirler kanat geçidi boyunca hücre (BL hariç), N_geçit | ≥ 4 | ≥ 6 | ≥ 10 |
| Swirler çıkış çapı boyunca hücre, N_sw | ≥ 20 | ≥ 30 | ≥ 45 |
| Soğutma yarığı yüksekliği boyunca hücre, N_yarık | ≥ 3 | ≥ 4 | ≥ 6 |
| Liner kanal yüksekliği boyunca hücre (çekirdek), N_H | ≥ 12 | ≥ 18 | ≥ 25 |
| `growthRate` | 1.2 | 1.15 | 1.1 |
| `curvatureAngle` | 18 | 18 | 12-15 |
| `narrowFaceCells` | 2 | 2 | 3 |
| `maxVolumeRatio` | 10 | 10 | 10 |
| BL: h1 | seviyeler arasında AYNI (aynı y+ stratejisi) | | |
| BL: katman sayısı / büyüme | aynı N ve r; coarse'ta en çok 1-2 katman eksiltilebilir | referans | aynı |
| Tüm katmanlı duvar yüzü oranı | ≥ %85 | ≥ %95 | ≥ %95 |
| En büyük non-ortho | ≤ 70 kabul, 70-80 raporla | ≤ 70 | ≤ 70 |
| Toplam hücre (tek swirler'lı mikro turbojet sektörü, 3 katman BL) | 0.35-0.5 milyon | 0.8-1.0 milyon | 1.8-2.5 milyon |
| Toplam hücre (genel kural) | medium / ~2.2 | referans | medium × ~2.2 |

Seviyeler arası uzunluk oranı r ≈ 1.3 (hücre sayısı oranı yaklaşık r³ ≈ 2.2). GCI için r ≥ 1.3 olmalı; daha
küçük oranla seviyeler birbirinden ayırt edilemez. Çözümlü duvar (y+ ≤ 1, 8-10 katman) seçilirse toplam hücre
aralıkları yaklaşık 1.5-2 kat büyür.
