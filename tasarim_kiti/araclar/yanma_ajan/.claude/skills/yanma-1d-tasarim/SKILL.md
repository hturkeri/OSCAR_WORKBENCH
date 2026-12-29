---
name: yanma-1d-tasarim
description: Annular yanma odasının isterlerden sıfırdan 1D aero-termal + mekanik ön tasarımını (sentez) çalıştırma, sonuçları yorumlama ve tasarım değişkenleriyle iterasyon. "Yeni yanma odası tasarla", "boyutlandır", "parametre taraması yap" isteklerinde kullan.
---
# 1D yanma odası sentezi

```
python -m combustor run requirements/<ad>.json -o runs/<ad>            # tam tasarım
python -m combustor run ... -s design_options.phi_primary=0.9            # tek değişken geçersiz kıl
python -m combustor sweep requirements/<ad>.json -p design_options.U_ref_max_m_s=12,15,18
```
Çıktılar `runs/<ad>/`: `rapor.md`, `tasarim.json`, `geometri.json/.csv`, `kesit.svg`, `mitcad_plan.json`, `polymesher_plan.json`, `oscar_plan.json`.

## Akış (combustor/pipeline.py)
FAR(T4) → hava dağılımı (φ_pz, φ_sz) → A_ref = max(aero PLF, theta tüm noktalarda, U_ref sınırı) → liner (k, H), bölge uzunlukları (PF) → delikler (Kaddah Cd, Holdeman aralığı, Norster nüfuzu), swirler → duvar sıcaklığı (film/efüzyon/TBC) ↔ soğutma havası iç döngüsü (bisection) → mekanik (+ otomatik liner kalınlığı) → geometri/zarf → emisyon/LBO tüm noktalarda → kontroller.

## Yorumlama
- `ozet.basarisiz` (hata) önce, `uyarilar` sonra. Her kontrolde `deger`, `limit`, `pay`, `not`.
- `A_ref_yoneten` hangi ölçütün boyutu belirlediğini söyler.
- Korelasyon sabitleri `combustor/data/correlations.json` (durum: dogrulanmali / kalibre_edilmeli); sonuçları bu bilgiyle birlikte raporla.

## İterasyon ipuçları
Bkz. `.claude/agents/aerotermal-tasarimci.md` ve `mekanik-tasarimci.md` (sorun → değişken tablosu). Her değişikliği `runs/<ad>/iterasyon_gunlugu.md`'ye yaz.
