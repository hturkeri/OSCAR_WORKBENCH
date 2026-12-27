"""Sonuçlar (Results) hücresi: OSCAR vakasının `postProcessing/` çıktılarından çıkış parametreleri.

FoamStudio'nun rapor tanımları (`foamstudio.json` -> `reports`) `casewriter.function_objects` ile `surfaceFieldValue` /
`volFieldValue` / `forces` fonksiyon objelerine dönüşür; çıktıları `postProcessing/<fo>/<başlangıç zamanı>/<dosya>.dat`
içindedir (ilk sütun zaman). Görüntü değeri FoamStudio'nun `_report_display_value` kuralıyla verilir (kütle debisi: içeri
pozitif; sıkıştırılamaz akışta kinematik basınç x yoğunluk).
"""
from __future__ import annotations

import csv
import glob
import math
import os
import re
import shutil
from pathlib import Path

from workbench.core.registry import CellType

from .base import (CellEngine, EngineContext, EngineError, EngineResult, find_exe, guarded, launch_gui, num,
                   read_json_atomic, tool_setting, upstream_output)
from .geometry_persistcad import eval_expr
from .oscar_common import foamstudio_command, foamstudio_env, gui_dir, solver_python

DAT_FILES = {"surfaceFieldValue": "surfaceFieldValue.dat", "volFieldValue": "volFieldValue.dat"}
DEFAULT_DERIVED = {"pressure_drop": ("p_inlet", "p_outlet")}


def fo_names(rep: dict) -> list[tuple[str, str | None]]:
    """casewriter.CaseWriter.fo_names ile aynı: [(fonksiyon objesi adı, yüzey)]."""
    safe = re.sub(r"\W", "_", rep["name"])
    surfaces = rep.get("surfaces") or []
    kind = rep.get("kind", "surface")
    if kind in ("force", "volume") or len(surfaces) <= 1:
        return [(safe, surfaces[0] if kind == "surface" and surfaces else None)]
    return [(f"{safe}__{s.replace(':', '_')}", s) for s in surfaces]


def fo_dir(case: Path, fo: str) -> Path:
    """postProcessing/<fo>; çok bölgeli (CHT) vakada OpenFOAM postProcessing/<bölge>/<fo> altına yazar."""
    root = Path(case) / "postProcessing"
    if (root / fo).is_dir():
        return root / fo
    return next((d for d in sorted(root.glob(f"*/{glob.escape(fo)}")) if d.is_dir()), root / fo)


def _time_dirs(fo_dir: Path) -> list[Path]:
    out = []
    if fo_dir.is_dir():
        for d in fo_dir.iterdir():
            try:
                float(d.name)
            except ValueError:
                continue
            if d.is_dir():
                out.append(d)
    return sorted(out, key=lambda d: float(d.name))


def parse_dat_last(path: Path) -> list[float] | None:
    """Fonksiyon objesi .dat dosyasının son veri satırı (parantezler açılır): [zaman, değer...]."""
    last = None
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                s = line.strip()
                if not s or s.startswith("#"):
                    continue
                toks = s.replace("(", " ").replace(")", " ").split()
                try:
                    last = [float(t) for t in toks]
                except ValueError:
                    continue
    except OSError:
        return None
    return last


def read_fo_value(case: Path, fo: str, fname: str | None = None, kind_files: tuple = ()) -> list[float] | None:
    """postProcessing/<fo>/<en son zaman>/<dosya>.dat son satırı, zaman sütunu atılmış."""
    root = fo_dir(case, fo)
    for d in reversed(_time_dirs(root)):
        names = [fname] if fname else list(kind_files) or sorted(p.name for p in d.glob("*.dat"))
        for n in names:
            p = d / n
            if p.is_file():
                row = parse_dat_last(p)
                if row and len(row) > 1:
                    return row[1:]
    return None


def read_fo_header(case: Path, fo: str, fname: str) -> list[str]:
    """postProcessing/<fo>/<en son zaman>/<dosya> sütun başlıkları (son '#' satırı; ilk sütun 'Time')."""
    root = fo_dir(case, fo)
    for d in reversed(_time_dirs(root)):
        p = d / fname
        if not p.is_file():
            continue
        hdr: list[str] = []
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    s = line.strip()
                    if not s.startswith("#"):
                        break
                    toks = s[1:].replace("\t", " ").split()
                    if toks and toks[0] == "Time":
                        hdr = toks
        except OSError:
            return []
        return hdr
    return []


