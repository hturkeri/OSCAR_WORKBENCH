"""Örnek: persistCAD'de çizilmiş düz boru (akış hacmi) — persistCAD -> polyMesher -> MiHAD Corrected, parametrik.

Çalıştırma (Workbench klasöründen):
    .venv\\Scripts\\python.exe run_workbench.py -B -R ornekler\\boru\\olustur.py
  ya da Workbench içinde: Araçlar > Betik Çalıştır > ornekler\\boru\\olustur.py
Çıktı: ornekler\\boru\\boru_ornek.wbpj (+ boru_ornek_files\\)

Geometri: boru.pcad — Sketch1 (XY, Ø D çember) + Extrude1 (boy L). Adlandırılmış seçimler:
  inlet = Extrude1.start, outlet = Extrude1.end, yan = Extrude1.side.e1 (kalıcı yüz adları: D/L değişse de korunur)
Parametreler (persistCAD'den): P1 D [mm], P2 L [mm]; P3 giriş hızı [m/s]
Çıktılar: hücre sayısı, en kötü ortogonal kalite, yakınsama, giriş/çıkış basıncı, basınç düşümü, kütle debisi
Türetilmiş: Darcy sürtünme katsayısı f = dp / ((L/D) * 0.5 rho V^2)
Tasarım noktaları: DP0 D50 L500; DP1 D40; DP2 D60; DP3 L1000.
"""
from __future__ import annotations

import os
from dataclasses import asdict
from pathlib import Path

from workbench.core.settings import active_solver_dir
from workbench.engines.geometry_persistcad import import_document, owned_settings
from workbench.engines.oscar_common import load_foamstudio

HERE = Path(__file__).resolve().parent
PROJ = Path(os.environ.get("MTAGWB_BORU_PROJ") or HERE / "boru_ornek.wbpj")
SOLVER = Path(os.environ.get("MTAGWB_SOLVER_DIR") or active_solver_dir())
RHO, V0 = 1.225, 2.0

MESH_CFG = """scale 0.001
minSize 0.5
maxSize 4
growthRate 1.2
curvatureAngle 12
faceSizing auto
featureAngle 40
maxNonOrtho 70
maxSkewness 4
layers n 3 growth 1.2 transition 0.272 patches yan
faceTetPolish on
renumber on
tetAlgorithm hxt
tetThreads 1
threads 0
"""


def case_model() -> dict:
    fm = load_foamstudio({"solver_dir": str(SOLVER)}).model
    BoundaryCondition, CaseModel, ReportDefinition = fm.BoundaryCondition, fm.CaseModel, fm.ReportDefinition
    m = CaseModel(title="boru akışı")
    m.general.time = "steady"
    m.models.energy = False
    m.models.viscous.model = "k-omega"
    m.models.viscous.kw_variant = "sst"

    def bc(name, zone, mesh_type, **kw):
        b = BoundaryCondition(name=name, zone_type=zone, mesh_type=mesh_type)
        for k, v in kw.items():
            setattr(b, k, v)
        return b
    m.boundaries = [
        bc("inlet", "velocity-inlet", "patch", vel_spec="magnitude-normal", vel_mag=V0,
           turb_spec="intensity-hydraulic-diameter", turb_intensity=5, hydraulic_diameter=0.05),
        bc("outlet", "pressure-outlet", "patch", gauge_pressure=0.0,
           turb_spec="intensity-hydraulic-diameter", turb_intensity=5, hydraulic_diameter=0.05),
        bc("yan", "wall", "wall"),
        bc("walls", "wall", "wall"),
    ]
    m.reports = [
        ReportDefinition(name="p_inlet", kind="surface", operation="area-weighted-average", quantity="p",
                         surfaces=["inlet"]),
        ReportDefinition(name="p_outlet", kind="surface", operation="area-weighted-average", quantity="p",
                         surfaces=["outlet"]),
        ReportDefinition(name="mdot_inlet", kind="surface", operation="mass-flow-rate", quantity="p",
                         surfaces=["inlet"]),
    ]
    m.run.iterations = 800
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
    wb.rename_system(ff.id, "Boru akışı")
    mesh, setup, sol, res = [c.uid for c in wb.system_cells(ff.id)]
    pcad = import_document(wb.cell_dir(geo), HERE / "boru.pcad")      # belge projeye kopyalanır
    wb.set_cell_settings(geo, owned_settings(pcad))
    wb.set_cell_settings(mesh, {"cfg_text": MESH_CFG, "fluent": False})
    wb.set_cell_settings(setup, {"model": case_model()})
    wb.set_cell_settings(sol, {"iterations": 800, "nprocs": int(os.environ.get("MTAGWB_NPROCS", "2"))})

    p_d = wb.expose_parameter(geo, "D", "Boru çapı D", 50, "mm")
    p_l = wb.expose_parameter(geo, "L", "Boru boyu L", 500, "mm")
    p_v = wb.expose_parameter(setup, "boundaries.inlet.velocity", "Giriş hızı", V0, "m/s")
    wb.expose_parameter(mesh, "cells", "Hücre sayısı", 0, "", direction="output")
    wb.expose_parameter(mesh, "orthogonal_quality_min", "En kötü ortogonal kalite", 0, "", direction="output")
    wb.expose_parameter(sol, "converged", "Yakınsadı (1/0)", 0, "", direction="output")
    wb.expose_parameter(sol, "iterations_done", "Yapılan iterasyon", 0, "", direction="output")
    wb.expose_parameter(res, "p_inlet", "Giriş ort. basıncı", 0, "Pa", direction="output")
    wb.expose_parameter(res, "p_outlet", "Çıkış ort. basıncı", 0, "Pa", direction="output")
    p_dp = wb.expose_parameter(res, "pressure_drop", "Basınç düşümü", 0, "Pa", direction="output")
    wb.expose_parameter(res, "mdot_inlet", "Giriş kütle debisi", 0, "kg/s", direction="output")
    wb.add_derived_parameter("Darcy sürtünme katsayısı f",
                             f"{p_dp.id}/(({p_l.id}/{p_d.id})*0.5*{RHO}*{p_v.id}**2)", "")
    base = {p_d.id: 50, p_l.id: 500, p_v.id: V0}
    for name, ch in (("DP1", {p_d.id: 40}), ("DP2", {p_d.id: 60}), ("DP3", {p_l.id: 1000})):
        dp = wb.add_design_point({**base, **ch}, name=name)
        wb.set_dp_retain(dp.name, True)
    wb.set_dp_retain("DP0", True)
    wb.save(PROJ)
    print(wb.summary())
    print(f"Kaydedildi: {PROJ}")


build(wb)  # noqa: F821
