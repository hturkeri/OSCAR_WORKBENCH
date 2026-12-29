---
name: aj-k-tutusma-ve-lbo-belirti-tanimi
description: "Tutuşma, alev tutunma ve zayıf sönme (LBO): Belirti tanımı. Alev tutunmuyor, aşağı akışa kayıyor, tutuşmuyor ya da zayıf sönme (LBO) payı yetersiz olduğunda geri akış bölgesi, birincil bölge karışım oranı, sprey ve yükleme kanıtlarıyla nedeni bulur; swirler göbeğinden kanala geri akışı ve yanma dina"
---

# Tutuşma, alev tutunma ve zayıf sönme (LBO) — Belirti tanımı

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-tutusma-ve-lbo-kanit-tablosu`, `aj-k-tutusma-ve-lbo-fiziksel-mekanizma`, `aj-k-tutusma-ve-lbo-atesleme-fizigi-ve`, `aj-k-tutusma-ve-lbo-aday-tasarim-degis`, `aj-k-tutusma-ve-lbo-yanma-dinamigi-aku`, `aj-k-tutusma-ve-lbo-sik-akil-yurutme-h`, `aj-k-tutusma-ve-lbo-kisa-ornek-ogretic`.

Önce `sayisal-guvenilirlik`. Yalnız reaktif kayıtlarda alev alanları vardır; soğuk kayıtta yalnız geri akış ve
swirl kanıtı okunur.

| Belirti | Araç → alan | Değer |
|---|---|---|
| Alev söndü | `tani_ozeti` → `h06.karar` | "SÖNDÜ" (en yüksek sıcaklık < 1000 K) |
| Alev aşağı akışa kaymış | `h06.karar`, `h06.sıcak_pay_x10-30_%`, `h06.alev_merkezi_x_mm` | sıcak pay < %30, alev merkezi x > ~30 mm |
| Alev zayıf | `h06.karar` | "ZAYIF" |
| Kanala geri akış (alev enjektöre yaklaşır) | `h05.kanala_geri_debi_x-2_g_s`; `kurallar` → `hedef.gobek_geri_akis_mm` | geri debi ~0 olmalı; göbek gerisine en çok 1 mm |
| LBO payı (1D) | `aerojet_ister_analiz` → `LBO_payi`, `basarisiz`, `uyarilar` | ister |

`h06.karar` tek kayda bakar; kalıcılık için iki kayıt `karsilastir` ile karşılaştırılır.
**LBO sınırı tek CFD koşusundan hesaplanamaz** (yakıtı adım adım azaltan ek reaktif koşular gerekir); tutuşma da
geçici bir olaydır. Bu ikisinde yalnız *eğilim* söyle, sayı uydurma.
