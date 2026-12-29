---
name: tf-c-parametrik
description: "Turbofan odası için parametrik model gereksinimi: liner, kubbe, kaporta, ön difüzör, delik sıraları."
---

# Turbofan parametrik geometri

Mimari: turbofan · Grup: cad / geometri.

- `run` çıktısındaki `mitcad_plan.json` parametrik modelin kurulacağı değerleri verir; model sahibi yayınlanmış
  parametreleri tanımlar. Orijinal modelin üzerine yazılmaz, yeni revizyon verilir.
- Kurallar: köprü ≥ max(1·d, 3 mm) tipik; delik–büküm mesafesi; periyodiklik (delik sayısı enjektör sayısının katı).

Sayılar `yanma-hesap_combustor` aracından gelir; kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor ve dur.