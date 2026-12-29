---
name: aj-a-guncelleme-ve-is-i-araclar-workbench
description: "Güncelleme ve iş izleme: Araçlar (workbench). Workbench güncellemesini plan_update ile önizleyip onayla başlatma, get_update_status döngüsüyle bekleme, hücre işini log ve izleme penceresiyle takip etme ve gerektiğinde durdurma."
---

# Güncelleme ve iş izleme — Araçlar (workbench)

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-guncelleme-ve-is-i-amac`, `aj-a-guncelleme-ve-is-i-yontem`, `aj-a-guncelleme-ve-is-i-onay-gerektiren`, `aj-a-guncelleme-ve-is-i-denetimler`, `aj-a-guncelleme-ve-is-i-sik-hatalar`.

| Araç | Argümanlar |
|---|---|
| `plan_update` | `scope` (`project`/`system`/`cell`/`design_points`), `target`, `design_points`, `include_dx` |
| `update` | aynı argümanlar + `wait_sec` |
| `get_update_status` | `update_id`, `wait_sec` (en çok 50), `log_lines` (en çok 200) |
| `cancel_update` | `update_id`, `force=false` |
| `tail_cell_log` | `cell`, `lines=80`, `source` (`tool` = polyMesher / çözücü logu, `engine` = olay günlüğü) |
| `watch_cell` | `cell` (polyMesher / FoamStudio izleme kipinde açılır, girdilere dokunmaz) |

- `scope="system"` ve `scope="cell"` için `target` zorunludur. Hücre güncellemesi önce üst hücreleri koşturur.
- `scope="project"` DOE / Optimizasyon hücrelerini koşturmaz (`include_dx=true` gerekir) ve tasarım noktalarını
  hesaplamaz (`scope="design_points"`).
- `update_id`: dosya kipinde `20261205-101500-ab12` biçiminde; canlı kipte `live:<pid>:<no>`.
- Ağ ve Çözüm hücreleri ayrık işte koşar: MiHAD ya da MCP kapansa da sürer; yeniden açılınca sonuç hücreye alınır.

mihad-canli karşılıkları: `update` → `job_wait(wait_sec=40)` → `job_cancel(force=false)`, `cell_log`.
Sarmalayıcılar: `guncelle(hucre)`, `guncelleme_durumu(update_id)`, `guncelleme_durdur(update_id)`,
`tur_durum(tur)`, `tur_bekle(tur, iterasyon, dakika)`.
