"""Gerçek araç gerektirmeyen sahte motorlar (testler, geliştirme, sunum).

Aynı `engine_id`'lerle kaydedilir (persistcad, polymesher, oscar_setup, oscar_solution, oscar_results); `external_data`
gerçek motordur (zaten yalnız dosya kopyalar). Hepsi deterministiktir; çıkışlar giriş parametrelerinden analitik üretilir:

* Geometri  D [mm] çap, L [mm] uzunluk (T kalınlık, etkisiz): hacim V = pi/4 D^2 L  [mm^3]
* Ağ        maxSize h [mm], layers_n N:   hücre = round((0.8 + 0.05 N) V / h^3)
* Kurulum   boundaries.inlet.velocity v [m/s], boundaries.outlet.pressure [Pa], run.iterations
* Çözüm     pressure_drop = 0.5 rho v^2 [ f L/D + 2 ln^2(D/50) ] (1 + 0.02 (h/(D/20))^2),  rho = 998, f = 0.03
            -> D'ye göre pürüzsüz, minimumu D* ~ 50.8 mm civarında (optimizasyon testleri için); mass_flow = rho v pi/4 D^2
* Sonuçlar  pressure_drop, mass_flow, p_inlet, p_outlet, hücre sayısı

Ortam: MTAGWB_FAKE_DELAY=<saniye> her güncellemeye gecikme ekler (iptal edilebilir). Ayar `"fail": true|"ileti"` hata üretir.
Her sahte hücre ayrıca gerçek dosyalar yazar (boş STEP, sahte polyMesh, foamstudio.json, postProcessing .dat) böylece
aşağı akış yolları gerçekçidir.
"""
from __future__ import annotations

import csv
import json
import math
import os
import shutil
import time
from pathlib import Path

from workbench.core.registry import CellType

from .base import (CellEngine, EngineCancelled, EngineContext, EngineError, EngineResult, check_cancel, guarded, num,
                   upstream_output, write_json_atomic)
from .foamtools import has_polymesh, latest_time_dir, patches_of, polymesh_dir, read_counts, write_minimal_polymesh

RHO = 998.0
FRICTION = 0.03
D_REF = 50.0

GEOM_DEFAULTS = {"D": 50.0, "L": 100.0, "T": 2.0}
MESH_DEFAULTS = {"maxSize": 2.0, "layers_n": 3.0}
SETUP_DEFAULTS = {"boundaries.inlet.velocity": 5.0, "boundaries.outlet.pressure": 0.0, "run.iterations": 50.0}


# --------------------------------------------------------------------------------------------- analitik model
def fake_volume(D: float, L: float) -> float:
    return math.pi / 4.0 * D * D * L


def fake_cells(V: float, h: float, layers_n: float) -> int:
    return int(round((0.8 + 0.05 * layers_n) * V / h ** 3))


def fake_pressure_drop(D: float, L: float, v: float, h: float) -> float:
    q = 0.5 * RHO * v * v
    k = FRICTION * L / D + 2.0 * math.log(D / D_REF) ** 2
    return q * k * (1.0 + 0.02 * (h / (D / 20.0)) ** 2)


def fake_mass_flow(D: float, v: float) -> float:
    return RHO * v * math.pi / 4.0 * (D / 1000.0) ** 2


# --------------------------------------------------------------------------------------------- yardımcılar
def _delay(ctx) -> None:
    d = num((ctx.cell.settings or {}).get("delay"), None)
    if d is None:
        d = num(os.environ.get("MTAGWB_FAKE_DELAY"), 0.0)
    t_end = time.monotonic() + max(0.0, d or 0.0)
    while time.monotonic() < t_end:
        check_cancel(ctx)
        time.sleep(min(0.05, max(0.0, t_end - time.monotonic())))
    check_cancel(ctx)


def _maybe_fail(ctx) -> None:
    f = (ctx.cell.settings or {}).get("fail")
    if f:
        raise EngineError(f if isinstance(f, str) else "Sahte motor: istenen hata (fail ayarı)")


def _values(ctx, defaults: dict) -> dict:
    """Öncelik: ctx.params > hücre ayarı 'params' > varsayılan."""
    vals = dict(defaults)
    vals.update({k: num(v, v) for k, v in ((ctx.cell.settings or {}).get("params") or {}).items()})
    vals.update({k: num(v, v) for k, v in (ctx.params or {}).items()})
    return vals


def _up_metrics(ctx) -> dict:
    m: dict = {}
    for c in ctx.inputs or []:
        m.update((c.outputs or {}).get("metrics", {}) or {})
    return m


def _param_records(defaults: dict, values: dict, units: dict, labels: dict | None = None) -> list[dict]:
    return [{"key": k, "name": (labels or {}).get(k, k), "value": values.get(k, v), "unit": units.get(k, ""),
             "direction": "input"} for k, v in defaults.items()]


def _outputs_records(metrics: dict, spec: list[tuple]) -> list[dict]:
    return [{"key": k, "name": label, "value": metrics.get(k, 0.0), "unit": unit, "direction": "output"}
            for k, label, unit in spec]


class _Fake(CellEngine):
    simulated = True                  # EngineContext bileşen ikililerini aramaz

    def _prologue(self, ctx) -> None:
        ctx.workdir.mkdir(parents=True, exist_ok=True)
        ctx.log(f"[sahte {self.engine_id}] başladı")
        _delay(ctx)
        _maybe_fail(ctx)


