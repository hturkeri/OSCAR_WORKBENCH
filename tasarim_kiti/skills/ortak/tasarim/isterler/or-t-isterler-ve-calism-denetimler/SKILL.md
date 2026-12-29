---
name: or-t-isterler-ve-calism-denetimler
description: "İsterler ve çalışma noktaları: Denetimler. Yanma odası boyutlandırmasına başlamadan önce isterleri, tasarım ve tasarım dışı çalışma noktalarını, zarfı ve hedefleri toplamak, birimlerini denetlemek ve eksik veriyi kullanıcıya sormak için kullan."
---

# İsterler ve çalışma noktaları — Denetimler

Mimari: ortak · Grup: tasarim / isterler. Aynı konunun diğer parçaları: `or-t-isterler-ve-calism-amac`, `or-t-isterler-ve-calism-eksik-veri-once-so`, `or-t-isterler-ve-calism-girdiler-si`, `or-t-isterler-ve-calism-adimlar`, `or-t-isterler-ve-calism-hangi-sayi-hangi-a`, `or-t-isterler-ve-calism-sik-yapilan-hatala`, `or-t-isterler-ve-calism-fiziksel-yon-hatir`, `or-t-isterler-ve-calism-ornek-yer-tutucu-s`.

| Denetim | Belirti | Yapılacak |
|---|---|---|
| Basınç birimi | P3 değeri 1–60 arasındaysa bar, 100–6000 arasındaysa kPa olabilir | birimi sor |
| Sıcaklık birimi | T3 < 250 ise büyük olasılıkla °C | birimi sor |
| FAR / AFR karışıklığı | "FAR" 1'den büyükse AFR'dir | sor |
| T4 > T3 | değilse veri hatalı | sor |
| Basınç kaybı | `dP34_over_P3` tipik aralık 0,03–0,08 (**doğrulanmalı**; mikro turbojette daha yüksek olabilir) | aralık dışıysa teyit iste |
| Difüzör payı | `dP_diffuser_over_P3` < `dP34_over_P3` olmalı | değilse hata |
| Zarf | dış yarıçap > iç yarıçap, boy > 0 | değilse hata |
| Toplam / statik | P3 ve T3 toplam değer mi? | belirtilmemişse sor |
