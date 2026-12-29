---
name: aj-k-birincil-bolge-ve-fiziksel-mekanizma
description: "Birincil bölge (PZ) karışım oranı ve hava dağılımı: Fiziksel mekanizma. Swirler payı, birincil bölge karışım oranı (φ) ya da bölgelere hava dağılımı hedefte olmadığında nedenini (swirler etkin alanı, birincil jetlerin geri dönen payı, dış/iç dengesizliği, kubbe akışı) bulur ve alan ya da kanat açısı"
---

# Birincil bölge (PZ) karışım oranı ve hava dağılımı — Fiziksel mekanizma

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-birincil-bolge-ve-altin-kural-yon`, `aj-k-birincil-bolge-ve-belirti-tanimi`, `aj-k-birincil-bolge-ve-kanit-tablosu`, `aj-k-birincil-bolge-ve-aday-tasarim-degis`, `aj-k-birincil-bolge-ve-sik-akil-yurutme-h`, `aj-k-birincil-bolge-ve-kisa-ornek-ogretic`.

- Hava, açıklıkların etkin alanı (C_d·A) oranında paylaşılır. Bir açıklık büyürse payı artar, ötekilerin payı
  azalır; aynı anda liner basınç düşümü de düşer.
- PZ havası = swirler havası + kubbe soğutması + birincil jetlerin **geri dönen** bölümü. Bu yüzden swirler payı
  hedefte olduğu halde PZ φ hedef dışı olabilir; kaynağı `hava_dagilimi` gösterir.
- Swirl sayısı yaklaşık kanat açısının tanjantıyla ve göbek/uç oranıyla belirlenir; kanat açısı artınca S artar
  ama kanat arası kesit ve C_d küçülür → swirler payı düşer.
- PZ φ: fakir tarafta alev tutunması ve LBO, zengin tarafta CO/is ve ışınım sorunları başlar; stokiyometriye yakın
  ve uzun kalış NOx eğilimini artırır.
