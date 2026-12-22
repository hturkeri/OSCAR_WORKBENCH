"""Örnek: swirler.scdoc soğuk akış — parametrik çalışma projesini kurar.

Çalıştırma (proje klasöründen):
    .venv\\Scripts\\python.exe run_workbench.py -B -R ornekler\\swirler\\olustur.py
Çıktı: ornekler\\swirler\\swirler_ornek.wbpj  (+ swirler_ornek_files\\)

Şema
  A  Dış Veri          : swirler.scdoc (SpaceClaim; polyMesher'in scdoc_cad okuyucusu ile STEP'e çevrilir,
                          adlandırılmış seçimler inlet / outlet / plenum_wall / chamber_wall / swirler_wall)
  B  Akış Analizi      : B1 Geometri <- A1 (veri aktarımı) -> B2 Ağ (polyMesher) -> B3 Kurulum (MiHAD, simpleFoam,
                          k-omega SST) -> B4 Çözüm -> B5 Sonuçlar
Parametreler
  girdi : P1 azami hücre boyutu [mm], P2 sınır tabakası katman sayısı, P3 giriş hızı [m/s], P4 iterasyon üst sınırı
  çıktı : P5 hücre sayısı, P6 en kötü ortogonal kalite, P7 yakınsadı, P8 yapılan iterasyon,
          P9 giriş ort. basıncı [Pa], P10 çıkış ort. basıncı [Pa], P11 basınç düşümü [Pa], P12 giriş kütle debisi [kg/s]
  türetilmiş: P13 basınç kayıp katsayısı K = dp / (0.5 rho V^2)
Tasarım noktaları: DP0 taban; DP1-DP2 hız taraması; DP3 ağ inceltme; DP4 katman sayısı.
"""
from __future__ import annotations

import os
import shutil
from dataclasses import asdict
from pathlib import Path

from workbench.core.settings import WorkbenchSettings, active_solver_dir
from workbench.engines.oscar_common import load_foamstudio

HERE = Path(__file__).resolve().parent
PROJ = HERE / "swirler_ornek.wbpj"
S = WorkbenchSettings.load()
MESHER = Path(os.environ.get("MTAGWB_MESHER_DIR") or S.mesher_dir)
SOLVER = Path(os.environ.get("MTAGWB_SOLVER_DIR") or active_solver_dir())

RHO = 1.225                 # hava [kg/m3], FoamStudio varsayılan malzemesi
V0 = 10.0                   # giriş hızı [m/s]; giriş alanı 2816 mm2 -> ~0.0345 kg/s
D_H = 0.06                  # giriş hidrolik çapı ~ sqrt(4A/pi) [m]

# ------------------------------------------------------------------ ağ şablonu (ornek/swirler_polyMesher/mesh.cfg)
MESH_CFG = """scale 0.001
minSize 0.188477
maxSize 4.825
growthRate 1.2
curvatureAngle 18
faceSizing local
faceSizeRatio 1.5
featureAngle 40
maxNonOrtho 70
maxSkewness 4
threads 0
narrowFaceCells 1
layerMethod first
layerThickness local
layerKeepFirstHeight off
layerOffsetCorrection off
layerTermination full
layers n 3 growth 1.2 transition 0.272 patches plenum_wall chamber_wall swirler_wall
maxVolumeRatio 20
volumeSizeScale 0.8
faceTetPolish on
renumber on
tetAlgorithm hxt
tetThreads 1
"""


def case_model() -> dict:
    """FoamStudio vaka modeli (CaseModel) — çözücünün kendi veri sınıflarıyla, böylece alanlar sürümle uyumlu kalır."""
    fm = load_foamstudio({"solver_dir": str(SOLVER)}).model
    BoundaryCondition, CaseModel, ReportDefinition = fm.BoundaryCondition, fm.CaseModel, fm.ReportDefinition

    m = CaseModel(title="swirler soğuk akış")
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
           turb_spec="intensity-hydraulic-diameter", turb_intensity=5, hydraulic_diameter=D_H),
        bc("outlet", "pressure-outlet", "patch", gauge_pressure=0.0,
           turb_spec="intensity-hydraulic-diameter", turb_intensity=5, hydraulic_diameter=0.08),
        bc("plenum_wall", "wall", "wall"),
        bc("chamber_wall", "wall", "wall"),
        bc("swirler_wall", "wall", "wall"),
        bc("walls", "wall", "wall"),            # adlandırılmamış yüz kalırsa
    ]
    m.reports = [
        ReportDefinition(name="p_inlet", kind="surface", operation="area-weighted-average", quantity="p",
                         surfaces=["inlet"]),
        ReportDefinition(name="p_outlet", kind="surface", operation="area-weighted-average", quantity="p",
                         surfaces=["outlet"]),
        ReportDefinition(name="mdot_inlet", kind="surface", operation="mass-flow-rate", quantity="p",
                         surfaces=["inlet"]),
    ]
    m.run.iterations = 1500
    m.residuals.check_convergence = True
    for k in m.residuals.criteria:
        if k != "energy":
            m.residuals.criteria[k] = 1e-4
    m.init.velocity = [0.0, 0.0, 0.0]
    return asdict(m)


