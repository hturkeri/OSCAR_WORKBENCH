"""Vaka işlemleri: arayüz menülerinin (File, Domain, Physics, Solution, Results) Qt'siz karşılıkları.

Her işlev çözülmüş (sandbox'tan geçmiş) yollarla çağrılır ve düz dict döndürür. Uzun işler (ağ dönüştürme,
çözücü, FGM tablo) burada yalnız *adım listesi* olarak kurulur; jobs.py ayrık (detjob) işi başlatır.
"""
from __future__ import annotations

import dataclasses
import json
import math
import re
import shutil
from pathlib import Path

from . import foam
from .config import ServerConfig
from .errors import OscarMcpError

CONSTRAINT_MESH_TYPES = {"empty": "empty", "cyclic": "cyclic", "cyclicAMI": "cyclic", "cyclicACMI": "cyclic",
                         "cyclicSlip": "cyclic", "wedge": "wedge", "processor": "constraint",
                         "processorCyclic": "constraint"}
MESH_KINDS = {
    "openfoam": None,                       # polyMesh klasörü kopyalanır
    "fluent": "fluentMeshToFoam",           # .msh (2B/3B); fluent3DMeshToFoam seçilebilir
    "fluent3d": "fluent3DMeshToFoam",
    "gmsh": "gmshToFoam",
    "ideas": "ideasUnvToFoam",
    "star": "star4ToFoam",
    "blockmesh": "blockMesh",               # system/blockMeshDict vakada olmalı
}
UTILITY_WHITELIST = ("checkMesh", "decomposePar", "reconstructPar", "renumberMesh", "transformPoints", "foamToVTK",
                     "potentialFoam", "setFields", "foamListTimes", "postProcess", "blockMesh", "topoSet",
                     "createPatch", "foamDictionary", "fluentMeshToFoam", "fluent3DMeshToFoam", "gmshToFoam",
                     "ideasUnvToFoam", "star4ToFoam", "mapFields", "changeDictionary", "surfaceMeshExtract",
                     "foamFormatConvert", "redistributePar")
SETUP_FILES = ("system/controlDict", "system/fvSchemes", "system/fvSolution", "system/decomposeParDict",
               "constant/turbulenceProperties", "constant/momentumTransport", "constant/transportProperties",
               "constant/thermophysicalProperties", "constant/fgmProperties", "constant/sprayCloudProperties",
               "constant/fgmIgnitionProperties", "constant/fvOptions", "constant/g", "constant/polyMesh/boundary")


# =============================================================================================== yükleme
def model_mod(cfg):
    return foam.core(cfg, "model")


def has_project(case: Path) -> bool:
    return (case / "foamstudio.json").is_file()


def load(cfg: ServerConfig, case: Path, *, need_project: bool = False):
    """(model, writer, mesh_info). Proje dosyası yoksa ağdan varsayılan model kurulur (managed=False)."""
    M = model_mod(cfg)
    pm = foam.core(cfg, "polymesh")
    CW = foam.core(cfg, "casewriter").CaseWriter
    if not case.is_dir():
        raise OscarMcpError(f"Vaka klasörü yok: {case}", code="not_found")
    if has_project(case):
        try:
            m = M.CaseModel.load(case)
        except Exception as exc:  # noqa: BLE001
            raise OscarMcpError(f"foamstudio.json okunamadı: {exc}", code="bad_project") from exc
    else:
        if need_project:
            raise OscarMcpError(f"{case} bir MiHAD CFD (FoamStudio) vakası değil: foamstudio.json yok. "
                                "create_case ile oluşturun ya da open_case ile ağdan içe alın.", code="not_project")
        m = M.CaseModel(title=case.name, managed=False)
    info = None
    if pm.has_mesh(case):
        try:
            info = pm.read_mesh_info(case)
        except Exception:  # noqa: BLE001
            info = None
        if info is not None and not m.boundaries:
            sync_mesh(cfg, m, case, info)
    inst = foam.installation(cfg, required=False)
    w = CW(m, case, info, inst.version if inst else "v2106", {},
           windows=inst.windows_binaries if inst else True)
    return m, w, info


