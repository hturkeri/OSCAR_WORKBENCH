---
name: aj-c-mitcad-model-tanim-birimler
description: "MitCad model tanıma: Birimler. MitCad'de açık yanma odası modelinin gövdelerini (kasa/akış hacmi, liner, kubbe, swirler), özellik ağacını, sektör açısını, OL*/IL* delik sıralarını ve adlandırılmış yüzlerini (inlet/outlet/periodic/wall) tanıyıp özet çıkarır; her CAD işinden önce kullan."
---

# MitCad model tanıma — Birimler

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-mitcad-model-tanim-amac`, `aj-c-mitcad-model-tanim-yanma-odasi-sozlug`, `aj-c-mitcad-model-tanim-adimlar`, `aj-c-mitcad-model-tanim-denetimler`, `aj-c-mitcad-model-tanim-sik-yapilan-hatala`, `aj-c-mitcad-model-tanim-ornek-ornektir`.

- `model_query` `parameters` sonucunda `value` mm ya da **radyan**; `text` alanı birimiyle okunur (`"38 deg"`).
  Açı için `value` değil `text` kullan.
- `mitcad-info` ve `delik_siralari` açıları derece, uzunlukları mm verir.
- `OLi_N` / `ILi_N` **360° için** delik adedidir (sektördeki adet = N / enjektör sayısı).
