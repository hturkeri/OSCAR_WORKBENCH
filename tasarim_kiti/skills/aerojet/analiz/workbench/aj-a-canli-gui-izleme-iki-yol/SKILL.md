---
name: aj-a-canli-gui-izleme-iki-yol
description: "Canlı GUI izleme: İki yol. Açık MiHAD Workbench penceresini izleme ve sürme; kullanıcının arayüzde yaptığı değişiklikleri olay olarak okuma, ekran görüntüsü alma, düğme, sağ tık menüsü ve iletişim kutularını kullanma."
---

# Canlı GUI izleme — İki yol

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-canli-gui-izleme-amac`, `aj-a-canli-gui-izleme-yontem-kullaniciyi`, `aj-a-canli-gui-izleme-yontem-pencereyi-s`, `aj-a-canli-gui-izleme-onay-gerektiren`, `aj-a-canli-gui-izleme-sik-hatalar`.

| | workbench sunucusu | mihad-canli sunucusu |
|---|---|---|
| Durum | `gui_sessions`, `gui_snapshot(pid, include_settings, message_lines)` | `ui_state(lines)` , `project_get(detail, settings)` |
| Olaylar | `gui_watch(pid, since_seq, wait_sec, types, max_events)` | `ui_watch(since_seq, wait_sec, types, max_events)` |
| Görüntü | `gui_command(command="screenshot", target="window" ya da "schematic", path)` | `ui_screenshot(target, format, max_size)` |
| Geri al | `gui_command(command="undo" ya da "redo")` | `undo()`, `redo()` |
| Düğme / menü | yok | `controls_list(scope, ref)`, `control_click(target, scope, ref, wait_ms)` |
| Sağ tık | yok | `cell_action(cell, action, wait_ms)` (action yoksa menüyü listeler) |
| İletişim kutusu | yok | `ui_dialog(action="state", "set" ya da "press", fields, button)` |
| Ayarlar | `set_cell_settings` | `settings_catalog(cell)`, `settings_set(cell, values, unset, replace)`, `run_location_set(cell, run_mode, nprocs)` |
| Kaydet | `save_project` | `project_save(path)` |

Yalnız izlemek için workbench `gui_*` yeter (dosyadan okur). Pencereyi sürmek için mihad-canli gerekir; pencere
kapalıyken araçları "MiHAD açık değil" der.

### Olay türleri
`proje`, `kaydedildi`, `sekme`, `secim`, `iletisim`, `sema`, `hucre_durumu`, `ayar` (yol `A2.maxSize`, eski → yeni),
`parametre`, `tasarim_noktasi`, `is_basladi`, `is_bitti`, `mesaj`, `hata`, `mcp`, `oturum_basladi`, `oturum_kapandi`.
