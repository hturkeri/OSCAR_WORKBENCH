"""OpenFOAM polyMesh / vaka dosyaları için hafif, bağımsız okuyucular (Qt'siz, OpenFOAM kurulumu gerekmez)."""
from __future__ import annotations

import json
import re
from pathlib import Path


def polymesh_dir(case: str | Path) -> Path:
    p = Path(case)
    if p.name == "polyMesh":
        return p
    return p / "constant" / "polyMesh"


def has_polymesh(case: str | Path) -> bool:
    d = polymesh_dir(case)
    return (d / "boundary").is_file() and ((d / "owner").is_file() or (d / "owner.gz").is_file())


def read_regions(case: str | Path) -> dict | None:
    """polyMesher'ın çok bölgeli (CHT) ağ özeti constant/cht_ag.json; yoksa ya da okunamazsa None.

    {"regions": [{"name", "type": "fluid"|"solid", "mesh": "constant/<bölge>/polyMesh", "cells", ...}], "interfaces": [...]}"""
    try:
        d = json.loads((Path(case) / "constant" / "cht_ag.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ok = isinstance(d, dict) and d.get("schema") == "polymesher-cht/1" and d.get("regions")
    return d if ok and all((Path(case) / r["mesh"] / "boundary").is_file() for r in d["regions"]) else None


def region_names(case: str | Path) -> list[str]:
    """Çok bölgeli (akışkan + katı) vakanın bölge adları (constant/regionProperties); tek bölgeli vakada boş liste.

    cht_ag.json gerekmez: vakayı başka bir araç üretmiş olabilir. constant/polyMesh varsa vakanın ağı odur."""
    con = Path(case) / "constant"
    if has_polymesh(case):
        return []
    try:
        text = (con / "regionProperties").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    text = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
    names = [n for m in re.finditer(r"\b(?:fluid|solid)\s*\(([^()]*)\)", text) for n in m.group(1).replace('"', " ").split()]
    return names if names and all((con / n / "polyMesh" / "boundary").is_file() for n in names) else []


def has_case_mesh(case: str | Path) -> bool:
    """Vakanın ağı var mı (tek bölgeli ya da çok bölgeli)."""
    return has_polymesh(case) or bool(region_names(case))


def region_patches(case: str | Path, summary: dict, type_hints: dict | None = None) -> list[dict]:
    """Bütün bölgelerin yamaları (patches_of biçiminde, ek olarak "region")."""
    out = []
    for r in summary["regions"]:
        out += [dict(p, region=r["name"]) for p in patches_of(Path(case) / r["mesh"], type_hints)]
    return out


def read_boundary(case: str | Path) -> list[dict]:
    """constant/polyMesh/boundary -> [{"name","foam_type","nFaces","startFace"}] (dosya her zaman ASCII'dir)."""
    path = polymesh_dir(case) / "boundary"
    text = path.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    text = re.sub(r"FoamFile\s*\{[^}]*\}", "", text, count=1)
    out = []
    for m in re.finditer(r"([A-Za-z_][\w.:\-]*)\s*\{([^{}]*)\}", text):
        body = m.group(2)

        def g(key, default=""):
            mm = re.search(r"\b" + key + r"\s+([^;]+);", body)
            return mm.group(1).strip() if mm else default

        out.append({"name": m.group(1), "foam_type": g("type", "patch"),
                    "nFaces": int(float(g("nFaces", "0") or 0)), "startFace": int(float(g("startFace", "0") or 0))})
    return out


def read_counts(case: str | Path) -> dict:
    """owner dosyası başlığındaki `note "nPoints:.. nCells:.. nFaces:.. nInternalFaces:.."` (ikili dosyada da ASCII)."""
    d = polymesh_dir(case)
    for name in ("owner", "neighbour", "faces", "points"):
        p = d / name
        if not p.is_file():
            continue
        try:
            with open(p, "rb") as fh:
                head = fh.read(4096).decode("latin-1")
        except OSError:
            continue
        m = re.search(r"nPoints:\s*(\d+)\s+nCells:\s*(\d+)\s+nFaces:\s*(\d+)\s+nInternalFaces:\s*(\d+)", head)
        if m:
            a, b, c, e = map(int, m.groups())
            return {"nPoints": a, "nCells": b, "nFaces": c, "nInternalFaces": e}
    return {}


def patches_of(case: str | Path, type_hints: dict | None = None) -> list[dict]:
    """Workbench yama listesi [{"name","type"}] (+ foam_type, nFaces). `type_hints`: cfg'deki anlamsal tür (inlet/outlet...)."""
    hints = type_hints or {}
    out = []
    for p in read_boundary(case):
        t = hints.get(p["name"]) or p["foam_type"]
        out.append({"name": p["name"], "type": t, "foam_type": p["foam_type"], "nFaces": p["nFaces"]})
    return out


def write_minimal_polymesh(case: str | Path, patches: list[tuple[str, str, int]], n_cells: int,
                           n_points: int | None = None) -> Path:
    """Sahte/test amaçlı küçük ama sözdizimi geçerli bir polyMesh iskeleti (boundary + başlıklı owner/neighbour/faces/points).

    Gerçek geometri içermez; yalnız yama listesini ve hücre sayısını taşır.
    """
    d = polymesh_dir(case)
    d.mkdir(parents=True, exist_ok=True)
    n_faces = sum(n for _, _, n in patches) + 3 * n_cells
    n_int = 3 * n_cells
    n_points = n_points if n_points is not None else n_cells + 1
    hdr = ('FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       %s;\n'
           '    note        "nPoints:%d  nCells:%d  nFaces:%d  nInternalFaces:%d";\n'
           '    location    "constant/polyMesh";\n    object      %s;\n}\n\n')
    for name, cls in (("owner", "labelList"), ("neighbour", "labelList"), ("faces", "faceCompactList"),
                      ("points", "vectorField")):
        (d / name).write_text(hdr % (cls, n_points, n_cells, n_faces, n_int, name) + "0\n(\n)\n", encoding="utf-8")
    lines = ['FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       polyBoundaryMesh;\n'
             '    location    "constant/polyMesh";\n    object      boundary;\n}\n\n', f"{len(patches)}\n(\n"]
    start = n_int
    for name, ptype, nf in patches:
        lines.append(f"    {name}\n    {{\n        type            {ptype};\n")
        if ptype == "wall":
            lines.append("        inGroups        1(wall);\n")
        lines.append(f"        nFaces          {nf};\n        startFace       {start};\n    }}\n")
        start += nf
    lines.append(")\n")
    (d / "boundary").write_text("".join(lines), encoding="utf-8")
    return d


def latest_time_dir(case: str | Path, need_fields: tuple = ("U", "p")) -> str | None:
    """Sayısal adlı zaman dizinlerinden en büyüğü (içinde U ya da p olan; çok bölgeli vakada bölge alt dizininde)."""
    best, name = -1.0, None
    p = Path(case)
    if not p.is_dir():
        return None
    for d in p.iterdir():
        if not d.is_dir():
            continue
        try:
            t = float(d.name)
        except ValueError:
            continue
        if t > best and any((d / f).exists() or next(d.glob(f"*/{f}"), None) for f in need_fields):
            best, name = t, d.name
    return name
