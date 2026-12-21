"""Cell zone from Patch regions, selected by OpenFOAM itself (no topoSet in the runtime).

A copy of a scalar field ("marker") is set to MARK inside the regions by setFields, which uses the same
cell-centre test as the solver; the marked cells become a cellZone written next to the mesh
(constant/polyMesh/cellZones, also in every processor folder). fgmIgnition then uses the zone.
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np

MARKER = "patchZoneMarker"
MARK = -12345.0


def make_marker(time_dir: Path, template: str = "Zvar") -> Path:
    """Copy a scalar field of time_dir as the marker field (header object renamed)."""
    src = time_dir / template
    data = src.read_bytes()
    head, sep, rest = data.partition(b"}")
    head = re.sub(rb"(object\s+)[^;]+;", rb"\1" + MARKER.encode() + b";", head, count=1)
    dst = time_dir / MARKER
    dst.write_bytes(head + sep + rest)
    return dst


def read_internal(path: Path) -> np.ndarray:
    """internalField of a volScalarField file, ascii or binary."""
    data = path.read_bytes()
    m = re.search(rb"internalField\s+(uniform\s+([^;\s]+)\s*;|nonuniform\s+List<scalar>\s+(\d+)\s*\()", data)
    if m is None:
        raise ValueError(f"{path}: no internalField")
    if m.group(2) is not None:                       # uniform: no cell is marked
        return np.zeros(0)
    n = int(m.group(3))
    binary = re.search(rb"format\s+binary\s*;", data[:m.start()]) is not None
    start = m.end()
    if binary:
        return np.frombuffer(data[start:start + 8 * n], dtype="<f8").copy()
    end = data.index(b")", start)
    return np.array(data[start:end].split(), dtype=float)[:n]


def marked_cells(time_dir: Path) -> np.ndarray:
    v = read_internal(time_dir / MARKER)
    return np.flatnonzero(np.abs(v - MARK) < 1e-6)


def remove_marker(time_dir: Path):
    p = time_dir / MARKER
    if p.exists():
        p.unlink()


def _zone_entries(text: str) -> list[tuple[str, str]]:
    """Existing (name, body) entries of a cellZones file (ascii)."""
    body = text[text.index("}") + 1:] if "FoamFile" in text else text
    out, i = [], 0
    pat = re.compile(r"([A-Za-z_][\w.:-]*)\s*\{")
    while True:
        m = pat.search(body, i)
        if m is None:
            break
        depth, j = 1, m.end()
        while depth and j < len(body):
            depth += {"{": 1, "}": -1}.get(body[j], 0)
            j += 1
        out.append((m.group(1), body[m.end():j - 1]))
        i = j
    return out


def write_cell_zone(polymesh: Path, name: str, cells) -> Path:
    """Add or replace cellZone `name` in polymesh/cellZones (other zones are kept; ascii file)."""
    path = polymesh / "cellZones"
    entries = []
    if path.exists():
        raw = path.read_bytes()
        if b"format      binary" in raw[:2000] or re.search(rb"format\s+binary", raw[:2000]):
            raise ValueError(f"{path}: existing binary cellZones are not supported")
        entries = [(n, b) for n, b in _zone_entries(raw.decode("utf-8", "replace")) if n != name]
    labels = "\n".join(str(int(c)) for c in cells)
    entries.append((name, f"\n    type cellZone;\n    cellLabels List<label> {len(cells)}\n(\n{labels}\n)\n;\n"))
    zones = "".join(f"{n}\n{{{b}}}\n\n" for n, b in entries)
    text = ("FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       regIOobject;\n"
            f"    location    \"{polymesh.parent.name}/polyMesh\";\n    object      cellZones;\n}}\n\n"
            f"{len(entries)}\n(\n{zones})\n")
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
    return path


def proc_addressing(polymesh: Path) -> np.ndarray:
    """cellProcAddressing (processor cell -> global cell), ascii or binary labelList."""
    data = (polymesh / "cellProcAddressing").read_bytes()
    hdr_end = data.index(b"}") + 1
    binary = re.search(rb"format\s+binary\s*;", data[:hdr_end]) is not None
    m = re.compile(rb"(\d+)\s*\(").search(data, hdr_end)
    n = int(m.group(1))
    if binary:
        lbl = 8 if b"label=64" in data[:hdr_end] else 4
        return np.frombuffer(data[m.end():m.end() + lbl * n], dtype="<i8" if lbl == 8 else "<i4").astype(np.int64)
    end = data.index(b")", m.end())
    return np.array(data[m.end():end].split(), dtype=np.int64)[:n]
