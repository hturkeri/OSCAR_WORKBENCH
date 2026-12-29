---
name: aj-t-analyze
description: "AeroJET-CC-R02 modelini isterlere göre analyze ile değerlendirme."
---

# AeroJET mevcut geometri analizi

Mimari: aerojet · Grup: tasarim / mevcut-geometri.

- `analyze requirements/aerojet_cc_r02.json` (model ister dosyasında). Çıktı: ΔP_L/P3, φ_pz, PF, T_metal_max,
  başarısız kontroller ve uyarılar.
- Model parametreleri `mitcad-info models/AeroJET-CC-R02.mitcad` ile okunur; sayıyı tahmin etme.

Sayılar `yanma-hesap_combustor` aracından gelir; kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor ve dur.