def sync_mesh(cfg, m, case: Path, info=None, fluent_types: dict | None = None) -> list[dict]:
    """after_mesh_read eşdeğeri: sınır listesini ağ yamalarıyla eşitle (var olan ayarlar korunur)."""
    M = model_mod(cfg)
    pm = foam.core(cfg, "polymesh")
    info = info or pm.read_mesh_info(case)
    fluent_types = fluent_types or {}
    old = {b.name: b for b in m.boundaries}
    new = []
    for p in info.patches:
        b = old.get(p.name)
        if b is None:
            zt = fluent_types.get(p.name) or M.guess_zone_type(p.name, p.type)
            b = M.BoundaryCondition(p.name, zt, p.type)
        b.mesh_type = p.type
        if p.type in CONSTRAINT_MESH_TYPES:
            b.zone_type = CONSTRAINT_MESH_TYPES[p.type]
        elif b.zone_type in ("empty", "cyclic", "wedge", "constraint"):
            b.zone_type = M.guess_zone_type(p.name, p.type)
        new.append(b)
    m.boundaries = new
    zones = info.cell_zones or ["fluid"]
    oldz = {z.name: z for z in m.cell_zones}
    mat = m.materials[0].name
    m.cell_zones = [oldz.get(z) or M.CellZone(z, mat) for z in zones]
    return [{"ad": b.name, "tur": b.zone_type, "ag_turu": b.mesh_type,
             "yuz": (info.patch(b.name).n_faces if info.patch(b.name) else 0)} for b in new]


def save(m, case: Path) -> None:
    p = case / "foamstudio.json"
    if p.is_file():
        try:
            shutil.copy2(p, case / "foamstudio.json.bak")
        except OSError:
            pass
    m.save(case)


def mesh_summary(info) -> dict | None:
    if info is None:
        return None
    d = {"hucre": info.n_cells, "yuz": info.n_faces, "nokta": info.n_points, "iki_boyutlu": info.is_2d,
         "hucre_bolgeleri": list(info.cell_zones or []),
         "yamalar": [{"ad": p.name, "tur": p.type, "yuz": p.n_faces} for p in info.patches]}
    return d


def derived(w) -> dict:
    out = {}
    for k in ("solver", "steady", "incompressible", "buoyant", "fgm", "spray", "cht", "unsteady_particles",
              "energy_field", "pressure_field"):
        try:
            out[k] = getattr(w, k)
        except Exception as exc:  # noqa: BLE001
            out[k] = f"(hesaplanamadı: {exc})"
    try:
        out["fields"] = w.field_names()
    except Exception:  # noqa: BLE001
        pass
    try:
        out["latest_time"] = w.latest_time_dir()
    except Exception:  # noqa: BLE001
        pass
    return out


def summary(cfg, case: Path) -> dict:
    m, w, info = load(cfg, case)
    return {"case_dir": str(case), "project": has_project(case), "managed": m.managed, "title": m.title,
            "mesh": mesh_summary(info), "derived": derived(w), "iteration_count": m.iteration_count,
            "last_solver": m.last_solver, "debug_level": getattr(m.run, "debug_level", "off"),
            "times": list_times(case)}


# =============================================================================================== vaka
def create_case(cfg, case: Path, *, title: str = "", template: Path | None = None, mesh_dir: Path | None = None,
                overwrite: bool = False) -> dict:
    """Yeni vaka. template: başka bir vaka (system/constant/0/foamstudio.json kopyalanır, sonuçlar hariç);
    mesh_dir: polyMesh klasörü (ya da onu içeren vaka) kopyalanır."""
    M = model_mod(cfg)
    if case.exists() and any(case.iterdir()) and not overwrite:
        raise OscarMcpError(f"Klasör boş değil: {case}. Başka bir ad verin ya da open_case kullanın.",
                            code="exists")
    case.mkdir(parents=True, exist_ok=True)
    copied = []
    if template is not None:
        for sub in ("system", "constant", "0", "fgm"):
            s = template / sub
            if s.is_dir():
                shutil.copytree(s, case / sub, dirs_exist_ok=True,
                                ignore=shutil.ignore_patterns("processor*", "*.npz") if sub == "fgm" else None)
                copied.append(sub)
        for f in ("foamstudio.json",):
            if (template / f).is_file():
                shutil.copy2(template / f, case / f)
                copied.append(f)
    if mesh_dir is not None:
        copied.append(_copy_polymesh(mesh_dir, case))
    if has_project(case):
        m = M.CaseModel.load(case)
        m.iteration_count, m.last_solver = 0, ""
    else:
        m = M.CaseModel(title=title or case.name)
    if title:
        m.title = title
    pm = foam.core(cfg, "polymesh")
    bnd = sync_mesh(cfg, m, case) if pm.has_mesh(case) else []
    save(m, case)
    return {"case_dir": str(case), "copied": copied, "boundaries": bnd}


def _copy_polymesh(src: Path, case: Path) -> str:
    cand = [src, src / "constant" / "polyMesh", src / "polyMesh"]
    pmd = next((c for c in cand if (c / "boundary").is_file() and (c / "faces").exists() or
                (c / "boundary").is_file() and (c / "faces.gz").exists()), None)
    if pmd is None:
        raise OscarMcpError(f"polyMesh bulunamadı: {src} (boundary + faces gerekli)", code="not_found")
    dst = case / "constant" / "polyMesh"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(pmd, dst)
    return f"constant/polyMesh <- {pmd}"


