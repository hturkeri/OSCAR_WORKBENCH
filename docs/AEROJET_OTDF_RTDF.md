# AeroJET yanma odası: OTDF / RTDF optimizasyon zinciri

Amaç: AeroJET-CC yanma odasının delik sıralarının (OL1…OL7, IL1…IL6) çapını ve eksenel konumunu imalat kurallarını
ihlal etmeden değiştirerek çıkış sıcaklık profilinde **OTDF ≤ 0.25** ve **0.12 ≤ RTDF ≤ 0.16** değerlerini
yakalamak. ΔP_L ve φ_PZ değişmez (±%1 / ±%5). Planın tamamı aerojet deposunda: `docs/06_otdf_rtdf_optimizasyon_plani.md`.

```
DX (vekil-bo) ──ön süzgeç──▶ aerojet opt-serve (DFM + aero + onarım; elenen nokta çözülmez)
   │ DP
   ▼
Geometri: MitCad + "gate" ──▶ aerojet apply --out <dp>/aerojet --step  (kapı, MitCAD kurulumu, fillet onarımı,
   │                                                                     topoloji, adlı yüzlü STEP)
   ▼  geometry.step: inlet / outlet / periodic_a / periodic_b (+ varsayılan duvar)
Ağ: polyMesher (yamalar STEP yüz adlarından)
   ▼
Çözüm: OSCAR (reaktif, FGM; paralelde reconstructPar -latestTime)
   ▼
Sonuçlar: "exit_profile" ──▶ OTDF, OTDF_p995, RTDF, r_peak, T4_exit, Tmax_exit, MARGIN
```

## 1. Geometri hücresi (MitCad)

```json
{"mitcad": "<aerojet>/geometry/baseline/AeroJET-CC-R02.mitcad",
 "gate": {"kind": "aerojet", "cmd": ["python", "-m", "aerojet"], "cwd": "<aerojet deposu>"}}
```

- Hücre parametreleri MitCAD parametre adlarıyla (`OL4_d`, `OL4_x`, ...) açılır.
- Kapı reddederse hücre "Kapı reddetti … LN-03 …" iletisiyle başarısız olur. Bu durumda geometri yazılmaz, ağ ve
  çözüm koşmaz.
- Kapının raporu: `<dp>/…/aerojet/report/report.md`.
- `gate` ayarı yoksa hücre eskisi gibi çalışır: `mitcad-cli run` + `set_parameter`, kapı yok.
- Kod: `workbench/engines/geometry_mitcad.py` (`_gated_update`). Test: `tests/test_geometry_gate.py`.

## 2. Ağ hücresi (polyMesher)

Yama adları STEP'ten gelir:
- `inlet`: difüzör çıkışı, x = −24, r = 68–74 mm;
- `outlet`: NGV girişi, x = 110, r = 31–50 mm;
- `periodic_a` / `periodic_b`: ±22.5°;
- geri kalanı varsayılan duvar yamasıdır.

Periyodik eşleşme (cyclic) ve ağ standardı F3'te (ağ bağımsızlığı) sabitlenecek.

## 3. Çözüm hücresi (OSCAR)

Kurulum (FGM, sınır koşulları) baseline ile bir kez yapılır. `writeFormat ascii` kalmalı: OTDF/RTDF okuyucusu binary
dosyayı açıkça reddeder.

## 4. Sonuçlar hücresi

```json
{"exit_profile": {"patch": "outlet", "inlet_patch": "inlet", "n_r": 20, "axis": [1, 0, 0],
                  "targets": {"OTDF_max": 0.25, "RTDF_min": 0.12, "RTDF_max": 0.16,
                              "OTDF_scale": 0.02, "RTDF_scale": 0.01}}}
```

Çıkış parametreleri:
- `OTDF` = (T_max − T4)/(T4 − T3); T4 kütle debisi ağırlıklı ortalama, T3 `inlet` yamasının ortalaması.
- `OTDF_p995`: aynı formül, T_max yerine %99.5 yüzdelik.
- `RTDF` = (max_r T̄(r) − T4)/(T4 − T3); 20 eşit yükseklikli halka, her halkada çevresel ve debi ağırlıklı ortalama.
- `r_peak`: radyal profil tepesinin göreli yüksekliği.
- `T4_exit`, `Tmax_exit`, `T3_cfd`.
- `MARGIN` = min((0.25 − OTDF)/0.02, (RTDF − 0.12)/0.01, (0.16 − RTDF)/0.01). Pozitifse hedeflerin hepsi
  sağlanıyor demektir.

Radyal profil `exit_profile.csv` dosyasına yazılır. Hesaplanamazsa (yama yok, sıcaklık artışı yok, binary format)
hücre başarısız olur ve optimizer o noktayı "geçersiz CFD" olarak kaydeder.

Kod: `workbench/engines/exit_profile.py`. Test: `tests/test_exit_profile.py` (sonucu analitik olarak bilinen
sentetik vaka).

## 5. Tasarım Keşfi (Doğrudan Optimizasyon) hücresi

```json
{"method": "vekil-bo", "objective": "MARGIN", "goal": "max",
 "variables": {"OL1_d": [1.1, 3.3], "OL1_x": [11.25, 27.7], "...": "26 değişken: python -m aerojet opt-vars"},
 "steps": {"OL1_d": 0.1, "OL1_x": 0.05, "...": "d için 0.1, x için 0.05"},
 "constraints": [{"pid": "OTDF", "op": "<=", "value": 0.25},
                 {"pid": "RTDF", "op": ">=", "value": 0.12}, {"pid": "RTDF", "op": "<=", "value": 0.16}],
 "initial": 54, "batch": 2, "seed": 1, "max_evals": null, "stall_rounds": 8, "stall_tol": 0.02,
 "prefilter": {"cmd": ["python", "-m", "aerojet", "opt-serve"], "cwd": "<aerojet deposu>"},
 "keep": "best", "insert_best": true}
```

Değişken aralıkları ve adımları elle yazılmaz, `python -m aerojet opt-vars --json` çıktısından alınır. Bu aralıklar
imalat kurallarından ve geometriden türetilir. Algoritma ve ön süzgeç protokolü: `docs/DX_VEKIL_BO.md`.

## Bilinen sınırlar

- `batch: 2` iki aday önerir, ama Updater bugün DP'leri sırayla çözer (bkz. `docs/DX_VEKIL_BO.md`). Paralel
  değerlendirme ayrı bir geliştirme kalemi.
- 25 sıranın birden değiştiği bir adayda MitCAD kurulumu 10 dakikayı aşabilir.
- Çalışma noktası (ṁ, P3, T3, T4) aerojet tarafında **varsayımdır**. CFD sınır koşulları da aynı noktaya göre
  kurulmalıdır.
