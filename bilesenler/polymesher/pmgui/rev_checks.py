"""Output completeness checks, fingerprints and backend-log parsing for the revision store.

Pure standard library (numpy is used for the optional deep check when installed).  All checks stream the files;
nothing larger than a chunk is held in memory (except the optional deep check of owner/neighbour).
"""
import json
import mmap
import os
import re

from .rev_fsutil import lp

MESH_FILES = ("points", "faces", "owner", "neighbour", "boundary")
_CLASS = {"points": "vectorField", "faces": "faceList", "owner": "labelList", "neighbour": "labelList",
          "boundary": "polyBoundaryMesh"}


def mesh_fingerprint(polymesh_dir, chunk=4 << 20):
    """THE mesh fingerprint: sha256 hex digest over the bytes of the polyMesh files points, faces, owner,
    neighbour, boundary, concatenated in this order (streaming).  Raises FileNotFoundError if one is missing."""
    import hashlib
    h = hashlib.sha256()
    for name in MESH_FILES:
        with open(lp(os.path.join(polymesh_dir, name)), "rb") as f:
            while True:
                b = f.read(chunk)
                if not b:
                    break
                h.update(b)
    return h.hexdigest()


# ------------------------------------------------------------------------------------------ OpenFOAM lists
def _count_newlines(path, start, stop, chunk=8 << 20):
    n = 0
    with open(lp(path), "rb") as f:
        f.seek(start)
        left = stop - start
        while left > 0:
            b = f.read(min(chunk, left))
            if not b:
                break
            n += b.count(b"\n")
            left -= len(b)
    return n


def _foam_header(path):
    """(header dict, offset after the closing brace, head bytes)."""
    with open(lp(path), "rb") as f:
        head = f.read(16384)
    i = head.find(b"FoamFile")
    if i < 0:
        raise ValueError("FoamFile header missing")
    ob = head.find(b"{", i)
    cb = head.find(b"}", ob) if ob >= 0 else -1
    if ob < 0 or cb < 0:
        raise ValueError("FoamFile header incomplete")
    inner = head[ob + 1:cb]
    arch = re.search(rb'arch\s+"([^"]*)"', inner)  # holds ';' itself
    inner = re.sub(rb'arch\s+"[^"]*";', b"", inner)
    hdr = {m.group(1).decode(): m.group(2).decode().strip().strip('"')
           for m in re.finditer(rb"(\w+)\s+([^;]+);", inner)}
    if arch:
        hdr["arch"] = arch.group(1).decode()
    return hdr, cb + 1, head


def _binary_count(path, hdr_end, name, hdr):
    """Entry count of a binary polyMesh list file; verifies that every list (points / labelList: one; faceCompactList:
    offsets + nodes) is complete: declared size * item width + closing ')' exactly fills the file.  Raises ValueError."""
    m = re.fullmatch(r"(LSB|MSB);label=(32|64);scalar=(32|64)", hdr.get("arch", "LSB;label=32;scalar=64").strip())
    if not m:
        raise ValueError("unrecognised arch string")
    lab, sca = int(m.group(2)) // 8, int(m.group(3)) // 8
    size = os.path.getsize(lp(path))
    counts = []
    pos = hdr_end
    nlists = 2 if name == "faces" and hdr.get("class") == "faceCompactList" else 1
    with open(lp(path), "rb") as f:
        for _ in range(nlists):
            f.seek(pos)
            chunk = f.read(4096)
            # comment lines (OpenFOAM's own writer puts a "// * * *" divider after the header) before the size
            mm = re.compile(rb"\s*(?:(?://[^\n]*\n|/\*.*?\*/)\s*)*(\d+)\s*(\()?", re.S).match(chunk)
            if not mm:
                raise ValueError("list count / opening parenthesis not found")
            n = int(mm.group(1))
            if n == 0:  # OpenFOAM writes an empty binary list without parentheses; "0()" accepted too
                k = re.compile(rb"\s*\)").match(chunk, mm.end()) if mm.group(2) else None
                counts.append(0)
                pos = pos + (k.end() if k else mm.end())
                continue
            if not mm.group(2):
                raise ValueError("opening parenthesis missing after the list count")
            width = 3 * sca if name == "points" else lab
            end = pos + mm.end() + n * width
            f.seek(end)
            if f.read(1) != b")":
                raise ValueError("binary list truncated (closing parenthesis missing)")
            counts.append(n)
            pos = end + 1
    if size - pos > 8:  # only whitespace (or OpenFOAM's closing comment line) may follow the last list
        with open(lp(path), "rb") as f:
            f.seek(pos)
            tail = f.read(4096)
        if re.sub(rb"//[^\n]*", b"", tail).strip() or size - pos > 4096:
            raise ValueError("unexpected data after the last list")
    return counts[0] - 1 if nlists == 2 else counts[0]


