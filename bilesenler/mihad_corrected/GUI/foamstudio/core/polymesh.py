"""Light-weight access to constant/polyMesh without loading the mesh."""
from __future__ import annotations

import re
import shutil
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
    region: str = ""              # multi-region mesh: region and the name inside it
    patch: str = ""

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
    regions: list = field(default_factory=list)   # RegionMesh, multi-region meshes only

    def patch(self, name: str) -> Patch | None:
        for p in self.patches:
            if p.name == name:
                return p
        return None


@dataclass
class RegionMesh:
    name: str
    kind: str                     # fluid | solid
    info: MeshInfo


def polymesh_dir(case: Path, region: str = "") -> Path:
    return Path(case) / "constant" / region / "polyMesh"


def _mesh_files(d: Path) -> bool:
    return (d / "boundary").exists() and ((d / "owner").exists() or (d / "owner.gz").exists())


def read_regions(case: Path) -> list[tuple[str, str]]:
    """[(region, "fluid" | "solid")] of constant/regionProperties, fluids first.

    Empty for a single-region case: constant/polyMesh, when present, is the mesh of the case."""
    return [] if _mesh_files(polymesh_dir(case)) else _listed_regions(case)


def _listed_regions(case: Path) -> list[tuple[str, str]]:
    path = Path(case) / "constant" / "regionProperties"
    if not path.is_file():
        return []
    text = strip_comments(path.read_text(encoding="utf-8", errors="replace"))
    start = re.search(r"\bregions\s*\(", text)
    text = text[start.end():] if start else ""
    return [(name, kind) for kind in ("fluid", "solid")
            for m in re.finditer(r"\b" + kind + r"\s*\(([^()]*)\)", text)
            for name in m.group(1).replace('"', " ").split()]


def mesh_parts(case: Path) -> list[Path]:
    """Existing files and folders that make up the mesh of a case (single or multi-region).

    Region folders count as a whole: their dictionaries are only valid with that mesh and the
    case writer creates them again."""
    root = Path(case)
    names = ["polyMesh", "regionProperties", "cht_ag.json"]
    regions = [name for name, _ in _listed_regions(root)]
    parts = [root / "constant" / n for n in (*names, *regions)]
    parts += [root / "system" / n for n in regions]
    return [p for p in parts if p.exists()]


def remove_mesh(case: Path) -> None:
    for path in mesh_parts(case):
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)


def copy_regions(src: Path, dst: Path) -> list[tuple[str, str]]:
    """Copy a multi-region mesh (region polyMesh folders + regionProperties) into case `dst`."""
    regions = read_regions(src)
    for name, _ in regions:
        if not has_mesh(src, name):
            raise ValueError(f"Region {name}: constant/{name}/polyMesh is missing or incomplete.")
    for name, _ in regions:
        shutil.copytree(polymesh_dir(src, name), polymesh_dir(dst, name))
    for name in ("regionProperties", "cht_ag.json"):
        if (Path(src) / "constant" / name).is_file():
            shutil.copy2(Path(src) / "constant" / name, Path(dst) / "constant" / name)
    return regions


def has_mesh(case: Path, region: str = "") -> bool:
    if region or _mesh_files(polymesh_dir(case)):
        return _mesh_files(polymesh_dir(case, region))
    regions = read_regions(case)
    return bool(regions) and all(_mesh_files(polymesh_dir(case, name)) for name, _ in regions)


def read_boundary(case: Path, region: str = "") -> list[Patch]:
    path = polymesh_dir(case, region) / "boundary"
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


def write_boundary(case: Path, patches: list[Patch], region: str = "") -> None:
    path = polymesh_dir(case, region) / "boundary"
    location = f"constant/{region}/polyMesh" if region else "constant/polyMesh"
    lines = [BANNER.format(version="v2106"),
             "FoamFile\n{\n    version     2.0;\n    format      ascii;\n"
             "    class       polyBoundaryMesh;\n    location    \"" + location + "\";\n"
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


def set_patch_types(case: Path, types: dict[str, str], region: str = "") -> list[str]:
    """Change mesh patch types (patch / wall / symmetry).

    Constraint patches (cyclic, empty, wedge, processor ...) are left alone,
    except that a plain patch may be turned into a ``symmetry`` patch. Region interfaces
    (mappedWall) always keep their type.
    Returns the list of patches that were changed.
    """
    patches = read_boundary(case, region)
    changed = []
    for pt in patches:
        new = types.get(pt.name)
        if not new or new == pt.type:
            continue
        if pt.type in CONSTRAINT_TYPES and pt.type not in ("symmetry", "symmetryPlane"):
            continue
        if pt.type.startswith("mapped") or new not in ("patch", "wall", "symmetry", "symmetryPlane"):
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
        write_boundary(case, patches, region)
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


def region_patches(case: Path, regions=None) -> list[Patch]:
    """Patches of every region with names that are unique in the case.

    A name used by one region only stays as it is; a name used by several becomes
    ``<region>:<patch>``. ``Patch.region`` / ``Patch.patch`` always hold the mesh names."""
    regions = read_regions(case) if regions is None else regions
    out = []
    for region, _ in regions:
        for pt in read_boundary(case, region):
            pt.region, pt.patch = region, pt.name
            out.append(pt)
    names = [pt.patch for pt in out]
    for pt in out:
        if names.count(pt.patch) > 1:
            pt.name = f"{pt.region}:{pt.patch}"
    return out


def _read_region_info(case: Path, regions) -> MeshInfo:
    """Totals of a multi-region mesh; one cell zone per region."""
    info = MeshInfo(patches=region_patches(case, regions), cell_zones=[name for name, _ in regions])
    for name, kind in regions:
        part = read_mesh_info(case, name)
        info.regions.append(RegionMesh(name, kind, part))
        info.n_points += part.n_points
        info.n_cells += part.n_cells
        info.n_faces += part.n_faces
        info.n_internal_faces += part.n_internal_faces
        info.is_2d = info.is_2d or part.is_2d
    return info


def read_mesh_info(case: Path, region: str = "") -> MeshInfo:
    case = Path(case)
    regions = [] if region else read_regions(case)
    if regions:
        return _read_region_info(case, regions)
    info = MeshInfo()
    info.patches = read_boundary(case, region)
    head = _read_head(polymesh_dir(case, region) / "owner")
    m = re.search(r"nPoints:\s*(\d+)\s+nCells:\s*(\d+)\s+nFaces:\s*(\d+)\s+nInternalFaces:\s*(\d+)",
                  head)
    if m:
        info.n_points, info.n_cells, info.n_faces, info.n_internal_faces = map(int, m.groups())
    info.cell_zones = _zone_names(polymesh_dir(case, region) / "cellZones")
    info.face_zones = _zone_names(polymesh_dir(case, region) / "faceZones")
    info.is_2d = any(p.type == "empty" for p in info.patches)
    return info
