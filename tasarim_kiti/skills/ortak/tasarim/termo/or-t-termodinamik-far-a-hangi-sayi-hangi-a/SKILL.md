---
name: or-t-termodinamik-far-a-hangi-sayi-hangi-a
description: "Termodinamik: FAR ve alev sıcaklığı: Hangi sayı hangi araçtan. Stokiyometrik yakıt/hava oranı, T4'ten toplam FAR, eşdeğerlik oranı ve adyabatik (ayrışmalı ya da ayrışmasız) alev sıcaklığı gerektiğinde kullan."
---

# Termodinamik: FAR ve alev sıcaklığı — Hangi sayı hangi araçtan

Mimari: ortak · Grup: tasarim / termo. Aynı konunun diğer parçaları: `or-t-termodinamik-far-a-amac`, `or-t-termodinamik-far-a-girdiler-si`, `or-t-termodinamik-far-a-adimlar`, `or-t-termodinamik-far-a-denetimler`, `or-t-termodinamik-far-a-fiziksel-yon-hatir`, `or-t-termodinamik-far-a-ornek-girdiler-yer`.

| Sayı | Araç | Kod |
|---|---|---|
| FAR_st | `stokiyometrik_far` | `thermo.Fuel.far_stoich` |
| Toplam FAR, φ_toplam | `far_hesapla` | `thermo.far_for_temperature` |
| Ayrışmasız adyabatik sıcaklık, φ | `alev_sicakligi` | `thermo.flame_temperature` |
| Ayrışmalı denge sıcaklığı | `alev_sicakligi` (P3 verilince) | `thermo.flame_temperature_eq` (11 türlü denge, NASA polinomları) |
| Yakıt debisi (FAR × hava debisi) | `python -m combustor run` çıktısı (`m_fuel`) | **yeni araç önerisi:** `yakit_debisi(FAR, m_hava_kg_s)` |
| Jet-A dışı yakıtta alev sıcaklığı (doğal gaz, hidrojen, dizel) | yok | **yeni araç önerisi:** `alev_sicakligi_yakit(FAR, T3_K, P3_Pa, hc_orani, LHV_J_kg)` |
| Hava/ürün özellikleri (ρ, μ, k, c_p) | yok (paket içinde `thermo.rho`, `mu_air`, `k_air`) | **yeni araç önerisi:** `gaz_ozellikleri(T_K, P_Pa)` |

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
