---
name: ts-k-soguk-mars
description: "Soğuk gün marşında ateşleme başarısızlığı: ateşlemenin üç aşaması ve küçük oda etkileri."
---

# Turboşaft kök neden: soğuk gün marşı başarısız

Mimari: turbosaft · Grup: kok-neden / belirti.

- Aşamalar: çekirdek oluşumu, CRZ'ye taşınma ve tutunma, light-around. Küçük odada az enjektör light-around'u kolaylaştırır
  ama ateşleyici–sprey hizası kritiktir.
- E_min ∝ d_q³; soğuk yakıt viskozitesi SMD'yi büyütür. Buji enerjisini artırmak tek başına yetmez.

Sayılar `yanma-hesap_combustor` aracından gelir; kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor ve dur.