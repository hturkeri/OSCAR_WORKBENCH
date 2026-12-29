---
name: aj-c-mitcad-model-tanim-yanma-odasi-sozlug
description: "MitCad model tanıma: Yanma odası sözlüğü (AeroJET sözleşmesi). MitCad'de açık yanma odası modelinin gövdelerini (kasa/akış hacmi, liner, kubbe, swirler), özellik ağacını, sektör açısını, OL*/IL* delik sıralarını ve adlandırılmış yüzlerini (inlet/outlet/periodic/wall) tanıyıp özet çıkarır; her CAD iş"
---

# MitCad model tanıma — Yanma odası sözlüğü (AeroJET sözleşmesi)

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-mitcad-model-tanim-amac`, `aj-c-mitcad-model-tanim-adimlar`, `aj-c-mitcad-model-tanim-birimler`, `aj-c-mitcad-model-tanim-denetimler`, `aj-c-mitcad-model-tanim-sik-yapilan-hatala`, `aj-c-mitcad-model-tanim-ornek-ornektir`.

| Parça | Modelde | Not |
|---|---|---|
| Alev tüpü / liner + kubbe | sketch `FT` → revolve `FT_Body` → gövde `FT` | meridyen profili: x eksenel, y yarıçap (mm) |
| Kasa / akış hacmi | sketch `ANN` → revolve → gövde `ANN` | difüzör çıkışından NGV girişine |
| CFD akış alanı | gövde `CC` = `ANN` − (`FT`, `SW`, `SW_Shroud`, `Ferrule`) | combine (cut) özellikleri |
| Swirler | gövdeler `SW` (göbek + kanatlar), `SW_Shroud`, `Ferrule` | parametreler `SW_*` |
| Delik sırası | sketch `OLi`/`ILi` → pipe `OLi Hole` (cut) → circular_pattern `OLi Pattern` | OL = dış liner, IL = iç liner |
| Faz düzlemi | construction_plane `Plane_360/64` gibi | sıranın ilk deliğinin çevresel açısı |
| Sektör | `FT_Body` revolve açısı (symmetric: toplam = 2 × yarım açı) | enjektör sayısı = 360 / sektör |

Motor ekseni X'tir; delik x konumu **kubbe ön (soğuk) yüzünden** ölçülür. Delik rolleri (birincil, ikincil,
seyreltme, soğutma) parametre adında yazmaz; 1D analiz x ve çapa göre atar (`python -m combustor analyze`).

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
