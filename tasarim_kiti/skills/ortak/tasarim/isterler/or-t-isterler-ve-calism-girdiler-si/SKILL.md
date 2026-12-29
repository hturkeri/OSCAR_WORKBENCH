---
name: or-t-isterler-ve-calism-girdiler-si
description: "İsterler ve çalışma noktaları: Girdiler (SI). Yanma odası boyutlandırmasına başlamadan önce isterleri, tasarım ve tasarım dışı çalışma noktalarını, zarfı ve hedefleri toplamak, birimlerini denetlemek ve eksik veriyi kullanıcıya sormak için kullan."
---

# İsterler ve çalışma noktaları — Girdiler (SI)

Mimari: ortak · Grup: tasarim / isterler. Aynı konunun diğer parçaları: `or-t-isterler-ve-calism-amac`, `or-t-isterler-ve-calism-eksik-veri-once-so`, `or-t-isterler-ve-calism-adimlar`, `or-t-isterler-ve-calism-hangi-sayi-hangi-a`, `or-t-isterler-ve-calism-denetimler`, `or-t-isterler-ve-calism-sik-yapilan-hatala`, `or-t-isterler-ve-calism-fiziksel-yon-hatir`, `or-t-isterler-ve-calism-ornek-yer-tutucu-s`.

| Grup | Alan | Birim | Zorunlu mu |
|---|---|---|---|
| Mimari | `combustor_type` (annular / tubular / tubo-annular), akış yönü (düz / ters) | — | evet |
| Tasarım noktası | `m_air_kg_s` | kg/s | evet |
| | `P3_Pa` (toplam basınç, yanma odası girişi) | Pa | evet |
| | `T3_K` | K | evet |
| | `T4_K` ya da `FAR` (ikisinden biri) | K / — | evet |
| | `dP34_over_P3` (toplam basınç kaybı oranı) | — | evet |
| | `dP_diffuser_over_P3` | — | önerilir |
| Yakıt | ad, `hc_molar_ratio`, `LHV_J_kg`, `T_fuel_K` | —, J/kg, K | Jet-A dışındaysa evet |
| Zarf | kompresör çıkışı ve türbin girişi göbek/uç yarıçapları, en büyük dış yarıçap, en küçük iç yarıçap, en büyük boy | m | sentez için evet |
| Tasarım dışı noktalar | her biri için `m_air_kg_s`, `P3_Pa`, `T3_K`, `T4_K` ya da `FAR`, varsa `SMD_m` | SI | önerilir |
| Hedefler | PF, liner metal sıcaklığı, ömür, LBO payı, EI_NOx, EI_CO, θ alt sınırı | —, K, saat, —, g/kg | önerilir |
| Malzeme | liner, kasa, TBC | — | önerilir |
