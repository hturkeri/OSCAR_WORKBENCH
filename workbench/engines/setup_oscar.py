"""Kurulum (Setup) hücresi: OSCAR / FoamStudio vaka modeli.

`foamstudio.core.model.CaseModel` + `casewriter.CaseWriter` (Qt'siz) ile vaka yazılır; ağ, üst hücrenin
`constant/polyMesh` dizininden kopyalanır (Fluent .msh ise OpenFOAM `fluent3DMeshToFoam` çalıştırılır).
Arayüz: `GUI/run_foamstudio.py <vaka> --no-launcher` + `DESIGNLOOP_SAVE_TO` (json "oscar-case-model/1").
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from workbench.core import fsutil
from workbench.core.registry import CellType

from .base import (CellEngine, EngineContext, EngineError, EngineResult, IS_WINDOWS, check_cancel, guarded, launch_gui,
                   read_json_atomic, run_process, upstream_output, write_json_atomic)
from . import freestream as fsx
from .foamtools import has_polymesh, patches_of, polymesh_dir
from .oscar_common import (foamstudio_command, foamstudio_env, app_cmd, find_installation, gui_dir, load_foamstudio, native, require_installation,
                           solver_python)

#: parametre anahtarında kullanılabilecek kısa adlar -> BoundaryCondition alanı
BC_ALIASES = {"velocity": "vel_mag", "speed": "vel_mag", "vel": "vel_mag", "pressure": "gauge_pressure",
              "p": "gauge_pressure", "massflow": "mass_flow", "mdot": "mass_flow", "temperature": "temperature",
              "T": "temperature", "turbulence_intensity": "turb_intensity", "intensity": "turb_intensity"}
#: mesher anlamsal yama türü -> FoamStudio bölge türü
ZONE_FROM_HINT = {"inlet": "velocity-inlet", "outlet": "pressure-outlet", "symmetry": "symmetry", "wall": "wall"}
CONSTRAINT_MESH_TYPES = {"empty": "empty", "cyclic": "cyclic", "cyclicAMI": "cyclic", "cyclicACMI": "cyclic",
                         "cyclicSlip": "cyclic", "wedge": "wedge", "processor": "constraint",
                         "processorCyclic": "constraint"}


def _stamp(path) -> list | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return [int(st.st_mtime_ns), int(st.st_size)]


# --------------------------------------------------------------------------------------------- model yolları
def _coerce(old, value):
    if isinstance(old, bool):
        return bool(value) if not isinstance(value, str) else value.lower() in ("1", "true", "yes", "on")
    if isinstance(old, int):
        return int(round(float(value)))
    if isinstance(old, float):
        return float(value)
    if isinstance(old, str):
        return str(value)
    return value


def apply_param(model, key: str, value) -> None:
    """Model alan yolu ile değer ata: 'boundaries.<ad>.<alan|kısa ad>', 'run.iterations', 'general.operating_pressure' ...
    Hata: KeyError / AttributeError."""
    parts = key.split(".")
    if parts[0] in ("boundaries", "bc", "boundary"):
        if len(parts) < 3:
            raise KeyError(key)
        name, fld = ".".join(parts[1:-1]), parts[-1]
        bc = model.boundary(name)
        if bc is None:
            raise KeyError(f"sınır bölgesi yok: {name}")
        attr = BC_ALIASES.get(fld, fld)
        if not hasattr(bc, attr):
            raise AttributeError(f"{name}.{fld}")
        setattr(bc, attr, _coerce(getattr(bc, attr), value))
        return
    obj = model
    for p in parts[:-1]:
        obj = getattr(obj, p)
    if not hasattr(obj, parts[-1]):
        raise AttributeError(key)
    setattr(obj, parts[-1], _coerce(getattr(obj, parts[-1]), value))


def model_parameters(model: dict, outputs_model: dict | None = None) -> list[dict]:
    """CaseModel sözlüğünden Workbench parametre kayıtları."""
    m = model or {}
    if not m.get("boundaries") and outputs_model:
        m = outputs_model
    energy = bool((m.get("models") or {}).get("energy"))
    out = []
    for b in m.get("boundaries", []) or []:
        n, zt = b.get("name"), b.get("zone_type")
        pre = f"boundaries.{n}."
        if zt == "velocity-inlet":
            out.append({"key": pre + "velocity", "name": f"{n}: hız", "value": b.get("vel_mag", 1.0), "unit": "m/s",
                        "direction": "input"})
        elif zt == "mass-flow-inlet":
            out.append({"key": pre + "mass_flow", "name": f"{n}: kütle debisi", "value": b.get("mass_flow", 1.0),
                        "unit": "kg/s", "direction": "input"})
        if zt in ("velocity-inlet", "mass-flow-inlet", "pressure-inlet") and energy:
            out.append({"key": pre + "temperature", "name": f"{n}: sıcaklık", "value": b.get("temperature", 300.0),
                        "unit": "K", "direction": "input"})
        if zt in ("pressure-outlet", "pressure-inlet"):
            out.append({"key": pre + "pressure", "name": f"{n}: basınç (gauge)", "value": b.get("gauge_pressure", 0.0),
                        "unit": "Pa", "direction": "input"})
        if zt in ("velocity-inlet", "mass-flow-inlet"):
            out.append({"key": pre + "turb_intensity", "name": f"{n}: türbülans şiddeti",
                        "value": b.get("turb_intensity", 5.0), "unit": "%", "direction": "input"})
        if zt == "wall" and energy and b.get("thermal_condition") == "temperature":
            out.append({"key": pre + "wall_temperature", "name": f"{n}: duvar sıcaklığı",
                        "value": b.get("wall_temperature", 300.0), "unit": "K", "direction": "input"})
    run = m.get("run") or {}
    out.append({"key": "run.iterations", "name": "İterasyon sayısı", "value": run.get("iterations", 200), "unit": "",
                "direction": "input"})
    return out


# --------------------------------------------------------------------------------------------- yama alanları
def patch_areas(case, mesher_dir, names) -> dict:
    """Kütle debili girişlerin alanı (turbülans başlangıcı için): ikili polyMesh'i mesher'in numpy okuyucusuyla okur."""
    try:
        import sys
        import numpy as np
        d = str(mesher_dir)
        if d not in sys.path:
            sys.path.insert(0, d)
        from pmgui.foam_binary import read_binary_polymesh  # noqa: PLC0415
        m = read_binary_polymesh(str(case))
    except Exception:  # noqa: BLE001
        return {}
    pts, off, conn = m["points"], m["offsets"], m["conn"]
    out = {}
    for p in m["patches"]:
        if p["name"] not in names:
            continue
        a = 0.0
        for f in range(p["startFace"], p["startFace"] + p["nFaces"]):
            v = pts[conn[off[f]:off[f + 1]]]
            c = np.zeros(3)
            for i in range(1, len(v) - 1):
                c += np.cross(v[i] - v[0], v[i + 1] - v[0])
            a += 0.5 * float(np.linalg.norm(c))
        out[p["name"]] = a
    return out


class OscarSetupEngine(CellEngine):
    engine_id = "oscar_setup"
    cell_type = CellType.SETUP
    title = "MiHAD CFD Kurulum"
    input_types = (CellType.MESH, CellType.EXTERNAL_DATA, CellType.SETUP)

    # ------------------------------------------------------------------ sözleşme
    def accepts(self, src) -> bool:
        if src.type in (CellType.MESH, CellType.SETUP):
            return True
        if src.type == CellType.EXTERNAL_DATA:
            o = src.outputs or {}
            return (not o) or any(k in o for k in ("foam_case", "fluent_msh"))
        return False

    def validate(self, ctx) -> list[str]:
        msgs = []
        if not (gui_dir(ctx.settings) / "foamstudio" / "core" / "model.py").is_file():
            msgs.append(f"MiHAD CFD bulunamadı: {gui_dir(ctx.settings)}")
        return msgs

    def available_parameters(self, ctx) -> list[dict]:
        st = ctx.cell.settings or {}
        om = None
        mp = (ctx.cell.outputs or {}).get("model")
        if mp and os.path.isfile(mp):
            om = read_json_atomic(mp)
        out = model_parameters(st.get("model") or {}, om)
        spec = fsx.spec_from_settings(st)
        if spec:
            out.append({"key": "freestream.speed", "name": "Serbest akım hızı", "value": spec["speed"], "unit": "m/s",
                        "direction": "input"})
            out.append({"key": "freestream.aoa_deg", "name": "Hücum açısı α", "value": spec["aoa_deg"], "unit": "deg",
                        "direction": "input"})
        return out

    # ------------------------------------------------------------------ vaka hazırlama
    def _base_model(self, ctx, fs):
        st = ctx.cell.settings or {}
        if st.get("model"):
            return fs.model.CaseModel.from_dict(st["model"])
        _c, mp = upstream_output(ctx, "model", types=(CellType.SETUP,))
        if mp and os.path.isfile(mp):
            return fs.model.CaseModel.load(Path(mp).parent)
        return fs.model.CaseModel()

    def _import_mesh(self, ctx, fs, inst, case: Path, model) -> dict:
        """Üst hücre ağını case/constant/polyMesh içine koyar. Döner: {anlamsal yama türü ipuçları, fluent_types}."""
        _c, foam_case, = upstream_output(ctx, "foam_case")
        c2, fluent = upstream_output(ctx, "fluent_msh")
        hints: dict = {}
        fluent_types: dict = {}
        src_cell = _c
        if foam_case and has_polymesh(foam_case):
            dst = polymesh_dir(case)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(polymesh_dir(foam_case), dst)
            for p in (src_cell.outputs or {}).get("patches", []) or []:
                hints[p["name"]] = p.get("type", "")
            return {"hints": hints, "fluent_types": fluent_types}
        if fluent and os.path.isfile(fluent):
            if inst is None:
                raise EngineError("Fluent ağını okumak için OpenFOAM çalışma zamanı gerekli (fluent3DMeshToFoam).")
            return {"hints": hints, "fluent_types": self._import_fluent(ctx, fs, inst, case, model, fluent, c2)}
        raise EngineError("Üst hücrede ağ yok (foam_case / fluent_msh).")

    def _import_fluent(self, ctx, fs, inst, case: Path, model, msh, src_cell) -> dict:
        """FoamStudio'nun Fluent içe aktarma dizisi: (TGrid sonrası kırpma) -> fluent3DMeshToFoam -> transformPoints -> renumberMesh."""
        import tempfile
        env = inst.environment()
        w = fs.casewriter.CaseWriter(model, case, windows=inst.windows_binaries, version=inst.version)
        w.write_minimal_controldict()
        with tempfile.TemporaryDirectory(prefix="mtagwb-fluent-") as tmp:
            prepared = Path(tmp) / Path(msh).name
            fs.fluentmsh.copy_through_tgrid(msh, prepared)
            info = fs.fluentmsh.scan_fluent_mesh(prepared)
            types = fs.fluentmsh.boundary_types_from_fluent(prepared)
            dim = info.get("dimension")
            if dim == 2:
                raise EngineError("2B Fluent ağları bu motorda desteklenmiyor (MiHAD CFD arayüzünden aktarın).")
            st = ctx.cell.settings or {}
            from_mesher = src_cell is not None and src_cell.type == CellType.MESH
            scale = float(st.get("fluent_scale", 1.0 if from_mesher else 0.001))
            steps = [("fluent3DMeshToFoam", [native(prepared), "-case", native(case)])]
            if abs(scale - 1.0) > 1e-12:
                steps.append(("transformPoints", ["-scale", f"({scale:g} {scale:g} {scale:g})", "-case", native(case)]))
            steps.append(("renumberMesh", ["-overwrite", "-case", native(case)]))
            for app, args in steps:
                if not inst.has_app(app):
                    raise EngineError(f"OpenFOAM aracı bulunamadı: {app}")
                rc = run_process(app_cmd(inst, app, args), cwd=case, env=env, log=ctx.log, cancel=ctx.cancel,
                                 log_file=case / f"log.{app}")
                check_cancel(ctx)
                if rc != 0:
                    raise EngineError(f"{app} başarısız (kod {rc}); bkz. {case / ('log.' + app)}")
        if not has_polymesh(case):
            raise EngineError("Fluent aktarımı polyMesh üretmedi.")
        return types

    def _ensure_boundaries(self, fs, model, mesh_info, hints: dict, fluent_types: dict, log) -> None:
        old = {b.name: b for b in model.boundaries}
        new = []
        for p in mesh_info.patches:
            b = old.get(p.name)
            if b is None:
                zt = (fluent_types.get(p.name) or ZONE_FROM_HINT.get(hints.get(p.name, ""))
                      or fs.model.guess_zone_type(p.name, p.type))
                b = fs.model.BoundaryCondition(p.name, zt, p.type)
            b.mesh_type = p.type
            if p.type in CONSTRAINT_MESH_TYPES:
                b.zone_type = CONSTRAINT_MESH_TYPES[p.type]
            elif b.zone_type in ("empty", "cyclic", "wedge", "constraint"):
                b.zone_type = fs.model.guess_zone_type(p.name, p.type)
            new.append(b)
        gone = [b.name for b in model.boundaries if b.name not in {p.name for p in mesh_info.patches}]
        if gone:
            log("NOT: modelde olup ağda bulunmayan sınır bölgeleri atıldı: " + ", ".join(gone))
        model.boundaries = new
        zones = mesh_info.cell_zones or ["fluid"]
        oldz = {z.name: z for z in model.cell_zones}
        mat = model.materials[0].name
        model.cell_zones = [oldz.get(z) or fs.model.CellZone(z, mat) for z in zones]

    def _non_ortho_methods(self, ctx, model) -> None:
        """Üst ağ hücresinin azami non-ortogonalliğine göre laplasyen düzeltmesini ve non-ortogonal düzeltici sayısını
        ayarlar (OpenFOAM pratiği): 60-70 derece -> 'limited corrected 0.5' + en az 1 düzeltici; 70 derece ve üstü ->
        'limited corrected 0.33' + en az 2 düzeltici. Yalnız güçlendirir: kullanıcının seçtiği daha sıkı ayar ya da
        daha çok düzeltici korunur. Ağ kalite sınırlarını aşmışsa (polyMesher 'valid_limits_exceeded') uyarı yazar."""
        cell, metrics = upstream_output(ctx, "metrics", types=(CellType.MESH,))
        if not isinstance(metrics, dict):
            return
        msg = str((cell.outputs or {}).get("verdict") or "") if cell is not None else ""
        if msg == "valid_limits_exceeded":
            ctx.log("UYARI: ağ geçerli ama kalite sınırlarını aşıyor (polyMesher); çözüm yakınsamayabilir.")
        no = metrics.get("non_orthogonality_max")
        try:
            no = float(no)
        except (TypeError, ValueError):
            return
        me = model.methods
        if no >= 70.0:
            want, ncorr = "limited-0.33", 2
        elif no >= 60.0:
            want, ncorr = "limited-0.5", 1
        else:
            return
        order = ("corrected", "limited-0.5", "limited-0.33", "uncorrected")
        cur = me.non_orthogonal if me.non_orthogonal in order else "corrected"
        changed = []
        if order.index(cur) < order.index(want):
            me.non_orthogonal = want
            changed.append(f"laplasyen düzeltmesi {cur} -> {want}")
        if int(me.n_non_orth_correctors or 0) < ncorr:
            changed.append(f"non-ortogonal düzeltici {int(me.n_non_orth_correctors or 0)} -> {ncorr}")
            me.n_non_orth_correctors = ncorr
        if changed:
            ctx.log(f"Ağ azami non-ortogonalliği {no:.1f} derece: " + ", ".join(changed)
                    + " (ayar: auto_non_ortho)")

    def _auto_reports(self, fs, model) -> None:
        if model.reports:
            return
        ins = [b.name for b in model.boundaries if b.is_inlet]
        outs = [b.name for b in model.boundaries if b.is_outlet]
        R = fs.model.ReportDefinition
        if ins:
            model.reports.append(R(name="p_inlet", kind="surface", operation="area-weighted-average", quantity="p",
                                   surfaces=list(ins), plot=False))
            model.reports.append(R(name="mdot_inlet", kind="surface", operation="mass-flow-rate", quantity="p",
                                   surfaces=list(ins), plot=False))
        if outs:
            model.reports.append(R(name="p_outlet", kind="surface", operation="area-weighted-average", quantity="p",
                                   surfaces=list(outs), plot=False))

    def _adopt_external_model(self, ctx, model_file: Path) -> None:
        """FoamStudio'da (Workbench dışında) kaydedilmiş vaka modelini hücreye al; yoksa vaka yeniden yazılırken
        kullanıcının değişiklikleri (ör. Energy açık -> rhoSimpleFoam) kaybolurdu."""
        cur = _stamp(model_file)
        if cur is None or ctx.cell.settings is None:
            return
        rec = read_json_atomic(ctx.workdir / ".written_stamp.json")
        data = read_json_atomic(model_file)
        if not isinstance(data, dict):
            return
        if rec is not None:
            changed = rec.get("stamp") != cur
        else:   # eski sürümün yazdığı vaka: fizik/çözücü seçimleri hücredekinden farklıysa dışarıda değiştirilmiştir
            mine = (ctx.cell.settings or {}).get("model") or {}
            changed = any(data.get(k) != mine.get(k) for k in ("general", "models", "materials", "methods"))
        if changed:
            ctx.cell.settings["model"] = {k: v for k, v in data.items() if k != "schema"}
            ctx.log("MiHAD CFD'de kaydedilmiş vaka modeli hücreye alındı (Workbench dışındaki değişiklikler korunuyor).")

    def prepare_case(self, ctx, write: bool = True) -> dict:
        """Vakayı <workdir>/case altında (yeniden) kurar. Döner: {"case_dir","solver","model_path","messages":[...]}."""
        fs = load_foamstudio(ctx.settings)
        case = ctx.workdir / "case"
        self._adopt_external_model(ctx, case / fs.model.PROJECT_FILE)
        st = ctx.cell.settings or {}
        inst = find_installation(ctx.settings, fs)
        model = self._base_model(ctx, fs)
        try:
            fsutil.rmtree(case, what="Vaka dizini")
        except fsutil.FileLockedError as exc:
            raise EngineError(f"{exc}. Dizini kullanan programı kapatıp yeniden güncelleyin.") from exc
        case.mkdir(parents=True, exist_ok=True)
        mesh_res = self._import_mesh(ctx, fs, inst, case, model)
        check_cancel(ctx)
        info = fs.polymesh.read_mesh_info(case)
        self._ensure_boundaries(fs, model, info, mesh_res["hints"], mesh_res["fluent_types"], ctx.log)
        spec = fsx.spec_from_settings(st, ctx.params)
        if spec:
            fsx.apply_to_model(model, spec, ctx.log)
        applied = []
        for k, v in (ctx.params or {}).items():
            if fsx.is_own_param(k):
                continue
            try:
                apply_param(model, k, v)
                applied.append(k)
            except (KeyError, AttributeError, ValueError, TypeError) as exc:
                ctx.log(f"UYARI: parametre '{k}' uygulanamadı: {exc}")
        if st.get("auto_non_ortho", True):
            self._non_ortho_methods(ctx, model)
        if st.get("auto_reports", True):
            self._auto_reports(fs, model)
        areas = dict(st.get("patch_areas") or {})
        need = [b.name for b in model.boundaries if b.zone_type == "mass-flow-inlet" and b.name not in areas]
        if need:
            from .base import tool_setting
            areas.update(patch_areas(case, tool_setting(ctx.settings, "mesher_dir"), set(need)))
        writer_cls = fsx.writer_class(fs.casewriter.CaseWriter, spec)
        w = writer_cls(model, case, mesh=info, version=(inst.version if inst else "v2106"),
                                     windows=(inst.windows_binaries if inst else IS_WINDOWS), patch_areas=areas)
        msgs = w.check()
        errs = [t for lv, t in msgs if lv == "error"]
        for lv, t in msgs:
            ctx.log(f"[{lv}] {t}")
        if errs:
            raise EngineError("Vaka hatalı: " + " | ".join(errs))
        if model.models.fgm_on:
            self._prepare_fgm_table(ctx, case, model, w)
        w.initialize_properties_from_inlet()
        w.write_all(write_fields=True)
        fc = st.get("force_coeffs")
        entries = [fsx.force_coeffs_entry(fc, spec, model.fluid.density)] if fc else []
        if fsx.write_functions(case, entries):
            ctx.log("forceCoeffs fonksiyon objesi yazıldı (system/" + fsx.FUNCS_FILE + ")")
        model.last_solver = w.solver
        model.save(case)
        write_json_atomic(ctx.workdir / ".written_stamp.json", {"stamp": _stamp(case / fs.model.PROJECT_FILE)})
        return {"case_dir": str(case), "solver": w.solver, "model_path": str(case / fs.model.PROJECT_FILE),
                "inst": inst, "model": model}

    def _prepare_fgm_table(self, ctx, case: Path, model, w) -> None:
        """FGM vakası: PDF tablosunu çözücü biçimine çevirip constant/fgmTable'a koyar (sprey vakasında taşıyıcı
        termo da). MiHAD CFD arayüzü bunu "Initialize / Calculate" öncesinde yapar; Workbench zinciri arayüzü açmadığı
        için burada yapılır. Hücre ayarı "fgm_python": Cantera/SciPy'li yorumlayıcı (yoksa otomatik aranır)."""
        import subprocess

        from foamstudio.core import fgmlink as fl
        st = ctx.cell.settings or {}
        pdf = fl.resolve(case, model.models.fgm.pdf_dir)
        if not fl.pdf_ready(pdf):
            return                              # w.check() tablosuz vakayı zaten hatayla durdurur
        liquid = w.liquid if model.models.dpm.enabled else ""
        if not fl.needs_prepare(case, pdf, liquid, w.spray):
            return
        engine = fl.engine_dir(st.get("fgm_engine") or None)
        py = [st["fgm_python"]] if st.get("fgm_python") else None
        if py is None:
            py, _info, tried = fl.find_python(None, engine)
            if py is None:
                raise EngineError("FGM tablosu hazırlanamadı: Cantera/SciPy'li Python bulunamadı (denenen: "
                                  + ", ".join(tried) + "). Kurulum hücresi ayarı 'fgm_python' ile verin.")
        prog, args = fl.prepare_cmd(py, engine, pdf, case / "constant", liquid, w.spray)
        log = case / "fgm" / "log.prepare"
        log.parent.mkdir(parents=True, exist_ok=True)
        ctx.log(f"FGM tablosu hazırlanıyor: {pdf} -> constant/fgmTable" + (f" (sıvı {liquid})" if liquid else ""))
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        with open(log, "w", encoding="utf-8") as fh:
            r = subprocess.run([prog] + list(args), cwd=str(engine), stdout=fh, stderr=subprocess.STDOUT, env=env,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0 or not (case / "constant" / "fgmTable").is_file():
            tail = log.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-6:]
            raise EngineError("FGM tablosu hazırlanamadı (fgm/log.prepare): " + " | ".join(tail))
        fl.write_case_table_stamp(case, pdf, liquid, w.spray)
        w._table_loaded = False                 # hazırlanan kopya okunsun

    # ------------------------------------------------------------------ güncelle
    @guarded
    def update(self, ctx) -> EngineResult:
        r = self.prepare_case(ctx)
        outputs = {"case_dir": r["case_dir"], "solver": r["solver"], "model": r["model_path"],
                   "metrics": {}}
        return EngineResult(True, outputs=outputs, message=f"vaka yazıldı ({r['solver']})")

    # ------------------------------------------------------------------ düzenle
    def save_path(self, ctx) -> Path:
        return ctx.workdir / "edit_save.json"

    def edit(self, ctx):
        r = self.prepare_case(ctx)          # EngineError -> arayüzde anlaşılır ileti
        self.save_path(ctx).unlink(missing_ok=True)
        env = foamstudio_env(ctx.settings, r["inst"])
        env["DESIGNLOOP_SAVE_TO"] = str(self.save_path(ctx))
        cmd = foamstudio_command(ctx.settings, r["case_dir"])
        # FoamStudio'da normal "Save" ile kaydedilen model de alınsın: foamstudio.json'un damgası saklanır
        model_file = Path(r["model_path"])
        write_json_atomic(ctx.workdir / ".edit_stamp.json", {"model": str(model_file), "stamp": _stamp(model_file)})
        ctx.log("> " + " ".join(cmd) + f"   (DESIGNLOOP_SAVE_TO={self.save_path(ctx)})")
        return launch_gui(cmd, env=env, cwd=gui_dir(ctx.settings))

    def collect_edit(self, ctx):
        data = read_json_atomic(self.save_path(ctx))
        if not data or not isinstance(data.get("model"), dict):
            # "Save for designLoop" kullanılmadı: FoamStudio'nun kendi kaydı (foamstudio.json) değiştiyse onu al
            st = read_json_atomic(ctx.workdir / ".edit_stamp.json") or {}
            mf = Path(st.get("model") or (ctx.workdir / "case" / "foamstudio.json"))
            if st and _stamp(mf) and _stamp(mf) != st.get("stamp"):
                model = read_json_atomic(mf)
                if isinstance(model, dict):
                    ctx.log("MiHAD CFD'de kaydedilen vaka modeli alındı (foamstudio.json).")
                    return {"model": {k: v for k, v in model.items() if k != "schema"}, "solver": ""}
            return None
        fmt = str(data.get("format", ""))
        if fmt and not fmt.startswith("oscar-case-model/"):
            return None
        return {"model": data["model"], "solver": data.get("solver", ""), "edited_case_dir": data.get("case_dir", ""),
                "saved": data.get("saved", "")}
