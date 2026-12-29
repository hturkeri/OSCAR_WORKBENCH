---
name: aj-k-karisim-ve-jet-nuf-kisa-ornek-ogretic
description: "Jet nüfuzu, delik akış katsayısı (C_d) ve karışım: Kısa örnek (öğretici; sayılar gerçek tur sonucu değildir). Delik jetleri yeterince ya da aşırı nüfuz ettiğinde, bir sıradan beklenenden az hava geçtiğinde (düşük C_d) ya da karışım zayıf kaldığında nedenini momentum akısı oranı, delik çapı/sayısı, a"
---

# Jet nüfuzu, delik akış katsayısı (C_d) ve karışım — Kısa örnek (öğretici; sayılar gerçek tur sonucu değildir)

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-karisim-ve-jet-nuf-belirti-tanimi`, `aj-k-karisim-ve-jet-nuf-kanit-tablosu`, `aj-k-karisim-ve-jet-nuf-fiziksel-mekanizma`, `aj-k-karisim-ve-jet-nuf-aday-tasarim-degis`, `aj-k-karisim-ve-jet-nuf-sik-akil-yurutme-h`.

> Soru: "Ö-83'te dış ikincil sıradan beklediğimden az hava geçiyor."
> `tani_ozeti("Ö-83")`: kapı geçti. `delik_siralari`: dış ikincil sıra `Cd` 0.36, `pay_%` tasarımın altında,
> `nüfuz/kanal` 0.22; öteki sıralar `Cd` 0.58–0.72. `h02.liner_dp_%` 3.7 (olağan).
> `ozet("Ö-83","h01")`: o sıranın `dp_Pa` değeri komşu sıralara yakın → fark basınçtan değil akış katsayısından.
> Adaylar: (1) anülüs akışı jeti eğiyor — düşük C_d + sığ nüfuz birlikte; (2) liner basınç düşümü düşük — olağan,
> elendi; (3) ağ — delik kenarı ağ kalitesi denetlenmeli (ayırt edici).
> Kök neden: `cd`. Öneri: o sırayı dalmış deliğe çevir (tek fikir); geçici seçenek çapı büyütmek.
> Doğrulama: `Cd` ≥ 0.55, pay hedefte, `nüfuz/kanal` ≥ 0.35. Risk: çap büyütülürse liner_dp düşer.
