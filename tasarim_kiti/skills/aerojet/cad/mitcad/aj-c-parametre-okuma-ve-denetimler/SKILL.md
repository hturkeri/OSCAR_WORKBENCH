---
name: aj-c-parametre-okuma-ve-denetimler
description: "Parametre okuma ve adlandırma: Denetimler. MitCad yanma odası modelinin yayınlanmış parametrelerini (OL*/IL*, FT_*, SW_*, Dome_*, Diff_*, NGV_*) doğru birimle okur, adlandırma sözleşmesini uygular ve yeni parametre yayınlarken adı/birimi/açıklamayı kurala bağlar."
---

# Parametre okuma ve adlandırma — Denetimler

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-parametre-okuma-ve-amac`, `aj-c-parametre-okuma-ve-ad-sozlesmesi`, `aj-c-parametre-okuma-ve-adimlar`, `aj-c-parametre-okuma-ve-birimler`, `aj-c-parametre-okuma-ve-sik-yapilan-hatala`, `aj-c-parametre-okuma-ve-ornek-ornektir`.

- Her `OLi`/`ILi` için üç parametre de var ve yayınlanmış mı.
- Açıklama (`comment`) dolu mu; yeni parametrede İngilizce kısa açıklama yaz (mevcut modelle tutarlı olsun, ör.
  `OL8 hole row: hole diameter`).
- Ad çakışması yok mu; büyük/küçük harf sözleşmeye uyuyor mu (`OL`, `IL`, `FT`, `SW` büyük).
- Bir ifade başka parametreye bağlıysa (`dependencies` dolu) onu değiştirmek zincirleme etki yapar: raporla.

### Onay gerektiren adımlar
- `add_parameter`, `set_parameter` (yayınlama bayrağı dahil), `rename_parameter`: hepsi model değiştirir → onay.
- Okuma sorguları onaysız.
