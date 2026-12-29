---
name: aj-t-analyze
description: "AeroJET-CC-R02 modelini isterlere göre analyze ile değerlendirme."
---

# AeroJET mevcut geometri analizi

Mimari: aerojet · Grup: tasarim / mevcut-geometri.

- `analyze requirements/aerojet_cc_r02.json` (model ister dosyasında). Çıktı: ΔP_L/P3, φ_pz, PF, T_metal_max,
  başarısız kontroller ve uyarılar.
- Model parametreleri `mitcad-info models/AeroJET-CC-R02.mitcad` ile okunur; sayıyı tahmin etme.

Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.