def display_value(rep: dict, vals: list[float], model: dict, incompressible: bool, vof: bool = False) -> float:
    """FoamStudio mainwindow._report_display_value."""
    density = _density(model)
    if rep.get("kind") == "force":
        d = rep.get("direction") or [1.0, 0.0, 0.0]
        n = math.sqrt(sum(c * c for c in d))
        d = [c / n for c in d] if n > 0 else d
        return float(sum(a * b for a, b in zip(vals[:3], d)))
    v = math.sqrt(sum(x * x for x in vals)) if len(vals) > 1 else float(vals[0])
    if rep.get("operation") == "mass-flow-rate":
        return -v * (density if incompressible else 1.0)
    if rep.get("quantity") == "p" and rep.get("operation") not in ("integral",):
        if incompressible:
            return v * density
        if vof:                                 # interFoam basıncı zaten göreli (gauge), Pa
            return v
        return v - float((model.get("general") or {}).get("operating_pressure", 101325.0))
    return v


def _density(model: dict) -> float:
    mats = model.get("materials") or [{}]
    zones = model.get("cell_zones") or [{}]
    want = zones[0].get("material") if zones else None
    for m in mats:
        if m.get("name") == want:
            return float(m.get("density", 1.225))
    return float(mats[0].get("density", 1.225))


def collect_metrics(case: Path, model: dict, solver: str, extract: list | None = None, log=lambda s: None) -> dict:
    vof = solver == "interFoam"
    incompressible = not vof and (solver in ("simpleFoam", "pimpleFoam") or
        not (model.get("models") or {}).get("energy") and (model.get("general") or {}).get("solver_type") != "density-based")
    out: dict = {}
    for rep in model.get("reports", []) or []:
        kind = rep.get("kind", "surface")
        files = ("force.dat",) if kind == "force" else (("volFieldValue.dat",) if kind == "volume"
                                                       else ("surfaceFieldValue.dat",))
        pieces = []
        for fo, surf in fo_names(rep):
            vals = read_fo_value(case, fo, kind_files=files)
            if vals is None:
                log(f"UYARI: rapor '{rep['name']}' için postProcessing/{fo} verisi yok")
                continue
            pieces.append((fo, display_value(rep, vals, model, incompressible, vof)))
        if len(pieces) == 1:
            out[re.sub(r"\W", "_", rep["name"])] = pieces[0][1]
        else:
            for fo, v in pieces:
                out[fo] = v
    for ex in extract or []:
        vals = read_fo_value(case, ex["fo"], ex.get("file"))
        col = int(ex.get("column", 1)) - 1
        if ex.get("name") and ex.get("file"):       # sütun başlık adıyla (ör. forceCoeffs coefficient.dat: Cl, CmPitch)
            hdr = read_fo_header(case, ex["fo"], ex["file"])
            col = hdr.index(ex["name"]) - 1 if ex["name"] in hdr else -1
        if vals and 0 <= col < len(vals):
            out[ex["key"]] = vals[col]
        else:
            log(f"UYARI: '{ex.get('key')}' çıkarılamadı ({ex.get('fo')})")
    if not out and (case / "postProcessing").is_dir():     # tanımlı rapor yok: bulunan her yüzey/hacim çıktısı
        for fo_dir in sorted((case / "postProcessing").iterdir()):
            vals = read_fo_value(case, fo_dir.name)
            if vals:
                out[re.sub(r"\W", "_", fo_dir.name)] = vals[0]
    for name, (a, b) in DEFAULT_DERIVED.items():
        if a in out and b in out:
            out[name] = out[a] - out[b]
    return out


def apply_derived(metrics: dict, derived: dict | None) -> None:
    for k, expr in (derived or {}).items():
        try:
            metrics[k] = eval_expr(str(expr), metrics)
        except ValueError:
            pass


