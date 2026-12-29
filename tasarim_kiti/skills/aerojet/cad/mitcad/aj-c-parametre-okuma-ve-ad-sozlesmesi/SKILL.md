---
name: aj-c-parametre-okuma-ve-ad-sozlesmesi
description: "Parametre okuma ve adlandırma: Ad sözleşmesi. MitCad yanma odası modelinin yayınlanmış parametrelerini (OL*/IL*, FT_*, SW_*, Dome_*, Diff_*, NGV_*) doğru birimle okur, adlandırma sözleşmesini uygular ve yeni parametre yayınlarken adı/birimi/açıklamayı kurala bağlar."
---

# Parametre okuma ve adlandırma — Ad sözleşmesi

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-parametre-okuma-ve-amac`, `aj-c-parametre-okuma-ve-adimlar`, `aj-c-parametre-okuma-ve-birimler`, `aj-c-parametre-okuma-ve-denetimler`, `aj-c-parametre-okuma-ve-sik-yapilan-hatala`, `aj-c-parametre-okuma-ve-ornek-ornektir`.

| Önek | Anlam | Örnek adlar |
|---|---|---|
| `OL{i}_x`, `OL{i}_d`, `OL{i}_N` | dış liner i. sıra: eksenel konum, çap, 360° adet | `OL4_x`, `OL4_d`, `OL4_N` |
| `IL{i}_x`, `IL{i}_d`, `IL{i}_N` | iç liner i. sıra | `IL2_d` |
| `OL{i}_theta` / `IL{i}_theta` | sıranın ilk deliğinin çevresel açısı (yalnız kaydırılmış sıralarda) | `OL3_theta` |
| `FT_*` | alev tüpü | `FT_l`, `FT_r_OL`, `FT_r_IL`, `FT_r_exit`, `FT_OL_div_angle` |
| `Dome_*` | kubbe geçişi | `Dome_OL_h`, `Dome_IL_h`, `Dome_OL_angle`, `Dome_IL_angle` |
| `SW_*` | swirler | `SW_r_tip`, `SW_r_hub`, `SW_Vane_angle`, `SW_Vane_N`, `SW_Vane_l`, `SW_l_hub`, `SW_Shroud_l` |
| `Diff_*`, `ST_r`, `NGV_*` | zarf: difüzör, mil tüpü, türbin girişi | `Diff_r_hub`, `Diff_r_tip`, `NGV_r_hub`, `NGV_r_tip` |

`d7`, `d156` gibi adlar özelliklerin kendi ölçüleridir (model parametresi); tasarım arayüzü değildir, doğrudan
değiştirme.