def copy_case(src: Path, dst: Path, *, with_results: bool = False) -> dict:
    if dst.exists() and any(dst.iterdir()):
        raise OscarMcpError(f"Hedef boş değil: {dst}", code="exists")
    ign = None if with_results else shutil.ignore_patterns(
        "processor*", ".detjob", ".oscar_debug", "postProcessing", "VTK", "*.foam.lock")
    shutil.copytree(src, dst, ignore=ign, dirs_exist_ok=True)
    removed = []
    if not with_results:
        for p in dst.iterdir():
            if p.is_dir() and _is_time(p.name) and float(p.name) > 0:
                shutil.rmtree(p)
                removed.append(p.name)
    return {"case_dir": str(dst), "results_removed": removed}


def mesh_import_steps(cfg, case: Path, source: Path, kind: str, scale: float | None,
                      thickness: float | None = None, renumber: bool = True) -> tuple[list, dict]:
    """Ağ içe aktarma için (app, args, log) adımları. 'openfoam' doğrudan kopyalanır (adım yok)."""
    kind = kind.lower()
    if kind not in MESH_KINDS:
        raise OscarMcpError(f"Bilinmeyen ağ türü '{kind}'. Seçenekler: {sorted(MESH_KINDS)}", code="bad_arg")
    _, w, _ = load(cfg, case)
    case.mkdir(parents=True, exist_ok=True)
    w.write_minimal_controldict()
    meta = {"kind": kind, "source": str(source)}
    steps = []
    if kind == "openfoam":
        meta["copied"] = _copy_polymesh(source, case)
    elif kind == "blockmesh":
        if not (case / "system" / "blockMeshDict").is_file():
            raise OscarMcpError("system/blockMeshDict yok.", code="not_found")
        steps.append(("blockMesh", [], "log.blockMesh"))
    elif kind in ("fluent", "fluent3d"):
        fm = foam.core(cfg, "fluentmsh")
        tmp = case / ".oscar_mcp_import"
        tmp.mkdir(exist_ok=True)
        prepared = tmp / source.name
        trimmed = fm.copy_through_tgrid(source, prepared)
        info = fm.scan_fluent_mesh(prepared)
        if trimmed and (info["dimension"] not in (2, 3) or not info["zones"]):
            raise OscarMcpError("MSH dosyasında ilk TGrid satırı ağ verisinden önce; kesilirse ağ eksik kalır.",
                                code="bad_mesh")
        meta["fluent"] = {"dimension": info["dimension"], "zones": info["zones"]}
        meta["fluent_types"] = fm.boundary_types_from_fluent(prepared)
        native = foam.core(cfg, "foamenv").to_native_path
        if info["dimension"] == 2:
            steps.append(("fluentMeshToFoam", ["-2D", f"{thickness or 0.01:g}", native(prepared)],
                          "log.fluentMeshToFoam"))
        else:
            steps.append(("fluent3DMeshToFoam", [native(prepared)], "log.fluent3DMeshToFoam"))
    else:
        app = MESH_KINDS[kind]
        src = source.with_suffix("") if kind == "star" else source
        steps.append((app, [str(src)], f"log.{app}"))
    if scale and abs(scale - 1.0) > 1e-15:
        steps.append(("transformPoints", ["-scale", f"({scale:g} {scale:g} {scale:g})"], "log.transformPoints"))
    if renumber and kind != "openfoam":
        steps.append(("renumberMesh", ["-overwrite"], "log.renumberMesh"))
    steps.append(("checkMesh", ["-allGeometry", "-allTopology"], "log.checkMesh"))
    return steps, meta


# =============================================================================================== kurulum
def edit(cfg, case: Path, ops: list, *, dry_run: bool = False, force: bool = False) -> dict:
    from . import modelref as R
    M = model_mod(cfg)
    m, w, _ = load(cfg, case)
    before_solver = derived(w).get("solver")
    changes, errors = [], []
    for i, op in enumerate(ops):
        kind = (op.get("op") or "set").lower()
        path = op.get("path") or ""
        try:
            if kind == "set":
                old, new = R.set_value(M, m, path, op.get("value"), force=bool(op.get("force", force)))
                changes.append({"op": "set", "path": path, "eski": old, "yeni": new})
            elif kind == "add":
                item = R.add_item(M, m, path, op.get("value") or {})
                changes.append({"op": "add", "path": path, "oge": item.get("name")})
            elif kind == "remove":
                name = R.remove_item(m, path, str(op.get("name") or op.get("value")))
                changes.append({"op": "remove", "path": path, "oge": name})
            else:
                raise R.EditError(f"Bilinmeyen işlem '{kind}' (set | add | remove)")
        except R.EditError as exc:
            errors.append({"sira": i, "path": path, "hata": str(exc)})
    if errors:
        raise OscarMcpError("Kurulum değiştirilmedi; hatalı işlemler: " + "; ".join(e["hata"] for e in errors),
                            code="bad_edit", details={"errors": errors})
    CW = foam.core(cfg, "casewriter").CaseWriter
    w2 = CW(m, case, w.mesh, w.version, {}, windows=w.windows)
    after = derived(w2)
    msgs = _check_msgs(w2)
    res = {"degisiklikler": changes, "cozucu_once": before_solver, "cozucu_sonra": after.get("solver"),
           "turetilmis": after, "denetim": msgs, "kaydedildi": False}
    if before_solver != after.get("solver") and m.last_solver:
        res["uyari"] = (f"Çözücü değişti ({before_solver} -> {after.get('solver')}): hesaplamadan önce "
                        "initialize gerekir (mevcut sonuç silinir).")
    if not dry_run:
        save(m, case)
        res["kaydedildi"] = True
    return res


