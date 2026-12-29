---
name: tf-a-run-sweep
description: "validate → run → audit → sweep sırası ve hangi çıktının nereden okunacağı."
---

# Turbofan 1D analiz zinciri

Mimari: turbofan · Grup: analiz / 1d.

1. `validate` ister dosyasını denetler. 2. `run` sentezi yapar (A_ref, H, L, hava dağılımı, delikler, soğutma, mekanik).
3. `audit` sonuçları kapalı formlarla bağımsız sınar. 4. Karar değişkenleri için `sweep -p anahtar=v1,v2,...`.
- Başarısız kontrol ve uyarıları rapor.md'den madde madde oku; her biri için kök neden grubuna geç.
- Tasarım dışı noktalardaki LBO payı ve verim ayrı tabloda; yalnız tasarım noktasına bakma.

Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.