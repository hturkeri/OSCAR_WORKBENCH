# Mimari

```
requirements/*.json ──► combustor.requirements (varsayılan + doğrulama)
                          │
        ┌─────────────────┴─────────────────┐
  SENTEZ (pipeline.py)                 ANALİZ (analyze.py)  ◄── models/*.mitcad (geometry/mitcad_io.py)
  aero/sizing  A_ref, liner, bölgeler        aero/network  delik/swirler etkin alanı → ΔP_L, hava dağılımı
  aero/holes   delik/swirler/yarık           tune()       delik çapı ölçekleme → yeni .mitcad
        └───────────────┬───────────────────┘
          thermo (NASA polinomları + kimyasal denge)
          aero/cooling     duvar sıcaklığı (film / efüzyon / yok, TBC)
          aero/performance emisyon, verim, θ, LBO (tüm çalışma noktaları)
          mech/structural  burkulma, sürünme, LCF, kasa, titreşim, kütle
          mech/cad_rules   CAD/imalat kuralları (data/cad_rules.json)
          geometry/annular sentez geometrisi, SVG/CSV
          tools/adapters   MitCad / polyMesher / OSCAR planları, CFD karşılaştırma
          report*.py       markdown rapor
```

## Veri dosyaları
- `combustor/data/correlations.json` — tüm ampirik sabitler, kaynak ve durum etiketiyle
- `combustor/data/materials.json` — malzeme tabloları (YAKLAŞIK)
- `combustor/data/cad_rules.json` — CAD/imalat eşikleri

## Genişletme noktaları
| İhtiyaç | Yer |
|---|---|
| Yeni soğutma modeli (çarpmalı-efüzyon, Z-ring) | `aero/cooling.py` → `cooling_type` dalı |
| Atomizasyon / SMD korelasyonu (pressure-swirl, airblast) | yeni `aero/spray.py`; `performance.evaluate_point` SMD girdisi |
| Daha iyi NOx/CO modelleri (CRN, Rizk-Mongia) | `aero/performance.py` |
| Can / tubo-annular | `aero/sizing.py` (`size_annular` benzeri), `requirements.validate` |
| Ağ modeli: anülüs statik basınç değişimi, difüzör/dump kayıpları | `aero/network.py` |
| Araçların doğrudan çağrılması (CLI/Python API varsa) | `tools/adapters.py` → `run_*` |
| Yeni CAD kuralı | `data/cad_rules.json` + `mech/cad_rules.py` |
| Malzeme | `data/materials.json` (E, α, k, σy, σu, 1000 h kopma tablosu) |

## Deterministik sağlama
`combustor/audit.py` (`python -m combustor audit runs/<ad>`): çıktıdaki kütle/yakıt-hava/aero/mekanik büyüklükleri kapalı form denklemlerle bağımsız yeniden hesaplar, `denetim_sayisal.md/json` yazar. Ajanlar sayı üretmez; tüm sayılar bu paket veya MCP araçlarından gelir.
