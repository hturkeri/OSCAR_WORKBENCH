---
name: tf-k-nox-yuksek
description: "Ölçülen/hesaplanan NOx isterin üzerindeyse neden ağacı ve ayırt edici kanıt."
---

# Turbofan kök neden: NOx yüksek

Mimari: turbofan · Grup: kok-neden / belirti.

- Adaylar: PZ stokiyometriğe yakın (φ_pz), uzun sıcak bölge kalış süresi, yüksek T3/P3 (çevrim değişimi), yerel
  zengin cepler (kötü karışım), enjektör/swirler debi sapması.
- Kanıt: `run`/`analyze` φ_pz ve bölge kalış süreleri; CFD'de T>1900 K hacmi ve kalış süresi; enjektör debi dağılımı.
- Önce ölçüm/korelasyon tanımını sına (EI mi ppm mi, kuru/ıslak, %15 O2).

Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.