---
name: aj-a-isterler-ve-dogrul-araclar-workbench
description: "İsterler ve doğrulama: Araçlar (workbench). Workbench İsterler hücresinde ister kayıtlarını yönetme, uygunluk raporu alma ve projeyi güncelleme ya da kaydetme öncesinde validate_project ile doğrulama."
---

# İsterler ve doğrulama — Araçlar (workbench)

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-isterler-ve-dogrul-amac`, `aj-a-isterler-ve-dogrul-isterler-hucresi`, `aj-a-isterler-ve-dogrul-dogrulama-araclari`, `aj-a-isterler-ve-dogrul-yontem`, `aj-a-isterler-ve-dogrul-kaydetme-oncesi-ko`.

`requirements(op, cell, id=None, fields=None, records=None, out_dir=None)`
| `op` | Argümanlar | Not |
|---|---|---|
| `add` | `cell`, `fields` | kimlik verilmezse sıradaki `IST-nnn` |
| `set` | `cell`, `id`, `fields` | ekle / değiştir |
| `remove` | `cell`, `id` | ONAY |
| `replace_all` | `cell`, `records` | bütün listeyi değiştirir, ONAY |
| `report` | `cell`, `out_dir` | `uygunluk.html` + `uygunluk.csv`; proje değişmez |

Okuma: `list_design_data(what="requirements", cell="C1")`.
mihad-canli karşılıkları: `add_requirement(cell, fields)`, `requirements_report(cell, out_dir)`, `validate(deep)`.
