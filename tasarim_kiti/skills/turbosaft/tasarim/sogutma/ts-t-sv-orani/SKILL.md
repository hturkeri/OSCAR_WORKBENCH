---
name: ts-t-sv-orani
description: "Küçük ters akışlı odada yüksek S/V ve dönüş kanalı yüzeyinin soğutma havasına etkisi."
---

# Turboşaft soğutması ve yüzey/hacim oranı

Mimari: turbosaft · Grup: tasarim / sogutma.

- Küçük odada sıcak yüzey/hacim oranı büyüktür; dönüş kanalı yüzeyi toplamın önemli bir payıdır
  (`reverse-flow` → `toplam.donus_yuzey_payi`).
- Dönüş kanalı dış duvarı sıcak gazın çarptığı yüzeydir; film/efüzyon ya da çarpma soğutması gerekir.
- Soğutma havası seyreltmeden alınır: PF ve radyal profil etkisini `sweep` ile göster.

Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.