# --------------------------------------------------------------------------------------------- Geometri
class FakeGeometry(_Fake):
    engine_id = "persistcad"
    cell_type = CellType.GEOMETRY
    title = "persistCAD (sahte)"
    input_types = (CellType.GEOMETRY, CellType.EXTERNAL_DATA, CellType.SWIRLER_DESIGN)
    UNITS = {"D": "mm", "L": "mm", "T": "mm"}
    LABELS = {"D": "Çap D", "L": "Uzunluk L", "T": "Kalınlık T"}
    OUTS = [("volume_mm3", "Hacim", "mm^3"), ("n_bodies", "Gövde sayısı", ""), ("surface_area_mm2", "Yüzey alanı", "mm^2")]

    def validate(self, ctx) -> list[str]:
        from .swirler_design import geometry_validate, swirler_source
        src = swirler_source(ctx)
        return geometry_validate(ctx, src) if src is not None else []

    def available_parameters(self, ctx) -> list[dict]:
        from .swirler_design import geometry_parameters, swirler_source
        if swirler_source(ctx) is not None:
            return geometry_parameters(ctx)
        vals = _values(ctx, GEOM_DEFAULTS)
        return (_param_records(GEOM_DEFAULTS, vals, self.UNITS, self.LABELS)
                + _outputs_records((ctx.cell.outputs or {}).get("metrics", {}) or {}, self.OUTS))

    @guarded
    def update(self, ctx) -> EngineResult:
        from .swirler_design import geometry_from_swirler, swirler_source
        self._prologue(ctx)
        src = swirler_source(ctx)
        if src is not None:         # Swirler Designer üst akışta: geometri oradan gelir (gerçek motorla aynı yol)
            return geometry_from_swirler(ctx, src)
        v = _values(ctx, GEOM_DEFAULTS)
        D, L = float(v["D"]), float(v["L"])
        if D <= 0 or L <= 0:
            raise EngineError(f"Geçersiz geometri: D={D:g}, L={L:g} (pozitif olmalı)")
        V = fake_volume(D, L)
        area = math.pi * D * L + 2 * math.pi / 4 * D * D
        step = ctx.workdir / "geometry.step"
        step.write_text("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('sahte geometri'),'2;1');\n"
                        f"FILE_NAME('geometry.step','',('MTAGWB'),(''),'','fake','');\nFILE_SCHEMA(('AUTOMOTIVE_DESIGN'));\n"
                        f"ENDSEC;\nDATA;\n/* D={D:g} L={L:g} */\nENDSEC;\nEND-ISO-10303-21;\n", encoding="ascii")
        pcad = ctx.workdir / "model.pcad"
        write_json_atomic(pcad, {"schema": "persistcad/1", "name": "FakeTube",
                                 "parameters": [{"name": k, "expr": f"{v[k]:g}", "kind": "length", "min": None,
                                                 "max": None, "description": "", "exposed": True, "label": "",
                                                 "step": 0, "group": ""} for k in GEOM_DEFAULTS],
                                 "features": [], "mfg": {}})
        metrics = {"volume_mm3": V, "n_bodies": 1.0, "surface_area_mm2": area, "D": D, "L": L,
                   "bbox_x_mm": D, "bbox_y_mm": D, "bbox_z_mm": L}
        outputs = {"step": str(step), "pcad": str(pcad),
                   "named_selections": [{"name": n, "kind": "face", "status": "Ok"} for n in ("Inlet", "Outlet", "Wall")],
                   "bodies": [{"name": "Body1", "volume_mm3": V, "mass_g": V * 1e-3 * 7.85 / 1000.0}],
                   "metrics": metrics}
        return EngineResult(True, outputs=outputs, out_params={k: metrics[k] for k, _l, _u in self.OUTS},
                            message=f"V={V:.6g} mm^3")


# --------------------------------------------------------------------------------------------- Ağ
class FakeMesh(_Fake):
    engine_id = "polymesher"
    cell_type = CellType.MESH
    title = "MiHAD Mesher (sahte)"
    input_types = (CellType.GEOMETRY, CellType.EXTERNAL_DATA, CellType.MESH)
    UNITS = {"maxSize": "mm", "layers_n": ""}
    LABELS = {"maxSize": "Azami hücre boyutu", "layers_n": "Katman sayısı"}
    OUTS = [("cells", "Hücre sayısı", ""), ("non_orthogonality_max", "Azami non-ortogonallik", "deg"),
            ("skewness_max", "Azami çarpıklık", ""), ("orthogonal_quality_min", "En kötü ortogonal kalite", "")]

    def accepts(self, src) -> bool:
        return src.type in self.input_types

    def available_parameters(self, ctx) -> list[dict]:
        vals = _values(ctx, MESH_DEFAULTS)
        return (_param_records(MESH_DEFAULTS, vals, self.UNITS, self.LABELS)
                + _outputs_records((ctx.cell.outputs or {}).get("metrics", {}) or {}, self.OUTS))

    @guarded
    def update(self, ctx) -> EngineResult:
        self._prologue(ctx)
        up = _up_metrics(ctx)
        v = _values(ctx, MESH_DEFAULTS)
        h, nl = float(v["maxSize"]), float(v["layers_n"])
        if h <= 0:
            raise EngineError(f"Geçersiz hücre boyutu: {h:g}")
        V = up.get("volume_mm3")
        if V is None:
            # hazır ağ geçiren (Dış Veri) ya da geometrisiz zincir: ağı olduğu gibi aktar
            _c, fc = upstream_output(ctx, "foam_case")
            if fc and has_polymesh(fc):
                n = int(read_counts(fc).get("nCells", 0))
                return EngineResult(True, outputs={"foam_case": str(fc), "fluent_msh": None, "patches": patches_of(fc),
                                                   "cells": n, "metrics": {"cells": float(n)}},
                                    out_params={"cells": float(n)}, message="hazır ağ aktarıldı")
            V = fake_volume(GEOM_DEFAULTS["D"], GEOM_DEFAULTS["L"])
        cells = fake_cells(V, h, nl)
        D = up.get("D", GEOM_DEFAULTS["D"])
        r = min(h / (D / 20.0), 10.0)
        nonortho, skew, oq = 28.0 + 3.0 * r, 0.6 + 0.12 * r, max(0.05, 0.45 - 0.02 * r)
        case = ctx.workdir / "foamCase"
        shutil.rmtree(case, ignore_errors=True)
        write_minimal_polymesh(case, [("inlet", "patch", 10), ("outlet", "patch", 10), ("walls", "wall", 40)], cells)
        msh = None
        if (ctx.cell.settings or {}).get("fluent", True):
            msh = ctx.workdir / "mesh.msh"
            msh.write_text(f'(0 "sahte Fluent agi: {cells} hucre")\n(2 3)\n', encoding="ascii")
        _c, step = upstream_output(ctx, "step")
        metrics = dict(up)
        own = {"cells": float(cells), "non_orthogonality_max": nonortho, "skewness_max": skew,
               "orthogonal_quality_min": oq, "maxSize": h, "layers_n": nl}
        metrics.update(own)
        patches = [{"name": "inlet", "type": "inlet", "foam_type": "patch", "nFaces": 10},
                   {"name": "outlet", "type": "outlet", "foam_type": "patch", "nFaces": 10},
                   {"name": "walls", "type": "wall", "foam_type": "wall", "nFaces": 40}]
        outputs = {"foam_case": str(case), "fluent_msh": str(msh) if msh else None, "patches": patches, "cells": cells,
                   "step": step, "metrics": metrics}
        return EngineResult(True, outputs=outputs, out_params={k: own[k] for k, _l, _u in self.OUTS},
                            message=f"{cells} hücre")


