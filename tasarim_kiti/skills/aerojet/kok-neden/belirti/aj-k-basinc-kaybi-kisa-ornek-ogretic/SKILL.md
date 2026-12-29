---
name: aj-k-basinc-kaybi-kisa-ornek-ogretic
description: "Basınç kaybı: yüksek ya da düşük: Kısa örnek (öğretici; sayılar gerçek tur sonucu değildir). Yanma odası basınç kaybı hedefin üstünde ya da liner basınç düşümü gereğinden düşük çıktığında kaybın nerede oluştuğunu (toplam etkin alan, düşük C_d'li sıra, swirler, yanma kaynaklı kayıp) ayırır ve alan de"
---

# Basınç kaybı: yüksek ya da düşük — Kısa örnek (öğretici; sayılar gerçek tur sonucu değildir)

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-basinc-kaybi-belirti-tanimi`, `aj-k-basinc-kaybi-kanit-tablosu`, `aj-k-basinc-kaybi-fiziksel-mekanizma`, `aj-k-basinc-kaybi-aday-tasarim-degis`, `aj-k-basinc-kaybi-sik-akil-yurutme-h`.

> `tani_ozeti("Ö-61")` (soğuk): kapı geçti. `h02.statik_kayıp_%` 6.7, `liner_dp_%` 5.9.
> `delik_siralari`: iç ikincil sıra `Cd` 0.58, ötekiler 0.60–0.72; `h01.swirler_payı_%` 24.
> Adaylar: (1) toplam etkin alan küçük — kaybın çoğu linerde, C_d'ler olağan; (2) tek sırada düşük C_d — yok, elendi;
> (3) swirler dar — pay hedefte, elendi.
> Kök neden: `kayip_yuksek`. Öneri: `aerojet_ister_analiz` ile hedef liner basınç düşümünü dene; uygun ölçeği
> `aerojet_revizyon` ile yeni revizyona yaz (onaydan sonra).
> Doğrulama: statik kayıp ≤ 5, paylar hedefte. Risk: J düşer; seyreltme `nüfuz/kanal` ve reaktifte PF izlenir.
