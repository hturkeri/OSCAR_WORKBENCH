---
name: aj-a-ag-kalite-kabul-ornek-gercek-kosu
description: "Ağ kalite kabul: Örnek (gerçek koşu: AeroJET S120, medium, cfg'de `maxNonOrtho 75`). Biten polyMesher ağını karar, non-ortogonallik, çarpıklık, ortogonal kalite, sınır tabakası kapsamı, periyodik uyum, checkMesh ve y+ ölçütlerine göre kabul / raporla / reddet olarak sınıflandırır ve kanıtıyla raporl"
---

# Ağ kalite kabul — Örnek (gerçek koşu: AeroJET S120, medium, cfg'de `maxNonOrtho 75`)

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-ag-kalite-kabul-amac`, `aj-a-ag-kalite-kabul-kabul-tablosu`, `aj-a-ag-kalite-kabul-prosedur`, `aj-a-ag-kalite-kabul-rapor-bicimi`, `aj-a-ag-kalite-kabul-kontroller`, `aj-a-ag-kalite-kabul-sik-yapilan-hatala`.

polyMesher sonucu: `RESULT: mesh valid, some cells exceed the quality limits (checkMesh errors)`;
75° üstü yüz 0, çarpıklık 4 üstü 0; dört duvar yamasında bütün duvar yüzleri 3 katmanı taşıyor; ortogonal kalite
0.10 altı 957 hücre.

| Ölçüt | Ölçülen | Sınıf |
|---|---|---|
| Karar | valid_limits_exceeded (checkMesh hataları) | Raporla |
| Non-ortho | 75° üstü yok; cfg notu: ilk geçişte 2 hücre 72° | Raporla (70-80 bandı) |
| Skewness | 4 üstü yok | Kabul |
| BL kapsamı | %100 (4 yama) | Kabul |
| OQ < 0.1 | 957 hücre (~870 bin hücrede) | Raporla, yerini ver |

Genel karar: RAPORLA. Sonraki adım: `run_check_mesh` ile hangi checkMesh denetiminin başarısız olduğunu ve
kümelerin yerini bul, kullanıcıya sor.
