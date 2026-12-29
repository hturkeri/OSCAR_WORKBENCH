---
name: yanma-isterler
description: Yanma odası ister (requirements) JSON dosyasını oluşturma, tamamlama ve doğrulama. Tasarım noktası, tasarım dışı noktalar, zarf, hedefler, malzemeler ve tasarım seçenekleri. Yeni bir tasarım ya da analiz başlamadan önce kullan.
---
# Yanma odası isterleri

Dosya: `requirements/<ad>.json`. Şema ve varsayılanlar: `combustor/requirements.py` (`DEFAULTS`). Örnekler:
`requirements/ornek_annular_turbofan.json` (sıfırdan sentez), `requirements/aerojet_cc_r02.json` (mevcut MitCad modeli).

## Zorunlu
- `design_point`: `m_air_kg_s`, `P3_Pa`, `T3_K`, `T4_K` (ya da `FAR`), `dP34_over_P3`, `dP_diffuser_over_P3`
- Sentez modu: `envelope.compressor_exit` / `turbine_inlet` yarıçapları (ya da `mean_radius_m`), `r_casing_outer_max_m`, `r_casing_inner_min_m`, `length_max_m`
- Analiz modu: `geometry_source.mitcad` (MitCad dosyası), isteğe bağlı `row_roles`, `x_pz_end_mm`, `x_sz_end_mm`, `axial_slip_allowance_mm`

## Önerilen
- `off_design_points`: ICAO LTO için `takeoff`/`climb`/`approach`/`idle` adlarıyla (LTO Dp hesabı), mikro turbojette rölanti ve ara devirler; irtifa/relight noktası (theta ve LBO için kritik). Her noktada `FAR` ya da `T4_K`; sprey için `SMD_m`.
- `targets`: `pattern_factor_max`, `liner_metal_T_max_K`, `creep_life_h`, `lcf_cycles`, `buckling_safety_factor_min`, `EI_NOx_max_g_kg`, `EI_CO_max_g_kg`, `lbo_margin_min`
- `materials`: `liner`, `casing`, `tbc` (seçenekler `combustor/data/materials.json`)
- `calibration.lbo.A_prime`: ölçülmüş LBO verisi varsa

## Kurallar
1. Kullanıcının vermediği her değeri `_varsayimlar` listesine yaz; raporlar bunu "onay bekliyor" diye gösterir.
2. `python -m combustor validate <dosya>` ile doğrula (analiz modunda zarf hatası beklenir ve yok sayılır).
3. Birimler SI; MitCad parametreleri mm/deg.
