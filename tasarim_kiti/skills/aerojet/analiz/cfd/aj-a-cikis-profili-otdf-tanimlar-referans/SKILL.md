---
name: aj-a-cikis-profili-otdf-tanimlar-referans
description: "Çıkış profili: OTDF, RTDF: Tanımlar (referans h09; bütün ortalamalar debi ağırlıklı). Yanma odası çıkışındaki sıcaklık dağılımını (T4, T_maks, OTDF/pattern factor, RTDF/profil katsayısı) ölçmek, isterle karşılaştırmak ve sıcak noktanın nereden geldiğini bulmak gerektiğinde kullan."
---

# Çıkış profili: OTDF, RTDF — Tanımlar (referans h09; bütün ortalamalar debi ağırlıklı)

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-cikis-profili-otdf-amac`, `aj-a-cikis-profili-otdf-adimlar`, `aj-a-cikis-profili-otdf-kabul-olcutleri`, `aj-a-cikis-profili-otdf-sonucun-guvenilmez`, `aj-a-cikis-profili-otdf-sik-hatalar`, `aj-a-cikis-profili-otdf-fizik-hatirlatmasi`, `aj-a-cikis-profili-otdf-ornek-ornek-sayila`.

- T4 = Σṁ·T / Σṁ (çıkış yaması).
- OTDF = PF (desen katsayısı) = (T_maks − T4) / (T4 − T3). NGV'nin gördüğü en sıcak nokta.
- RTDF (profil katsayısı) = (en sıcak yarıçap bandının çevresel ortalaması − T4) / (T4 − T3). Rotor kanadının gördüğü
  radyal profil.
- Yakıt kapanması = çıkıştaki toplam yakıt akısı / verilen yakıt.

### Girdiler
- Reaktif kayıt; salınan çözümde iterasyon ortalamalı kayıt.
- T3 ve hedef OTDF/RTDF: ister dosyası ya da `kurallar`. Hedef yoksa kullanıcıya sor; sayı uydurma.
