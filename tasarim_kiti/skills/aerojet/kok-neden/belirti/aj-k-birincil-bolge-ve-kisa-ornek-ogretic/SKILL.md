---
name: aj-k-birincil-bolge-ve-kisa-ornek-ogretic
description: "Birincil bölge (PZ) karışım oranı ve hava dağılımı: Kısa örnek (öğretici; sayılar gerçek tur sonucu değildir). Swirler payı, birincil bölge karışım oranı (φ) ya da bölgelere hava dağılımı hedefte olmadığında nedenini (swirler etkin alanı, birincil jetlerin geri dönen payı, dış/iç dengesizliği, kubbe"
---

# Birincil bölge (PZ) karışım oranı ve hava dağılımı — Kısa örnek (öğretici; sayılar gerçek tur sonucu değildir)

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-birincil-bolge-ve-altin-kural-yon`, `aj-k-birincil-bolge-ve-belirti-tanimi`, `aj-k-birincil-bolge-ve-kanit-tablosu`, `aj-k-birincil-bolge-ve-fiziksel-mekanizma`, `aj-k-birincil-bolge-ve-aday-tasarim-degis`, `aj-k-birincil-bolge-ve-sik-akil-yurutme-h`.

> `tani_ozeti("Ö-70")` (soğuk): kapı geçti. `h01.swirler_payı_%` 17.8 (hedef 22–27); `h03.S_x-2` 0.71;
> `h03.akış_açısı_x-2_derece` kanat açısına yakın; `h02.statik_kayıp_%` 4.9.
> `hava_dagilimi("Ö-70")`: PZ gazının büyük bölümü swirler kaynaklı; birinci sıranın geri dönen payı küçük.
> Adaylar: (1) swirler geometrik alanı küçük — pay düşük, açı sapması yok; (2) kanalda daralma/ayrılma — açı uygun,
> elendi; (3) öteki delikler büyük — kayıp sınırda, düşük değil; zayıf.
> Kök neden: `sw_dusuk` (birincil bölge zengin). Öneri: swirler uç yarıçapını büyüt (tek ölçü; göbek sabit).
> Doğrulama: swirler payı 22–27, S ≥ 0.6. Risk: swirler havası artınca PZ fakirleşir → reaktifte `h06` izlenir.