# --------------------------------------------------------------------------------------------- Kurulum
class FakeSetup(_Fake):
    engine_id = "oscar_setup"
    cell_type = CellType.SETUP
    title = "MiHAD CFD Kurulum (sahte)"
    input_types = (CellType.MESH, CellType.EXTERNAL_DATA, CellType.SETUP)
    UNITS = {"boundaries.inlet.velocity": "m/s", "boundaries.outlet.pressure": "Pa", "run.iterations": ""}
    LABELS = {"boundaries.inlet.velocity": "inlet: hız", "boundaries.outlet.pressure": "outlet: basınç (gauge)",
              "run.iterations": "İterasyon sayısı"}

    def accepts(self, src) -> bool:
        return src.type in self.input_types

    def available_parameters(self, ctx) -> list[dict]:
        return _param_records(SETUP_DEFAULTS, _values(ctx, SETUP_DEFAULTS), self.UNITS, self.LABELS)

    @guarded
    def update(self, ctx) -> EngineResult:
        self._prologue(ctx)
        _c, foam_case = upstream_output(ctx, "foam_case")
        if not foam_case or not has_polymesh(foam_case):
            raise EngineError("Üst hücrede ağ yok")
        v = _values(ctx, SETUP_DEFAULTS)
        up = _up_metrics(ctx)
        case = ctx.workdir / "case"
        shutil.rmtree(case, ignore_errors=True)
        (case / "constant").mkdir(parents=True)
        shutil.copytree(polymesh_dir(foam_case), case / "constant" / "polyMesh")
        (case / "system").mkdir()
        (case / "system" / "controlDict").write_text("application simpleFoam;\n", encoding="ascii")
        model = {"title": "fake", "schema": 1, "last_solver": "simpleFoam", "general": {"solver_type": "pressure-based",
                 "time": "steady", "operating_pressure": 101325.0},
                 "models": {"energy": False}, "materials": [{"name": "water", "density": RHO}],
                 "cell_zones": [{"name": "fluid", "material": "water"}],
                 "boundaries": [{"name": "inlet", "zone_type": "velocity-inlet", "vel_mag": v["boundaries.inlet.velocity"]},
                                {"name": "outlet", "zone_type": "pressure-outlet",
                                 "gauge_pressure": v["boundaries.outlet.pressure"]},
                                {"name": "walls", "zone_type": "wall"}],
                 "run": {"iterations": int(round(v["run.iterations"])), "cores": 1},
                 "reports": [{"name": "p_inlet", "kind": "surface", "operation": "area-weighted-average",
                              "quantity": "p", "surfaces": ["inlet"]},
                             {"name": "p_outlet", "kind": "surface", "operation": "area-weighted-average",
                              "quantity": "p", "surfaces": ["outlet"]},
                             {"name": "mdot_inlet", "kind": "surface", "operation": "mass-flow-rate", "quantity": "p",
                              "surfaces": ["inlet"]}]}
        mp = write_json_atomic(case / "foamstudio.json", model)
        metrics = dict(up)
        metrics.update({"velocity": float(v["boundaries.inlet.velocity"]),
                        "p_out_set": float(v["boundaries.outlet.pressure"]), "iterations_set": float(v["run.iterations"])})
        return EngineResult(True, outputs={"case_dir": str(case), "solver": "simpleFoam", "model": str(mp),
                                           "metrics": metrics}, message="sahte vaka yazıldı")


