---
name: aj-a-liner-sicakligi-ch-sonucun-guvenilmez
description: "Liner sıcaklığı ve CHT: Sonucun güvenilmez olduğunu gösteren işaretler. Liner ve kubbe metal sıcaklığını değerlendirmek, sıcak noktanın yerini ve nedenini bulmak, kaplama (TBC) etkisini görmek ya da gaz ve metali birlikte çözen CHT vakasına geçilip geçilmeyeceğine karar vermek gerektiğinde kullan."
---

# Liner sıcaklığı ve CHT — Sonucun güvenilmez olduğunu gösteren işaretler

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-liner-sicakligi-ch-amac`, `aj-a-liner-sicakligi-ch-adimlar`, `aj-a-liner-sicakligi-ch-kabul-olcutleri`, `aj-a-liner-sicakligi-ch-sik-hatalar`, `aj-a-liner-sicakligi-ch-fizik-hatirlatmasi`, `aj-a-liner-sicakligi-ch-ornek-ornek-sayila`.

- Yakıt dengesi kapanmıyor ya da çözüm oturmamış.
- Malzeme, yayıcılık, is miktarı bilinmiyor ve duyarlılık aralığı geniş.
- h17 hesabına girmeyen bölgeler (ör. enjektör göbeği, swirler kanatları, çıkışa yakın son kısım) hakkında sonuç istenmesi.
- Duvar y+ değeri duvar yaklaşımının aralığı dışında: duvar kaymasından türetilen ısı taşınım katsayısı bozulur.
- Korelasyonun doğrulandığı basınç aralığının dışında çalışılıyor (referans yöntem 10–27 atm'de sınanmış, hesap ölçümden
  yaklaşık %7–8 yüksek çıkmış).
- CHT'de: malzeme atanmamış (çelik varsayılmış), ortak duvar bir tarafta sabit sıcaklığa çevrilmiş (ısı artık geçmez),
  metal bölge sıcaklığı hâlâ değişiyor (metal gazdan çok yavaş oturur).
