---
name: tf-d-nox-icin
description: "NOx düşürme önerilerinin ödünleşimleri: PZ sıcaklığı, kalış süresi, CO, LBO, PF."
---

# Turbofan değişikliği: NOx düşürme

Mimari: turbofan · Grup: degisiklik / delik.

- PZ'yi fakirleştirmek veya kalış süresini kısaltmak NOx'u düşürür; rölantide CO/UHC ve LBO payı kötüleşir.
- Seyreltme havasını öne almak sıcak bölge süresini kısaltır; CO oksidasyonu dondurulabilir.
- Her öneri için iki yönlü etkiyi yaz ve `sweep` ile sayısallaştır; tek değişken–tek koşu.

Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.