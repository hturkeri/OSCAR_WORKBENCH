---
name: aj-a-cikis-profili-otdf-sik-hatalar
description: "Çıkış profili: OTDF, RTDF: Sık hatalar. Yanma odası çıkışındaki sıcaklık dağılımını (T4, T_maks, OTDF/pattern factor, RTDF/profil katsayısı) ölçmek, isterle karşılaştırmak ve sıcak noktanın nereden geldiğini bulmak gerektiğinde kullan."
---

# Çıkış profili: OTDF, RTDF — Sık hatalar

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-cikis-profili-otdf-amac`, `aj-a-cikis-profili-otdf-tanimlar-referans`, `aj-a-cikis-profili-otdf-adimlar`, `aj-a-cikis-profili-otdf-kabul-olcutleri`, `aj-a-cikis-profili-otdf-sonucun-guvenilmez`, `aj-a-cikis-profili-otdf-fizik-hatirlatmasi`, `aj-a-cikis-profili-otdf-ornek-ornek-sayila`.

- Alan ortalamasıyla debi ortalamasını karıştırmak.
- OTDF'yi T4 yerine en yüksek alev sıcaklığıyla ya da T3'süz hesaplamak; sayıyı araçtan al.
- OTDF kötü diye doğrudan "seyreltme deliğini büyüt" demek: önce paketin kaynağına bak (zengin mi, duvardan mı, jet arası mı).
- RTDF'yi OTDF ile aynı şey sanmak: OTDF NGV ömrünü, RTDF rotor kanadı ömrünü belirler.
- RANS çözümünün karışmayı genellikle az tahmin ettiğini (OTDF'yi büyük bulabildiğini) belirtmemek.
