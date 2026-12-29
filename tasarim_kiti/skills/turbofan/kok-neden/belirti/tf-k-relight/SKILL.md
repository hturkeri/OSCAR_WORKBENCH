---
name: tf-k-relight
description: "Yüksek irtifa yeniden ateşleme başarısızlığında veri listesi ve neden ağacı."
---

# Turbofan kök neden: irtifada yeniden ateşleme yok

Mimari: turbofan · Grup: kok-neden / belirti.

- Gerekli veri: yel değirmeni P3, T3, hava debisi; yakıt sıcaklığı; o debide SMD; PZ hacmi/payı; ateşleyici konumu.
  Bunlar yoksa sor; ISA ortamı hesaplanabilir, oda girişi hesaplanamaz.
- Adaylar: büyük SMD (E_min ∝ d_q³), ateşleyici CRZ dışında, yüksek PZ hızı, düşük θ, kötü light-around.

Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.