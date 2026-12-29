---
name: or-t-liner-sogutma-ve-d-girdiler-si
description: "Liner soğutma ve duvar sıcaklığı: Girdiler (SI). Liner metal sıcaklığını ışınım ve taşınım dengesiyle hesaplamak, soğutma türünü (film, efüzyon, ısıl bariyer kaplama, soğutmasız) ve soğutma havası oranını belirlemek gerektiğinde kullan."
---

# Liner soğutma ve duvar sıcaklığı — Girdiler (SI)

Mimari: ortak · Grup: tasarim / sogutma. Aynı konunun diğer parçaları: `or-t-liner-sogutma-ve-d-amac`, `or-t-liner-sogutma-ve-d-model-lefebvre-isi`, `or-t-liner-sogutma-ve-d-adimlar`, `or-t-liner-sogutma-ve-d-karar-sirasi`, `or-t-liner-sogutma-ve-d-hangi-sayi-hangi-a`, `or-t-liner-sogutma-ve-d-denetimler-tipik-d`, `or-t-liner-sogutma-ve-d-sik-yapilan-hatala`, `or-t-liner-sogutma-ve-d-fiziksel-yon-hatir`, `or-t-liner-sogutma-ve-d-ornek-yer-tutucu-s`.

| Girdi | Birim | Kaynak |
|---|---|---|
| P3, T3, FAR, bölge sıcaklıkları | Pa, K, —, K | önceki adımlar |
| Liner ve anülüs geometrisi | m | referans boyutlandırma |
| Hava dağılımı ve delik yerleşimi | — | önceki adımlar |
| `cooling_type` | `film_slot` / `effusion` / `none` | tasarım kararı |
| Yarık yüksekliği, dudak kalınlığı, yarık adımı | m | `slot_height_m`, `slot_lip_thickness_m`, `slot_pitch_m` |
| Liner kalınlığı, kaplama kalınlığı | m | `liner_thickness_m`, `tbc_thickness_m` |
| Malzeme (liner, kaplama) | — | `combustor/data/materials.json` (**yaklaşık**) |
| Metal sıcaklık sınırı | K | `targets.liner_metal_T_max_K` |
| Yakıt hidrojen kütle yüzdesi | % | parlaklık faktörü için |
