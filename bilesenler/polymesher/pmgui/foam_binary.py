"""Standalone (numpy only) reader of a binary OpenFOAM polyMesh (what polyMesher writes by default since v27.1, and
what OpenFOAM writes with writeFormat binary): arch LSB|MSB, label 32|64, scalar 32|64.  No Qt, no other pmgui import.

read_binary_polymesh(path) -> dict(points (n,3) float64, offsets (nF+1) label dtype, conn (nNodes) label dtype
[faces = conn[offsets[i]:offsets[i+1]]], owner (nF), neighbour (nInt), patches [dict(name, type, startFace, nFaces,
extra{})], n_cells (max owner+1)).  Labels are returned in the file's label width, native byte order (int32 for the
usual label=32: no widening copy).  `path` may be the case dir, constant/ or polyMesh/.  faces must be a
faceCompactList (offsets + values, the binary layout of OpenFOAM's CompactIOList).

The list data are read straight from the file into the final arrays (np.fromfile, no read() of the whole file, no
frombuffer + astype copies): the peak memory is the arrays themselves.  np.memmap is not used on purpose: a mapped file
stays open (on Windows it then cannot be overwritten by the next polyMesher run while the mesh is shown).

Binary list layout (OpenFOAM UList<T>::writeList, binary): "<n>\\n(" + n * sizeof(T) raw bytes + ")"; a list of size
0 is written as "0" without the parentheses (both forms are accepted here)."""
import os
import re

import numpy as np


class BinaryFormatError(ValueError):
    pass


_SIZE = re.compile(rb"\s*(?:(?://[^\n]*\n|/\*.*?\*/)\s*)*(\d+)\s*(\()?", re.S)


def is_binary_polymesh(path):
    """True when the `points` file header says format binary."""
    try:
        return _header(os.path.join(_resolve(path), "points"))[0].get("format") == "binary"
    except (OSError, ValueError):
        return False


def _resolve(path):
    p = os.path.abspath(path)
    for c in (p, os.path.join(p, "polyMesh"), os.path.join(p, "constant", "polyMesh")):
        if os.path.isfile(os.path.join(c, "faces")):
            return c
    raise BinaryFormatError(f"{path}: constant/polyMesh not found")


def _header(fn):
    """(header dict, offset just after the closing brace of FoamFile).  Reads the head of the file only."""
    with open(fn, "rb") as f:
        d = f.read(1 << 16)
    i = d.find(b"FoamFile")
    o = d.find(b"{", i) if i >= 0 else -1
    j = d.find(b"}", o) if o >= 0 else -1
    if i < 0 or o < 0 or j < 0:
        raise BinaryFormatError(f"{fn}: FoamFile header missing")
    head = d[o + 1:j].decode("latin-1")
    arch = re.search(r'arch\s+"([^"]*)"', head)
    head = re.sub(r'arch\s+"[^"]*";', "", head)
    h = {k: v.strip().strip('"') for k, v in re.findall(r"(\w+)\s+([^;]+);", head)}
    h["arch"] = arch.group(1) if arch else "LSB;label=32;scalar=64"
    return h, j + 1


def _dtypes(h, fn):
    m = re.fullmatch(r"\s*(LSB|MSB);label=(32|64);scalar=(32|64)\s*", h["arch"])
    if not m:
        raise BinaryFormatError(f"{fn}: bad arch {h['arch']!r}")
    e = "<" if m.group(1) == "LSB" else ">"
    return np.dtype(f"{e}i{int(m.group(2)) // 8}"), np.dtype(f"{e}f{int(m.group(3)) // 8}")


def _lists(fn, pos, dtype, width, count):
    """`count` consecutive binary lists from byte offset pos of file fn -> [arrays] (native byte order)."""
    out = []
    size = os.path.getsize(fn)
    with open(fn, "rb") as f:
        for _ in range(count):
            f.seek(pos)
            head = f.read(4096)
            m = _SIZE.match(head)
            if not m:
                raise BinaryFormatError(f"{fn}: list size / '(' not found")
            n = int(m.group(1))
            s = pos + m.end()
            if n == 0:  # OpenFOAM writes no parentheses for an empty binary list; accept "0()" too
                k = re.compile(rb"\s*\)").match(head, m.end()) if m.group(2) else None
                pos = s + k.end() - m.end() if k else s
                out.append(np.zeros(0, dtype.newbyteorder("=")))
                continue
            if not m.group(2):
                raise BinaryFormatError(f"{fn}: '(' missing after the list size {n}")
            nb = n * width * dtype.itemsize
            if s + nb + 1 > size:
                raise BinaryFormatError(f"{fn}: binary list truncated ({n} entries declared)")
            f.seek(s)
            a = np.fromfile(f, dtype=dtype, count=n * width)
            if a.size != n * width or f.read(1) != b")":
                raise BinaryFormatError(f"{fn}: binary list truncated or damaged (closing ')' missing)")
            if not dtype.isnative:
                a = a.byteswap().view(dtype.newbyteorder("="))  # in place: no second array
            out.append(a)
            pos = s + nb + 1
    return out


def _read(fn, count=1, scalar=False, width=1):
    h, pos = _header(fn)
    if h.get("format") != "binary":
        raise BinaryFormatError(f"{fn}: format is {h.get('format')}, not binary")
    ldt, sdt = _dtypes(h, fn)
    return h, _lists(fn, pos, sdt if scalar else ldt, width, count)


def read_labels(fn):
    """One binary labelList file (owner / neighbour) -> native label array."""
    return _read(fn)[1][0]


def read_binary_polymesh(path):
    d = _resolve(path)
    h, (pts,) = _read(os.path.join(d, "points"), scalar=True, width=3)
    pts = pts.reshape(-1, 3)
    if pts.dtype != np.float64:
        pts = pts.astype(np.float64)
    h, fl = _read(os.path.join(d, "faces"), count=2)
    if h.get("class") != "faceCompactList":
        raise BinaryFormatError("faces: binary faceCompactList expected, got " + str(h.get("class")))
    offsets, conn = fl
    if len(offsets) == 0:  # OpenFOAM: an empty compact list may come without the leading 0
        offsets = np.zeros(1, offsets.dtype)
    if offsets[0] != 0 or offsets[-1] != len(conn) or np.any(offsets[1:] < offsets[:-1]):
        raise BinaryFormatError("faces: inconsistent faceCompactList")
    owner = read_labels(os.path.join(d, "owner"))
    nei = read_labels(os.path.join(d, "neighbour"))
    if len(owner) != len(offsets) - 1:
        raise BinaryFormatError(f"owner: {len(owner)} entries for {len(offsets) - 1} faces")
    with open(os.path.join(d, "boundary"), "rb") as f:
        txt = f.read().decode("latin-1")
    txt = re.sub(r"/\*.*?\*/", " ", txt, flags=re.S)
    txt = re.sub(r"//[^\n]*", " ", txt)
    body = txt[txt.index("}") + 1:]
    body = body[body.index("(") + 1:body.rindex(")")]
    patches = []
    for m in re.finditer(r"([^\s{}();]+)\s*\{([^}]*)\}", body):
        kv = {k: v.strip() for k, v in re.findall(r"(\w+)\s+([^;]*);", m.group(2))}
        patches.append({"name": m.group(1), "type": kv.pop("type"), "startFace": int(kv.pop("startFace")),
                        "nFaces": int(kv.pop("nFaces")), "extra": kv})
    return {"points": pts, "offsets": offsets, "conn": conn, "owner": owner, "neighbour": nei, "patches": patches,
            "n_cells": int(owner.max()) + 1 if len(owner) else 0}
