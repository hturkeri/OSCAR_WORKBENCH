---
name: aj-a-ag-kalite-kabul-kontroller
description: "Ağ kalite kabul: Kontroller. Biten polyMesher ağını karar, non-ortogonallik, çarpıklık, ortogonal kalite, sınır tabakası kapsamı, periyodik uyum, checkMesh ve y+ ölçütlerine göre kabul / raporla / reddet olarak sınıflandırır ve kanıtıyla raporlar."
---

# Ağ kalite kabul — Kontroller

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-ag-kalite-kabul-amac`, `aj-a-ag-kalite-kabul-kabul-tablosu`, `aj-a-ag-kalite-kabul-prosedur`, `aj-a-ag-kalite-kabul-rapor-bicimi`, `aj-a-ag-kalite-kabul-sik-yapilan-hatala`, `aj-a-ag-kalite-kabul-ornek-gercek-kosu`.

- Ölçülen değerlerin kaynağı yazıldı mı (hangi araç çıktısı)?
- cfg'deki `maxNonOrtho` / `maxSkewness` sınırı kabul tablosundakiyle aynı mı? polyMesher "all quality limits
  met" derken cfg'deki sınırı kullanır; cfg'de 75 yazıyorsa 70-75 arası hücreler ihlal sayılmaz ama bu tabloda
  "raporla"dır.
- `verdict` `valid` olsa da `warnings_tr` boş mu?
- Rapordaki hücre sayısı ile `run_check_mesh` hücre sayısı aynı mı (doğru klasöre bakıldı mı)?

### Onay gerektiren adımlar
- "Raporla" sınıfındaki ağı çözücüye vermek.
- cfg'de `maxNonOrtho` sınırını 70'in üstüne çıkarmak ya da `checkMeshLimits off` yazmak (denetimi gevşetir).
- `check_mesh_quality(source="compute")` ve `run_check_mesh` büyük ağlarda dakikalar sürebilir; iş olarak koşar,
  onay gerekmez ama aynı anda tek iş kuralına dikkat.
