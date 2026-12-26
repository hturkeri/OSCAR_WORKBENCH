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

from .base import (CellEngine, EngineCancelled, EngineContext, EngineError, EngineResult, IS_WINDOWS, check_cancel,
                   guarded, launch_gui, read_json_atomic, run_process, upstream_output, write_json_atomic)
from . import freestream as fsx
from .foamtools import has_polymesh, patches_of, polymesh_dir
from .oscar_common import (foamstudio_command, foamstudio_env, app_cmd, find_installation, gui_dir, load_foamstudio, native, require_installation,
                           solver_python, SETUP_ENV)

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


#: vaka girdi imzasının biçimi; yazılan vakanın içeriğini değiştiren bir motor değişikliğinde artırılır
CASE_SIG_VERSION = 1


def _dir_stamps(d) -> dict:
    """Dizindeki dosyaların (alt dizinsiz) damgaları: ad -> [mtime_ns, boyut]. Okumaz, yalnız listeler."""
    out = {}
    try:
        with os.scandir(d) as it:
            for e in it:
                if e.is_file():
                    st = e.stat()
                    out[e.name] = [int(st.st_mtime_ns), int(st.st_size)]
    except OSError:
        return {}
    return out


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


def _downstream_cores(ctx) -> int | None:
    """Kurulumu MiHAD CFD'de açarken gösterilecek işlemci sayısı: bağlı (alt) MiHAD CFD Çözüm hücresinin yerel
    Çalıştırma Konumu. Kullanıcı çekirdek sayısını yalnız Çalıştırma Konumu'nda verir; MiHAD CFD yeniden sormaz."""
    from workbench.core import hpc
    try:
        cells = ctx.project.downstream(ctx.cell)
    except Exception:  # noqa: BLE001  - proje yok (testler) ya da hücre bulunamadı
        return None
    for c in cells:
        if getattr(c, "type", None) != CellType.SOLUTION:
            continue
        mode, n = hpc.run_location(c.settings, None, default_mode="serial", default_n=1)
        return None if mode == "hpc" else max(1, n)
    return None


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

    # FGM/kimya varlıkları pahalı (tablo üretimi dakikalar-saatler): vaka yeniden kurulurken korunur.
    _FGM_KEEP_DIRS = ("fgm", "chemistry")
    # constant/ altında tablonun ön hazırlığıyla (prepare) oluşan dosyalar: fgmTable, table.npz, tableMetadata.json,
    # fgmCarrierThermo(.json), foamstudio_fgm.json ... Hepsi korunur; biri eksik kalırsa (ör. tableMetadata.json)
    # tablo basıncı 0 okunur ve çözücü "Invalid table pressure settings" ile durur.
    _FGM_KEEP_PREFIXES = ("fgmTable", "fgmCarrierThermo", "table.npz", "tableMetadata", "foamstudio_fgm")
    # Vaka kökündeki Cantera mekanizması (MiHAD CFD "Import CHEMKIN" varsayılan olarak <case>/mechanism.yaml yazar).
    # Vaka yazıcısı kökte YAML üretmez; korunmazsa FGM tablo hazırlığı "mechanism.yaml not found" ile durur.
    _FGM_KEEP_SUFFIXES = (".yaml", ".yml")

    def _fgm_keep_items(self, case: Path) -> list[str]:
        items = [d for d in self._FGM_KEEP_DIRS if (case / d).exists()]
        if case.is_dir():
            items += [f.name for f in sorted(case.iterdir())
                      if f.is_file() and f.suffix.lower() in self._FGM_KEEP_SUFFIXES]
        const = case / "constant"
        if const.is_dir():
            items += [f"constant/{f.name}" for f in sorted(const.iterdir())
                      if f.is_file() and f.name.startswith(self._FGM_KEEP_PREFIXES)]
        return items

    def _stash_fgm_assets(self, case: Path, workdir: Path, log) -> Path | None:
        items = self._fgm_keep_items(case)
        if not items:
            return None
        stash = Path(workdir) / "_fgm_keep"
        if stash.exists():
            shutil.rmtree(stash, ignore_errors=True)
        for rel in items:
            dst = stash / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(case / rel), str(dst))
        log("FGM/kimya dosyaları korunuyor: " + ", ".join(items))
        return stash

    def _restore_fgm_assets(self, case: Path, stash: Path | None, log) -> None:
        if stash is None or not stash.exists():
            return
        for src in sorted(stash.rglob("*")):
            if not src.is_file():
                continue
            dst = case / src.relative_to(stash)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
        shutil.rmtree(stash, ignore_errors=True)

    # MiHAD CFD'de bu vakada koşulan çözümün verisi (Fluent'teki "data"): sonuç zamanları (>0), processor*,
    # postProcessing, günlükler ve artık geçmişi. Vaka yeniden kurulurken (Düzenle / güncelle) ağ aynı kaldıkça korunur;
    # yoksa Workbench'i kaydedip yeniden açınca ya da modeli değiştirince MiHAD CFD sonuçsuz açılıyordu.
    _RESULT_FILES = ("foamstudio_residuals.json", "foamstudio_session.json", "foamstudio_live.npz")

    @staticmethod
    def _is_result_item(p: Path) -> bool:
        n = p.name
        if p.is_dir():
            if n == "postProcessing" or (n.startswith("processor") and n[9:].isdigit()):
                return True
            try:
                return float(n) > 0
            except ValueError:
                return False
        return n.startswith("log.") or n in OscarSetupEngine._RESULT_FILES

    @staticmethod
    def _mesh_digest(case: Path) -> str | None:
        """constant/polyMesh içeriğinin özeti (ağ aynı mı?); ağ yoksa None."""
        import hashlib
        pm = Path(case) / "constant" / "polyMesh"
        files = sorted(f for f in pm.glob("*") if f.is_file()) if pm.is_dir() else []
        if not files:
            return None
        h = hashlib.sha1()
        for f in files:
            h.update(f.name.encode("utf-8") + b"\0")
            with open(f, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
        return h.hexdigest()

    def _stash_results(self, case: Path, workdir: Path, log) -> dict | None:
        items = [p for p in sorted(case.iterdir()) if self._is_result_item(p)] if case.is_dir() else []
        if not any(p.is_dir() or p.name in self._RESULT_FILES for p in items):
            return None                                   # çözülmemiş, oturumsuz vaka: korunacak veri yok
        stash = Path(workdir) / "_result_keep"
        if stash.exists() and any(stash.iterdir()):
            # önceki bir kurulum yarıda kalmış: içindeki veri silinmez, yeni öğeler yanına taşınır
            log("UYARI: önceki kurulumdan kalan korunmuş sonuç bulundu (_result_keep), birlikte geri yüklenecek.")
        stash.mkdir(parents=True, exist_ok=True)
        digest = self._mesh_digest(case)
        for p in items:
            dst = stash / p.name
            if dst.exists():
                fsutil.rmtree(dst) if dst.is_dir() else dst.unlink()
            shutil.move(str(p), str(dst))
        write_json_atomic(stash / "_mesh.json", {"digest": digest})
        log("MiHAD CFD sonuçları korunuyor: " + ", ".join(p.name for p in items))
        return {"stash": stash, "digest": digest}

    def _restore_results(self, case: Path, kept: dict | None, log) -> None:
        if not kept:
            return
        stash = kept["stash"]
        if not stash.is_dir():
            return
        new = self._mesh_digest(case)
        if new is not None and kept["digest"] is not None and new != kept["digest"]:
            fsutil.rmtree(stash)
            log("Ağ değişti: önceki MiHAD CFD sonuçları bu ağa ait olmadığı için silindi.")
            return
        names = []
        for src in sorted(stash.iterdir()):
            if src.name == "_mesh.json":
                continue
            dst = case / src.name
            if dst.exists():
                fsutil.rmtree(dst) if dst.is_dir() else dst.unlink()
            shutil.move(str(src), str(dst))
            names.append(src.name)
        shutil.rmtree(stash, ignore_errors=True)
        if names:
            log("MiHAD CFD sonuçları geri yüklendi (ağ aynı): " + ", ".join(names))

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

    def _input_signature(self, ctx) -> str:
        """Vakanın içeriğini belirleyen her şeyin özeti: hücre ayarları, parametreler, araç yolları, üst hücre çıktıları
        ve üst ağ dosyalarının damgaları (dosyalar okunmaz). Aynıysa yazılı vaka yeniden kurulmadan açılabilir."""
        import hashlib
        from .base import tool_setting
        ups = []
        for c in ctx.inputs or []:
            o = dict(c.outputs or {})
            files = {}
            fc = o.get("foam_case")
            if fc and has_polymesh(fc):
                files["polyMesh"] = _dir_stamps(polymesh_dir(fc))
            for k in ("fluent_msh", "model"):
                if o.get(k):
                    files[k] = _stamp(o[k])
            ups.append({"uid": getattr(c, "uid", ""), "type": str(getattr(c, "type", "")), "outputs": o,
                        "files": files})
        data = {"v": CASE_SIG_VERSION, "settings": ctx.cell.settings or {}, "params": ctx.params or {},
                "tools": {k: str(tool_setting(ctx.settings, k) or "") for k in ("solver_dir", "foam_root", "mesher_dir")},
                "inputs": ups}
        raw = json.dumps(data, sort_keys=True, default=str, ensure_ascii=False)
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()

    def reusable_case(self, ctx) -> dict | None:
        """Düzenle (çift tık) hızlı yolu: <workdir>/case son yazıldığından beri hiçbir girdisi değişmediyse ve
        MiHAD CFD'de dışarıdan değiştirilmediyse vaka yeniden kurulmaz (ağ kopyası + alan yazımı atlanır)."""
        fs = load_foamstudio(ctx.settings)
        case = ctx.workdir / "case"
        model_file = case / fs.model.PROJECT_FILE
        rec = read_json_atomic(ctx.workdir / ".written_stamp.json")
        if not isinstance(rec, dict) or not rec.get("sig") or not has_polymesh(case) or not (case / "0").is_dir():
            return None
        cur = _stamp(model_file)
        if cur is None or rec.get("stamp") != cur:
            return None                     # MiHAD CFD'de kaydedilmiş: tam yol modeli hücreye alır
        if any(p.name.startswith("processor") for p in case.iterdir() if p.is_dir()):
            return None
        if rec["sig"] != self._input_signature(ctx):
            return None
        return {"case_dir": str(case), "solver": rec.get("solver", ""), "model_path": str(model_file),
                "inst": find_installation(ctx.settings, fs), "model": None}

    def prepare_case(self, ctx, write: bool = True, for_edit: bool = False) -> dict:
        """Vakayı <workdir>/case altında (yeniden) kurar. Döner: {"case_dir","solver","model_path","messages":[...]}."""
        fs = load_foamstudio(ctx.settings)
        case = ctx.workdir / "case"
        self._adopt_external_model(ctx, case / fs.model.PROJECT_FILE)
        rec = read_json_atomic(ctx.workdir / ".written_stamp.json")
        if isinstance(rec, dict) and rec.pop("sig", None):     # yarıda kalan yazım hızlı yolla açılmasın
            write_json_atomic(ctx.workdir / ".written_stamp.json", rec)
        sig = self._input_signature(ctx)
        st = ctx.cell.settings or {}
        inst = find_installation(ctx.settings, fs)
        model = self._base_model(ctx, fs)
        kept = self._stash_fgm_assets(case, ctx.workdir, ctx.log)
        results = self._stash_results(case, ctx.workdir, ctx.log)
        try:
            fsutil.rmtree(case, what="Vaka dizini")
        except fsutil.FileLockedError as exc:
            self._restore_results(case, results, ctx.log)
            raise EngineError(f"{exc}. Dizini kullanan programı kapatıp yeniden güncelleyin.") from exc
        case.mkdir(parents=True, exist_ok=True)
        self._restore_fgm_assets(case, kept, ctx.log)
        try:
            mesh_res = self._import_mesh(ctx, fs, inst, case, model)
        finally:
            self._restore_results(case, results, ctx.log)   # ağ aynıysa veri geri gelir; ağ alınamadıysa da korunur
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
        table_errs = [t for t in errs if "No FGM table" in t]
        if errs and for_edit and len(table_errs) == len(errs):
            ctx.log("UYARI: FGM tablosu yok - MiHAD CFD açılıyor; tabloyu Species > Flamelet Generated Manifold > "
                    "Calculate FGM / PDF ile üretin. Vaka dosyaları tablo üretildikten sonra yazılacak.")
            model.save(case)
            write_json_atomic(ctx.workdir / ".written_stamp.json", {"stamp": _stamp(case / fs.model.PROJECT_FILE)})
            return {"case_dir": str(case), "solver": w.solver, "model_path": str(case / fs.model.PROJECT_FILE),
                    "inst": inst, "model": model}
        if errs:
            raise EngineError("Vaka hatalı: " + " | ".join(errs))
        w.initialize_properties_from_inlet()
        w.write_all(write_fields=True)
        fc = st.get("force_coeffs")
        entries = [fsx.force_coeffs_entry(fc, spec, model.fluid.density)] if fc else []
        if fsx.write_functions(case, entries):
            ctx.log("forceCoeffs fonksiyon objesi yazıldı (system/" + fsx.FUNCS_FILE + ")")
        model.last_solver = w.solver
        model.save(case)
        write_json_atomic(ctx.workdir / ".written_stamp.json", {"stamp": _stamp(case / fs.model.PROJECT_FILE),
                                                                 "sig": sig, "solver": w.solver})
        return {"case_dir": str(case), "solver": w.solver, "model_path": str(case / fs.model.PROJECT_FILE),
                "inst": inst, "model": model}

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

    # Vaka yazımı (ağ kopyası + alanlar) büyük ağda uzun sürer; edit() arayüz iş parçacığında çağrıldığı için
    # denetleyici bunu önce işçi iş parçacığında koşturur (edit_prepare), edit() hazır vakayı açar.
    edit_prepare_label = "case hazırlanıyor"

    def edit_prepare_needed(self, ctx) -> bool:
        return self.reusable_case(ctx) is None

    def edit_prepare(self, ctx) -> None:
        self._prepared = None
        try:
            r = self.prepare_case(ctx, for_edit=True)
        except EngineCancelled:
            raise
        except Exception as exc:  # noqa: BLE001 - edit() aynı iletiyle bildirir
            r = exc
        self._prepared = (self._prepared_key(ctx), r)

    def _prepared_key(self, ctx) -> tuple:
        case = ctx.workdir / "case"
        return str(ctx.workdir), self._input_signature(ctx), _stamp(case / "foamstudio.json")

    def _take_prepared(self, ctx) -> dict | None:
        """edit_prepare'in sonucu (bir kez kullanılır); o zamandan beri girdi ya da vaka değiştiyse None."""
        prepared, self._prepared = getattr(self, "_prepared", None), None
        if prepared is None or prepared[0] != self._prepared_key(ctx):
            return None
        if isinstance(prepared[1], Exception):
            raise prepared[1]
        return prepared[1]

    def edit(self, ctx):
        r = self._take_prepared(ctx)
        if r is None:
            r = self.reusable_case(ctx)
            if r is not None:
                ctx.log("Vaka son yazıldığından beri değişmedi; yeniden kurulmadan açılıyor.")
        if r is None:
            r = self.prepare_case(ctx, for_edit=True)   # EngineError -> arayüzde anlaşılır ileti
        self.save_path(ctx).unlink(missing_ok=True)
        env = foamstudio_env(ctx.settings, r["inst"], cores=_downstream_cores(ctx))
        env[SETUP_ENV] = "1"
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
