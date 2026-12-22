"""Örnek: Tasarım Araçları ▸ İsterler + Swirler Designer + Akış Analizi (MiHAD) zinciri.

Çalıştırma (Workbench klasöründen):
    .venv\\Scripts\\python.exe run_workbench.py -B -R ornekler\\swirler_designer\\olustur.py
    (Linux/deneme: python run_workbench.py -B -R ornekler/swirler_designer/olustur.py --fake)
  ya da Workbench içinde: Araçlar > Betik Çalıştır > ornekler\\swirler_designer\\olustur.py
Çıktı: ornekler\\swirler_designer\\swirler_designer.wbpj (+ swirler_designer_files\\)

Kurulan şema (docs/ISTERLER.md):
    C  İsterler              C1 İsterler  (kimlik, sınır, kaynak, gerekçe; Swirler'ın ister kataloğundan dolar)
       ┆ ister akışı (kesik turuncu): sınırlar Swirler build'ine --set req_*= ile gider
    A  Swirler Designer      A1 Swirler Tasarımı  (ön ayar 0; başlıca tasarım değişkenleri yayınlanır)
       │ veri aktarımı (CFD akış alanı STEP'i, yüz adları = yama adları)
    B  Akış Analizi (MiHAD)  B1 Geometri → B2 Ağ → B3 Kurulum → B4 Çözüm → B5 Sonuçlar
    D  Doğrudan Optimizasyon D1 (sekonder açı; İsterleri kısıt olarak ekle = açık; çalıştırılmaz)
Parametre Kümesi: Swirler tasarım girdileri ve çıktıları (ölçülen değerler, ister payları); ister sınırları C1'in
(role=requirement, DOE/optimizasyon değişken listelerinde gizli); C1 çıktıları "İsterler sağlanan / ihlal".
Tasarım noktaları: DP1 sekonder kanat açısı 65°, DP2 DP'ye özgü ister: en büyük dış çap ≤ 35 mm (ihlal → uyarı).

MTAGWB_ORNEK_GUNCELLE=1 ortam değişkeniyle C1, A1 (ve geometri B1) güncellenir, Uygunluk Raporu yazılır
(cadquery-ocp gerekir; ağ/çözüm için polyMesher ve MiHAD Corrected kurulu olmalı — burada yalnız C1, A1 ve B1).
"""
from __future__ import annotations

import os
from pathlib import Path

HERE = Path(os.path.abspath(__file__)).parent
PROJ = Path(os.environ.get("MTAGWB_SWIRLER_PROJ") or HERE / "swirler_designer.wbpj")

sw = wb.add_system("swirler_designer", pos=(340, 40))                   # noqa: F821 (betik ad alanı)
akis = wb.transfer_to_new(sw.cells[0], "fluid_flow_corrected", pos=(630, 40))     # noqa: F821
wb.rename_system(akis.id, "Swirler soğuk akış")                        # noqa: F821
# Araç kutusundan İsterler'i Swirler Tasarımı'nın üstüne bırakmakla aynı: aracın mevcut ister değerleriyle dolar
ist = wb.transfer_from_new(sw.cells[0], "requirements", pos=(40, 40))   # noqa: F821
C1 = ist.cells[0]


def req(nicelik):
    return next(r for r in wb.requirements(C1) if r["nicelik"] == nicelik)     # noqa: F821


# izlenebilirlik: kaynak ve gerekçe (nicelik anahtarları: gerçek araçta D_max, m_t ...; sahte araçta od_actual ...)
od_q = "D_max" if any(r["nicelik"] == "D_max" for r in wb.requirements(C1)) else "od_actual"   # noqa: F821
wb.set_requirement(C1, req(od_q)["id"], kaynak="Yanma odası tasarım raporu rev B §3.2",     # noqa: F821
                   gerekce="Liner kubbe açıklığı")
for r in wb.requirements(C1):                                           # noqa: F821
    if r["nicelik"] in ("m_t", "mdot_actual"):
        wb.set_requirement(C1, r["id"], kaynak="Motor çevrim analizi (tasarım noktası)",   # noqa: F821
                           gerekce="Kademe hava payı")

print("İsterler (C1):")
for r in wb.requirements(C1):                                           # noqa: F821
    lim = f"[{r['alt']:g}, {r['ust']:g}]" if r["tur"] == "aralik" else f"{'≤' if r['tur'] == 'max' else '≥'} {r['sinir']:g}"
    print(f"  {r['id']} {r['tanim']:<32} {r['nicelik']:<10} {lim} {r['birim']}")


def par(owner, key):
    return next(p for p in wb.parameters.values() if p.owner == owner and p.key == key)   # noqa: F821


keys = {p.key for p in wb.parameters.values() if p.owner == sw.cells[0]}  # noqa: F821
if "sec_angle" in keys:
    wb.add_design_point({par(sw.cells[0], "sec_angle").id: 65.0})       # noqa: F821
wb.add_design_point({par(C1, req(od_q)["id"] + ":sinir").id: 35.0})     # noqa: F821  DP'ye özgü ister

opt = wb.add_system("direct_opt", pos=(630, 420))                       # noqa: F821
if "sec_angle" in keys:
    obj = "m_t" if "m_t" in keys else "mdot_actual"
    wb.set_cell_settings(opt.cells[0], {                                # noqa: F821
        "objective": par(sw.cells[0], obj).id, "goal": "max",
        "variables": {par(sw.cells[0], "sec_angle").id: [50.0, 70.0]}, "method": "scan", "scan_levels": 5,
        "max_evals": 5, "requirements_as_constraints": True})

if os.environ.get("MTAGWB_ORNEK_GUNCELLE") == "1":
    wb.set_cell_settings(sw.cells[0], {"no_cad": False})                # noqa: F821
    ok = update_cell(akis.cells[0])                                     # noqa: F821  (C1, A1 ve B1)
    print("İsterler + Swirler + geometri güncellemesi:", "tamam" if ok else "başarısız")
    print(" ", wb.cells[sw.cells[0]].message)                           # noqa: F821
    print(" ", C1, wb.cells[C1].message)                                # noqa: F821
    print("  isimli yüzler:", [n["name"] for n in wb.cells[akis.cells[0]].outputs.get("named_selections", [])])  # noqa: F821

save(str(PROJ))                                                         # noqa: F821
if os.environ.get("MTAGWB_ORNEK_GUNCELLE") == "1":
    print("Uygunluk raporu:", *wb.requirements_report(C1))              # noqa: F821
print("Kaydedildi:", PROJ)
print(wb.summary())                                                     # noqa: F821