def _list_extent(path, hdr_end, head, count_lines):
    """Declared count N and the offsets of the list body.  Verifies the closing parenthesis at the end of the
    file and (count_lines) that the body holds exactly N lines.  Returns dict; raises ValueError."""
    size = os.path.getsize(lp(path))
    m = re.compile(rb"\s*(?:(?://[^\n]*\n|/\*.*?\*/)\s*)*(\d+)\s*\(", re.S).match(head, hdr_end)  # OpenFOAM: "// * * *" divider
    if not m:
        raise ValueError("list count / opening parenthesis not found after the header")
    n = int(m.group(1))
    body = m.end()
    nl = head.find(b"\n", body - 1)
    # the end of the line holding '(' ; the entries start on the next line
    with open(lp(path), "rb") as f:
        f.seek(max(0, size - 4096))
        tail = f.read()
    stripped = tail.rstrip()
    while True:  # OpenFOAM's own writer appends "// * * *" comment lines
        k = stripped.rfind(b"\n")
        last = stripped[k + 1:]
        if last.lstrip().startswith(b"//") and k >= 0:
            stripped = stripped[:k].rstrip()
        else:
            break
    if not stripped.endswith(b")"):
        raise ValueError("file does not end with the closing parenthesis (truncated)")
    close = size - len(tail) + len(stripped) - 1
    out = {"count": n, "size": size, "body": body, "close": close}
    if count_lines:
        first = _count_newlines(path, body, body + 1) if body < size else 0
        start = body + (1 if first else 0)
        if start > close:
            lines = 0
        else:
            lines = _count_newlines(path, start, close)
        out["lines"] = lines
        if lines != n:
            raise ValueError(f"declared {n} entries but the file holds {lines} (truncated or damaged)")
    return out