# --------------------------------------------------------------------------------------------- Çözüm
class FakeSolution(_Fake):
    engine_id = "oscar_solution"
    cell_type = CellType.SOLUTION
    title = "MiHAD CFD Çözüm (sahte)"
    input_types = (CellType.SETUP, CellType.SOLUTION)

    def accepts(self, src) -> bool:
        return src.type in self.input_types

    def available_parameters(self, ctx) -> list[dict]:
        m = (ctx.cell.outputs or {}).get("metrics", {}) or {}
        return [{"key": "iterations", "name": "İterasyon sayısı (üst sınır)", "value": (ctx.cell.settings or {}).get(
                    "iterations", 50), "unit": "", "direction": "input"},
                {"key": "iterations_done", "name": "Yapılan iterasyon", "value": m.get("iterations_done", 0),
                 "unit": "", "direction": "output"},
                {"key": "converged", "name": "Yakınsadı (1/0)", "value": m.get("converged", 0), "unit": "",
                 "direction": "output"},
                {"key": "pressure_drop", "name": "Basınç düşümü", "value": m.get("pressure_drop", 0.0), "unit": "Pa",
                 "direction": "output"}]

    @guarded
    def update(self, ctx) -> EngineResult:
        self._prologue(ctx)
        sc, src = upstream_output(ctx, "case_dir", types=(CellType.SETUP,))
        if not src:
            raise EngineError("Üst hücrede kurulmuş vaka yok")
        up = _up_metrics(ctx)
        prev, _p = upstream_output(ctx, "case_dir", types=(CellType.SOLUTION,))
        case = ctx.workdir / "case"
        shutil.rmtree(case, ignore_errors=True)
        shutil.copytree(src, case)
        D, L = up.get("D", GEOM_DEFAULTS["D"]), up.get("L", GEOM_DEFAULTS["L"])
        h, vel = up.get("maxSize", MESH_DEFAULTS["maxSize"]), up.get("velocity", SETUP_DEFAULTS["boundaries.inlet.velocity"])
        n_set = int(round(num((ctx.params or {}).get("iterations"), up.get("iterations_set", 50))))
        n_set = max(1, n_set)
        dp = fake_pressure_drop(D, L, vel, h)
        mdot = fake_mass_flow(D, vel)
        # önceki çözümden başlatma: daha az iterasyonda yakınsar (SOLUTION -> SOLUTION)
        warm = prev is not None
        n_conv = max(5, int(0.25 * n_set)) if warm else max(10, int(0.6 * n_set))
        n_done = min(n_set, n_conv)
        converged = n_conv <= n_set
        log = ctx.workdir / "log.simpleFoam"
        lines = []
        for i in range(1, n_done + 1):
            r = 1.0 * 10 ** (-3.0 * i / n_conv)
            lines += [f"Time = {i}s", "", f"Solving for Ux, Initial residual = {r:g}, Final residual = {r / 10:g}, No Iterations 1",
                      f"Solving for p, Initial residual = {r * 2:g}, Final residual = {r / 5:g}, No Iterations 2",
                      f"ExecutionTime = {0.01 * i:g} s  ClockTime = {i} s", ""]
        if converged:
            lines.append(f"SIMPLE solution converged in {n_done} iterations")
        lines.append("End")
        log.write_text("\n".join(lines) + "\n", encoding="utf-8")
        tdir = case / str(n_done)
        tdir.mkdir(exist_ok=True)
        (tdir / "U").write_text("// sahte alan\n", encoding="ascii")
        (tdir / "p").write_text("// sahte alan\n", encoding="ascii")
        # postProcessing .dat (gerçek Sonuçlar motoru da okuyabilsin): sıkıştırılamaz -> kinematik basınç, phi (içeri negatif)
        q = mdot / RHO
        for fo, fname, val in (("p_inlet", "surfaceFieldValue.dat", dp / RHO), ("p_outlet", "surfaceFieldValue.dat", 0.0),
                               ("mdot_inlet", "surfaceFieldValue.dat", -q)):
            d = case / "postProcessing" / fo / "0"
            d.mkdir(parents=True, exist_ok=True)
            (d / fname).write_text(f"# Time  value\n{n_done}  {val!r}\n", encoding="ascii")
        r_last = 1.0 * 10 ** (-3.0 * n_done / n_conv)
        metrics = dict(up)
        metrics.update({"pressure_drop": dp, "mass_flow": mdot, "iterations_done": float(n_done),
                        "converged": 1.0 if converged else 0.0, "res_continuity": r_last * 2, "res_x_velocity": r_last,
                        "p_inlet": dp, "p_outlet": 0.0})
        outputs = {"case_dir": str(case), "log": str(log), "latest_time": str(n_done), "converged": converged,
                   "solver": "simpleFoam", "model": str(case / "foamstudio.json"), "metrics": metrics}
        own = {k: metrics[k] for k in ("pressure_drop", "mass_flow", "iterations_done", "converged", "res_continuity",
                                       "res_x_velocity")}
        return EngineResult(True, outputs=outputs, out_params=own,
                            message=f"dp={dp:.6g} Pa, {n_done} iterasyon{' (önceki çözümden)' if warm else ''}")


