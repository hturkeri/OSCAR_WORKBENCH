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
    v = retry_io(read_internal, time_dir / MARKER)
    return np.flatnonzero(np.abs(v - MARK) < 1e-6)


def marker_size(time_dir: Path) -> int:
    """Number of cells of the time folder's mesh (the marker is nonuniform after setFields)."""
    return len(retry_io(read_internal, time_dir / MARKER))


def remove_marker(time_dir: Path):
    p = time_dir / MARKER
    if p.exists():
        retry_io(p.unlink)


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


# ---------------------------------------------------------------- Patch with the "larger value wins" rule
_INTERNAL = re.compile(rb"internalField\s+(?:uniform\s+([^;\s]+)\s*;|nonuniform\s+List<scalar>\s+(\d+)\s*\()")


def _internal_span(data: bytes) -> tuple[re.Match, int, bool]:
    m = _INTERNAL.search(data)
    if m is None:
        raise ValueError("no scalar internalField")
    binary = re.search(rb"format\s+binary\s*;", data[:m.start()]) is not None
    if m.group(1) is not None:
        return m, m.end(), binary
    n = int(m.group(2))
    end = m.end() + 8 * n if binary else data.index(b")", m.end())
    if data[end:end + 1] != b")":
        raise ValueError("malformed internalField list")
    semi = data.index(b";", end)
    return m, semi + 1, binary


def read_field(path: Path, n: int) -> np.ndarray:
    """internalField of a volScalarField as n cell values (a uniform value is expanded)."""
    data = path.read_bytes()
    m, _, _ = _internal_span(data)
    if m.group(1) is not None:
        return np.full(n, float(m.group(1)))
    v = read_internal(path)
    if len(v) != n:
        raise ValueError(f"{path.name}: {len(v)} values, the mesh has {n} cells")
    return v


def write_field(path: Path, values: np.ndarray):
    """Replace the internalField of a volScalarField (ascii or binary as the file is; boundaries kept)."""
    data = path.read_bytes()
    m, end, binary = _internal_span(data)
    v = np.asarray(values, dtype="<f8")
    if binary:
        block = b"internalField   nonuniform List<scalar> " + str(len(v)).encode() + b"(" + v.tobytes() + b")\n;"
    else:
        block = (b"internalField   nonuniform List<scalar> \n" + str(len(v)).encode() + b"\n(\n" +
                 b"".join(f"{x:.12g}\n".encode() for x in v) + b")\n;")
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data[:m.start()] + block + data[end:])
    tmp.replace(path)


def retry_io(fn, *args, tries: int = 25, wait: float = 0.2):
    """Windows: a field file can be held open for a moment (graphics reader, virus scanner); retry."""
    import time
    for k in range(tries):
        try:
            return fn(*args)
        except (PermissionError, OSError) as exc:
            if k == tries - 1 or isinstance(exc, FileNotFoundError):
                raise
            time.sleep(wait)


def marker_template(time_dir: Path) -> str:
    """A scalar field of the time folder to copy as the marker."""
    for name in ("Zvar", "Zmean", "C", "p", "p_rgh", "T", "k", "nut"):
        if (time_dir / name).is_file():
            return name
    raise ValueError(f"{time_dir}: no scalar field to mark the patch cells")


def table_at(table, z, g, c, eta, cols) -> np.ndarray:
    """Vectorized FGMTable.at for arrays of points: (N, len(cols)) values of the given column indices."""
    pts = [np.atleast_1d(np.asarray(x, dtype=float)) for x in (z, g, c, eta)]
    n = max(len(p) for p in pts)
    pts = [np.broadcast_to(p, (n,)) for p in pts]
    idx, wts = [], []
    for ax, x in zip(table.axes, pts):
        if len(ax) == 1:
            idx.append(np.zeros(n, np.int64)); wts.append(np.zeros(n)); continue
        xc = np.clip(x, ax[0], ax[-1])
        i = np.clip(np.searchsorted(ax, xc, side="right") - 1, 0, len(ax) - 2)
        d = ax[i + 1] - ax[i]
        w = np.where(d > 0, (xc - ax[i]) / np.where(d > 0, d, 1.0), 0.0)
        w = np.where(x >= ax[-1], 1.0, np.where(x <= ax[0], 0.0, w))
        idx.append(i); wts.append(w)
    vals = table.values[..., list(cols)]
    out = np.zeros((n, len(cols)))
    for corner in range(16):
        w = np.ones(n)
        sl = []
        skip = False
        for d in range(4):
            bit = (corner >> d) & 1
            if len(table.axes[d]) == 1:
                if bit:
                    skip = True
                    break
                sl.append(idx[d]); continue
            w = w * (wts[d] if bit else 1.0 - wts[d])
            sl.append(idx[d] + bit)
        if skip:
            continue
        out += w[:, None] * vals[sl[0], sl[1], sl[2], sl[3]]
    return out
