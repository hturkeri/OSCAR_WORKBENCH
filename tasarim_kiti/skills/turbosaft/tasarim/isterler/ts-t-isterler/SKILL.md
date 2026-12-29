---
name: ts-t-isterler
description: "Santrifüj kompresörlü turboşaftta ters akışlı oda isterleri ve zorunlu girdiler."
---

# Turboşaft yanma odası isterleri

Mimari: turbosaft · Grup: tasarim / isterler.

- Zorunlu: tasarım noktası P3, T3, hava debisi, T4/FAR; ΔP3-4/P3; zarf (santrifüj difüzör çıkışı, türbin girişi,
  boy); dönüş kanalı kısıtları; malzeme limiti; tasarım dışı noktalar (kruvaz, rölanti, soğuk gün marşı).
- Yalnız güç (shp) ve T4 ile boyutlandırma yapılamaz: hava debisi, P3, T3 çevrim verisinden gelir; sor.
- Örnek ister: `requirements/ornek_turbosaft_ters_akis.json` (öğretim amaçlı değerler).

Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.