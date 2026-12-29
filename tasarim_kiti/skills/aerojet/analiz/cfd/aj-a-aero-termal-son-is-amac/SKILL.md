---
name: aj-a-aero-termal-son-is-amac
description: "Aero-termal son işleme (h01–h17): Amaç. Bir CFD kaydından aero-termal büyüklükleri (h01–h17: debi dağılımı, basınç kaybı, Cd, swirl, geri akış, alev, karışım, sprey, çıkış, jet nüfuzu, simetri, süreler, yakınsama, hava kaynağı, duvar gazı, yakıt dengesi, liner) ölçmek, okumak ya da iki kaydı karşıla"
---

# Aero-termal son işleme (h01–h17) — Amaç

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-aero-termal-son-is-hesap-ailesi`, `aj-a-aero-termal-son-is-adimlar`, `aj-a-aero-termal-son-is-sonucun-guvenilmez`, `aj-a-aero-termal-son-is-sik-hatalar`, `aj-a-aero-termal-son-is-fizik-hatirlatmasi`, `aj-a-aero-termal-son-is-ornek-ornek-sayila`.

"Bu soruya hangi hesap yanıt verir?" sorusunu çözmek ve sayıları doğru sırayla okumak. Hesapları betikler yapar; asistan
aracı çağırır, dönen sayıyı birimiyle ve kaynağıyla aktarır.

### Girdiler
- Kayıt adı (ör. "Tur 13 it1200"). `kayitlar` ölçülmüş ve henüz ölçülmemiş kayıtları listeler.
- Kayıt tipi: soğuk mu reaktif mi. h06–h09, h15–h17 yalnız yakıtlı koşularda anlamlıdır.
- Hedefler: `kurallar`.
