---
name: aj-a-uctan-uca-yanma-zi-zincir
description: "Uçtan uca yanma odası zinciri: Zincir. Yanma odası için MitCad STEP dışa aktarımından polyMesher ağına, MiHAD Corrected çözüm hücresine ve ölçüme kadar uzanan çok araçlı Workbench iş akışını onay kapılarıyla yürütme."
---

# Uçtan uca yanma odası zinciri — Zincir

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-uctan-uca-yanma-zi-amac`, `aj-a-uctan-uca-yanma-zi-adimlar-ve-kapilar`, `aj-a-uctan-uca-yanma-zi-sema-kurulumu-4-ad`, `aj-a-uctan-uca-yanma-zi-cozum-hucresi-ayar`, `aj-a-uctan-uca-yanma-zi-denetimler`, `aj-a-uctan-uca-yanma-zi-sik-hatalar`, `aj-a-uctan-uca-yanma-zi-ornek-ozet-akis`.

```
MitCad (.mitcad -> cc.step) -> polyMesher (foamCase) -> Workbench: Dış Veri -> MiHAD Corrected (Kurulum, Çözüm, Sonuçlar) -> ölçüm
```
Etkin tek CFD çözücüsü MiHAD Corrected'dır (`mihad_corrected`, `fluid_flow_corrected`). Emekli şablonları kullanma.

İki kurulum biçimi:
- **A. Ağ dışarıda üretilir** (atölye turu): polyMesher işi MCP ile koşar, ağ klasörü `external_data` ile şemaya
  alınır, `mihad_corrected` ona bağlanır.
- **B. Hepsi şemada**: `mesh` sistemi (Geometri + Ağ) STEP'i alır, ağı Workbench günceller, `mihad_corrected` ağ
  hücresinden veri alır. Tek sistemde isteniyorsa `fluid_flow_corrected`.
