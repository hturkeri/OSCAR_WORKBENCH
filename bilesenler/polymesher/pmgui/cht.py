"""Multi-region (CHT: fluid + solid) meshes in the GUI: project settings, cfg lines, results on disk, combined display.
No Qt here (the panel is pmgui.cht_widgets).  Backend side: pm_cht.hpp, docs/cht_cok_bolge.md.

Project state ``state["regions"]`` = {"on": bool, "tol": float (CAD units), "list": [region, ...]} with
"pending": True while the list is a proposal the user has not accepted (no mesh until then);
region = {"name", "type": "fluid"|"solid", "volumes": [ids], "maxSize": 0 = global, "thicknessCells": 0 = off, solids only}.
"""
import json
import os
import re
import shutil

import numpy as np

from . import bolge_oneri

SUMMARY = "cht_ag.json"  # <case>/constant/cht_ag.json, written by the backend
SCHEMA = "polymesher-cht/1"
TYPES = (("fluid", "akışkan"), ("solid", "katı"))
TYPE_TR = dict(TYPES)


def default_regions():
    return {"on": False, "tol": 0.0, "list": []}


_SUPPORT = {}


def backend_supports(path):
    """True when the backend knows the cfg key 'region' (scripts count as capable).  Cached per file."""
    try:
        st = os.stat(path)
    except (OSError, TypeError, ValueError):
        return False
    key = (os.path.abspath(path), st.st_mtime_ns, st.st_size)
    if key not in _SUPPORT:
        try:
            with open(path, "rb") as f:
                data = f.read()
            _SUPPORT[key] = SCHEMA.encode() in data or not data.startswith((b"MZ", b"\x7fELF"))
        except OSError:
            _SUPPORT[key] = False
    return _SUPPORT[key]


def clean_name(text, fallback="bolge"):
    """A region name the backend and OpenFOAM accept: letter first, then letters, digits, _."""
    t = str(text).translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU"))
    t = re.sub(r"[^A-Za-z0-9_]+", "_", t).strip("_")
    if not t:
        return fallback
    if not t[0].isalpha():
        t = fallback + "_" + t
    return t + "_" if t in ("polyMesh", "region0") else t


def normalize(reg, volumes=None):
    """Complete a stored setting; with volumes (ids of the geometry) solids that no longer exist are dropped."""
    out = default_regions()
    if not isinstance(reg, dict):
        return out
    out["on"] = bool(reg.get("on"))
    if reg.get("pending"):  # proposed by the program, not yet accepted by the user (key only when true: old fingerprints)
        out["pending"] = True
    out["tol"] = max(0.0, float(reg.get("tol", 0.0) or 0.0))
    seen = set()
    for r in reg.get("list") or []:
        vols = [int(v) for v in r.get("volumes", []) if int(v) not in seen and (volumes is None or int(v) in volumes)]
        if not vols:
            continue
        seen |= set(vols)
        typ = r.get("type") if r.get("type") in TYPE_TR else "solid"
        out["list"].append({"name": clean_name(r.get("name", "")), "type": typ, "volumes": vols,
                            "maxSize": max(0.0, float(r.get("maxSize", 0.0) or 0.0)),
                            "thicknessCells": int(r.get("thicknessCells", 0) or 0) if typ == "solid" else 0})
    return out


def suggest(volumes, names, facevol_all, zones, labels=None, contact=None):
    """(regions for the settings, {solid: {"sure", "why"}}); the reasoning is in pmgui.bolge_oneri."""
    regions, notes, by = [], {}, {}
    for r in bolge_oneri.suggest(volumes, names, facevol_all, zones, labels, contact):
        notes[r["volume"]] = {"sure": r["sure"], "why": r["why"]}
        if r["name"] in by:
            by[r["name"]]["volumes"].append(r["volume"])
            continue
        by[r["name"]] = {"name": r["name"], "type": r["type"], "volumes": [r["volume"]], "maxSize": 0.0, "thicknessCells": 0}
        regions.append(by[r["name"]])
    return regions, notes


def check(reg, volumes, mesher="mimesh", proposal_ok=False):
    """Error text ('' = usable; proposal_ok: also before the user accepted the proposed regions).  volumes: ids that must belong to a region (BOI solids left out)."""
    if mesher != "mimesh":
        return "Çok bölgeli ağ yalnız MiMesh ile üretilir (Hacim Ağı görevindeki 'Ağ üretici')."
    L = reg["list"]
    have = {v for r in L for v in r["volumes"]}
    miss = [str(v) for v in volumes if v not in have]
    if miss:
        return "Bölgesi olmayan katı: " + ", ".join(miss)
    if not any(r["type"] == "fluid" for r in L) or not any(r["type"] == "solid" for r in L):
        return "En az bir akışkan ve bir katı bölge gerekir."
    names = [r["name"] for r in L]
    if len(set(names)) != len(names):
        return "Aynı bölge adı iki kez kullanılmış."
    if reg.get("pending") and not proposal_ok:
        return "Bölge türleri henüz polyMesher'ın önerisi: geometri adımındaki tabloyu gözden geçirip 'Öneriyi Onayla'ya basın."
    return ""


def cfg_lines(reg, check_only=False):
    L = []
    for r in reg["list"]:
        s = f"region {r['name']} {r['type']} volumes " + " ".join(map(str, r["volumes"]))
        if r["maxSize"] > 0:
            s += f" maxSize {r['maxSize']:g}"
        if r["type"] == "solid" and r["thicknessCells"] >= 2:
            s += f" thicknessCells {r['thicknessCells']}"
        L.append(s)
    if reg["tol"] > 0:
        L.append(f"regionTolerance {reg['tol']:g}")
    if check_only:
        L.append("regionCheck on")
    return L