def _check_msgs(w) -> list:
    try:
        return [{"duzey": lv, "metin": t} for lv, t in w.check()]
    except Exception as exc:  # noqa: BLE001
        return [{"duzey": "error", "metin": f"denetim çalışmadı: {exc}"}]


def check(cfg, case: Path) -> dict:
    m, w, info = load(cfg, case)
    msgs = _check_msgs(w)
    fgm = []
    if m.models.fgm_on:
        try:
            fgm = [{"duzey": lv, "metin": t} for lv, t in w.check_fgm()]
        except Exception as exc:  # noqa: BLE001
            fgm = [{"duzey": "error", "metin": f"FGM denetimi çalışmadı: {exc}"}]
    inst = foam.installation(cfg, required=False)
    rt = []
    if inst is None:
        rt.append({"duzey": "error", "metin": "OpenFOAM/OSCAR çalışma zamanı bulunamadı (server_info)."})
    else:
        try:
            s = w.solver
            if not inst.has_app(s):
                rt.append({"duzey": "error", "metin": f"Çözücü '{s}' kurulu değil ({inst.bin_dir})."})
        except Exception:  # noqa: BLE001
            pass
        if m.run.cores > 1 and not inst.parallel_available:
            rt.append({"duzey": "error", "metin": "Çok çekirdek MS-MPI'li kurulum ister (dummy Pstream)."})
    dbg = foam.core(cfg, "debugreport")
    facts = {"case_dir": str(case), "model": m, "writer": w, "solver": derived(w).get("solver"),
             "steady": derived(w).get("steady", True), "job": None, "scans": []}
    lint = [f for f in dbg.diagnose(facts) if f["asama"] == "kurulum" and f["kod"] != "OSCAR-DENETIM"]
    all_msgs = msgs + fgm + rt
    return {"cozucu": derived(w).get("solver"), "hata_sayisi": sum(1 for x in all_msgs if x["duzey"] == "error"),
            "denetim": msgs, "fgm_denetimi": fgm, "calisma_zamani": rt, "kurulum_onerileri": lint,
            "ag": mesh_summary(info)}


def preview(cfg, case: Path, files: list | None = None) -> dict:
    dictio = foam.core(cfg, "dictio")
    m, w, info = load(cfg, case)
    out = {}

    def add(path, obj, fn, cls="dictionary", loc=None):
        if files and path not in files and path.split("/")[-1] not in files:
            return
        try:
            out[path] = dictio.foam_file(obj, cls, fn(), loc, w.version)
        except Exception as exc:  # noqa: BLE001
            out[path] = f"// yazılamıyor: {exc}"

    add("system/controlDict", "controlDict", w.control_dict, loc="system")
    add("system/fvSchemes", "fvSchemes", w.fv_schemes, loc="system")
    add("system/fvSolution", "fvSolution", w.fv_solution, loc="system")
    add("constant/turbulenceProperties", "turbulenceProperties", w.turbulence_properties, loc="constant")
    if w.fgm:
        add("constant/thermophysicalProperties", "thermophysicalProperties", w.fgm_thermophysical_properties,
            loc="constant")
        if w.spray:
            add("constant/sprayCloudProperties", "sprayCloudProperties", w.spray_cloud_properties, loc="constant")
        if w.solver == "simpleSprayFGMFOAM":
            add("constant/fgmIgnitionProperties", "fgmIgnitionProperties", w.ignition_properties, loc="constant")
    elif w.incompressible:
        add("constant/transportProperties", "transportProperties",
            lambda: {"transportModel": "Newtonian", "nu": f"{m.fluid.nu:.10g}"}, loc="constant")
    else:
        add("constant/thermophysicalProperties", "thermophysicalProperties", w.thermophysical_properties,
            loc="constant")
    try:
        if w.fv_options():
            add("constant/fvOptions", "fvOptions", w.fv_options, loc="constant")
    except Exception:  # noqa: BLE001
        pass
    if info is not None:
        for f in w.field_names():
            p = f"0/{f}"
            if files and p not in files and f not in files:
                continue
            try:
                out[p] = w.field_text(f)
            except Exception as exc:  # noqa: BLE001
                out[p] = f"// henüz yazılamıyor: {exc}"
    return {"cozucu": w.solver, "dosyalar": out}


