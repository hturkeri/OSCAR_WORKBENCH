---
name: yanma-mevcut-geometri
description: Kullanıcının mevcut yanma odası MitCad modelini (ör. AeroJET-CC-R02.mitcad) isterlere göre analiz etme ve delik çaplarını ayarlayıp yeni revizyon .mitcad yazma. Yayınlanmış MitCad parametreleri (OL/IL delik sıraları, FT_*, SW_*) tasarım arayüzüdür. "Modeli değerlendir", "delikleri ayarla", "R03 üret" isteklerinde kullan.
---
# Mevcut geometri: analiz ve ayar

```
python -m combustor mitcad-info models/AeroJET-CC-R02.mitcad                 # parametreler, sektör, bastırılmış özellikler
python -m combustor analyze requirements/aerojet_cc_r02.json -o runs/aerojet_r02
python -m combustor tune    requirements/aerojet_cc_r02.json --out-mitcad models/AeroJET-CC-R03.mitcad
python -m combustor analyze requirements/aerojet_cc_r02.json --mitcad models/AeroJET-CC-R03.mitcad -o runs/aerojet_r03
```

## Model sözleşmesi (combustor/geometry/mitcad_io.py)
- `OL{i}_x/_d/_N`, `IL{i}_x/_d/_N`: delik sırası (x kubbe ön yüzünden, mm; N 360° adet). Yeni sıra eklemek için MitCad'de aynı adlarla parametre yayınla.
- Sketch `FT` liner profili, sketch `ANN` kasa/akış hacmi; `FT_Body` revolve açısı = sektör (enjektör sayısı = 360/açı).
- Swirler: `SW_r_tip`, `SW_r_hub`, `SW_Vane_angle`, `SW_Vane_N`.
- Bastırılmış desenler (ör. R02'de `IL4 Pattern`) uyarı olarak raporlanır; hesap parametre adediyle yapılır (`geometry_source.use_model_N=true` ile modeldeki adet).

## Analiz modeli (combustor/aero/network.py)
Tüm delikler ve swirler aynı ΔP_L'yi görür; Cd'ler Kaddah ile anülüs debisinden iteratif; roller x ve çapa göre (`row_roles` ile elle). Duvar sıcaklığı ayrı film yarığı olmadan (`cooling_type=none`), soğutma delikleri karışım aşaması olarak.

## tune
1) birincil sıra çaplarını φ_pz = `design_options.phi_primary` için, 2) soğutma dışı tüm sıraları ΔP_L/P3 = `design_point.dP_liner_over_P3_target` için ölçekler; 0.1 mm'ye yuvarlar; adet/konum değişmez. Yeni dosyayı MitCad'de aç, yeniden hesaplandığını ve CAD kurallarını (yanma-cad-kurallari) doğrula. Orijinal dosyanın üzerine asla yazma; revizyon numarası artır.
