---
name: or-t-referans-boyutland-girdiler-si
description: "Referans boyutlandırma (A_ref, D_ref, liner alanı, boy): Girdiler (SI). Yanma odasının referans alanını (basınç kaybı, theta yüklemesi ve referans hız ölçütleriyle), kasa/liner alan paylaşımını ve liner boyunu belirlemek gerektiğinde kullan."
---

# Referans boyutlandırma (A_ref, D_ref, liner alanı, boy) — Girdiler (SI)

Mimari: ortak · Grup: tasarim / boyut. Aynı konunun diğer parçaları: `or-t-referans-boyutland-amac`, `or-t-referans-boyutland-adimlar`, `or-t-referans-boyutland-hangi-sayi-hangi-a`, `or-t-referans-boyutland-denetimler-ve-kabu`, `or-t-referans-boyutland-sik-yapilan-hatala`, `or-t-referans-boyutland-fiziksel-yon-hatir`, `or-t-referans-boyutland-ornek-girdiler-yer`.

| Girdi | Birim | Kaynak |
|---|---|---|
| ṁ3, P3, T3 (tasarım ve tasarım dışı noktalar) | kg/s, Pa, K | ister dosyası |
| `dP34_over_P3`, `dP_diffuser_over_P3` | — | ister dosyası |
| Basınç kaybı faktörü PLF = ΔP3-4 / q_ref | — | `correlations.json`: can 37, can-annular 28, annular 20 (literatür tipik değerleri) |
| φ_pz (birincil bölge eşdeğerlik oranı) | — | `hava-dagilimi-ve-bolgeler` |
| θ alt sınırı | SI | varsayılan 73·10⁶ (yaklaşık %99 verim, **doğrulanmalı**) |
| U_ref üst sınırı | m/s | tasarım tercihi, varsayılan 15 |
| Ortalama yarıçap (annular) | m | zarf |
| Liner/kasa oranı k | — | varsayılan 0,68; tipik 0,65–0,72 (**doğrulanmalı**) |
| PF hedefi | — | ister dosyası |
