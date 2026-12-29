---
name: aj-c-kesit-ve-gorsel-de-denetim-listesi
description: "Kesit ve görsel denetim: Denetim listesi. Yanma odası modelini meridyen kesiti, swirler kesiti ve birkaç yönden görüntüyle (model_render, ui_camera, ui_screenshot) denetleyerek deliklerin cidarı kestiğini, akış hacminin tek parça olduğunu ve değişikliğin doğru yere uygulandığını gözle doğrular."
---

# Kesit ve görsel denetim — Denetim listesi

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-kesit-ve-gorsel-de-amac`, `aj-c-kesit-ve-gorsel-de-adimlar`, `aj-c-kesit-ve-gorsel-de-onay-gerektiren-ad`, `aj-c-kesit-ve-gorsel-de-sik-yapilan-hatala`, `aj-c-kesit-ve-gorsel-de-ornek-ornektir`.

- [ ] Her değiştirilen sıranın deliği cidarı **tam** kesiyor (kör delik yok).
- [ ] Delikler düz bölgede; büküm, kubbe pahı ya da çıkış daralmasına taşmıyor.
- [ ] Komşu sıraların delikleri birbirine değmiyor.
- [ ] Sektör kenarında yarım delik kalmıyor (periyodik yüz deliği kesmiyor) ya da iki kenarda eş.
- [ ] `CC` tek parça; içinde yüzen katı ya da kapalı boşluk yok.
- [ ] Swirler kanat sayısı parametreyle aynı; kanatlar göbek ve örtüye bağlı; sektör düzlemi kanadı kesmiyor.
- [ ] Liner çıkışı NGV girişiyle hizalı; liner kasaya değmiyor.
- [ ] Bastırılmış desenler beklendiği gibi (R02: `IL4 Pattern`).
