---
name: aj-a-canli-gui-izleme-onay-gerektiren
description: "Canlı GUI izleme: Onay gerektiren. Açık MiHAD Workbench penceresini izleme ve sürme; kullanıcının arayüzde yaptığı değişiklikleri olay olarak okuma, ekran görüntüsü alma, düğme, sağ tık menüsü ve iletişim kutularını kullanma."
---

# Canlı GUI izleme — Onay gerektiren

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-canli-gui-izleme-amac`, `aj-a-canli-gui-izleme-iki-yol`, `aj-a-canli-gui-izleme-yontem-kullaniciyi`, `aj-a-canli-gui-izleme-yontem-pencereyi-s`, `aj-a-canli-gui-izleme-sik-hatalar`.

- mihad-canli `update`, `reset_cell`, `delete_system`.
- Program ayarları: `app_options_set` (Seçenekler, birimler, HPC profili) hemen `settings.json`'a yazılır.
- `cell_action(cell, "Güncelle" | "Sıfırla")` ve onay kutularına "Evet" basmak.
- `project_save`, `gui_command(command="open_project" | "new_project", discard_changes=true)` (kaydedilmemiş
  değişiklik atılır).
- Parola hiçbir araçla yazılmaz; HPC parolasını öğrenci kendisi girer.
- MiHAD CFD penceresinde `initialize` (mevcut çözümü siler) ve `calculate`: bkz. CFD skill seti (`mihad-cfd-canli`).

### Denetimler
- İzlemeye başlamadan `seq` değerini al; `since_seq=0` bütün geçmişi döker.
- Her değişiklikten sonra `ui_state` ya da ekran görüntüsüyle doğrula.
- Başlıkta `*` (kirli) varsa kaydedilmemiş değişiklik vardır.
- Kullanıcının değişikliğini kendi değişikliğinle ezmeden önce sor.
