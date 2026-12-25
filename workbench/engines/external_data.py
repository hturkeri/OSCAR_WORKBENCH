"""Dış Veri hücresi: STEP / .pcad / MitCad .mitcad / Fluent .msh / polyMesh (vaka) dizini."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from workbench.core.registry import CellType

from .base import CellEngine, EngineContext, EngineError, EngineResult, guarded, launch_gui, open_with_system
from .foamtools import has_case_mesh, patches_of, polymesh_dir, read_counts, region_names

EXT_KEYS = {".step": "step", ".stp": "step", ".pcad": "pcad", ".msh": "fluent_msh",
            ".scdoc": "scdoc", ".scdocx": "scdoc", ".mitcad": "mitcad"}


def classify(path: str | os.PathLike) -> tuple[str, Path]:
    """(çıktı anahtarı, vaka kökü ya da dosya yolu). Bilinmiyorsa ValueError."""
    p = Path(path)
    if p.is_dir():
        if has_case_mesh(p):                      # vaka dizini
            return "foam_case", p
        if (p / "boundary").is_file() and ((p / "owner").is_file() or (p / "owner.gz").is_file()):
            return "foam_case", p                  # doğrudan polyMesh dizini (owner/faces ...)
        raise ValueError(f"Dizinde constant/polyMesh yok: {p}")
    key = EXT_KEYS.get(p.suffix.lower())
    if key is None:
        raise ValueError(f"Desteklenmeyen dosya türü: {p.suffix or p.name} (STEP, .scdoc, .pcad, .mitcad, .msh, polyMesh dizini)")
    return key, p


def _external_edit(self, ctx):
    """Dış Veri: dosyayı ilgili yazılımda aç (.scdoc -> SpaceClaim, .step -> CAD görüntüleyici, dizin -> Gezgin);
    .pcad persistCAD'de, .mitcad MitCad'de açılır."""
    path = (ctx.cell.settings or {}).get("path") or (ctx.cell.settings or {}).get("file")
    if not path:
        raise EngineError("Dosya seçilmemiş (sağ tık > Dosya Seç…).")
    if str(path).lower().endswith(".pcad"):
        from .geometry_persistcad import PersistCadEngine
        eng = PersistCadEngine()
        exe = eng.tool(ctx, "persistcad")
        if os.path.isfile(exe):
            return launch_gui([exe, str(path)], env=eng._env(ctx), cwd=Path(exe).parent)
    if str(path).lower().endswith(".mitcad"):
        from .mitcad_cad import find_cli
        cli = find_cli(ctx.settings)
        for name in ("mitcad.exe", "mitcad", "MitCad.exe"):
            app = Path(cli).parent / name if cli else None
            if app is not None and app.is_file():
                return launch_gui([str(app), str(path)], cwd=app.parent)
    open_with_system(path)
    return None



class ExternalDataEngine(CellEngine):
    engine_id = "external_data"
    cell_type = CellType.EXTERNAL_DATA
    title = "Dış Veri"
    input_types = ()

    edit = _external_edit

    def accepts(self, src) -> bool:
        return False

    def validate(self, ctx) -> list[str]:
        st = ctx.cell.settings or {}
        p = st.get("path") or st.get("file") or ""   # "file" eski/MCP adı: "path" ile aynı
        if not p:
            return ["Dosya/dizin seçilmedi."]
        if not os.path.exists(p):
            return [f"Bulunamadı: {p}"]
        try:
            classify(p)
        except ValueError as exc:
            return [str(exc)]
        return []

    @guarded
    def update(self, ctx) -> EngineResult:
        st = ctx.cell.settings or {}
        path = st.get("path") or st.get("file") or ""   # "file" = "path" takma adı
        if not path or not os.path.exists(path):
            raise EngineError(f"Dış veri bulunamadı: {path or '(yol yok)'}")
        try:
            key, src = classify(path)
        except ValueError as exc:
            raise EngineError(str(exc)) from exc
        copy = bool(st.get("copy", True))
        ctx.workdir.mkdir(parents=True, exist_ok=True)
        outputs: dict = {"kind": key}
        if key == "foam_case" and region_names(src):
            # çok bölgeli (akışkan + katı) ağ: her bölgenin polyMesh'i constant/<bölge> altında
            names, case = region_names(src), src
            if copy:
                case = ctx.workdir / "foamCase"
                shutil.rmtree(case, ignore_errors=True)
                for n in names:
                    shutil.copytree(src / "constant" / n / "polyMesh", case / "constant" / n / "polyMesh")
                for f in ("regionProperties", "cht_ag.json"):
                    if (src / "constant" / f).is_file():
                        shutil.copyfile(src / "constant" / f, case / "constant" / f)
            dirs = {n: case / "constant" / n / "polyMesh" for n in names}
            outputs.update({"foam_case": str(case),
                            "patches": [dict(p, region=n) for n, d in dirs.items() for p in patches_of(d)],
                            "cells": sum(int(read_counts(d).get("nCells", 0)) for d in dirs.values())})
            outputs["metrics"] = {"cells": float(outputs["cells"])}
            msg = f"çok bölgeli ağ ({', '.join(names)}): {outputs['cells']} hücre, {len(outputs['patches'])} yama"
        elif key == "foam_case":
            root = src if (src / "constant").is_dir() else None
            if root is None:                              # polyMesh dizini verildi
                root = src.parent.parent if src.parent.name == "constant" else None
            if copy or root is None:
                dst = ctx.workdir / "foamCase"
                shutil.rmtree(dst, ignore_errors=True)
                (dst / "constant").mkdir(parents=True)
                pm = src if (src / "boundary").is_file() else polymesh_dir(src)
                shutil.copytree(pm, dst / "constant" / "polyMesh")
                case = dst
            else:
                case = root
            outputs.update({"foam_case": str(case), "patches": patches_of(case),
                            "cells": int(read_counts(case).get("nCells", 0))})
            outputs["metrics"] = {"cells": float(outputs["cells"])}
            msg = f"polyMesh: {outputs['cells']} hücre, {len(outputs['patches'])} yama"
        elif key == "mitcad":
            from .mitcad_cad import export_design, find_cli
            outputs.update(export_design(find_cli(ctx.settings), src, ctx.workdir, log=ctx.log, cancel=ctx.cancel))
            outputs["mitcad"] = str(src)
            sels = outputs["named_selections"]
            msg = (f"MitCad -> STEP: {len(sels)} yüz seçim kümesi"
                   + (" (" + ", ".join(s["name"] for s in sels) + ")" if sels else ""))
        elif key == "scdoc":
            outputs.update(convert_scdoc(ctx, src))
            msg = (f"SCDOC -> STEP: gövde '{outputs['body_name']}', {outputs['n_faces']} yüz, "
                   f"{len(outputs['named_selections'])} adlandırılmış seçim")
        else:
            if copy:
                dst = ctx.workdir / src.name
                shutil.copyfile(src, dst)
                use = dst
            else:
                use = src
            outputs[key] = str(use)
            if key == "fluent_msh":
                outputs.update({"foam_case": None, "patches": [], "cells": 0})
            msg = f"{key}: {use.name}"
        return EngineResult(True, outputs=outputs, message=msg)


# --------------------------------------------------------------------------------------------- SpaceClaim (.scdoc)
def _load_scdoc_reader(mesher_dir: str):
    """polyMesher'in bağımsız SCDOC okuyucusu (`<mesher_dir>/scdoc_cad`, SpaceClaim gerekmez)."""
    import importlib
    import sys
    d = str(mesher_dir)
    if not (Path(d) / "scdoc_cad").is_dir():
        raise EngineError(f"SCDOC okuyucusu bulunamadı: {Path(d) / 'scdoc_cad'} (Seçenekler > MiHAD Mesher klasörü)")
    if d not in sys.path:
        sys.path.insert(0, d)
    return importlib.import_module("scdoc_cad.acis_source").convert_exact_source


