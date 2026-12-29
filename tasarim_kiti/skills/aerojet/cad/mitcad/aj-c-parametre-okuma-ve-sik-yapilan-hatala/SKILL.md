---
name: aj-c-parametre-okuma-ve-sik-yapilan-hatala
description: "Parametre okuma ve adlandırma: Sık yapılan hatalar. MitCad yanma odası modelinin yayınlanmış parametrelerini (OL*/IL*, FT_*, SW_*, Dome_*, Diff_*, NGV_*) doğru birimle okur, adlandırma sözleşmesini uygular ve yeni parametre yayınlarken adı/birimi/açıklamayı kurala bağlar."
---

# Parametre okuma ve adlandırma — Sık yapılan hatalar

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-parametre-okuma-ve-amac`, `aj-c-parametre-okuma-ve-ad-sozlesmesi`, `aj-c-parametre-okuma-ve-adimlar`, `aj-c-parametre-okuma-ve-birimler`, `aj-c-parametre-okuma-ve-denetimler`, `aj-c-parametre-okuma-ve-ornek-ornektir`.

- Açıya çıplak sayı yazmak (radyan olur).
- `d156` gibi model parametresini tasarım değişkeni sanıp değiştirmek.
- Yeni sırada yalnız `_d` yayınlayıp `_x` ve `_N`'yi unutmak.
- Yayınlanmış bir adı yeniden adlandırmak: `analyze`, `tune` ve Workbench tasarım noktaları o adı arar; kırılır.
- `mitcad_parametre_ayarla`'ya birimsiz değer vermek (`{"SW_Vane_angle": 40}` → ifade `"40"`): birimi yaz.
