---
name: tf-t-rql-lean
description: "Düşük NOx için zengin-söndür-fakir (RQL) ve fakir yanma (LDI/LPP, kademeli) mimarilerinde hava dağılımı mantığı."
---

# Turbofan hava dağılımı: RQL ve fakir yanma

Mimari: turbofan · Grup: tasarim / hava.

- RQL: birincil bölge zengin (is ve NOx düşük sıcaklıkta), ani söndürme bölgesi hızlı karışım ister (stokiyometrik
  geçiş en kısa sürede), fakir bölgede CO/is oksidasyonu. Söndürme jetlerinin nüfuzu ve karışım hızı belirleyicidir.
- Fakir yanma: havanın büyük kısmı enjektörden geçer, soğutma havası azalır; LBO ve yanma dinamiği riski artar,
  pilot/ana kademeleme gerekir.
- Bu kitte 1D araç konvansiyonel difüzyon alevli oda için kalibredir; RQL/LPP için yalnız nitel eğilim ver,
  sayısal NOx için korelasyonu geçerlilik dışına taşıma.

Sayılar `yanma-hesap_` önekli araçlardan gelir (ör. `yanma-hesap_delik_esdeger`, `yanma-hesap_stokiyometrik_far`; CLI gerekirse `yanma-hesap_combustor`); kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor; ona bağlı olmayan kısımları yine çöz.