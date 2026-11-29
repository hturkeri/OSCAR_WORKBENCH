"""Read zone information from ANSYS Fluent mesh files (.msh / .cas).

The zone section headers of a Fluent mesh are ASCII even in binary files, e.g.
``(39 (7 velocity-inlet inlet)())`` or ``(45 (7 wall wall-1)())``.  Reading
them lets the GUI pre-select the same boundary types the user assigned in
Fluent Meshing / ICEM, which fluent3DMeshToFoam itself does not carry over.
"""
from __future__ import annotations

import re
from pathlib import Path

_ZONE_RE = re.compile(rb"\((?:39|45)\s+\(\s*(\d+)\s+([A-Za-z0-9_\-]+)\s+([^\s\)]+)")
_DIM_RE = re.compile(rb"\(2\s+(\d)\s*\)")

# Fluent zone type -> FoamStudio boundary type
FLUENT_TO_BC = {
    "wall": "wall",
    "velocity-inlet": "velocity-inlet",
    "pressure-inlet": "pressure-inlet",
    "mass-flow-inlet": "mass-flow-inlet",
    "pressure-outlet": "pressure-outlet",
    "outflow": "pressure-outlet",
    "pressure-far-field": "pressure-outlet",
    "symmetry": "symmetry",
    "axis": "symmetry",
    "inlet-vent": "pressure-inlet",
    "intake-fan": "pressure-inlet",
    "outlet-vent": "pressure-outlet",
    "exhaust-fan": "pressure-outlet",
}

NON_BOUNDARY = {"interior", "fluid", "solid", "shadow", "periodic", "periodic-shadow",
                "interface", "porous-jump", "fan", "radiator", "dead"}


def copy_through_tgrid(source: str | Path, target: str | Path) -> bool:
    """Copy the mesh up to and including the first line containing TGrid."""
    with open(source, "rb") as src, open(target, "xb") as dst:
        for line in src:
            dst.write(line)
            if b"TGrid" in line:
                return True
    return False


def scan_fluent_mesh(path: str | Path, chunk: int = 32 << 20) -> dict:
    """Return {'dimension': 2|3|None, 'zones': {name: fluent_type}}."""
    path = Path(path)
    zones: dict[str, str] = {}
    dim = None
    tail = b""
    with open(path, "rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            data = tail + block
            if dim is None:
                m = _DIM_RE.search(data[:4096] if not tail else b"")
                if m:
                    dim = int(m.group(1))
            for m in _ZONE_RE.finditer(data):
                ztype = m.group(2).decode("latin-1").lower()
                name = m.group(3).decode("latin-1")
                zones[name] = ztype
            tail = data[-256:]
    return {"dimension": dim, "zones": zones}


def boundary_types_from_fluent(path: str | Path) -> dict[str, str]:
    info = scan_fluent_mesh(path)
    out = {}
    for name, zt in info["zones"].items():
        if zt in NON_BOUNDARY:
            continue
        bc = FLUENT_TO_BC.get(zt)
        if bc:
            out[name] = bc
    return out
