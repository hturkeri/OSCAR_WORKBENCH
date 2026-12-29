---
name: tf-t-enjektor-airblast
description: "Hava destekli (airblast) atomizör, pilot/ana kademe ve geniş debi aralığında SMD davranışı."
---

# Turbofan enjektörü: airblast ve kademeleme

Mimari: turbofan · Grup: tasarim / swirler.

- Airblast: SMD hava hızı ve hava/yakıt oranıyla belirlenir; yüksek P3'te iyi, düşük güçte (düşük hava hızı) zayıftır.
- Pilot (basınç girdaplı) + ana (airblast) kademe: rölanti ve ateşlemede pilot, yüksek güçte ana.
- Enjektör sayısı = swirler sayısı = sektör sayısı; delik sayıları bunun katı olmalıdır.

Sayılar `yanma-hesap_combustor` aracından gelir; kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor ve dur.