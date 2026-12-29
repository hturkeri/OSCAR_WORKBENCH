---
name: aj-d-swirler-ve-kubbe-d-parametreler-r02
description: "Swirler ve kubbe değişikliği: Parametreler (R02). Swirler kanat açısı/sayısı, göbek ve uç yarıçapı, örtü (shroud) ölçüleri ile kubbe ve alev tüpü ana ölçülerini (Dome_*, FT_l, FT_r_*) MitCad'de tek tek değiştirir, kanat/dolgu özelliklerinin ve akış hacminin bozulmadığını doğrular."
---

# Swirler ve kubbe değişikliği — Parametreler (R02)

Mimari: aerojet · Grup: degisiklik / cad-degisiklik. Aynı konunun diğer parçaları: `aj-d-swirler-ve-kubbe-d-amac`, `aj-d-swirler-ve-kubbe-d-adimlar`, `aj-d-swirler-ve-kubbe-d-denetimler`, `aj-d-swirler-ve-kubbe-d-sik-yapilan-hatala`, `aj-d-swirler-ve-kubbe-d-ornek-ornektir`.

| Parametre | Anlam | Birim |
|---|---|---|
| `SW_Vane_angle` | kanat açısı | deg |
| `SW_Vane_N` | kanat sayısı | adet |
| `SW_r_hub`, `SW_r_tip` | göbek ve uç yarıçapı | mm |
| `SW_Vane_l`, `SW_l_hub` | kanat ve göbek boyu | mm |
| `SW_Shroud_l`, `SW_ShroudInlet_h`, `SW_ShroudInlet_angle` | örtü boyu, giriş yüksekliği ve açısı | mm, mm, deg |
| `FuelNozzle_l` | yakıt nozulu boyu | mm |
| `Dome_OL_h`, `Dome_IL_h`, `Dome_OL_angle`, `Dome_IL_angle` | kubbe–liner geçiş pahı | mm, deg |
| `FT_l`, `FT_r_OL`, `FT_r_IL`, `FT_r_exit`, `FT_OL_div_angle` | alev tüpü boyu, yarıçapları, çıkış daralma açısı | mm, deg |

Enjektör sayısı parametre değildir: `FT_Body` sektör açısından gelir (360 / açı). Sektör açısını değiştirmek
bütün delik adetlerini, periyodik yüzleri ve ağı etkiler; bu skill'in kapsamı dışında, kullanıcıya sor.
