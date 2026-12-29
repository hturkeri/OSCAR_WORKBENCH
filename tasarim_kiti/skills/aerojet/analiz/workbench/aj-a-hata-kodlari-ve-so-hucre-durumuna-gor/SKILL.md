---
name: aj-a-hata-kodlari-ve-so-hucre-durumuna-gor
description: "Hata kodları ve sorun giderme: Hücre durumuna göre. Workbench MCP araçlarının döndürdüğü hata kodlarını (busy, gui_modal, gui_timeout, locked, rule, not_found, conflict ve diğerleri) ve başarısız hücreleri tanılayıp güvenli biçimde giderme."
---

# Hata kodları ve sorun giderme — Hücre durumuna göre

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-hata-kodlari-ve-so-amac`, `aj-a-hata-kodlari-ve-so-hata-kodlari`, `aj-a-hata-kodlari-ve-so-tani-sirasi`, `aj-a-hata-kodlari-ve-so-sik-belirtiler`, `aj-a-hata-kodlari-ve-so-sik-hatalar`.

| Durum | Olası neden | Çözüm |
|---|---|---|
| `unfulfilled` | Kök hücrede dosya yok ya da kaynak bağlı değil | `set_cell_settings` ile dosya (`file` / `step` / `foam_case`) ya da `connect_cells` |
| `attention` | Motor eksik ayar bildirdi; geçersiz ister kaydı | Doğrulama iletisindeki anahtarı tamamla |
| `failed` (Ağ) | Geometri / cfg / kalite | polyMesher logu; ağ skill seti |
| `failed` (Çözüm) | Kurulum, ıraksama, disk, MPI | Çözücü logunun son satırları; CFD skill seti |
| `interrupted` | Durduruldu ya da uygulama kapandı | Onayla yeniden güncelle |
| "motor / araç bulunamadı" | Seçenekler'deki dizinler | Öğrenci Araçlar > Seçenekler'i düzeltir (program ayarı: ONAY) |