def write_case(cfg, case: Path, *, allow_unmanaged: bool = False) -> dict:
    pm = foam.core(cfg, "polymesh")
    m, w, _ = load(cfg, case)
    if not m.managed and not allow_unmanaged:
        raise OscarMcpError("Bu vaka MiHAD CFD ile oluşturulmamış: system/ ve constant/ sözlüklerinin üzerine "
                            "yazılır. Onaylıyorsanız allow_unmanaged=true verin.", code="confirm")
    m.managed = True
    initialized = w.latest_time_dir() is not None
    w.apply_patch_types()
    w.write_constant()
    w.write_system()
    wrote_fields = False
    if not initialized and pm.has_mesh(case):
        w.write_fields("0")
        wrote_fields = True
    save(m, case)
    return {"cozucu": w.solver, "alanlar_yazildi": wrote_fields, "denetim": _check_msgs(w)}


def initialize(cfg, case: Path, *, discard_results: bool = False) -> dict:
    """Standart başlatma (0/ tekdüze alanlar). Hibrit (potentialFoam) adımı döndürülür."""
    m, w, info = load(cfg, case, need_project=True)
    if info is None:
        raise OscarMcpError("Ağ yok: önce import_mesh.", code="no_mesh")
    errs = [t for lv, t in w.check() if lv == "error"]
    if errs:
        raise OscarMcpError("Başlatılamaz, kurulum hataları: " + " | ".join(errs), code="check_failed")
    if w.latest_time() > 0 and not discard_results:
        raise OscarMcpError(f"Vakada sonuç var (son zaman {w.latest_time_dir()}). Başlatma bunları siler; "
                            "discard_results=true ile onaylayın.", code="confirm")
    inlet = w.initialize_properties_from_inlet()
    w.remove_results()
    w.write_all(write_fields=True)
    m.iteration_count = 0
    m.last_solver = w.solver
    m.managed = True
    save(m, case)
    res_file = case / "foamstudio_residuals.json"
    if res_file.exists():
        try:
            res_file.unlink()
        except OSError:
            pass
    hybrid = m.init.method == "hybrid" and w.incompressible
    return {"cozucu": w.solver, "giristen": inlet, "hibrit": hybrid,
            "adimlar": [("potentialFoam", ["-writep"], "log.potentialFoam")] if hybrid else []}


def patch_region(cfg, case: Path, region: dict) -> list:
    m, w, _ = load(cfg, case, need_project=True)
    if w.latest_time_dir() is None:
        raise OscarMcpError("Önce initialize.", code="not_initialized")
    reg = dict(region)
    if reg.get("field") == "p" and w.buoyant:
        reg["field"] = "p_rgh"
    for k in ("field", "value", "shape"):
        if k not in reg:
            raise OscarMcpError(f"patch_region: '{k}' gerekli (shape: box|sphere|cylinder).", code="bad_arg")
    w.write_set_fields_dict([reg])
    return [("setFields", [], "log.setFields")]


def apply_recommended(cfg, case: Path) -> dict:
    m, w, _ = load(cfg, case, need_project=True)
    before = {k: getattr(m.controls, k) for k in dataclasses.asdict(m.controls)}
    w.apply_recommended_controls()
    after = {k: getattr(m.controls, k) for k in dataclasses.asdict(m.controls)}
    save(m, case)
    return {"cozucu": w.solver, "degisen": {k: [before[k], after[k]] for k in after if before[k] != after[k]}}