# --------------------------------------------------------------------------------------------- Sonuçlar
class FakeResults(_Fake):
    engine_id = "oscar_results"
    cell_type = CellType.RESULTS
    title = "MiHAD CFD Sonuçlar (sahte)"
    input_types = (CellType.SOLUTION, CellType.RESULTS)
    OUTS = [("pressure_drop", "Basınç düşümü", "Pa"), ("mass_flow", "Kütle debisi", "kg/s"),
            ("p_inlet", "Giriş basıncı", "Pa"), ("p_outlet", "Çıkış basıncı", "Pa"), ("cells", "Hücre sayısı", "")]

    def accepts(self, src) -> bool:
        return src.type in self.input_types

    def available_parameters(self, ctx) -> list[dict]:
        return _outputs_records((ctx.cell.outputs or {}).get("metrics", {}) or {}, self.OUTS)

    @guarded
    def update(self, ctx) -> EngineResult:
        self._prologue(ctx)
        up = _up_metrics(ctx)
        sol = [c for c in ctx.inputs if c.type == CellType.SOLUTION]
        others = [c for c in ctx.inputs if c.type == CellType.RESULTS and (c.outputs or {}).get("metrics")]
        if not sol and not others:
            raise EngineError("Üst hücrede çözüm yok")
        metrics = {k: up[k] for k, _l, _u in self.OUTS if k in up} if sol else {}
        outputs: dict = {"metrics": metrics}
        if sol:
            outputs["case_dir"] = sol[-1].outputs.get("case_dir", "")
            rp = ctx.workdir / "report.csv"
            with open(rp, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["key", "value"])
                for k, v in metrics.items():
                    w.writerow([k, repr(v)])
            outputs["report_csv"] = str(rp)
        if others:
            rows = {ctx.cell.uid: metrics} if metrics else {}
            rows.update({c.uid: c.outputs["metrics"] for c in others})
            keys = sorted({k for r in rows.values() for k in r})
            cp = ctx.workdir / "comparison.csv"
            with open(cp, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["cell", *keys])
                for uid, r in rows.items():
                    w.writerow([uid, *[repr(r[k]) if k in r else "" for k in keys]])
            outputs["comparison_csv"] = str(cp)
        return EngineResult(True, outputs=outputs, out_params=dict(metrics),
                            message=f"pressure_drop={metrics.get('pressure_drop', float('nan')):.6g}")


# --------------------------------------------------------------------------------------------- Swirler Designer
#: Sahte swirler parametre tanımı (describe 'swirler-wb/1' biçimi). Gerçek araçla aynı anahtar düzeni: isterler
#: "İsterler" grubunda `requirement: true`; ölçülen değerler ve paylar çıktı.
def _sp(key, label, group, unit, default, lo=None, hi=None, kind="float", publish=False, requirement=False,
        choices=None):
    return {"key": key, "label": label, "group": group, "unit": unit, "default": default, "min": lo, "max": hi,
            "kind": kind, "choices": choices, "publish": publish, "requirement": requirement}


G_PRI, G_SEC, G_VEN, G_OP, G_REQ = "Primer swirler", "Sekonder swirler", "Venturi / gövde", "Çalışma koşulları", "İsterler"
FAKE_SWIRLER_PARAMS = [
    _sp("pri_n", "Primer kanat sayısı", G_PRI, "", 8, 4, 16, "int"),
    _sp("pri_angle", "Primer kanat açısı", G_PRI, "deg", 45.0, 20, 70, publish=True),
    _sp("sec_n", "Sekonder kanat sayısı", G_SEC, "", 10, 4, 20, "int"),
    _sp("sec_angle", "Sekonder kanat açısı", G_SEC, "deg", 60.0, 30, 75, publish=True),
    _sp("vane_shape", "Kanat biçimi", G_SEC, "", "flat", kind="choice", choices=[["flat", "düz"], ["curved", "eğik"]]),
    _sp("D_throat", "Venturi boğaz çapı", G_VEN, "mm", 20.0, 8, 40, publish=True),
    _sp("D_out", "Gövde dış çapı", G_VEN, "mm", 60.0, 30, 120),
    _sp("L_total", "Eksenel uzunluk", G_VEN, "mm", 40.0, 15, 90),
    _sp("wall_t", "Cidar kalınlığı", G_VEN, "mm", 1.5, 0.5, 5),
    _sp("mdot", "Hava debisi", G_OP, "kg/s", 0.05, 0.005, 0.5),
    _sp("dp_pct", "Liner basınç düşümü", G_OP, "%", 4.0, 1, 8),
    _sp("req_max_od_on", "En büyük dış çap isteri etkin", G_REQ, "", True, kind="bool", requirement=True),
    _sp("req_max_len_on", "En büyük eksenel uzunluk isteri etkin", G_REQ, "", True, kind="bool", requirement=True),
    _sp("req_min_wall_on", "En küçük cidar isteri etkin", G_REQ, "", True, kind="bool", requirement=True),
    _sp("req_mdot_on", "Debi isteri etkin", G_REQ, "", True, kind="bool", requirement=True),
    _sp("req_swirl_on", "Swirl sayısı isteri etkin", G_REQ, "", True, kind="bool", requirement=True),
    _sp("req_max_od", "En büyük dış çap", G_REQ, "mm", 70.0, 20, 200, publish=True, requirement=True),
    _sp("req_max_len", "En büyük eksenel uzunluk", G_REQ, "mm", 50.0, 10, 200, publish=True, requirement=True),
    _sp("req_min_wall", "En küçük cidar kalınlığı", G_REQ, "mm", 1.0, 0.2, 5, publish=True, requirement=True),
    _sp("req_mdot", "Tasarım hava debisi", G_REQ, "kg/s", 0.05, 0.005, 0.5, publish=True, requirement=True),
    _sp("req_mdot_tol", "Debi toleransı", G_REQ, "%", 10.0, 1, 50, publish=True, requirement=True),
    _sp("req_swirl_min", "En küçük swirl sayısı", G_REQ, "", 0.6, 0, 2, publish=True, requirement=True),
    _sp("req_swirl_max", "En büyük swirl sayısı", G_REQ, "", 1.6, 0, 3, publish=True, requirement=True),
]
FAKE_SWIRLER_OUTPUTS = [
    {"key": "od_actual", "label": "Dış çap (ölçülen)", "unit": "mm", "publish": True},
    {"key": "len_actual", "label": "Eksenel uzunluk (ölçülen)", "unit": "mm", "publish": True},
    {"key": "wall_actual", "label": "En küçük cidar (ölçülen)", "unit": "mm", "publish": False},
    {"key": "mdot_actual", "label": "Hava debisi (hesap)", "unit": "kg/s", "publish": True},
    {"key": "swirl_number", "label": "Geometrik swirl sayısı", "unit": "", "publish": True},
    {"key": "A_eff", "label": "Etkin akış alanı", "unit": "mm^2", "publish": False},
    {"key": "req_max_od_margin", "label": "Pay: en büyük dış çap", "unit": "mm", "publish": True},
    {"key": "req_mdot_margin", "label": "Pay: hava debisi", "unit": "%", "publish": True},
    {"key": "req_swirl_margin", "label": "Pay: swirl sayısı aralığı", "unit": "", "publish": False},
]
#: describe "requirements" listesi (docs/ISTERLER.md §6 biçimi; gerçek wb_bridge.py ile aynı alanlar)
def _rq(key, vk, label, unit, kind, fmt, lks, lus):
    return {"key": key, "value_key": vk, "label": label, "unit": unit, "kind": kind, "format": fmt,
            "limit_keys": lks, "limit_units": lus, "enable_key": key + "_on", "margin_key": key + "_margin",
            "ok_key": key + "_ok"}


