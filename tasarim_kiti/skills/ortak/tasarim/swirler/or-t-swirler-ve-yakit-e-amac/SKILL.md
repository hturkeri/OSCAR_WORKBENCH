---
name: or-t-swirler-ve-yakit-e-amac
description: "Swirler ve yakıt enjeksiyonu: Amaç. Swirler boyutu ve swirl sayısını, enjektör sayısını ve yakıt enjektörü türünü (basınçlı, hava üflemeli, buharlaştırıcı, savurmalı) seçmek ve boyutlandırmak gerektiğinde kullan."
---

# Swirler ve yakıt enjeksiyonu — Amaç

Mimari: ortak · Grup: tasarim / swirler. Aynı konunun diğer parçaları: `or-t-swirler-ve-yakit-e-girdiler-si`, `or-t-swirler-ve-yakit-e-adimlar`, `or-t-swirler-ve-yakit-e-hangi-sayi-hangi-a`, `or-t-swirler-ve-yakit-e-denetimler-tipik-d`, `or-t-swirler-ve-yakit-e-swirl-sayisi-geome`, `or-t-swirler-ve-yakit-e-sik-yapilan-hatala`, `or-t-swirler-ve-yakit-e-fiziksel-yon-hatir`, `or-t-swirler-ve-yakit-e-ornek-girdiler-yer`.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.

Alevi tutan geri akış bölgesini kuracak swirler'i boyutlandırmak ve yakıtı bütün çalışma aralığında yeterince ince
atomize edecek enjektör türünü seçmek.

### Altın kural
Etkin alan, çap, swirl sayısı, akış sayısı, damla çapı: hepsi araçtan. Atomizasyon için bu depoda henüz araç yok;
SMD değeri ya kullanıcıdan/üreticiden alınır ya da yeni araç yazılır. Tahmin etme.