# =============================================================================================== hesaplama
def calculate_plan(cfg, case: Path, *, iterations=None, time_steps=None, cores=None, debug=None,
                   initialize_if_needed=True, reconstruct=False) -> dict:
    """mainwindow.calculate + _start_solver eşdeğeri: kurulumu yaz, adımları ve meta'yı döndür."""
    inst = foam.installation(cfg, required=True)
    dm = foam.core(cfg, "debugmode")
    m, w, info = load(cfg, case, need_project=True)
    if info is None:
        raise OscarMcpError("Ağ yok: önce import_mesh.", code="no_mesh")
    if iterations is not None:
        m.run.iterations = int(iterations)
    if time_steps is not None:
        m.run.n_time_steps = int(time_steps)
    if cores is not None:
        m.run.cores = max(1, int(cores))
    if debug is not None:
        m.run.debug_level = dm.normalise(debug)
    cores = m.run.cores
    if cores > 1 and not inst.parallel_available:
        raise OscarMcpError("Çok çekirdek MS-MPI'li MiHAD CFD kurulumu ister.", code="no_parallel")
    notes = []
    pre_steps = []
    # FGM tablo hazırlığı (fgm_prepare_then)
    if m.models.fgm_on:
        fl = foam.core(cfg, "fgmlink")
        _, pd = fl.resolve(case, m.models.fgm.manifold_dir), fl.resolve(case, m.models.fgm.pdf_dir)
        liquid = w.liquid if m.models.dpm.enabled else ""
        if fl.pdf_ready(pd) and fl.needs_prepare(case, pd, liquid, w.spray):
            pre_steps += fgm_steps(cfg, case, "prepare")["adimlar"]
            notes.append("FGM tablosu çözücü için hazırlanacak (constant/fgmTable).")
    solver = w.solver
    has_proc = any(case.glob("processor[0-9]*"))
    required = (solver,) if has_proc or cores == 1 else (solver, "decomposePar")
    missing = [a for a in required if not inst.has_app(a)]
    if missing:
        raise OscarMcpError(f"Eksik MiHAD CFD uygulamaları: {', '.join(missing)}", code="missing_app")
    errs = [t for lv, t in w.check() if lv == "error"]
    if errs and not pre_steps:
        raise OscarMcpError("Kurulum hataları: " + " | ".join(errs), code="check_failed")
    try:
        w.restart_time = w.parallel_restart_time(cores)
    except ValueError as exc:
        raise OscarMcpError(str(exc), code="restart") from exc
    if m.last_solver and m.last_solver != solver:
        raise OscarMcpError(f"Çözücü değişti ({m.last_solver} -> {solver}); önce initialize(discard_results=true).",
                            code="needs_init")
    tdir = w.latest_time_dir()
    if tdir is None:
        if not initialize_if_needed:
            raise OscarMcpError("Çözüm başlatılmamış: initialize çağırın.", code="not_initialized")
        r = initialize(cfg, case)
        m, w, info = load(cfg, case, need_project=True)
        if iterations is not None:
            m.run.iterations = int(iterations)
        if time_steps is not None:
            m.run.n_time_steps = int(time_steps)
        m.run.cores = cores
        if debug is not None:
            m.run.debug_level = dm.normalise(debug)
        w.restart_time = w.parallel_restart_time(cores)
        pre_steps += r["adimlar"]
        notes.append("Çözüm başlatıldı (standart" + (" + hibrit potentialFoam" if r["hibrit"] else "") + ").")
    restored = w.ensure_carrier_restart_templates()
    if restored:
        notes.append(f"{len(restored)} eksik taşıyıcı şablonu geri yüklendi.")
    w.write_constant()
    w.write_system()
    m.last_solver = solver
    save(m, case)
    try:
        (case / "foamstudio.stop").unlink()
    except OSError:
        pass
    steady = w.steady
    run_target = (m.iteration_count + m.run.iterations) if steady else None
    end_time = w.latest_time() + (m.run.time_step * m.run.n_time_steps)
    env = dm.env_for(m.run.debug_level)
    steps = list(pre_steps)
    if cores == 1:
        steps.append((solver, [], f"log.{solver}"))
    else:
        mpiexec = str(inst.mpi_bin / ("mpiexec.exe" if inst.windows_binaries else "mpiexec"))
        native = foam.core(cfg, "foamenv").to_native_path
        if w.restart_time is None:
            steps.append(("decomposePar", ["-force", "-latestTime"], "log.decomposePar"))
            if w.renumber_after_decompose() and inst.has_app("renumberMesh"):
                steps.append({"name": "renumberMesh", "program": mpiexec,
                              "args": ["-n", str(cores), native(inst.exe("renumberMesh")), "-parallel", "-overwrite",
                                       "-latestTime", "-dict", f"{native(case)}/system/renumberMeshDict", "-case",
                                       native(case)], "log": "log.renumberMesh"})
        else:
            notes.append(f"İşlemci klasörleri {w.restart_time} zamanından sürdürülüyor (ayrıştırma yok).")
        steps.append({"name": solver, "program": mpiexec,
                      "args": ["-n", str(cores), native(inst.exe(solver)), "-parallel", "-case", native(case)],
                      "log": f"log.{solver}"})
        if reconstruct:
            steps.append(("reconstructPar", ["-latestTime"], "log.reconstructPar"))
    meta = {"solver": solver, "start_iteration": m.iteration_count, "transient": not steady, "cores": cores,
            "run_target": run_target, "end_time": end_time, "debug_level": m.run.debug_level, "case_dir": str(case)}
    return {"steps": steps, "meta": meta, "env": env, "notes": notes, "solver": solver}


