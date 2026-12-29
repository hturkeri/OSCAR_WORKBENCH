---
name: aj-a-workbench-proje-se-ornek
description: "Workbench proje şeması: Örnek. MiHAD Workbench proje şemasını (sistemler, hücreler, bağlar, durumlar, canlı kip ve dosya kipi) MCP araçlarıyla okuyup doğru hedefe ve doğru hücre başvurusuna karar verme."
---

# Workbench proje şeması — Örnek

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-workbench-proje-se-amac`, `aj-a-workbench-proje-se-kavramlar`, `aj-a-workbench-proje-se-hucre-basvurusu`, `aj-a-workbench-proje-se-hucre-durumlari-st`, `aj-a-workbench-proje-se-kipler-ve-hedef`, `aj-a-workbench-proje-se-yontem`, `aj-a-workbench-proje-se-denetimler`.

```
server_info()                          -> sessions: [{pid: 40936, project_name: "proje", busy: false}]
describe_project(detail="brief")       -> systems: [{letter: "C", title: "Tur 18 ağ", template_id: "external_data", ...},
                                                    {letter: "D", title: "Tur 18 MiHAD", template_id: "mihad_corrected", ...}]
get_cell(cell="D:solution", include=["settings","outputs"])
```
Örnek özet: "Proje canlı kipte açık (pid 40936), meşgul değil. D:solution `update` durumunda; koşu için onay gerekir."