def check_polymesh(polymesh_dir, deep=False):
    """Cheap structural check of an OpenFOAM polyMesh directory (ASCII or binary).

    Verifies per file: FoamFile header (class/object), declared list size == number of lines, closing parenthesis
    at the end; across files: the counts in the `owner` note (nPoints nCells nFaces nInternalFaces) against the
    contents of points / faces / owner / neighbour and the boundary patches (contiguous, summing up to the
    boundary face count).  ``deep`` additionally parses owner/neighbour (labels in range, upper-triangular order;
    binary files too).
    Returns {"ok", "problems", "warnings", "nPoints", "nCells", "nFaces", "nInternalFaces", "patches"}."""
    problems, warnings = [], []
    info = {"nPoints": None, "nCells": None, "nFaces": None, "nInternalFaces": None, "patches": []}
    ext = {}
    for name in MESH_FILES:
        p = os.path.join(polymesh_dir, name)
        if not os.path.isfile(lp(p)):
            problems.append(f"{name}: file missing")
            continue
        if os.path.getsize(lp(p)) == 0:
            problems.append(f"{name}: empty file")
            continue
        try:
            hdr, hend, head = _foam_header(p)
            if hdr.get("object") != name:
                problems.append(f"{name}: FoamFile object is '{hdr.get('object')}'")
            if hdr.get("class") != _CLASS[name] and not (name == "faces" and hdr.get("class") == "faceCompactList"):
                problems.append(f"{name}: FoamFile class is '{hdr.get('class')}', expected {_CLASS[name]}")
            if hdr.get("format", "ascii") != "ascii":
                if hdr.get("format") == "binary" and name != "boundary":
                    ext[name] = {"count": _binary_count(p, hend, name, hdr), "hdr": hdr}
                    continue
                if hdr.get("format") != "binary":
                    warnings.append(f"{name}: format {hdr.get('format')} - contents not counted")
                    continue
                # boundary: a dictionary list, ASCII text even when the header says binary
            ext[name] = _list_extent(p, hend, head, count_lines=(name != "boundary"))
            ext[name]["hdr"] = hdr
        except (ValueError, OSError) as e:
            problems.append(f"{name}: {e}")
    if "owner" in ext:
        m = re.search(r"nPoints:(\d+)\s+nCells:(\d+)\s+nFaces:(\d+)\s+nInternalFaces:(\d+)",
                      ext["owner"]["hdr"].get("note", ""))
        if m:
            info.update(zip(("nPoints", "nCells", "nFaces", "nInternalFaces"), map(int, m.groups())))
        else:
            warnings.append("owner: no nPoints/nCells note (foreign mesh); cross-checks reduced")
            info["nFaces"] = ext["owner"]["count"]
    if "points" in ext:
        if info["nPoints"] is None:
            info["nPoints"] = ext["points"]["count"]
        elif ext["points"]["count"] != info["nPoints"]:
            problems.append(f"points: {ext['points']['count']} entries, owner note says nPoints={info['nPoints']}")
    if "faces" in ext and info["nFaces"] is not None and ext["faces"]["count"] != info["nFaces"]:
        problems.append(f"faces: {ext['faces']['count']} entries, nFaces={info['nFaces']}")
    if "owner" in ext and info["nFaces"] is not None and ext["owner"]["count"] != info["nFaces"]:
        problems.append(f"owner: {ext['owner']['count']} entries, nFaces={info['nFaces']}")
    if "neighbour" in ext:
        if info["nInternalFaces"] is None:
            info["nInternalFaces"] = ext["neighbour"]["count"]
        elif ext["neighbour"]["count"] != info["nInternalFaces"]:
            problems.append(f"neighbour: {ext['neighbour']['count']} entries, nInternalFaces={info['nInternalFaces']}")
    if "boundary" in ext:
        try:
            with open(lp(os.path.join(polymesh_dir, "boundary")), "rb") as f:
                txt = f.read().decode("utf-8", "replace")
            body = txt[txt.index("}") + 1:]
            patches = []
            for m in re.finditer(r"(\S+)\s*\{([^{}]*)\}", body):
                blk = m.group(2)
                nf = re.search(r"nFaces\s+(\d+);", blk)
                sf = re.search(r"startFace\s+(\d+);", blk)
                ty = re.search(r"type\s+(\S+);", blk)
                if not (nf and sf and ty):
                    problems.append(f"boundary: patch '{m.group(1)}' incomplete")
                    continue
                patches.append({"name": m.group(1), "type": ty.group(1), "nFaces": int(nf.group(1)),
                                "startFace": int(sf.group(1))})
            info["patches"] = patches
            if len(patches) != ext["boundary"]["count"]:
                problems.append(f"boundary: declares {ext['boundary']['count']} patches, found {len(patches)}")
            pos = info["nInternalFaces"]
            for pt in patches:
                if pos is not None and pt["startFace"] != pos:
                    problems.append(f"boundary: patch '{pt['name']}' starts at {pt['startFace']}, expected {pos}")
                pos = pt["startFace"] + pt["nFaces"]
            if pos is not None and info["nFaces"] is not None and patches and pos != info["nFaces"]:
                problems.append(f"boundary: patches end at face {pos}, mesh has {info['nFaces']} faces")
        except (ValueError, OSError) as e:
            problems.append(f"boundary: {e}")
    if deep and "owner" in ext and "neighbour" in ext and not problems:
        problems += _deep_owner_neighbour(polymesh_dir, ext, info)
    info.update(ok=not problems, problems=problems, warnings=warnings)
    return info