FAKE_SWIRLER_REQUIREMENTS = [
    _rq("req_max_od", "od_actual", "En büyük dış çap", "mm", "max", "single", ["req_max_od"], ["mm"]),
    _rq("req_max_len", "len_actual", "En büyük eksenel uzunluk", "mm", "max", "single", ["req_max_len"], ["mm"]),
    _rq("req_min_wall", "wall_actual", "En küçük cidar kalınlığı", "mm", "min", "single", ["req_min_wall"], ["mm"]),
    _rq("req_mdot", "mdot_actual", "Tasarım hava debisi", "kg/s", "range", "tolerance", ["req_mdot", "req_mdot_tol"],
        ["kg/s", "%"]),
    _rq("req_swirl", "swirl_number", "Geometrik swirl sayısı", "", "range", "bounds",
        ["req_swirl_min", "req_swirl_max"], ["", ""]),
]
FAKE_SWIRLER_PRESETS = ["CFM56-tipi CR swirl cup (sahte)", "ODTÜ RR-812 benzeri (sahte)", "Küçük (sahte)"]


def fake_swirler_spec() -> dict:
    return {"schema": "swirler-wb/1", "params": [dict(p) for p in FAKE_SWIRLER_PARAMS],
            "outputs": [dict(o) for o in FAKE_SWIRLER_OUTPUTS],
            "groups": [G_PRI, G_SEC, G_VEN, G_OP, G_REQ], "presets": list(FAKE_SWIRLER_PRESETS),
            "requirement_flags": {r["enable_key"]: list(r["limit_keys"]) for r in FAKE_SWIRLER_REQUIREMENTS},
            "requirements": [dict(r) for r in FAKE_SWIRLER_REQUIREMENTS]}


def fake_swirler_preset(n: int = 0) -> dict:
    p = {d["key"]: d["default"] for d in FAKE_SWIRLER_PARAMS}
    if int(n) == 1:
        p.update({"sec_angle": 55.0, "D_throat": 24.0, "D_out": 66.0, "mdot": 0.07, "req_mdot": 0.07})
    elif int(n) == 2:
        p.update({"D_throat": 14.0, "D_out": 44.0, "L_total": 30.0, "mdot": 0.025, "req_mdot": 0.025})
    return p


def fake_swirler_coerce(values: dict) -> dict:
    p = fake_swirler_preset(0)
    kinds = {d["key"]: d["kind"] for d in FAKE_SWIRLER_PARAMS}
    for k, v in values.items():
        if k not in kinds:
            continue
        if kinds[k] == "int":
            p[k] = int(round(float(v)))
        elif kinds[k] == "float":
            p[k] = float(v)
        elif kinds[k] == "bool":
            p[k] = bool(float(v)) if not isinstance(v, bool) else v
        else:
            p[k] = str(v)
    return p