class OscarResultsEngine(CellEngine):
    engine_id = "oscar_results"
    cell_type = CellType.RESULTS
    title = "MiHAD CFD Sonuçlar"
    input_types = (CellType.SOLUTION, CellType.RESULTS)

    def accepts(self, src) -> bool:
        return src.type in (CellType.SOLUTION, CellType.RESULTS)

    def available_parameters(self, ctx) -> list[dict]:
        m = (ctx.cell.outputs or {}).get("metrics", {}) or {}
        names = dict.fromkeys(m)
        _c, case = upstream_output(ctx, "case_dir", types=(CellType.SOLUTION,))
        if case:
            model = read_json_atomic(Path(case) / "foamstudio.json") or {}
            for rep in model.get("reports", []) or []:
                for fo, _s in fo_names(rep):
                    names.setdefault(re.sub(r"\W", "_", rep["name"]) if len(fo_names(rep)) == 1 else fo, None)
            if "p_inlet" in names and "p_outlet" in names:
                names.setdefault("pressure_drop", None)
        out = [{"key": k, "name": k, "value": m.get(k, 0.0), "unit": self._unit(k), "direction": "output"}
               for k in names]
        return out

    @staticmethod
    def _unit(key: str) -> str:
        k = key.lower()
        if k.startswith("p_") or k == "pressure_drop" or k.startswith("dp"):
            return "Pa"
        if "mdot" in k or "mass_flow" in k:
            return "kg/s"
        return ""

    # ------------------------------------------------------------------ güncelle
    @guarded
    def update(self, ctx) -> EngineResult:
        st = ctx.cell.settings or {}
        sol, case = upstream_output(ctx, "case_dir", types=(CellType.SOLUTION,))
        metrics: dict = {}
        outputs: dict = {}
        solver = ""
        if case:
            case = Path(case)
            model = read_json_atomic(case / "foamstudio.json")
            if model is None:
                raise EngineError(f"foamstudio.json okunamadı: {case}")
            solver = (sol.outputs or {}).get("solver", "") or model.get("last_solver", "")
            metrics = collect_metrics(case, model, solver, st.get("extract"), ctx.log)
            apply_derived(metrics, st.get("derived"))
            ctx.workdir.mkdir(parents=True, exist_ok=True)
            foam = case / f"{case.name}.foam"
            try:
                foam.touch()
            except OSError:
                pass
            outputs.update({"case_dir": str(case), "foam_file": str(foam), "solver": solver})
            if not metrics:
                ctx.log("UYARI: postProcessing çıktısı bulunamadı; çıkış parametresi yok.")
        others = [c for c in (ctx.inputs or []) if c.type == CellType.RESULTS and (c.outputs or {}).get("metrics")]
        if not case and not others:
            raise EngineError("Üst hücrede çözüm ya da karşılaştırılacak sonuç yok.")
        ctx.workdir.mkdir(parents=True, exist_ok=True)
        if metrics:
            rp = ctx.workdir / "report.csv"
            with open(rp, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["key", "value"])
                for k, v in metrics.items():
                    w.writerow([k, repr(v)])
            outputs["report_csv"] = str(rp)
        if others:
            rows = {ctx.cell.uid: metrics} if metrics else {}
            for c in others:
                rows[c.uid] = c.outputs["metrics"]
            cp = ctx.workdir / "comparison.csv"
            keys = sorted({k for r in rows.values() for k in r})
            with open(cp, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["cell", *keys])
                for uid, r in rows.items():
                    w.writerow([uid, *[repr(r[k]) if k in r else "" for k in keys]])
            outputs["comparison_csv"] = str(cp)
            ctx.log(f"Karşılaştırma tablosu: {cp} ({len(rows)} satır, {len(keys)} sütun)")
        outputs["metrics"] = dict(metrics)
        return EngineResult(True, outputs=outputs, out_params=dict(metrics),
                            message=", ".join(f"{k}={v:.6g}" for k, v in list(metrics.items())[:4]) or "karşılaştırma")

    # ------------------------------------------------------------------ görüntüleyici
    def find_paraview(self, ctx) -> str | None:
        p = tool_setting(ctx.settings, "paraview_exe")
        if p and os.path.isfile(p):
            return p
        w = shutil.which("paraview")
        if w:
            return w
        hits = glob.glob(r"C:\Program Files\ParaView*\bin\paraview.exe") + glob.glob(
            r"C:\Program Files (x86)\ParaView*\bin\paraview.exe")
        return sorted(hits)[-1] if hits else None

    def viewer_command(self, ctx) -> list | None:
        outs = ctx.cell.outputs or {}
        case = outs.get("case_dir") or upstream_output(ctx, "case_dir")[1]
        if not case:
            return None
        viewer = (ctx.cell.settings or {}).get("viewer", "foamstudio")
        if viewer == "paraview":
            pv = self.find_paraview(ctx)
            foam = outs.get("foam_file") or str(Path(case) / f"{Path(case).name}.foam")
            if pv:
                Path(foam).touch()
                return [pv, foam]
            ctx.log("ParaView bulunamadı; MiHAD CFD açılıyor.")
        return foamstudio_command(ctx.settings, case)

    def open_results(self, ctx) -> None:
        cmd = self.viewer_command(ctx)
        if not cmd:
            ctx.log("Sonuç dizini yok; önce hücreyi güncelleyin.")
            return None
        ctx.log("> " + " ".join(cmd))
        launch_gui(cmd, env=foamstudio_env(ctx.settings),
                   cwd=gui_dir(ctx.settings) if "run_foamstudio" in " ".join(cmd) else None)
        return None