def _read_labels(path, e):
    if e.get("hdr", {}).get("format") == "binary":  # binary labelList (needs numpy, as the deep ASCII check)
        from .foam_binary import read_labels
        return read_labels(lp(path)).astype("int64"), True
    with open(lp(path), "rb") as f:
        f.seek(e["body"])
        data = f.read(e["close"] - e["body"])
    try:
        import numpy as np
        return np.array(data.split(), dtype=np.int64), True
    except ImportError:
        return list(map(int, data.split())), False


def _deep_owner_neighbour(d, ext, info):
    pr = []
    own, isnp = _read_labels(os.path.join(d, "owner"), ext["owner"])
    nei, _ = _read_labels(os.path.join(d, "neighbour"), ext["neighbour"])
    ni = len(nei)
    if isnp:
        import numpy as np
        if own.size and own.min() < 0:
            pr.append("owner: negative label")
        nc = int(own.max()) + 1 if own.size else 0
        if info["nCells"] is not None and nc != info["nCells"]:
            pr.append(f"owner: highest cell label gives {nc} cells, note says nCells={info['nCells']}")
        if ni:
            if nei.max() >= max(nc, 1):
                pr.append("neighbour: label beyond the last cell")
            if not np.all(own[:ni] < nei):
                pr.append("owner/neighbour: an internal face with owner >= neighbour")
            if not np.all(np.diff(own[:ni]) >= 0):
                pr.append("owner: internal faces are not in upper-triangular order")
    else:
        nc = max(own) + 1 if own else 0
        if info["nCells"] is not None and nc != info["nCells"]:
            pr.append(f"owner: highest cell label gives {nc} cells, note says nCells={info['nCells']}")
        if any(own[i] >= nei[i] for i in range(ni)):
            pr.append("owner/neighbour: an internal face with owner >= neighbour")
    return pr


# ------------------------------------------------------------------------------------------ other formats
def check_vtk_polydata(path):
    """polyMesher's ASCII legacy VTK polydata (surface.vtk / cad.vtk): the line count must match the declared
    POINTS / POLYGONS / CELL_DATA sizes exactly, so a file cut anywhere is detected."""
    problems = []
    info = {"points": None, "polygons": None}
    size = os.path.getsize(lp(path))
    if size == 0:
        return {"ok": False, "problems": ["empty file"], **info}
    with open(lp(path), "rb") as f:
        head = f.read(512)
        if not head.startswith(b"# vtk DataFile"):
            return {"ok": False, "problems": ["not a legacy VTK file"], **info}
        m = re.search(rb"POINTS (\d+) \w+", head)
        if not m:
            return {"ok": False, "problems": ["POINTS line missing"], **info}
        npts = int(m.group(1))
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            i = mm.find(b"\nPOLYGONS ")
            j = mm.find(b"\nCELL_DATA ")
            if i < 0 or j < 0:
                return {"ok": False, "problems": ["POLYGONS / CELL_DATA section missing (truncated)"], **info}
            mp = re.match(rb"POLYGONS (\d+) (\d+)", mm[i + 1:i + 64])
            mc = re.match(rb"CELL_DATA (\d+)", mm[j + 1:j + 40])
            if not mp or not mc:
                return {"ok": False, "problems": ["section header unreadable"], **info}
            npoly = int(mp.group(1))
            info.update(points=npts, polygons=npoly)
            if int(mc.group(1)) != npoly:
                problems.append("CELL_DATA size differs from POLYGONS")
            if mm[size - 1:size] != b"\n":
                problems.append("file does not end with a newline (truncated)")
    # 4 header + POINTS + n points + POLYGONS + m + CELL_DATA + 2x(SCALARS, LOOKUP_TABLE, m values)
    n_lines = _count_newlines(path, 0, size)
    nscal = 0
    with open(lp(path), "rb") as f:
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            k = mm.find(b"\nSCALARS ")
            while k >= 0:
                nscal += 1
                k = mm.find(b"\nSCALARS ", k + 1)
    nnorm = 0  # cad.vtk from OCC's triangulation: POINT_DATA + NORMALS + one normal per point
    with open(lp(path), "rb") as f:
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            if mm.find(b"\nPOINT_DATA ") >= 0 and mm.find(b"\nNORMALS ") >= 0:
                nnorm = 2 + npts
    expect = 4 + 1 + npts + 1 + npoly + 1 + nscal * (2 + npoly) + nnorm
    if n_lines != expect:
        problems.append(f"{n_lines} lines, expected {expect} from the declared sizes (truncated or damaged)")
    return {"ok": not problems, "problems": problems, **info}


