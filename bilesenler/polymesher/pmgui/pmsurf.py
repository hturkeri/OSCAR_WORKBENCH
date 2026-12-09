"""Reader of polyMesher's saved surface mesh (surface.pmsurf, pm_surfreuse.hpp; docs/yuzey_yeniden_kullanim.md).

The file is a text header ("PMYUZEY 1", "key value" lines, among them `msh_bayt N`) followed by N bytes of a Gmsh
MSH 4.1 binary mesh with parametric coordinates. Only what the GUI draws is read: the nodes and the triangles, with
the CAD face (Gmsh surface entity tag) of each triangle - the same (points, triangles, face) triple that
`_read_vtk` gives for surface.vtk. Used by the watch mode to show the surface mesh of a running full mesh job as
soon as its SURFACE stage ends (the full run writes no surface.vtk).
"""
from __future__ import annotations

import os
import struct

import numpy as np

MAGIC = b"PMYUZEY"


def _header(data: bytes) -> tuple[dict, int]:
    """The header's keys and the offset of the MSH part."""
    if not data.startswith(MAGIC):
        raise IOError("surface.pmsurf değil (PMYUZEY başlığı yok)")
    at = data.find(b"$MeshFormat")
    if at < 0:
        raise IOError("surface.pmsurf: MSH bölümü bulunamadı")
    keys = {}
    for line in data[:at].decode("utf-8", "replace").splitlines():
        k, _, v = line.partition(" ")
        if k and k not in keys:
            keys[k] = v.strip()
    return keys, at


def _section(msh: bytes, name: str, start: int = 0) -> tuple[int, int]:
    """Byte range of a section's body (after '$Name\\n', before '\\n$EndName')."""
    head = b"$" + name.encode() + b"\n"
    a = msh.find(head, start)
    if a < 0:
        raise IOError(f"surface.pmsurf: ${name} bölümü yok")
    a += len(head)
    b = msh.find(b"$End" + name.encode(), a)
    if b < 0:
        raise IOError(f"surface.pmsurf: $End{name} yok")
    return a, b


def read_pmsurf(path: str | os.PathLike):
    """(points float64 (n,3), triangles int64 (m,3) as 0-based point rows, face int32 (m,)) of a .pmsurf file."""
    with open(path, "rb") as fh:
        data = fh.read()
    keys, at = _header(data)
    n = int(keys.get("msh_bayt") or 0)
    msh = data[at:at + n] if n > 0 else data[at:]
    a, b = _section(msh, "MeshFormat")
    first = msh[a:b].split(b"\n", 1)[0].split()
    version, ftype, dsize = first[0], int(first[1]), int(first[2])
    if not version.startswith(b"4.1") or ftype != 1:
        raise IOError(f"surface.pmsurf: desteklenmeyen MSH biçimi ({version.decode()}, ikili={ftype})")
    sz = {8: "q", 4: "i"}[dsize]
    little = struct.unpack("<i", msh[a + len(msh[a:b].split(b"\n", 1)[0]) + 1:][:4])[0] == 1
    e = "<" if little else ">"

    # $Nodes
    p, end = _section(msh, "Nodes")
    nblocks, nnodes, _mn, _mx = struct.unpack_from(e + sz * 4, msh, p)
    p += 4 * dsize
    tags = np.empty(nnodes, dtype=np.int64)
    pts = np.empty((nnodes, 3), dtype=np.float64)
    k = 0
    for _ in range(nblocks):
        dim, _tag, parametric = struct.unpack_from(e + "iii", msh, p)
        p += 12
        (cnt,) = struct.unpack_from(e + sz, msh, p)
        p += dsize
        tags[k:k + cnt] = np.frombuffer(msh, dtype=np.dtype(e + sz), count=cnt, offset=p)
        p += cnt * dsize
        w = 3 + (dim if parametric else 0)
        xyz = np.frombuffer(msh, dtype=np.dtype(e + "d"), count=cnt * w, offset=p).reshape(cnt, w)
        p += cnt * w * 8
        pts[k:k + cnt] = xyz[:, :3]
        k += cnt
    if p > end:
        raise IOError("surface.pmsurf: $Nodes bölümü bozuk")

    # $Elements: triangles (type 2) only
    p, end = _section(msh, "Elements", end)
    nblocks, _nel, _mn, _mx = struct.unpack_from(e + sz * 4, msh, p)
    p += 4 * dsize
    nper = {1: 2, 2: 3, 3: 4, 4: 4, 15: 1, 8: 3, 9: 6}
    tri_blocks, face_blocks = [], []
    for _ in range(nblocks):
        _dim, etag, etype = struct.unpack_from(e + "iii", msh, p)
        p += 12
        (cnt,) = struct.unpack_from(e + sz, msh, p)
        p += dsize
        if etype not in nper:
            raise IOError(f"surface.pmsurf: bilinmeyen eleman türü {etype}")
        w = 1 + nper[etype]
        rows = np.frombuffer(msh, dtype=np.dtype(e + sz), count=cnt * w, offset=p).reshape(cnt, w)
        p += cnt * w * dsize
        if etype == 2:
            tri_blocks.append(rows[:, 1:])
            face_blocks.append(np.full(cnt, etag, dtype=np.int32))
    if p > end:
        raise IOError("surface.pmsurf: $Elements bölümü bozuk")
    if not tri_blocks:
        raise IOError("surface.pmsurf: üçgen yok")
    tri_tags = np.concatenate(tri_blocks)
    face = np.concatenate(face_blocks)

    # node tags -> point rows
    order = np.argsort(tags)
    stags = tags[order]
    rows = np.searchsorted(stags, tri_tags)
    rows = np.clip(rows, 0, len(stags) - 1)
    if not np.array_equal(stags[rows], tri_tags):
        raise IOError("surface.pmsurf: üçgenlerin düğümlerinden bazıları yok")
    tris = order[rows].astype(np.int64)
    return pts, tris, face
