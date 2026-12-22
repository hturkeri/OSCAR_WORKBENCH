"""Örnek: boru çatallanması — ana hattan gelen havanın %30'u dik yan hatla 2. kata gitsin.

Çalıştırma (Workbench klasöründen):
    .venv\\Scripts\\python.exe run_workbench.py -B -R ornekler\\catal\\olustur.py
  ya da Workbench içinde: Araçlar > Betik Çalıştır > ornekler\\catal\\olustur.py
Çıktı: ornekler\\catal\\catal.wbpj (+ catal_files\\)

Geometri (catal.pcad, persistCAD): ana hat Ø D × L (YZ düzleminde çember, +X uzatma), girişten Xb uzaklıkta dik yan hat
Ø d, yükseklik H (XY düzleminde çember, +Z uzatma, birleştir); çatalın akış aşağısında (Xo) ana hatta dengeleme
orifisi: iç çapı do, kalınlık to (halka kesme). Adlandırılmış seçimler: inlet (Ana.start), outlet_ana (Ana.end),
outlet_kat2 (Yan.end), duvar (Ana.side + Yan.side); orifis yüzleri varsayılan 'walls' duvarı.
Neden orifis: iki çıkış aynı basınçta iken hava ağırlıkla düz devam eder (d = 50 mm'de %4.9, d = 80 mm'de %8.6);
%30 için ana hat kısılmalı — tesisattaki dengeleme damperi/orifisi.
Akış: simpleFoam, k-ω SST, hava; giriş 5 m/s; iki çıkış 0 Pa (yerçekimi yok).
Çıktılar: kütle debileri (giriş, ana çıkış, 2. kat), giriş basıncı; türetilmiş: 2. kat oranı ve hedeften sapma.
Optimizasyon (B): orifis çapı do [25, 100] mm değişken; amaç |oran − 0.30| en küçük (Nelder–Mead).
"""
from __future__ import annotations

import os
from dataclasses import asdict
from pathlib import Path

from workbench.core.settings import active_solver_dir
from workbench.engines.geometry_persistcad import import_document, owned_settings
from workbench.engines.oscar_common import load_foamstudio

HERE = Path(__file__).resolve().parent
PROJ = Path(os.environ.get("MTAGWB_CATAL_PROJ") or HERE / "catal.wbpj")
SOLVER = Path(os.environ.get("MTAGWB_SOLVER_DIR") or active_solver_dir())
V0, HEDEF = 5.0, 0.30

MESH_CFG = """scale 0.001
minSize 1
maxSize 8
growthRate 1.2
curvatureAngle 12
faceSizing auto
featureAngle 40
maxNonOrtho 70
maxSkewness 4
layers n 3 growth 1.2 transition 0.272 patches duvar
faceTetPolish on
renumber on
tetAlgorithm hxt
tetThreads 1
threads 0
"""


def case_model() -> dict:
    fm = load_foamstudio({"solver_dir": str(SOLVER)}).model
    BoundaryCondition, CaseModel, ReportDefinition = fm.BoundaryCondition, fm.CaseModel, fm.ReportDefinition
    m = CaseModel(title="boru çatallanması")
    m.general.time = "steady"
    m.models.energy = False
    m.models.viscous.model = "k-omega"
    m.models.viscous.kw_variant = "sst"

    def bc(name, zone, mesh_type, **kw):
        b = BoundaryCondition(name=name, zone_type=zone, mesh_type=mesh_type)
        for k, v in kw.items():
            setattr(b, k, v)
        return b
    turb = dict(turb_spec="intensity-hydraulic-diameter", turb_intensity=5)
    m.boundaries = [
        bc("inlet", "velocity-inlet", "patch", vel_spec="magnitude-normal", vel_mag=V0, hydraulic_diameter=0.1, **turb),
        bc("outlet_ana", "pressure-outlet", "patch", gauge_pressure=0.0, hydraulic_diameter=0.1, **turb),
        bc("outlet_kat2", "pressure-outlet", "patch", gauge_pressure=0.0, hydraulic_diameter=0.05, **turb),
        bc("duvar", "wall", "wall"),
        bc("walls", "wall", "wall"),
    ]
    R = ReportDefinition
    m.reports = [
        R(name="mdot_inlet", kind="surface", operation="mass-flow-rate", quantity="p", surfaces=["inlet"]),
        R(name="mdot_ana", kind="surface", operation="mass-flow-rate", quantity="p", surfaces=["outlet_ana"]),
        R(name="mdot_kat2", kind="surface", operation="mass-flow-rate", quantity="p", surfaces=["outlet_kat2"]),
        R(name="p_inlet", kind="surface", operation="area-weighted-average", quantity="p", surfaces=["inlet"]),
    ]
    m.run.iterations = 1000
    m.residuals.check_convergence = True
    for k in m.residuals.criteria:
        if k != "energy":
            m.residuals.criteria[k] = 1e-4
    return asdict(m)


