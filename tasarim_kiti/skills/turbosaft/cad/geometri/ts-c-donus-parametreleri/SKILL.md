---
name: ts-c-donus-parametreleri
description: "Ters akışlı odada yayınlanması gereken parametreler: dönüş yarıçapı, kanal yüksekliği, alan oranı."
---

# Turboşaft geometri parametreleri

Mimari: turbosaft · Grup: cad / geometri.

- Liner (r_mean, H, L), dönüş kanalı (R_c, H_t, çıkış H_t), delik sıraları, enjektör konumu (dış kasa).
- Kurallar: R_c/H_t alt sınırı (ayrılma), alan oranı aralığı, dönüş duvarlarında soğutma deliği–büküm mesafesi.
- Orijinal modelin üzerine yazılmaz; yeni revizyon.

Sayılar `yanma-hesap_combustor` aracından gelir; kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor ve dur.