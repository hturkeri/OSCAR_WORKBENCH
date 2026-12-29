---
name: aj-c-kesit-ve-gorsel-de-amac
description: "Kesit ve görsel denetim: Amaç. Yanma odası modelini meridyen kesiti, swirler kesiti ve birkaç yönden görüntüyle (model_render, ui_camera, ui_screenshot) denetleyerek deliklerin cidarı kestiğini, akış hacminin tek parça olduğunu ve değişikliğin doğru yere uygulandığını gözle doğrular."
---

# Kesit ve görsel denetim — Amaç

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-kesit-ve-gorsel-de-adimlar`, `aj-c-kesit-ve-gorsel-de-denetim-listesi`, `aj-c-kesit-ve-gorsel-de-onay-gerektiren-ad`, `aj-c-kesit-ve-gorsel-de-sik-yapilan-hatala`, `aj-c-kesit-ve-gorsel-de-ornek-ornektir`.

Sayıların kaçırdığı biçim hatalarını yakalamak: cidarı delmeyen delik, liner dışına çıkan sıra, kopuk akış
hacmi, kanada değmeyen örtü, kesme düzleminin kanadı kesmesi. Görüntü biçimi doğrular; **ölçü görüntüden
okunmaz**, sorgudan ölçülür.

### Girdiler
- Açık belge (değişiklik uygulanmış, `timeline` temiz).
- Hangi değişikliğin denetleneceği (sıra adı, swirler, kubbe).
- İsteğe bağlı: görüntü için izinli klasörde dosya yolu.

### Eksenler
Motor ekseni X; meridyen profilleri XY düzleminde (x eksenel, y yarıçap). Sektör XY düzlemine göre simetriktir.
Bu yüzden XY düzleminden alınan kesit meridyen kesitidir.
