---
name: aj-a-workbench-ag-hucre-prosedur
description: "Workbench ağ hücresi: Prosedür. polyMesher ağını MiHAD Workbench projesindeki Ağ (mesh) hücresi üzerinden kurar; cfg'yi hücre ayarına yazar, boyutları parametreleştirir, güncellemeyi başlatıp izler ve çıktı parametrelerini okur."
---

# Workbench ağ hücresi — Prosedür

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-workbench-ag-hucre-amac`, `aj-a-workbench-ag-hucre-araclar`, `aj-a-workbench-ag-hucre-hucre-ayarlari-ve`, `aj-a-workbench-ag-hucre-kontroller`, `aj-a-workbench-ag-hucre-sik-yapilan-hatala`.

1. `describe_project(detail="brief")` → sistemler, hücre durumları. Ağ sistemi yoksa:
   `add_system(template_id="mesh", share_from|transfer_from=...)` ya da `apply_operations` ile
   Geometri → Ağ → çözücü zincirini tek atomik çağrıda kur (önce `dry_run=true`).
   Bağlamadan önce `connection_options(cell=...)` ile geçerli bağ türünü gör.
2. `get_cell(cell="A:mesh")` → mevcut ayarlar, durum, girdiler. Girdisiz (unfulfilled) hücre güncellemede koşmaz;
   `validate_project` hangi anahtarın eksik olduğunu söyler.
3. Seviye cfg gövdesini hazırla ve önce dosya olarak `validate_cfg` ile doğrula (polymesher sunucusu).
4. `set_cell_settings` ile Ağ hücresinin `cfg_text` alanını yaz (varsayılan birleştirme kipi; `replace` yalnız
   bilerek). Aracın argüman adlarını araç şemasından doğrula.
   Canlı kipte değişiklik diske yazılmaz: sonunda `save_project`.
5. Seviye taraması için boyut anahtarlarını parametre yap (`parameters`), `design_points` ile coarse / medium /
   fine noktalarını tanımla. Parametre olmayan satırlar (`faceSize`, `boiBody`) seviyeye göre değişecekse her
   seviye için ayrı Ağ sistemi kopyası (`duplicate_system`) kullan.
6. `plan_update(...)` → hangi hücreler koşacak. Kullanıcı onayından sonra `update(...)` → `update_id`.
7. `get_update_status(update_id, wait_sec=40)` çağrısını `finished=true` olana dek yinele. Ağ hücresi ayrık işte
   koşar: MiHAD ya da MCP kapansa da iş sürer. Canlı izleme: `tail_cell_log(cell)` (araç logu) ya da
   `watch_cell(cell)` (polyMesher izleme kipinde açılır, girdilere dokunmaz).
8. Bitince: çıktı parametrelerini oku (`parameters`) ve ağı polymesher sunucusuyla denetle:
   `get_mesh_result(case_dir="<proje>_files/dp0/Mesh/mesh", log_path=".../polyMesher.log")`,
   `check_mesh_quality(case_path=".../foamCase")`, `run_check_mesh(...)`. Sonra `ag-kalite-kabul`.
9. Sorun varsa `tail_cell_log`, `get_journal`, `validate_project(deep=true)`; ağ ayarı sorunuysa
   `ag-hata-ayiklama-ve-iyilestirme` adımlarını `cfg_text` üzerinde uygula ve hücreyi yeniden güncelle.
10. `save_project`.
