"""Read boundary faces from a standard static ASCII polyMesh."""
from __future__ import annotations

from array import array
from collections import deque
from contextlib import contextmanager
import mmap
from pathlib import Path
import re

import numpy as np
import pyvista as pv

from .polymesh import polymesh_dir, read_boundary, read_regions, region_patches


@contextmanager
def _ascii_list(path: Path, classes: tuple[bytes, ...]):
    with path.open("rb") as stream:
        header = stream.read(65536)
        foam = re.search(rb"FoamFile\s*\{([^}]+)\}", header)
        if not foam or not re.search(rb"\bformat\s+ascii\s*;", foam[1]):
            raise ValueError(f"Unsupported ASCII preview input: {path.name}")
        cls = re.search(rb"\bclass\s+(\w+)\s*;", foam[1])
        start = re.search(rb"(?m)^\s*(\d+)[ \t]*\r?\n[ \t]*\([ \t]*\r?\n",
                          header[foam.end():])
        if not cls or cls[1] not in classes or not start:
            raise ValueError(f"Unsupported list layout: {path.name}")
        offset = foam.end() + start.end()
        stream.seek(offset)
        yield stream, int(start[1]), offset


def _record(stream) -> bytes:
    for raw in iter(stream.readline, b""):
        if line := raw.strip():
            return line
    raise ValueError("Unexpected end of mesh list")


def read_ascii_boundary(case: Path) -> dict[str, pv.PolyData]:
    """Return boundary polygons without allocating the volume connectivity."""
    regions = read_regions(case)
    if not regions:
        return _read_boundary_faces(case)
    faces = {region: _read_boundary_faces(case, region) for region, _ in regions}
    return {pt.name: faces[pt.region][pt.patch] for pt in region_patches(case, regions)
            if pt.patch in faces[pt.region]}


def _read_boundary_faces(case: Path, region: str = "") -> dict[str, pv.PolyData]:
    mesh = polymesh_dir(case, region)
    patches = sorted((p for p in read_boundary(case, region) if p.n_faces),
                     key=lambda p: p.start_face)
    if not patches:
        raise ValueError("No boundary faces")
    patch_faces = {}
    with _ascii_list(mesh / "faces", (b"faceList",)) as (stream, count, offset):
        first = patches[0].start_face
        expected = first
        for patch in patches:
            if patch.start_face != expected or patch.n_faces < 0:
                raise ValueError("Noncontiguous boundary face ranges")
            expected += patch.n_faces
        if first < 0 or expected != count:
            raise ValueError("Boundary ranges do not cover the tail of the face list")
        with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
            end = data.rfind(b"\n)", offset)
            if end < 0:
                raise ValueError("Missing face list terminator")
            boundary_count = count - first
            pattern = re.compile(rb"(?m)^[ \t]*(\d+)\s*\(([0-9 \t\r\n]+)\)")
            span = max(65536, boundary_count * 64)
            while True:
                start = max(offset, end - span)
                matches = deque(pattern.finditer(data, start, end), maxlen=boundary_count)
                if len(matches) == boundary_count:
                    break
                if start == offset:
                    raise ValueError("Incomplete boundary face list")
                span *= 2

            previous_end = None
            for patch in patches:
                lengths, vertices = array("q"), array("q")
                for _ in range(patch.n_faces):
                    match = matches.popleft()
                    if previous_end is not None and data[previous_end:match.start()].strip():
                        raise ValueError("Unsupported face record")
                    labels = match[2].split()
                    if int(match[1]) != len(labels) or len(labels) < 3:
                        raise ValueError("Invalid face vertex count")
                    lengths.append(len(labels))
                    vertices.extend(map(int, labels))
                    previous_end = match.end()
                patch_faces[patch.name] = (np.asarray(lengths), np.asarray(vertices))
            if data[previous_end:end].strip():
                raise ValueError("Unsupported face list terminator")
    used = np.unique(np.concatenate([vertices for _, vertices in patch_faces.values()]))
    xyz = np.empty((len(used), 3), dtype=np.float64)
    with _ascii_list(mesh / "points", (b"vectorField", b"pointField")) as (stream, count, _):
        if used[0] < 0 or used[-1] >= count:
            raise ValueError("Boundary references an invalid point")
        wanted = iter(enumerate(used))
        destination, point_id = next(wanted)
        for index in range(count):
            line = _record(stream)
            if not line.startswith(b"(") or not line.endswith(b")"):
                raise ValueError("Unsupported point record")
            if index == point_id:
                coords = line[1:-1].split()
                if len(coords) != 3:
                    raise ValueError("Invalid point coordinates")
                xyz[destination] = [float(coord) for coord in coords]
                destination, point_id = next(wanted, (None, -1))
        if _record(stream) != b")":
            raise ValueError("Missing point list terminator")

    result = {}
    for name, (lengths, vertices) in patch_faces.items():
        local, inverse = np.unique(vertices, return_inverse=True)
        packed = np.empty(len(lengths) + len(vertices), dtype=np.int64)
        starts = np.r_[0, np.cumsum(lengths[:-1] + 1)]
        connectivity = np.ones(len(packed), dtype=bool)
        connectivity[starts] = False
        packed[starts] = lengths
        packed[connectivity] = inverse
        result[name] = pv.PolyData(xyz[np.searchsorted(used, local)], packed)
    return result
