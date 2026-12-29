---
name: ts-k-rtdf-bozuk
description: "Dönüş sonrası radyal sıcaklık profili hedef dışındaysa neden ağacı."
---

# Turboşaft kök neden: radyal profil (RTDF) bozuk

Mimari: turbosaft · Grup: kok-neden / belirti.

- Adaylar: dönüşte ikincil akışlar ve ayrılma, dönüş duvar soğutma filminin bir yüzeyde birikmesi, seyreltme
  jetlerinin yetersiz/aşırı nüfuzu, enjektör sayısı az.
- Kanıt: dönüş öncesi ve sonrası radyal profil; iç/dış duvar film debisi; jet nüfuzu.

Sayılar `yanma-hesap_combustor` aracından gelir; kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor ve dur.