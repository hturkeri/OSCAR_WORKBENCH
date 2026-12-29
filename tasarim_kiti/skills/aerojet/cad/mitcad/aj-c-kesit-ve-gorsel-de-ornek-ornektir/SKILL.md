---
name: aj-c-kesit-ve-gorsel-de-ornek-ornektir
description: "Kesit ve görsel denetim: Örnek (örnektir). Yanma odası modelini meridyen kesiti, swirler kesiti ve birkaç yönden görüntüyle (model_render, ui_camera, ui_screenshot) denetleyerek deliklerin cidarı kestiğini, akış hacminin tek parça olduğunu ve değişikliğin doğru yere uygulandığını gözle doğrular."
---

# Kesit ve görsel denetim — Örnek (örnektir)

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-kesit-ve-gorsel-de-amac`, `aj-c-kesit-ve-gorsel-de-adimlar`, `aj-c-kesit-ve-gorsel-de-denetim-listesi`, `aj-c-kesit-ve-gorsel-de-onay-gerektiren-ad`, `aj-c-kesit-ve-gorsel-de-sik-yapilan-hatala`.

```json
{"bodies": ["F62.b0"], "view": "front", "projection": "orthographic",
 "section": {"origin": [0, 0, 0], "normal": [0, 0, 1]}, "size": [1280, 720]}
```
Rapor satırı: "CC meridyen kesiti: OL4 deliği dış anülüsü alev tüpüne bağlıyor, cidarı tam kesiyor; akış hacmi
tek parça. Uygun." (Gövde uid'si modelden sorgulanır; `F62.b0` R02 içindir.)
