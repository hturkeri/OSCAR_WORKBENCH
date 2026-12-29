---
name: or-t-liner-sogutma-ve-d-adimlar
description: "Liner soğutma ve duvar sıcaklığı: Adımlar. Liner metal sıcaklığını ışınım ve taşınım dengesiyle hesaplamak, soğutma türünü (film, efüzyon, ısıl bariyer kaplama, soğutmasız) ve soğutma havası oranını belirlemek gerektiğinde kullan."
---

# Liner soğutma ve duvar sıcaklığı — Adımlar

Mimari: ortak · Grup: tasarim / sogutma. Aynı konunun diğer parçaları: `or-t-liner-sogutma-ve-d-amac`, `or-t-liner-sogutma-ve-d-model-lefebvre-isi`, `or-t-liner-sogutma-ve-d-girdiler-si`, `or-t-liner-sogutma-ve-d-karar-sirasi`, `or-t-liner-sogutma-ve-d-hangi-sayi-hangi-a`, `or-t-liner-sogutma-ve-d-denetimler-tipik-d`, `or-t-liner-sogutma-ve-d-sik-yapilan-hatala`, `or-t-liner-sogutma-ve-d-fiziksel-yon-hatir`, `or-t-liner-sogutma-ve-d-ornek-yer-tutucu-s`.

1. Soğutma türünü seç (aşağıdaki karar sırası) ve ister dosyasına yaz.
2. `python -m combustor run requirements/<ad>.json -o runs/<ad>` çalıştır. Sentez modunda soğutma oranı, en yüksek
   metal sıcaklığı sınırın 15 K altına inecek şekilde ikiye bölme yöntemiyle bulunur.
3. `tasarim.json: duvar` alanını oku: en yüksek metal sıcaklığı, konumu, istasyon profili, soğutma kesri.
4. Soğutma kesri `cooling_fraction_max` tavanına dayandıysa ya da sınır tutmuyorsa karar sırasını uygula ve yeniden çalıştır.
5. Soğutma oranı değiştiyse hava dağılımı da değişmiştir: seyreltme havasını ve PF'yi yeniden denetle.
6. Değişken etkisini görmek için `python -m combustor sweep <ister> -p design_options.tbc_thickness_m=0,0.0002,0.0004`.
7. Sonucu raporlarken sabitlerin **doğrulanmalı** olduğunu ve CFD/test ile kıyas gerektiğini yaz.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