def parse_walls(out):
    """'CHTWALL a patchA b patchB area thickness yuzler ... komsu ...' lines of a regionCheck run."""
    W = []
    for line in out.splitlines():
        p = line.split()
        if len(p) < 9 or p[0] != "CHTWALL" or p[7] != "yuzler" or "komsu" not in p:
            continue
        k = p.index("komsu")
        try:
            W.append({"region": p[1], "patch": p[2], "neighbourRegion": p[3], "neighbourPatch": p[4], "area": float(p[5]),
                      "thickness": float(p[6]), "faces": sorted({int(x) for x in p[8:k] + p[k + 1:]})})
        except ValueError:
            continue
    return W


def result_text(out):
    """The backend's closing summary of a multi-region run (region sizes and quality, wall check, cells across the solids)."""
    keep = []
    for line in out.splitlines():
        if line.startswith("[CHT]") and (" <-> " in line and ("GECTI" in line or "KALDI" in line) or line.startswith("[CHT]   ")
                                          or ": ortanca kalinlik " in line):
            keep.append(line[5:].strip())
    return "\n".join(keep)


# ------------------------------------------------------------------------------------------------ results on disk
def read_summary(case_dir):
    """cht_ag.json of the case, or None (no multi-region mesh, another schema, damaged file)."""
    try:
        with open(os.path.join(case_dir, "constant", SUMMARY), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("schema") != SCHEMA or not d.get("regions"):
        return None
    return d


def region_dirs(case_dir, summary):
    """[(name, type, polyMesh folder)] of the regions."""
    return [(r["name"], r["type"], os.path.join(case_dir, *r["mesh"].split("/"))) for r in summary["regions"]]


def retire(case_dir):
    """The case gets a single-region mesh: the multi-region files are set aside, or the solver would use the old regions."""
    con = os.path.join(case_dir, "constant")
    if os.path.isfile(os.path.join(con, SUMMARY)):
        for f in (SUMMARY, "regionProperties"):
            if os.path.isfile(os.path.join(con, f)):
                os.replace(os.path.join(con, f), os.path.join(con, f + ".onceki"))


def commit(src_case, dst_case, trash):
    """Move the multi-region mesh of src_case into dst_case (its earlier meshes go to the folder trash, which the caller
    removes).  The summary is moved last: it marks a complete result.  Raises OSError."""
    s = read_summary(src_case)
    if s is None:
        raise OSError(f"{SUMMARY} okunamadı")
    con = os.path.join(dst_case, "constant")
    os.makedirs(con, exist_ok=True)
    os.makedirs(trash, exist_ok=True)
    if os.path.isfile(os.path.join(con, SUMMARY)):
        os.replace(os.path.join(con, SUMMARY), os.path.join(trash, SUMMARY))
    for r in s["regions"]:
        d = os.path.join(con, r["name"])
        os.makedirs(d, exist_ok=True)
        for f in ("polyMesh", "polyMesher_kayit.json", "duzlem_parcalar.json", "polymesher_tani.json"):  # the solver's own files of the region stay
            if os.path.exists(os.path.join(d, f)):
                os.replace(os.path.join(d, f), os.path.join(trash, f"{r['name']}_{f}"))
            if os.path.exists(os.path.join(src_case, "constant", r["name"], f)):
                os.replace(os.path.join(src_case, "constant", r["name"], f), os.path.join(d, f))
    if os.path.isdir(os.path.join(con, "polyMesh")):  # single-region mesh of an earlier run
        shutil.rmtree(os.path.join(con, "polyMesh.onceki"), ignore_errors=True)
        os.replace(os.path.join(con, "polyMesh"), os.path.join(con, "polyMesh.onceki"))
    for f in ("regionProperties", SUMMARY):
        os.replace(os.path.join(src_case, "constant", f), os.path.join(con, f))
    return s


# ------------------------------------------------------------------------------------------------ combined display
def combine(cls, meshes, case_dir):
    """One display mesh (class cls = PolyMeshData) of several region meshes; faces: all internal ones first."""
    if len(meshes) == 1:
        return meshes[0]
    m = cls.__new__(cls)
    m.polymesh_dir, m.big = os.path.join(case_dir, "constant", "polyMesh"), any(x.big for x in meshes)
    po = np.cumsum([0] + [len(x.pts) for x in meshes])
    co = np.cumsum([0] + [x.n_cells for x in meshes])
    m.pts = np.concatenate([x.pts for x in meshes])
    m.n_cells = int(co[-1])

    def nodes(x, inner):
        c = int(x.cstart[x.n_int]) if x.n_int < x.n_faces else len(x.conn)
        return x.conn[:c] if inner else x.conn[c:]

    m.conn = np.concatenate([nodes(x, True) + po[i] for i, x in enumerate(meshes)] +
                            [nodes(x, False) + po[i] for i, x in enumerate(meshes)]).astype(np.int32)
    m.sizes = np.concatenate([x.sizes[:x.n_int] for x in meshes] + [x.sizes[x.n_int:] for x in meshes])
    m.owner = np.concatenate([x.owner[:x.n_int] + co[i] for i, x in enumerate(meshes)] +
                             [x.owner[x.n_int:] + co[i] for i, x in enumerate(meshes)]).astype(np.int32)
    m.neigh = np.concatenate([x.neigh + co[i] for i, x in enumerate(meshes)]).astype(np.int32)
    m.n_int, m.n_faces = len(m.neigh), len(m.sizes)
    m.cstart = np.cumsum(m.sizes, dtype=np.int64) - m.sizes
    m.patches, first = [], m.n_int
    for x in meshes:
        m.patches += [(n, t, st - x.n_int + first, nf) for n, t, st, nf in x.patches]
        first += x.n_faces - x.n_int
    m._finish(lambda f, t: None)
    return m