def _fluent_binary(f, size):
    """True when the head of the file opens a 2xxx / 3xxx (binary) section."""
    f.seek(0)
    r = re.search(rb"\(([23]0(?:10|12|13|18))\s*\(", f.read(1 << 16)) is not None
    f.seek(0)
    return r


def check_fluent_msh(path):
    """Fluent .msh (ASCII; binary sections: no parenthesis count): declared node/cell/face counts (hex), balanced parentheses over the whole file and
    the final zone-type section present."""
    problems = []
    info = {"nodes": None, "cells": None, "faces": None}
    size = os.path.getsize(lp(path))
    if size == 0:
        return {"ok": False, "problems": ["empty file"], **info}
    with open(lp(path), "rb") as f:
        head = f.read(4096)
        for key, pat in (("nodes", rb"\(10 \(0 1 ([0-9a-fA-F]+) 0 \d\)\)"), ("cells", rb"\(12 \(0 1 ([0-9a-fA-F]+) 0 0\)\)"),
                         ("faces", rb"\(13 \(0 1 ([0-9a-fA-F]+) 0 0\)\)")):
            m = re.search(pat, head)
            if m:
                info[key] = int(m.group(1), 16)
        if info["cells"] is None or info["nodes"] is None:
            problems.append("Fluent header (node/cell declaration) missing")
        f.seek(max(0, size - 2048))
        tail = f.read().rstrip()
        last = tail.splitlines()[-1] if tail else b""
        if not (last.startswith(b"(45 (") and last.endswith(b")")):
            problems.append("file does not end with the zone-type section (truncated)")
        f.seek(0)
        op = cl = 0
        if _fluent_binary(f, size):
            # binary sections hold arbitrary bytes, so parentheses cannot be counted; a truncated file misses the
            # closing zone-type section, which is checked above.  The node section has a fixed length: its end marker
            # must sit right after n * ND doubles (2010: floats).
            m = re.search(rb"\(([23]0)10 \(([0-9a-fA-F]+) ([0-9a-fA-F]+) ([0-9a-fA-F]+) [0-9a-fA-F]+ (\d)\)\(", head)
            if m:
                n = int(m.group(4), 16) - int(m.group(3), 16) + 1
                end = m.end() + n * int(m.group(5)) * (8 if m.group(1) == b"30" else 4)
                f.seek(end)
                if not re.match(rb"\s*\)\s*End of Binary Section\s+%s10\)" % m.group(1), f.read(64)):
                    problems.append("binary node section: end marker not found after the declared node count")
            return {"ok": not problems, "problems": problems, "binary": True, **info}
        while True:
            b = f.read(8 << 20)
            if not b:
                break
            op += b.count(b"(")
            cl += b.count(b")")
    if op != cl:
        problems.append(f"unbalanced parentheses ({op} open, {cl} close): truncated or damaged")
    return {"ok": not problems, "problems": problems, **info}


def check_step(path):
    size = os.path.getsize(lp(path))
    if size == 0:
        return {"ok": False, "problems": ["empty file"]}
    with open(lp(path), "rb") as f:
        head = f.read(2048)
        f.seek(max(0, size - 512))
        tail = f.read()
    problems = []
    if b"ISO-10303-21" not in head:
        problems.append("STEP header (ISO-10303-21) missing")
    if b"END-ISO-10303-21" not in tail:
        problems.append("STEP trailer (END-ISO-10303-21) missing (truncated)")
    return {"ok": not problems, "problems": problems}


