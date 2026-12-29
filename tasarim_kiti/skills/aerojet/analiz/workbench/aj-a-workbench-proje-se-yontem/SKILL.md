---
name: aj-a-workbench-proje-se-yontem
description: "Workbench proje şeması: Yöntem. MiHAD Workbench proje şemasını (sistemler, hücreler, bağlar, durumlar, canlı kip ve dosya kipi) MCP araçlarıyla okuyup doğru hedefe ve doğru hücre başvurusuna karar verme."
---

# Workbench proje şeması — Yöntem

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-workbench-proje-se-amac`, `aj-a-workbench-proje-se-kavramlar`, `aj-a-workbench-proje-se-hucre-basvurusu`, `aj-a-workbench-proje-se-hucre-durumlari-st`, `aj-a-workbench-proje-se-kipler-ve-hedef`, `aj-a-workbench-proje-se-denetimler`, `aj-a-workbench-proje-se-ornek`.

1. `server_info()` → `sessions` (açık pencereler, `dirty`, `busy`), `running_jobs`, `limits`, `engines`.
2. Pencere yoksa: `list_projects()` ile `.wbpj` bul; canlı çalışılacaksa `open_workbench(project="...")`.
3. `describe_project(detail="brief")` → sistem harfleri, başlık, `template_id`, hücre `uid` ve `state`.
   Bağlar ve ayar özeti gerekiyorsa `detail="normal"`; `full` yalnız gerektiğinde (uzun çıktı).
4. Tek hücre: `get_cell(cell="B2", include=["settings","outputs","links","validation"])`.
   `include` seçenekleri: `settings`, `outputs`, `parameters`, `links`, `upstream`, `available_parameters`,
   `validation`.
5. Sarmalayıcı: `proje_ozeti(son=8)` son sistemleri ve hücre durumlarını kısa verir.

### Onay gerektiren
Bu skill yalnız okur. `open_workbench` pencere açar: öğrenciye söyle.
