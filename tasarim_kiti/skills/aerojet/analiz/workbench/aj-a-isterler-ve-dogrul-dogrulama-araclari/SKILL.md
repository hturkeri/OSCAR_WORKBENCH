---
name: aj-a-isterler-ve-dogrul-dogrulama-araclari
description: "İsterler ve doğrulama: Doğrulama araçları. Workbench İsterler hücresinde ister kayıtlarını yönetme, uygunluk raporu alma ve projeyi güncelleme ya da kaydetme öncesinde validate_project ile doğrulama."
---

# İsterler ve doğrulama — Doğrulama araçları

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-isterler-ve-dogrul-amac`, `aj-a-isterler-ve-dogrul-isterler-hucresi`, `aj-a-isterler-ve-dogrul-araclar-workbench`, `aj-a-isterler-ve-dogrul-yontem`, `aj-a-isterler-ve-dogrul-kaydetme-oncesi-ko`.

- `validate_project(deep=false)`: şema denetimi (bağlar, girdisiz hücreler, eksik kök anahtarı ipucu).
- `validate_project(deep=true)`: motor doğrulaması da (eksik ayar, bulunamayan dosya / araç).
- `get_cell(cell, include=["validation","upstream"])`: tek hücrenin doğrulama iletisi ve üst zinciri.
- `get_journal(tail=50)`: son işlemler.
- Çözücü vakası denetimi (sarmalayıcı): `vaka("kontrol", tur)` 0 dönmeli.
