---
name: aj-a-isterler-ve-dogrul-amac
description: "İsterler ve doğrulama: Amaç. Workbench İsterler hücresinde ister kayıtlarını yönetme, uygunluk raporu alma ve projeyi güncelleme ya da kaydetme öncesinde validate_project ile doğrulama."
---

# İsterler ve doğrulama — Amaç

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-isterler-ve-dogrul-isterler-hucresi`, `aj-a-isterler-ve-dogrul-araclar-workbench`, `aj-a-isterler-ve-dogrul-dogrulama-araclari`, `aj-a-isterler-ve-dogrul-yontem`, `aj-a-isterler-ve-dogrul-kaydetme-oncesi-ko`.

Tasarım isterlerini kimlik, sınır, kaynak ve gerekçeyle izlenebilir tutmak; şemanın koşmaya hazır olduğunu
güncellemeden önce kanıtlamak.

### Ne zaman
- İster eklenecek, değiştirilecek ya da uygunluk raporu istenecekse.
- Her `update` ve `save_project` öncesinde (doğrulama).
- Hücre `attention` ya da `unfulfilled` durumundayken.
