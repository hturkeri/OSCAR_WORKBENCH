---
name: aj-a-ag-kalite-kabul-amac
description: "Ağ kalite kabul: Amaç. Biten polyMesher ağını karar, non-ortogonallik, çarpıklık, ortogonal kalite, sınır tabakası kapsamı, periyodik uyum, checkMesh ve y+ ölçütlerine göre kabul / raporla / reddet olarak sınıflandırır ve kanıtıyla raporlar."
---

# Ağ kalite kabul — Amaç

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-ag-kalite-kabul-kabul-tablosu`, `aj-a-ag-kalite-kabul-prosedur`, `aj-a-ag-kalite-kabul-rapor-bicimi`, `aj-a-ag-kalite-kabul-kontroller`, `aj-a-ag-kalite-kabul-sik-yapilan-hatala`, `aj-a-ag-kalite-kabul-ornek-gercek-kosu`.

Ağın çözücüye verilip verilmeyeceğine ölçülmüş sayılarla karar vermek ve kararı izlenebilir biçimde yazmak.
Ajan eşikleri kendisi gevşetmez; sınır dışı durumda ölçülen değeri ve sınırı kullanıcıya gösterir.

### Girdiler
- Ağ işi `job_id` (ya da sunucunun başlatmadığı koşu için `case_dir` + `log_path`).
- OpenFOAM vaka klasörü (cfg'deki `output openfoam <klasör>`).
- Seviye (coarse/medium/fine) ve BL stratejisi (hedef y+).
