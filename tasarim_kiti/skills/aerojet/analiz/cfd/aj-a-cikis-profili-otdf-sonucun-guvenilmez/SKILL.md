---
name: aj-a-cikis-profili-otdf-sonucun-guvenilmez
description: "Çıkış profili: OTDF, RTDF: Sonucun güvenilmez olduğunu gösteren işaretler. Yanma odası çıkışındaki sıcaklık dağılımını (T4, T_maks, OTDF/pattern factor, RTDF/profil katsayısı) ölçmek, isterle karşılaştırmak ve sıcak noktanın nereden geldiğini bulmak gerektiğinde kullan."
---

# Çıkış profili: OTDF, RTDF — Sonucun güvenilmez olduğunu gösteren işaretler

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-cikis-profili-otdf-amac`, `aj-a-cikis-profili-otdf-tanimlar-referans`, `aj-a-cikis-profili-otdf-adimlar`, `aj-a-cikis-profili-otdf-kabul-olcutleri`, `aj-a-cikis-profili-otdf-sik-hatalar`, `aj-a-cikis-profili-otdf-fizik-hatirlatmasi`, `aj-a-cikis-profili-otdf-ornek-ornek-sayila`.

- h09 `güvenilir` = false (yakıt kapanması 1'den %10'dan fazla uzak).
- OTDF kayıttan kayda büyük değişiyor: OTDF tek bir en sıcak yüze bağlıdır ve salınıma çok duyarlıdır; ortalama kayıt kullan.
- Çıkış yamasında geri akış var: çıkıştan giren gazın sıcaklığı sınır koşulundan gelir, T_maks ve T4 bozulur.
- T_maks tek bir hücreden geliyor ve çevresi soğuk: sayısal sıçrama olabilir; kesit resmine ve p99 benzeri değere bak.
- Çıkış düzlemi yanma odası çıkışından uzun bir uzatmanın sonunda: karışma sürdüğü için OTDF iyimser çıkar.
- Tek sektör periyodik model: sektörler arası fark (enjektörden enjektöre debi sapması) görülmez; gerçek OTDF daha büyük
  olabilir.
