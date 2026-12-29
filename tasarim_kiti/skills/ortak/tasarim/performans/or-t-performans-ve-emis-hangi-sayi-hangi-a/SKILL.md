---
name: or-t-performans-ve-emis-hangi-sayi-hangi-a
description: "Performans ve emisyon: Hangi sayı hangi araçtan. Boyutlandırılmış ya da mevcut bir yanma odasının yanma verimini, theta yüklemesini, fakir sönme payını, tutuşmasını, çıkış sıcaklık dağılımını (PF/OTDF) ve NOx/CO eğilimlerini bütün çalışma noktalarında değerlendirmek gerektiğinde kullan."
---

# Performans ve emisyon — Hangi sayı hangi araçtan

Mimari: ortak · Grup: tasarim / performans. Aynı konunun diğer parçaları: `or-t-performans-ve-emis-amac`, `or-t-performans-ve-emis-girdiler-si`, `or-t-performans-ve-emis-tanimlar`, `or-t-performans-ve-emis-adimlar`, `or-t-performans-ve-emis-sorun-donus-adimi`, `or-t-performans-ve-emis-denetimler`, `or-t-performans-ve-emis-korelasyon-gecerli`, `or-t-performans-ve-emis-sik-yapilan-hatala`, `or-t-performans-ve-emis-fiziksel-yon-hatir`, `or-t-performans-ve-emis-ornek-girdiler-yer`.

| Sayı | Araç |
|---|---|
| Nokta bazında verim, θ, EI_NOx (iki korelasyon), EI_CO, EI_UHC, sönme FAR'ı, LBO payı | `python -m combustor run` / `analyze` → `aero/performance.py: evaluate_point` |
| PF | `pattern_factor` |
| θ (tek nokta) | `theta_parametresi` |
| Mevcut AeroJET için özet (PF, θ, verim, EI_CO, LBO payı) | `aerojet_ister_analiz` |
| ICAO iniş-kalkış çevrimi Dp/Foo | `python -m combustor run` (`takeoff`/`climb`/`approach`/`idle` adlı noktalar varsa) → `lto_dp_over_foo` |
| Bağımsız sayısal sağlama | `python -m combustor audit runs/<ad>` |
| 1D – CFD kıyası | `python -m combustor compare-cfd` |
| Tek nokta performansı (hızlı soru-cevap) | **yeni araç önerisi:** `nokta_performansi(ister, nokta)` → `evaluate_point` sarmalayıcısı |
| Tutuşma / yeniden tutuşma zarfı | **yeni araç önerisi:** `tutusma_denetimi(P3, T3, U_ref, SMD, FAR_yerel, kivilcim_enerjisi)` (Ballal & Lefebvre en düşük tutuşma enerjisi ailesi) |
| Kalış süresi | **yeni araç önerisi:** `kalis_suresi(V_bolge, m, P3, T_bolge)` |
| Gelişmiş NOx/CO (reaktör ağı, Rizk–Mongia) | **yeni araç önerisi:** `aero/performance.py` genişletmesi (`docs/mimari.md`) |

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
