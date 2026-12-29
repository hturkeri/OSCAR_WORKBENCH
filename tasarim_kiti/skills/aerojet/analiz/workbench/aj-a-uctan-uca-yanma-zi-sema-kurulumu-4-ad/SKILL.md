---
name: aj-a-uctan-uca-yanma-zi-sema-kurulumu-4-ad
description: "Uçtan uca yanma odası zinciri: Şema kurulumu (4. adım). Yanma odası için MitCad STEP dışa aktarımından polyMesher ağına, MiHAD Corrected çözüm hücresine ve ölçüme kadar uzanan çok araçlı Workbench iş akışını onay kapılarıyla yürütme."
---

# Uçtan uca yanma odası zinciri — Şema kurulumu (4. adım)

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-uctan-uca-yanma-zi-amac`, `aj-a-uctan-uca-yanma-zi-zincir`, `aj-a-uctan-uca-yanma-zi-adimlar-ve-kapilar`, `aj-a-uctan-uca-yanma-zi-cozum-hucresi-ayar`, `aj-a-uctan-uca-yanma-zi-denetimler`, `aj-a-uctan-uca-yanma-zi-sik-hatalar`, `aj-a-uctan-uca-yanma-zi-ornek-ozet-akis`.

Biçim A:
```json
[{"action": "add_system", "args": {"template_id": "external_data", "title": "Tur N ağ", "as": "ag"}},
 {"action": "set_cell_settings", "args": {"cell": "$ag#1", "settings": {"foam_case": "<turN/ag/foamCase>"}}},
 {"action": "add_system", "args": {"template_id": "mihad_corrected", "title": "Tur N MiHAD",
   "transfer_from": "$ag#1", "as": "cfd"}}]
```
Biçim B:
```json
[{"action": "add_system", "args": {"template_id": "mesh", "title": "Tur N ağ", "as": "m"}},
 {"action": "replace_cell_source", "args": {"cell": "$m:geometry", "template_id": "external_data",
   "settings": {"file": "<turN/cc.step>"}}},
 {"action": "add_system", "args": {"template_id": "mihad_corrected", "title": "Tur N MiHAD",
   "transfer_from": "$m:mesh", "as": "cfd"}}]
```
Sarmalayıcıyla: `sistem_ekle("external_data", "Tur N ağ")` → `hucre_ayarla("<hücre>", {"foam_case": "..."})` →
`sistem_ekle("mihad_corrected", "Tur N MiHAD", aktar_from="<ağ hücresi>")`. Başlık `Tur N` ile başlar.