def fgm_steps(cfg, case: Path, kind: str) -> dict:
    """FGM motoru adımları: fgm | pdf | both | prepare (arayüz Species > FGM menüsü)."""
    fl = foam.core(cfg, "fgmlink")
    m, w, _ = load(cfg, case, need_project=True)
    f = m.models.fgm
    p = m.general.operating_pressure
    md, pd = fl.resolve(case, f.manifold_dir), fl.resolve(case, f.pdf_dir)
    eng = fl.engine_dir(None)
    py, info, tried = (([cfg.fgm_python], fl.probe([cfg.fgm_python], eng), [cfg.fgm_python]) if cfg.fgm_python
                       else fl.find_python(None, eng))
    if not info:
        raise OscarMcpError("Cantera'lı Python bulunamadı (FGM motoru). Denenen: " + "; ".join(tried)
                            + ". --fgm-python / OSCAR_MCP_FGM_PYTHON ile verin.", code="no_fgm_python")
    kind = kind.lower()
    if kind not in ("fgm", "pdf", "both", "prepare"):
        raise OscarMcpError("kind: fgm | pdf | both | prepare", code="bad_arg")
    if kind != "prepare":
        errs = fl.validate(f, p)
        if errs:
            raise OscarMcpError("FGM ayarları geçersiz: " + " | ".join(errs), code="bad_fgm")
    (case / "fgm").mkdir(exist_ok=True)
    steps = []
    if kind in ("fgm", "both"):
        cfgp = fl.write_config(f, p, md.parent / f"{md.name}_config.json")
        prog, args = fl.manifold_cmd(py, eng, cfgp, md)
        steps.append({"name": "fgm.py", "program": prog, "args": args, "log": "fgm/log.fgm", "cwd": str(eng)})
    if kind in ("pdf", "both"):
        if kind == "pdf" and not fl.manifold_ready(md):
            raise OscarMcpError(f"Manifold yok: {md}. Önce kind=fgm.", code="no_manifold")
        prog, args = fl.pdf_cmd(py, eng, f, md, pd)
        steps.append({"name": "pdf_table.py", "program": prog, "args": args, "log": "fgm/log.pdf_table",
                      "cwd": str(eng)})
    if kind != "fgm":
        liquid = w.liquid if m.models.dpm.enabled else ""
        prog, args = fl.prepare_cmd(py, eng, pd, case / "constant", liquid, w.spray)
        steps.append({"name": "prepare", "program": prog, "args": args, "log": "fgm/log.prepare", "cwd": str(eng),
                      "post": {"stamp": [str(pd), liquid, bool(w.spray)]}})
    return {"adimlar": steps, "python": py, "motor": str(eng), "cantera": info.get("cantera")}


def fgm_status(cfg, case: Path) -> dict:
    fl = foam.core(cfg, "fgmlink")
    m, w, _ = load(cfg, case, need_project=True)
    f = m.models.fgm
    md, pd = fl.resolve(case, f.manifold_dir), fl.resolve(case, f.pdf_dir)
    out = {"acik": m.models.fgm_on, "manifold": str(md), "manifold_hazir": fl.manifold_ready(md), "pdf": str(pd),
           "pdf_hazir": fl.pdf_ready(pd), "tablo_basinci": fl.table_pressure(pd) if fl.pdf_ready(pd) else None,
           "calisma_basinci": m.general.operating_pressure, "damga": fl.case_table_stamp(case)}
    try:
        t = w.table
        if t is not None:
            s = t.summary()
            out["tablo"] = {"boyut": list(s.shape), "T_min": s.t_min, "T_max": s.t_max, "turler": list(s.species),
                            "basinc": s.pressure}
    except Exception as exc:  # noqa: BLE001
        out["tablo_hata"] = str(exc)
    if out["pdf_hazir"]:
        liquid = w.liquid if m.models.dpm.enabled else ""
        out["hazirlik_gerekli"] = fl.needs_prepare(case, pd, liquid, w.spray)
    return out


# =============================================================================================== sonuçlar
def _is_time(name: str) -> bool:
    try:
        float(name)
        return True
    except ValueError:
        return False


def list_times(case: Path) -> dict:
    times = sorted((p.name for p in case.iterdir() if p.is_dir() and _is_time(p.name)), key=float) \
        if case.is_dir() else []
    procs = sorted(p.name for p in case.glob("processor[0-9]*") if p.is_dir()) if case.is_dir() else []
    ptimes = []
    if procs:
        p0 = case / procs[0]
        ptimes = sorted((p.name for p in p0.iterdir() if p.is_dir() and _is_time(p.name)), key=float)
    return {"zamanlar": times, "islemciler": len(procs), "islemci_zamanlari": ptimes[-20:]}