def check_artifact(path, relname):
    """Dispatch on the file name; unknown types only have to be non-empty."""
    low = relname.lower()
    if low.endswith((".step", ".stp")):
        return check_step(path)
    if low.endswith(".vtk"):
        return check_vtk_polydata(path)
    if low.endswith(".msh"):
        return check_fluent_msh(path)
    if low.endswith(".json"):
        try:
            with open(lp(path), "rb") as f:
                json.loads(f.read().decode("utf-8"))
        except (ValueError, OSError) as e:
            return {"ok": False, "problems": [f"invalid JSON: {e}"]}
        return {"ok": True, "problems": []}
    if os.path.getsize(lp(path)) == 0 and not low.endswith(".txt"):
        return {"ok": False, "problems": ["empty file"]}
    return {"ok": True, "problems": []}


# ------------------------------------------------------------------------------------------ backend log
_NUM = r"([-+0-9.eE]+)"
_SUMMARY_RES = [
    ("points_faces_cells", re.compile(r"points\s+(\d+)\s+faces\s+(\d+)\s+\(internal\s+(\d+)\)\s+cells\s+(\d+)")),
    ("nonOrtho", re.compile(r"non-orthogonality max " + _NUM + r" avg " + _NUM)),
    ("skewness", re.compile(r"skewness max " + _NUM)),
    ("negVolumes", re.compile(r"negative volumes (\d+)")),
    ("negPyramids", re.compile(r"negative face pyramids (\d+)")),
    ("flatness", re.compile(r"face flatness min " + _NUM)),
    ("openness", re.compile(r"cell openness max " + _NUM)),
    ("triangles", re.compile(r"surface mesh: (\d+) triangles")),
    ("volDiff", re.compile(r"mesh/CAD volume difference " + _NUM)),
    ("maxCell", re.compile(r"largest cell size \(cube root of volume\) " + _NUM)),
]


def parse_backend_log(text):
    """Summary numbers and the final verdict of a polyMesher run.

    Returns {"complete": last non-empty line is the RESULT line, "result": RESULT text or None,
    "verdict": valid | valid_limits_exceeded | invalid | unknown | None, "summary": {...}}."""
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    res = None
    for l in reversed(lines):
        if l.startswith("RESULT:"):
            res = l[len("RESULT:"):].strip()
            break
    complete = bool(lines) and lines[-1].startswith("RESULT:")
    verdict = None
    if res is not None:
        r = res.lower()
        if r.startswith("mesh valid, all quality limits met"):
            verdict = "valid"
        elif r.startswith("mesh valid"):
            verdict = "valid_limits_exceeded"
        elif "invalid" in r:
            verdict = "invalid"
        elif r.startswith(("surface mesh generated", "geometry imported")):
            verdict = "valid"
        else:
            verdict = "unknown"
    s = {}
    for key, rx in _SUMMARY_RES:
        m = None
        for l in lines:
            mm = rx.search(l)
            if mm:
                m = mm
        if not m:
            continue
        g = m.groups()
        if key == "points_faces_cells":
            s.update(points=int(g[0]), faces=int(g[1]), internalFaces=int(g[2]), cells=int(g[3]))
        elif key == "nonOrtho":
            s.update(nonOrthoMax=float(g[0]), nonOrthoAvg=float(g[1]))
        elif key == "skewness":
            s["skewnessMax"] = float(g[0])
        elif key == "negVolumes":
            s["negativeVolumes"] = int(g[0])
        elif key == "negPyramids":
            s["negativeFacePyramids"] = int(g[0])
        elif key == "flatness":
            s["faceFlatnessMin"] = float(g[0])
        elif key == "openness":
            s["cellOpennessMax"] = float(g[0])
        elif key == "triangles":
            s["triangles"] = int(g[0])
        elif key == "volDiff":
            s["volumeDifference"] = float(g[0])
        elif key == "maxCell":
            s["largestCellSize"] = float(g[0])
    return {"complete": complete, "result": res, "verdict": verdict, "summary": s}
