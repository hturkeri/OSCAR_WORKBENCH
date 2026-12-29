---
name: or-t-performans-ve-emis-girdiler-si
description: "Performans ve emisyon: Girdiler (SI). Boyutlandırılmış ya da mevcut bir yanma odasının yanma verimini, theta yüklemesini, fakir sönme payını, tutuşmasını, çıkış sıcaklık dağılımını (PF/OTDF) ve NOx/CO eğilimlerini bütün çalışma noktalarında değerlendirmek gerektiğinde kullan."
---

# Performans ve emisyon — Girdiler (SI)

Mimari: ortak · Grup: tasarim / performans. Aynı konunun diğer parçaları: `or-t-performans-ve-emis-amac`, `or-t-performans-ve-emis-tanimlar`, `or-t-performans-ve-emis-adimlar`, `or-t-performans-ve-emis-hangi-sayi-hangi-a`, `or-t-performans-ve-emis-sorun-donus-adimi`, `or-t-performans-ve-emis-denetimler`, `or-t-performans-ve-emis-korelasyon-gecerli`, `or-t-performans-ve-emis-sik-yapilan-hatala`, `or-t-performans-ve-emis-fiziksel-yon-hatir`, `or-t-performans-ve-emis-ornek-girdiler-yer`.

| Girdi | Birim | Kaynak |
|---|---|---|
| Çalışma noktaları (ṁ, P3, T3, FAR ya da T4) | kg/s, Pa, K, — | ister dosyası |
| A_ref, D_ref, liner hacmi, birincil bölge hacmi | m², m, m³ | referans boyutlandırma |
| Hava dağılımı (f_pz) | — | hava dağılımı |
| Liner basınç düşümü oranı | — | boyutlandırma / analiz |
| Damla çapı SMD | m | enjektör adımı (varsayılan 50·10⁻⁶ yer tutucu) |
| Sönme sabiti A′ | — | `calibration.lbo.A_prime`; yoksa yer tutucu |
| Hedefler | — | `targets` |
