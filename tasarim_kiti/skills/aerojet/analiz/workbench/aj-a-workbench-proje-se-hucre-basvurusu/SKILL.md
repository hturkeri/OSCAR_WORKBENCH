---
name: aj-a-workbench-proje-se-hucre-basvurusu
description: "Workbench proje şeması: Hücre başvurusu. MiHAD Workbench proje şemasını (sistemler, hücreler, bağlar, durumlar, canlı kip ve dosya kipi) MCP araçlarıyla okuyup doğru hedefe ve doğru hücre başvurusuna karar verme."
---

# Workbench proje şeması — Hücre başvurusu

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-workbench-proje-se-amac`, `aj-a-workbench-proje-se-kavramlar`, `aj-a-workbench-proje-se-hucre-durumlari-st`, `aj-a-workbench-proje-se-kipler-ve-hedef`, `aj-a-workbench-proje-se-yontem`, `aj-a-workbench-proje-se-denetimler`, `aj-a-workbench-proje-se-ornek`.

| Yazım | Anlam |
|---|---|
| `A2` / `a2` | A sisteminin 2. hücresi (uid) |
| `A:mesh` | A sistemindeki ağ hücresi |
| `A#2` | A'nın 2. hücresi |
| `1a2b3c4d:2` | cid (harf kaysa da değişmez) |
| `$takma:mesh` | yalnız `apply_operations` içinde |

Paylaşılan hücre sahibinin kimliğini taşır: `B:geometry`, A ile paylaşılıyorsa `A1`'e çözülür.
