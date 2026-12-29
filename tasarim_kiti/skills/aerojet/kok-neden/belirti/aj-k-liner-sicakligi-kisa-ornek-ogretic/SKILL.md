---
name: aj-k-liner-sicakligi-kisa-ornek-ogretic
description: "Liner ve kubbe metal sıcaklığı, sıcak noktalar: Kısa örnek (öğretici; sayılar gerçek tur sonucu değildir). Liner ya da kubbe metal sıcaklığı sınırı aştığında ya da sıcak nokta görüldüğünde nedenini (soğuk tabaka yok, jet izi, duvarda yanma, kubbeden kopan swirler jeti, zayıf soğuk taraf) h17/h15/h04"
---

# Liner ve kubbe metal sıcaklığı, sıcak noktalar — Kısa örnek (öğretici; sayılar gerçek tur sonucu değildir)

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-liner-sicakligi-belirti-tanimi`, `aj-k-liner-sicakligi-kanit-tablosu`, `aj-k-liner-sicakligi-fiziksel-mekanizma`, `aj-k-liner-sicakligi-aday-tasarim-degis`, `aj-k-liner-sicakligi-sik-akil-yurutme-h`.

> `liner("Ö-52")`: dış `maks_K` 1285, `>1200K_alan_%` 3.1, `maks_yeri_x_mm` 78; kubbe ve iç 1050 K altında.
> `tani_ozeti("Ö-52")` → `delik_siralari`: dış ikincil sıra x ≈ 62, dış seyreltme x ≈ 92 → sıcak nokta iki sıranın arasında.
> `ozet("Ö-52","h15")`: o bantta duvar gazı yüksek. `duyarlılık`: bütün h1 yöntemlerinde 1200 K üstü.
> Adaylar: (1) iki sıra arasında soğuk tabaka yok — yer + duvar gazı; (2) jet izi — nokta dar değil, bant; zayıf;
> (3) duvarda yanma — `h06.alev_merkezi_x_mm` 22, elendi.
> Kök neden: `liner`. Öneri: x ≈ 65–90 bandına efüzyon delikleri ekle (tek fikir).
> Doğrulama: dış `maks_K` < 1200, `>1200K_alan_%` = 0. Risk: hava seyreltmeden gider, `h09.PF` izlenir.
> Not: h17 korelasyon tahminidir; malzeme varsayımdır.
