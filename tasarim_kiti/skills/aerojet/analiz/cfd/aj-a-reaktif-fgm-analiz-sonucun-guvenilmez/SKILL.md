---
name: aj-a-reaktif-fgm-analiz-sonucun-guvenilmez
description: "Reaktif (FGM) analiz: Sonucun güvenilmez olduğunu gösteren işaretler. Soğuk akışı kabul edilmiş vakada FGM yanma, sprey ve ışınımla reaktif çözümü çalıştırıp yakıt dengesini, alevin tutunmasını, karışımı ve spreyi incelemek gerektiğinde kullan."
---

# Reaktif (FGM) analiz — Sonucun güvenilmez olduğunu gösteren işaretler

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-reaktif-fgm-analiz-amac`, `aj-a-reaktif-fgm-analiz-adimlar`, `aj-a-reaktif-fgm-analiz-kabul-olcutleri`, `aj-a-reaktif-fgm-analiz-sik-hatalar`, `aj-a-reaktif-fgm-analiz-fizik-hatirlatmasi`, `aj-a-reaktif-fgm-analiz-ornek-ornek-sayila`.

- **Çıkan yakıt buharlaşandan kalıcı olarak fazla.** Sprey yeni başladıysa fark birikmeden gelebilir ve zamanla azalır; birkaç
  kayıt sonra da sürüyorsa Z denklemi yakıt üretiyordur. Referans projede neden, Z taşınımındaki `bounded` şemasıydı. Bu
  durumda Z, φ ve sıcaklık olduğundan büyüktür.
- Kütle dengesi kapanıyor ama Z dengesi kapanmıyor: sorun yalnız Z denklemindedir.
- En yüksek sıcaklık FGM tablosunun adyabatik alev sıcaklığını aşıyor ya da T3'ün altına düşüyor.
- Alev kararı kayıttan kayda değişiyor: salınan çözüm; ortalama alınmadan tek kayıtla sonuç yazılmaz.
- Ateşleme/patch hâlâ açıkken alınan kayıt: sıcaklık yapay olarak yüksektir.
