---
name: ts-t-neden-ters-akis
description: "Ters akışlı annular odanın santrifüj kompresörlü motorlarda seçilme nedenleri ve bedeli."
---

# Neden ters akışlı oda

Mimari: turbosaft · Grup: tasarim / mimari.

- Kazanç: şaft boyu kısalır, türbin kompresöre yaklaşır (rotor dinamiği), santrifüj difüzörün radyal çıkışıyla
  doğal uyum, yakıt enjektörlerine dış kasadan kolay erişim.
- Bedel: 180° dönüş kanalı kaybı ve ek sıcak yüzey (soğutma havası artar), yüksek yüzey/hacim oranı, dönüşte
  radyal sıcaklık profili bozulması, küçük ölçekte delik/imalat sınırları.
- Can-annular bu sınıfta ağırlık ve boy dezavantajlıdır.

Sayılar `yanma-hesap_combustor` aracından gelir; kafadan hesap ve birim dönüşümü yapma. Eksik girdi varsa `or-y-eksik-veri-tumu` kuralına göre sor ve dur.