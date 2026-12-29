---
name: or-t-hava-dagilimi-ve-b-adimlar
description: "Hava dağılımı ve bölgeler: Adımlar. Toplam havayı birincil, ikincil, seyreltme bölgelerine ve soğutmaya paylaştırmak, bölge eşdeğerlik oranı hedeflerini ve kubbe/swirler payını seçmek gerektiğinde kullan."
---

# Hava dağılımı ve bölgeler — Adımlar

Mimari: ortak · Grup: tasarim / hava. Aynı konunun diğer parçaları: `or-t-hava-dagilimi-ve-b-amac`, `or-t-hava-dagilimi-ve-b-girdiler-si`, `or-t-hava-dagilimi-ve-b-hangi-sayi-hangi-a`, `or-t-hava-dagilimi-ve-b-denetimler-tipik-d`, `or-t-hava-dagilimi-ve-b-fiziksel-yon-hatir`, `or-t-hava-dagilimi-ve-b-ornek-girdiler-yer`.

1. FAR'ı `far_hesapla` ile al.
2. φ hedeflerini seç ve gerekçeyi yaz (kararlılık, NOx, is, mimari).
3. `hava_dagilimi(FAR, phi_birincil, phi_ikincil, f_sogutma, kubbe_orani)` çağır.
4. `uyarilar` alanını oku. Seyreltme havası 0,05'in altındaysa araç uyarır: φ hedeflerini yükselt ya da soğutmayı azalt.
5. **Tasarım dışı noktaları denetle:** hava kesirleri geometriyle sabittir, FAR değişir; rölantide birincil bölge
   fakirleşir, en yüksek güçte zenginleşir. Her noktanın φ_pz değeri `python -m combustor run` çıktısındaki
   `performans[].phi_pz` alanından okunur.
6. Soğutma oranı duvar sıcaklığı hesabından sonra değişirse 3. adıma dön.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
