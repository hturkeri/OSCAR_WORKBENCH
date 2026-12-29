---
name: aj-c-parametre-okuma-ve-birimler
description: "Parametre okuma ve adlandırma: Birimler. MitCad yanma odası modelinin yayınlanmış parametrelerini (OL*/IL*, FT_*, SW_*, Dome_*, Diff_*, NGV_*) doğru birimle okur, adlandırma sözleşmesini uygular ve yeni parametre yayınlarken adı/birimi/açıklamayı kurala bağlar."
---

# Parametre okuma ve adlandırma — Birimler

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-parametre-okuma-ve-amac`, `aj-c-parametre-okuma-ve-ad-sozlesmesi`, `aj-c-parametre-okuma-ve-adimlar`, `aj-c-parametre-okuma-ve-denetimler`, `aj-c-parametre-okuma-ve-sik-yapilan-hatala`, `aj-c-parametre-okuma-ve-ornek-ornektir`.

- JSON'da çıplak sayı: uzunluk **mm**, açı **radyan**. `{"value": 40}` bir açı parametresinde 40 radyandır.
- Dereceyi daima metinle yaz: `"expression": "40 deg"`. Uzunluğu da metinle yaz: `"7.0 mm"`.
- Adetler birimsizdir: `"16"`.
- Sorgu sonucunda açı okurken `value` (radyan) yerine `text` (`"38 deg"`) alanını kullan. Dönüşümü kafadan yapma.
- `.mitcad` dosyasında da açı `value` radyan, `expression` derece metnidir; `mitcad_io.read` dereceye çevirir.
