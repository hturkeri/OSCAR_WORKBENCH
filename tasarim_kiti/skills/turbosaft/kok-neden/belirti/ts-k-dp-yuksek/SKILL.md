---
name: ts-k-dp-yuksek
description: "Ölçülen/CFD toplam kaybı bütçeyi aşıyorsa difüzör, liner ve dönüş kanalı ayrımı."
---

# Turboşaft kök neden: toplam basınç kaybı yüksek

Mimari: turbosaft · Grup: kok-neden / belirti.

- Kaybı istasyonlara böl: difüzör/deswirl, liner (delikler), dönüş kanalı, sıcak (Rayleigh) kayıp.
- Dönüş kanalı için `reverse-flow` ΔP tahmini ile CFD'yi karşılaştır; ayrılma varsa iç duvarda geri akış görülür.
- Liner deliklerini büyütmek yararlı kaybı azaltır, karışımı bozar; parazitik kayıp kaynağına yönel.

Sayılar `yanma-hesap_combustor` aracından gelir; kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor ve dur.