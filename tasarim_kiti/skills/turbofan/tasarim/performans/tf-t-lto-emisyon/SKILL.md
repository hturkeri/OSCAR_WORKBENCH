---
name: tf-t-lto-emisyon
description: "NOx, CO, UHC ve is için LTO çevrimi mantığı; EI, ppm ve Dp/Foo ayrımı."
---

# Turbofan emisyon ve LTO çevrimi

Mimari: turbofan · Grup: tasarim / performans.

- LTO: kalkış, tırmanış, yaklaşma, rölanti; her noktada EI × yakıt debisi × süre toplanır, itkiye bölünür (Dp/Foo).
- NOx yüksek güçte, CO/UHC rölantide baskındır; bir değişken çoğunlukla birini düşürürken diğerini artırır.
- 1D araç EI verir; ppm ve %15 O2 düzeltmesi ayrı dönüşümlerdir. Araçta yoksa sayı verme, fonksiyon eklenmesini öner.
- SAF (HEFA vb.): LHV, H/C ve aromatik farkı vardır; is azalır, NOx etkisi küçüktür; korelasyonu doğrulanmadan taşıma.

Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.