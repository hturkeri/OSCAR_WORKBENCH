---
name: yanma-ag-polymesher
description: Yanma odası akış sektörü için polyMesher (MCP sunucusu polymesher) ile BL+poli ağ üretimi ve kalite denetimi. STEP'ten cfg oluşturma, iş başlatma/izleme, kalite metrikleri.
---
# polyMesher ile ağ

Önce `polymesher__server_info` (çalışma klasörü yazılabilir mi), gerekirse `read_doc` (kalite_metrikleri, bl_once_mimari).

1. `inspect_geometry` → STEP yüz adları/numaraları. `suggest_patches` ile kıyasla.
2. `create_cfg`: `polymesher_plan.json → create_cfg` argümanları (sentez) ya da: minSize ≈ en küçük delik çapı/8, maxSize ≈ H/18, `layer_patches` = liner/kubbe duvarları, periyodik yamalar `cyclic`.
3. `validate_cfg` → `start_mesh_job mode=surface` (hızlı ön kontrol) → `start_mesh_job mode=volume` (auto_tune varsayılan açık).
4. `wait_job` döngüsü (her çağrı ≤50 s); bitince `get_mesh_result`, `check_mesh_quality`. Kötü metriklerde `tune_mesh` / `cfg_key_reference` ile anahtar bul.
5. Delik bölgelerinde `faceSize <yama> <boyut>` ya da `boi` ile incelt; hücre sayısı, en kötü non-ortho/skewness ve BL kapsamını `runs/<ad>/cad_ag_notlari.md`'ye yaz.
