---
name: aj-c-kesit-ve-gorsel-de-onay-gerektiren-ad
description: "Kesit ve görsel denetim: Onay gerektiren adımlar. Yanma odası modelini meridyen kesiti, swirler kesiti ve birkaç yönden görüntüyle (model_render, ui_camera, ui_screenshot) denetleyerek deliklerin cidarı kestiğini, akış hacminin tek parça olduğunu ve değişikliğin doğru yere uygulandığını gözle doğrul"
---

# Kesit ve görsel denetim — Onay gerektiren adımlar

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-kesit-ve-gorsel-de-amac`, `aj-c-kesit-ve-gorsel-de-adimlar`, `aj-c-kesit-ve-gorsel-de-denetim-listesi`, `aj-c-kesit-ve-gorsel-de-sik-yapilan-hatala`, `aj-c-kesit-ve-gorsel-de-ornek-ornektir`.

- `model_render` / `ui_screenshot` çağrısında `path` vermek dosya yazar: yeni dosya adı için kısa onay al,
  `overwrite: true` yalnız açık istekle.
- `ui_camera`, `ui_select` kullanıcının görünümünü/seçimini değiştirir: kullanıcı o an çalışıyorsa haber ver.
- Kesit için modele yeni analiz/özellik eklemek (`add_analysis`) model değiştirir: onay gerekir; bunun yerine
  `model_render` `section` kullan (modeli değiştirmez).
