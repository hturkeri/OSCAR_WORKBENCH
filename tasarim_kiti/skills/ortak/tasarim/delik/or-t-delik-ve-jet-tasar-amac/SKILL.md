---
name: or-t-delik-ve-jet-tasar-amac
description: "Delik ve jet tasarımı: Amaç. Liner hava giriş deliklerinin boşaltma katsayısını, toplam alanını, sayısını, çapını, jet nüfuzunu ve karışım aralığını belirlemek ya da mevcut delik sıralarını değerlendirmek gerektiğinde kullan."
---

# Delik ve jet tasarımı — Amaç

Mimari: ortak · Grup: tasarim / delik. Aynı konunun diğer parçaları: `or-t-delik-ve-jet-tasar-girdiler-si`, `or-t-delik-ve-jet-tasar-adimlar`, `or-t-delik-ve-jet-tasar-hangi-sayi-hangi-a`, `or-t-delik-ve-jet-tasar-denetimler-tipik-d`, `or-t-delik-ve-jet-tasar-sektor-periyodikli`, `or-t-delik-ve-jet-tasar-sik-yapilan-hatala`, `or-t-delik-ve-jet-tasar-fiziksel-yon-hatir`, `or-t-delik-ve-jet-tasar-ornek-girdiler-yer`.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.

`hava-dagilimi-ve-bolgeler` adımında belirlenen debileri, liner basınç düşümü altında geçirecek delik sıralarını
tasarlamak: her sıra için geometrik alan, delik sayısı, çap, jet nüfuzu ve çevresel aralık.

### Altın kural
Cd, alan, çap, nüfuz ve delik sayısı araçtan gelir. Model sıra yerleşimini ve hedefleri seçer, sayıyı araç verir.
