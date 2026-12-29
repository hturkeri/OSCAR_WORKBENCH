---
name: aj-c-mitcad-model-tanim-denetimler
description: "MitCad model tanıma: Denetimler. MitCad'de açık yanma odası modelinin gövdelerini (kasa/akış hacmi, liner, kubbe, swirler), özellik ağacını, sektör açısını, OL*/IL* delik sıralarını ve adlandırılmış yüzlerini (inlet/outlet/periodic/wall) tanıyıp özet çıkarır; her CAD işinden önce kullan."
---

# MitCad model tanıma — Denetimler

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-mitcad-model-tanim-amac`, `aj-c-mitcad-model-tanim-yanma-odasi-sozlug`, `aj-c-mitcad-model-tanim-adimlar`, `aj-c-mitcad-model-tanim-birimler`, `aj-c-mitcad-model-tanim-sik-yapilan-hatala`, `aj-c-mitcad-model-tanim-ornek-ornektir`.

- Gövde adları beklenen kümede mi: `FT`, `SW`, `SW_Shroud`, `Ferrule`, `ANN`, `CC`. Varsayılan adlı gövde
  (`Body1` gibi) bir kesimden artan parça olabilir; özetinde belirt, silme.
- Sektör açısı × enjektör sayısı = 360 olmalı; her `N` enjektör sayısının katı olmalı.
- Bastırılmış desenleri listele (R02'de `IL4 Pattern` bastırılmıştır: sektörde tek delik vardır).
- MitCad'in gösterdiği parametre değerleri ile `mitcad-info` çıktısı aynı mı.
- Model düz akışlı mı? `FT`/`ANN` sketch'i ya da `FT_Body` yoksa veya akış kubbeye ters yönden giriyorsa
  (reverse-flow) çevrimdışı araçlar güvenilmez: kullanıcıya söyle.

### Onay gerektiren adımlar
- `document_open` içinde `discard: true`. Başka hiçbir adım yazmaz.
