---
name: aj-a-cikis-profili-otdf-kabul-olcutleri
description: "Çıkış profili: OTDF, RTDF: Kabul ölçütleri. Yanma odası çıkışındaki sıcaklık dağılımını (T4, T_maks, OTDF/pattern factor, RTDF/profil katsayısı) ölçmek, isterle karşılaştırmak ve sıcak noktanın nereden geldiğini bulmak gerektiğinde kullan."
---

# Çıkış profili: OTDF, RTDF — Kabul ölçütleri

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-cikis-profili-otdf-amac`, `aj-a-cikis-profili-otdf-tanimlar-referans`, `aj-a-cikis-profili-otdf-adimlar`, `aj-a-cikis-profili-otdf-sonucun-guvenilmez`, `aj-a-cikis-profili-otdf-sik-hatalar`, `aj-a-cikis-profili-otdf-fizik-hatirlatmasi`, `aj-a-cikis-profili-otdf-ornek-ornek-sayila`.

- OTDF ve RTDF ister değerinin altında. Referans `sicak_paket` betiği OTDF için 0,25'i hedef alır (projenin seçimi);
  genel tasarım pratiğinde OTDF kabaca 0,2–0,35, RTDF kabaca 0,05–0,15 aralığında istenir. Kendi isterin geçerlidir.
- T4, 1D enerji dengesiyle uyumlu.
- Radyal profilin tepe noktası isterin istediği yarıçapta (genellikle kanat ortası; kök ve uç daha soğuk).
- Sonuç ardışık kayıtlarda ya da ortalamada kararlı.
