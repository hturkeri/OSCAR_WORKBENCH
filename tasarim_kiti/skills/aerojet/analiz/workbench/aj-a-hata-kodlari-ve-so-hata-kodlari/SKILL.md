---
name: aj-a-hata-kodlari-ve-so-hata-kodlari
description: "Hata kodları ve sorun giderme: Hata kodları. Workbench MCP araçlarının döndürdüğü hata kodlarını (busy, gui_modal, gui_timeout, locked, rule, not_found, conflict ve diğerleri) ve başarısız hücreleri tanılayıp güvenli biçimde giderme."
---

# Hata kodları ve sorun giderme — Hata kodları

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-hata-kodlari-ve-so-amac`, `aj-a-hata-kodlari-ve-so-tani-sirasi`, `aj-a-hata-kodlari-ve-so-hucre-durumuna-gor`, `aj-a-hata-kodlari-ve-so-sik-belirtiler`, `aj-a-hata-kodlari-ve-so-sik-hatalar`.

| Kod | Anlam | Yapılacak |
|---|---|---|
| `busy` | MiHAD güncelleme yapıyor ya da açılışta eşitleme sürüyor | Bekle (`get_update_status(wait_sec=40)` / `job_wait`), sonra bir kez yeniden dene |
| `gui_modal` | Pencerede açık iletişim kutusu var | Öğrenciden kapatmasını iste; kutu ajanınsa mihad-canli `ui_dialog` |
| `gui_timeout` | Pencere süresinde yanıt vermedi | `claimed: false` → uygulanmadı, yeniden dene. `claimed: true` → uygulanmış olabilir: ÖNCE `describe_project` ile doğrula, körlemesine yineleme |
| `locked` | Proje başka işlemde (dosya kipinde güncelleme sürüyor ya da başka istemci yazıyor) | `get_update_status()`; iş bitene dek bekle |
| `rule` | Bağlantı / model kuralı; ileti gerekçeyi söyler | Gerekçeyi oku, `connection_options(cell, include_blocked=true)`; kuralı zorlama |
| `not_found` | Hücre, sistem, iş, belge ya da log yok | `describe_project` ile başvuruyu yenile (harf kaymış olabilir) |
| `conflict` | Hedef zaten var ya da proje açık pencerede | Canlı kipte çalış (`session` / aynı `project`); üzerine yazma için ayrıca onay |
| `ambiguous` | Birden çok MiHAD penceresi | `list_sessions()` → `session=<pid>` ver |
| `invalid` | Eksik / fazla / hatalı argüman, hedef yok | İletiyi oku; `project` ver ya da `open_workbench` |
| `no_session` | Pencere kapalı (canlı araç ya da `live:` kimliği) | `open_workbench`; ayrık iş sürüyorsa sonuç açılışta alınır |
| `path_denied` | Yol izinli köklerin dışında | `server_info().roots` içindeki bir klasörü kullan |
| `path_readonly` | Korumalı klasöre yazma | Çalışma klasörüne (`work_dir`) kaydet |
| `unsupported`, `io_error`, `internal`, `expired` | Desteklenmeyen işlem, dosya hatası, iç hata, süresi dolmuş iş | İletiyi aynen aktar, `.wb_mcp\server.log` yolunu ver, tahmin yürütme |
