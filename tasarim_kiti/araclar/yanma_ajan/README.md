# Yanma odası tasarım sistemi (yanma_ajan)

Gaz türbini annular yanma odası için aero-termal + mekanik tasarım/analiz sistemi: Python 1D hesap paketi,
Claude ajanları ve skill'leri, MitCad / polyMesher / OSCAR (MiHAD Workbench) araç zinciri.

## Hızlı başlangıç
```
python -m unittest discover -s tests
python -m combustor mitcad-info models/AeroJET-CC-R02.mitcad
python -m combustor analyze requirements/aerojet_cc_r02.json -o runs/aerojet_r02
python -m combustor tune    requirements/aerojet_cc_r02.json --out-mitcad models/AeroJET-CC-R03_oneri.mitcad
python -m combustor run     requirements/ornek_annular_turbofan.json -o runs/ornek
```

## İki çalışma modu
1. **Mevcut geometri (AeroJET)** — MitCad modelinin yayınlanmış parametrelerinden geometri okunur; akış ağı ile
   hava dağılımı ve ΔP_L, duvar sıcaklığı, mekanik ve CAD/imalat kuralları, çalışma noktaları değerlendirilir;
   `tune` delik çaplarını hedeflere (φ_pz, ΔP_L/P3) göre ayarlayıp yeni `.mitcad` revizyonu yazar.
2. **Sıfırdan sentez** — isterler + zarftan A_ref, liner, delikler, soğutma, mekanik boyutlandırma ve araç planları.

## Klasörler
- `combustor/` Python paketi (yalnız standart kütüphane) — bkz. `docs/mimari.md`
- `combustor/data/` korelasyon sabitleri, malzemeler, CAD kuralları (düzenlenebilir JSON)
- `requirements/` ister dosyaları; `models/` MitCad modelleri; `runs/` çıktılar
- `.claude/agents/` ajanlar: yanma-sef-tasarimci, aerotermal-tasarimci, mekanik-tasarimci, cad-ag-muhendisi, cfd-analisti, tasarim-denetcisi
- `.claude/skills/` skill'ler: yanma-isterler, yanma-1d-tasarim, yanma-mevcut-geometri, liner-sogutma, yanma-mekanik-kontrol, yanma-cad-kurallari, yanma-cad-mitcad, yanma-ag-polymesher, yanma-cfd-oscar
- `docs/yontemler.md` denklemler ve kaynaklar

## Sınırlamalar (bilinçli)
1D korelasyon düzeyi ön tasarımdır. Malzeme verileri yaklaşık; efüzyon ve LBO modelleri kalibrasyon ister;
Lefebvre NOx/CO korelasyonları mikro turbojet ölçeğinde ekstrapolasyondur. CFD/FEA/test ile doğrulayın.
Not: klasördeki önceki Codex iskeleti (`kur_yanma_ajani.py`) bu sisteme dahil değildir.
