---
name: ts-t-santrifuj-difuzor
description: "Radyal difüzör/deswirl çıkışından ters akışlı odaya hava beslemesi ve kayıp."
---

# Santrifüj difüzör ve oda girişi

Mimari: turbosaft · Grup: tasarim / difuzor.

- Santrifüj difüzör çıkışında artık swirl ve radyal hız profili oda anülüslerine eşit olmayan besleme yapar.
- Deswirl kanatları ve dirsek kaybı ΔP bütçesine girer; dış ve iç anülüs debi paylaşımı delik debilerini etkiler.
- 1D araç difüzör kaybını ister dosyasındaki `dP_diffuser_over_P3` ile alır; ayrıntılı difüzör hesabı yoksa söyle.

Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.