def build(wb):
    if wb.systems:
        raise SystemExit("Boş bir projede çalıştırın: python run_workbench.py -B -R ornekler\\swirler\\olustur.py")
    scdoc_src = MESHER / "ornek" / "swirler.scdoc"
    if not scdoc_src.is_file():
        raise SystemExit(f"swirler.scdoc bulunamadı: {scdoc_src} (Seçenekler > polyMesher klasörü)")
    wb.save(PROJ)                                     # önce kaydet: user_files proje klasörü altında olsun
    uf = wb.user_files_dir()
    scdoc = uf / "swirler.scdoc"
    shutil.copyfile(scdoc_src, scdoc)

    ext = wb.add_system("external_data", pos=(40, 40))
    wb.rename_system(ext.id, "swirler.scdoc")
    a1 = wb.system_cells(ext.id)[0].uid
    wb.set_cell_settings(a1, {"path": str(scdoc), "copy": True})

    ff = wb.add_system("fluid_flow_corrected", pos=(340, 40), transfer_from=a1)
    wb.rename_system(ff.id, "Swirler soğuk akış")
    geo, mesh, setup, sol, res = [c.uid for c in wb.system_cells(ff.id)]

    wb.set_cell_settings(mesh, {"cfg_text": MESH_CFG, "fluent": False})
    wb.set_cell_settings(setup, {"model": case_model()})
    wb.set_cell_settings(sol, {"iterations": 1500, "nprocs": 4})

    # ---- parametreler
    p_max = wb.expose_parameter(mesh, "maxSize", "Azami hücre boyutu", 4.825, "mm")
    p_lay = wb.expose_parameter(mesh, "layers_n", "Katman sayısı", 3, "")
    p_vel = wb.expose_parameter(setup, "boundaries.inlet.velocity", "Giriş hızı", V0, "m/s")
    wb.expose_parameter(sol, "iterations", "İterasyon üst sınırı", 1500, "")
    wb.expose_parameter(mesh, "cells", "Hücre sayısı", 0, "", direction="output")
    wb.expose_parameter(mesh, "orthogonal_quality_min", "En kötü ortogonal kalite", 0, "", direction="output")
    wb.expose_parameter(sol, "converged", "Yakınsadı (1/0)", 0, "", direction="output")
    wb.expose_parameter(sol, "iterations_done", "Yapılan iterasyon", 0, "", direction="output")
    wb.expose_parameter(res, "p_inlet", "Giriş ort. basıncı", 0, "Pa", direction="output")
    wb.expose_parameter(res, "p_outlet", "Çıkış ort. basıncı", 0, "Pa", direction="output")
    p_dp = wb.expose_parameter(res, "pressure_drop", "Basınç düşümü", 0, "Pa", direction="output")
    wb.expose_parameter(res, "mdot_inlet", "Giriş kütle debisi", 0, "kg/s", direction="output")
    wb.add_derived_parameter("Basınç kayıp katsayısı K", f"{p_dp.id}/(0.5*{RHO}*{p_vel.id}**2)", "")

    # ---- tasarım noktaları
    base = {p_max.id: 4.825, p_lay.id: 3, p_vel.id: V0}
    for name, ch in (("DP1", {p_vel.id: 5.0}), ("DP2", {p_vel.id: 15.0}),
                     ("DP3", {p_max.id: 3.5}), ("DP4", {p_lay.id: 5})):
        dp = wb.add_design_point({**base, **ch}, name=name)
        wb.set_dp_retain(dp.name, True)
    wb.set_dp_retain("DP0", True)
    wb.save(PROJ)
    print(wb.summary())
    print(f"Kaydedildi: {PROJ}")


build(wb)  # noqa: F821 - betik ad alanında `wb` = proje
