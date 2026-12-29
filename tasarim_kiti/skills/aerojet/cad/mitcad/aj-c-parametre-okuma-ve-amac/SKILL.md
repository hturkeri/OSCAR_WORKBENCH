---
name: aj-c-parametre-okuma-ve-amac
description: "Parametre okuma ve adlandırma: Amaç. MitCad yanma odası modelinin yayınlanmış parametrelerini (OL*/IL*, FT_*, SW_*, Dome_*, Diff_*, NGV_*) doğru birimle okur, adlandırma sözleşmesini uygular ve yeni parametre yayınlarken adı/birimi/açıklamayı kurala bağlar."
---

# Parametre okuma ve adlandırma — Amaç

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-parametre-okuma-ve-ad-sozlesmesi`, `aj-c-parametre-okuma-ve-adimlar`, `aj-c-parametre-okuma-ve-birimler`, `aj-c-parametre-okuma-ve-denetimler`, `aj-c-parametre-okuma-ve-sik-yapilan-hatala`, `aj-c-parametre-okuma-ve-ornek-ornektir`.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.

Yayınlanmış (published) parametreler tasarım arayüzüdür: 1D analiz (`python -m combustor analyze`), `tune`,
Workbench tasarım noktaları ve bu skill seti aynı adları okur. Bu skill parametreleri hatasız okumayı ve
yeni parametreyi sözleşmeye uygun adlandırmayı öğretir.

### Girdiler
- Açık MitCad belgesi (bkz. `mitcad-model-tanima`) ya da `.mitcad` dosya yolu.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
