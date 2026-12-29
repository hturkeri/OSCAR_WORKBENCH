---
name: aj-c-kesit-ve-gorsel-de-sik-yapilan-hatala
description: "Kesit ve görsel denetim: Sık yapılan hatalar. Yanma odası modelini meridyen kesiti, swirler kesiti ve birkaç yönden görüntüyle (model_render, ui_camera, ui_screenshot) denetleyerek deliklerin cidarı kestiğini, akış hacminin tek parça olduğunu ve değişikliğin doğru yere uygulandığını gözle doğrular."
---

# Kesit ve görsel denetim — Sık yapılan hatalar

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-kesit-ve-gorsel-de-amac`, `aj-c-kesit-ve-gorsel-de-adimlar`, `aj-c-kesit-ve-gorsel-de-denetim-listesi`, `aj-c-kesit-ve-gorsel-de-onay-gerektiren-ad`, `aj-c-kesit-ve-gorsel-de-ornek-ornektir`.

- Tek bir izometrik görüntüyle yetinmek; iç ayrıntı görünmez.
- Akış hacmi ile donanımı birlikte çizip birbirini örtmesine izin vermek (`bodies` ile seç).
- Kesit normalini ters verip boş görüntü almak ve "model boş" sanmak.
- Faz kaydırılmış sırayı XY kesitinde arayıp "delik yok" demek.
- Görüntüden kalınlık/çap tahmin etmek.
- Görüntü iyi görünüyor diye `timeline` ve kural denetimini atlamak.
