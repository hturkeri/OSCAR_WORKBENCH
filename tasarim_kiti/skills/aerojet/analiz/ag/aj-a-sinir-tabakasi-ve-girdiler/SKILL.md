---
name: aj-a-sinir-tabakasi-ve-girdiler
description: "Sınır tabakası ve y+: Girdiler. Hedef y+ ve duvar modeline göre ilk hücre yüksekliğini check_yplus ile belirler, polyMesher layers satırını (katman sayısı, büyüme, firstHeight/transition, yamalar) ve periyodik eşlemeyi yazar, çözümden sonra y+'ı denetler."
---

# Sınır tabakası ve y+ — Girdiler

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-sinir-tabakasi-ve-amac`, `aj-a-sinir-tabakasi-ve-strateji-tablosu`, `aj-a-sinir-tabakasi-ve-layers-satiri`, `aj-a-sinir-tabakasi-ve-prosedur`, `aj-a-sinir-tabakasi-ve-kabul-olcutleri`, `aj-a-sinir-tabakasi-ve-sik-yapilan-hatala`, `aj-a-sinir-tabakasi-ve-ornek-gercek-olcum`.

- Duvar modeli ve hedef y+ (aşağıdaki strateji tablosu).
- Bölge başına tipik hız ve boy (1D tasarım çıktısından: delik jet hızı ve çapı, swirler geçit hızı ve hidrolik
  çapı, liner içi hız ve kanal yüksekliği) ile gaz durumu (sıcaklık K, basınç Pa).
- Duvar yamaları listesi; periyodik çift.

### Tanımlar (polyMesher `yplus_ewt` belgesi)
- y+ duvar hücresinin merkezine aittir, merkez h1/2'dedir: h1 = 2·y+·ν / u_τ.
- Tahmin pürüzsüz duvar ve gelişmiş akış varsayar; jet çarpması ve swirler'da gerçek u_τ daha büyük olabilir.
  Tahminle başla, çözümle düzelt.
