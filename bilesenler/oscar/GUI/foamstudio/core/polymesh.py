"""Light-weight access to constant/polyMesh without loading the mesh."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .dictio import _Parser, strip_comments, BANNER, SEPARATOR, END_LINE

CONSTRAINT_TYPES = {"empty", "symmetry", "symmetryPlane", "cyclic", "cyclicAMI",
                    "cyclicACMI", "cyclicSlip", "wedge", "processor", "processorCyclic",
                    "nonConformalCyclic"}


@dataclass
class Patch:
    name: str
    type: str = "patch"
    n_faces: int = 0
    start_face: int = 0
    entries: dict = field(default_factory=dict)   # raw entries, preserved on write

    @property
    def is_constraint(self) -> bool:
        return self.type in CONSTRAINT_TYPES


@dataclass
class MeshInfo:
    n_points: int = 0
    n_cells: int = 0
    n_faces: int = 0
    n_internal_faces: int = 0
    patches: list[Patch] = field(default_factory=list)
    cell_zones: list[str] = field(default_factory=list)
    face_zones: list[str] = field(default_factory=list)
    is_2d: bool = False
    bounds: tuple | None = None   # filled by the graphics loader

    def patch(self, name: str) -> Patch | None:
        for p in self.patches:
            if p.name == name:
                return p
        return None


def polymesh_dir(case: Path) -> Path:
    return Path(case) / "constant" / "polyMesh"


def has_mesh(case: Path) -> bool:
    d = polymesh_dir(case)
    return (d / "boundary").exists() and ((d / "owner").exists() or (d / "owner.gz").exists())


def read_boundary(case: Path) -> list[Patch]:
    path = polymesh_dir(case) / "boundary"
    text = strip_comments(path.read_text(encoding="utf-8", errors="replace"))
    # drop FoamFile header
    m = re.search(r"FoamFile\s*\{[^}]*\}", text)
    if m:
        text = text[m.end():]
    # find the list start "N (" or "("
    m = re.search(r"(\d+)?\s*\(", text)
    if not m:
        return []
    p = _Parser(text)
    p.i = m.end()
    patches: list[Patch] = []
    while True:
        p.ws()
        if p.i >= p.n or p.s[p.i] == ")":
            break
        name = p.word()
        if not name:
            p.i += 1
            continue
        p.ws()
        if p.i < p.n and p.s[p.i] == "{":
            p.i += 1
            body = p.dict_body()
        else:
            body = {}
        ptype = str(body.get("type", "patch")).strip()
        patches.append(Patch(
            name=name, type=ptype,
            n_faces=int(float(body.get("nFaces", 0) or 0)),
            start_face=int(float(body.get("startFace", 0) or 0)),
            entries=body))
    return patches


def write_boundary(case: Path, patches: list[Patch]) -> None:
    path = polymesh_dir(case) / "boundary"
    lines = [BANNER.format(version="v2106"),
             "FoamFile\n{\n    version     2.0;\n    format      ascii;\n"
             "    class       polyBoundaryMesh;\n    location    \"constant/polyMesh\";\n"
             "    object      boundary;\n}\n", SEPARATOR, "\n",
             f"{len(patches)}\n(\n"]
    for pt in patches:
        lines.append(f"    {pt.name}\n    {{\n")
        entries = dict(pt.entries)
        entries["type"] = pt.type
        order = ["type", "inGroups", "physicalType"]
        keys = [k for k in order if k in entries] + \
               [k for k in entries if k not in order and k not in ("nFaces", "startFace")]
        for k in keys:
            v = entries[k]
            if isinstance(v, dict):
                continue
            lines.append(f"        {k:<15} {v};\n")
        lines.append(f"        {'nFaces':<15} {pt.n_faces};\n")
        lines.append(f"        {'startFace':<15} {pt.start_face};\n")
        lines.append("    }\n")
    lines.append(")\n")
    lines.append(END_LINE)
    path.write_text("".join(lines), encoding="utf-8", newline="\n")


def set_patch_types(case: Path, types: dict[str, str]) -> list[str]:
    """Change mesh patch types (patch / wall / symmetry).

    Constraint patches (cyclic, empty, wedge, processor ...) are left alone,
    except that a plain patch may be turned into a ``symmetry`` patch.
    Returns the list of patches that were changed.
    """
    patches = read_boundary(case)
    changed = []
    for pt in patches:
        new = types.get(pt.name)
        if not new or new == pt.type:
            continue
        if pt.type in CONSTRAINT_TYPES and pt.type not in ("symmetry", "symmetryPlane"):
            continue
        if new not in ("patch", "wall", "symmetry", "symmetryPlane"):
            continue
        pt.type = new
        if new == "wall":
            pt.entries["inGroups"] = "1(wall)"
        elif new in ("symmetry", "symmetryPlane"):
            pt.entries["inGroups"] = f"1({new})"
        else:
            pt.entries.pop("inGroups", None)
        pt.entries.pop("physicalType", None)
        changed.append(pt.name)
    if changed:
        write_boundary(case, patches)
    return changed


def _read_head(path: Path, nbytes: int = 4096) -> str:
    try:
        with open(path, "rb") as fh:
            return fh.read(nbytes).decode("latin-1")
    except OSError:
        return ""


def _zone_names(path: Path) -> list[str]:
    if not path.exists():
        return []
    try:
        data = path.read_bytes()
    except OSError:
        return []
    text = data.decode("latin-1")
    names = re.findall(r"\n\s*([A-Za-z_][\w:.\-]*)\s*\n\s*\{\s*\n?\s*type\s+(?:cell|face|point)Zone", text)
    return names


def read_mesh_info(case: Path) -> MeshInfo:
    case = Path(case)
    info = MeshInfo()
    info.patches = read_boundary(case)
    head = _read_head(polymesh_dir(case) / "owner")
    m = re.search(r"nPoints:\s*(\d+)\s+nCells:\s*(\d+)\s+nFaces:\s*(\d+)\s+nInternalFaces:\s*(\d+)",
                  head)
    if m:
        info.n_points, info.n_cells, info.n_faces, info.n_internal_faces = map(int, m.groups())
    info.cell_zones = _zone_names(polymesh_dir(case) / "cellZones")
    info.face_zones = _zone_names(polymesh_dir(case) / "faceZones")
    info.is_2d = any(p.type == "empty" for p in info.patches)
    return info
