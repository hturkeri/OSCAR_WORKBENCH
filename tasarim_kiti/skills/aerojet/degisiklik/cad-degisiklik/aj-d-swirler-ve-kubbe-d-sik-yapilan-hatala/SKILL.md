---
name: aj-d-swirler-ve-kubbe-d-sik-yapilan-hatala
description: "Swirler ve kubbe değişikliği: Sık yapılan hatalar. Swirler kanat açısı/sayısı, göbek ve uç yarıçapı, örtü (shroud) ölçüleri ile kubbe ve alev tüpü ana ölçülerini (Dome_*, FT_l, FT_r_*) MitCad'de tek tek değiştirir, kanat/dolgu özelliklerinin ve akış hacminin bozulmadığını doğrular."
---

# Swirler ve kubbe değişikliği — Sık yapılan hatalar

Mimari: aerojet · Grup: degisiklik / cad-degisiklik. Aynı konunun diğer parçaları: `aj-d-swirler-ve-kubbe-d-amac`, `aj-d-swirler-ve-kubbe-d-parametreler-r02`, `aj-d-swirler-ve-kubbe-d-adimlar`, `aj-d-swirler-ve-kubbe-d-denetimler`, `aj-d-swirler-ve-kubbe-d-ornek-ornektir`.

- Açı ve kanat sayısını aynı anda değiştirip hangi özelliğin neden düştüğünü bulamamak.
- Kanat açısını çok büyük adımla değiştirip kanat ucu kesimini (`SW_Vane_Tip_Cut`) ya da dolguyu düşürmek.
- `timeline` "ok" görünce bitti sanmak: gövde sayısı ve `CC` hacmine de bak, kesit al.
- `FT_l`'yi değiştirip delik sıralarını ve NGV örtmesini yeniden denetlememek.
- Parametre yerine sketch'i elle düzenlemek (parametrik bağ kopar).
