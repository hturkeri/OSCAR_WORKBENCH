---
name: aj-a-hata-kodlari-ve-so-sik-belirtiler
description: "Hata kodları ve sorun giderme: Sık belirtiler. Workbench MCP araçlarının döndürdüğü hata kodlarını (busy, gui_modal, gui_timeout, locked, rule, not_found, conflict ve diğerleri) ve başarısız hücreleri tanılayıp güvenli biçimde giderme."
---

# Hata kodları ve sorun giderme — Sık belirtiler

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-hata-kodlari-ve-so-amac`, `aj-a-hata-kodlari-ve-so-hata-kodlari`, `aj-a-hata-kodlari-ve-so-tani-sirasi`, `aj-a-hata-kodlari-ve-so-hucre-durumuna-gor`, `aj-a-hata-kodlari-ve-so-sik-hatalar`.

- Güncelleme `lost`: işçi süreç ölmüş (uyku / kapanma). `cancel_update` kilidi bırakır; `worker.err` ve `log.txt`
  `.wb_mcp\jobs\<iş>\` altında.
- Çözüm "tamam" ama uyarı var: `reconstructPar` ya da başlangıç alanı aktarımı uyarısı; çözüm hücresinin `log`
  çıktısını oku.
- Yerel yeniden ağlama açık ama tam ağ üretiliyor: Mesajlar'da `neden:` satırı (eski `polyMesher.exe`, HPC kipi,
  değişiklik çok büyük).
- DOE / Optimizasyon Proje Güncelle ile koşmuyor: `include_dx=true` ya da hücrenin kendi düğmesi.
- Araçlar istemcide görünmüyor: `mcp_servers\workbench\kur_windows.bat` selftest çıktısı.
- Pencere `stale`: yanıt vermiyor; öğrenciye bildir, pencereyi zorla kapatma.

### Onay gerektiren
- `reset_cell`: son çaredir; ayarları, çıktıları ve dp0 klasörünü siler.
- `delete_system`, `cancel_update` (özellikle `force=true`), yeniden `update`.
- Program ayarları ve `overwrite=true` ile kaydetme.
- Öğrencinin dosyalarını silmek ya da taşımak hiçbir koşulda ajan işi değildir.

### Denetimler
- Aynı çağrıyı en çok bir kez yeniden dene; ikinci hatada dur ve raporla.
- Düzeltmeden sonra `validate_project(deep=true)` temiz mi?
- `gui_timeout` + `claimed: true` sonrasında işlem iki kez uygulanmamış mı (çift sistem)?
- Nedeni bulamadıysan bunu açıkça yaz; kanıt olarak log satırını ver.
