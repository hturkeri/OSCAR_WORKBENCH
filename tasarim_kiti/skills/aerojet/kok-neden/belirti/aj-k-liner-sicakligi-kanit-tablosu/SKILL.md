---
name: aj-k-liner-sicakligi-kanit-tablosu
description: "Liner ve kubbe metal sıcaklığı, sıcak noktalar: Kanıt tablosu. Liner ya da kubbe metal sıcaklığı sınırı aştığında ya da sıcak nokta görüldüğünde nedenini (soğuk tabaka yok, jet izi, duvarda yanma, kubbeden kopan swirler jeti, zayıf soğuk taraf) h17/h15/h04 kanıtlarıyla bulur ve soğutma değişikliği ö"
---

# Liner ve kubbe metal sıcaklığı, sıcak noktalar — Kanıt tablosu

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-liner-sicakligi-belirti-tanimi`, `aj-k-liner-sicakligi-fiziksel-mekanizma`, `aj-k-liner-sicakligi-aday-tasarim-degis`, `aj-k-liner-sicakligi-sik-akil-yurutme-h`, `aj-k-liner-sicakligi-kisa-ornek-ogretic`.

| Aday neden | Araç → alan | Destekleyen değer | Etiket |
|---|---|---|---|
| Delik sıraları arasında soğuk tabaka yok | `liner` → `maks_yeri_x_mm` iki sıra arasında (`delik_siralari[].x_mm` ile karşılaştır); `T_ad_K` yüksek | sıcak bant sıralar arasında | `liner` |
| Jet izi sıcak gazı duvara çekiyor | `maks_yeri_x_mm` bir sıranın hemen arkasında; `maks_yeri_açı_derece` delik açısında | yerel, dar nokta (`maks_K` ≫ `p99_K`) | `liner` |
| Yanma duvar yakınında sürüyor | `ozet(kayit,"h15")` duvar gazı yüksek; `h06.alev_merkezi_x_mm`; `sicak_paket` → `duvar_r_yildiz_cikis` | duvar gazı alev sıcaklığına yakın | `liner` (+ `dengesiz`) |
| Karşı tarafın jeti aşırı nüfuz ediyor | karşı liner `delik_siralari[].nüfuz/kanal` > ~0.6 | jet karşı duvara çarpıyor | `dengesiz` |
| Swirler jeti kubbeden kopuyor | `h04.yapışık_yay_%_0.5mm` düşük, `h04.akışın_kubbeye_yapışan_payı_%`; kubbe `maks_K` yüksek | yay < %90 | `kubbe` |
| Soğuk taraf (anülüs) taşınımı zayıf | `liner` → `duyarlılık` (h2 yöntemi satırları) | sonuç h2'ye çok duyarlı | `liner` |
| Işınım baskın | `duyarlılık` (yayıcılık, is satırları) | sonuç ışınım varsayımına duyarlı | `liner` |
| Sonuç varsayıma bağlı (gerçek arıza olmayabilir) | `duyarlılık` satırlarının yayılımı | bazı yöntemlerde sınır altı | — ("belirsiz" de) |

Görsel: `ciz(kayit, "liner")`, `ciz(kayit, "liner_3b")`, kaplama karşılaştırması `ciz(kayit, "tbc")`, iki tur farkı
`ciz(kayit, "liner_fark", kayit2)`. Model resmi göremez; yorum dönen sayılarla yapılır, resim yolu öğrenciye verilir.
