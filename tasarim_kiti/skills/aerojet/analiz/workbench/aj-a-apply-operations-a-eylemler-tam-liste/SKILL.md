---
name: aj-a-apply-operations-a-eylemler-tam-liste
description: "apply_operations ile atomik kurulum: Eylemler (tam liste: `workbench://actions` kaynağı). Çok adımlı Workbench şema kurulumunu apply_operations ile önce kuru çalıştırıp sonra tek atomik, tek geri al adımlı çağrıda uygulama."
---

# apply_operations ile atomik kurulum — Eylemler (tam liste: `workbench://actions` kaynağı)

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-apply-operations-a-amac`, `aj-a-apply-operations-a-yontem`, `aj-a-apply-operations-a-ornek`.

| Eylem | Argümanlar |
|---|---|
| `add_system` | `template_id`*, `title`, `pos`, `share_from`, `transfer_from`, `feed_to`, `as` |
| `connect` | `src`*, `dst`*, `kind` (`auto`/`transfer`/`share`/`dx`) |
| `disconnect` | `link` ya da `src` + `dst`, `kind` |
| `delete_system` | `system`* |
| `duplicate_system` | `system`*, `title`, `pos`, `as` |
| `modify_system` | `system`*, `title`, `pos` |
| `replace_cell_source` | `cell`*, `template_id`, `settings`, `as` |
| `auto_layout` | `systems` |
| `set_cell_settings` | `cell`*, `settings`*, `replace` |
| `set_local_update` | `on`*, `cells` |
| `expose_parameter` | `cell`*, `key`*, `name`, `value`, `unit`, `direction` |
| `set_parameter` | `parameter`*, `value`* |
| `add_derived_parameter` | `name`*, `expression`*, `unit` |
| `add_design_point` | `values`, `name`, `retain` |
| `set_design_point_value` | `name`*, `parameter`*, `value`* |
| `add_requirement` / `set_requirement` | `cell`*, `fields`* (`set` için ayrıca `id`*) |

(* zorunlu.) Toplu işlemde KULLANILAMAYANLAR: `reset_cell`, `save`, `archive`, `export_journal`,
`requirements_report`, `update`. Bunlar ayrı araçla ve onayla çağrılır.

Dikkat: toplu işlemde eylem adı `connect`'tir (`connect_cells` değil).

### Takma adlar
Sistem üreten adımda `args.as="m"` ver; sonraki adımlarda `"$m"` (sistem) ve `"$m:mesh"` (hücre) yaz. Harf
tahmin etmek gerekmez.
