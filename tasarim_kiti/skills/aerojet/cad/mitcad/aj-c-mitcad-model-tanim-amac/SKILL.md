---
name: aj-c-mitcad-model-tanim-amac
description: "MitCad model tanıma: Amaç. MitCad'de açık yanma odası modelinin gövdelerini (kasa/akış hacmi, liner, kubbe, swirler), özellik ağacını, sektör açısını, OL*/IL* delik sıralarını ve adlandırılmış yüzlerini (inlet/outlet/periodic/wall) tanıyıp özet çıkarır; her CAD işinden önce kullan."
---

# MitCad model tanıma — Amaç

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-mitcad-model-tanim-yanma-odasi-sozlug`, `aj-c-mitcad-model-tanim-adimlar`, `aj-c-mitcad-model-tanim-birimler`, `aj-c-mitcad-model-tanim-denetimler`, `aj-c-mitcad-model-tanim-sik-yapilan-hatala`, `aj-c-mitcad-model-tanim-ornek-ornektir`.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.

Değişiklik yapmadan önce modelin ne olduğunu saptamak: hangi gövde hangi parça, sektör kaç derece, hangi delik
sıraları var, hangi özellik bastırılmış ya da hatalı, yüzler adlandırılmış mı. Bu skill **yalnız okur**.

### Girdiler
- Model yolu (ör. `models/AeroJET-CC-R02.mitcad`) ya da MitCad'de zaten açık belge.