def write_face_identities(manifest: dict, path: Path, scale: float = 1000.0) -> None:
    """polymesher_gui.write_face_identities ile aynı biçim: tolerans, sonra her yüz için 'moniker tür n' + n nokta (mm)."""
    import numpy as np
    h = manifest["header"]
    tol = max(h["absolute_tolerance"] * h["units_mm"] / 1000 * 5, 1e-9) * scale
    with open(path, "w", encoding="ascii") as f:
        f.write(repr(tol) + "\n")
        for moniker, ident in manifest["face_identities"].items():
            pts = np.unique(np.asarray(ident["boundary_points_m"], dtype=float), axis=0) * scale
            f.write(f"{moniker} {ident['kind']} {len(pts)}\n")
            f.write("\n".join(" ".join(repr(float(x)) for x in row) for row in pts) + "\n")


def convert_scdoc(ctx, src: Path) -> dict:
    """SCDOC -> geometry.step (mm) + face_identities.txt; adlandırılmış seçimler yüz monikerleriyle."""
    import json
    from .base import tool_setting
    convert = _load_scdoc_reader(tool_setting(ctx.settings, "mesher_dir"))
    try:
        text, manifest = convert(str(src))
    except Exception as exc:  # noqa: BLE001 - desteklenmeyen yüzey, bozuk dosya
        raise EngineError("SCDOC okunamadı (desteklenen: düzlem, silindir, koni, torus ve dönel yüzlü tek katı gövde); "
                          f"modeli STEP olarak dışa aktarın. Ayrıntı: {exc}") from exc
    wd = ctx.workdir
    step = wd / "geometry.step"
    step.write_text(text, encoding="ascii")
    ident = wd / "face_identities.txt"
    write_face_identities(manifest, ident)
    named = {str(k): list(v) for k, v in (manifest.get("named_selections") or {}).items()}
    (wd / "geometry_scdoc.json").write_text(json.dumps(
        {k: manifest.get(k) for k in ("source", "source_sha256", "step_sha256", "named_selections", "body_name",
                                      "document_units", "face_record_monikers")}, indent=1, default=str),
        encoding="utf-8")
    ctx.log(f"SCDOC okundu: {src.name} -> {step.name} ({len(manifest['face_identities'])} yüz)")
    return {"step": str(step), "scdoc": str(src), "face_identities": str(ident), "unit": "mm",
            "body_name": manifest.get("body_name", ""), "n_faces": len(manifest["face_identities"]),
            "named_selections": [{"name": n, "kind": "face", "status": "Ok", "monikers": m} for n, m in named.items()]}

