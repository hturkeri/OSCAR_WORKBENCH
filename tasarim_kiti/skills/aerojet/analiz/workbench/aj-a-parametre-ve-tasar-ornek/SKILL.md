---
name: aj-a-parametre-ve-tasar-ornek
description: "Parametreler ve tasarım noktaları: Örnek. Hücre parametrelerini Parametre Kümesi'ne açma, türetilmiş parametre ve tasarım noktaları tanımlama ve delik çapı taraması gibi parametre çalışmalarını Workbench'te koşturma."
---

# Parametreler ve tasarım noktaları — Örnek

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-parametre-ve-tasar-amac`, `aj-a-parametre-ve-tasar-kavramlar`, `aj-a-parametre-ve-tasar-araclar-workbench`, `aj-a-parametre-ve-tasar-yontem-delik-capi`, `aj-a-parametre-ve-tasar-doe-ve-dogrudan-op`, `aj-a-parametre-ve-tasar-denetimler`, `aj-a-parametre-ve-tasar-sik-hatalar`.

```
list_design_data(what="available_parameters", cell="A:geometry")
parameters(op="expose", cell="A:geometry", key="OL4_d", name="OL4_d", direction="input")   -> P1
design_points(op="add", name="DP1", values={"P1": 6.5}, retain=true)
design_points(op="add", name="DP2", values={"P1": 7.5}, retain=true)
plan_update(scope="design_points")
(öğrenci: evet)
update(scope="design_points")  -> update_id
get_update_status(update_id=..., wait_sec=40)   (finished=true olana dek)
list_design_data(what="design_points")
```
Örnekteki 6.5 ve 7.5 değerleri biçimi göstermek içindir; gerçek değerler öğrenciden ya da 1D taramadan gelir.