def fake_swirler_compute(p: dict) -> dict:
    """Analitik sahte model: (errors, warnings, outputs, requirements, R, L)."""
    errors, warnings = [], []
    Dt, Do, L, t = float(p["D_throat"]), float(p["D_out"]), float(p["L_total"]), float(p["wall_t"])
    if Dt >= Do - 2 * t:
        errors.append(f"Venturi boğaz çapı ({Dt:g} mm) gövde iç çapından ({Do - 2 * t:g} mm) büyük olamaz")
    if L <= 0 or Do <= 0:
        errors.append("Gövde ölçüleri pozitif olmalı")
    a = math.radians(float(p["sec_angle"]))
    r = min(Dt / max(Do, 1e-9), 0.95)
    swirl = 2.0 / 3.0 * math.tan(a) * (1 - r ** 3) / (1 - r ** 2)
    A_eff = math.pi / 4 * Dt ** 2 * math.cos(a) * (0.6 + 0.01 * p["sec_n"])
    mdot_actual = float(p["mdot"]) * A_eff / (math.pi / 4 * 20.0 ** 2 * math.cos(math.radians(60)) * 0.7)
    od, ln = Do + 2 * t, L
    if p["pri_angle"] > 65:
        warnings.append("Primer kanat açısı yüksek: akış ayrılması riski")
    reqs = {}
    vkeys = {r["key"]: r["value_key"] for r in FAKE_SWIRLER_REQUIREMENTS}

    def req(k, label, value, limit, kind, unit="mm", note=""):
        if kind == "max":
            margin = limit - value
        elif kind == "min":
            margin = value - limit
        else:
            margin = min(value - limit[0], limit[1] - value)
        on = bool(p.get(k + "_on", True))
        reqs[k] = {"label": label, "unit": unit, "value": value, "limit": limit, "kind": kind, "enabled": on,
                   "ok": (margin >= 0) or not on, "margin": margin, "value_key": vkeys[k],
                   "margin_key": k + "_margin", "note": note}
    req("req_max_od", "En büyük dış çap", od, float(p["req_max_od"]), "max")
    req("req_max_len", "En büyük eksenel uzunluk", ln, float(p["req_max_len"]), "max")
    req("req_min_wall", "En küçük cidar kalınlığı", t, float(p["req_min_wall"]), "min")
    nom, tol = float(p["req_mdot"]), abs(float(p["req_mdot_tol"]))
    req("req_mdot", "Tasarım hava debisi", mdot_actual, [nom * (1 - tol / 100), nom * (1 + tol / 100)], "range",
        "kg/s", f"{nom:g} kg/s ± %{tol:g}")
    req("req_swirl", "Geometrik swirl sayısı", swirl, [float(p["req_swirl_min"]), float(p["req_swirl_max"])], "range",
        "")
    for k, r_ in reqs.items():
        if not r_["ok"]:
            warnings.append(f"İster sağlanmadı: {r_['label']}")
    outputs = {"od_actual": od, "len_actual": ln, "wall_actual": t, "mdot_actual": mdot_actual,
               "swirl_number": swirl, "A_eff": A_eff}
    for k, r_ in reqs.items():
        outputs[k + "_margin"] = r_["margin"]
        outputs[k + "_ok"] = 1.0 if r_["ok"] else 0.0
    outputs["req_n_viol"] = float(sum(1 for r_ in reqs.values() if not r_["ok"]))
    return {"errors": errors, "warnings": warnings, "outputs": outputs, "requirements": reqs,
            "R": Do / 2.0 - t, "L": L}


def fake_cylinder_step(R: float, L: float, names=("inlet", "wall_chamber", "outlet")) -> str:
    """Analitik yüzlü küçük STEP: z=0 düzlemi (giriş), R yarıçaplı silindir (cidar), z=L düzlemi (çıkış)."""
    a, w, b = names
    return f"""ISO-10303-21;
HEADER;
FILE_DESCRIPTION(('sahte swirler CFD alani'),'2;1');
FILE_NAME('swirler_cfd.step','',('MTAGWB'),(''),'','fake','');
FILE_SCHEMA(('AUTOMOTIVE_DESIGN'));
ENDSEC;
DATA;
#1 = CARTESIAN_POINT('',(0.,0.,0.));
#2 = DIRECTION('',(0.,0.,1.));
#3 = DIRECTION('',(1.,0.,0.));
#4 = AXIS2_PLACEMENT_3D('',#1,#2,#3);
#5 = PLANE('',#4);
#6 = CARTESIAN_POINT('',({R!r},0.,0.));
#7 = VERTEX_POINT('',#6);
#8 = CIRCLE('',#4,{R!r});
#9 = EDGE_CURVE('',#7,#7,#8,.T.);
#10 = ORIENTED_EDGE('',*,*,#9,.T.);
#11 = EDGE_LOOP('',(#10));
#12 = FACE_BOUND('',#11,.T.);
#13 = ADVANCED_FACE('{a}',(#12),#5,.F.);
#14 = CYLINDRICAL_SURFACE('',#4,{R!r});
#15 = CARTESIAN_POINT('',({R!r},0.,{L!r}));
#16 = VERTEX_POINT('',#15);
#17 = CARTESIAN_POINT('',(0.,0.,{L!r}));
#18 = AXIS2_PLACEMENT_3D('',#17,#2,#3);
#19 = CIRCLE('',#18,{R!r});
#20 = EDGE_CURVE('',#16,#16,#19,.T.);
#21 = ORIENTED_EDGE('',*,*,#20,.T.);
#22 = EDGE_LOOP('',(#10,#21));
#23 = FACE_BOUND('',#22,.T.);
#24 = ADVANCED_FACE('{w}',(#23),#14,.T.);
#25 = PLANE('',#18);
#26 = EDGE_LOOP('',(#21));
#27 = FACE_BOUND('',#26,.T.);
#28 = ADVANCED_FACE('{b}',(#27),#25,.T.);
ENDSEC;
END-ISO-10303-21;
"""


def fake_swirler_build(params: dict, sets: dict, out_dir, no_cad: bool = False) -> tuple[int, dict]:
    """wb_bridge.py build eşdeğeri: out_dir'e params.json, (CAD) STEP'ler ve results.json yazar; (rc, results)."""
    t0 = time.monotonic()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    p = fake_swirler_coerce({**params, **sets})
    r = fake_swirler_compute(p)
    write_json_atomic(out / "params.json", {"format": "radial-radial-swirler/1",
                                            "units": {"length": "mm", "angle": "deg"}, "params": p})
    ok = not r["errors"]
    files = {"params": "params.json"}
    volumes = {}
    if ok and not no_cad:
        (out / "swirler_cfd.step").write_text(fake_cylinder_step(r["R"], r["L"]), encoding="ascii")
        (out / "swirler_hardware.step").write_text(fake_cylinder_step(r["R"] + p["wall_t"], r["L"],
                                                                      ("hw_front", "hw_body", "hw_back")),
                                                   encoding="ascii")
        files.update({"cfd_step": "swirler_cfd.step", "hardware_step": "swirler_hardware.step"})
        volumes = {"fluid_cfd": math.pi * r["R"] ** 2 * r["L"]}
    labels = {o["key"]: (o["label"], o["unit"]) for o in FAKE_SWIRLER_OUTPUTS}
    res = {"schema": "swirler-wb/1", "ok": ok, "errors": r["errors"], "warnings": r["warnings"] if ok else [],
           "infos": ["sahte swirler modeli"],
           "outputs": {k: {"value": v, "unit": labels.get(k, ("", ""))[1], "label": labels.get(k, (k, ""))[0]}
                       for k, v in r["outputs"].items()},
           "requirements": r["requirements"], "files": files, "volumes": volumes,
           "elapsed_s": time.monotonic() - t0}
    write_json_atomic(out / "results.json", res)
    return (0 if ok else 2), res