def build(wb):
    if wb.systems:
        raise SystemExit("Boş bir projede çalıştırın.")
    wb.save(PROJ)
    g = wb.add_system("geometry", pos=(60, 40))                  # persistCAD belgesi (A1)
    geo = g.cells[0]
    ff = wb.add_system("fluid_flow_corrected", pos=(360, 40), transfer_from=geo)     # Ağ → Kurulum → Çözüm → Sonuçlar
    wb.rename_system(ff.id, "Boru çatallanması")
    mesh, setup, sol, res = [c.uid for c in wb.system_cells(ff.id)]
    pcad = import_document(wb.cell_dir(geo), HERE / "catal.pcad")
    wb.set_cell_settings(geo, owned_settings(pcad))
    wb.set_cell_settings(mesh, {"cfg_text": MESH_CFG, "fluent": False})
    wb.set_cell_settings(setup, {"model": case_model(), "auto_reports": False})
    wb.set_cell_settings(sol, {"iterations": 1000, "nprocs": int(os.environ.get("MTAGWB_NPROCS", "4"))})

    p_do = wb.expose_parameter(geo, "do", "Orifis çapı do", 70, "mm")
    wb.expose_parameter(geo, "d", "Yan hat çapı d", 50, "mm")
    wb.expose_parameter(geo, "D", "Ana hat çapı D", 100, "mm")
    wb.expose_parameter(geo, "H", "Yan hat yüksekliği H", 800, "mm")
    p_v = wb.expose_parameter(setup, "boundaries.inlet.velocity", "Giriş hızı", V0, "m/s")
    wb.expose_parameter(mesh, "cells", "Hücre sayısı", 0, "", direction="output")
    wb.expose_parameter(sol, "converged", "Yakınsadı (1/0)", 0, "", direction="output")
    wb.expose_parameter(sol, "iterations_done", "Yapılan iterasyon", 0, "", direction="output")
    p_mi = wb.expose_parameter(res, "mdot_inlet", "Giriş debisi", 0, "kg/s", direction="output")
    wb.expose_parameter(res, "mdot_ana", "Ana hat çıkış debisi", 0, "kg/s", direction="output")
    p_mk = wb.expose_parameter(res, "mdot_kat2", "2. kat debisi", 0, "kg/s", direction="output")
    wb.expose_parameter(res, "p_inlet", "Giriş basıncı", 0, "Pa", direction="output")
    p_or = wb.add_derived_parameter("2. kat oranı", f"abs({p_mk.id})/max(abs({p_mi.id}), 1e-12)", "")
    p_err = wb.add_derived_parameter("Hedeften sapma |oran-0.30|", f"abs({p_or.id}-{HEDEF})", "")

    opt = wb.add_system("direct_opt", pos=(60, 420))
    wb.rename_system(opt.id, "Orifis çapı optimizasyonu (%30 hedefi)")
    ocell = wb.system_cells(opt.id)[0].uid
    wb.set_cell_settings(ocell, {"objective": p_err.id, "goal": "min", "variables": {p_do.id: [25, 100]},
                                 "constraints": [], "method": "nelder-mead", "max_evals": 14, "tol": 1e-3,
                                 "x0": {p_do.id: 60}, "insert_best": True})
    wb.set_dp_retain("DP0", True)
    wb.save(PROJ)
    print(wb.summary())
    print(f"Kaydedildi: {PROJ}")


build(wb)  # noqa: F821
