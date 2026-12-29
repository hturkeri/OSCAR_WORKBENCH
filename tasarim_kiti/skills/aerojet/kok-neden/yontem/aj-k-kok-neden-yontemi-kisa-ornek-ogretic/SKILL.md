---
name: aj-k-kok-neden-yontemi-kisa-ornek-ogretic
description: "Kök neden yöntemi: Kısa örnek (öğretici; sayılar gerçek tur sonucu değildir). Bir ister sağlanmadığında belirtiden kök nedene giden ortak yöntemi (belirti → güvenilirlik kapısı → kanıt → en çok üç sıralı neden → tek değişkenli tasarım değişikliği → doğrulama ölçüsü) uygular ve hangi konu skill'ine g"
---

# Kök neden yöntemi — Kısa örnek (öğretici; sayılar gerçek tur sonucu değildir)

Mimari: aerojet · Grup: kok-neden / yontem. Aynı konunun diğer parçaları: `aj-k-kok-neden-yontemi-ne-zaman-kullanili`, `aj-k-kok-neden-yontemi-temel-kurallar`, `aj-k-kok-neden-yontemi-adimlar`, `aj-k-kok-neden-yontemi-cevap-bicimi`, `aj-k-kok-neden-yontemi-neden-etiketleri-1`, `aj-k-kok-neden-yontemi-sik-akil-yurutme-h`.

> Soru: "Ö-17 turunda OTDF kötü, neden?"
> 1. `tani_ozeti("Ö-17")` → h13 `oturmuş` evet; h16 `kapanıyor` evet; h09 `PF` 0.41, `güvenilir` evet. Kapı geçildi.
> 2. `delik_siralari`: seyreltme sıralarında `nüfuz/kanal` 0.18–0.24; öteki sıralar 0.4 civarı. h02 `liner_dp_%` 3.6 (olağan).
> 3. `sicak_paket("Ö-17")` → `olasi_nedenler`: "seyreltme jetleri merkeze ulaşmıyor".
> 4. Adaylar: (1) seyreltme nüfuzu yetersiz — iki bağımsız kanıt; (2) jetler arası boşluk — `jet_arasi_min` 0.7, zayıf;
>    (3) geç yanma — `gec_yanma_cNorm_cikis` 0.99, elendi.
> 5. Kök neden: `seyreltme`. Öneri: seyreltme deliklerini aynı toplam alanla daha az ve daha büyük yap (iki ölçü).
> 6. Doğrulama: seyreltme `nüfuz/kanal` 0.35–0.5, `PF` ≤ 0.25; risk: `liner_dp_%` düşmesin.
