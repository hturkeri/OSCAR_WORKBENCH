---
name: or-t-isterler-ve-calism-hangi-sayi-hangi-a
description: "İsterler ve çalışma noktaları: Hangi sayı hangi araçtan. Yanma odası boyutlandırmasına başlamadan önce isterleri, tasarım ve tasarım dışı çalışma noktalarını, zarfı ve hedefleri toplamak, birimlerini denetlemek ve eksik veriyi kullanıcıya sormak için kullan."
---

# İsterler ve çalışma noktaları — Hangi sayı hangi araçtan

Mimari: ortak · Grup: tasarim / isterler. Aynı konunun diğer parçaları: `or-t-isterler-ve-calism-amac`, `or-t-isterler-ve-calism-eksik-veri-once-so`, `or-t-isterler-ve-calism-girdiler-si`, `or-t-isterler-ve-calism-adimlar`, `or-t-isterler-ve-calism-denetimler`, `or-t-isterler-ve-calism-sik-yapilan-hatala`, `or-t-isterler-ve-calism-fiziksel-yon-hatir`, `or-t-isterler-ve-calism-ornek-yer-tutucu-s`.

| İş | Araç |
|---|---|
| Şema ve zorunlu alan denetimi | `python -m combustor validate <dosya>` |
| Varsayılan değerler | `combustor/requirements.py: DEFAULTS` (okunur, hesaplanmaz) |
| Birim dönüşümü (bar→Pa, °C→K, lb/s→kg/s) | **yeni araç önerisi:** `birim_donustur(deger, kaynak_birim, hedef_birim)` |
| T3'ün basınç oranıyla tutarlılığı | **yeni araç önerisi:** `kompresor_cikis_sicakligi(T2_K, basinc_orani, verim)` |
| Akış parametresi ṁ√T3/P3 (noktalar arası karşılaştırma) | **yeni araç önerisi:** `akis_parametresi(m, T3, P3)` |

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
