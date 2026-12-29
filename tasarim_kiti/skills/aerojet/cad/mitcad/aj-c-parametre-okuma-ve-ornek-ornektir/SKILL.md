---
name: aj-c-parametre-okuma-ve-ornek-ornektir
description: "Parametre okuma ve adlandırma: Örnek (örnektir). MitCad yanma odası modelinin yayınlanmış parametrelerini (OL*/IL*, FT_*, SW_*, Dome_*, Diff_*, NGV_*) doğru birimle okur, adlandırma sözleşmesini uygular ve yeni parametre yayınlarken adı/birimi/açıklamayı kurala bağlar."
---

# Parametre okuma ve adlandırma — Örnek (örnektir)

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-parametre-okuma-ve-amac`, `aj-c-parametre-okuma-ve-ad-sozlesmesi`, `aj-c-parametre-okuma-ve-adimlar`, `aj-c-parametre-okuma-ve-birimler`, `aj-c-parametre-okuma-ve-denetimler`, `aj-c-parametre-okuma-ve-sik-yapilan-hatala`.

Okuma:
```json
{"query": {"query": "parameters"}}
```
Sonuçtan alınan satırlar (R02): `OL4_d` → `"5.8 mm"`, `OL4_N` → `"16"`, `SW_Vane_angle` → `"38 deg"`,
`FT_l` → `"90 mm"`.

Dikkat: parametre eklemek delik geometrisini oluşturmaz. Yeni sıranın sketch'i, `pipe` kesimi ve
`circular_pattern` deseni de bu parametrelere bağlanarak kurulmalıdır (mevcut bir sıranın yapısını örnek al);
yalnız parametre eklenirse 1D analiz var olmayan bir sırayı hesaba katar.

Yeni sıra için üçlü (onaydan sonra, alanlar `model_reference` ile doğrulanmış olarak):
```json
{"command": [
  {"cmd": "add_parameter", "name": "OL8_x", "expression": "82 mm", "comment": "OL8 hole row: axial position from the dome front (cold) face", "published": true},
  {"cmd": "add_parameter", "name": "OL8_d", "expression": "1.6 mm", "comment": "OL8 hole row: hole diameter", "published": true},
  {"cmd": "add_parameter", "name": "OL8_N", "expression": "64", "comment": "OL8 hole row: number of holes in 360 deg", "published": true}
]}
```
