---
name: or-t-liner-sogutma-ve-d-hangi-sayi-hangi-a
description: "Liner soğutma ve duvar sıcaklığı: Hangi sayı hangi araçtan. Liner metal sıcaklığını ışınım ve taşınım dengesiyle hesaplamak, soğutma türünü (film, efüzyon, ısıl bariyer kaplama, soğutmasız) ve soğutma havası oranını belirlemek gerektiğinde kullan."
---

# Liner soğutma ve duvar sıcaklığı — Hangi sayı hangi araçtan

Mimari: ortak · Grup: tasarim / sogutma. Aynı konunun diğer parçaları: `or-t-liner-sogutma-ve-d-amac`, `or-t-liner-sogutma-ve-d-model-lefebvre-isi`, `or-t-liner-sogutma-ve-d-girdiler-si`, `or-t-liner-sogutma-ve-d-adimlar`, `or-t-liner-sogutma-ve-d-karar-sirasi`, `or-t-liner-sogutma-ve-d-denetimler-tipik-d`, `or-t-liner-sogutma-ve-d-sik-yapilan-hatala`, `or-t-liner-sogutma-ve-d-fiziksel-yon-hatir`, `or-t-liner-sogutma-ve-d-ornek-yer-tutucu-s`.

| Sayı | Araç |
|---|---|
| Metal sıcaklık profili, en yüksek değer, soğutma kesri | `python -m combustor run` / `analyze` → `aero/cooling.py: wall_temperatures` |
| Uçtan uca hızlı deneme (en yüksek metal sıcaklığı ve soğutma kesri) | `yanma_odasi_tasarla(..., sogutma="effusion" | "film" | "none")` |
| Mevcut AeroJET modelinde metal sıcaklığı | `aerojet_ister_analiz` (`T_metal_max_K`) |
| Parametre taraması | `python -m combustor sweep` |
| 1D–CFD duvar sıcaklığı kıyası | `python -m combustor compare-cfd <tasarim.json> <cfd.json>` |
| Tek istasyon ısı dengesi (öğretim amaçlı) | **yeni araç önerisi:** `duvar_sicakligi_istasyon(T_gaz, P3, T3, FAR, geometri, sogutma)` |
| Film etkinliği | **yeni araç önerisi:** `film_etkinligi(ufleme_orani, x_bolu_s, t_bolu_s, viskozite_orani)` → `cooling.film_effectiveness` |
| Gaz yayıcılığı | **yeni araç önerisi:** `gaz_yayiciligi(P3, T_gaz, FAR, isin_boyu, H_yuzde)` → `cooling.gas_emissivity` |
| Çarpmalı-efüzyon, çift cidar | yok | **yeni araç önerisi:** `cooling_type` için yeni dal (`docs/mimari.md`) |

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
