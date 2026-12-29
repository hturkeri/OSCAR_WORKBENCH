---
name: ts-t-enjektor-tipleri
description: "Küçük turboşaftlarda buharlaştırıcı çubuk, basınç girdaplı ve airblast enjektör seçimi."
---

# Turboşaft enjektörleri

Mimari: turbosaft · Grup: tasarim / swirler.

- Küçük debide basınç girdaplı nozullar tıkanma ve kısma oranı sorunu yaşar; airblast ya da buharlaştırıcı
  (vaporizer) çubuklar yaygındır.
- Buharlaştırıcıda ateşleme için ayrı başlangıç nozulu gerekir; çubuk koklaşma ve ısıl hasar riski taşır.
- Enjektör sayısı azaldıkça çevresel düzgünlük (OTDF) kötüleşir; delik sayıları enjektör sayısının katı olmalı.

Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.