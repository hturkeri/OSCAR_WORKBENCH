---
name: aj-a-ag-kalite-kabul-rapor-bicimi
description: "Ağ kalite kabul: Rapor biçimi. Biten polyMesher ağını karar, non-ortogonallik, çarpıklık, ortogonal kalite, sınır tabakası kapsamı, periyodik uyum, checkMesh ve y+ ölçütlerine göre kabul / raporla / reddet olarak sınıflandırır ve kanıtıyla raporlar."
---

# Ağ kalite kabul — Rapor biçimi

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-ag-kalite-kabul-amac`, `aj-a-ag-kalite-kabul-kabul-tablosu`, `aj-a-ag-kalite-kabul-prosedur`, `aj-a-ag-kalite-kabul-kontroller`, `aj-a-ag-kalite-kabul-sik-yapilan-hatala`, `aj-a-ag-kalite-kabul-ornek-gercek-kosu`.

```
Ağ: <cfg>, seviye <...>, iş <job_id>, polyMesher <sürüm>
Karar: KABUL | RAPORLA | REDDET  (polyMesher: <result_line>)
Hücre: <n>   Süre: <s>
| Ölçüt | Ölçülen | Sınır | Sınıf | Yer |
...
Sınır dışı hücreler: <küme adı>: <sayı>, kutu <min>-<max>, bölge <...>
Açık konular / önerilen düzeltme: ...
```
