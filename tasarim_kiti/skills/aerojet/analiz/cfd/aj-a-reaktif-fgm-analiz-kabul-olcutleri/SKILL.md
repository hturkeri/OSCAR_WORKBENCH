---
name: aj-a-reaktif-fgm-analiz-kabul-olcutleri
description: "Reaktif (FGM) analiz: Kabul ölçütleri. Soğuk akışı kabul edilmiş vakada FGM yanma, sprey ve ışınımla reaktif çözümü çalıştırıp yakıt dengesini, alevin tutunmasını, karışımı ve spreyi incelemek gerektiğinde kullan."
---

# Reaktif (FGM) analiz — Kabul ölçütleri

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-reaktif-fgm-analiz-amac`, `aj-a-reaktif-fgm-analiz-adimlar`, `aj-a-reaktif-fgm-analiz-sonucun-guvenilmez`, `aj-a-reaktif-fgm-analiz-sik-hatalar`, `aj-a-reaktif-fgm-analiz-fizik-hatirlatmasi`, `aj-a-reaktif-fgm-analiz-ornek-ornek-sayila`.

- Yakıt dengesi kapanıyor: çıkan yakıt ≈ buharlaşan ≈ verilen. Referans betikte çıkan/verilen 1'den %10'dan fazla
  uzaksa h09 `güvenilir` = false olur.
- Alev kararı ateşleme kapandıktan sonraki en az iki kayıtta aynı ve "kubbeye yakın yanıyor".
- Swirler kanalında sıcak gaz ya da geri akış yok (h05).
- Birincil bölge φ'si tasarım hedefinde; yanamayacak kadar zengin hacim küçük.
- Sprey: yakıtın büyük kısmı birincil bölgede buharlaşıyor, duvara yapışan/çıkıştan kaçan pay küçük.
- Yanma verimi ister değerinin üstünde (h09; tanım üst sınırdır, bkz. `cikis-profili-otdf`).
