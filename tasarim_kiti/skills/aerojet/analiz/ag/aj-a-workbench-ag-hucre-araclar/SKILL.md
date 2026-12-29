---
name: aj-a-workbench-ag-hucre-araclar
description: "Workbench ağ hücresi: Araçlar. polyMesher ağını MiHAD Workbench projesindeki Ağ (mesh) hücresi üzerinden kurar; cfg'yi hücre ayarına yazar, boyutları parametreleştirir, güncellemeyi başlatıp izler ve çıktı parametrelerini okur."
---

# Workbench ağ hücresi — Araçlar

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-workbench-ag-hucre-amac`, `aj-a-workbench-ag-hucre-hucre-ayarlari-ve`, `aj-a-workbench-ag-hucre-prosedur`, `aj-a-workbench-ag-hucre-kontroller`, `aj-a-workbench-ag-hucre-sik-yapilan-hatala`.

| Sunucu | Araçlar | Ne için |
|---|---|---|
| `workbench` | `describe_project`, `list_templates`, `add_system`, `connect_cells`, `connection_options`, `get_cell`, `set_cell_settings`, `parameters`, `design_points`, `plan_update`, `update`, `get_update_status`, `cancel_update`, `tail_cell_log`, `watch_cell`, `validate_project`, `save_project`, `apply_operations` | şema, ayar, güncelleme |
| `mihad-canli` | `ui_state`, `project_get`, `settings_catalog`, `settings_set`, `update`, `job_wait`, `ui_screenshot` | açık pencerede canlı çalışma |
| `polymesher` | `validate_cfg`, `get_mesh_result(case_dir=..., log_path=...)`, `check_mesh_quality`, `run_check_mesh`, `check_yplus` | hücrenin ürettiği ağı denetleme |
| `polymesher-canli` | `ui_state`, `project_get`, `settings_set`, `generate`, `job_wait`, `ui_screenshot` | Ağ hücresinden açılan polyMesher penceresi |

Ağ sisteminin şablon kimliği `mesh`'tir. Hücre başvurusu: `A:mesh` (A sistemindeki ağ hücresi), `A2`, ya da `cid`.
