---
name: aj-k-yanma-verimi-co-belirti-tanimi
description: "Yanma verimi, CO ve UHC: Belirti tanımı. Yanma verimi düşük ya da CO/UHC yüksek çıktığında nedenini (ikincil bölgede erken söndürme, kısa kalış süresi, fakir ya da aşırı zengin birincil bölge, duvar filmi, zayıf sprey) kanıtla ayırır ve düzeltme önerir; NOx eğilimini ödünleşim olarak izler."
---

# Yanma verimi, CO ve UHC — Belirti tanımı

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-yanma-verimi-co-kanit-tablosu`, `aj-k-yanma-verimi-co-fiziksel-mekanizma`, `aj-k-yanma-verimi-co-aday-tasarim-degis`, `aj-k-yanma-verimi-co-nox-odunlesimi-nit`, `aj-k-yanma-verimi-co-sik-akil-yurutme-h`, `aj-k-yanma-verimi-co-kisa-ornek-ogretic`.

Önce `sayisal-guvenilirlik`: `h09.güvenilir` hayır ise verim ve EI_CO kullanılamaz (etiket `kapanma`).

| Büyüklük | Araç → alan | Hedef / sağlıklı aralık |
|---|---|---|
| Yanma verimi | `tani_ozeti` → `h09.yanma_verimi_%` | ≥ 99 (ister dosyasındaki değer esastır) |
| CO emisyon indeksi | `h09.EI_CO_g_kg` | sağlıklı örneklerde ~4–25 g/kg |
| 1D tahmin | `aerojet_ister_analiz` → `verim`, `EI_CO`, `theta` | ister |

Uyarı: h09 verimi yalnız CO ve yanmamış yakıt buharını sayar, öteki ara ürünleri saymaz → **üst sınırdır**.
UHC için ayrı alan yoksa dolaylı kanıt kullan (h08 sprey, h07 karışım) ve bunu yaz.
