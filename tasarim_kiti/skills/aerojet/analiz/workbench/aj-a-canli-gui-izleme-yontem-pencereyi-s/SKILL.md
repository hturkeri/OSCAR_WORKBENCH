---
name: aj-a-canli-gui-izleme-yontem-pencereyi-s
description: "Canlı GUI izleme: Yöntem (pencereyi sürme). Açık MiHAD Workbench penceresini izleme ve sürme; kullanıcının arayüzde yaptığı değişiklikleri olay olarak okuma, ekran görüntüsü alma, düğme, sağ tık menüsü ve iletişim kutularını kullanma."
---

# Canlı GUI izleme — Yöntem (pencereyi sürme)

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-canli-gui-izleme-amac`, `aj-a-canli-gui-izleme-iki-yol`, `aj-a-canli-gui-izleme-yontem-kullaniciyi`, `aj-a-canli-gui-izleme-onay-gerektiren`, `aj-a-canli-gui-izleme-sik-hatalar`.

1. `ui_state()` → `busy`, açık iletişim kutusu, son hata. Meşgulse ya da kutu açıksa şema değiştirme.
2. `project_get(detail="brief")` → şema.
3. `settings_catalog(cell="D:solution")` → hücrenin bütün ayar yolları, türleri, değerleri, açılabilir
   parametreleri, çalıştırma konumu, sağ tık menüsü.
4. Ayar: `settings_set(cell="D:solution", values={"init_source": "none"})` (iç içe anahtar nokta ile:
   `"boundaries.inlet.velocity"`). Çalıştırma konumu: `run_location_set(cell, run_mode="parallel", nprocs=6)`.
5. `ui_screenshot(target="schematic")` ile sonucu göster.
6. Yanlışsa `undo()`.
7. Kaydetme ayrı adım: `project_save()` (ONAY).

### İletişim kutusu açıksa
- `ui_dialog(action="state")` → başlık, metin, alanlar, düğmeler.
- Kutuyu kullanıcı açtıysa kapatmasını iste; yanıtlama kararını öğrenciye bırak.
- Ajanın açtığı kutu: `ui_dialog(action="press", button="Cancel")` ya da alanları doldurup `button="Ok"`.
- Windows'un yerel dosya seçme kutusu sürülemez: dosya yolu için `settings_set(values={"file": ...})` ya da
  `replace_cell_source` kullan.
