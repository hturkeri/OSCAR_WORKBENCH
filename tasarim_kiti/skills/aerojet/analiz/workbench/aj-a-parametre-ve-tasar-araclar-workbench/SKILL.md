---
name: aj-a-parametre-ve-tasar-araclar-workbench
description: "Parametreler ve tasarım noktaları: Araçlar (workbench). Hücre parametrelerini Parametre Kümesi'ne açma, türetilmiş parametre ve tasarım noktaları tanımlama ve delik çapı taraması gibi parametre çalışmalarını Workbench'te koşturma."
---

# Parametreler ve tasarım noktaları — Araçlar (workbench)

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-parametre-ve-tasar-amac`, `aj-a-parametre-ve-tasar-kavramlar`, `aj-a-parametre-ve-tasar-yontem-delik-capi`, `aj-a-parametre-ve-tasar-doe-ve-dogrudan-op`, `aj-a-parametre-ve-tasar-denetimler`, `aj-a-parametre-ve-tasar-sik-hatalar`, `aj-a-parametre-ve-tasar-ornek`.

- `list_design_data(what, cell=None)`: `what` = `parameters` | `design_points` | `requirements` |
  `available_parameters` (son ikisi `cell` ister).
- `parameters(op, ...)`:
  | `op` | Argümanlar |
  |---|---|
  | `expose` | `cell`, `key`, `name`, `value`, `unit`, `direction` |
  | `unexpose` | `parameter` |
  | `set` | `parameter`, `value` |
  | `add_derived` | `name`, `expression`, `unit` |
  | `set_expression` | `parameter`, `expression` |
  | `rename` | `parameter`, `name` |
- `design_points(op, ...)`:
  | `op` | Argümanlar |
  |---|---|
  | `add` | `values` (`{"P1": 7.0}`), `name`, `retain` |
  | `remove` / `duplicate` / `set_current` | `name` |
  | `set_value` | `name`, `parameter`, `value` |
  | `set_retain` | `name`, `retain` |
- Her `op` yalnız kendi argümanlarını kabul eder; fazlası `[invalid]` döner.
- İfadeler: P-kimlikleri, sayılar, `+ - * / ** ( )`, `sqrt`, `sin`, `cos`, `exp`, `log`, `pi` (ör. `P1/P2`).

mihad-canli karşılıkları: `list_parameters`, `expose_parameter`, `set_parameter`, `add_design_point`,
`set_design_point_value`, `update(scope="design_points")`, `job_wait`.
