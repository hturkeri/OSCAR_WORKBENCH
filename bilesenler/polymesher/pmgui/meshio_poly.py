"""Polyhedral mesh model for quality evaluation (numpy only; no Qt / VTK / h5py at import time).

Data model
----------
A :class:`PolyMesh` stores a finite-volume mesh in the OpenFOAM polyMesh convention as flat numpy arrays:

* ``points``        (N, 3) float64
* ``face_offsets``  (nF + 1) int64 and ``face_nodes`` (M) int64: face -> point CSR.  The vertex order of a face
  defines its area vector by the right-hand rule; it points out of the owner cell (into the neighbour).
* ``owner``         (nF) int64, ``neighbour`` (nInternal) int64: internal faces come first (OpenFOAM layout).
* ``patches``       list of :class:`Patch` (name, type, start, size) covering the boundary faces in order.

Entity IDs are stable: a face ID is the OpenFOAM face index (position in ``faces``), a cell ID the OpenFOAM cell
index.  For Fluent files read with :func:`read_fluent_h5` the faces are re-ordered internal-first; the original
(1-based) Fluent IDs are kept in ``native_face_ids`` / ``native_cell_ids``.  IDs are never VTK triangle IDs.

Cell type codes (:data:`CELL_TYPE_NAMES`) come from a topological classification (face counts, face sizes and
the Euler characteristic of the cell surface) unless the file declares element types (Fluent ``ctype``), in which
case the declared type is what the Fluent-family metrics see (``cell_types``) and the topological one stays
available as ``topological_cell_types``.

The mesh fingerprint (:func:`mesh_fingerprint`) is the SHA-256 hex digest of the bytes of the polyMesh files
``points``, ``faces``, ``owner``, ``neighbour``, ``boundary`` concatenated in that order (shared definition with
the revision store).
"""
from __future__ import annotations

import hashlib
import os
import re
import warnings
from dataclasses import dataclass, field
from functools import cached_property

import numpy as np

# ----------------------------------------------------------------------------------------------- type codes
TET, PYRAMID, PRISM, HEX, POLYPRISM, POLYHEDRON = range(6)
CELL_TYPE_NAMES = ("tet", "pyramid", "prism", "hex", "polyprism", "polyhedron")
CELL_TYPE_LABELS_TR = {
    "tet": "tetra (tet)", "pyramid": "piramit (pyramid)", "prism": "üçgen prizma (wedge/prism)",
    "hex": "altıyüzlü (hex)", "polyprism": "çokgen prizma (polygonal prism, BL)", "polyhedron": "genel çokyüzlü (polyhedron)",
}
TRI, QUAD, POLYGON = range(3)
FACE_TYPE_NAMES = ("tri", "quad", "polygon")

# Fluent element type codes (msh / msh.h5 'elementType') -> our cell type code
_FLUENT_CTYPE = {2: TET, 4: HEX, 5: PYRAMID, 6: PRISM, 7: POLYHEDRON}
# Fluent face zone types -> OpenFOAM-like patch type words (only for display / grouping)
_FLUENT_ZONE_TYPE = {2: "interior", 3: "wall", 4: "patch", 5: "patch", 7: "symmetry", 10: "patch", 20: "patch",
                     24: "interface", 36: "patch", 37: "patch", 12: "cyclic", 8: "cyclic", 31: "patch"}

FINGERPRINT_FILES = ("points", "faces", "owner", "neighbour", "boundary")


class MeshFormatError(ValueError):
    """The mesh files cannot be read (unsupported format or inconsistent sizes)."""


@dataclass
class Patch:
    name: str
    type: str
    start: int
    size: int
    extra: dict = field(default_factory=dict)  # remaining dictionary entries (neighbourPatch, transform, ...)

    @property
    def stop(self):
        return self.start + self.size


