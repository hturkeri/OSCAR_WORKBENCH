---
name: or-t-hava-dagilimi-ve-b-amac
description: "Hava dağılımı ve bölgeler: Amaç. Toplam havayı birincil, ikincil, seyreltme bölgelerine ve soğutmaya paylaştırmak, bölge eşdeğerlik oranı hedeflerini ve kubbe/swirler payını seçmek gerektiğinde kullan."
---

# Hava dağılımı ve bölgeler — Amaç

Mimari: ortak · Grup: tasarim / hava. Aynı konunun diğer parçaları: `or-t-hava-dagilimi-ve-b-girdiler-si`, `or-t-hava-dagilimi-ve-b-adimlar`, `or-t-hava-dagilimi-ve-b-hangi-sayi-hangi-a`, `or-t-hava-dagilimi-ve-b-denetimler-tipik-d`, `or-t-hava-dagilimi-ve-b-fiziksel-yon-hatir`, `or-t-hava-dagilimi-ve-b-ornek-girdiler-yer`.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.

Toplam havanın hangi kesrinin nereden gireceğini belirlemek:
- **Birincil bölge (f_pz):** kubbe/swirler havası + birincil delik jetleri. Alev burada tutunur.
- **İkincil bölge (f_sz):** yanmayı tamamlar (CO ve yanmamış hidrokarbon yakılır).
- **Seyreltme (f_dz):** çıkış sıcaklık profilini türbine uygun hâle getirir.
- **Soğutma (f_cool):** liner duvarını korur; bölge karışım hesabına katılmaz (duvara yakın kaldığı varsayılır).

Kesirlerin toplamı 1'dir.

### Altın kural
Kesirleri kafadan bölüştürme. Hedef φ değerlerini model seçer (gerekçesiyle), kesirleri `hava_dagilimi` hesaplar.
