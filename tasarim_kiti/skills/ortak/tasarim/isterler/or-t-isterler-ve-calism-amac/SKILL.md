---
name: or-t-isterler-ve-calism-amac
description: "İsterler ve çalışma noktaları: Amaç. Yanma odası boyutlandırmasına başlamadan önce isterleri, tasarım ve tasarım dışı çalışma noktalarını, zarfı ve hedefleri toplamak, birimlerini denetlemek ve eksik veriyi kullanıcıya sormak için kullan."
---

# İsterler ve çalışma noktaları — Amaç

Mimari: ortak · Grup: tasarim / isterler. Aynı konunun diğer parçaları: `or-t-isterler-ve-calism-eksik-veri-once-so`, `or-t-isterler-ve-calism-girdiler-si`, `or-t-isterler-ve-calism-adimlar`, `or-t-isterler-ve-calism-hangi-sayi-hangi-a`, `or-t-isterler-ve-calism-denetimler`, `or-t-isterler-ve-calism-sik-yapilan-hatala`, `or-t-isterler-ve-calism-fiziksel-yon-hatir`, `or-t-isterler-ve-calism-ornek-yer-tutucu-s`.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.

Boyutlandırmanın bütün girdilerini tek bir ister dosyasında (`requirements/<ad>.json`) toplamak. Yanlış ya da eksik
ister, sonraki bütün adımları geçersiz kılar; bu yüzden bu skill hesap yapmaz, **sorar ve denetler**.

### Altın kural
Sayı üretme, sayı tahmin etme, birim çevirme: hepsi araç işidir. Kullanıcının vermediği değeri uydurma; sor.
Kullanıcı "varsayılanı kullan" derse değeri `combustor/requirements.py: DEFAULTS` içinden al ve `_varsayimlar`
listesine yaz.
