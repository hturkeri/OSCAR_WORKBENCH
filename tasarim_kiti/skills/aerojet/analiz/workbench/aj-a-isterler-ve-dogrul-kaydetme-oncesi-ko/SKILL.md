---
name: aj-a-isterler-ve-dogrul-kaydetme-oncesi-ko
description: "İsterler ve doğrulama: Kaydetme öncesi kontrol listesi. Workbench İsterler hücresinde ister kayıtlarını yönetme, uygunluk raporu alma ve projeyi güncelleme ya da kaydetme öncesinde validate_project ile doğrulama."
---

# İsterler ve doğrulama — Kaydetme öncesi kontrol listesi

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-isterler-ve-dogrul-amac`, `aj-a-isterler-ve-dogrul-isterler-hucresi`, `aj-a-isterler-ve-dogrul-araclar-workbench`, `aj-a-isterler-ve-dogrul-dogrulama-araclari`, `aj-a-isterler-ve-dogrul-yontem`.

1. `validate_project(deep=true)` hatasız.
2. `describe_project(detail="brief")`: beklenmeyen `failed` / `unfulfilled` yok ya da nedeni raporlandı.
3. Sistem başlıkları tur adını taşıyor.
4. Koşan iş yok (`server_info().running_jobs`).
5. ONAY al → `save_project()`. Farklı kaydet: `save_project(path="<yeni>.wbpj")`; var olan hedef için
   `overwrite=true` ayrıca onay ister. Arşiv: `archive_path="<ad>.wbpz"`; günlük: `journal_path="<ad>.py"`.

### Onay gerektiren
- `requirements(op="remove" | "replace_all")`.
- `save_project` (özellikle `path` + `overwrite=true`).
- Kimlik değiştirmek: sınır parametreleri yeniden kurulur, DP'ye özgü değerler kaybolur.

### Denetimler
- Her isterin `kaynak` alanı dolu mu?
- Birim, niceliğin katalog birimiyle aynı mı?
- Rapor DP0 ve tasarım noktası satırlarını içeriyor mu?
- "ölçülmedi" sayısını sağlandı sayma.

### Sık hatalar
- İhlali hücre hatası sanıp `reset_cell` önermek.
- İsterler hücresini Akış Analizi hücresine bağlamaya çalışmak (`[rule]`).
- Doğrulama uyarısını okumadan güncelleme başlatmak.
- Canlı kipte kaydetmeyi unutmak: değişiklik pencere kapanınca kaybolur.

### Örnek
```
requirements(op="add", cell="C1", fields={"tanim": "En büyük dış çap", "nicelik": "D_max", "tur": "max",
  "sinir": 50.0, "birim": "mm", "etkin": true, "kaynak": "Tasarım raporu rev B §3.2", "gerekce": "Kubbe açıklığı"})
validate_project(deep=true)
requirements(op="report", cell="C1", out_dir="calisma/rapor")
```