_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?|nan|inf|-inf|NaN|Inf"


def read_field_stats(path: Path) -> dict:
    """volScalarField/volVectorField iç alan istatistikleri (ascii ya da ikili)."""
    import numpy as np
    raw = path.read_bytes()
    head = raw[:4000].decode("latin-1")
    binary = re.search(r"format\s+binary", head) is not None
    txt = raw.decode("latin-1")
    m = re.search(r"internalField\s+(uniform|nonuniform)\s+", txt)
    if not m:
        return {"hata": "internalField bulunamadı"}
    pos = m.end()
    if m.group(1) == "uniform":
        v = re.match(r"\(([^)]*)\)|(" + _NUM + ")", txt[pos:])
        vals = [float(x) for x in (v.group(1).split() if v.group(1) else [v.group(2)])]
        return {"tekduze": True, "deger": vals}
    mm = re.match(r"List<(\w+)>\s*(\d+)\s*\(", txt[pos:])
    if not mm:
        return {"hata": "liste biçimi tanınmadı"}
    kind, n = mm.group(1), int(mm.group(2))
    start = pos + mm.end()
    end = txt.find("\n)", start)
    body = "" if binary else txt[start:end]
    if binary:
        nc = {"scalar": 1, "vector": 3}.get(kind)
        if nc is None:
            return {"hata": f"ikili List<{kind}> desteklenmiyor"}
        order = ">" if "MSB" in head else "<"
        dt = np.dtype(order + ("f4" if re.search(r"scalar=32", head) else "f8"))
        if raw[start + n * nc * dt.itemsize:][:1] != b")":
            return {"hata": "ikili liste kesik ya da bozuk"}
        a = np.frombuffer(raw, dt, n * nc, start).astype(float)
        if nc == 3:
            a = np.linalg.norm(a.reshape(-1, 3), axis=1)
    elif kind == "scalar":
        a = np.array(body.split(), dtype=float)
    else:
        a = np.array(re.sub(r"[()]", " ", body).split(), dtype=float).reshape(-1, 3)
        a = np.linalg.norm(a, axis=1)
    fin = np.isfinite(a)
    out = {"tekduze": False, "tur": kind, "n": n, "sonlu_olmayan": int((~fin).sum())}
    if fin.any():
        af = a[fin]
        out.update(min=float(af.min()), max=float(af.max()), ortalama=float(af.mean()),
                   min_hucre=int(np.nanargmin(np.where(fin, a, np.inf))),
                   max_hucre=int(np.nanargmax(np.where(fin, a, -np.inf))))
        if kind != "scalar":
            out["not"] = "vektör: büyüklük istatistiği"
    return out


def field_stats(case: Path, time: str | None = None, fields: list | None = None) -> dict:
    lt = list_times(case)["zamanlar"]
    if not lt:
        raise OscarMcpError("Vakada zaman klasörü yok (reconstruct gerekebilir).", code="no_results")
    t = time or lt[-1]
    d = case / t
    if not d.is_dir():
        raise OscarMcpError(f"Zaman yok: {t}. Mevcut: {lt[-10:]}", code="not_found")
    names = fields or sorted(p.name for p in d.iterdir() if p.is_file() and not p.name.endswith((".orig", ".gz")))
    out = {}
    for f in names[:40]:
        p = d / f
        if not p.is_file():
            out[f] = {"hata": "yok"}
            continue
        try:
            out[f] = read_field_stats(p)
        except Exception as exc:  # noqa: BLE001
            out[f] = {"hata": str(exc)}
    return {"zaman": t, "alanlar": out}


def reports(case: Path, last_n: int = 5) -> dict:
    """postProcessing/<fo>/<zaman>/*.dat son satırları."""
    root = case / "postProcessing"
    out = {}
    if not root.is_dir():
        return {"raporlar": {}, "not": "postProcessing yok"}
    for fo in sorted(p for p in root.iterdir() if p.is_dir()):
        tdirs = sorted((p for p in fo.iterdir() if p.is_dir() and _is_time(p.name)), key=lambda p: float(p.name))
        if not tdirs:
            continue
        for dat in sorted(tdirs[-1].glob("*.dat"))[:4]:
            try:
                lines = dat.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            hdr = next((l for l in reversed(lines) if l.startswith("#") and "Time" in l), "")
            rows = [l for l in lines if l.strip() and not l.startswith("#")]
            out[f"{fo.name}/{dat.name}"] = {"baslik": hdr.lstrip("# ").split("\t") if hdr else None,
                                           "son": rows[-last_n:], "satir": len(rows)}
    return {"raporlar": out}
