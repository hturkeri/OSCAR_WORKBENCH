---
name: or-t-delik-ve-jet-tasar-hangi-sayi-hangi-a
description: "Delik ve jet tasarımı: Hangi sayı hangi araçtan. Liner hava giriş deliklerinin boşaltma katsayısını, toplam alanını, sayısını, çapını, jet nüfuzunu ve karışım aralığını belirlemek ya da mevcut delik sıralarını değerlendirmek gerektiğinde kullan."
---

# Delik ve jet tasarımı — Hangi sayı hangi araçtan

Mimari: ortak · Grup: tasarim / delik. Aynı konunun diğer parçaları: `or-t-delik-ve-jet-tasar-amac`, `or-t-delik-ve-jet-tasar-girdiler-si`, `or-t-delik-ve-jet-tasar-adimlar`, `or-t-delik-ve-jet-tasar-denetimler-tipik-d`, `or-t-delik-ve-jet-tasar-sektor-periyodikli`, `or-t-delik-ve-jet-tasar-sik-yapilan-hatala`, `or-t-delik-ve-jet-tasar-fiziksel-yon-hatir`, `or-t-delik-ve-jet-tasar-ornek-girdiler-yer`.

| Sayı | Araç |
|---|---|
| K ve Cd | `delik_cd` → `holes.kaddah_cd` |
| Bütün sıralar: alan, n, d, d_j, J, Y_max, S/H | `python -m combustor run` → `tasarim.json: delikler` (`holes.layout`) |
| Mevcut modelde sıra listesi (x, θ, çap, adet, adım) | `delik_siralari(model)` / `python -m combustor mitcad-info <dosya>` |
| Mevcut modelde gerçek ΔP_L ve hava dağılımı | `python -m combustor analyze` / `aerojet_ister_analiz` (`aero/network.py`) |
| Delik çaplarını hedefe ayarlayıp yeni revizyon | `python -m combustor tune --out-mitcad ...` / `aerojet_revizyon` |
| Sıraları eksenel/çevresel kaydırma | `delik_kaydir` / `python -m combustor move-holes` |
| Tek sıra geometrik alanı | **yeni araç önerisi:** `delik_alani(m_sira_kg_s, Cd, P3_Pa, T3_K, dPL_Pa)` |
| Anülüs dinamik basıncı ve K | **yeni araç önerisi:** `anulus_dinamik_basinc(m_anulus, A_anulus, P3, T3)` |
| J | **yeni araç önerisi:** `momentum_orani(P3, T3, dPL_Pa, T_gaz_K, m_capraz, A_liner)` |
| Y_max | **yeni araç önerisi:** `jet_nufuzu(d_m, Cd, J, aci_deg)` |
| Holdeman'a göre delik sayısı ve çap | **yeni araç önerisi:** `delik_sayisi(A_geo, H, J, r_duvar, n_enjektor, karsilikli)` |

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
