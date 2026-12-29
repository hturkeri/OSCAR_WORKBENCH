---
name: yanma-mekanik-kontrol
description: Yanma odası mekanik/yapısal kapalı form hesapları (kodda, `combustor/mech`) — liner burkulma (Windenburg-Trilling), çember ve ısıl gerilme, Larson-Miller sürünme, Manson evrensel eğimler LCF, kasa patlama ve iç kasa burkulma, kabuk-akustik ve motor devir katı frekans ayrımı, kütle. Mekanik kontroller başarısız olduğunda veya FEA öncesi ön boyutlandırmada kullan.
---
# Mekanik kontroller

Kod: `combustor/mech/structural.py`, malzemeler `combustor/mech/materials.py` + `data/materials.json` (YAKLAŞIK değerler — sertifikalı veriyle değiştir).

| Kontrol | Yöntem | Ana değişkenler |
|---|---|---|
| Dış liner burkulma | p_cr kısa silindir (Windenburg-Trilling) / uzun silindir | t, rijitleyici aralığı (`liner_stiffener_pitch_m`), E(T) |
| Sürünme | σ_çember = ΔP_L r/t, LMP = T(20+log t_r) | T_metal, t, malzeme |
| Isıl gerilme / LCF | σ = Eα ΔT/(2(1−ν)), Δε = K_t α ΔT/(1−ν) | ΔT duvar, `lcf_stress_concentration` |
| Kasa | t = P_proof r / min(σy/1.5, σu/2.4), patlama oranı | `casing_material_thickness_m` |
| Titreşim | Donnell-Mushtari kabuk modları vs boyuna/çevresel akustik, EO | t, L, T, `shaft_speed_rpm` |

Sentez modunda `auto_liner_thickness` sürünme/burkulma/LCF için kalınlığı 0.1 mm adımla artırır (üst sınır `liner_thickness_max_m`).
Kesin onay için FEA: MitCad'den donanım STEP'i al, termal yükleri `tasarim.json → duvar` profilinden ver.
