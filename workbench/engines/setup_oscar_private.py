"""Kurulum (Setup) hücresi: OSCAR Private — FoamStudio vaka modeli (İP-F4).

OSCAR Private sistemleri OSCAR'ın GUI'si FoamStudio'yu birebir kullanır: Kurulum, OSCAR Kurulum motorunun
(`setup_oscar.OscarSetupEngine`) alt sınıfıdır; FoamStudio modülleri ve arayüz komutu OSCAR Private'a ait kopyadan
(`<oscar_private_dir>/GUI`, varsayılan bilesenler/oscar_private/GUI) yüklenir. OpenFOAM kurulumu GEREKMEZ (CaseWriter'a
sürüm/platform varsayılanı verilir). Akış:

  ağ (üst hücre foam_case | üst Private Kurulum vakası) -> case/constant/polyMesh
  -> FoamStudio modeli (hücre ayarı `model` | üst Kurulum modeli | varsayılan; eski projelerde `case` -> model çevirisi)
  -> `oscar_private_foamstudio.translate` (hatalar EngineError, FoamStudio alan yoluyla; uyarılar günlüğe)
  -> CaseWriter ile case/ (0/, constant/, system/) + foamstudio.json -> case/case.json -> `oscar_private case.json --check`.

Düzenle: FoamStudio kopyası (`run_foamstudio.py <vaka> --no-launcher`, `DESIGNLOOP_SAVE_TO`); kayıt OSCAR ile aynı
("oscar-case-model/1" -> hücre ayarı `model`). Fluent .msh girişi desteklenmez (OSCAR Private polyMesh okur).
Eski özel düzenleyici (workbench/ui/oscar_private_setup.py + engines/oscar_private_setup_model.py) bu motora bağlı değildir.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
from pathlib import Path

from workbench.core import fsutil
from workbench.core.registry import CellType

from .base import (IS_WINDOWS, EngineError, EngineResult, check_cancel, guarded, launch_gui, read_json_atomic, run_process,
                   upstream_output, write_json_atomic)
try:                                    # serbest akım eklentisi (OSCAR tarafı) olmayan sürümlerde de çalışsın
    from . import freestream as fsx
except ImportError:                     # pragma: no cover
    fsx = None
from .foamtools import has_polymesh, polymesh_dir, read_counts
from .oscar_private_common import (CASE_FILE, SOLVER_NAME, _deep_merge, accepts_private, boundary_summary,
                                   cells_from_check_output, count_cells_from_mesh, guess_zone, last_error_line,
                                   load_private_foamstudio, private_foamstudio_command, private_foamstudio_env,
                                   private_gui_dir, solver_exe, solver_missing_message)
from .oscar_private_foamstudio import translate
from .setup_oscar import OscarSetupEngine, _stamp, apply_param, patch_areas

#: CaseWriter'a verilen OpenFOAM sürümü (kurulum aranmaz; FoamStudio'nun varsayılanı)
DEFAULT_FOAM_VERSION = "v2106"

#: eski (oscar-private-case) parametre anahtarı sonekleri -> FoamStudio BoundaryCondition alanı
_LEGACY_BC_PARAM = {"velocity_magnitude": "vel_mag", "vel_mag": "vel_mag", "gauge_pressure": "gauge_pressure",
                    "t_inf": "free_stream_temperature", "free_stream_temperature": "free_stream_temperature",
                    "heat_flux": "heat_flux", "htc": "htc", "wall_temperature": "wall_temperature"}
_FLUID_PARAM = {"rho": "density", "mu": "mu", "cp": "cp", "k": "k", "density": "density"}


def _issue_text(issues) -> str:
    return " | ".join(f"{p}: {m}" for _lv, p, m in issues)


# --------------------------------------------------------------------------------------------- eski vaka -> FoamStudio modeli
_BC_TYPE = {"velocity-inlet": "velocity-inlet", "inlet": "velocity-inlet", "mass-flow-inlet": "mass-flow-inlet",
            "pressure-outlet": "pressure-outlet", "outlet": "pressure-outlet", "pressure": "pressure-outlet",
            "opening": "pressure-outlet", "pressure-inlet": "pressure-outlet", "wall": "wall", "symmetry": "symmetry",
            "symmetryplane": "symmetry", "empty": "empty"}
_ZONE_TYPE = {"inlet": "velocity-inlet", "outlet": "pressure-outlet", "wall": "wall", "symmetry": "symmetry",
              "empty": "empty"}


def _num(v):
    if isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and abs(f) != float("inf") else None


def legacy_case_to_model(case: dict, patches=(), hints: dict | None = None) -> tuple[dict, list[str]]:
    """Eski Private Kurulum hücre ayarı `case` (oscar-private-case bölümleri) -> FoamStudio model sözlüğü (foamstudio.json
    biçimi, eksik alanlar FoamStudio varsayılanı). patches: [(ad, polyMesh tipi)]; hints: {ad: mesher türü}.
    Döner: (model, notlar) — notlar çevrilemeyen / yaklaşık çevrilen girdiler."""
    case = case if isinstance(case, dict) else {}
    notes: list[str] = []
    hints = hints or {}
    ph = case.get("physics") or {}
    energy = bool(ph.get("energy", False))
    turb = str(ph.get("turbulence") or "laminar")      # eski varsayılan: laminer
    if turb in ("k-omega-sst", "kOmegaSST", "sst", "k-omega"):
        viscous = {"model": "k-omega", "kw_variant": "sst"}
    elif turb in ("k-epsilon", "realizable-k-epsilon"):
        viscous = {"model": "k-epsilon", "ke_variant": "realizable" if turb.startswith("realizable") else "standard"}
    else:
        if turb != "laminar":
            notes.append(f"physics.turbulence '{turb}' tanınmadı; laminer alındı")
        viscous = {"model": "laminar"}
    tb = case.get("turbulence") or {}
    if _num(tb.get("prt")) is not None:
        viscous["prt"] = _num(tb["prt"])
    wf = tb.get("wall_function")
    if viscous["model"] == "k-epsilon" and tb.get("wall_treatment") == "enhanced-wall-treatment":
        viscous["near_wall"] = "enhanced"
    elif tb.get("omega_wall") == "menter":
        viscous["near_wall"] = "low-re"
    elif wf in ("standard", "spalding"):
        viscous["near_wall"] = wf
    if ph.get("flow") is False:
        notes.append("physics.flow=false (yalnız ısı iletimi) MiHAD CFD modelinde yok; akış çözülecek")
    fl = case.get("fluid") or {}
    mat = {"name": "air", "kind": "fluid", "density_method": "constant", "viscosity_method": "constant"}
    for src, dst in (("rho", "density"), ("mu", "mu"), ("cp", "cp"), ("k", "k")):
        v = _num(fl.get(src))
        if v is not None:
            mat[dst] = v
    for k in fl:
        if k not in ("rho", "mu", "cp", "k"):
            notes.append(f"fluid.{k} MiHAD CFD malzemesine çevrilemedi")
    model: dict = {"general": {"solver_type": "pressure-based", "time": "steady"},
                   "models": {"energy": energy, "viscous": viscous}, "materials": [mat],
                   "cell_zones": [{"name": "fluid", "material": "air"}],
                   "methods": {"gradient": "least-squares"}}
    if energy and _num(ph.get("heat_source")):
        model["cell_zones"][0].update(energy_source=_num(ph["heat_source"]), source_enabled=True)

    # sınırlar
    bcs_in = case.get("boundaries") if isinstance(case.get("boundaries"), dict) else {}
    ptypes = {str(n): str(t or "patch") for n, t in (patches or [])}
    names = list(ptypes) or [n for n in bcs_in if n != "default"]
    bcs = []
    for n in names:
        b = bcs_in.get(n) if isinstance(bcs_in.get(n), dict) else {}
        ft = ptypes.get(n, "patch")
        raw_t = str(b.get("type") or "").strip().lower()
        t = _BC_TYPE.get(raw_t)
        if raw_t and t is None:
            notes.append(f"boundaries.{n}.type '{b.get('type')}' tanınmadı; ad/ağ tipinden tahmin edildi")
        if raw_t == "pressure-inlet":
            notes.append(f"boundaries.{n}: pressure-inlet eski sürümde basınç çıkışı gibi çözülüyordu; pressure-outlet alındı")
        if t is None:
            z = guess_zone(n, hints.get(n, ""), ft)
            if z is None:
                continue                                   # FoamStudio ağdan tahmin eder (_ensure_boundaries)
            t = _ZONE_TYPE[z]
        bc: dict = {"name": n, "zone_type": t, "mesh_type": ft}
        if t == "velocity-inlet":
            vec = b.get("velocity")
            if isinstance(vec, (list, tuple)) and len(vec) >= 3 and all(_num(x) is not None for x in vec[:3]):
                bc.update(vel_spec="components", vel_vec=[_num(x) for x in vec[:3]])
            elif _num(b.get("velocity_magnitude")) is not None:
                bc.update(vel_spec="magnitude-normal", vel_mag=abs(_num(b["velocity_magnitude"])))
            else:
                notes.append(f"boundaries.{n}: giriş hızı tanımsızdı; MiHAD CFD varsayılanı (1 m/s) alındı")
        elif t == "mass-flow-inlet":
            if _num(b.get("mass_flow")) is not None:
                bc["mass_flow"] = _num(b["mass_flow"])
            else:
                notes.append(f"boundaries.{n}: kütle debisi tanımsızdı; MiHAD CFD varsayılanı (1 kg/s) alındı")
        elif t == "pressure-outlet":
            if _num(b.get("pressure")) is not None:
                bc["gauge_pressure"] = _num(b["pressure"])
        elif t == "wall":
            th = str(b.get("thermal") or "adiabatic")
            if th == "temperature":
                bc.update(thermal_condition="temperature", wall_temperature=_num(b.get("wall_temperature")) or 300.0)
            elif th == "heat-flux":
                bc.update(thermal_condition="heat-flux", heat_flux=_num(b.get("heat_flux")) or 0.0)
            elif th == "convection":
                bc.update(thermal_condition="convection", htc=_num(b.get("htc")) or 10.0,
                          free_stream_temperature=_num(b.get("free_stream_temperature", b.get("t_inf"))) or 300.0)
            else:
                bc.update(thermal_condition="heat-flux", heat_flux=0.0)
            wv = b.get("wall_velocity")
            if isinstance(wv, (list, tuple)) and len(wv) >= 3 and any(_num(x) for x in wv[:3]):
                bc.update(wall_motion="moving", wall_velocity=[_num(x) or 0.0 for x in wv[:3]])
        if t in ("velocity-inlet", "mass-flow-inlet", "pressure-outlet"):
            if _num(b.get("temperature")) is not None:
                bc["temperature"] = _num(b["temperature"])
            if _num(b.get("turb_intensity")) is not None:
                bc["turb_intensity"] = _num(b["turb_intensity"])
            if _num(b.get("length_scale")) is not None:
                bc.update(turb_spec="intensity-length-scale", turb_length_scale=_num(b["length_scale"]))
            elif _num(b.get("hydraulic_diameter")) is not None:
                bc.update(turb_spec="intensity-hydraulic-diameter", hydraulic_diameter=_num(b["hydraulic_diameter"]))
            elif _num(b.get("viscosity_ratio")) is not None:
                bc.update(turb_spec="intensity-viscosity-ratio", turb_viscosity_ratio=_num(b["viscosity_ratio"]))
            elif _num(b.get("k_value")) is not None and _num(b.get("omega_value")) is not None:
                bc.update(turb_spec="values", k_value=_num(b["k_value"]), omega_value=_num(b["omega_value"]))
        bcs.append(bc)
    for n in bcs_in:
        if n != "default" and ptypes and n not in ptypes:
            notes.append(f"boundaries.{n} ağda yok; atlandı")
    if isinstance(bcs_in.get("default"), dict):
        notes.append("boundaries.default (varsayılan sınır) MiHAD CFD'de yok; tanımsız yamalar ad/ağ tipinden tahmin edilir")
    model["boundaries"] = bcs

    # sayısal yöntemler / kontrol
    nu = case.get("numerics") or {}
    conv = {"upwind": "first-order-upwind", "linearUpwind": "second-order-upwind"}.get(str(nu.get("convection") or ""))
    if conv:
        model["methods"].update(momentum=conv, energy=conv)
    elif nu.get("convection"):
        notes.append(f"numerics.convection '{nu.get('convection')}' tanınmadı")
    if "limit_gradients" in nu:
        model["methods"]["gradient_limiter"] = "cell-limited" if nu.get("limit_gradients") else "none"
    if _num(nu.get("non_orth_correctors")) is not None:
        model["methods"]["n_non_orth_correctors"] = int(_num(nu["non_orth_correctors"]))
    rl = nu.get("relax") or {}
    ctl: dict = {}
    for src, dst in (("p", "urf_pressure"), ("U", "urf_momentum"), ("turbulence", "urf_turbulence"), ("T", "urf_energy")):
        if _num(rl.get(src)) is not None:
            ctl[dst] = _num(rl[src])
    if nu.get("pressure_solver") in ("GAMG", "PCG"):
        ctl["p_solver"] = nu["pressure_solver"]
    if _num(nu.get("p_rel_tol")) is not None:
        ctl["p_rel_tol"] = _num(nu["p_rel_tol"])
    if ctl:
        model["controls"] = ctl
    co = case.get("control") or {}
    run: dict = {}
    if _num(co.get("iterations")) is not None:
        run["iterations"] = max(1, int(round(_num(co["iterations"]))))
    if _num(co.get("log_interval")) is not None:
        run["reporting_interval"] = max(1, int(round(_num(co["log_interval"]))))
    if run:
        model["run"] = run
    tol = co.get("tolerance") or {}
    crit: dict = {}
    if _num(tol.get("p")) is not None:
        crit["continuity"] = _num(tol["p"])
    if _num(tol.get("U")) is not None:
        crit.update({"x-velocity": _num(tol["U"]), "y-velocity": _num(tol["U"]), "z-velocity": _num(tol["U"])})
    if _num(tol.get("T")) is not None:
        crit["energy"] = _num(tol["T"])
    if _num(tol.get("turbulence")) is not None:
        crit.update(k=_num(tol["turbulence"]), omega=_num(tol["turbulence"]))
    if crit:
        model["residuals"] = {"criteria": crit}
    if tol.get("continuity") is not None:
        notes.append("control.tolerance.continuity MiHAD CFD modelinde yok; hücre ayarı 'continuity_tolerance' kullanın")
    ini = case.get("initial") or {}
    init: dict = {}
    v = ini.get("velocity")
    if isinstance(v, (list, tuple)) and len(v) >= 3 and all(_num(x) is not None for x in v[:3]):
        init["velocity"] = [_num(x) for x in v[:3]]
    for src, dst in (("pressure", "gauge_pressure"), ("temperature", "temperature"), ("k", "k"), ("omega", "omega")):
        if _num(ini.get(src)) is not None:
            init[dst] = _num(ini[src])
    if init:
        model["init"] = init
    known = {"schema", "mesh", "output", "physics", "fluid", "boundaries", "numerics", "control", "initial", "turbulence"}
    for k in case:
        if k not in known:
            notes.append(f"'{k}' bölümü çevrilemedi")
    if _num((case.get("mesh") or {}).get("scale")) not in (None, 1.0):
        notes.append("mesh.scale MiHAD CFD modelinde yok; hücre ayarı 'mesh_scale' kullanın")
    return model, notes


class OscarPrivateSetupEngine(OscarSetupEngine):
    engine_id = "oscar_private_setup"
    cell_type = CellType.SETUP
    title = "OSCAR Private Kurulum"
    input_types = (CellType.MESH, CellType.EXTERNAL_DATA, CellType.SETUP)

    # ------------------------------------------------------------------ sözleşme (OpenFOAM ile karışma yok)
    def accepts(self, src) -> bool:
        return accepts_private(CellType.SETUP, src)

    def validate(self, ctx) -> list[str]:
        msgs = []
        gui = private_gui_dir(ctx.settings)
        if not (gui / "foamstudio" / "core" / "model.py").is_file():
            msgs.append(f"OSCAR Private MiHAD CFD kopyası bulunamadı: {gui}")
        exe = solver_exe(ctx.settings)
        if not os.path.isfile(exe):
            msgs.append(solver_missing_message(exe))
        foam, _hints = self._mesh_source(ctx)
        if not foam:
            _c, fl = upstream_output(ctx, "fluent_msh")
            msgs.append(self._fluent_message() if fl else "Üst hücrede ağ yok (foam_case / polyMesh).")
        return msgs

    # ------------------------------------------------------------------ ağ
    @staticmethod
    def _fluent_message() -> str:
        return ("OSCAR Private Fluent .msh ağını okumaz: polyMesh (foam_case) veren bir Ağ hücresi bağlayın "
                "(Fluent ağını MiHAD CFD Kurulum ile aktarabilirsiniz).")

    def _mesh_source(self, ctx):
        """(polyMesh'li vaka kökü | None, yama ipuçları {ad: mesher türü})."""
        c, foam = upstream_output(ctx, "foam_case")
        if foam and has_polymesh(foam):
            return foam, {p["name"]: p.get("type", "") for p in (c.outputs or {}).get("patches", []) or []}
        sc, scase = upstream_output(ctx, "case_dir", types=(CellType.SETUP,))
        if sc is not None and scase and has_polymesh(scase):
            return scase, {p["name"]: p.get("type", "") for p in (sc.outputs or {}).get("patches", []) or []}
        return None, {}

    def _import_mesh(self, ctx, fs, inst, case: Path, model) -> dict:
        foam, hints = self._mesh_source(ctx)
        if not foam:
            _c, fl = upstream_output(ctx, "fluent_msh")
            raise EngineError(self._fluent_message() if fl else "Üst hücrede ağ yok (foam_case / polyMesh).")
        dst = polymesh_dir(case)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(polymesh_dir(foam), dst)
        return {"hints": hints, "fluent_types": {}}

    # ------------------------------------------------------------------ model
    def _migrate_legacy(self, ctx, info, hints) -> None:
        """Eski proje: hücre ayarında `case` var, `model` yok -> bir kerelik FoamStudio modeline çeviri (ayar `model`a yazılır;
        `case` silinmez, artık kullanılmaz). Üst Kurulum eski sürümse (yalnız case.json) onun vakası taban olur."""
        ctx.legacy_base_model = None
        st = ctx.cell.settings
        if st is None or st.get("model"):
            return
        base = None
        _uc, mp = upstream_output(ctx, "model", types=(CellType.SETUP,))
        if not (mp and os.path.isfile(mp)):            # eski sürüm üst Private Kurulum: yalnız case.json
            _sc, cf = upstream_output(ctx, "case_file", types=(CellType.SETUP,))
            base = read_json_atomic(cf) if cf and os.path.isfile(cf) else None
            base = {k: v for k, v in base.items() if k not in ("schema", "mesh", "output")} if isinstance(base, dict) else None
        own = st.get("case") if isinstance(st.get("case"), dict) else None
        if own is None and base is None:
            return
        legacy = _deep_merge(copy.deepcopy(base or {}), own or {})
        model, notes = legacy_case_to_model(legacy, [(p.name, p.type) for p in info.patches], hints)
        if own is None:                                 # yalnız üst Kurulum eski: hücre ayarına yazılmaz (bu güncellemede taban)
            ctx.legacy_base_model = model
            ctx.log("NOT: üst Kurulum hücresinin eski OSCAR Private vakası (case.json) MiHAD CFD modeline çevrildi.")
        else:
            st["model"] = model
            ctx.log("NOT: eski OSCAR Private vaka ayarı (case) MiHAD CFD modeline çevrildi (bir kerelik; ayar 'model'). "
                    "Kurulumu artık MiHAD CFD ile düzenleyin.")
        for n in notes:
            ctx.log("  çeviri notu: " + n)

    def _base_model(self, ctx, fs):
        st = ctx.cell.settings or {}
        lb = getattr(ctx, "legacy_base_model", None)
        if not st.get("model") and isinstance(lb, dict):
            return fs.model.CaseModel.from_dict(lb)
        return super()._base_model(ctx, fs)

    @staticmethod
    def _apply_legacy_param(model, key: str, value) -> bool:
        """Eski Private parametre anahtarları (control.iterations, fluid.rho, boundaries.X.velocity_magnitude ...)."""
        parts = key.split(".")
        if key in ("iterations", "control.iterations"):
            model.run.iterations = max(1, int(round(float(value))))
            return True
        if parts[0] == "fluid" and len(parts) == 2 and parts[1] in _FLUID_PARAM:
            want = model.cell_zones[0].material if model.cell_zones else None
            mat = next((m for m in model.materials if m.name == want), model.materials[0])
            setattr(mat, _FLUID_PARAM[parts[1]], float(value))
            return True
        if parts[0] in ("boundaries", "bc", "boundary") and len(parts) >= 3 and parts[-1] in _LEGACY_BC_PARAM:
            apply_param(model, ".".join(parts[:-1] + [_LEGACY_BC_PARAM[parts[-1]]]), value)
            return True
        return False

    def prepare_case(self, ctx, write: bool = True, strict: bool = True) -> dict:
        """<workdir>/case: ağ + FoamStudio vakası + case.json. strict=False (Düzenle): çeviri hataları günlüğe yazılır,
        vaka yine de FoamStudio'da açılabilsin diye EngineError atılmaz."""
        fs = load_private_foamstudio(ctx.settings)
        case = ctx.workdir / "case"
        self._adopt_external_model(ctx, case / fs.model.PROJECT_FILE)
        try:
            fsutil.rmtree(case, what="Vaka dizini")
        except fsutil.FileLockedError as exc:
            raise EngineError(f"{exc}. Dizini kullanan programı kapatıp yeniden güncelleyin.") from exc
        case.mkdir(parents=True, exist_ok=True)
        mesh_res = self._import_mesh(ctx, fs, None, case, None)
        check_cancel(ctx)
        info = fs.polymesh.read_mesh_info(case)
        self._migrate_legacy(ctx, info, mesh_res["hints"])
        st = ctx.cell.settings or {}
        model = self._base_model(ctx, fs)
        self._ensure_boundaries(fs, model, info, mesh_res["hints"], {}, ctx.log)
        for k, v in (ctx.params or {}).items():
            if fsx is not None and fsx.is_own_param(k):
                continue
            try:
                if not self._apply_legacy_param(model, k, v):
                    apply_param(model, k, v)
            except (KeyError, AttributeError, ValueError, TypeError) as exc:
                ctx.log(f"UYARI: parametre '{k}' uygulanamadı: {exc}")
        if st.get("auto_reports", True):
            self._auto_reports(fs, model)
        areas = dict(st.get("patch_areas") or {})
        need = [b.name for b in model.boundaries if b.zone_type == "mass-flow-inlet" and b.name not in areas]
        if need:
            from .base import tool_setting
            areas.update(patch_areas(case, tool_setting(ctx.settings, "mesher_dir"), set(need)))
        # önce OSCAR Private çevirisi: desteklenmeyen seçenekler (FoamStudio alan yoluyla) OpenFOAM'a özgü denetimlerden önce
        model.last_solver = SOLVER_NAME
        op_case, issues = translate(json.loads(model.to_json()), [(p.name, p.type) for p in info.patches], st)
        errors = [i for i in issues if i[0] == "error"]
        for lv, path, msg in issues:
            if lv != "error":
                ctx.log(f"[{'UYARI' if lv == 'warning' else 'bilgi'}] {path}: {msg}")
        if errors:
            text = "OSCAR Private bu MiHAD CFD ayarlarını desteklemiyor: " + _issue_text(errors)
            if strict:
                raise EngineError(text)
            ctx.log("HATA: " + text)
        w = fs.casewriter.CaseWriter(model, case, mesh=info, version=DEFAULT_FOAM_VERSION, windows=IS_WINDOWS,
                                     patch_areas=areas)
        msgs = w.check()
        for lv, t in msgs:
            ctx.log(f"[{lv}] {t}")
        errs = [t for lv, t in msgs if lv == "error"]
        if errs and strict:
            raise EngineError("Vaka hatalı (MiHAD CFD denetimi): " + " | ".join(errs))
        w.initialize_properties_from_inlet()
        w.write_all(write_fields=True)
        model.save(case)
        write_json_atomic(ctx.workdir / ".written_stamp.json", {"stamp": _stamp(case / fs.model.PROJECT_FILE)})
        case_file = write_json_atomic(case / CASE_FILE, op_case)
        return {"case_dir": str(case), "solver": SOLVER_NAME, "model_path": str(case / fs.model.PROJECT_FILE),
                "inst": None, "model": model, "case_file": str(case_file), "case": op_case, "issues": issues,
                "n_cells": int(getattr(info, "n_cells", 0) or 0) or None}

    # ------------------------------------------------------------------ güncelle
    @guarded
    def update(self, ctx) -> EngineResult:
        exe = solver_exe(ctx.settings)
        if not os.path.isfile(exe):
            raise EngineError(solver_missing_message(exe))
        r = self.prepare_case(ctx)
        case_dir = Path(r["case_dir"])
        summary = boundary_summary(r["case"])
        for s in summary:
            ctx.log(f"  sınır {s['name']:<20s} {s['type']}")
        cells = self._check(ctx, exe, case_dir, Path(r["case_file"]))
        if cells is None:
            cells = r["n_cells"] or read_counts(case_dir).get("nCells") or count_cells_from_mesh(case_dir)
        outputs = {"case_dir": str(case_dir), "model": r["model_path"], "solver": SOLVER_NAME, "case_file": r["case_file"],
                   "boundaries": summary, "patches": [{"name": s["name"], "type": s["zone"]} for s in summary],
                   "cells": cells,
                   "metrics": {"iterations_set": float((r["case"].get("control") or {}).get("iterations", 0))}}
        return EngineResult(True, outputs=outputs, message=f"vaka yazıldı ({len(summary)} yama, OSCAR Private)")

    def _check(self, ctx, exe: str, case_dir: Path, case_file: Path) -> int | None:
        """`oscar_private <vaka> --check`: vaka/ağ/sınır eşlemesi. Eski ikili bayrağı bilmiyorsa atlanır."""
        cap: list[str] = []
        rc = run_process([exe, str(case_file), "--check"], cwd=case_dir, log=lambda s: None, cancel=ctx.cancel,
                         capture=cap, timeout=120, echo=False)
        check_cancel(ctx)
        txt = "\n".join(cap)
        if rc == 2 and "bilinmeyen bayrak" in txt:
            ctx.log("NOT: çözücü --check bayrağını bilmiyor; ön denetim atlandı.")
            return None
        if rc != 0:
            raise EngineError("Vaka denetimi başarısız: " + (last_error_line(cap) or f"çıkış kodu {rc}"))
        for ln in cap:
            if ln.startswith(("UYARI:", "KONTROL TAMAM")):
                ctx.log(ln)
        return cells_from_check_output(cap)

    # ------------------------------------------------------------------ düzenle = OSCAR Private FoamStudio kopyası
    def edit_prepare_needed(self, ctx) -> bool:
        return False                                  # vaka edit() içinde yazılır (hazır vaka önbelleği yok)

    def edit(self, ctx):
        r = self.prepare_case(ctx, strict=False)      # desteklenmeyen seçenek olsa da FoamStudio'da düzeltilebilsin
        self.save_path(ctx).unlink(missing_ok=True)
        env = private_foamstudio_env(ctx.settings)
        env["DESIGNLOOP_SAVE_TO"] = str(self.save_path(ctx))
        cmd = private_foamstudio_command(ctx.settings, r["case_dir"])
        model_file = Path(r["model_path"])
        write_json_atomic(ctx.workdir / ".edit_stamp.json", {"model": str(model_file), "stamp": _stamp(model_file)})
        ctx.log("> " + " ".join(cmd) + f"   (DESIGNLOOP_SAVE_TO={self.save_path(ctx)})")
        return launch_gui(cmd, env=env, cwd=private_gui_dir(ctx.settings))
