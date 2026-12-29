---
name: aj-a-hata-kodlari-ve-so-tani-sirasi
description: "Hata kodları ve sorun giderme: Tanı sırası. Workbench MCP araçlarının döndürdüğü hata kodlarını (busy, gui_modal, gui_timeout, locked, rule, not_found, conflict ve diğerleri) ve başarısız hücreleri tanılayıp güvenli biçimde giderme."
---

# Hata kodları ve sorun giderme — Tanı sırası

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-hata-kodlari-ve-so-amac`, `aj-a-hata-kodlari-ve-so-hata-kodlari`, `aj-a-hata-kodlari-ve-so-hucre-durumuna-gor`, `aj-a-hata-kodlari-ve-so-sik-belirtiler`, `aj-a-hata-kodlari-ve-so-sik-hatalar`.

1. Hata iletisini ve kodu olduğu gibi kaydet.
2. `server_info()` → pencereler (`busy`, `stale`, `dirty`), `running_jobs`, `warnings_tr`.
3. `describe_project(detail="brief")` → hangi hücre hangi durumda.
4. `validate_project(deep=true)` → eksik girdi / ayar ipucu.
5. `get_cell(cell, include=["settings","outputs","validation","upstream"])`.
6. `tail_cell_log(cell, lines=80, source="tool")`; boşsa `source="engine"`.
7. `get_journal(tail=50)` → son işlemler; canlı pencerede mihad-canli `ui_state()` (son hata, Mesajlar).
8. Nedeni tek cümleyle yaz, en küçük düzeltmeyi öner, onay gerekiyorsa al, düzelt, 3-4. adımları yinele.
