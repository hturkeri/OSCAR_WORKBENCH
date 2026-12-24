"""Small display buffers for the verified mesh. Never change solver arrays."""
import csv
from pathlib import Path
import numpy as np

def read_targets(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    return {int(row["cell"]): row for row in rows}


def surface(mesh, faces):
    """Copy only points referenced by this display layer, in millimetres."""
    faces = np.asarray(faces, dtype=np.int32)
    offsets = mesh["offsets"]
    lengths = offsets[faces + 1] - offsets[faces]
    starts = np.empty(len(faces) + 1, dtype=np.int64)
    starts[0] = 0
    np.cumsum(lengths, out=starts[1:])
    positions = np.arange(starts[-1]) + np.repeat(offsets[faces] - starts[:-1], lengths)
    nodes, conn = np.unique(mesh["conn"][positions], return_inverse=True)
    return mesh["points"][nodes] * 1000., starts, conn.astype(np.int64, copy=False)


def target_faces(mesh, cells):
    """Map cell ids to their incident faces in bounded chunks."""
    cells = np.asarray(cells, dtype=np.int32)
    owners, neighbours = mesh["owner"], mesh["neighbour"]
    size = 1 + max(int(owners.max()), int(neighbours.max(initial=-1)))
    if np.any(cells < 0) or np.any(cells >= size):
        raise ValueError("Hedef hücre listesi bu ağla uyuşmuyor.")
    wanted = np.zeros(size, dtype=bool)
    wanted[cells] = True
    result = {int(c): [] for c in cells}
    for values in (owners, neighbours):
        for start in range(0, len(values), 1_000_000):
            block = values[start:start + 1_000_000]
            for j in np.flatnonzero(wanted[block]):
                result[int(block[j])].append(start + int(j))
    if any(len(f) < 4 for f in result.values()):
        raise ValueError("Hedef hücre yüzleri eksik.")
    return result


def layers(mesh, rows):
    mapping = target_faces(mesh, list(rows))
    groups = (set(), set())
    for c, faces in mapping.items():
        groups[int(rows[c]["mask20"]) == 15].update(faces)
    # Draw a shared face only once, giving priority to cells with all four issues.
    groups[0].difference_update(groups[1])
    boundary = np.arange(len(mesh["neighbour"]), len(mesh["owner"]), dtype=np.int32)
    buffers = [surface(mesh, boundary)]
    buffers.extend(surface(mesh, np.array(sorted(g), dtype=np.int32)) for g in groups)
    return mapping, buffers

