---
name: aj-a-isterler-ve-dogrul-yontem
description: "İsterler ve doğrulama: Yöntem. Workbench İsterler hücresinde ister kayıtlarını yönetme, uygunluk raporu alma ve projeyi güncelleme ya da kaydetme öncesinde validate_project ile doğrulama."
---

# İsterler ve doğrulama — Yöntem

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-isterler-ve-dogrul-amac`, `aj-a-isterler-ve-dogrul-isterler-hucresi`, `aj-a-isterler-ve-dogrul-araclar-workbench`, `aj-a-isterler-ve-dogrul-dogrulama-araclari`, `aj-a-isterler-ve-dogrul-kaydetme-oncesi-ko`.

1. İsterlerin kaynağı: ister JSON dosyası (bkz. isterler skill'i) ya da öğrenci. Sınır değerini kendin yazma.
2. `list_design_data(what="requirements", cell=...)` ile var olan kayıtları oku; yineleme yapma.
3. `requirements(op="add", cell="C1", fields={...})`; `kaynak` ve `gerekce` boş bırakılmaz.
4. `validate_project(deep=true)` → `attention` kalmadığını gör.
5. Güncellemeden sonra: `requirements(op="report", cell="C1", out_dir="<çalışma klasörü>")`; rapor yolunu ve
   sağlanan / ihlal sayısını bildir.
6. İhlal varsa: hangi ister, ölçülen değer, sınır, pay. Çözüm önerisi kök neden skill'inin işidir.
