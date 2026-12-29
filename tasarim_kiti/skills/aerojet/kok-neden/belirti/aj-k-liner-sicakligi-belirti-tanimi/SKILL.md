---
name: aj-k-liner-sicakligi-belirti-tanimi
description: "Liner ve kubbe metal sıcaklığı, sıcak noktalar: Belirti tanımı. Liner ya da kubbe metal sıcaklığı sınırı aştığında ya da sıcak nokta görüldüğünde nedenini (soğuk tabaka yok, jet izi, duvarda yanma, kubbeden kopan swirler jeti, zayıf soğuk taraf) h17/h15/h04 kanıtlarıyla bulur ve soğutma değişikliği "
---

# Liner ve kubbe metal sıcaklığı, sıcak noktalar — Belirti tanımı

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-liner-sicakligi-kanit-tablosu`, `aj-k-liner-sicakligi-fiziksel-mekanizma`, `aj-k-liner-sicakligi-aday-tasarim-degis`, `aj-k-liner-sicakligi-sik-akil-yurutme-h`, `aj-k-liner-sicakligi-kisa-ornek-ogretic`.

Önce `sayisal-guvenilirlik`. h17 yalnız reaktif kayıtlarda vardır; yoksa `liner` aracı hata döndürür.

| Büyüklük | Araç → alan | Hedef (proje) |
|---|---|---|
| En yüksek metal sıcaklığı (kubbe / dış / iç) | `liner` → `<yüz>.maks_K`; `tani_ozeti` → `h17` | ≤ 1200 K |
| Sınırı aşan alan | `<yüz>.>1200K_alan_%` | 0 |
| Yer | `<yüz>.maks_yeri_x_mm`, `maks_yeri_açı_derece` | — |
| Yaygın mı yerel mi | `<yüz>.p99_K`, `ort_K` ile `maks_K` farkı | — |
| 1D tahmin | `aerojet_ister_analiz` → `T_metal_max_K` | malzeme sınırı |

**Sayının niteliği:** CFD duvarı adyabatiktir, metal çözülmez. h17 korelasyonlarla kurulan ısı dengesidir
(tahmin); malzeme, yayıcılık ve is miktarı varsayımdır (`liner` → `varsayım`). Yöntemin kaynağında birleşik hata
payı yaklaşık %16 verilir. h15 **metal değil, duvara komşu gaz** sıcaklığıdır. Sonuçta bunu belirt.
