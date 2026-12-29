---
name: aj-k-cikis-profili-otdf-kisa-ornek-ogretic
description: "Çıkış profili: OTDF, RTDF, sıcak paket: Kısa örnek (öğretici; sayılar gerçek tur sonucu değildir). Çıkış sıcaklık profili isterleri (OTDF/pattern factor, RTDF, sıcak nokta) sağlanmadığında sıcak paketi geriye izleyerek nedenini (seyreltme nüfuzu, jet arası boşluk, dış/iç dengesizlik, duvar boyunca s"
---

# Çıkış profili: OTDF, RTDF, sıcak paket — Kısa örnek (öğretici; sayılar gerçek tur sonucu değildir)

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-cikis-profili-otdf-belirti-tanimi`, `aj-k-cikis-profili-otdf-kanit-tablosu`, `aj-k-cikis-profili-otdf-fiziksel-mekanizma`, `aj-k-cikis-profili-otdf-aday-tasarim-degis`, `aj-k-cikis-profili-otdf-sik-akil-yurutme-h`.

> `tani_ozeti("Ö-21")`: kapı geçti; `h09.PF` 0.36, `profil_katsayısı` 0.16.
> `delik_siralari`: dış seyreltme `nüfuz/kanal` 0.17, iç seyreltme 0.72.
> `sicak_paket("Ö-21")`: `duvar_r_yildiz_cikis` 0.88 (dış duvar), `zengin_paket` 1.06, `gec_yanma_cNorm_cikis` 0.99.
> Adaylar: (1) dış jetler zayıf / iç jetler aşırı — üç kanıt; (2) dış sırada C_d düşük — `Cd` 0.61, elendi;
> (3) geç yanma — elendi.
> Kök neden: `dengesiz`. Öneri: dış seyreltme çapını büyüt, iç seyreltme çapını küçült (iki ölçü).
> Doğrulama: dış/iç `nüfuz/kanal` 0.35–0.5, `profil_katsayısı` düşer, `PF` ≤ 0.25.
> Risk: dış jet aşırı güçlenirse sıcak nokta iç duvara geçer; iç liner `maks_K` izlenir.
