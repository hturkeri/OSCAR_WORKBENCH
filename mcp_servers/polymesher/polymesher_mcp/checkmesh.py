"""OpenFOAM checkMesh: çalıştırma (MiHAD CFD / OSCAR çalışma zamanı) ve çıktı özeti.

Çalışma zamanı FoamStudio ile aynı kurallarla bulunur (bilesenler/oscar/GUI/foamstudio/core/foamenv.py, PySide'sız
doğrudan dosyadan yüklenir; aday kökler mcp_servers/oscar/oscar_mcp/foam.py:candidate_roots ile aynı sıradadır).
Ayrıştırma saf Python'dur ve çalışma zamanı olmadan da (var olan log.checkMesh üzerinde) kullanılabilir.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Iterable, Optional

_FOAMENV = None


def _foamenv(repo: Path):
    global _FOAMENV
    if _FOAMENV is None:
        p = repo / "bilesenler" / "oscar" / "GUI" / "foamstudio" / "core" / "foamenv.py"
        if not p.is_file():
            raise FileNotFoundError(f"foamenv.py bulunamadı: {p}")
        spec = importlib.util.spec_from_file_location("_pm_foamenv", p)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["_pm_foamenv"] = mod
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
        _FOAMENV = mod
    return _FOAMENV


def candidate_roots(repo: Path, foam_root: Optional[str] = None) -> list[Path]:
    gui = repo / "bilesenler" / "oscar" / "GUI"
    c: list[Path] = []
    if foam_root:
        c.append(Path(foam_root))
    for k in ("PM_MCP_FOAM_ROOT", "OSCAR_MCP_FOAM_ROOT", "FOAMSTUDIO_FOAM_ROOT"):
        if os.environ.get(k):
            c.append(Path(os.environ[k]))
    for base in (gui, gui.parent):
        if (base / "openfoam" / "bin").is_dir() or (base / "openfoam" / "etc").is_dir():
            c.append(base / "openfoam")
        rt = base / "runtime" / "windows"
        if sys.platform == "win32" and rt.is_dir():
            c.append(rt)
    for p in (gui / "site.json", gui.parent / "site.json"):
        try:
            if p.is_file():
                fr = json.loads(p.read_text(encoding="utf-8-sig")).get("foam_root")
                if fr:
                    c.append(Path(fr))
                break
        except (OSError, ValueError):
            pass
    for parent in (gui, gui.parent, gui.parent.parent):
        try:
            for p in sorted(parent.iterdir()):
                if p.is_dir() and "openfoam" in p.name.lower():
                    c.append(p)
        except OSError:
            pass
    if sys.platform == "win32":
        for pat in (r"C:\CFD", r"C:\OpenFOAM", "C:\\"):
            try:
                for p in Path(pat).iterdir():
                    if p.is_dir() and "openfoam" in p.name.lower():
                        c.append(p)
            except OSError:
                pass
    seen, out = set(), []
    for p in c:
        k = str(p).lower()
        if k not in seen:
            seen.add(k)
            out.append(p)
    return out


def find_installation(repo: Path, foam_root: Optional[str] = None):
    fe = _foamenv(repo)
    tried = []
    for root in candidate_roots(repo, foam_root):
        tried.append(str(root))
        try:
            inst = fe.FoamInstallation.detect(root)
        except (FileNotFoundError, OSError):
            continue
        if inst.has_app("checkMesh"):
            return inst, tried
    return None, tried


def run(case: Path, inst, args: Iterable[str], log_path: Path, timeout: float = 4 * 3600.0) -> tuple[int, list[str]]:
    """checkMesh'i case içinde çalıştırır; çıktı satır satır log_path'e ve stdout'a (iş günlüğü) yazılır."""
    prog, argv = inst.command("checkMesh", list(args))
    env = inst.environment()
    lines: list[str] = []
    flags = 0x08000000 if sys.platform == "win32" else 0   # CREATE_NO_WINDOW
    with open(log_path, "w", encoding="utf-8", newline="\n") as log:
        p = subprocess.Popen([prog, *argv], cwd=str(case), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, creationflags=flags)
        assert p.stdout is not None
        for raw in p.stdout:
            s = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            lines.append(s)
            log.write(s + "\n")
            print(s, flush=True)
        rc = p.wait(timeout=timeout)
    return rc, lines


