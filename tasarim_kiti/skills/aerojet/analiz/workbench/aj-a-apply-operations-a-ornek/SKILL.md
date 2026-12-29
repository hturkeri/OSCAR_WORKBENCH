---
name: aj-a-apply-operations-a-ornek
description: "apply_operations ile atomik kurulum: Örnek. Çok adımlı Workbench şema kurulumunu apply_operations ile önce kuru çalıştırıp sonra tek atomik, tek geri al adımlı çağrıda uygulama."
---

# apply_operations ile atomik kurulum — Örnek

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-apply-operations-a-amac`, `aj-a-apply-operations-a-eylemler-tam-liste`, `aj-a-apply-operations-a-yontem`.

```json
apply_operations(dry_run=true, operations=[
  {"action": "add_system", "args": {"template_id": "mesh", "title": "Tur 18 ağ", "as": "m"}},
  {"action": "replace_cell_source", "args": {"cell": "$m:geometry", "template_id": "external_data",
     "settings": {"file": "C:/.../tur18/cc.step"}, "as": "ext"}},
  {"action": "add_system", "args": {"template_id": "mihad_corrected", "title": "Tur 18 MiHAD",
     "transfer_from": "$m:mesh", "as": "cfd"}},
  {"action": "set_cell_settings", "args": {"cell": "$cfd:solution",
     "settings": {"run_mode": "parallel", "nprocs": 6, "init_source": "none"}}}
])
```
Önizleme uygunsa ve öğrenci onaylarsa aynı liste `dry_run=false` ile gönderilir.
