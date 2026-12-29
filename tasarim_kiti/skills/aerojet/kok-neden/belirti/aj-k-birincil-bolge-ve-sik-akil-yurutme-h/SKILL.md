---
name: aj-k-birincil-bolge-ve-sik-akil-yurutme-h
description: "Birincil bölge (PZ) karışım oranı ve hava dağılımı: Sık akıl yürütme hataları. Swirler payı, birincil bölge karışım oranı (φ) ya da bölgelere hava dağılımı hedefte olmadığında nedenini (swirler etkin alanı, birincil jetlerin geri dönen payı, dış/iç dengesizliği, kubbe akışı) bulur ve alan ya da kana"
---

# Birincil bölge (PZ) karışım oranı ve hava dağılımı — Sık akıl yürütme hataları

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-birincil-bolge-ve-altin-kural-yon`, `aj-k-birincil-bolge-ve-belirti-tanimi`, `aj-k-birincil-bolge-ve-kanit-tablosu`, `aj-k-birincil-bolge-ve-fiziksel-mekanizma`, `aj-k-birincil-bolge-ve-aday-tasarim-degis`, `aj-k-birincil-bolge-ve-kisa-ornek-ogretic`.

- **Yön hatası:** "swirler havasını artırırsam birincil bölge zenginleşir" — yanlış; fakirleşir.
- PZ φ'yi yalnız swirler havasıyla hesaplamak (geri dönen birincil jet ve kubbe havası unutulur).
- Payı mutlak alan sanmak: pay görelidir; öteki delikler büyürse swirler payı kendiliğinden düşer.
- Kanat açısını artırıp hem swirl hem pay artışı beklemek (pay düşer).
- Yakıt dengesi kapanmayan kayıtta `fi` değerlerini kullanmak.
- `tasarim` çıktısını kesin sonuç saymak; doğrusal tahmindir, CFD ile doğrulanır.
- Göbek yarıçapını değiştirerek alan ayarlamak (zorunlu kuralı bozar).