_NUM = r"([-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?)"


def parse(lines: list[str]) -> dict:
    """checkMesh çıktısının özeti: ağ boyutu, temel ölçütler, hatalar (***), uyarılar (*), yazılan kümeler, sonuç."""
    text = "\n".join(lines)
    res: dict = {"errors": [], "warnings": [], "sets": {}, "metrics": {}, "mesh": {}}

    def num(pat, key, group=1, cast=float, where=None):
        m = re.search(pat, text)
        if m:
            (where if where is not None else res["metrics"])[key] = cast(m.group(group))

    for k in ("points", "faces", "internal faces", "cells"):
        m = re.search(r"^\s*" + k + r":\s+(\d+)", text, re.M)
        if m:
            res["mesh"][k.replace(" ", "_")] = int(m.group(1))
    num(r"Max aspect ratio = " + _NUM, "max_aspect_ratio")
    num(r"Mesh non-orthogonality Max: " + _NUM + r" average: " + _NUM, "non_orthogonality_max")
    num(r"Mesh non-orthogonality Max: " + _NUM + r" average: " + _NUM, "non_orthogonality_avg", group=2)
    num(r"Max skewness = " + _NUM, "skewness_max")
    num(r"Min volume = " + _NUM, "min_volume")
    num(r"Cell determinant \(wellposedness\) : minimum: " + _NUM, "cell_determinant_min")
    num(r"Face interpolation weight : minimum: " + _NUM, "interpolation_weight_min")
    num(r"Face volume ratio : minimum: " + _NUM, "face_volume_ratio_min")
    num(r"Face flatness \(1 = flat, 0 = butterfly\) : min = " + _NUM, "face_flatness_min")
    num(r"Max concave angle = " + _NUM, "max_concave_angle")
    num(r"min/max edge length = " + _NUM, "min_edge_length")
    num(r"Coupled point location match \(average " + _NUM, "coupled_point_match_avg")
    counts = {
        "face_tets": r"Error in face tets: (\d+) faces",
        "under_determined_cells": r"small determinant \(< [^)]*\) found, number of cells: (\d+)",
        "concave_cells": r"Concave cells \(using face planes\) found, number of cells: (\d+)",
        "low_weight_faces": r"small interpolation weight \(< [^)]*\) found, number of faces: (\d+)",
        "concave_faces": r"There are (\d+) faces with concave angles",
        "warped_faces": r"There are (\d+) faces with ratio between projected and actual area",
        "short_edges": r"number too small: (\d+)",
        "non_orthogonal_faces": r"Number of severely non-orthogonal \(> [^)]*\) faces: (\d+)",
        "wrong_oriented_pyramids": r"Error in face pyramids: (\d+) faces",
        "high_skew_faces": r"Severely skew faces found, number of faces: (\d+)|(\d+) highly skew faces",
        "multiple_inbetween_faces": r"Found (\d+) neighbouring cells with multiple inbetween faces",
    }
    res["counts"] = {}
    for k, pat in counts.items():
        m = re.search(pat, text)
        if m:
            res["counts"][k] = int(next(g for g in m.groups() if g))
    for s in lines:
        t = s.strip()
        if t.startswith("***"):
            res["errors"].append(t.lstrip("* ").strip())
        elif t.startswith("*") and not t.startswith("*-") and not t.startswith("*\\"):
            res["warnings"].append(t.lstrip("* ").strip())
        m = re.match(r"<<Writing (\d+) .* to set (\w+)", t)
        if m:
            res["sets"][m.group(2)] = int(m.group(1))
    m = re.search(r"Failed (\d+) mesh checks", text)
    res["failed_checks"] = int(m.group(1)) if m else 0
    res["mesh_ok"] = bool(re.search(r"^\s*Mesh OK\.", text, re.M)) and res["failed_checks"] == 0
    res["finished"] = bool(re.search(r"^End\s*$", text, re.M))
    res["ozet_tr"] = ("checkMesh: ağ geçerli (Mesh OK)" if res["mesh_ok"] else
                      f"checkMesh: {res['failed_checks']} denetim başarısız; hatalar: " + "; ".join(res["errors"][:6]))
    return res