from .swirler_design import SwirlerDesignEngine as _SwirlerDesignEngine  # noqa: E402


class FakeSwirlerDesign(_SwirlerDesignEngine):
    """Köprü/OCP gerektirmeyen Swirler Designer (aynı yayın, DP, düzenleme ve özet akışı; model analitik)."""

    title = "Swirler Designer (sahte)"

    def backend_describe(self, settings, log=None) -> dict:
        return fake_swirler_spec()

    def backend_init(self, settings, preset: int, out, log=None) -> None:
        from .swirler_design import write_design
        write_design(out, fake_swirler_preset(preset), {"preset": int(preset)})

    def backend_build(self, ctx, params_file, sets, out_dir, no_cad=False):
        from .swirler_design import read_design
        _delay(ctx)
        _maybe_fail(ctx)
        return fake_swirler_build(read_design(params_file), sets, out_dir, no_cad)

    def validate(self, ctx) -> list[str]:
        return []


# --------------------------------------------------------------------------------------------- OSCAR Private (sahte)
# Aynı analitik model; yalnız engine_id, bağlantı kuralı (OpenFOAM ile karışmaz) ve çıktı adları (solver=oscar_private,
# case.json, summary.json) gerçek OSCAR Private motorlarıyla uyumlu. Gerçek ikili gerekmez.
def _private_accepts(cell_type, src) -> bool:
    from .oscar_private_common import accepts_private
    return accepts_private(cell_type, src)


class FakePrivateSetup(FakeSetup):
    engine_id = "oscar_private_setup"
    title = "OSCAR Private Kurulum (sahte)"

    def accepts(self, src) -> bool:
        return _private_accepts(CellType.SETUP, src)

    @guarded
    def update(self, ctx) -> EngineResult:
        res = FakeSetup.update.__wrapped__(self, ctx) if hasattr(FakeSetup.update, "__wrapped__") else FakeSetup.update(self, ctx)
        if not res.ok:
            return res
        case = Path(res.outputs["case_dir"])
        v = _values(ctx, SETUP_DEFAULTS)
        spec = {"schema": "oscar-private-case/1", "mesh": {"type": "polyMesh", "path": "constant/polyMesh"},
                "boundaries": {"inlet": {"type": "velocity-inlet", "velocity_magnitude": v["boundaries.inlet.velocity"]},
                               "outlet": {"type": "pressure-outlet", "pressure": v["boundaries.outlet.pressure"]},
                               "walls": {"type": "wall"}},
                "control": {"iterations": int(round(v["run.iterations"]))}, "output": {"dir": "results"}}
        cf = write_json_atomic(case / "case.json", spec)
        res.outputs.pop("model", None)                       # OpenFOAM artığı (foamstudio.json) Private sözleşmesinde yok
        try:
            (case / "foamstudio.json").unlink()
        except OSError:
            pass
        res.outputs.update({"solver": "oscar_private", "case_file": str(cf),
                            "boundaries": [{"name": n, "type": b["type"]} for n, b in spec["boundaries"].items()]})
        res.message = "sahte OSCAR Private vakası yazıldı"
        return res


class FakePrivateSolution(FakeSolution):
    engine_id = "oscar_private_solution"
    title = "OSCAR Private Çözüm (sahte)"
    input_types = (CellType.SETUP,)

    def accepts(self, src) -> bool:
        return _private_accepts(CellType.SOLUTION, src)

    @guarded
    def update(self, ctx) -> EngineResult:
        res = FakeSolution.update.__wrapped__(self, ctx) if hasattr(FakeSolution.update, "__wrapped__") else FakeSolution.update(self, ctx)
        if not res.ok:
            return res
        old = Path(res.outputs["log"])
        new = old.with_name("log.oscar_private")
        if old.is_file():
            old.replace(new)
        res.outputs.pop("model", None)                       # OpenFOAM artığı: Private çıktısında 'model' yok
        res.outputs["case_file"] = str(Path(res.outputs["case_dir"]) / "case.json")
        try:
            (Path(res.outputs["case_dir"]) / "foamstudio.json").unlink()
        except OSError:
            pass
        status = "converged" if res.outputs.get("converged") else "max_iterations"
        rdir = Path(res.outputs["case_dir"]) / "results"
        m = res.outputs.get("metrics") or {}
        sj = write_json_atomic(rdir / "summary.json", {"schema": "oscar-private-result/1", "status": status,
                               "converged": bool(res.outputs.get("converged")),
                               "iterations": int(m.get("iterations_done", 0)),
                               "global": {"pressure_drop": m.get("pressure_drop", 0.0),
                                          "inlet_mass_flow": m.get("mass_flow", 0.0)}})
        res.outputs.update({"log": str(new), "solver": "oscar_private", "status": status,
                            "results_dir": str(rdir), "summary": str(sj)})
        return res


class FakePrivateResults(FakeResults):
    engine_id = "oscar_private_results"
    title = "OSCAR Private Sonuçlar (sahte)"

    def accepts(self, src) -> bool:
        return _private_accepts(CellType.RESULTS, src)
