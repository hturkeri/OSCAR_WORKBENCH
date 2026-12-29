---
name: or-t-referans-boyutland-hangi-sayi-hangi-a
description: "Referans boyutlandırma (A_ref, D_ref, liner alanı, boy): Hangi sayı hangi araçtan. Yanma odasının referans alanını (basınç kaybı, theta yüklemesi ve referans hız ölçütleriyle), kasa/liner alan paylaşımını ve liner boyunu belirlemek gerektiğinde kullan."
---

# Referans boyutlandırma (A_ref, D_ref, liner alanı, boy) — Hangi sayı hangi araçtan

Mimari: ortak · Grup: tasarim / boyut. Aynı konunun diğer parçaları: `or-t-referans-boyutland-amac`, `or-t-referans-boyutland-girdiler-si`, `or-t-referans-boyutland-adimlar`, `or-t-referans-boyutland-denetimler-ve-kabu`, `or-t-referans-boyutland-sik-yapilan-hatala`, `or-t-referans-boyutland-fiziksel-yon-hatir`, `or-t-referans-boyutland-ornek-girdiler-yer`.

| Sayı | Araç |
|---|---|
| A_ref (aerodinamik) | `referans_alani` → `sizing.reference_area_aero` |
| θ ve b | `theta_parametresi` → `sizing.theta_param`, `sizing.theta_b` |
| PF | `pattern_factor` → `sizing.pattern_factor` |
| Hepsi birlikte, yöneten ölçüt, yarıçaplar, boylar | `python -m combustor run requirements/<ad>.json -o runs/<ad>` (`tasarim.json: boyutlar`) ya da `yanma_odasi_tasarla` |
| Tek değişken taraması | `python -m combustor sweep <ister> -p design_options.U_ref_max_m_s=12,15,18` |
| U_ref, q_ref, referans Mach | **yeni araç önerisi:** `referans_hizi(m, P3, T3, A_ref)` |
| θ alt sınırını sağlayan en küçük A_ref | **yeni araç önerisi:** `theta_icin_alan(P3, T3, m, phi_pz, r_ort, theta_min)` |
| A_ref → D_ref, kasa ve liner yarıçapları | **yeni araç önerisi:** `anular_boyutlar(A_ref, r_ort, k)` ve `can_boyutlar(A_ref, k, can_sayisi)` |
| PF hedefinden gereken L/D | **yeni araç önerisi:** `pf_icin_boy(PF_hedef, dPL_bolu_qref, A)` |
| ΔP_L/q_ref | **yeni araç önerisi:** `basinc_kaybi_paylari(dP34_P3, dP_dif_P3, m, P3, T3, A_ref)` |

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
