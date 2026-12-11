# MiHAD Workbench — opencode talimatı

Bu depo MiHAD Workbench'tir (ANSYS Workbench benzeri proje şeması): CAD (MitCad / persistCAD) → ağ (polyMesher)
→ çözüm (OSCAR, OpenFOAM tabanlı; FoamStudio arayüzü). opencode bu bileşenlerle üç MCP sunucusu üzerinden
konuşur (`opencode.json` → `mcp.servers`). Kabuk ya da Python ile bu araçların işini taklit etme; önce MCP aracını kullan.

## MCP sunucuları

| sunucu | araç öneki | ne için | not |
|---|---|---|---|
| workbench | `workbench_*` | proje şeması: sistem ekle/bağla, hücre ayarı, parametre, tasarım noktası, isterler, `update` (geometri → ağ → OSCAR zincirini koşturur), `cancel_update`, kaydet | Kabuk komutu çalıştırmaz. Canlı kip: proje açık MiHAD penceresindeyse değişiklik pencerede görünür, Ctrl+Z ile geri alınır |
| polymesher | `polymesher_*` | ağ: geometri inceleme, yama önerisi, cfg üretme/doğrulama, arka planda ağ işi, kalite ölçümü, karşılaştırma | Örnekler (`bilesenler\polymesher\ornek`) salt okunur: önce `prepare_case`; yazma alanı `calisma_mcp\` |
| mitcad | `mitcad_*` | CAD: belge aç/kaydet, model komutları, sorgu, dışa aktarma (STEP), ekran görüntüsü | Varsayılan `connect` kipi: açık MitCad penceresine bağlanır, kullanıcı değişiklikleri canlı izler. Pencere kapalıysa önce MitCad'i açın (Workbench Geometri hücresine çift tık ya da `bilesenler\mitcad\mitcad_g1_ac.bat`) |

OSCAR'ın ayrı MCP sunucusu yoktur: çözüm `workbench_add_system(template_id="oscar", transfer_from=<ağ hücresi>)`
ile kurulur, `workbench_update` ile koşar, `workbench_get_update_status(wait_sec=40)` ile izlenir,
`workbench_tail_cell_log(source="tool")` ile çözücü logu okunur, `workbench_watch_cell` FoamStudio'da izleme açar.

## Uzun işler (ağ ve çözüm)

- Ağ: `polymesher_start_mesh_job` → `polymesher_wait_job` (finished=true olana dek, her çağrı ≤ 50 s) →
  `polymesher_get_mesh_result`. Hacim ağında otomatik ayar iyileştirmesi varsayılan açıktır (tek koşu: `auto_tune=false`).
- Aynı anda tek ağ işi (`max_jobs 1`). İşler arayüzden bağımsız koşar; arayüzü kapatmak işi durdurmaz.
- Workbench güncellemesi: `workbench_update` → `workbench_get_update_status(update_id, wait_sec=40)` döngüsü.
- Sonucu beklerken başka iş başlatma; `cancel_*` yalnız kullanıcı isterse.

## Kurallar

1. Önce oku: `workbench_server_info`, `polymesher_server_info`, `workbench_read_doc("KULLANIM")`,
   `polymesher_list_docs` / `polymesher_read_doc`. cfg anahtarı için `polymesher_cfg_key_reference`.
2. Toplu şema değişikliği `workbench_apply_operations` ile ve önce `dry_run=true`.
3. Tekrarlanabilir ağ karşılaştırmasında cfg'de `tetThreads 1` (çok iş parçacıklı HXT koşudan koşuya farklı ağ verir).
4. Ağ kalitesi sınırları cfg'deki `maxNonOrtho` (70) ve `maxSkewness` (4); sonuç "MESH INVALID" ise önce
   `polymesher_tail_job_log(filter="errors")`, sonra kötü yüzlerin yerini `polymesher_check_mesh_quality` ile bul.
5. Kullanıcının dosyalarını silme; örnekleri ve `bilesenler\` kaynaklarını değiştirme (geliştirme görevi açıkça
   istenmedikçe).
6. Yanıt dili Türkçe; sayıları birimiyle ver.

## Ayrıntı

- Workbench MCP: `mcp_servers\workbench\README.md`; polyMesher MCP: `mcp_servers\polymesher\README.md`;
  MitCad MCP: `bilesenler\mitcad\OKUBENI.md`, `bilesenler\mitcad\kaynak\core\mcp\guide\mitcad-modeling\SKILL.md`.
- Sunucu kaydı yenilemek: `mcp_servers\workbench\kur_windows.bat opencode`, `mcp_servers\polymesher\kur_windows.bat opencode`
  (ikisi de `opencode.json`'daki diğer girdileri korur; MitCad girdisi elle eklenmiştir).
- polyMesher'i sıfırdan geliştirme kiti ayrı bir opencode projesidir: `polymesher_opencode\` (kendi AGENTS.md'si var).
