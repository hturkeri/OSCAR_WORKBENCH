---
name: or-t-swirler-ve-yakit-e-hangi-sayi-hangi-a
description: "Swirler ve yakıt enjeksiyonu: Hangi sayı hangi araçtan. Swirler boyutu ve swirl sayısını, enjektör sayısını ve yakıt enjektörü türünü (basınçlı, hava üflemeli, buharlaştırıcı, savurmalı) seçmek ve boyutlandırmak gerektiğinde kullan."
---

# Swirler ve yakıt enjeksiyonu — Hangi sayı hangi araçtan

Mimari: ortak · Grup: tasarim / swirler. Aynı konunun diğer parçaları: `or-t-swirler-ve-yakit-e-amac`, `or-t-swirler-ve-yakit-e-girdiler-si`, `or-t-swirler-ve-yakit-e-adimlar`, `or-t-swirler-ve-yakit-e-denetimler-tipik-d`, `or-t-swirler-ve-yakit-e-swirl-sayisi-geome`, `or-t-swirler-ve-yakit-e-sik-yapilan-hatala`, `or-t-swirler-ve-yakit-e-fiziksel-yon-hatir`, `or-t-swirler-ve-yakit-e-ornek-girdiler-yer`.

| Sayı | Araç |
|---|---|
| Swirler etkin alanı, dış ve göbek çapı, swirl sayısı | `swirler_boyutu` → `holes.swirler` |
| Enjektör sayısı, swirler/liner oranları | `python -m combustor run` → `tasarim.json: delikler.swirler` |
| Mevcut modelde swirler parametreleri (`SW_*`), yakıt borusu (`FT_*`) | `python -m combustor mitcad-info <dosya>` |
| Swirler başına debi | **yeni araç önerisi:** `bolge_debileri` (bkz. hava dağılımı skill'i) |
| Radyal swirler boyutu ve swirl sayısı | **yeni araç önerisi:** `radyal_swirler_boyutu(m, P3, T3, dP, kanal_acisi, kanal_sayisi, genislik)` |
| Enjektör akış sayısı ve gereken basınç | **yeni araç önerisi:** `atomizer_akis_sayisi(m_yakit_min, m_yakit_max, dP_yakit_max, rho_yakit)` |
| SMD, basınçlı girdap | **yeni araç önerisi:** `smd_basincli(...)` (Lefebvre ailesi korelasyon) |
| SMD, hava üflemeli | **yeni araç önerisi:** `smd_airblast(...)` (Rizk & Lefebvre / El-Shanawany & Lefebvre ailesi) |
| Buharlaştırıcı boru ısı dengesi | **yeni araç önerisi:** `buharlastirici_boru(...)` |

Atomizasyon için kodda öngörülen genişletme noktası: yeni `combustor/aero/spray.py` (`docs/mimari.md`).
Yeni korelasyon sabitleri `correlations.json`'a **doğrulanmalı** etiketiyle eklenir ve test yazılır.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
