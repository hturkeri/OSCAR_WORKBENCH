---
name: aj-d-swirler-ve-kubbe-d-ornek-ornektir
description: "Swirler ve kubbe değişikliği: Örnek (örnektir). Swirler kanat açısı/sayısı, göbek ve uç yarıçapı, örtü (shroud) ölçüleri ile kubbe ve alev tüpü ana ölçülerini (Dome_*, FT_l, FT_r_*) MitCad'de tek tek değiştirir, kanat/dolgu özelliklerinin ve akış hacminin bozulmadığını doğrular."
---

# Swirler ve kubbe değişikliği — Örnek (örnektir)

Mimari: aerojet · Grup: degisiklik / cad-degisiklik. Aynı konunun diğer parçaları: `aj-d-swirler-ve-kubbe-d-amac`, `aj-d-swirler-ve-kubbe-d-parametreler-r02`, `aj-d-swirler-ve-kubbe-d-adimlar`, `aj-d-swirler-ve-kubbe-d-denetimler`, `aj-d-swirler-ve-kubbe-d-sik-yapilan-hatala`.

İstek: "Swirler kanat açısını 38°'den 40°'ye çıkar."
```
1. mitcad_parametreler → SW_Vane_angle = "38 deg", SW_Vane_N = "8"
2. Onay: "SW_Vane_angle 38 → 40 deg, başka ölçü değişmiyor."            → evet
3. mitcad_parametre_ayarla {"degisiklikler": {"SW_Vane_angle": "40 deg"}}
4. timeline → Extrude3 ok, CircularPattern16 ok, Fillet1 ok, Fillet2 ok, Combine1–4 ok
5. bodies   → 7 gövde, CC hacmi > 0
6. kesit-ve-gorsel-denetim → swirler kesiti; kanatlar göbek ve örtüye değiyor
7. Onayla yeni revizyon olarak kaydet
```