class PolyMesh:
    """Flat-array polyhedral mesh (see the module docstring).  Immutable by convention: derived arrays are cached."""

    def __init__(self, points, face_offsets, face_nodes, owner, neighbour, patches, n_cells=None, *,
                 source="", length_unit="m", native_face_ids=None, native_cell_ids=None,
                 declared_cell_types=None, polymesh_dir=None, notes=()):
        self.points = np.ascontiguousarray(points, dtype=np.float64).reshape(-1, 3)
        self.face_offsets = np.ascontiguousarray(face_offsets, dtype=np.int64)
        self.face_nodes = np.ascontiguousarray(face_nodes, dtype=np.int64)
        self.owner = np.ascontiguousarray(owner, dtype=np.int64)
        self.neighbour = np.ascontiguousarray(neighbour, dtype=np.int64)
        self.patches = list(patches)
        if n_cells is None:
            n_cells = 0
            if len(self.owner):
                n_cells = int(self.owner.max()) + 1
            if len(self.neighbour):
                n_cells = max(n_cells, int(self.neighbour.max()) + 1)
        self.n_cells = int(n_cells)
        self.source = str(source)
        self.length_unit = length_unit
        self.native_face_ids = native_face_ids
        self.native_cell_ids = native_cell_ids
        self.declared_cell_types = declared_cell_types
        self.polymesh_dir = polymesh_dir
        self.notes = list(notes)

    # ------------------------------------------------------------------------------------- sizes
    @property
    def n_points(self):
        return len(self.points)

    @property
    def n_faces(self):
        return len(self.face_offsets) - 1

    @property
    def n_internal(self):
        return len(self.neighbour)

    @cached_property
    def face_sizes(self):
        return np.diff(self.face_offsets)

    @cached_property
    def face_patch(self):
        """Patch index of every face, -1 for internal faces (and for boundary faces no patch covers)."""
        fp = np.full(self.n_faces, -1, dtype=np.int64)
        for k, p in enumerate(self.patches):
            fp[p.start:p.stop] = k
        return fp

    def patch_index(self, name):
        for k, p in enumerate(self.patches):
            if p.name == name:
                return k
        raise KeyError(f"patch '{name}' yok (mevcut: {', '.join(p.name for p in self.patches)})")

    # ------------------------------------------------------------------------------------- connectivity
    @cached_property
    def cell_faces(self):
        """(offsets (nC+1), faces) CSR: faces of every cell, ascending face index within a cell."""
        nf, ni = self.n_faces, self.n_internal
        cells = np.concatenate([self.owner, self.neighbour])
        faces = np.concatenate([np.arange(nf, dtype=np.int64), np.arange(ni, dtype=np.int64)])
        order = np.lexsort((faces, cells))
        cnt = np.bincount(cells, minlength=self.n_cells) if len(cells) else np.zeros(self.n_cells, np.int64)
        offs = np.zeros(self.n_cells + 1, dtype=np.int64)
        np.cumsum(cnt, out=offs[1:])
        return offs, faces[order]

    @cached_property
    def cell_n_faces(self):
        return np.diff(self.cell_faces[0])

    def _cell_sum(self, face_values):
        """Sum of a per-face quantity over the faces of every cell (owner + neighbour side)."""
        s = np.bincount(self.owner, face_values, self.n_cells)
        if self.n_internal:
            s += np.bincount(self.neighbour, face_values[:self.n_internal], self.n_cells)
        return s

    @cached_property
    def face_types(self):
        sz = self.face_sizes
        t = np.full(len(sz), POLYGON, dtype=np.int8)
        t[sz == 3] = TRI
        t[sz == 4] = QUAD
        return t

    @cached_property
    def topological_cell_types(self):
        """Classification from face counts/sizes and the Euler characteristic (V - E + F = 2).

        tet: 4 triangles; pyramid: 4 triangles + 1 quad; prism: 2 triangles + 3 quads; hex: 6 quads;
        polyprism: two n-gon caps (n >= 5, same size) + n quads with 2n vertices (prismatic boundary-layer
        cell of a polyhedral mesh); everything else: polyhedron."""
        sz = self.face_sizes.astype(np.float64)
        nfc = self.cell_n_faces
        ntri = np.rint(self._cell_sum((sz == 3).astype(np.float64))).astype(np.int64)
        nquad = np.rint(self._cell_sum((sz == 4).astype(np.float64))).astype(np.int64)
        ssum = np.rint(self._cell_sum(sz)).astype(np.int64)
        nonq = sz != 4
        # largest non-quad face per cell
        mx = np.zeros(self.n_cells, dtype=np.int64)
        f_nonq = np.flatnonzero(nonq)
        if len(f_nonq):
            np.maximum.at(mx, self.owner[f_nonq], self.face_sizes[f_nonq])
            fi = f_nonq[f_nonq < self.n_internal]
            np.maximum.at(mx, self.neighbour[fi], self.face_sizes[fi])
        nverts = 2 + ssum // 2 - nfc  # Euler characteristic of a closed genus-0 cell surface
        t = np.full(self.n_cells, POLYHEDRON, dtype=np.int8)
        t[(nfc == 4) & (ntri == 4)] = TET
        t[(nfc == 5) & (ntri == 4) & (nquad == 1)] = PYRAMID
        t[(nfc == 5) & (ntri == 2) & (nquad == 3)] = PRISM
        t[(nfc == 6) & (nquad == 6)] = HEX
        n = nfc - 2
        pp = (nfc >= 7) & (nquad == n) & (ssum - 4 * nquad == 2 * n) & (mx == n) & (nverts == 2 * n)
        t[pp] = POLYPRISM
        return t

    @cached_property
    def cell_types(self):
        """Cell type seen by the evaluators: the declared element type if the file has one, else topological."""
        if self.declared_cell_types is not None:
            return np.asarray(self.declared_cell_types, dtype=np.int8)
        return self.topological_cell_types

    @cached_property
    def boundary_edges(self):
        """Edges of the boundary surface: (edge_nodes (nE,2), edge_faces CSR (offsets, boundary face ids)).

        Built from all boundary faces (all patches).  Used by free/multi-face checks, dihedral angle and size
        change of boundary faces."""
        nb = self.n_faces - self.n_internal
        if nb == 0:
            return np.zeros((0, 2), np.int64), (np.zeros(1, np.int64), np.zeros(0, np.int64))
        f0 = self.n_internal
        a0, a1 = self.face_offsets[f0], self.face_offsets[-1]
        nodes = self.face_nodes[a0:a1]
        sizes = self.face_sizes[f0:]
        fid = np.repeat(np.arange(f0, self.n_faces, dtype=np.int64), sizes)
        starts = self.face_offsets[f0:-1] - a0
        nxt = np.arange(1, len(nodes) + 1, dtype=np.int64)
        nxt[starts + sizes - 1] = starts
        a, b = nodes, nodes[nxt]
        lo, hi = np.minimum(a, b), np.maximum(a, b)
        key = lo * np.int64(self.n_points) + hi
        uniq, inv = np.unique(key, return_inverse=True)
        order = np.argsort(inv, kind="stable")
        cnt = np.bincount(inv, minlength=len(uniq))
        offs = np.zeros(len(uniq) + 1, np.int64)
        np.cumsum(cnt, out=offs[1:])
        edges = np.stack([uniq // self.n_points, uniq % self.n_points], axis=1)
        return edges, (offs, fid[order])

    def summary_counts(self):
        ct = np.bincount(self.cell_types, minlength=len(CELL_TYPE_NAMES)) if self.n_cells else np.zeros(6, int)
        ft = np.bincount(self.face_types, minlength=3) if self.n_faces else np.zeros(3, int)
        return {
            "points": self.n_points, "faces": self.n_faces, "internal_faces": self.n_internal, "cells": self.n_cells,
            "cell_types": {CELL_TYPE_NAMES[i]: int(ct[i]) for i in range(len(CELL_TYPE_NAMES))},
            "face_types": {FACE_TYPE_NAMES[i]: int(ft[i]) for i in range(3)},
            "patches": [{"name": p.name, "type": p.type, "start": p.start, "size": p.size} for p in self.patches],
        }


# ============================================================================================ OpenFOAM reader
_PAREN_TO_SPACE = bytes.maketrans(b"()", b"  ")


def _strip_comments(s: bytes) -> bytes:
    if b"/*" in s:
        s = re.sub(rb"/\*.*?\*/", b" ", s, flags=re.S)
    if b"//" in s:
        s = re.sub(rb"//[^\n]*", b" ", s)
    return s


def _read_foam_file(path):
    """(header dict, bytes after the FoamFile header) of an ASCII OpenFOAM file; .gz accepted."""
    if not os.path.exists(path) and os.path.exists(path + ".gz"):
        path = path + ".gz"
    if path.endswith(".gz"):
        import gzip
        with gzip.open(path, "rb") as f:
            s = f.read()
    else:
        with open(path, "rb") as f:
            s = f.read()
    i = s.find(b"FoamFile")
    if i < 0:
        raise MeshFormatError(f"{path}: FoamFile başlığı yok")
    j = s.index(b"}", i)
    head = _strip_comments(s[s.index(b"{", i) + 1:j]).decode("latin-1")
    arch = re.search(r'arch\s+"([^"]*)"', head)  # contains ';' -> not caught by the generic key/value regex
    head = re.sub(r'arch\s+"[^"]*";', "", head)
    hdr = dict(re.findall(r"(\w+)\s+([^;]+);", head))
    hdr["format"] = hdr.get("format", "ascii").strip()
    if hdr["format"] not in ("ascii", "binary"):
        raise MeshFormatError(f"{path}: bilinmeyen polyMesh biçimi {hdr['format']}")
    if arch:
        hdr["arch"] = arch.group(1)
    return hdr, s[j + 1:]


def _bin_dtypes(hdr, path=""):
    """(label dtype, scalar dtype) of a binary OpenFOAM file from its arch string ('LSB;label=32;scalar=64')."""
    arch = hdr.get("arch", "LSB;label=32;scalar=64")
    m = re.fullmatch(r"\s*(LSB|MSB);label=(32|64);scalar=(32|64)\s*", arch)
    if not m:
        raise MeshFormatError(f"{path}: arch dizgesi anlaşılamadı: {arch!r}")
    e = "<" if m.group(1) == "LSB" else ">"
    return np.dtype(f"{e}i{int(m.group(2)) // 8}"), np.dtype(f"{e}f{int(m.group(3)) // 8}")


def _bin_list(rest, dtype, width=1):
    """Binary list 'N\\n(' + N*width items + ')' at the start of rest -> (array (N[, width]), bytes after the closing ')')."""
    rest = rest.lstrip()
    while rest.startswith(b"//") or rest.startswith(b"/*"):  # comments between lists
        rest = rest[rest.index(b"\n") + 1:].lstrip() if rest.startswith(b"//") else rest[rest.index(b"*/") + 2:].lstrip()
    m = re.match(rb"(\d+)\s*(\()?", rest)
    if not m:
        raise MeshFormatError("binary liste: boyut bulunamadı")
    n = int(m.group(1))
    if n == 0:  # OpenFOAM writes an empty binary list as "0" without parentheses; "0()" accepted too
        rest = rest[m.end():]
        if m.group(2):
            rest = rest[rest.index(b")") + 1:]
        return np.zeros((0, width) if width > 1 else 0, dtype.newbyteorder("=")), rest
    if not m.group(2):
        raise MeshFormatError("binary liste: boyuttan sonra '(' yok")
    i = m.end() - 1
    nb = n * width * dtype.itemsize
    if len(rest) < i + 1 + nb + 1 or rest[i + 1 + nb:i + 2 + nb] != b")":
        raise MeshFormatError("binary liste kesik ya da bozuk (kapanış ')' yok)")
    a = np.frombuffer(rest, dtype=dtype, count=n * width, offset=i + 1)
    a = a.astype(dtype.newbyteorder("="), copy=False)
    return (a.reshape(n, width) if width > 1 else a), rest[i + 2 + nb:]


def _list_body(rest):
    """(declared size, bytes between the outer parentheses) of a list after the header."""
    rest = rest.lstrip()
    # skip comment lines before the size
    while rest.startswith(b"//") or rest.startswith(b"/*"):
        if rest.startswith(b"//"):
            rest = rest[rest.index(b"\n") + 1:].lstrip()
        else:
            rest = rest[rest.index(b"*/") + 2:].lstrip()
    i = rest.index(b"(")
    head = rest[:i].split()
    n = -1
    if head:
        try:
            n = int(head[-1])
        except ValueError:
            n = -1
    if n >= 0 and b"{" in rest[:i + 2]:
        raise MeshFormatError("uniform list syntax n{...} desteklenmiyor")
    return n, rest[i + 1:rest.rindex(b")")]


def _numbers(text, dtype, count=-1):
    text = text.translate(_PAREN_TO_SPACE)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            a = np.fromstring(text, dtype=dtype, sep=" ")
        except ValueError:
            a = np.zeros(0, dtype)
    if count >= 0 and a.size == count:
        return a
    return np.array(text.split(), dtype=dtype)


def _face_list(body):
    """faceList body 'n(a b c ...)' -> (offsets (nF+1), nodes)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        a = np.fromstring(body.replace(b"(", b" -1 ").replace(b")", b" "), dtype=np.int64, sep=" ")
    mark = np.flatnonzero(a < 0)
    flat = a[a >= 0]
    sizepos = mark - np.arange(len(mark)) - 1  # position of each size entry in flat
    ok = len(sizepos) == 0 or sizepos[0] == 0
    if ok and len(sizepos):
        nxt = np.append(sizepos[1:], len(flat))
        ok = bool(np.all(nxt - sizepos == flat[sizepos] + 1))
    if not ok:  # slow sequential scan
        flat = _numbers(body, np.int64)
        pos, i = [], 0
        while i < len(flat):
            pos.append(i)
            i += int(flat[i]) + 1
        sizepos = np.array(pos, dtype=np.int64)
    sizes = flat[sizepos] if len(sizepos) else np.zeros(0, np.int64)
    keep = np.ones(len(flat), dtype=bool)
    keep[sizepos] = False
    offs = np.zeros(len(sizes) + 1, np.int64)
    np.cumsum(sizes, out=offs[1:])
    return offs, flat[keep]


def _parse_boundary(path):
    hdr, rest = _read_foam_file(path)
    txt = _strip_comments(rest).decode("latin-1")
    i = txt.index("(")
    body = txt[i + 1:txt.rindex(")")]
    patches = []
    for m in re.finditer(r"([^\s{}();]+)\s*\{([^}]*)\}", body):
        d = {}
        for k, v in re.findall(r"(\w+)\s+([^;]*);", m.group(2)):
            d[k] = v.strip()
        try:
            p = Patch(m.group(1), d.pop("type"), int(d.pop("startFace")), int(d.pop("nFaces")), d)
        except KeyError as e:
            raise MeshFormatError(f"{path}: patch {m.group(1)} içinde {e} yok") from None
        patches.append(p)
    return patches


def resolve_polymesh_dir(path):
    """Accept a case dir, its constant dir or the polyMesh dir itself."""
    p = os.path.abspath(path)
    for cand in (p, os.path.join(p, "polyMesh"), os.path.join(p, "constant", "polyMesh")):
        if os.path.isfile(os.path.join(cand, "faces")) or os.path.isfile(os.path.join(cand, "faces.gz")):
            return cand
    raise MeshFormatError(f"{path}: constant/polyMesh bulunamadı")


def read_openfoam_polymesh(path) -> PolyMesh:
    """Read an ASCII OpenFOAM polyMesh (points, faces [faceList or faceCompactList], owner, neighbour, boundary)."""
    d = resolve_polymesh_dir(path)
    hp, rest = _read_foam_file(os.path.join(d, "points"))
    if hp["format"] == "binary":
        return _read_openfoam_binary(d)
    n, body = _list_body(rest)
    pts = _numbers(body, np.float64, 3 * n if n >= 0 else -1)
    if pts.size % 3:
        raise MeshFormatError("points: koordinat sayısı 3'ün katı değil")
    pts = pts.reshape(-1, 3)
    if n >= 0 and len(pts) != n:
        raise MeshFormatError(f"points: {len(pts)} okundu, {n} bildirildi")
    hdr, rest = _read_foam_file(os.path.join(d, "faces"))
    if "Compact" in hdr.get("class", ""):
        n1, b1 = _list_body(rest)
        offs = _numbers(b1, np.int64, n1)
        tail = rest[rest.index(b1) + len(b1) + 1:]
        n2, b2 = _list_body(tail)
        nodes = _numbers(b2, np.int64, n2)
        nf = len(offs) - 1
    else:
        nf, body = _list_body(rest)
        offs, nodes = _face_list(body)
        if nf >= 0 and len(offs) - 1 != nf:
            raise MeshFormatError(f"faces: {len(offs) - 1} okundu, {nf} bildirildi")
        nf = len(offs) - 1
    _, rest = _read_foam_file(os.path.join(d, "owner"))
    n, body = _list_body(rest)
    owner = _numbers(body, np.int64, n)
    _, rest = _read_foam_file(os.path.join(d, "neighbour"))
    n, body = _list_body(rest)
    neigh = _numbers(body, np.int64, n)
    if len(owner) != nf:
        raise MeshFormatError(f"owner: {len(owner)} giriş, {nf} yüz")
    patches = _parse_boundary(os.path.join(d, "boundary"))
    return PolyMesh(pts, offs, nodes, owner, neigh, patches, source=d, length_unit="m", polymesh_dir=d)


def _read_openfoam_binary(d) -> PolyMesh:
    """Binary polyMesh (format binary; arch LSB|MSB;label=32|64;scalar=32|64); faces as faceCompactList or faceList."""
    if all(os.path.isfile(os.path.join(d, n)) for n in FINGERPRINT_FILES):  # uncompressed: read straight from the files
        from . import foam_binary
        try:
            m = foam_binary.read_binary_polymesh(d)
        except foam_binary.BinaryFormatError as e:
            raise MeshFormatError(str(e)) from None
        patches = [Patch(q["name"], q["type"], q["startFace"], q["nFaces"], q["extra"]) for q in m["patches"]]
        return PolyMesh(m["points"], m["offsets"].astype(np.int64), m["conn"].astype(np.int64),
                        m["owner"].astype(np.int64), m["neighbour"].astype(np.int64), patches, source=d,
                        length_unit="m", polymesh_dir=d)
    hp, rest = _read_foam_file(os.path.join(d, "points"))
    _, sdt = _bin_dtypes(hp, "points")
    pts, _ = _bin_list(rest, sdt, 3)
    pts = pts.astype(np.float64)
    hf, rest = _read_foam_file(os.path.join(d, "faces"))
    ldt, _ = _bin_dtypes(hf, "faces")
    if "Compact" in hf.get("class", ""):
        offs, rest = _bin_list(rest, ldt)
        nodes, _ = _bin_list(rest, ldt)
        offs = offs.astype(np.int64)
        nodes = nodes.astype(np.int64)
        if len(offs) == 0 or offs[0] != 0 or offs[-1] != len(nodes):
            raise MeshFormatError("faces: faceCompactList kayıtları tutarsız")
    else:  # faceList in binary: each face is a size-prefixed binary label list
        raise MeshFormatError("binary faceList desteklenmiyor (faceCompactList bekleniyor)")
    ho, rest = _read_foam_file(os.path.join(d, "owner"))
    owner, _ = _bin_list(rest, _bin_dtypes(ho, "owner")[0])
    hn, rest = _read_foam_file(os.path.join(d, "neighbour"))
    neigh, _ = _bin_list(rest, _bin_dtypes(hn, "neighbour")[0])
    nf = len(offs) - 1
    if len(owner) != nf:
        raise MeshFormatError(f"owner: {len(owner)} giriş, {nf} yüz")
    patches = _parse_boundary(os.path.join(d, "boundary"))
    return PolyMesh(pts, offs, nodes, owner.astype(np.int64), neigh.astype(np.int64), patches, source=d,
                    length_unit="m", polymesh_dir=d)


def mesh_fingerprint(polymesh_dir, chunk=1 << 20):
    """SHA-256 hex digest of the bytes of points, faces, owner, neighbour, boundary (in that order), streamed.

    A file stored compressed (``faces.gz``) contributes its stored bytes."""
    d = resolve_polymesh_dir(polymesh_dir)
    h = hashlib.sha256()
    for name in FINGERPRINT_FILES:
        p = os.path.join(d, name)
        if not os.path.exists(p) and os.path.exists(p + ".gz"):
            p += ".gz"
        with open(p, "rb") as f:
            while True:
                b = f.read(chunk)
                if not b:
                    break
                h.update(b)
    return h.hexdigest()


def file_sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


# ============================================================================================ Fluent .msh.h5
def read_fluent_h5(path) -> PolyMesh:
    """Reader for Fluent CFF mesh files (.msh.h5): nodes, faces (node lists, c0/c1), face zones, cell types.

    Needs h5py (imported lazily; not part of the product environment).  Faces are re-ordered internal-first;
    Fluent IDs (1-based) are kept in native_face_ids / native_cell_ids.  The face orientation is normalised to
    the OpenFOAM convention (area vector out of the owner = c0) by a geometric majority test, recorded in notes.
    Coordinates are kept in the file's length unit (``length_unit``)."""
    import h5py  # lazy: reference/validation use only

    with h5py.File(path, "r") as h:
        m = h["meshes/1"]
        nc = int(m.attrs["cellCount"][0])
        nf = int(m.attrs["faceCount"][0])
        nn = int(m.attrs["nodeCount"][0])
        units = m.attrs["units"]
        units = units.decode() if isinstance(units, bytes) else str(units)
        xyz = np.empty((nn, 3))
        for g in m["nodes/coords"].values():
            xyz[int(g.attrs["minId"][0]) - 1:int(g.attrs["maxId"][0])] = g[:]
        c0 = np.zeros(nf, np.int64)
        c1 = np.zeros(nf, np.int64)
        counts = np.zeros(nf, np.int64)
        blocks = []
        for key in sorted(m["faces/nodes"], key=int):
            g = m["faces/nodes/" + key]
            a, b = int(g.attrs["minId"][0]) - 1, int(g.attrs["maxId"][0])
            counts[a:b] = g["nnodes"][:]
            blocks.append((a, g["nodes"][:].astype(np.int64) - 1))
            c0[a:b] = m["faces/c0/" + key][:]
            c1[a:b] = m["faces/c1/" + key][:]
        blocks.sort(key=lambda t: t[0])
        nodes = np.concatenate([b for _, b in blocks]) if blocks else np.zeros(0, np.int64)
        z = m["faces/zoneTopology"]
        names = z["name"][0]
        names = (names.decode() if isinstance(names, bytes) else str(names)).split(";")
        zones = [dict(name=nm, id=int(z["id"][i]), first=int(z["minId"][i]) - 1, last=int(z["maxId"][i]),
                      type=int(z["zoneType"][i])) for i, nm in enumerate(names)]
        ctype = np.full(nc, -1, np.int64)
        if "cells/ctype" in m:
            for g in m["cells/ctype"].values():
                et = int(g.attrs["elementType"][0])
                a, b = int(g.attrs["minId"][0]) - 1, int(g.attrs["maxId"][0])
                if et == 0 and "cell-types" in g:
                    ctype[a:b] = g["cell-types"][:]
                else:
                    ctype[a:b] = et
    offs = np.zeros(nf + 1, np.int64)
    np.cumsum(counts, out=offs[1:])
    internal = (c0 > 0) & (c1 > 0)
    # c1 == 0 marks a boundary face; a face with only c1 set is flipped so that the owner is always c0
    only1 = (c0 == 0) & (c1 > 0)
    if only1.any():
        c0[only1], c1[only1] = c1[only1], 0
        nodes = _reverse_faces(offs, nodes, only1)
    # order: internal faces (in file order) then boundary faces grouped by zone (file order)
    zone_of = np.full(nf, -1, np.int64)
    for k, zz in enumerate(zones):
        zone_of[zz["first"]:zz["last"]] = k
    bnd = np.flatnonzero(~internal)
    bnd = bnd[np.argsort(zone_of[bnd], kind="stable")]
    order = np.concatenate([np.flatnonzero(internal), bnd])
    sizes = counts[order]
    new_offs = np.zeros(nf + 1, np.int64)
    np.cumsum(sizes, out=new_offs[1:])
    gather = np.repeat(offs[order] - new_offs[:-1], sizes) + np.arange(int(new_offs[-1]))
    new_nodes = nodes[gather]
    owner = c0[order] - 1
    n_int = int(internal.sum())
    neigh = c1[order][:n_int] - 1
    patches, start = [], n_int
    bz = zone_of[bnd]
    for k, zz in enumerate(zones):
        cnt = int((bz == k).sum())
        if cnt:
            patches.append(Patch(zz["name"], _FLUENT_ZONE_TYPE.get(zz["type"], "patch"), start, cnt,
                                 {"fluent_zone_id": zz["id"], "fluent_zone_type": zz["type"]}))
            start += cnt
    declared = None
    if (ctype >= 0).all():
        declared = np.array([_FLUENT_CTYPE.get(int(c), POLYHEDRON) for c in np.unique(ctype)], np.int8)
        lut = dict(zip(np.unique(ctype).tolist(), declared.tolist()))
        declared = np.vectorize(lambda c: lut[c], otypes=[np.int8])(ctype) if len(lut) > 1 else \
            np.full(nc, declared[0], np.int8)
    mesh = PolyMesh(xyz, new_offs, new_nodes, owner, neigh, patches, nc, source=os.path.abspath(path),
                    length_unit=units, native_face_ids=order + 1, native_cell_ids=np.arange(1, nc + 1),
                    declared_cell_types=declared)
    # orientation test: area vector vs (face centre - owner centre estimate)
    fc, sf = _quick_face_geometry(mesh)
    cest = mesh._cell_sum(np.ones(nf))
    cc = np.stack([mesh._cell_sum(fc[:, k]) for k in range(3)], 1) / np.maximum(cest, 1)[:, None]
    s = np.einsum("ij,ij->i", sf, fc - cc[mesh.owner])
    if np.count_nonzero(s < 0) > nf // 2:
        mesh.face_nodes = _reverse_faces(mesh.face_offsets, mesh.face_nodes, np.ones(nf, bool))
        mesh.notes.append("Fluent face node order reversed: right-hand-rule normal pointed into c0; "
                          "normalised to OpenFOAM convention (normal out of owner=c0).")
    else:
        mesh.notes.append("Fluent face node order kept: right-hand-rule normal points out of c0 (owner).")
    mesh.notes.append(f"source sha256 {file_sha256(path)}")
    return mesh


def _reverse_faces(offs, nodes, mask):
    """Reverse the vertex order of the faces in mask (keeps the first vertex, like OpenFOAM face::reverseFace)."""
    nodes = nodes.copy()
    sizes = np.diff(offs)
    fids = np.flatnonzero(mask)
    sz = sizes[fids]
    start = offs[fids]
    # within-face local index j -> new local index: 0 -> 0, j -> n - j
    rep_start = np.repeat(start, sz)
    rep_n = np.repeat(sz, sz)
    j = np.arange(int(sz.sum())) - np.repeat(np.cumsum(sz) - sz, sz)
    src = rep_start + np.where(j == 0, 0, rep_n - j)
    dst = rep_start + j
    nodes[dst] = nodes[src].copy()
    return nodes


def _quick_face_geometry(mesh):
    """Vertex-mean face centres and Newell area vectors (orientation tests only)."""
    nodes, offs = mesh.face_nodes, mesh.face_offsets
    sizes = np.diff(offs)
    fid = np.repeat(np.arange(len(sizes)), sizes)
    p = mesh.points[nodes]
    nxt = np.arange(1, len(nodes) + 1)
    nxt[offs[1:] - 1] = offs[:-1]
    q = mesh.points[nodes[nxt]]
    cr = np.cross(p, q)
    sf = np.stack([np.bincount(fid, cr[:, k], len(sizes)) for k in range(3)], 1) * 0.5
    fc = np.stack([np.bincount(fid, p[:, k], len(sizes)) for k in range(3)], 1) / np.maximum(sizes, 1)[:, None]
    return fc, sf


# ============================================================================================ validation
@dataclass
class ValidationIssue:
    code: str
    message: str
    count: int
    sample_ids: list
    entity: str  # "face", "cell", "point", "patch", "mesh"


@dataclass
class ValidationReport:
    errors: list
    warnings: list
    info: dict

    @property
    def ok(self):
        return not self.errors

    def to_dict(self):
        f = lambda L: [dict(code=i.code, message=i.message, count=i.count, sample_ids=i.sample_ids, entity=i.entity)
                       for i in L]
        return {"ok": self.ok, "errors": f(self.errors), "warnings": f(self.warnings), "info": self.info}

    def text(self):
        lines = ["Bağlantı doğrulaması: " + ("GEÇTİ" if self.ok else "HATALI")]
        for tag, L in (("HATA", self.errors), ("UYARI", self.warnings)):
            for i in L:
                lines.append(f"  [{tag}] {i.code}: {i.message} (adet {i.count}; örnek {i.entity} ID {i.sample_ids[:5]})")
        return "\n".join(lines)


def validate_mesh(mesh: PolyMesh, topology=True, openfoam_order=None) -> ValidationReport:
    """Connectivity validation with explicit error reporting.

    Checks: point/cell index ranges, face sizes >= 3, repeated vertices in a face, owner < neighbour on internal
    faces (OpenFOAM requirement; only when openfoam_order, default = file is an OpenFOAM polyMesh), patch
    coverage of the boundary faces (contiguous, ordered, no gap/overlap), cells referenced by fewer than 4 faces,
    unused points; with topology=True also the closedness of every cell surface (each cell edge used by exactly
    two faces of the cell).  Geometric closedness (sum of area vectors) is the 'of_cell_openness' metric."""
    errors, warns = [], []
    nf, ni, nc, npnt = mesh.n_faces, mesh.n_internal, mesh.n_cells, mesh.n_points
    if openfoam_order is None:
        openfoam_order = mesh.native_face_ids is None

    def add(L, code, msg, ids, entity):
        ids = np.asarray(ids)
        if ids.size:
            L.append(ValidationIssue(code, msg, int(ids.size), ids[:20].tolist(), entity))

    if len(mesh.face_offsets) < 1 or mesh.face_offsets[0] != 0 or np.any(np.diff(mesh.face_offsets) < 0):
        errors.append(ValidationIssue("face_offsets", "face CSR offsets bozuk", 1, [], "mesh"))
        return ValidationReport(errors, warns, {})
    sz = mesh.face_sizes
    add(errors, "face_size", "3'ten az köşeli yüz", np.flatnonzero(sz < 3), "face")
    fn = mesh.face_nodes
    badp = (fn < 0) | (fn >= npnt)
    if badp.any():
        fid = np.repeat(np.arange(nf), sz)
        add(errors, "point_index", "nokta indisi aralık dışında", np.unique(fid[badp]), "face")
    if len(mesh.owner) != nf:
        errors.append(ValidationIssue("owner_size", f"owner uzunluğu {len(mesh.owner)} != yüz sayısı {nf}", 1, [], "mesh"))
        return ValidationReport(errors, warns, {})
    add(errors, "owner_index", "owner hücre indisi aralık dışında", np.flatnonzero((mesh.owner < 0) | (mesh.owner >= nc)), "face")
    add(errors, "neighbour_index", "neighbour hücre indisi aralık dışında",
        np.flatnonzero((mesh.neighbour < 0) | (mesh.neighbour >= nc)), "face")
    if ni:
        add(errors, "self_neighbour", "owner == neighbour", np.flatnonzero(mesh.owner[:ni] == mesh.neighbour), "face")
        if openfoam_order:
            add(errors, "owner_order", "iç yüzde owner < neighbour değil (OpenFOAM kuralı)",
                np.flatnonzero(mesh.owner[:ni] > mesh.neighbour), "face")
    if errors:
        return ValidationReport(errors, warns, {})
    # repeated vertices inside a face
    if len(fn):
        nxt = np.arange(1, len(fn) + 1)
        nxt[mesh.face_offsets[1:] - 1] = mesh.face_offsets[:-1]
        fid = np.repeat(np.arange(nf), sz)
        add(errors, "face_repeated_vertex", "yüzde ardışık tekrar eden köşe", np.unique(fid[fn == fn[nxt]]), "face")
    # patch coverage
    pos = ni
    for k, p in enumerate(mesh.patches):
        if p.size and p.start != pos:
            errors.append(ValidationIssue("patch_coverage",
                                          f"patch {p.name}: startFace {p.start}, beklenen {pos} (boşluk/çakışma)", 1, [k], "patch"))
        pos = max(pos, p.start + p.size) if p.size else pos
    if pos != nf:
        errors.append(ValidationIssue("patch_coverage", f"patch'ler sınır yüzlerini kapsamıyor: son {pos}, yüz sayısı {nf}",
                                      1, [], "patch"))
    nfc = mesh.cell_n_faces
    add(errors, "cell_faces", "4'ten az yüzlü / yüzsüz hücre", np.flatnonzero(nfc < 4), "cell")
    used = np.zeros(npnt, bool)
    used[fn] = True
    add(warns, "unused_points", "hiçbir yüzde kullanılmayan nokta", np.flatnonzero(~used), "point")
    info = {"points": npnt, "faces": nf, "internal_faces": ni, "cells": nc, "topology_checked": bool(topology)}
    if topology and nc and not errors:
        bad = _open_cells(mesh)
        add(errors, "cell_not_closed", "hücre yüzeyi kapalı değil (bir kenar hücrenin 2 yüzünce paylaşılmıyor)",
            bad, "cell")
    return ValidationReport(errors, warns, info)


def _open_cells(mesh, chunk_cells=200000):
    """Cells whose edges are not each shared by exactly two of the cell's faces (chunked over cells)."""
    offs, cf = mesh.cell_faces
    fo, fnodes, sz = mesh.face_offsets, mesh.face_nodes, mesh.face_sizes
    npnt = np.int64(mesh.n_points)
    bad = []
    for c0 in range(0, mesh.n_cells, chunk_cells):
        c1 = min(mesh.n_cells, c0 + chunk_cells)
        faces = cf[offs[c0]:offs[c1]]
        cells = np.repeat(np.arange(c0, c1, dtype=np.int64), np.diff(offs[c0:c1 + 1]))
        fsz = sz[faces]
        tot = int(fsz.sum())
        start = np.repeat(fo[faces], fsz)
        j = np.arange(tot) - np.repeat(np.cumsum(fsz) - fsz, fsz)
        jn = (j + 1) % np.repeat(fsz, fsz)
        a = fnodes[start + j]
        b = fnodes[start + jn]
        ekey = np.minimum(a, b) * npnt + np.maximum(a, b)
        ecell = np.repeat(cells, fsz) - c0
        _, einv = np.unique(ekey, return_inverse=True)
        key = ecell * np.int64(einv.max() + 1) + einv
        u, cnt = np.unique(key, return_counts=True)
        badkeys = u[cnt != 2]
        if len(badkeys):
            bad.append(np.unique(badkeys // np.int64(einv.max() + 1)) + c0)
    return np.concatenate(bad) if bad else np.zeros(0, np.int64)


# ============================================================================================ construction helper
def build_polymesh(points, cells, boundary_patch=None, patch_types=None, source="built") -> PolyMesh:
    """Build a PolyMesh from cells given as lists of faces (vertex lists, any orientation is accepted only if
    consistent: the first cell that lists a face defines it; the face must be listed by at most two cells).

    Every cell face must be oriented outward (right-hand rule).  boundary_patch(cell_index, face_vertices) ->
    patch name for boundary faces (default 'boundary').  Internal faces are ordered by (owner, neighbour)
    upper-triangular order; boundary faces grouped by patch in first-appearance order.  Intended for fixtures
    and small generated meshes (pure Python loop)."""
    points = np.asarray(points, float)
    faces = {}
    order = []
    for ci, cell in enumerate(cells):
        for f in cell:
            f = [int(v) for v in f]
            key = tuple(sorted(f))
            if key in faces:
                rec = faces[key]
                if rec["nei"] is not None:
                    raise ValueError(f"face {f} used by more than two cells")
                rec["nei"] = ci
            else:
                faces[key] = {"verts": f, "own": ci, "nei": None}
                order.append(key)
    internal = [faces[k] for k in order if faces[k]["nei"] is not None]
    for r in internal:  # owner must be the lower index; the stored orientation is outward of 'own'
        if r["own"] > r["nei"]:
            r["own"], r["nei"] = r["nei"], r["own"]
            r["verts"] = [r["verts"][0]] + r["verts"][1:][::-1]
    internal.sort(key=lambda r: (r["own"], r["nei"]))
    bnd = [faces[k] for k in order if faces[k]["nei"] is None]
    names = []
    for r in bnd:
        r["patch"] = boundary_patch(r["own"], r["verts"]) if boundary_patch else "boundary"
        if r["patch"] not in names:
            names.append(r["patch"])
    bnd.sort(key=lambda r: names.index(r["patch"]))
    allf = internal + bnd
    sizes = np.array([len(r["verts"]) for r in allf], np.int64)
    offs = np.zeros(len(allf) + 1, np.int64)
    np.cumsum(sizes, out=offs[1:])
    nodes = np.array([v for r in allf for v in r["verts"]], np.int64)
    owner = np.array([r["own"] for r in allf], np.int64)
    neigh = np.array([r["nei"] for r in internal], np.int64)
    patches, start = [], len(internal)
    for nm in names:
        cnt = sum(1 for r in bnd if r["patch"] == nm)
        patches.append(Patch(nm, (patch_types or {}).get(nm, "wall"), start, cnt))
        start += cnt
    return PolyMesh(points, offs, nodes, owner, neigh, patches, len(cells), source=source)


# ============================================================================================ writer (tests / tools)
def write_openfoam_polymesh(mesh: PolyMesh, polymesh_dir):
    """Write an ASCII polyMesh (points, faces, owner, neighbour, boundary) -- for fixtures and tools."""
    os.makedirs(polymesh_dir, exist_ok=True)

    def hdr(cls, obj, note=""):
        n = f'    note        "{note}";\n' if note else ""
        return ("FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       %s;\n%s"
                "    location    \"constant/polyMesh\";\n    object      %s;\n}\n\n" % (cls, n, obj))

    with open(os.path.join(polymesh_dir, "points"), "w", newline="\n") as f:
        f.write(hdr("vectorField", "points"))
        f.write(f"{mesh.n_points}\n(\n")
        f.writelines(f"({p[0]:.17g} {p[1]:.17g} {p[2]:.17g})\n" for p in mesh.points)
        f.write(")\n")
    with open(os.path.join(polymesh_dir, "faces"), "w", newline="\n") as f:
        f.write(hdr("faceList", "faces"))
        f.write(f"{mesh.n_faces}\n(\n")
        fo, fn = mesh.face_offsets, mesh.face_nodes
        for i in range(mesh.n_faces):
            v = fn[fo[i]:fo[i + 1]]
            f.write(f"{len(v)}(" + " ".join(map(str, v.tolist())) + ")\n")
        f.write(")\n")
    note = f"nPoints:{mesh.n_points}  nCells:{mesh.n_cells}  nFaces:{mesh.n_faces}  nInternalFaces:{mesh.n_internal}"
    for name, arr in (("owner", mesh.owner), ("neighbour", mesh.neighbour)):
        with open(os.path.join(polymesh_dir, name), "w", newline="\n") as f:
            f.write(hdr("labelList", name, note))
            f.write(f"{len(arr)}\n(\n" + "".join(f"{int(x)}\n" for x in arr) + ")\n")
    with open(os.path.join(polymesh_dir, "boundary"), "w", newline="\n") as f:
        f.write(hdr("polyBoundaryMesh", "boundary"))
        f.write(f"{len(mesh.patches)}\n(\n")
        for p in mesh.patches:
            f.write(f"    {p.name}\n    {{\n        type            {p.type};\n")
            for k, v in p.extra.items():
                f.write(f"        {k:15s} {v};\n")
            f.write(f"        nFaces          {p.size};\n        startFace       {p.start};\n    }}\n")
        f.write(")\n")
    return polymesh_dir
