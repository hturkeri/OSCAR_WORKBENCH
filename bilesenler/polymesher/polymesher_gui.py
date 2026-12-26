#!/usr/bin/env python3
"""polyMesher GUI - guided meshing workflow (Fluent-Meshing style workspace) on top of the polyMesher backend.
The user interface is in Turkish; theme, icons, ribbon, workflow model, enable rules and per-user settings live in
the pmgui package next to this file.

    pip install PyQt5 vtk numpy
    python polymesher_gui.py [project.json | model.step | model.scdoc]

SpaceClaim documents (.scdoc/.scdocx) are read directly by the scdoc_cad package next to this
script: the analytic CAD is converted to STEP and the Named Selections become boundary zones.

The backend executable is looked up in this order: environment variable POLYMESHER,
the folder of this script, the PATH.
"""
import html
import json
import os
import re
import shutil
import sys
import time
import warnings

import numpy as np
from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt

import vtk
from vtk.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor
from vtk.util import numpy_support as nps

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from pmgui import bl_log, bl_settings, boi_auto, bolge_oneri, icons, rules, run_settings  # noqa: E402
from pmgui.ayar_widgets import (Collapsible, PlanarSummary, SurfSummary, TaniSummary, VolRatioSummary,  # noqa: E402
                                hint_label)
from pmgui.bl_widgets import BLSummary, StageList  # noqa: E402
from pmgui import bigmesh, planar_view, project_paths  # noqa: E402
from pmgui import cht as pm_cht  # noqa: E402
from pmgui import tani as pm_tani  # noqa: E402
from pmgui import live_feed  # noqa: E402
from pmgui.cht_widgets import RegionPanel  # noqa: E402
from pmgui.yplus_widgets import YPlusDialog  # noqa: E402
from pmgui.prefs_dialog import PreferencesDialog  # noqa: E402
from pmgui.ribbon import RibbonBar  # noqa: E402
from pmgui.view_tools import ToolStrip, ViewTabs  # noqa: E402
from pmgui.settings import ViewerPrefs, settings  # noqa: E402
from pmgui.theme import TOKENS, TYPE_COLORS, ZONE_PALETTE, Sizes, ensure_theme, rgb01, rgb255  # noqa: E402
from pmgui.workflow import (DEPENDENTS, OPTIONAL, OPTIONAL_PENDING_TEXT, STATUS_HELP, STATUS_TEXT, UNUSED_ICON, UNUSED_TEXT,  # noqa: E402
                            TASKS_EN, TASKS_TR, WorkflowTree, display_status, task_title)
try:  # detached surface / volume runs and live watching (pmgui/job_watch.py); without them runs use QProcess
    from pmgui import detjob, job_watch  # noqa: E402
    from pmgui import pmsurf  # noqa: E402
except Exception:  # noqa: BLE001
    detjob = job_watch = pmsurf = None

APP_NAME = "MiHAD Mesher"
APP_VERSION = "2026.11"
TASKS = list(TASKS_EN)  # English task names (backend / log compatibility); the GUI shows TASKS_TR
T_IMPORT, T_ZONES, T_PERIODIC, T_LOCAL, T_SURFACE, T_LAYERS, T_VOLUME = range(7)
ZONE_TYPES = ["wall", "inlet", "outlet", "symmetry", "patch"]
ZONE_TYPE_TR = {"wall": "duvar (wall)", "inlet": "giriş (inlet)", "outlet": "çıkış (outlet)",
                "symmetry": "simetri (symmetry)", "patch": "yama (patch)", "periodic": "periyodik (periodic)"}
UNITS = [("mm", 1e-3), ("m", 1.0), ("cm", 1e-2), ("in", 0.0254)]
_C = TOKENS.colors
PALETTE = list(ZONE_PALETTE)
COL_UNASSIGNED = rgb255(_C.unassigned)  # default wall zone; follows the wall colour preference at run time
COL_SELECTED = rgb255(_C.selected)
COL_CUT = rgb255(_C.cut_surface)
COL_BOI = rgb01(_C.boi)  # translucent bodies of influence
BOI_OPACITY = 0.25
PER_COL_A = rgb255(_C.per_a)  # periodic preview: side 1, side 2, side 1 mapped onto side 2, rotation axis
PER_COL_B = rgb255(_C.per_b)
PER_COL_OVERLAY = rgb01(_C.per_overlay)
PER_COL_AXIS = rgb01(_C.per_axis)
PER_OVERLAY_OPACITY = 0.35
TANI_COL_OVERLAY = rgb01(_C.bad_cells)  # diagnosis cell / face set shown in the 3D view (pmgui.tani)
BOI_FILE_EXT = (".step", ".stp", ".scdoc", ".scdocx")
DEFAULT_ZONE = "walls"
STAGE_DIR = ".pm_stage"  # backend outputs are written here first and moved into place only on success
# saved surface mesh (backend keywords surfaceSave / surfaceLoad, docs/yuzey_yeniden_kullanim.md): written by the surface
# step (and refreshed by a volume run), read by the volume step; the backend checks its fingerprint and meshes the surface
# again when it does not match (the GUI never decides that a saved surface is valid)
SURF_SAVE = "surface.pmsurf"

# Settings put on the widgets when a NEW geometry is imported (not when a saved project is reopened, whose values are
# kept).  Chosen 2026-11-21 against the Fluent 23.1 watertight mesh of the swirler (SURUM_NOTLARI_v21/v22.txt):
# local surface size field (no per-face size chain), narrow-face sizing ~ Fluent "Cells Per Gap 1, Scope edges",
# volume size scale 0.8 (the tets come out ~1.4-1.5 x their target), neighbour volume ratio limit 20, 3 layers.
# default_state() keeps the backend defaults (tests compare it with pmgui.run_settings / bl_settings).
NEW_GEOMETRY_PROFILE = {"faceSizing": "local", "narrowFaceCells": 1, "volumeSizeScale": 0.8, "maxVolumeRatio": 20.0,
                        "layers_n": 3}


def default_state():
    return {
        "geometry": "", "unit": "mm", "workdir": "",
        "zones": [],  # {name, type, faces: [int]}
        "periodics": [],  # {a, b, kind, origin, axis, angle, shift; optional n (sectors), residual (bbox diagonal fraction)}
        "regions": {"on": False, "tol": 0.0, "list": []},  # multi-region (CHT) mesh: {on, tol, list} (pmgui.cht)
        "local": [],  # {kind: face|body|boi, zone, body, box, size; boi: source file|volume|box, file (path rel. to workdir)}
        # surface size options: keys and defaults mirror pmgui.run_settings.SIZING_DEFAULTS (checked by a test)
        "sizing": {"minSize": 0.0, "maxSize": 0.0, "growth": 1.2, "curvAngle": 18.0,
                   "faceSizing": "auto", "faceSizeRatio": 1.5,
                   "surfaceCurvature": False, "surfaceGrowthMode": "default", "surfaceGrowth": 1.2, "gapCells": 0,
                   "gapPatches": [], "gapAngle": 45.0, "narrowFaceCells": 0, "narrowFaceSpread": 0,
                   "surfaceImprove": False, "boiBelowMinSize": False},
        # boundary layers: keys and defaults mirror pmgui.bl_settings.LAYER_DEFAULTS (checked by a test); old projects
        # are completed by bl_settings.normalize_layers when loaded
        "layers": {"enabled": True, "method": "uniform", "n": 4, "growth": 1.2, "transition": 0.272,
                   "firstHeight": 0.1, "thickness": "local", "zones": [],
                   "layerMethod": "first", "mode": "firstHeightRel", "aspectRatio": 5.0, "keepFirstHeight": False,
                   "keepFirstMode": "grow", "offsetCorrection": False, "termination": "full", "blRecord": True,
                   "firstHeightRel": 0.05, "constant": True, "constLastRatio": 0.4, "constMaxGrowth": 1.5, "constKeepSharp": False},
        "volume": {"maxNonOrtho": 70.0, "maxSkew": 4.0, "featureAngle": 40.0, "foamCase": "foamCase",
                   "fluent": True, "fluentFile": "mesh.msh", "faceTetPolish": True, "renumber": True, "maxCellSize": 0.0,
                   "threads": 0, "tetThreads": 1, "tetAlgorithm": "hxt", "mesher": "mimesh",
                   # volume size field / volume transition / planarity / dual cleanup: mirror
                   # pmgui.run_settings.VOLUME_DEFAULTS (checked by a test)
                   "maxVolumeRatio": 0.0, "sizeSources": "wall", "capStart": False, "capThicknessRatio": 3.0,
                   "capGapCells": 2.0, "sizeGrowth": "envelope", "sizeFieldMode": "geometric",
                   "volumeSizeScale": 1.0, "featureEdges": "union", "cadFeatures": True, "planarFaces": True, "facePlanarTol": 0.05,
                   "planarSplit": True, "planarStrict": False, "edgeMerge": True, "smallFace": True,
                   "smoothTarget": True, "smoothPerturb": True, "meshFormat": "binary", "checkMeshLimits": True,
                   # full debug report of the run (polyMesher 'debug off|on|full', pm_debug.hpp): log only, never the mesh
                   "debug": "off"},
    }


def find_backend():
    exe = "polyMesher.exe" if os.name == "nt" else "polyMesher"
    cands = [os.environ.get("POLYMESHER", ""), os.path.join(os.path.dirname(os.path.abspath(__file__)), exe)]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return shutil.which("polyMesher") or ""


_REUSE_SUPPORT = {}


def backend_supports_surface_reuse(path):
    """True when the backend executable knows the keywords surfaceSave / surfaceLoad (an older backend rejects unknown
    keywords, so the GUI writes them only for a backend that has them).  Cached per file (path, mtime, size)."""
    try:
        st = os.stat(path)
    except (OSError, TypeError, ValueError):
        return False
    key = (os.path.abspath(path), st.st_mtime_ns, st.st_size)
    hit = _REUSE_SUPPORT.get(key)
    if hit is None:
        try:
            with open(path, "rb") as f:
                hit = b"surfaceLoad" in f.read()
        except OSError:
            hit = False
        _REUSE_SUPPORT[key] = hit
    return hit


_DEBUG_SUPPORT = {}


def backend_supports_debug(path):
    """True when the backend executable knows the keyword 'debug' (full debug report, pm_debug.hpp); an older backend
    rejects unknown keywords, so the GUI writes it only for a backend that has it.  Scripts (tests) count as capable.
    Cached per file (path, mtime, size)."""
    try:
        st = os.stat(path)
    except (OSError, TypeError, ValueError):
        return False
    key = (os.path.abspath(path), st.st_mtime_ns, st.st_size)
    hit = _DEBUG_SUPPORT.get(key)
    if hit is None:
        try:
            with open(path, "rb") as f:
                data = f.read()
            hit = (b"polyMesher.debug/1" in data) or not data.startswith((b"MZ", b"\x7fELF"))
        except OSError:
            hit = False
        _DEBUG_SUPPORT[key] = hit
    return hit


# task keys of the live feed and of the MCP (gui_command task=..., mcp_servers/polymesher gui_launcher.TASKS)
LIVE_TASK_KEYS = ("import", "zones", "periodic", "local", "surface", "layers", "volume")
DEBUG_DIR = "debug"  # <work folder>/debug/polyMesher_debug_{yuzey,hacim}.log + .json
DEBUG_LEVELS = (("off", "kapalı"), ("on", "açık (zamanlama, bellek, tanı satırları)"),
                ("full", "tam (bütün hesaplama adımlarının raporu; yavaş)"))
DEBUG_TIP = ("Tam debug raporu (polyMesher 'debug on|full'). Açıkken koşunun ekrana yazdığı her satır, geçen süre ve "
             "aşama adıyla <çıktı>/polyMesher_debug.log dosyasına; aşama zaman çizelgesi, hatalar, uyarılar, etiket "
             "sayıları ve zamanlayıcılar <çıktı>/polyMesher_debug.json özetine yazılır. 'tam' ayrıca bütün aşamaların "
             "ayrıntılı tanı raporlarını (PM_DIAG vb.) açar; koşu yavaşlar. Ağ değişmez. Claude Code bu dosyaları "
             "polymesher MCP'nin read_debug_report / diagnose_debug araçlarıyla okur.")


_MIMESH_SUPPORT = {}


def backend_lacks_mimesh(path):
    """True when the backend is a compiled executable without the Gmsh-free MiMesh kernel (a build without OCCT: it stops
    on 'mesher mimesh'). Scripts and unreadable files count as capable. Cached per file (path, mtime, size)."""
    try:
        st = os.stat(path)
    except (OSError, TypeError, ValueError):
        return False
    key = (os.path.abspath(path), st.st_mtime_ns, st.st_size)
    hit = _MIMESH_SUPPORT.get(key)
    if hit is None:
        try:
            with open(path, "rb") as f:
                data = f.read()
            hit = data[:4] in (b"MZ\x90\x00", b"\x7fELF") or data[:2] == b"MZ"
            hit = hit and b"PM_MIMESH_GMSHSIZ_1" not in data
        except OSError:
            hit = False
        _MIMESH_SUPPORT[key] = hit
    return hit


SCDOC_EXT = (".scdoc", ".scdocx")


def is_scdoc(path):
    return path.lower().endswith(SCDOC_EXT)


def convert_scdoc(path):
    """SpaceClaim document -> (STEP text, manifest) with the independent reader (no SpaceClaim needed)."""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    from scdoc_cad.acis_source import convert_exact_source
    return convert_exact_source(path)


def write_face_identities(manifest, path, scale=1000.0):
    """Boundary samples of every SCDOC face for the backend's exact face matching (model units: mm)."""
    h = manifest["header"]
    tol = max(h["absolute_tolerance"] * h["units_mm"] / 1000 * 5, 1e-9) * scale
    with open(path, "w") as f:
        f.write(repr(tol) + "\n")
        for moniker, ident in manifest["face_identities"].items():
            pts = np.unique(np.asarray(ident["boundary_points_m"], dtype=float), axis=0) * scale
            f.write(f"{moniker} {ident['kind']} {len(pts)}\n")
            f.write("\n".join(" ".join(repr(float(x)) for x in row) for row in pts) + "\n")


def zone_type_from_name(name):
    n = name.lower()
    if any(k in n for k in ("inlet", "giris", "giriş", "inflow")):
        return "inlet"
    if any(k in n for k in ("outlet", "cikis", "çıkış", "outflow")):
        return "outlet"
    if "sym" in n or "simetri" in n:
        return "symmetry"
    if any(k in n for k in ("periodic", "periyodik", "cyclic", "interface")):
        return "patch"
    return "wall"


def sig(x, n=3):
    return float(f"{x:.{n}g}") if x else 0.0


# ----------------------------------------------------------------------------- mesh data
class _Body:
    """The bytes between the outer parentheses of a list file, as a window on the file's bytes (no second copy)."""

    def __init__(self, buf, lo, hi):
        self.buf, self.lo, self.hi = buf, lo, hi

    def __len__(self):
        return self.hi - self.lo

    def find(self, sep, start):
        j = self.buf.find(sep, self.lo + start, self.hi)
        return j if j < 0 else j - self.lo

    def __getitem__(self, sl):
        return self.buf[self.lo + sl.start:self.lo + sl.stop]

    def bytes(self):
        return self.buf[self.lo:self.hi]

    def replace(self, a, b):
        return self.bytes().replace(a, b)

    def translate(self, t):
        return self.bytes().translate(t)


def _foam_body(path):
    """(declared size or -1, body of an ASCII OpenFOAM list file: the bytes between the outer parentheses)."""
    with open(path, "rb") as f:
        s = f.read()
    h = s.index(b"}", s.index(b"FoamFile")) + 1
    i = s.index(b"(", h)
    head = s[h:i].split()
    try:
        n = int(head[-1]) if head else -1
    except ValueError:
        n = -1
    return n, _Body(s, i + 1, s.rindex(b")"))


def _numbers(text, dtype, count=-1):
    """All numbers of a list body (parentheses are separators); C-speed parse. When the expected count is
    not given or not met (np.fromstring stops silently at a parse error) the slower split parse is used."""
    if isinstance(text, str):
        text = text.encode()
    if isinstance(text, _Body):
        text = text.bytes()
    text = text.translate(_PAREN_TO_SPACE)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        a = np.fromstring(text, dtype=dtype, sep=" ")
    if count >= 0 and a.size == count:
        return a
    return np.array(text.split(), dtype=dtype)


_PAREN_TO_SPACE = bytes.maketrans(b"()", b"  ")


def _face_list(body):
    """OpenFOAM faceList body 'n(a b c ...)' (one or several lines per face) -> (flat legacy array, offsets).

    Every '(' is turned into a -1 marker so that the start of every face is known without a Python loop
    over the faces; vertex labels are never negative."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        a = np.fromstring(body.replace(b"(", b" -1 ").replace(b")", b" "), dtype=np.int64, sep=" ")
    mark = np.flatnonzero(a < 0)
    flat = a[a >= 0]
    offs = mark - np.arange(len(mark)) - 1
    ok = len(offs) > 0 and offs[0] == 0
    if ok:
        nxt = np.append(offs[1:], len(flat))
        ok = bool(np.all(nxt - offs == flat[offs] + 1))
    if not ok:  # unexpected layout: the plain sequential scan
        flat = _numbers(body, np.int64)
        offs, i, n = [], 0, len(flat)
        while i < n:
            offs.append(i)
            i += int(flat[i]) + 1
        offs = np.array(offs, dtype=np.int64)
    return flat, offs


CHUNK_BYTES = 16 << 20  # text parsed per step: bounds the temporary memory and the time the GUI thread is held


def _chunks(body, paren=True):
    """Pieces of a list body of about CHUNK_BYTES that end after a ')' (paren lists) or at a line end, so that
    no entry is split."""
    pos, n = 0, len(body)
    sep = b")" if paren else b"\n"
    while pos < n:
        end = min(pos + CHUNK_BYTES, n)
        if end < n:
            j = body.find(sep, end)
            end = n if j < 0 else j + 1
        yield body[pos:end]
        pos = end


def _parse_chunked(body, dtype, ncols, count, progress, lo, hi, label):
    """Numbers of a points / labels body, parsed chunk by chunk (fast path); None if the declared count is not met
    (the caller then uses the slow exact parse)."""
    out = []
    done = 0
    for c in _chunks(body, paren=ncols > 1):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            out.append(np.fromstring(c.translate(_PAREN_TO_SPACE), dtype=dtype, sep=" "))
        done += len(c)
        if progress:
            progress(lo + (hi - lo) * done / max(len(body), 1), label)
    a = np.concatenate(out) if out else np.empty(0, dtype)
    return a if count >= 0 and a.size == count * ncols else None


def _faces_chunked(body, progress, lo, hi):
    """faceList body -> (sizes, conn) as int32, chunk by chunk; None on an unexpected layout."""
    sizes, conn, done = [], [], 0
    for c in _chunks(body):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            a = np.fromstring(c.replace(b"(", b" -1 ").replace(b")", b" "), dtype=np.int32, sep=" ")
        mark = np.flatnonzero(a < 0)
        flat = a[a >= 0]
        offs = mark - np.arange(len(mark)) - 1
        if len(offs) == 0 or offs[0] != 0:
            return None
        nxt = np.append(offs[1:], len(flat))
        if not np.all(nxt - offs == flat[offs] + 1):
            return None
        sizes.append(flat[offs])
        keep = np.ones(len(flat), dtype=bool)
        keep[offs] = False
        conn.append(flat[keep])
        done += len(c)
        if progress:
            progress(lo + (hi - lo) * done / max(len(body), 1), "yüzler okunuyor")
    return np.concatenate(sizes), np.concatenate(conn)


def declared_faces(polymesh_dir):
    """Face count declared in the header of <polyMesh>/faces (first KiB only); -1 when not readable."""
    try:
        with open(os.path.join(polymesh_dir, "faces"), "rb") as f:
            head = f.read(4096)
        h = head.index(b"}", head.index(b"FoamFile")) + 1
        n = int(re.sub(rb"//[^\n]*", b" ", head[h:head.index(b"(", h)]).split()[-1])
        # binary faceCompactList (meshFormat binary): the first list holds the nFaces + 1 offsets
        return n - 1 if re.search(rb"class\s+faceCompactList\s*;", head[:h]) else n
    except (OSError, ValueError, IndexError):
        return -1


class PolyMeshData:
    """OpenFOAM polyMesh loaded into numpy arrays for display (boundary + crinkle cut).

    Connectivity is kept as int32 and parsed in chunks (peak memory ~ the arrays themselves, not several text
    copies). big=True (very large meshes, see ViewerPrefs.big_mesh_faces): the cell centres needed only by the
    clipping plane are computed on demand (ensure_cc) instead of at load time.
    progress(fraction, text) is called between steps and may raise to cancel the load."""

    def __init__(self, polymesh_dir, to_cad_units=1.0, progress=None, big=False):
        # the mesh is written in metres; the view (CAD, surface mesh, camera) works in the CAD length unit
        d = polymesh_dir
        self.polymesh_dir = d
        self.big = bool(big)
        pr = progress or (lambda f, t: None)
        from pmgui import foam_binary
        if foam_binary.is_binary_polymesh(d):  # meshFormat binary: read the binary lists directly
            pr(0.0, "ikili polyMesh okunuyor")
            m = foam_binary.read_binary_polymesh(d)  # arrays read straight from the files (np.fromfile), int32 labels
            self.pts = m.pop("points")
            if to_cad_units != 1.0:
                self.pts *= to_cad_units  # in place: the array is ours
            offs = m.pop("offsets")
            self.conn = m.pop("conn").astype(np.int32, copy=False)  # label=32: no copy
            self.sizes = np.diff(offs).astype(np.int32, copy=False)
            self.n_faces = len(self.sizes)
            # face i owns conn[cstart[i]:cstart[i] + sizes[i]]; int32 offsets suffice below 2^31 face-node entries
            self.cstart = offs[:-1] if len(self.conn) < 2 ** 31 - 1 and offs.dtype == np.int32 else offs[:-1].astype(np.int64)
            self.owner = m.pop("owner").astype(np.int32, copy=False)
            self.neigh = m.pop("neighbour").astype(np.int32, copy=False)
            self.n_int = len(self.neigh)
            self.n_cells = int(max(self.owner.max(), self.neigh.max() if len(self.neigh) else 0)) + 1
            self.patches = [(q["name"], q["type"], q["startFace"], q["nFaces"]) for q in m["patches"]]
            self._finish(pr)
            return
        pr(0.0, "noktalar okunuyor")
        n, body = _foam_body(os.path.join(d, "points"))
        a = _parse_chunked(body, float, 3, n, pr, 0.0, 0.2, "noktalar okunuyor")
        del body
        self.pts = (a if a is not None else _numbers(_foam_body(os.path.join(d, "points"))[1], float, 3 * n)).reshape(-1, 3)
        self.pts = self.pts * to_cad_units
        del a
        if n >= 0 and len(self.pts) != n:
            raise ValueError(f"points: {len(self.pts)} read, {n} declared")
        n, body = _foam_body(os.path.join(d, "faces"))
        r = _faces_chunked(body, pr, 0.2, 0.7)
        if r is None:  # unexpected layout: the exact one-shot parse
            flat, offs = _face_list(body)
            r = (flat[offs].astype(np.int32), np.delete(flat, offs).astype(np.int32))
            del flat, offs
        del body
        self.sizes, self.conn = r
        self.n_faces = len(self.sizes)
        if n >= 0 and self.n_faces != n:
            raise ValueError(f"faces: {self.n_faces} read, {n} declared")
        self.cstart = np.cumsum(self.sizes, dtype=np.int64) - self.sizes  # face i owns conn[cstart[i]:cstart[i] + sizes[i]]
        pr(0.7, "owner / neighbour okunuyor")
        n, body = _foam_body(os.path.join(d, "owner"))
        a = _parse_chunked(body, np.int32, 1, n, None, 0, 0, "")
        self.owner = a if a is not None else _numbers(body, np.int32, n)
        n, body = _foam_body(os.path.join(d, "neighbour"))
        a = _parse_chunked(body, np.int32, 1, n, None, 0, 0, "")
        self.neigh = a if a is not None else _numbers(body, np.int32, n)
        del body, a
        self.n_int = len(self.neigh)
        self.n_cells = int(max(self.owner.max(), self.neigh.max() if len(self.neigh) else 0)) + 1
        with open(os.path.join(d, "boundary")) as f:
            b = f.read()
        self.patches = []
        for m in re.finditer(r"(\S+)\s*\{([^}]*)\}", b[b.index("(") + 1:]):
            body = m.group(2)
            typ = re.search(r"type\s+(\w+);", body).group(1)
            nf = int(re.search(r"nFaces\s+(\d+);", body).group(1))
            st = int(re.search(r"startFace\s+(\d+);", body).group(1))
            self.patches.append((m.group(1), typ, st, nf))
        self._finish(pr)

    def _finish(self, pr):
        self.face_patch = np.full(self.n_faces, -1, dtype=np.int32)
        for k, (_, _, st, nf) in enumerate(self.patches):
            self.face_patch[st:st + nf] = k
        self.lo, self.hi = self.pts.min(0), self.pts.max(0)
        self._cc = None
        self.load_planar_groups()
        if not self.big:
            self.ensure_cc(pr)
        pr(1.0, "tamam")

    def load_planar_groups(self):
        """Piece groups of the PLANAR stage (<case>/duzlem_parcalar.json) for the merged display; None (with the
        reason in planar_note) when the file is missing or does not belong to this mesh: the faces are drawn as
        they are."""
        self.planar_groups, self.planar_note = None, ""
        try:
            self.planar_groups, self.planar_note = planar_view.PieceGroups.load(self.polymesh_dir, self)
        except Exception as e:  # noqa: BLE001 - display aid only: never fail the mesh load because of it
            self.planar_groups, self.planar_note = None, f"okunamadı ({e})"
        return self.planar_groups

    def display_polys(self, idx, merge=True):
        """Polygons to draw for the faces idx: (pos, offsets, conn, normals, n_merged). With merge and piece groups,
        the pieces of a cut face are one polygon (standing for its first piece, face idx[pos[k]]) with one Newell
        normal per polygon (flat shading); otherwise the faces as they are (pos = 0..n-1, normals None)."""
        g = self.planar_groups if merge else None
        if g is None or not len(g):
            offsets, conn = self.poly_arrays(idx)
            return np.arange(len(idx)), offsets, conn, None, 0
        pos, offsets, conn, nm = planar_view.merged_polys(self, idx, g)
        return pos, offsets, conn, planar_view.newell_normals(self.pts, offsets, conn, centre=0.5 * (self.lo + self.hi)), nm

    @property
    def cc_ready(self):
        return self._cc is not None

    @property
    def cc(self):
        if self._cc is None:
            self.ensure_cc()
        return self._cc

    def ensure_cc(self, progress=None, step=1 << 20):
        """Cell centres (average of the face centres, face centre = vertex average), accumulated over face chunks."""
        if self._cc is not None:
            return
        nc = self.n_cells
        acc = np.zeros((nc, 3))
        cnt = np.bincount(self.owner, minlength=nc) + np.bincount(self.neigh, minlength=nc)
        for f0 in range(0, self.n_faces, step):
            f1 = min(f0 + step, self.n_faces)
            c0 = int(self.cstart[f0])
            c1 = int(self.cstart[f1 - 1] + self.sizes[f1 - 1])
            rel = self.cstart[f0:f1] - c0
            v = self.conn[c0:c1]
            own = self.owner[f0:f1]
            fi = min(f1, self.n_int)
            for a in range(3):
                fc = np.add.reduceat(self.pts[v, a], rel) / self.sizes[f0:f1]
                acc[:, a] += np.bincount(own, fc, nc)
                if fi > f0:
                    acc[:, a] += np.bincount(self.neigh[f0:fi], fc[:fi - f0], nc)
            if progress:
                progress(f1 / self.n_faces, "hücre merkezleri hesaplanıyor")
        self._cc = acc / cnt[:, None]

    def select(self, hidden_patches=(), clip=None):
        """Faces to draw. clip = (axis, fraction, flip) keeps the cells on one side (crinkle cut)."""
        bnd = np.arange(self.n_int, self.n_faces)
        if clip is None:
            idx = bnd
        else:
            axis, frac, flip = clip
            pos = self.lo[axis] + frac * (self.hi[axis] - self.lo[axis])
            keep = self.cc[:, axis] <= pos
            if flip:
                keep = ~keep
            cut = np.nonzero(keep[self.owner[:self.n_int]] != keep[self.neigh])[0]
            idx = np.concatenate([cut, bnd[keep[self.owner[bnd]]]])
        zone = self.face_patch[idx]
        if len(hidden_patches):
            ok = ~np.isin(zone, list(hidden_patches))
            idx, zone = idx[ok], zone[ok]
        return idx, zone

    def poly_arrays(self, idx):
        """(offsets (n+1), connectivity) of the faces idx, vertex labels into self.pts."""
        sz = self.sizes[idx].astype(np.int64)
        offsets = np.zeros(len(idx) + 1, dtype=np.int64)
        np.cumsum(sz, out=offsets[1:])
        gather = np.repeat(self.cstart[idx] - offsets[:-1], sz) + np.arange(int(offsets[-1]))
        return offsets, self.conn[gather]

    def legacy_cells(self, idx):
        """VTK legacy cell array (size, labels...) of the faces idx."""
        offsets, conn = self.poly_arrays(idx)
        out = np.empty(len(conn) + len(idx), dtype=np.int64)
        pos = offsets[:-1] + np.arange(len(idx))
        out[pos] = np.diff(offsets)
        mask = np.ones(len(out), dtype=bool)
        mask[pos] = False
        out[mask] = conn
        return out


# ----------------------------------------------------------------------------- periodic pair detection (numpy only)
PER_TOL = 1e-3  # accepted residual: largest distance between the transformed side and the other side / bbox diagonal
PER_AREA_TOL = 1e-3  # relative difference of the total areas of the two sides
PER_COM_TOL = 1e-3  # CAD face centre of the image vs. the partner face / bbox diagonal (the backend's 'tolCom')
PER_SAG_FACTOR = 1.5  # safety factor on the estimated chord error (sagitta) of the display tessellation
PER_SAG_ANGLE = 0.35  # rad; a larger bend between neighbouring facets / boundary segments is a real CAD corner
PER_SAG_FLAT = 0.01  # rad; a boundary vertex counts as a point of a curve only if a neighbour on the boundary bends too
PER_SOFT_TOL = 2e-2  # display residual still accepted (with a note) when the exact CAD face test passes


def tess_sagitta(V, T, F):
    """Estimated chord error of a display tessellation (largest distance between the facets and the true CAD
    surface): OpenCASCADE's angular / relative deflection leaves curved faces and curved boundary curves as chords.
    Smooth bends only (below PER_SAG_ANGLE; on a boundary also a neighbouring boundary vertex must bend by more than
    PER_SAG_FLAT, so the corner between two straight CAD edges is not taken for a coarse arc): inside a face, between two facets with normals ψ apart and widths h1, h2
    across their common edge, sag ≈ (h1 + h2) / 2 · ψ / 8; on a boundary curve, at a vertex where the polyline turns by
    φ between segments of length L1, L2, sag ≈ max(L1, L2) · φ / 8 (arc of radius r: chord L = r φ, sag = r φ² / 8)."""
    if len(T) == 0:
        return 0.0
    a, b, c = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
    nrm = np.cross(b - a, c - a)
    dbl = np.linalg.norm(nrm, axis=1)  # 2 x area
    nrm = nrm / np.maximum(dbl, 1e-300)[:, None]
    nv = len(V) + 1
    E = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    tri = np.tile(np.arange(len(T)), 3)
    lo, hi = E.min(1), E.max(1)
    key = (F[tri].astype(np.int64) * nv + lo) * nv + hi  # edges per CAD face
    order = np.argsort(key, kind="stable")
    ks, ts, los, his = key[order], tri[order], lo[order], hi[order]
    L = np.linalg.norm(V[his] - V[los], axis=1)
    sag = 0.0
    # interior edges (two facets of the same face)
    same = np.flatnonzero(ks[1:] == ks[:-1])
    if len(same):
        t1, t2 = ts[same], ts[same + 1]
        psi = np.arccos(np.clip(np.abs((nrm[t1] * nrm[t2]).sum(1)), 0.0, 1.0))
        Le = np.maximum(L[same], 1e-300)
        h = 0.5 * (dbl[t1] + dbl[t2]) / Le
        m = psi < PER_SAG_ANGLE
        if m.any():
            sag = max(sag, float((h[m] * psi[m] / 8.0).max()))
    # boundary edges (one facet of the face): turning of the boundary polyline at its vertices
    cnt = np.ones(len(ks), dtype=bool)
    cnt[same] = False
    cnt[same + 1] = False
    bi = np.flatnonzero(cnt)
    if len(bi):
        fb = ks[bi] // (nv * nv)
        vk = np.concatenate([fb * nv + los[bi], fb * nv + his[bi]])  # (face, vertex) of each segment end
        other = np.concatenate([his[bi], los[bi]])
        o = np.argsort(vk, kind="stable")
        vk, other = vk[o], other[o]
        _, first, n = np.unique(vk, return_index=True, return_counts=True)
        g = first[n == 2]  # vertices with exactly two boundary segments in their face
        if len(g):
            v = V[vk[g] % nv]
            d1, d2 = V[other[g]] - v, V[other[g + 1]] - v
            l1, l2 = np.linalg.norm(d1, axis=1), np.linalg.norm(d2, axis=1)
            cosang = (d1 * d2).sum(1) / np.maximum(l1 * l2, 1e-300)
            phi = np.pi - np.arccos(np.clip(cosang, -1.0, 1.0))
            # neighbours along the boundary: does the polyline bend there too (a curve) or not (a corner)?
            keys = vk[g]  # sorted (vk is sorted, g ascending)
            bent = np.zeros(len(g), dtype=bool)
            for oth in (other[g], other[g + 1]):
                kk = (keys // nv) * nv + oth
                j = np.clip(np.searchsorted(keys, kk), 0, len(keys) - 1)
                hit = keys[j] == kk
                bent |= hit & (phi[j] > PER_SAG_FLAT) & (phi[j] < PER_SAG_ANGLE)
            m = (phi < PER_SAG_ANGLE) & bent
            if m.any():
                sag = max(sag, float((np.maximum(l1, l2)[m] * phi[m] / 8.0).max()))
    return sag


def cad_pair_check(R, t, ca, cb, diag):
    """The backend's pairing test on the exact CAD data: the image of the centre of every face of side 1 must lie
    within PER_COM_TOL x diagonal of the centre of one face of side 2 with the same area (0.1 %), each side-2 face
    used once. ca, cb: lists of (tag, centre (3,), area). Returns (ok, worst centre distance, [problem texts])."""
    msgs = []
    if len(ca) != len(cb):
        msgs.append(f"CAD yüz sayıları farklı ({len(ca)} / {len(cb)})")
    tol = PER_COM_TOL * diag
    CB = np.array([c for _, c, _ in cb], dtype=float).reshape(-1, 3)
    AB = np.array([ar for _, _, ar in cb], dtype=float)
    worst, used, bad = 0.0, {}, []
    for tag, c, ar in ca:
        if not len(CB):
            break
        d = np.linalg.norm(CB - (R @ np.asarray(c, dtype=float) + t), axis=1)
        worst = max(worst, float(d.min()))
        okb = (d <= tol) & (np.abs(AB - ar) <= PER_AREA_TOL * np.maximum(AB, ar))
        if not okb.any():
            bad.append((tag, float(d.min())))
            continue
        j = int(np.flatnonzero(okb)[np.argmin(d[okb])])
        used.setdefault(j, []).append(tag)
    if bad:
        bad.sort(key=lambda x: -x[1])
        msgs.append("eşi bulunmayan yüz(ler): " + ", ".join(f"{tg} (merkez {dd:.3g} uzakta)" for tg, dd in bad[:5]) +
                    (" ..." if len(bad) > 5 else ""))
    for j, tags in used.items():
        if len(tags) > 1:
            msgs.append(f"yüz {', '.join(map(str, tags))} aynı yüze ({cb[j][0]}) düşüyor")
    return not msgs, worst, msgs


def rodrigues(u, ang):
    """Rotation matrix about the unit vector u by ang (rad), right-handed (same convention as the backend)."""
    u = np.asarray(u, dtype=float)
    u = u / np.linalg.norm(u)
    c, s = np.cos(ang), np.sin(ang)
    C = 1.0 - c
    return np.array([[c + u[0] * u[0] * C, u[0] * u[1] * C - u[2] * s, u[0] * u[2] * C + u[1] * s],
                     [u[1] * u[0] * C + u[2] * s, c + u[1] * u[1] * C, u[1] * u[2] * C - u[0] * s],
                     [u[2] * u[0] * C - u[1] * s, u[2] * u[1] * C + u[0] * s, c + u[2] * u[2] * C]])


def spec_to_rt(spec):
    """Periodic pair spec -> (R, t) with x_B = R x_A + t."""
    if spec["kind"] == "rotational":
        ax = np.asarray(spec["axis"], dtype=float)
        if np.linalg.norm(ax) < 1e-12:
            ax = np.array([0.0, 0.0, 1.0])
        R = rodrigues(ax, np.radians(float(spec["angle"])))
        o = np.asarray(spec["origin"], dtype=float)
        return R, o - R @ o
    return np.eye(3), np.asarray(spec["shift"], dtype=float)


def rigid_to_axis(R, t):
    """Rigid motion x -> R x + t as rotation about an axis: (unit axis, angle rad in [0, pi], pivot closest to the
    origin, translation along the axis). Pure translations give (None, 0, None, t)."""
    c = float(np.clip((np.trace(R) - 1.0) / 2.0, -1.0, 1.0))
    v = np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]]) / 2.0
    s = float(np.linalg.norm(v))
    theta = float(np.arctan2(s, c))
    if theta < 1e-7:
        return None, 0.0, None, np.asarray(t, dtype=float)
    if s > 1e-9:
        u = v / s
    else:  # half turn
        M = (R + np.eye(3)) / 2.0
        k = int(np.argmax(np.diag(M)))
        u = M[:, k] / np.linalg.norm(M[:, k])
    along = float(t @ u)
    p = np.linalg.lstsq(np.eye(3) - R, t - along * u, rcond=None)[0]
    p = p - (p @ u) * u
    return u, theta, p, along


def _closest_on_tris(p, a, b, c):
    """Closest points of p (n, 3) on the triangles (a, b, c) (n, 3 each)."""
    ab, ac, ap = b - a, c - a, p - a
    n = np.cross(ab, ac)
    nn = (n * n).sum(1)
    ok = nn > 1e-300
    nns = np.where(ok, nn, 1.0)
    s = (np.cross(ap, ac) * n).sum(1) / nns
    t = (np.cross(ab, ap) * n).sum(1) / nns
    inside = ok & (s >= 0) & (t >= 0) & (s + t <= 1)
    q_in = a + s[:, None] * ab + t[:, None] * ac
    bq = bd = None
    for x, y in ((a, b), (b, c), (c, a)):
        e = y - x
        den = (e * e).sum(1)
        u = np.clip(((p - x) * e).sum(1) / np.where(den > 0, den, 1.0), 0.0, 1.0)
        q = x + e * u[:, None]
        d = ((p - q) ** 2).sum(1)
        if bq is None:
            bq, bd = q, d
        else:
            m = d < bd
            bq = np.where(m[:, None], q, bq)
            bd = np.minimum(d, bd)
    return np.where(inside[:, None], q_in, bq)


class SideGeom:
    """One side of a periodic pair: tessellation of its CAD faces with centroid, second moments, planar faces and
    the point / triangle structures used to measure distances."""

    def __init__(self, pts, tris, ftag, faces, diag, max_q=1200, max_anchor=2500):
        faces = [int(f) for f in faces]
        sel = np.isin(ftag, faces)
        T = tris[sel]
        F = ftag[sel]
        used, inv = np.unique(T, return_inverse=True)
        V = np.asarray(pts, dtype=float)[used]
        T = inv.reshape(-1, 3)
        self.empty = len(T) == 0
        self.diag = diag
        self.V, self.T, self.F = V, T, F
        self.sag = 0.0  # estimated chord error of the display tessellation (tess_sagitta)
        self.cad = None  # exact CAD data of the faces: [(tag, centre, area)] (set by the GUI; None in plain use)
        if self.empty:
            return
        self.sag = tess_sagitta(V, T, F)
        a, b, c = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
        self.ta, self.tb, self.tc = a, b, c
        ar = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
        cen = (a + b + c) / 3.0
        self.cen, self.tri_area = cen, ar
        self.area = float(ar.sum())
        w = ar / max(self.area, 1e-300)
        self.c = (w[:, None] * cen).sum(0)
        C = np.zeros((3, 3))
        for m in ((a + b) / 2, (b + c) / 2, (c + a) / 2):
            d = m - self.c
            C += (d * (w / 3.0)[:, None]).T @ d
        self.cov = C
        self.cen2 = (cen * cen).sum(1)
        # triangle normals (winding) of the faces whose winding is consistent (no directed edge used twice)
        nrm = np.cross(b - a, c - a)
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1), 1e-300)[:, None]
        self.tn = nrm
        self.tn_ok = np.zeros(len(T), dtype=bool)
        nv = len(V) + 1
        for f in faces:
            m = np.flatnonzero(F == f)
            if len(m) == 0:
                continue
            Tm = T[m]
            de = np.concatenate([Tm[:, 0] * nv + Tm[:, 1], Tm[:, 1] * nv + Tm[:, 2], Tm[:, 2] * nv + Tm[:, 0]])
            self.tn_ok[m] = len(np.unique(de)) == len(de)
        # planar faces: (unit normal, offset n.x = d, area, face tag)
        self.planes = []
        for f in faces:
            m = F == f
            if not m.any():
                continue
            fv = np.unique(T[m])
            P = V[fv]
            fa = ar[m]
            fc = (fa[:, None] * cen[m]).sum(0) / fa.sum()
            lam, vec = np.linalg.eigh(np.cov((P - fc).T)) if len(P) > 3 else (np.zeros(3), np.eye(3))
            n = vec[:, 0]
            if len(P) > 3 and np.abs((P - fc) @ n).max() <= 1e-4 * diag:
                self.planes.append((n / np.linalg.norm(n), float(n @ fc), float(fa.sum()), int(f)))
        rng = np.random.default_rng(0)

        def sub(P, k):
            return P if len(P) <= k else P[np.sort(rng.choice(len(P), k, replace=False))]

        self.q = sub(V, max_q)
        self.q0 = sub(V, 100)
        self.anchor = sub(np.vstack([V, cen]), max_anchor)

    # distance of points to the triangulated surface
    def dist(self, Q, thr=None, want_cp=False, k=10, want_idx=False):
        Q = np.asarray(Q, dtype=float)
        nT = len(self.ta)
        k = min(k, nT)
        d_out = np.empty(len(Q))
        cp_out = np.empty((len(Q), 3)) if want_cp else None
        id_out = np.zeros(len(Q), dtype=np.int64)
        for i in range(0, len(Q), 256):
            q = Q[i:i + 256]
            D = (q * q).sum(1)[:, None] - 2.0 * (q @ self.cen.T) + self.cen2[None, :]
            idx = np.argpartition(D, k - 1, axis=1)[:, :k] if k < nT else np.tile(np.arange(nT), (len(q), 1))
            ii = idx.ravel()
            qq = np.repeat(q, k, axis=0)
            cp = _closest_on_tris(qq, self.ta[ii], self.tb[ii], self.tc[ii])
            d = np.linalg.norm(qq - cp, axis=1).reshape(-1, k)
            j = np.argmin(d, axis=1)
            r = np.arange(len(q))
            d_out[i:i + 256] = d[r, j]
            id_out[i:i + 256] = idx[r, j]
            if want_cp:
                cp_out[i:i + 256] = cp.reshape(-1, k, 3)[r, j]
        if thr is not None and nT > k:  # guard against a missed nearest triangle: exact search for the worst points
            bad = np.flatnonzero(d_out > thr)
            bad = bad[np.argsort(-d_out[bad])[:40]]
            for i in bad:
                qq = np.repeat(Q[i:i + 1], nT, axis=0)
                cp = _closest_on_tris(qq, self.ta, self.tb, self.tc)
                d = np.linalg.norm(qq - cp, axis=1)
                j = int(np.argmin(d))
                if d[j] < d_out[i]:
                    d_out[i] = d[j]
                    id_out[i] = j
                    if want_cp:
                        cp_out[i] = cp[j]
        if want_idx:
            return d_out, id_out
        return (d_out, cp_out) if want_cp else d_out


def _coarse(R, t, A, B):
    X = A.q0 @ R.T + t
    D = (X * X).sum(1)[:, None] - 2.0 * (X @ B.anchor.T) + (B.anchor * B.anchor).sum(1)[None, :]
    return float(np.sqrt(max(D.min(1).mean(), 0.0)))


def residual(R, t, A, B, thr=None):
    """(max, rms) distance between A mapped by (R, t) and B, measured both ways (A->B and B->A)."""
    d1 = B.dist(A.q @ R.T + t, thr)
    Ri = R.T
    d2 = A.dist((B.q - t) @ R, thr)  # = Ri (x - t)
    return float(max(d1.max(), d2.max())), float(np.sqrt((np.mean(d1 ** 2) + np.mean(d2 ** 2)) / 2.0))


def orientation_score(R, t, A, B, nmax=600):
    """Fraction of the triangles of A (consistently wound faces only) whose normal, rotated by R, points opposite to
    the normal of the nearest triangle of B (the matching B triangle must be consistently wound as well): in a
    periodic pair the fluid lies on opposite sides, so outward normals map to opposite directions. None when no
    winding is usable."""
    idx = np.flatnonzero(A.tn_ok)
    if len(idx) == 0 or not B.tn_ok.any():
        return None
    if len(idx) > nmax:
        idx = idx[np.linspace(0, len(idx) - 1, nmax).astype(int)]
    _, j = B.dist(A.cen[idx] @ R.T + t, want_idx=True)
    use = B.tn_ok[j]
    if not use.any():
        return None
    dots = ((A.tn[idx] @ R.T) * B.tn[j]).sum(1)[use]
    return float(np.mean(dots < 0))


def _kabsch(P, Q):
    pm, qm = P.mean(0), Q.mean(0)
    U, _, Vt = np.linalg.svd((P - pm).T @ (Q - qm))
    d = np.sign(np.linalg.det(Vt.T @ U.T)) or 1.0
    R = Vt.T @ np.diag([1.0, 1.0, d]) @ U.T
    return R, qm - R @ pm


def _icp(R, t, A, B, iters=12):
    for _ in range(iters):
        X = A.q @ R.T + t
        d, cp = B.dist(X, want_cp=True)
        keep = d <= np.percentile(d, 90)
        Rn, tn = _kabsch(X[keep], cp[keep])
        R, t = Rn @ R, Rn @ t + tn
    return R, t


def _nice_angle(theta_deg):
    """(angle snapped to 360/N, N) when within 1e-3 deg of 360/N for an integer N in 2..360, else (angle, 0)."""
    a = abs(theta_deg)
    if a < 1e-9:
        return theta_deg, 0
    n = int(round(360.0 / a))
    if 2 <= n <= 360 and abs(a - 360.0 / n) < 1e-3:
        return float(np.sign(theta_deg) * 360.0 / n), n
    return theta_deg, 0


def _canonical(u, theta_deg, p, diag):
    """Axis snapped to a coordinate axis (1e-6), sign chosen so that its largest component is positive, pivot closest
    to the origin with tiny components set to zero."""
    u = np.asarray(u, dtype=float)
    u = u / np.linalg.norm(u)
    for i in range(3):
        e = np.zeros(3)
        e[i] = 1.0
        if np.abs(u - e).max() < 1e-6:
            u = e
        elif np.abs(u + e).max() < 1e-6:
            u = -e
    u = np.where(np.abs(u) < 1e-9, 0.0, u)
    if u[int(np.argmax(np.abs(u)))] < 0:
        u, theta_deg = -u, -theta_deg
    u = u + 0.0  # no negative zeros in the fields
    p = np.asarray(p, dtype=float)
    p = p - (p @ u) * u
    p = np.where(np.abs(p) < 1e-5 * diag, 0.0, p)
    return u, float(theta_deg), p


def _clean_variants(u, p, th_deg, diag):
    """Cleaner versions of a rotation (axis u, pivot p, angle deg), cleanest first: axis snapped to the nearest
    coordinate axis (within 3 deg), pivot moved to the origin (within 1 % of the diagonal, along the axis
    allowed) or its tiny components zeroed, angle snapped to 360/N (within 0.5 deg)."""
    u = np.asarray(u, dtype=float)
    p = np.asarray(p, dtype=float)
    us = [u]
    i = int(np.argmax(np.abs(u)))
    if abs(u[i]) >= np.cos(np.radians(3.0)):
        e = np.zeros(3)
        e[i] = 1.0
        us.insert(0, e)  # same orientation: the largest component is positive (_canonical)
    a = abs(th_deg)
    angs = [th_deg]
    if a > 1e-9:
        nn = int(round(360.0 / a))
        if 2 <= nn <= 360 and abs(a - 360.0 / nn) < 0.5:
            angs.insert(0, float(np.sign(th_deg) * 360.0 / nn))
    out = []
    for uc in us:
        pp = p - (p @ uc) * uc
        ps = [pp]
        if np.linalg.norm(pp) < 1e-2 * diag:
            ps.insert(0, np.zeros(3))
        for pc in ps:
            for ac in angs:
                if uc is u and pc is pp and ac == th_deg:
                    continue
                out.append((uc, pc, ac))
    return out


def detect_periodic(A, B, tol=PER_TOL, hint_angles=None):
    """Find the rigid motion (rotation about an axis, or translation) that maps side A onto side B.

    Returns a dict: kind, origin, axis, angle (deg), n (sector count or 0), shift, res_max, res_rms, rel (res_max /
    diagonal), ok, tried (number of candidates) and note."""
    diag = A.diag
    # the sides are compared through their display tessellations: allow for their chord error (curved faces and
    # curved boundary curves are polygons; two independently tessellated sides then differ by up to the sagitta)
    tol_abs = tol * diag + PER_SAG_FACTOR * max(getattr(A, "sag", 0.0), getattr(B, "sag", 0.0))
    res = {"kind": "rotational", "origin": [0.0, 0.0, 0.0], "axis": [0.0, 0.0, 1.0], "angle": 0.0, "n": 0,
           "shift": [0.0, 0.0, 0.0], "res_max": float("inf"), "res_rms": float("inf"), "rel": float("inf"),
           "ok": False, "tried": 0, "note": "", "tol_abs": tol_abs, "cad_ok": None, "warn": ""}
    if A.empty or B.empty:
        res["note"] = "bir tarafın yüzü yok"
        return res
    cA, cB = A.c, B.c
    cands = {}  # key -> (R, t)

    def add(R, t):
        key = tuple(np.round(np.concatenate([R.ravel(), t / max(diag, 1e-300)]), 6))
        cands.setdefault(key, (R, t))

    add(np.eye(3), cB - cA)  # translation
    # --- plane pairs: axis = intersection line, angle = angle between the planes (two senses)
    axes = [np.eye(3)[i] for i in range(3)]
    for nA, dA, aA, _ in A.planes:
        for nB, dB, aB, _ in B.planes:
            if abs(aA - aB) > 0.02 * max(aA, aB):
                continue
            cr = np.cross(nA, nB)
            s = float(np.linalg.norm(cr))
            if s < 1e-6:
                continue
            u = cr / s
            c = float(nA @ nB)
            p0 = ((dA - dB * c) * nA + (dB - dA * c) * nB) / (1.0 - c * c)
            wA, wB = np.cross(u, nA), np.cross(u, nB)
            a0 = float(np.arctan2(u @ np.cross(wA, wB), wA @ wB))
            for al in (a0, a0 + np.pi):
                R = rodrigues(u, al)
                add(R, p0 - R @ p0)
            axes.append(u)
    # --- principal-axes alignment (rotation that maps the moment frame of A onto that of B)
    lA, VA = np.linalg.eigh(A.cov)
    lB, VB = np.linalg.eigh(B.cov)
    gap = lambda l: min(l[1] - l[0], l[2] - l[1]) > 0.02 * max(l[2], 1e-300)  # noqa: E731
    if gap(lA) and gap(lB):
        for sg in ((1, 1, 1), (1, -1, -1), (-1, 1, -1), (-1, -1, 1)):
            R = VB @ np.diag(sg) @ VA.T
            if np.linalg.det(R) < 0:
                continue
            add(R, cB - R @ cA)
            u, th, _, _ = rigid_to_axis(R, cB - R @ cA)
            if u is not None:
                axes.append(u)
    # --- candidate axes with the centroid-matching pivot and candidate angles
    bc = np.array(getattr(A, "bbox_centre", (cA + cB) / 2.0))
    nice = [360.0 / n for n in range(2, 25)]
    for u in axes:
        ests = []
        for p0 in (np.zeros(3), bc):
            dA = cA - p0
            dB = cB - p0
            dA = dA - (dA @ u) * u
            dB = dB - (dB @ u) * u
            if np.linalg.norm(dA) > 1e-3 * diag and np.linalg.norm(dB) > 1e-3 * diag:
                ests.append(float(np.degrees(np.arctan2(u @ np.cross(dA, dB), dA @ dB))))
        angs = set()
        for e in ests:
            angs.add(round(e, 9))
            if abs(e) > 1.0:
                for n in range(max(2, int(360 / abs(e)) - 2), min(360, int(360 / abs(e)) + 3) + 1):
                    if abs(360.0 / n - abs(e)) < 3.0:
                        angs.add(round(np.sign(e) * 360.0 / n, 9))
        for a in nice:
            angs.add(round(a, 9))
            angs.add(round(-a, 9))
        for a in hint_angles or ():
            angs.add(round(a, 9))
        for a in angs:
            R = rodrigues(u, np.radians(a))
            t = cB - R @ cA
            if abs(t @ u) > 0.02 * diag:
                continue
            add(R, t - (t @ u) * u)
    res["tried"] = len(cands)
    # --- stage 1: coarse ranking, stage 2: exact residual of the best few
    scored = sorted(((_coarse(R, t, A, B), key) for key, (R, t) in cands.items()), key=lambda x: x[0])
    def cad_bad(R, t):  # 0: the exact CAD faces pair up (the backend's test) or no CAD data, 1: they do not
        c = pair_cad_test(R, t, A, B)
        return 0 if c is None or c[0] else 1

    def cad_worst(R, t):  # largest CAD face-centre distance of the pairing (0 without CAD data)
        c = pair_cad_test(R, t, A, B)
        return 0.0 if c is None else c[1]

    ev = []
    for _, key in scored[:10]:
        R, t = cands[key]
        mx, rms = residual(R, t, A, B, tol_abs)
        o = orientation_score(R, t, A, B) if mx <= tol_abs else None
        _u, th_, _p, _al = rigid_to_axis(R, t)
        # class: valid, CAD pairing (the backend's test), right sense (fluid on opposite sides)
        cls = (0 if mx <= tol_abs else 1, cad_bad(R, t), 1 if (o is not None and o < 0.5) else 0)
        ev.append((cls, mx, float(np.degrees(th_)), rms, R, t))
    top_cls = min(e[0] for e in ev)
    pool = [e for e in ev if e[0] == top_cls]
    m0 = min(e[1] for e in pool)
    # within the best class the smallest residual wins; the smallest rotation only breaks ties between candidates
    # that fit equally well (a large allowance must not let a 33 deg candidate beat the exact 45 deg one)
    near = [e for e in pool if e[1] <= m0 + 0.5 * tol * diag]
    _c, mx, _a, rms, R, t = min(near, key=lambda e: (int(round(e[2])), e[1]))
    if mx > 0.2 * tol_abs:  # polish with ICP, keep what improves (and does not break the CAD pairing)
        try:
            R2, t2 = _icp(R, t, A, B)
            u2, th2, p2, _al = rigid_to_axis(R2, t2)
            if u2 is not None:
                R2 = rodrigues(u2, th2)
                t2 = p2 - R2 @ p2
            else:
                R2 = np.eye(3)
            mx2, rms2 = residual(R2, t2, A, B, tol_abs)
            if mx2 < mx and cad_bad(R2, t2) <= cad_bad(R, t) and cad_worst(R2, t2) <= cad_worst(R, t) + 1e-9 * diag:
                mx, rms, R, t = mx2, rms2, R2, t2
        except np.linalg.LinAlgError:
            pass
    u, th, p, along = rigid_to_axis(R, t)
    if u is None:
        shift = np.where(np.abs(t) < 1e-5 * diag, 0.0, t)
        mx2, rms2 = residual(np.eye(3), shift, A, B, tol_abs)
        if mx2 <= mx + 1e-5 * diag:
            mx, rms = mx2, rms2
        res.update(kind="translational", shift=[float(x) for x in shift], res_max=mx, res_rms=rms)
    else:
        th_deg = float(np.degrees(th))
        u, th_deg, p = _canonical(u, th_deg, p, diag)
        n = _nice_angle(th_deg)[1]
        # clean variants first (coordinate axis, pivot at the origin, 360/N angle): the backend maps exact CAD
        # centres, so a slightly tilted axis that fits the display tessellation a bit better is the wrong answer
        for uc, pc, ac in _clean_variants(u, p, th_deg, diag):
            Rn = rodrigues(uc, np.radians(ac))
            tn = pc - Rn @ pc
            mx2, rms2 = residual(Rn, tn, A, B, tol_abs)
            if ((mx2 <= mx * 1.25 + 1e-5 * diag or mx2 <= tol_abs) and cad_bad(Rn, tn) <= cad_bad(R, t)
                    and cad_worst(Rn, tn) <= max(cad_worst(R, t), PER_COM_TOL * 0.1 * diag)):
                mx, rms, u, p, th_deg = mx2, rms2, uc, pc, ac
                n = _nice_angle(ac)[1]
                break
        res.update(kind="rotational", origin=[float(x) for x in p], axis=[float(x) for x in u], angle=float(th_deg),
                   n=int(n), res_max=mx, res_rms=rms)
    res["rel"] = mx / diag
    tess_ok = mx <= tol_abs
    Rf, tf = spec_to_rt(res)
    cad = pair_cad_test(Rf, tf, A, B)
    if cad is not None:
        res["cad_ok"], res["cad_worst"] = cad[0], cad[1]
    if tess_ok and (cad is None or cad[0]):
        res["ok"] = True
    elif cad is not None and cad[0] and mx <= PER_SOFT_TOL * diag:
        # the exact CAD faces pair up (the backend's own test); only the display tessellations differ more
        res["ok"] = True
        res["warn"] = (f"görüntü üçgenlemesi arasındaki en büyük fark {mx:.3g} (izin {tol_abs:.3g}) ama CAD yüz "
                       f"merkezleri ve alanları birebir eşleşiyor (en büyük merkez farkı {cad[1]:.3g})")
    else:
        why = []
        if not tess_ok:
            why.append(f"1. tarafı 2. tarafa model boyutunun {tol:g} katı içinde taşıyan bir rijit dönüşüm yok; "
                       f"en iyi artık {mx:.4g} (sınır kutusu köşegeninin {res['rel']:.2g} katı, üçgenleme payı dahil "
                       f"izin {tol_abs:.3g})" + worst_place(Rf, tf, A, B, tol_abs))
        if cad is not None and not cad[0]:
            why.append("CAD yüzleri bu dönüşümle eşleşmiyor: " + "; ".join(cad[2]))
        res["note"] = ". ".join(why)
    return res


def pair_cad_test(R, t, A, B):
    """cad_pair_check for side A -> side B under (R, t) or its inverse (the backend accepts both senses);
    None when the sides carry no CAD data."""
    if getattr(A, "cad", None) is None or getattr(B, "cad", None) is None:
        return None
    r1 = cad_pair_check(R, t, A.cad, B.cad, A.diag)
    if r1[0]:
        return r1
    r2 = cad_pair_check(R.T, -R.T @ t, A.cad, B.cad, A.diag)
    return r2 if r2[0] else r1


def worst_place(R, t, A, B, tol=None, nmax=4):
    """'; en büyük fark ...': where the two sides differ most under (R, t), as CAD faces of each side with their
    largest distance (faces above tol only, when given) and the farthest point, so the user can find the culprit."""
    try:
        parts, far = [], (-1.0, None, 0)
        for side, S, O, Q in ((1, A, B, A.q @ R.T + t), (2, B, A, (B.q - t) @ R)):
            d = O.dist(Q)
            P = A.q if side == 1 else B.q
            _, tri = S.dist(P, want_idx=True)
            tags = S.F[tri]
            worst = {}
            for tg, dd in zip(tags.tolist(), d.tolist()):
                if dd > worst.get(tg, -1.0):
                    worst[tg] = dd
            k = int(np.argmax(d))
            if d[k] > far[0]:
                far = (float(d[k]), P[k], side)
            lst = sorted(((dd, tg) for tg, dd in worst.items() if tol is None or dd > tol), reverse=True)
            if lst:
                parts.append(f"{side}. tarafta yüz " + ", ".join(f"{tg} ({dd:.3g})" for dd, tg in lst[:nmax]) +
                             (" ..." if len(lst) > nmax else ""))
        p = far[1]
        return (f"; en büyük fark {far[2]}. taraftaki ({p[0]:.4g}, {p[1]:.4g}, {p[2]:.4g}) noktasında" +
                (f"; diğer tarafa uzak yüzler: {'; '.join(parts)}" if parts else ""))
    except Exception:  # noqa: BLE001 - diagnostics only
        return ""


# ----------------------------------------------------------------------------- 3D view
ZOOM_STEP = 1.15  # zoom factor per wheel notch (120 units of angleDelta)
FAST_RENDER_MS = 40.0  # a full-quality frame slower than this -> coarse model while the camera moves
FAST_MIN_CELLS = 20000  # small models are always drawn in full quality
LOD_DIVISIONS = 64  # quadric-clustering bins along the longest bounding-box edge of the coarse model
DECIMATE_DIVISIONS = 200  # bins of the permanent decimated display of a very large mesh (ViewerPrefs.max_draw_faces)
LOD_MAX_BINS = 3_000_000  # clustering bins in total (memory of vtkQuadricClustering grows with them)
BOX_MIN_PX = 5  # smaller rubber-band drags do nothing
CLICK_PX = 3  # a left press/release closer than this is a click (face picking), not a rotation
MOUSE_HELP = ("Sol sürükle: döndür   Sol tık: yüz seç (Ctrl: ekle/çıkar)   Orta sürükle veya Shift+Sol: kaydır   "
              "Sağ sürükle: yakınlaştır   Tekerlek: imleçte yakınlaştır   Ctrl+Sağ sürükle veya Z sonra Sol sürükle: "
              "kutu yakınlaştırma (sağa sürükle = yaklaş, sola = uzaklaş)   F: tümünü sığdır   Esc: kutu yakınlaştırmayı iptal")
CAM_HISTORY = 50  # camera views kept for Previous / Next view


def _qpos(ev):
    """Widget position of a Qt mouse / wheel event as (x, y) floats, for every Qt 5 version."""
    for name in ("position", "localPos", "posF", "pos"):
        f = getattr(ev, name, None)
        if f is not None:
            p = f()
            return float(p.x()), float(p.y())
    return 0.0, 0.0


class _VTKWidget(QVTKRenderWindowInteractor):
    """QVTK widget whose mouse, wheel and key input is filtered by the Viewer first."""

    def __init__(self, viewer, parent=None):
        self._viewer = None
        super().__init__(parent)
        self._viewer = viewer

    def mousePressEvent(self, ev):
        if not self._viewer._mouse_press(ev):
            super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        if not self._viewer._mouse_move(ev):
            super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev):
        if not self._viewer._mouse_release(ev):
            super().mouseReleaseEvent(ev)

    def wheelEvent(self, ev):
        self._viewer._wheel(ev)

    def keyPressEvent(self, ev):
        if not self._viewer._key(ev):
            super().keyPressEvent(ev)

    def keyReleaseEvent(self, ev):
        pass  # the VTK default key bindings (w, s, e, q, 3, p, ...) are not used


class Viewer(QtWidgets.QFrame):
    """3D view. Performance notes:
    - geometry (points compacted to the displayed faces, cells) is uploaded only when the displayed set changes;
      colour / selection changes update the colour array in place (set_colors);
    - renders are coalesced (render() schedules one render for the next event-loop pass);
    - while the camera moves, a large model whose full frame is slow is replaced by a coarse quadric-clustered
      copy without edges (restored on release / shortly after the last wheel step);
    - picking and zoom use a cell locator of the displayed faces, built lazily."""
    facePicked = QtCore.pyqtSignal(int, bool)  # CAD face tag, ctrl pressed
    contextPicked = QtCore.pyqtSignal(int, int, QtCore.QPoint)  # CAD face tag (-1: none), polygon id (-1), global pos
    boxModeChanged = QtCore.pyqtSignal(bool)
    cameraHistoryChanged = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.vtkw = _VTKWidget(self, self)
        self.vtkw.setToolTip("")
        lay.addWidget(self.vtkw)
        self.rw = self.vtkw.GetRenderWindow()
        self.rw.SetMultiSamples(0)  # 8x MSAA (VTK default) doubles the cost of every frame of a dense mesh
        self.ren = vtk.vtkRenderer()
        self.ren.SetUseDepthPeeling(False)
        self.rw.AddRenderer(self.ren)
        self.iren = self.rw.GetInteractor()
        self.style = vtk.vtkInteractorStyleTrackballCamera()
        self.iren.SetInteractorStyle(self.style)
        self.mapper = vtk.vtkPolyDataMapper()
        self.mapper.SetScalarModeToUseCellData()
        self.mapper.SetColorModeToDirectScalars()
        self.lod_mapper = vtk.vtkPolyDataMapper()
        self.lod_mapper.SetScalarModeToUseCellData()
        self.lod_mapper.SetColorModeToDirectScalars()
        self.actor = vtk.vtkActor()
        self.actor.SetMapper(self.mapper)
        prop = self.actor.GetProperty()
        prop.SetEdgeColor(*rgb01(_C.edge))
        prop.SetLineWidth(1.0)
        prop.SetInterpolationToFlat()
        self.actor.VisibilityOff()
        self.ren.AddActor(self.actor)
        self.pd = None
        self.cell_face = None
        self.edges = False
        self._colors = None  # numpy (n, 3) uint8 shared with the VTK colour array
        self._carr = None
        self._lod = None  # (cell ids of the coarse model, its colour array (numpy), VTK array) or None
        self._locator = None
        self.boi_actors = []
        self.boi_visible = True
        self.ov_actors = []  # overlays (periodic preview): never pickable
        # rendering: coalesced requests, timing, fast mode while the camera moves
        self._render_pending = False
        self._render_timer = QtCore.QTimer(self, singleShot=True, interval=0)
        self._render_timer.timeout.connect(self._do_render)
        self._t_render = 0.0
        self._fresh_upload = True
        self.full_ms = 0.0  # wall time of the last full-quality frame (no upload)
        self.last_ms = 0.0
        self.fast = False
        self.decimated = False  # very large set: only the decimated copy is rendered (set_polys(decimate=True))
        self._wheel_timer = QtCore.QTimer(self, singleShot=True, interval=250)
        self._wheel_timer.timeout.connect(self._fast_end)
        self._wheel_timer.timeout.connect(self.push_camera)
        self._loc_timer = QtCore.QTimer(self, singleShot=True, interval=400)
        self._loc_timer.timeout.connect(self._get_locator)
        self.rw.AddObserver("StartEvent", self._render_start)
        self.rw.AddObserver("EndEvent", self._render_end)
        self.style.AddObserver("StartInteractionEvent", lambda *_: self._fast_begin())
        self.style.AddObserver("EndInteractionEvent", lambda *_: (self._fast_end(render=False), self.push_camera()))
        # mouse state
        self._left = None  # pending left press: (x, y, forwarded to VTK?)
        self._right = None  # pending right press: a release without moving opens the context menu
        self._box = None  # rubber band drag: (button, x0, y0)
        self.box_mode = False
        self.rubber = QtWidgets.QRubberBand(QtWidgets.QRubberBand.Rectangle)  # top level: drawn above the GL view
        axes = vtk.vtkAxesActor()
        axes.SetShaftTypeToCylinder()
        axes.SetCylinderRadius(0.04)
        axes.SetConeRadius(0.5)
        for get in (axes.GetXAxisCaptionActor2D, axes.GetYAxisCaptionActor2D, axes.GetZAxisCaptionActor2D):
            tp = get().GetCaptionTextProperty()
            tp.ShadowOff()
            tp.ItalicOff()
            tp.SetBold(True)
        self.axes = axes
        self.marker = vtk.vtkOrientationMarkerWidget()
        self.marker.SetOrientationMarker(axes)
        self.marker.SetInteractor(self.iren)
        self.marker.SetViewport(0.86, 0.0, 1.0, 0.2)  # bottom right, as in the reference workspace
        self.marker.EnabledOn()
        self.marker.InteractiveOff()
        # text in the view (foreground colour): data caption top left, out-of-date notice top centre
        self.caption = vtk.vtkTextActor()
        self.caption.GetTextProperty().SetFontSize(14)
        self.caption.GetPositionCoordinate().SetCoordinateSystemToNormalizedViewport()
        self.caption.SetPosition(0.01, 0.02)  # bottom left (axes triad: bottom right, notice: top centre)
        self.caption.GetTextProperty().SetVerticalJustificationToBottom()
        self.caption.SetPickable(False)
        self.ren.AddViewProp(self.caption)
        self.notice = vtk.vtkTextActor()
        tp = self.notice.GetTextProperty()
        tp.SetFontSize(15)
        tp.SetBold(True)
        tp.SetJustificationToCentered()
        tp.SetVerticalJustificationToTop()
        tp.SetColor(0.62, 0.30, 0.0)
        tp.SetBackgroundColor(1.0, 0.95, 0.80)
        tp.SetBackgroundOpacity(0.9)
        tp.SetFrame(True)
        tp.SetFrameColor(0.85, 0.65, 0.25)
        self.notice.GetPositionCoordinate().SetCoordinateSystemToNormalizedViewport()
        self.notice.SetPosition(0.5, 0.955)
        self.notice.SetPickable(False)
        self.notice.VisibilityOff()
        self.ren.AddViewProp(self.notice)
        self.wireframe = False
        self.opacity = 1.0
        self._bg_texture = None
        self.prefs = ViewerPrefs()
        self.apply_prefs(self.prefs, render=False)
        # camera history (Previous / Next view): states recorded when a camera change ends
        self._cam_hist = []
        self._cam_idx = -1
        self._cam_restoring = False
        self.iren.Initialize()

    # ------------------------------------------------------------------ preferences / display modes
    @staticmethod
    def background_supported(style):
        """(supported?, reason) of a background style with the installed VTK."""
        r = vtk.vtkRenderer
        if style in ("uniform", "vertical"):
            return True, ""
        if style == "horizontal" and (hasattr(r, "SetGradientMode") or hasattr(r, "SetTexturedBackground")):
            return True, ""
        if style == "diagonal" and hasattr(r, "SetTexturedBackground"):
            return True, ""
        return False, f"Bu VTK sürümü ({vtk.vtkVersion.GetVTKVersion()}) bu arka plan stilini çizemiyor."

    def _gradient_texture(self, c1, c2):
        """Diagonal gradient (c1 top left -> c2 bottom right) as a background texture (linear interpolation)."""
        n = 64
        y, x = np.mgrid[0:n, 0:n].astype(float)
        t = (x + (n - 1 - y)) / (2.0 * (n - 1))  # image rows go bottom-up in VTK (row 0 = bottom): top left = 0
        a, b = np.array(c1) * 255.0, np.array(c2) * 255.0
        img = (a[None, None, :] * (1 - t[..., None]) + b[None, None, :] * t[..., None]).astype(np.uint8)
        im = vtk.vtkImageData()
        im.SetDimensions(n, n, 1)
        arr = nps.numpy_to_vtk(img.reshape(-1, 3).copy(), deep=True)
        arr.SetNumberOfComponents(3)
        im.GetPointData().SetScalars(arr)
        tex = vtk.vtkTexture()
        tex.SetInputData(im)
        tex.InterpolateOn()
        tex.RepeatOff()
        tex.EdgeClampOn()
        return tex

    def apply_prefs(self, p, render=True):
        """Background, colours, line width, projection and axes from the user's preferences. The camera, the
        displayed data, the opacity and the clipping state are not touched."""
        self.prefs = p
        c1, c2 = rgb01(p.bg1), rgb01(p.bg2)
        ren = self.ren
        style = p.bg_style if self.background_supported(p.bg_style)[0] else "vertical"
        if hasattr(ren, "TexturedBackgroundOff"):
            ren.TexturedBackgroundOff()
        if style == "uniform":
            ren.GradientBackgroundOff()
            ren.SetBackground(*c1)
        elif style == "vertical" or (style == "horizontal" and hasattr(ren, "SetGradientMode")):
            ren.GradientBackgroundOn()
            if hasattr(ren, "SetGradientMode"):
                ren.SetGradientMode(ren.GradientModes.VTK_GRADIENT_VERTICAL if style == "vertical"
                                    else ren.GradientModes.VTK_GRADIENT_HORIZONTAL)
            if style == "vertical":  # Background = bottom, Background2 = top
                ren.SetBackground(*c2)
                ren.SetBackground2(*c1)
            else:  # Background = left, Background2 = right
                ren.SetBackground(*c1)
                ren.SetBackground2(*c2)
        else:  # diagonal (or horizontal without gradient modes): background texture
            ren.GradientBackgroundOff()
            if style == "horizontal":
                self._bg_texture = self._gradient_texture_h(c1, c2)
            else:
                self._bg_texture = self._gradient_texture(c1, c2)
            ren.SetBackgroundTexture(self._bg_texture)
            ren.TexturedBackgroundOn()
        self.applied_bg_style = style
        prop = self.actor.GetProperty()
        prop.SetEdgeColor(*rgb01(p.edge))
        prop.SetLineWidth(float(p.edge_width))
        if self.wireframe:
            prop.SetColor(*rgb01(p.edge))
        fg = rgb01(p.foreground)
        self.caption.GetTextProperty().SetColor(*fg)
        for get in (self.axes.GetXAxisCaptionActor2D, self.axes.GetYAxisCaptionActor2D, self.axes.GetZAxisCaptionActor2D):
            get().GetCaptionTextProperty().SetColor(*fg)
        self.set_projection(p.projection == "parallel", render=False)
        self.marker.SetEnabled(1 if p.axes else 0)
        if p.axes:
            self.marker.InteractiveOff()
        if render:
            self.render()

    def _gradient_texture_h(self, c1, c2):
        n = 64
        t = np.tile(np.linspace(0.0, 1.0, n), (n, 1))
        a, b = np.array(c1) * 255.0, np.array(c2) * 255.0
        img = (a[None, None, :] * (1 - t[..., None]) + b[None, None, :] * t[..., None]).astype(np.uint8)
        im = vtk.vtkImageData()
        im.SetDimensions(n, n, 1)
        arr = nps.numpy_to_vtk(img.reshape(-1, 3).copy(), deep=True)
        im.GetPointData().SetScalars(arr)
        tex = vtk.vtkTexture()
        tex.SetInputData(im)
        tex.InterpolateOn()
        tex.EdgeClampOn()
        return tex

    def set_projection(self, parallel, render=True):
        cam = self.ren.GetActiveCamera()
        parallel = bool(parallel)
        if bool(cam.GetParallelProjection()) != parallel:
            # keep the apparent size: parallel scale = half height of the view at the focal distance
            d = cam.GetDistance()
            if parallel:
                cam.SetParallelScale(d * np.tan(np.radians(cam.GetViewAngle() / 2.0)))
            cam.SetParallelProjection(parallel)
            self.ren.ResetCameraClippingRange()
        if render:
            self.render()

    def is_parallel(self):
        return bool(self.ren.GetActiveCamera().GetParallelProjection())

    def set_wireframe(self, on, render=True):
        self.wireframe = bool(on)
        prop = self.actor.GetProperty()
        if self.wireframe:
            prop.SetRepresentationToWireframe()
        else:
            prop.SetRepresentationToSurface()
        if render:
            self.render()

    def set_opacity(self, alpha, render=True):
        self.opacity = float(alpha)
        self.actor.GetProperty().SetOpacity(self.opacity)
        if render:
            self.render()

    def set_caption(self, text):
        if self.caption.GetInput() != text:
            self.caption.SetInput(text)
            self.render()

    def set_notice(self, text):
        """Visible notice in the 3D view (e.g. the displayed volume mesh is out of date); '' hides it."""
        vis = bool(text)
        if self.notice.GetInput() != text or bool(self.notice.GetVisibility()) != vis:
            self.notice.SetInput(text or " ")
            self.notice.SetVisibility(vis)
            self.render()

    def screenshot(self, path, scale=1):
        """PNG of the 3D view (the rendered image, at the window's device resolution)."""
        self.rw.Render()
        f = vtk.vtkWindowToImageFilter()
        f.SetInput(self.rw)
        f.SetScale(int(scale))
        f.ReadFrontBufferOff()
        f.Update()
        w = vtk.vtkPNGWriter()
        w.SetFileName(path)
        w.SetInputConnection(f.GetOutputPort())
        w.Write()
        return path

    # ------------------------------------------------------------------ camera history
    def _cam_state(self):
        cam = self.ren.GetActiveCamera()
        return (cam.GetPosition(), cam.GetFocalPoint(), cam.GetViewUp(), cam.GetParallelScale(),
                bool(cam.GetParallelProjection()), cam.GetViewAngle())

    def push_camera(self):
        if self._cam_restoring or self.pd is None:
            return
        st = self._cam_state()
        flat = lambda c: np.concatenate([c[0], c[1], c[2], [c[3]]])  # noqa: E731
        if self._cam_idx >= 0 and np.allclose(flat(st), flat(self._cam_hist[self._cam_idx])):
            return
        del self._cam_hist[self._cam_idx + 1:]
        self._cam_hist.append(st)
        if len(self._cam_hist) > CAM_HISTORY:
            del self._cam_hist[0]
        self._cam_idx = len(self._cam_hist) - 1
        self.cameraHistoryChanged.emit()

    def can_back(self):
        return self._cam_idx > 0

    def can_forward(self):
        return 0 <= self._cam_idx < len(self._cam_hist) - 1

    def camera_step(self, d):
        k = self._cam_idx + d
        if not 0 <= k < len(self._cam_hist):
            return False
        self._cam_idx = k
        pos, fp, up, ps, par, va = self._cam_hist[k]
        cam = self.ren.GetActiveCamera()
        self._cam_restoring = True
        try:
            cam.SetPosition(*pos)
            cam.SetFocalPoint(*fp)
            cam.SetViewUp(*up)
            cam.SetParallelScale(ps)
            cam.SetParallelProjection(par)
            cam.SetViewAngle(va)
            self.ren.ResetCameraClippingRange()
        finally:
            self._cam_restoring = False
        self.cameraHistoryChanged.emit()
        self.render()
        return True

    # ------------------------------------------------------------------ data
    def set_polys(self, pts, offsets, conn, colors, edges, cell_face=None, reset=False, decimate=False, normals=None,
                  point_normals=None):
        """New displayed geometry: polygons given by offsets (n+1) / connectivity into pts; colors (n, 3) uint8.
        Only the points used by the polygons are uploaded. decimate=True: a very large set is shown only as its
        quadric-clustered copy (no edges, no picking); the full polygons are not rendered. normals (n, 3): one normal
        per polygon (cell normals: a polygon is shaded flat even when it is not planar); None: VTK's own shading.
        point_normals (len(pts), 3): smooth (Phong) shading, as the CAD display model from OCC's triangulation has.
        Returns the number of polygons actually drawn."""
        conn = np.asarray(conn, dtype=np.int64)
        used = np.zeros(len(pts), dtype=bool)
        used[conn] = True
        pn = point_normals
        if used.all():
            p = pts
        else:
            remap = np.cumsum(used) - 1
            p, conn = pts[used], remap[conn]
            pn = None if pn is None else pn[used]
        pd = vtk.vtkPolyData()
        vp = vtk.vtkPoints()
        vp.SetData(nps.numpy_to_vtk(np.ascontiguousarray(p, dtype=np.float32), deep=True))
        pd.SetPoints(vp)
        ca = vtk.vtkCellArray()
        ca.SetData(nps.numpy_to_vtkIdTypeArray(np.ascontiguousarray(offsets, dtype=np.int64), deep=True),
                   nps.numpy_to_vtkIdTypeArray(np.ascontiguousarray(conn), deep=True))
        pd.SetPolys(ca)
        self._colors = np.ascontiguousarray(colors, dtype=np.uint8).copy()
        self._carr = nps.numpy_to_vtk(self._colors, deep=False)
        self._carr.SetName("colors")
        pd.GetCellData().SetScalars(self._carr)
        if normals is not None:
            narr = nps.numpy_to_vtk(np.ascontiguousarray(normals, dtype=np.float32), deep=True)
            narr.SetName("Normals")
            pd.GetCellData().SetNormals(narr)
        if pn is not None and normals is None:
            parr = nps.numpy_to_vtk(np.ascontiguousarray(pn, dtype=np.float32), deep=True)
            parr.SetName("Normals")
            pd.GetPointData().SetNormals(parr)
            self.actor.GetProperty().SetInterpolationToPhong()
        else:
            self.actor.GetProperty().SetInterpolationToFlat()
        self.pd = pd
        self.mapper.SetInputData(pd)
        self.cell_face = None if cell_face is None else np.asarray(cell_face)
        self._lod = None
        self._locator = None
        self._fresh_upload = True
        self._loc_timer.start()
        self.actor.SetMapper(self.mapper)
        self.decimated = False
        self.set_edges(edges, render=False)
        if decimate:
            self._build_lod(DECIMATE_DIVISIONS)
            if self._lod:
                self.decimated = True
                self.actor.SetMapper(self.lod_mapper)
                self.actor.GetProperty().SetEdgeVisibility(0)
        self.actor.VisibilityOn()
        if reset:
            self.view("iso")
        self.render()
        return self.lod_mapper.GetInput().GetNumberOfCells() if self.decimated else pd.GetNumberOfCells()

    def set_colors(self, colors):
        """Recolour the displayed polygons (same count as the last set_polys); no geometry upload."""
        if self._colors is None or len(colors) != len(self._colors):
            return False
        if not np.array_equal(self._colors, colors):
            self._colors[:] = colors
            self._carr.Modified()
            if self._lod is not None:
                cid, col, arr = self._lod
                col[:] = self._colors[cid]
                arr.Modified()
            self.render()
        return True

    def set_edges(self, on, render=True):
        self.edges = bool(on)
        if not self.fast and not self.decimated:
            self.actor.GetProperty().SetEdgeVisibility(1 if self.edges else 0)
        if render:
            self.render()

    def n_cells(self):
        return self.pd.GetNumberOfCells() if self.pd is not None and self.actor.GetVisibility() else 0

    def set_boi(self, polys):
        """Translucent bodies of influence (list of vtkPolyData); replaces the previous ones."""
        if [a.GetMapper().GetInput() for a in self.boi_actors] == list(polys):
            return self.set_boi_visible(self.boi_visible)
        for a in self.boi_actors:
            self.ren.RemoveActor(a)
        self.boi_actors = []
        for pd in polys:
            m = vtk.vtkPolyDataMapper()
            m.SetInputData(pd)
            m.ScalarVisibilityOff()
            a = vtk.vtkActor()
            a.SetMapper(m)
            a.GetProperty().SetColor(*COL_BOI)
            a.GetProperty().SetOpacity(BOI_OPACITY)
            a.GetProperty().SetLighting(False)
            a.SetPickable(False)
            a.SetVisibility(1 if self.boi_visible else 0)
            self.ren.AddActor(a)
            self.boi_actors.append(a)
        self.render()

    def set_overlay(self, items):
        """Overlays drawn above the model; items = [(vtkPolyData, (r, g, b) 0..1, opacity, line width or 0)].
        They are not pickable and replace the previous overlays."""
        self.clear_overlay(render=False)
        vtk.vtkMapper.SetResolveCoincidentTopologyToPolygonOffset()  # overlay surfaces lie on the model
        for pd, col, opacity, width in items:
            m = vtk.vtkPolyDataMapper()
            m.SetInputData(pd)
            m.ScalarVisibilityOff()
            if not width:  # surface lying exactly on the model: pull towards the camera against z-fighting
                m.SetRelativeCoincidentTopologyPolygonOffsetParameters(-3.0, -3.0)
            a = vtk.vtkActor()
            a.SetMapper(m)
            pr = a.GetProperty()
            pr.SetColor(*col)
            pr.SetOpacity(opacity)
            pr.SetLighting(False)
            if width:
                pr.SetLineWidth(width)
            a.SetPickable(False)
            self.ren.AddActor(a)
            self.ov_actors.append(a)
        self.render()

    def clear_overlay(self, render=True):
        if not self.ov_actors:
            return
        for a in self.ov_actors:
            self.ren.RemoveActor(a)
        self.ov_actors = []
        if render:
            self.render()

    def set_boi_visible(self, on):
        self.boi_visible = bool(on)
        for a in self.boi_actors:
            a.SetVisibility(1 if on else 0)
        self.render()

    def clear(self):
        self.actor.VisibilityOff()
        self.cell_face = None
        self.pd = self._colors = self._lod = self._locator = None
        self.decimated = False
        self.mapper.RemoveAllInputs()
        self.lod_mapper.RemoveAllInputs()
        self.render()

    # ------------------------------------------------------------------ camera
    def view(self, name):
        cam = self.ren.GetActiveCamera()
        d = {"iso": ((1, -1.2, 0.8), (0, 0, 1)), "+X": ((1, 0, 0), (0, 0, 1)), "-X": ((-1, 0, 0), (0, 0, 1)),
             "+Y": ((0, 1, 0), (0, 0, 1)), "-Y": ((0, -1, 0), (0, 0, 1)), "+Z": ((0, 0, 1), (0, 1, 0)),
             "-Z": ((0, 0, -1), (0, 1, 0))}[name]
        cam.SetFocalPoint(0, 0, 0)
        cam.SetPosition(*d[0])
        cam.SetViewUp(*d[1])
        self.ren.ResetCamera()
        self.push_camera()
        self.render()

    def fit(self):
        """Fit everything into the view, keeping the view direction."""
        self.ren.ResetCamera()
        self.push_camera()
        self.render()

    def _display(self, x, y):
        """Qt widget coordinates -> VTK display coordinates (origin bottom left, device pixels)."""
        s = self.vtkw._getPixelRatio()
        return x * s, (self.vtkw.height() - y - 1) * s

    def _to_world(self, x, y, z):
        self.ren.SetDisplayPoint(x, y, z)
        self.ren.DisplayToWorld()
        w = self.ren.GetWorldPoint()
        return np.array(w[:3]) / (w[3] if w[3] else 1.0)

    def _to_display(self, p):
        self.ren.SetWorldPoint(p[0], p[1], p[2], 1.0)
        self.ren.WorldToDisplay()
        return np.array(self.ren.GetDisplayPoint())

    def _get_locator(self):
        if self._locator is None and self.pd is not None and self.pd.GetNumberOfCells():
            loc = vtk.vtkStaticCellLocator()
            loc.SetDataSet(self.pd)
            loc.BuildLocator()
            self._locator = loc
        return self._locator

    def hit(self, x, y):
        """(world point, cell id) of the nearest displayed polygon under display position (x, y), or None."""
        if not self.actor.GetVisibility() or self.pd is None:
            return None
        loc = self._get_locator()
        if loc is None:
            return None
        p1, p2 = self._to_world(x, y, 0.0), self._to_world(x, y, 1.0)
        pts, ids = vtk.vtkPoints(), vtk.vtkIdList()
        loc.IntersectWithLine(p1, p2, 0.0, pts, ids, None)  # all crossings; the nearest one is wanted
        n = ids.GetNumberOfIds()
        if n == 0:
            return None
        xyz = nps.vtk_to_numpy(pts.GetData()).astype(float)[:n]
        k = int(np.argmin(((xyz - p1) ** 2).sum(1)))
        return xyz[k], int(ids.GetId(k))

    def world_at(self, x, y):
        """World point under the display position: the geometry if there is any, else the focal plane.
        Returns (point, hit?)."""
        h = self.hit(x, y)
        if h is not None:
            return h[0], True
        z = self._to_display(self.ren.GetActiveCamera().GetFocalPoint())[2]
        return self._to_world(x, y, z), False

    def _set_focus_depth(self, p):
        """Rotation centre: the point of the view axis at the depth of p (does not change the image)."""
        cam = self.ren.GetActiveCamera()
        pos, fp = np.array(cam.GetPosition()), np.array(cam.GetFocalPoint())
        d = fp - pos
        n = np.linalg.norm(d)
        if n <= 0:
            return
        d /= n
        depth = float(np.dot(np.asarray(p) - pos, d))
        if depth > 1e-9 * max(n, 1.0):
            cam.SetFocalPoint(*(pos + depth * d))

    def scale_about(self, p, factor):
        """Magnify the view by factor keeping world point p at its screen position
        (exact for every point at the depth of p, perspective and parallel projection)."""
        cam = self.ren.GetActiveCamera()
        p = np.asarray(p, dtype=float)
        pos, fp = np.array(cam.GetPosition()), np.array(cam.GetFocalPoint())
        if cam.GetParallelProjection():
            d = fp - pos
            d /= np.linalg.norm(d)
            r = p - fp
            shift = (r - np.dot(r, d) * d) * (1.0 - 1.0 / factor)  # lateral only: the camera keeps its distance
            cam.SetFocalPoint(*(fp + shift))
            cam.SetPosition(*(pos + shift))
            cam.SetParallelScale(cam.GetParallelScale() / factor)
        else:
            cam.SetFocalPoint(*(p + (fp - p) / factor))
            cam.SetPosition(*(p + (pos - p) / factor))
        self.ren.ResetCameraClippingRange()

    def zoom_at(self, x, y, factor):
        """Zoom by factor (> 1 = in) about display position (x, y): the point under the cursor stays there."""
        p, on_geometry = self.world_at(x, y)
        self.scale_about(p, factor)
        if on_geometry:
            self._set_focus_depth(p)
        self.render()

    def box_zoom(self, x0, y0, x1, y1):
        """Rubber-band zoom with display coordinates. x1 > x0: the box fills the view (zoom in);
        x1 < x0: the whole view shrinks into the box (zoom out). Returns False for a too small box."""
        bw, bh = abs(x1 - x0), abs(y1 - y0)
        if bw < BOX_MIN_PX and bh < BOX_MIN_PX:
            return False
        W, H = self.rw.GetSize()
        vp = self.ren.GetViewport()
        W, H = W * (vp[2] - vp[0]), H * (vp[3] - vp[1])
        r = max(bw / W, bh / H, 1e-4)
        cb = np.array([(x0 + x1) / 2.0, (y0 + y1) / 2.0])
        cv = np.array([W / 2.0, H / 2.0])
        # depth: the geometry under the box (centre first, then a grid of samples closest to the centre)
        hitp = None
        samples = sorted(((cb[0] + bw * i / 6.0, cb[1] + bh * j / 6.0) for i in range(-2, 3) for j in range(-2, 3)),
                         key=lambda q: (q[0] - cb[0]) ** 2 + (q[1] - cb[1]) ** 2)
        for sx, sy in samples:
            h = self.hit(sx, sy)
            if h is not None:
                hitp = h[0]
                break
        z = self._to_display(hitp if hitp is not None else self.ren.GetActiveCamera().GetFocalPoint())[2]
        zoom_in = x1 >= x0
        f = 1.0 / r if zoom_in else r
        if abs(1.0 - f) < 1e-6:  # same size: pan only
            a, b = (cb, cv) if zoom_in else (cv, cb)
            shift = self._to_world(a[0], a[1], z) - self._to_world(b[0], b[1], z)
            cam = self.ren.GetActiveCamera()
            cam.SetFocalPoint(*(np.array(cam.GetFocalPoint()) + shift))
            cam.SetPosition(*(np.array(cam.GetPosition()) + shift))
        else:
            # screen mapping s -> cv + f (s - cb) (in) or cb + f (s - cv) (out) is a scaling about its fixed point
            s = (cv - f * cb) / (1.0 - f) if zoom_in else (cb - f * cv) / (1.0 - f)
            self.scale_about(self._to_world(s[0], s[1], z), f)
        self.ren.ResetCameraClippingRange()
        if hitp is not None:
            self._set_focus_depth(hitp)
        self.push_camera()
        self.render()
        return True

    # ------------------------------------------------------------------ rendering
    def render(self):
        """Request a render; several requests in one event-loop pass give one frame."""
        self._render_pending = True
        if not self._render_timer.isActive():
            self._render_timer.start()

    def render_now(self):
        self.rw.Render()

    def _do_render(self):
        if self._render_pending:
            self.rw.Render()

    def _render_start(self, *_):
        self._t_render = time.perf_counter()

    def _render_end(self, *_):
        self._render_pending = False
        self.last_ms = 1000.0 * (time.perf_counter() - self._t_render)
        if not self.fast and self.actor.GetVisibility():
            if self._fresh_upload:
                self._fresh_upload = False  # the first frame of new geometry includes the upload
            else:
                self.full_ms = self.last_ms

    def _build_lod(self, divisions=LOD_DIVISIONS):
        pd = self.pd
        b = pd.GetBounds()
        ext = np.array([b[1] - b[0], b[3] - b[2], b[5] - b[4]])
        h = max(ext.max(), 1e-30) / divisions
        div = np.maximum(2, np.ceil(ext / h).astype(int) + 1)
        if div.prod() > LOD_MAX_BINS:
            div = np.maximum(2, (div * (LOD_MAX_BINS / div.prod()) ** (1.0 / 3.0)).astype(int))
        tmp = vtk.vtkPolyData()
        tmp.SetPoints(pd.GetPoints())
        tmp.SetPolys(pd.GetPolys())
        cid = nps.numpy_to_vtkIdTypeArray(np.arange(pd.GetNumberOfCells(), dtype=np.int64), deep=True)
        cid.SetName("cid")
        tmp.GetCellData().AddArray(cid)
        q = vtk.vtkQuadricClustering()
        q.SetInputData(tmp)
        q.AutoAdjustNumberOfDivisionsOff()
        q.SetNumberOfDivisions(*[int(v) for v in div])
        q.CopyCellDataOn()
        q.Update()
        out = vtk.vtkPolyData()
        out.ShallowCopy(q.GetOutput())
        ids = out.GetCellData().GetArray("cid")
        if out.GetNumberOfCells() == 0 or ids is None:
            self._lod = False
            return
        ids = nps.vtk_to_numpy(ids).copy()
        col = self._colors[ids].copy()
        arr = nps.numpy_to_vtk(col, deep=False)
        arr.SetName("colors")
        out.GetCellData().SetScalars(arr)
        self._lod = (ids, col, arr)
        self.lod_mapper.SetInputData(out)

    def _fast_begin(self):
        """Camera starts moving: draw a coarse copy if a full frame of this model is slow."""
        if self.fast or self.decimated or self.pd is None or not self.actor.GetVisibility():
            return
        if self.pd.GetNumberOfCells() < FAST_MIN_CELLS or self.full_ms < FAST_RENDER_MS:
            return
        if self._lod is None:
            self._build_lod()
        self.fast = True
        self.actor.GetProperty().SetEdgeVisibility(0)
        if self._lod:
            self.actor.SetMapper(self.lod_mapper)

    def _fast_end(self, render=True):
        """Camera stopped: full quality again (the interactor style renders itself after EndInteraction)."""
        self._wheel_timer.stop()
        if not self.fast:
            return
        self.fast = False
        self.actor.SetMapper(self.mapper)
        self.actor.GetProperty().SetEdgeVisibility(1 if self.edges else 0)
        if render:
            self.render()
        else:
            self._render_pending = True
            self._render_timer.start()

    # ------------------------------------------------------------------ mouse / keyboard
    def set_box_mode(self, on):
        on = bool(on)
        if on != self.box_mode:
            self.box_mode = on
            self.vtkw.setCursor(Qt.CrossCursor if on else Qt.ArrowCursor)
            self.boxModeChanged.emit(on)
        if not on:
            self._box_cancel()

    def _box_cancel(self):
        self._box = None
        self.rubber.hide()

    def _mouse_press(self, ev):
        b, mods = ev.button(), ev.modifiers()
        x, y = _qpos(ev)
        if self._box is not None:
            return True
        if (b == Qt.LeftButton and self.box_mode) or (b == Qt.RightButton and mods & Qt.ControlModifier):
            self._box = (b, x, y)
            self.rubber.setGeometry(QtCore.QRect(self.vtkw.mapToGlobal(QtCore.QPoint(int(x), int(y))), QtCore.QSize()))
            self.rubber.show()
            return True
        if b == Qt.LeftButton:
            self._left = [x, y, False, mods]  # rotation starts only once the mouse really moves
            return True
        if b == Qt.RightButton:
            self._right = [x, y, False, mods]  # VTK's right drag starts only once the mouse really moves
            return True
        return False

    def _mouse_move(self, ev):
        x, y = _qpos(ev)
        if self._box is not None:
            p0 = self.vtkw.mapToGlobal(QtCore.QPoint(int(self._box[1]), int(self._box[2])))
            p1 = self.vtkw.mapToGlobal(QtCore.QPoint(int(x), int(y)))
            self.rubber.setGeometry(QtCore.QRect(p0, p1).normalized())
            return True
        if self._right is not None and not self._right[2]:
            if abs(x - self._right[0]) + abs(y - self._right[1]) <= CLICK_PX:
                return True
            self._right[2] = True
            press = QtGui.QMouseEvent(QtCore.QEvent.MouseButtonPress, QtCore.QPointF(self._right[0], self._right[1]),
                                      Qt.RightButton, Qt.RightButton, self._right[3])
            QVTKRenderWindowInteractor.mousePressEvent(self.vtkw, press)
            return False
        if self._left is not None and not self._left[2]:
            if abs(x - self._left[0]) + abs(y - self._left[1]) <= CLICK_PX:
                return True
            self._left[2] = True
            press = QtGui.QMouseEvent(QtCore.QEvent.MouseButtonPress, QtCore.QPointF(self._left[0], self._left[1]),
                                      Qt.LeftButton, Qt.LeftButton, self._left[3])
            QVTKRenderWindowInteractor.mousePressEvent(self.vtkw, press)
        return False

    def _mouse_release(self, ev):
        b = ev.button()
        x, y = _qpos(ev)
        if self._box is not None:
            if b == self._box[0]:
                _, x0, y0 = self._box
                self._box_cancel()
                d0, d1 = self._display(x0, y0), self._display(x, y)
                if self.box_zoom(d0[0], d0[1], d1[0], d1[1]):
                    self.set_box_mode(False)  # one-shot
            return True
        if b == Qt.RightButton and self._right is not None:
            forwarded = self._right[2]
            self._right = None
            if forwarded:
                return False  # VTK ends its right-drag interaction
            tag, cid = -1, -1
            if self.actor.GetVisibility() and self.pd is not None and not self.decimated:
                h = self.hit(*self._display(x, y))
                if h is not None:
                    cid = h[1]
                    if self.cell_face is not None and 0 <= cid < len(self.cell_face):
                        tag = int(self.cell_face[cid])
            self.contextPicked.emit(tag, cid, self.vtkw.mapToGlobal(QtCore.QPoint(int(x), int(y))))
            return True
        if b == Qt.LeftButton and self._left is not None:
            forwarded = self._left[2]
            self._left = None
            if forwarded:
                return False  # VTK ends the rotation
            self._click(x, y, bool(ev.modifiers() & Qt.ControlModifier))
            return True
        return False

    def _click(self, x, y, ctrl):
        if self.cell_face is None or not self.actor.GetVisibility():
            return
        h = self.hit(*self._display(x, y))
        if h is None:
            return
        cid = h[1]
        if 0 <= cid < len(self.cell_face) and self.cell_face[cid] >= 0:
            self.facePicked.emit(int(self.cell_face[cid]), ctrl)

    def _wheel(self, ev):
        d = ev.angleDelta().y() or ev.angleDelta().x()
        if not d:
            return
        x, y = _qpos(ev)
        self._fast_begin()
        self._wheel_timer.start()
        self.zoom_at(*self._display(x, y), ZOOM_STEP ** (d / 120.0))

    def _key(self, ev):
        k = ev.key()
        if k == Qt.Key_Escape:
            self.set_box_mode(False)
        elif k == Qt.Key_Z and not ev.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            self.set_box_mode(not self.box_mode)
        elif k in (Qt.Key_F, Qt.Key_R) and not ev.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            self.fit()
        return True  # the VTK default keys (w, s, e, q, 3, p, ...) are not passed on


# ----------------------------------------------------------------------------- main window
class _AxisChoice(QtWidgets.QWidget):
    """X / Y / Z radio buttons with the small QComboBox API used by the drawing code."""
    currentIndexChanged = QtCore.pyqtSignal(int)

    def __init__(self, labels, parent=None):
        super().__init__(parent)
        h = QtWidgets.QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        self.group = QtWidgets.QButtonGroup(self)
        for i, t in enumerate(labels):
            rb = QtWidgets.QRadioButton(t)
            rb.setAccessibleName(f"Kesit normali {t}")
            self.group.addButton(rb, i)
            h.addWidget(rb)
        self.group.button(0).setChecked(True)
        self.group.buttonToggled.connect(self._toggled)

    def _toggled(self, b, on):
        if on:
            self.currentIndexChanged.emit(self.group.id(b))

    def currentIndex(self):
        return self.group.checkedId()

    def setCurrentIndex(self, i):
        self.group.button(i).setChecked(True)

    def count(self):
        return len(self.group.buttons())

    def setToolTip(self, t):
        super().setToolTip(t)
        for b in self.group.buttons():
            b.setToolTip(t)


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        ensure_theme()
        self.sz = Sizes()
        self.setWindowIcon(icons.app_icon())
        from pmgui import taskbar_identity
        taskbar_identity.apply_to_window(   # görev çubuğunda polyMesher logosu (pythonw ikonu yerine)
            self, "MiHAD.polyMesher", os.path.join(os.path.dirname(icons.__file__), "resources", "polymesher_mihad.ico"),
            APP_NAME, taskbar_identity.python_command(os.path.abspath(__file__)))
        self.resize(1500, 920)
        self.state = default_state()
        self.project_file = ""
        self.status = ["todo"] * len(TASKS)
        self._rev = [0] * len(TASKS)  # parameter revision per task: bumped whenever its result becomes stale
        self._shown_rev = {}  # data object id -> revision of its task when it was loaded (stale view notice)
        self._fail_info = {}  # task -> short error summary of its last failed run
        self.faces = {}  # tag -> {type, area, com, label}
        self.named_selections = {}  # SCDOC: name -> face monikers
        self.volumes = []
        self.facevol = {}  # CAD face tag -> volume id (backend FACEVOL lines; empty = unknown)
        self._regions_ready = False  # the region table belongs to the project's geometry (set by the import)
        self._cht = None  # shown multi-region mesh: {case, summary, meshes {region: PolyMeshData}, shown}
        self.facevol_all = {}  # CAD face tag -> [volume ids] (all volumes a face bounds; FACEVOL lines)
        self.volume_names = {}  # volume id -> STEP solid name (backend 'VOLUME <id> <V> name <ad>', v33.9; empty = unknown)
        self._boi_cache = {}  # BOI file name -> (pts, tris) from the backend tessellation
        self._boi_pending = []  # BOI files waiting for their (asynchronous) tessellation
        self.bbox = None
        self.cad = None  # (pts, tris(n,3), face tags)
        self._contacts = None  # (cad, solids, how they touch): cache of _region_contacts
        self._walls_found = None  # shared walls of the regions: (settings key, walls | None, error)
        self._walls_proc = None  # running search: (QProcess, settings key, folder)
        self._walls_timer = QtCore.QTimer(self)
        self._walls_timer.setSingleShot(True)
        self._walls_timer.setInterval(700)
        self._walls_timer.timeout.connect(self._search_walls)
        self.cad_normals = None  # point normals of the CAD display model (OCC triangulation): smooth shading
        self.surf = None
        self.mesh = None
        self.mesh_invalid = False  # the displayed volume mesh did not pass the validity checks
        self.selection = []
        self.hidden_faces = set()  # CAD faces hidden one by one in the 3D view (display only)
        self._draw_src = None  # data object, key and per-polygon zone/face of what the viewer shows
        self._draw_key = None
        self._draw_ids = None
        self._draw_faces = None  # face label each drawn volume-mesh polygon stands for
        self._redraw_timer = QtCore.QTimer(self, singleShot=True, interval=0)
        self._redraw_timer.timeout.connect(lambda: self._redraw())
        self._boi_pd = {}  # display cache of the bodies of influence
        self._per_busy = False  # True while the periodic panel is filled by the program (no edit handling)
        self._per_touched = False  # the transformation fields were edited by hand
        self._per_hl = {}  # zone name -> colour of the periodic preview highlight
        self._per_ov_key = None  # what the periodic overlay currently shows
        self._per_res = None  # result of the last detection
        self._side_cache = {}
        self.proc = None
        self._on_done = None
        self._out = ""
        self._job = None  # running backend job: {task, label, rev, t0, cleanup}
        self._last_job = None
        self._chain = []  # tasks still to run of an 'update up to here' request
        self._cancelled = False
        self._watch_info = None  # attached detached job {job_id, own, state, title, owner} (MCP status), else None
        # progress of a watched job (MiHAD / MCP) read from its log: the task running now, the tasks its stages
        # finished, its work folder (anchor) and saved surface file; shown in the task list, kept after the job ends
        self._wt = None
        self._stage_name = STAGE_DIR  # stage folder name; the import uses another one while a detached job owns it
        self._loading = False  # widgets are being filled by the program: no stale marking
        self._rule_targets = {}  # rule key -> [(widget or action, base tooltip)]
        self._len_spins = []  # (spin box, label text) of lengths: unit suffix follows the CAD unit
        self._opt_labels = {}  # option control -> its form label (greyed out together; pmgui.run_settings.effects)
        self._opt_tips = {}  # option control -> its normal tooltip
        self.prefs = ViewerPrefs.load()
        self._loading = True
        self._build_ui()
        self._refresh_all()
        self._loading = False
        self.viewer.apply_prefs(self.prefs, render=False)
        self.act["persp"].setChecked(self.prefs.projection != "parallel")
        self.act["axes"].setChecked(self.prefs.axes)
        self._update_title()
        self._restore_ui_state()
        self._apply_rules()
        self._init_job_watch()
        self._live_mcp = None
        QtCore.QTimer.singleShot(0, self._start_live_mcp)
        self._init_live_feed()

    def _start_live_mcp(self):
        """Canlı MCP dinleyicisi (MitCad mimarisi; pmgui/mcp_live.py): açık pencere MCP köprüsüyle
        (polymesher_mcp_kopru.py --connect) doğrudan sürülür. --no-mcp / POLYMESHER_NO_MCP=1 kapatır."""
        try:
            from pmgui import mcp_live
            if not mcp_live.disabled():
                self._live_mcp = mcp_live.LiveServer(self)
        except Exception as exc:  # noqa: BLE001 - dinleyici açılamazsa arayüz yine çalışır
            self.log(f"NOT: canlı MCP dinleyicisi açılamadı: {exc}")

    # ------------------------------------------------------------------ UI construction
    def _build_ui(self):
        sz = self.sz
        self.viewer = Viewer()
        self.viewer.facePicked.connect(self._picked)
        self.viewer.contextPicked.connect(self._context_menu)
        self.viewer.cameraHistoryChanged.connect(self._apply_rules)
        self.viewer.setAccessibleName("3B görünüm")
        self.console = QtWidgets.QPlainTextEdit(readOnly=True)
        self.console.setObjectName("console")
        self.console.setMaximumBlockCount(5000)
        self.console.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.console.setAccessibleName("Konsol")
        self.backend = find_backend()
        self._make_actions()
        self._build_menus()
        # the tabbed ribbon is the only command bar, as in a TabToolbar window: every menu command is on a ribbon page
        # or in the tree, and the actions belong to the window, so the shortcuts keep working
        self.menuBar().setVisible(False)
        self.ribbon = self._build_ribbon()
        if os.environ.get("POLYMESHER_OPEN_REVIEW20") == "1":
            QtCore.QTimer.singleShot(0, self.act["review20"].trigger)
        self._menu_view.insertAction(self.act["prefs"], self.ribbon.act_collapse)
        self._menu_view.insertSeparator(self.act["prefs"])
        self.addAction(self.ribbon.act_collapse)  # Ctrl+F1 works wherever the focus is

        # left: workflow / outline tabs
        self.left_tabs = QtWidgets.QTabWidget()
        self.left_tabs.setObjectName("leftTabs")
        self.left_tabs.setDocumentMode(False)
        self.left_tabs.addTab(self._build_workflow_tab(), "İş Akışı")
        self.left_tabs.addTab(self._build_outline_tab(), "Ağaç")
        self.left_tabs.setTabToolTip(0, "İş akışı (Workflow): görevler, durumları ve seçili görevin ayarları")
        self.left_tabs.setTabToolTip(1, "Ağaç (Outline): sınır bölgeleri ve CAD yüzleri; görünürlük kutuları")
        self.left_tabs.setMinimumWidth(sz.left_min)

        # right: 3D view (with header) over the console (with header)
        vf = QtWidgets.QFrame()
        vl = QtWidgets.QVBoxLayout(vf)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(0)
        head = QtWidgets.QFrame()
        head.setObjectName("viewHeader")
        hl = QtWidgets.QHBoxLayout(head)
        hl.setContentsMargins(sz.margin, 2, sz.margin, 2)
        self.view_tabs = ViewTabs(self.display_mode)
        self.view_tabs.setToolTip("Grafik penceresinde gösterilen veri: CAD geometrisi, yüzey ağı veya hacim ağı")
        self._bind("disp.mode", self.view_tabs)
        hl.addWidget(self.view_tabs)
        self.lbl_view_title = QtWidgets.QLabel("Ağ görünümü")
        self.lbl_view_title.setObjectName("viewTitle")
        self.lbl_stale = QtWidgets.QLabel("")
        self.lbl_stale.setObjectName("staleChip")
        self.lbl_stale.setVisible(False)
        self.lbl_stale.setAccessibleName("Güncellik uyarısı")
        hl.addWidget(self.lbl_view_title)
        hl.addStretch(1)
        hl.addWidget(self.lbl_stale)
        head.setFixedHeight(sz.control_h + 2)
        vl.addWidget(head)
        # one slim tool bar above the 3D view (selection, camera, display, visibility); nothing at the view's edges
        self.strip_top = self._build_view_strip()
        self.strip_left = self.strip_right = self.strip_bottom = self.strip_top  # earlier names of its three parts
        vl.addWidget(self.strip_top)
        vl.addWidget(self.viewer, 1)
        cf = QtWidgets.QFrame()
        cl = QtWidgets.QVBoxLayout(cf)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        ch = QtWidgets.QFrame()
        ch.setObjectName("consoleHeader")
        chl = QtWidgets.QHBoxLayout(ch)
        chl.setContentsMargins(sz.margin, 1, sz.margin, 1)
        t = QtWidgets.QLabel("Konsol")
        t.setObjectName("consoleTitle")
        chl.addWidget(t)
        chl.addStretch(1)
        ch.setFixedHeight(sz.control_h - 4)
        cl.addWidget(ch)
        cl.addWidget(self.console, 1)
        self.split_right = QtWidgets.QSplitter(Qt.Vertical)
        self.split_right.setObjectName("splitRight")
        self.split_right.addWidget(vf)
        self.split_right.addWidget(cf)
        self._console_frame = cf
        self.split_right.setStretchFactor(0, 5)
        self.split_right.setStretchFactor(1, 1)
        self.split_right.setCollapsible(0, False)
        self.split_right.setSizes([700, 190])
        cf.setMinimumHeight(sz.control_h * 2)
        vf.setMinimumSize(sz.em(12), sz.em(8))
        self.split_main = QtWidgets.QSplitter(Qt.Horizontal)
        self.split_main.setObjectName("splitMain")
        self.split_main.addWidget(self.left_tabs)
        self.split_main.addWidget(self.split_right)
        self.split_main.setStretchFactor(0, 0)
        self.split_main.setStretchFactor(1, 1)
        self.split_main.setCollapsible(0, False)
        self.split_main.setCollapsible(1, False)
        central = QtWidgets.QWidget()
        cv = QtWidgets.QVBoxLayout(central)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)
        cv.addWidget(self.ribbon)
        cv.addWidget(self.split_main, 1)
        self.setCentralWidget(central)
        self._default_split()

        # status bar: job, elapsed time, cancel, stage progress, mouse hint
        sb = self.statusBar()
        self.lbl_job = QtWidgets.QLabel("")
        self.lbl_job.setAccessibleName("İş durumu")
        sb.addWidget(self.lbl_job)
        self.btn_cancel_sb = QtWidgets.QToolButton()
        self.btn_cancel_sb.setDefaultAction(self.act["cancel"])
        self.btn_cancel_sb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.btn_cancel_sb.setIconSize(QtCore.QSize(sz.icon, sz.icon))
        sb.addPermanentWidget(self.btn_cancel_sb)
        self.progress = QtWidgets.QProgressBar(maximum=7, textVisible=False)
        self.progress.setMaximumWidth(sz.em(9))
        self.progress.setToolTip("Arka uç aşaması ([1]...[7])")
        sb.addPermanentWidget(self.progress)
        self._busy_only = [self.btn_cancel_sb, self.progress] + self._cancel_row_buttons  # shown only while a job runs
        self.viewer.vtkw.setToolTip(MOUSE_HELP.replace("   ", "\n"))
        self._job_timer = QtCore.QTimer(self, interval=1000)
        self._job_timer.timeout.connect(self._job_tick)
        self._watch_parameters()
        self._set_tab_order()

    def _default_split(self):
        w = max(self.width(), 900)
        left = max(self.sz.left_min, int(w * TOKENS.metrics.left_panel_frac))
        self.split_main.setSizes([left, w - left])
        self.split_left.setSizes([self.sz.em(15), self.sz.em(28)])
        self.split_right.setSizes([700, 190])

    def _build_view_strip(self):
        """The tool bar above the 3D view: pointer and selection tools, camera, display, zone and face visibility,
        then the selection read-out. All buttons are the window's own actions."""
        a, sz = self.act, self.sz
        bar = ToolStrip(sz, Qt.Horizontal)
        bar.setAccessibleName("Görünüm araçları")
        for group in (("select", "box", "clear_sel"), ("fit", "iso"),
                      ("view+X", "view+Y", "view+Z", "view-X", "view-Y", "view-Z"), ("prev", "next"), ("persp", "axes"),
                      ("edges", "wire", "transp"), ("clip", "planar_merge"), ("hide", "isolate", "showall"),
                      ("hideface", "isolateface", "showfaces"), ("screenshot", "prefs")):
            if bar.buttons:
                bar.add_separator()
            for key in group:
                bar.add_action(a[key], a[key].text() if key.startswith("view") else None)
        bar.add_separator()
        self.lbl_sel_info = QtWidgets.QLabel("Seçim: yok")
        self.lbl_sel_info.setObjectName("selInfo")
        self.lbl_sel_info.setAccessibleName("Seçim bilgisi")
        self.lbl_sel_info.setToolTip("3B görünümde seçili yüzler ve bölgeleri")
        self.lbl_sel_info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lbl_sel_info.setMinimumWidth(0)
        self.lbl_sel_info.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        bar.add_widget(self.lbl_sel_info, 1)
        return bar

    # --- window layout: panel visibility
    def _set_left_panel_visible(self, on):
        self.left_tabs.setVisible(bool(on))

    def _set_console_visible(self, on):
        self._console_frame.setVisible(bool(on))

    def reset_layout(self):
        for key in ("panel_left", "panel_console"):
            self.act[key].setChecked(True)
        self.left_tabs.setCurrentIndex(0)
        self._default_split()
        if self.ribbon.is_collapsed():
            self.ribbon.set_collapsed(False)

    # --- actions, menus
    def _bind(self, key, obj, tip=None):
        """Register a widget / action under a rule key (enabled state + reason tooltip, see pmgui.rules)."""
        base = obj.toolTip() if tip is None else tip
        if tip is not None:
            obj.setToolTip(tip)
        self._rule_targets.setdefault(key, []).append((obj, base))
        return obj

    def _action(self, key, text, slot=None, rule=None, tip="", shortcut=None, icon=None, checkable=False):
        a = QtWidgets.QAction(text, self)
        if icon:
            a.setIcon(icons.icon(icon))
        if shortcut:
            a.setShortcut(QtGui.QKeySequence(shortcut))
            a.setShortcutContext(Qt.WindowShortcut)
        a.setCheckable(checkable)
        if slot is not None:
            (a.toggled if checkable else a.triggered).connect(slot)
        full_tip = tip or text.replace("&", "").replace("...", "")
        if shortcut:
            full_tip += f"  ({QtGui.QKeySequence(shortcut).toString(QtGui.QKeySequence.NativeText)})"
        a.setToolTip(full_tip)
        a.setStatusTip(tip)
        self.addAction(a)  # shortcuts work wherever the focus is in the window
        self.act[key] = a
        self._bind(rule or key, a, full_tip)
        return a

    def _make_actions(self):
        self.act = {}
        A = self._action
        A("new", "&Yeni proje", self._new_project, "file.new", "Boş bir proje başlat", "Ctrl+N")
        A("open", "Proje &aç...", self._open_project, "file.open", "Kaydedilmiş bir MiHAD Mesher projesini (.json) aç",
          QtGui.QKeySequence.Open, "open")
        A("save", "&Kaydet", self._save_project, "file.save", "Projeyi kaydet", QtGui.QKeySequence.Save, "save")
        A("saveas", "&Farklı kaydet...", lambda: self._save_project(True), "file.saveas", "Projeyi yeni bir dosyaya kaydet",
          "Ctrl+Shift+S")
        A("import", "Geometriyi &içe aktar", self._import_action, "file.import",
          "Seçili geometri dosyasını içe aktar (Geometriyi İçe Aktar görevi)", "Ctrl+I", "import")
        A("browse", "Geometri dosyası seç...", self._browse_and_show, "file.browse",
          "STEP veya SpaceClaim (.scdoc) dosyası seç", None, "open")
        A("convert", "SCDOC'u STEP'e dönüştür...", self._convert_scdoc_dialog, "file.convert",
          "SpaceClaim belgesini bağımsız okuyucuyla STEP'e dönüştür")
        A("backend", "Arka uç programını seç...", self._choose_backend, "file.backend",
          "MiHAD Mesher arka uç (backend) yürütülebilir dosyasını seç")
        A("screenshot", "Ekran görüntüsü kaydet (PNG)...", self._save_screenshot, "file.screenshot",
          "3B görünümün görüntüsünü PNG olarak kaydet", "F12", "camera")
        A("exit", "Çı&kış", self.close, "file.exit", "Programı kapat", "Ctrl+Q")
        A("cancel", "İptal", self.cancel_job, "job.cancel", "Çalışan arka uç işini durdur; önceki geçerli sonuçlar korunur",
          "Ctrl+Shift+K", "stop")
        A("surface", "Yüzey ağını üret", self.generate_surface, "surface.run",
          "Yüzey ağını üret (Generate the Surface Mesh)", "F5", "surface_mesh")
        A("volume", "Hacim ağını üret", self.generate_volume, "volume.run",
          "Hacim ağını üret (Generate the Volume Mesh)", "F6", "volume_mesh")
        A("clear_sel", "Seçimi temizle", self._clear_selection, "sel.clear", "Seçili yüzleri bırak")
        for i in range(len(TASKS)):
            A(f"task{i}", f"{i + 1}. {TASKS_TR[i]}", lambda _=False, k=i: self._goto_task(k), "task.goto",
              f"İş akışında '{TASKS_TR[i]}' görevine git", f"Ctrl+{i + 1}", "task_" + ["import", "zones", "periodic",
                                                                                  "local", "surface", "layers",
                                                                                  "volume"][i])
        A("fit", "Sığdır", lambda: self.viewer.fit(), "view.fit", "Tüm modeli görünüme sığdır (bakış yönü korunur)",
          "Ctrl+0", "fit")
        A("iso", "İzometrik", lambda: self.viewer.view("iso"), "view.iso", "İzometrik görünüm ve sığdır", "Home", "iso")
        for name in ("+X", "-X", "+Y", "-Y", "+Z", "-Z"):
            A("view" + name, name.replace("-", "−"), lambda _=False, n=name: self.viewer.view(n), "view.axis",
              f"{name} yönünden bak")
        A("prev", "Önceki görünüm", lambda: self.viewer.camera_step(-1), "view.prev", "Kamera geçmişinde geri git",
          "Alt+Left", "back")
        A("next", "Sonraki görünüm", lambda: self.viewer.camera_step(1), "view.next", "Kamera geçmişinde ileri git",
          "Alt+Right", "forward")
        A("persp", "Perspektif", self._set_perspective, "view.projection",
          "İşaretli: perspektif; işaretsiz: ortografik (paralel) izdüşüm", "Ctrl+P", "perspective", checkable=True)
        A("axes", "Eksen üçlüsü", self._set_axes, "view.axes", "Sağ alttaki eksen üçlüsünü göster / gizle",
          checkable=True)
        A("prefs", "Tercihler...", self._show_prefs, "view.prefs",
          "Görünüm tercihleri: arka plan, renkler, çizgi kalınlığı, izdüşüm", "Ctrl+,", "prefs")
        A("select", "Seç", None, "mouse.select", "Fare: sol tık yüz seçer, sol sürükle döndürür", None, "select",
          checkable=True)
        self.act["select"].triggered.connect(lambda _=False: (self.viewer.set_box_mode(False),
                                                              self.act["select"].setChecked(True)))
        self.act_box = A("box", "Kutu yakınlaştırma", None, "mouse.box",
                         "Kutu yakınlaştırma (3B görünümde Z tuşu veya her zaman Ctrl + sağ sürükle): sol tuşla "
                         "dikdörtgen çizin.\nSağa sürükle: kutuya yaklaş. Sola sürükle: uzaklaş (görünüm kutuya küçülür). "
                         "Her tıklamada bir yakınlaştırma; Esc iptal eder.", None, "boxzoom", checkable=True)
        self.act_box.toggled.connect(self.viewer.set_box_mode)
        self.viewer.boxModeChanged.connect(self.act_box.setChecked)
        self.viewer.boxModeChanged.connect(lambda on: self.act["select"].setChecked(not on))
        self.act["select"].setChecked(True)
        A("hide", "Gizle", self._vis_hide, "vis.hide", "Seçili yüzlerin bölgelerini (veya Ağaç'ta seçili bölgeyi) gizle",
          "Ctrl+H", "hide")
        A("isolate", "Yalnız seçiliyi göster", self._vis_isolate, "vis.isolate",
          "Seçili bölge(ler) dışındaki tüm bölgeleri gizle", "Ctrl+Shift+H", "isolate")
        A("showall", "Tümünü göster", self._vis_show_all, "vis.showall", "Gizlenmiş tüm bölgeleri göster",
          "Ctrl+Alt+H", "show")
        A("hideface", "Yüzü gizle", self._face_hide, "vis.hideface",
          "Seçili yüzleri gizle (yalnız görüntü; bölgeler ve ağ değişmez). 3B görünümde sağ tık: tıklanan yüz", "H", "hide")
        A("isolateface", "Yalnız seçili yüzleri göster", self._face_isolate, "vis.isolateface",
          "Seçili yüzler dışındaki tüm yüzleri gizle (yalnız görüntü)", "Shift+H", "isolate")
        A("showfaces", "Tüm yüzleri göster", self._face_show_all, "vis.showfaces", "Gizlenmiş tüm yüzleri göster",
          "Alt+H", "show")
        A("edges", "Ağ kenarları", None, "disp.edges", "Ağ kenarlarını çiz (yüzey + kenar)", None, "edges",
          checkable=True)
        A("wire", "Tel kafes", None, "disp.wire", "Tel kafes (wireframe) gösterimi", None, "wire", checkable=True)
        A("transp", "Saydam", None, "disp.transparent", "Modeli yarı saydam çiz", None, "transparent", checkable=True)
        A("planar_merge", "Bölünmüş yüzleri birleşik göster", self._planar_merge_toggled, "disp.planar",
          "Hacim ağında düzlemsellik (PLANAR) aşamasının köşegenlerle böldüğü yüzleri tek, düz bir çokgen olarak "
          "göster: parçalar arasındaki köşegen kenarları çizilmez, yüz tek normal ile düz gölgelenir. Yalnız "
          "görüntüdür; ağ dosyaları değişmez. Vaka klasöründe duzlem_parcalar.json yoksa etkisi yoktur.",
          checkable=True)
        self.act["planar_merge"].setChecked(True)
        # INTEGRATION POINTS (next slices): these actions exist, are shown in the Mesh menu / ribbon and are disabled
        # by pmgui.rules (keys mesh.check, mesh.quality, mesh.undo, mesh.revisions, report.quality, bounds.ranges)
        # with the reason NEXT_SLICE. To enable one: connect a slot here (e.g. act["quality"] -> a dialog built on
        # pmgui.quality's registry, act["undo"] / act["revisions"] -> pmgui.revisions) and give its rule in
        # pmgui/rules.py a real condition (e.g. has_mesh).
        nxt = rules.NEXT_SLICE
        A("check", "Ağ kontrolü (Mesh Check)", None, "mesh.check", "Topoloji / geometri kontrolü. " + nxt, None, "check")
        A("quality", "Kalite (Quality)", None, "mesh.quality", "Yüzey/hacim kalite ölçümü ve histogram. " + nxt, None,
          "quality")
        A("undo", "Geri al", None, "mesh.undo", "Önceki geçerli ağ revizyonunu geri yükle. " + nxt, None, "undo")
        A("revisions", "Revizyonlar...", None, "mesh.revisions", "Ağ revizyon geçmişi. " + nxt, None, "history")
        A("report_quality", "Kalite raporu (CSV/JSON)...", None, "report.quality", "Kalite raporu dışa aktarma. " + nxt)
        A("bounds", "Sınır aralıkları", None, "bounds.ranges", "X/Y/Z aralığıyla görüntü sınırlama (Bounds). " + nxt,
          None, "bounds")
        A("fault", "Hataya dayanıklı ağ (Fault-tolerant Meshing)", None, "workflow.fault_tolerant",
          rules.FAULT_TOLERANT)
        A("report_mesh", "Hacim ağı raporu", self._show_mesh_report, "report.mesh",
          "Son hacim ağının arka uç kalite raporunu göster")
        A("save_console", "Konsolu kaydet...", self._save_console, "report.console", "Konsol metnini dosyaya kaydet")
        A("clip", "Kesit düzlemi", None, "clip.enable",
          "Hacim ağını bir düzlemle kes (Kesit Düzlemi grubundaki kutuyla aynı)", None, "clip", checkable=True)
        # workflow task commands: act on the task selected in the workflow tree (tree right click, action row, menu)
        A("task_update", "Güncelle", self.update_task, "task.update",
          "Seçili görevi çalıştır / güncelle (görev panelindeki ana düğmeyle aynı)", "Ctrl+U", "update")
        A("task_update_to", "Buraya kadar güncelle", self.update_to_task, "task.update_to",
          "Seçili göreve kadar tamamlanmamış ya da güncel olmayan üretim görevlerini sırayla çalıştır "
          "(içe aktarma, yüzey ağı, hacim ağı)", "Ctrl+Shift+U", "update_to")
        A("task_revert", "Geri al ve düzenle", self.revert_task, "task.revert",
          "Seçili görevi yeniden düzenlemeye aç: durumu 'işlem bekliyor' olur, ona bağlı sonuçlar güncel değil "
          "diye işaretlenir. Önceki geçerli ağ dosyaları silinmez.", None, "revert")
        # window layout
        A("panel_left", "Sol panel (İş Akışı / Ağaç)", self._set_left_panel_visible, "view.panels",
          "Sol paneli (İş Akışı ve Ağaç sekmeleri) göster / gizle", "F9", "panel_left", checkable=True)
        A("panel_console", "Konsol", self._set_console_visible, "view.panels", "Konsolu göster / gizle", "F8",
          "panel_console", checkable=True)
        A("reset_layout", "Pencere düzenini sıfırla", self.reset_layout, "view.panels",
          "Panelleri göster ve ayırıcıları varsayılan konumlarına getir", None, "reset_layout")
        for key in ("panel_left", "panel_console"):
            self.act[key].blockSignals(True)
            self.act[key].setChecked(True)
            self.act[key].blockSignals(False)
        A("shortcuts", "Kısayollar", self._show_shortcuts, "help", "Klavye kısayolları listesi", "F1", "help")
        A("mouse_help", "Fare kullanımı", lambda: self._info("Fare kullanımı", MOUSE_HELP.replace("   ", "\n")), "help",
          "3B görünümde fare ve tuş kullanımı")
        A("about", "Hakkında", self._show_about, "help", f"{APP_NAME} hakkında")
        # ribbon icons of the actions created without one (drawn in pmgui/resources/mihad_icons/serit_simgeleri_uret.py)
        for key, name in (("new", "new"), ("saveas", "save_as"), ("browse", "geo_file"), ("convert", "convert"),
                          ("backend", "backend"), ("exit", "quit"), ("clear_sel", "clear_sel"), ("axes", "axes"),
                          ("hideface", "hide_face"), ("isolateface", "isolate_face"), ("showfaces", "show_faces"),
                          ("planar_merge", "planar"), ("report_quality", "report_quality"), ("fault", "fault"),
                          ("report_mesh", "report_mesh"), ("save_console", "save_console"), ("mouse_help", "mouse"),
                          ("about", "about")):
            self.act[key].setIcon(icons.icon(name))

    def _show_review20(self):
        try:
            from review20.src.gui import show
        except ImportError as exc:
            return self._error(f"Review20 yüklenemedi. {exc}")
        show(self)

    def _build_menus(self):
        mb = self.menuBar()
        mb.setObjectName("menubar")
        a = self.act
        m = mb.addMenu("&Dosya")
        for k in ("new", "open", "save", "saveas", None, "browse", "import", "convert", "backend", None, "screenshot",
                  None, "exit"):
            m.addSeparator() if k is None else m.addAction(a[k])
        m = mb.addMenu("&Ağ")
        a["review20"] = QtWidgets.QAction(a["quality"].icon(), "Review20 · Referans ağ…", self)
        a["review20"].setToolTip("Özgün Review19 ağını bellekte işle, incele veya yeni bir klasöre kaydet.")
        a["review20"].triggered.connect(self._show_review20)
        m.addAction(a["review20"])
        m.addSeparator()
        # commands that are not wired yet (check, quality, undo, revisions, bounds, quality report) keep their
        # actions and rules but are not offered in the menus / ribbon: a permanently grey command is only noise
        for k in ("surface", "volume", "cancel", None, "task0", "task1", "task2", "task3", "task5", None, "task_update",
                  "task_update_to", "task_revert", None, "clear_sel"):
            m.addSeparator() if k is None else m.addAction(a[k])
        m = mb.addMenu("&Görünüm")
        for k in ("fit", "iso"):
            m.addAction(a[k])
        sub = m.addMenu("Bakış yönü")
        for n in ("+X", "-X", "+Y", "-Y", "+Z", "-Z"):
            sub.addAction(a["view" + n])
        for k in ("prev", "next", None, "persp", "axes", None, "select", "box", None, "edges", "wire", "transp",
                  "planar_merge", "clip", None, "hide", "isolate", "showall", None, "hideface", "isolateface",
                  "showfaces", None, "panel_left", "panel_console", "reset_layout", None, "prefs"):
            m.addSeparator() if k is None else m.addAction(a[k])
        self._menu_view = m  # the ribbon's collapse action is added here once the ribbon exists
        m = mb.addMenu("&Rapor")
        for k in ("report_mesh", "save_console"):
            m.addSeparator() if k is None else m.addAction(a[k])
        m = mb.addMenu("&Yardım")
        for k in ("shortcuts", "mouse_help", None, "about"):
            m.addSeparator() if k is None else m.addAction(a[k])

    def _build_ribbon(self):
        """Tabbed ribbon (pmgui.ribbon): Proje, Ağ, Görünüm, Yardım. Every button is bound to an action of
        _make_actions, so rules (enabled state + reason tooltip) and shortcuts are shared with the menus."""
        sz = self.sz
        rb = RibbonBar(sz)
        a = self.act

        # ---- Proje
        pg = rb.add_page("Proje", "proje")
        g = pg.add_group("Proje")
        g.add_large(a["new"], "Yeni")
        g.add_large(a["open"], "Aç")
        g.add_large(a["save"], "Kaydet")
        g.add_large(a["saveas"], "Farklı\nKaydet")
        g = pg.add_group("Geometri")
        g.add_large(a["browse"], "Geometri\nSeç")
        g.add_large(a["import"], "İçe\nAktar")
        g.add_small(a["convert"], "SCDOC → STEP")
        g.add_small(a["backend"], "Arka uç programı")
        g = pg.add_group("Rapor")
        g.add_large(a["report_mesh"], "Ağ\nRaporu")
        g.add_small(a["save_console"], "Konsolu kaydet")
        g.add_small(a["screenshot"], "Ekran görüntüsü")
        g = pg.add_group("Görev")  # the tasks themselves are in the tree (Ctrl+1..7): no second list here
        g.add_small(a["task_update"], "Görevi güncelle")
        g.add_small(a["task_update_to"], "Buraya kadar güncelle")
        g.add_small(a["task_revert"], "Geri al ve düzenle")

        # ---- Ağ: the groups stand side by side in the order of use, as in the reference meshing layout
        # (generate, bounds, clipping plane, mouse function, display, examine)
        pg = rb.add_page("Ağ", "ag")
        g = pg.add_group("Üret")
        g.add_large(a["surface"], "Yüzey\nAğı")
        g.add_large(a["volume"], "Hacim\nAğı")
        g.add_large(a["cancel"], "İptal")
        g = pg.add_group("Kesit Düzlemi")
        self.clip_box = QtWidgets.QCheckBox("Kesit düzlemi")
        self.clip_box.setAccessibleName("Kesit düzlemi ekle")
        self.clip_flip = QtWidgets.QCheckBox("Ters çevir")
        self.clip_flip.setAccessibleName("Kesit yönünü ters çevir")
        self.clip_slider = QtWidgets.QSlider(Qt.Horizontal, minimum=0, maximum=100, value=50)
        self.clip_slider.setMinimumWidth(sz.em(8))
        self.clip_slider.setAccessibleName("Kesit konumu")
        self.clip_axis = _AxisChoice(["X", "Y", "Z"])
        self.clip_pos = QtWidgets.QLabel("50 %")
        self.clip_pos.setMinimumWidth(sz.char_w * 6)
        self.clip_slider.valueChanged.connect(lambda v: self.clip_pos.setText(f"{v} %"))
        bl, br = QtWidgets.QToolButton(text="◀"), QtWidgets.QToolButton(text="▶")
        for b, d in ((bl, -1), (br, 1)):
            b.setObjectName("ribbonButton")
            b.setAutoRaise(True)
            b.setFixedHeight(sz.control_h)
            b.setAutoRepeat(True)
            b.clicked.connect(lambda _=False, d=d: self.clip_slider.setValue(self.clip_slider.value() + d))
            b.setAccessibleName("Kesiti kaydır " + ("geri" if d < 0 else "ileri"))
        self.btn_clip_dec, self.btn_clip_inc = bl, br
        g.add(self.clip_box, 0, 0, 1, 2)
        g.add(self.clip_flip, 0, 2, 1, 2)
        g.add(bl, 1, 0)
        g.add(self.clip_slider, 1, 1, 1, 2)
        g.add(br, 1, 3)
        g.add(self.clip_pos, 1, 4)
        g.add(self.clip_axis, 2, 0, 1, 4)
        self._bind("clip.enable", self.clip_box, "Hacim ağını bir düzlemle kes: düzlemin bir tarafındaki hücreler "
                                                 "gösterilir (crinkle cut, hücreler bölünmez)")
        for w, tip in ((self.clip_flip, "Gösterilen tarafı değiştir"), (self.clip_slider, "Düzlemin konumu: sınır kutusunun %0-%100'ü"),
                       (bl, "Düzlemi %1 geri kaydır"), (br, "Düzlemi %1 ileri kaydır"),
                       (self.clip_axis, "Kesit düzleminin normali (X, Y veya Z)")):
            self._bind("clip.controls", w, tip)
        # clip changes are coalesced: one redraw per event-loop pass however fast the slider moves
        self.clip_box.toggled.connect(self._schedule_redraw)
        self.clip_box.toggled.connect(lambda *_: self._apply_rules())
        self.clip_axis.currentIndexChanged.connect(self._schedule_redraw)
        self.clip_slider.valueChanged.connect(self._schedule_redraw)
        self.clip_flip.toggled.connect(self._schedule_redraw)
        act = a["clip"]
        act.toggled.connect(self.clip_box.setChecked)
        self.clip_box.toggled.connect(act.setChecked)
        g = pg.add_group("Fare")
        g.add_small(a["select"], "Seç")
        g.add_small(a["box"], "Kutu yakınlaştırma")
        g.add_small(a["clear_sel"], "Seçimi temizle")
        g = pg.add_group("Gösterim")
        self.display_mode = QtWidgets.QComboBox()
        self.display_mode.addItems(["Geometri", "Yüzey ağı", "Hacim ağı"])
        self.display_mode.setAccessibleName("Gösterilen veri")
        self.display_mode.setToolTip("3B görünümde gösterilen veri ürünü: CAD geometrisi, üretilen yüzey ağı veya "
                                     "hacim ağı (dış yüzeyi / kesit)")
        self.display_mode.currentIndexChanged.connect(lambda *_: self._redraw())
        self.chk_edges = QtWidgets.QCheckBox("Ağ kenarları", checked=True)
        self.chk_edges.setAccessibleName("Ağ kenarlarını göster")
        self.chk_edges.toggled.connect(lambda on: self.viewer.set_edges(on and self._edges_allowed()))
        self.chk_wire = QtWidgets.QCheckBox("Tel kafes")
        self.chk_wire.setAccessibleName("Tel kafes gösterimi")
        self.chk_wire.toggled.connect(lambda on: self.viewer.set_wireframe(on))
        self.chk_transp = QtWidgets.QCheckBox("Saydam")
        self.chk_transp.setAccessibleName("Saydam gösterim")
        self.chk_transp.toggled.connect(lambda on: self.viewer.set_opacity(0.45 if on else 1.0))
        self.chk_boi = QtWidgets.QCheckBox("Etki gövdeleri", checked=True)
        self.chk_boi.setAccessibleName("Etki gövdelerini göster")
        self.chk_boi.toggled.connect(lambda on: self.viewer.set_boi_visible(on))
        for chk, key in ((self.chk_edges, "edges"), (self.chk_wire, "wire"), (self.chk_transp, "transp")):
            act = a[key]
            act.setChecked(chk.isChecked())
            act.toggled.connect(chk.setChecked)
            chk.toggled.connect(act.setChecked)
        # the ribbon shows these as icon buttons (bound to the actions); the check boxes stay as the state holders
        # that the rest of the window and the rules read, but are not placed anywhere
        a["boi"] = QtWidgets.QAction(icons.icon("show_faces"), "Etki gövdeleri", self, checkable=True, checked=True)
        a["boi"].setToolTip("Etki gövdeleri (Body of Influence) yarı saydam turuncu çizilir")
        a["boi"].toggled.connect(self.chk_boi.setChecked)
        self.chk_boi.toggled.connect(a["boi"].setChecked)
        for chk in (self.chk_edges, self.chk_wire, self.chk_transp, self.chk_boi):
            chk.setParent(rb)
            chk.setVisible(False)
        lab = QtWidgets.QLabel("Veri")
        lab.setBuddy(self.display_mode)
        g.add(lab, 0, 0)
        g.add(self.display_mode, 0, 1)
        for k, (key, label, chk) in enumerate((("edges", "Ağ kenarları", self.chk_edges), ("wire", "Tel kafes", self.chk_wire),
                                               ("transp", "Saydam", self.chk_transp), ("boi", "Etki gövdeleri", self.chk_boi))):
            b = g.add_action_cell(a[key], 1 + k // 2, k % 2, label)
            b.setAccessibleName(chk.accessibleName())  # the name the check box had: live MCP click targets keep working
        self._bind("disp.mode", self.display_mode)
        self._bind("disp.edges", self.chk_edges, "Ağ kenarlarını çiz (yüzey + kenar gösterimi)")
        self._bind("disp.wire", self.chk_wire, "Yalnız kenarları çiz (tel kafes / wireframe)")
        self._bind("disp.transparent", self.chk_transp, "Modeli yarı saydam çiz (opaklık 0.45)")
        self._bind("disp.boi", self.chk_boi, "Etki gövdeleri (Body of Influence) yarı saydam turuncu çizilir")
        g.add_large(a["planar_merge"], "Birleşik\nYüzler")
        g = pg.add_group("İncele")
        g.add_large(a["report_mesh"], "Ağ\nRaporu")
        g.add_large(a["review20"], "Review20")

        # ---- Görünüm
        pg = rb.add_page("Görünüm", "gorunum")
        g = pg.add_group("Kamera")
        g.add_large(a["fit"], "Sığdır")
        g.add_large(a["iso"], "İzometrik")
        for k, n in enumerate(("+X", "+Y", "+Z", "-X", "-Y", "-Z")):
            b = g.add_action_cell(a["view" + n], k % 3, k // 3)
            b.setMinimumWidth(max(sz.control_h + 6, b.sizeHint().width()))
        g.add_small(a["prev"], "Önceki")
        g.add_small(a["next"], "Sonraki")
        g.add_small(a["persp"], "Perspektif")
        g.add_small(a["axes"], "Eksen üçlüsü")
        g.add_small(a["screenshot"], "Görüntü")
        g.add_small(a["prefs"], "Tercihler")
        g = pg.add_group("Görünürlük")
        g.add_small(a["hide"], "Gizle")
        g.add_small(a["isolate"], "Yalnız seçili")
        g.add_small(a["showall"], "Tümünü göster")
        g.add_small(a["hideface"], "Yüzü gizle")
        g.add_small(a["isolateface"], "Yalnız seçili yüzler")
        g.add_small(a["showfaces"], "Tüm yüzler")
        g = pg.add_group("Pencere")
        g.add_large(a["panel_left"], "Sol\nPanel")
        g.add_large(a["panel_console"], "Konsol")
        g.add_small(a["reset_layout"], "Düzeni sıfırla")

        # ---- Yardım
        pg = rb.add_page("Yardım", "yardim")
        g = pg.add_group("Yardım")
        g.add_large(a["shortcuts"], "Kısayollar")
        g.add_large(a["mouse_help"], "Fare\nKullanımı")
        g.add_large(a["about"], "Hakkında")
        rb.collapsedChanged.connect(lambda *_: self.save_ribbon_state())
        rb.tabbar.currentChanged.connect(lambda *_: self.save_ribbon_state())
        return rb

    # --- left panel
    def _build_workflow_tab(self):
        sz = self.sz
        w = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(w)
        v.setContentsMargins(0, 4, 0, 0)
        v.setSpacing(4)
        top = QtWidgets.QHBoxLayout()
        top.setContentsMargins(4, 0, 4, 0)
        self.cb_workflow = QtWidgets.QComboBox()
        model = QtGui.QStandardItemModel(self.cb_workflow)
        it = QtGui.QStandardItem("Su Geçirmez Geometri (Watertight Geometry)")
        it.setToolTip("Kapalı, su geçirmez CAD katılarından iş akışı: içe aktarma, bölgeler, yüzey ağı, sınır tabakaları, "
                      "hacim ağı.")
        model.appendRow(it)
        it = QtGui.QStandardItem("Hataya Dayanıklı Ağ (Fault-tolerant) - desteklenmiyor")
        it.setEnabled(False)
        it.setToolTip(rules.FAULT_TOLERANT)
        model.appendRow(it)
        self.cb_workflow.setModel(model)
        self.cb_workflow.setCurrentIndex(0)
        self.cb_workflow.setAccessibleName("İş akışı türü")
        self.cb_workflow.setToolTip("İş akışı türü. Bu ürün Su Geçirmez Geometri (Watertight Geometry) akışını uygular; "
                                    "Hataya Dayanıklı Ağ desteklenmez.")
        # one usable workflow type: the selector (and the open / save buttons that repeated the ribbon) is not shown
        self.cb_workflow.setVisible(False)
        top.addWidget(self.cb_workflow, 1)
        v.addLayout(top)
        self.task_list = WorkflowTree(sz)
        self.task_list.currentRowChanged.connect(self._task_changed)
        self.task_list.childSelected.connect(self._task_child_selected)
        self.task_list.taskMenuRequested.connect(lambda _t, pos: self._task_menu().exec_(pos))
        self.task_list.setMinimumHeight(sz.em(7))
        # task panel: title, scrolled settings, action row pinned below (never scrolled away)
        panel = QtWidgets.QWidget()
        panel.setObjectName("taskPanel")
        pv = QtWidgets.QVBoxLayout(panel)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setSpacing(0)
        self.lbl_task_title = QtWidgets.QLabel("")
        self.lbl_task_title.setObjectName("taskTitle")
        self.lbl_task_title.setWordWrap(True)
        pv.addWidget(self.lbl_task_title)
        self.stack = QtWidgets.QStackedWidget()
        self.action_stack = QtWidgets.QStackedWidget()
        self._rows = []
        self._cancel_row_buttons = []
        self._next_buttons = {}  # task -> "next step" button of its action row
        self._step_notes = {}  # task -> state line at the top of its panel (what is defined, may it be skipped)
        builders = (self._panel_import, self._panel_zones, self._panel_periodic, self._panel_local,
                    self._panel_surface, self._panel_layers, self._panel_volume)
        for i, build in enumerate(builders):
            row = QtWidgets.QFrame()
            row.setObjectName("actionRow")
            rl = QtWidgets.QHBoxLayout(row)
            rl.setContentsMargins(sz.margin, sz.margin, sz.margin, sz.margin)
            rl.setSpacing(sz.spacing)
            self._rows.append(rl)
            page = QtWidgets.QWidget()
            page.setObjectName("taskPage")
            build(page)
            page.layout().setContentsMargins(sz.margin + 2, sz.margin, sz.margin + 2, sz.margin)
            rl.addStretch(1)
            # end of every action row: "next step" (an optional step that is not used reads "skip") and the task
            # menu (same commands as the tree's right click, among them "revert and edit")
            if i < len(builders) - 1:
                nb = QtWidgets.QPushButton("Sonraki ›")
                nb.setObjectName("nextStep")
                nb.setFlat(True)
                nb.setCursor(Qt.PointingHandCursor)
                nb.setAccessibleName("Sonraki adım")
                nb.clicked.connect(lambda _=False, t=i + 1: self._goto_task(t))
                rl.addWidget(nb)
                self._next_buttons[i] = nb
            for key, style in (("task_more", None),):
                b = QtWidgets.QToolButton()
                b.setObjectName("rowTool")
                b.setIconSize(QtCore.QSize(sz.icon, sz.icon))
                b.setFixedHeight(sz.control_h)
                if key == "task_more":
                    b.setIcon(icons.icon("more"))
                    b.setToolTip("Görev menüsü: güncelle, buraya kadar güncelle, geri al ve düzenle")
                    b.setAccessibleName("Görev menüsü")
                    b.setPopupMode(QtWidgets.QToolButton.InstantPopup)
                    b.setMenu(self._task_menu(b))
                else:
                    b.setDefaultAction(self.act[key])
                    b.setToolButtonStyle(style)
                b.setMinimumWidth(sz.control_h + (8 if key == "task_more" else 0))
                rl.addWidget(b)
            sc = QtWidgets.QScrollArea()
            sc.setObjectName("taskScroll")
            sc.setWidgetResizable(True)
            sc.setFrameShape(QtWidgets.QFrame.NoFrame)
            sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            sc.setWidget(page)
            self.stack.addWidget(sc)
            self.action_stack.addWidget(row)
        self.action_stack.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Fixed)
        self.action_stack.setFixedHeight(sz.control_h + 2 * sz.margin + 2)
        pv.addWidget(self.stack, 1)
        pv.addWidget(self.action_stack)
        self.split_left = QtWidgets.QSplitter(Qt.Vertical)
        self.split_left.setObjectName("splitLeft")
        self.split_left.addWidget(self.task_list)
        self.split_left.addWidget(panel)
        self.split_left.setCollapsible(0, False)
        self.split_left.setCollapsible(1, False)
        self.split_left.setStretchFactor(1, 1)
        panel.setMinimumHeight(self.action_stack.height() + sz.control_h * 3)
        v.addWidget(self.split_left, 1)
        return w

    def _task_menu(self, parent=None):
        """Menu of the selected workflow task (right click in the tree, "⋯" button of the action row)."""
        m = QtWidgets.QMenu(parent or self)
        m.setToolTipsVisible(True)
        for key in ("task_update", "task_update_to", None, "task_revert", None, "cancel"):
            m.addSeparator() if key is None else m.addAction(self.act[key])
        return m

    # --- workflow task commands (act on the task selected in the tree)
    #: task -> (rule key, method name) of its main action
    TASK_UPDATE = {T_IMPORT: ("file.import", "import_geometry"), T_ZONES: ("zones.assign", "assign_selection"),
                   T_PERIODIC: ("per.add", "add_periodic"), T_LOCAL: ("loc.add", "add_local"),
                   T_SURFACE: ("surface.run", "generate_surface"), T_LAYERS: ("layers.apply", "apply_layers"),
                   T_VOLUME: ("volume.run", "generate_volume")}
    CHAIN_TASKS = (T_IMPORT, T_SURFACE, T_VOLUME)  # tasks that run the backend, in workflow order

    def current_task(self):
        t = self.task_list.currentRow()
        return t if 0 <= t < len(TASKS) else -1

    def update_task(self, task=None):
        """Run the main action of a task (default: the selected one), exactly as its panel button does."""
        t = self.current_task() if task is None or task is False else task
        if t < 0:
            return
        rule, method = self.TASK_UPDATE[t]
        if t in (T_PERIODIC, T_LOCAL):  # entry lists: "update" would add the entry of the form a second time
            rule = "task.entries"
        ok, why = self.rule_table()[rule]
        if not ok:
            return self._error(f"{TASKS_TR[t]} güncellenemiyor: {why}")
        getattr(self, method)()

    def _chain_for(self, t):
        """Backend tasks to run, in order, to bring task t up to date (empty: nothing to do)."""
        if t < 0:
            return []
        out = []
        for k in self.CHAIN_TASKS:
            if k > t:
                break
            if k == T_IMPORT and self.faces and self.status[k] != "failed":
                continue  # geometry is loaded
            if self.status[k] != "done":
                out.append(k)
        return out

    def update_to_task(self, task=None):
        """Run every backend task up to the selected one that is not up to date, one after the other; the chain
        stops at the first task that fails or is cancelled."""
        t = self.current_task() if task is None or task is False else task
        chain = self._chain_for(t)
        if not chain or self.proc is not None:
            return
        self.log("Buraya kadar güncelle: " + ", ".join(TASKS_TR[k] for k in chain))
        self._chain = chain
        self._chain_step()

    def _chain_step(self):
        while self._chain and self.proc is None:
            t = self._chain.pop(0)
            rule, method = self.TASK_UPDATE[t]
            ok, why = self.rule_table()[rule]
            if not ok:
                self._chain = []
                return self._error(f"{TASKS_TR[t]} çalıştırılamadı: {why}")
            getattr(self, method)()
            if self.proc is None and self.status[t] != "done":  # did not start (invalid settings)
                self._chain = []

    def _chain_job_ended(self, job, ok):
        """A backend job ended: continue the 'update up to here' chain, or drop it after a failure / cancel."""
        if not self._chain:
            return
        t = job.get("task") if job else None
        if not ok or t is None or self.status[t] != "done":
            self.log("Buraya kadar güncelle durdu: kalan görevler çalıştırılmadı ("
                     + ", ".join(TASKS_TR[k] for k in self._chain) + ").")
            self._chain = []
            return
        QtCore.QTimer.singleShot(0, self._chain_step)

    def _can_revert(self, t):
        return t > T_IMPORT and self.status[t] in ("done", "stale", "failed")

    def revert_task(self, task=None):
        """Open a finished task for editing again: it is shown as waiting for action and the results depending on
        it are marked out of date. Result files of earlier valid runs are kept on disk."""
        t = self.current_task() if task is None or task is False else task
        if t < 0 or not self._can_revert(t) or self.proc is not None:
            return
        self._invalidate([t] + self._dependents(t))
        self.status[t] = "todo"
        self._fail_info.pop(t, None)
        self.log(f"Geri al ve düzenle: {TASKS_TR[t]} yeniden düzenlemeye açıldı; bağlı sonuçlar güncel değil.")
        if t in (T_SURFACE, T_VOLUME) and self.display_mode.currentIndex() == (1 if t == T_SURFACE else 2):
            self.display_mode.setCurrentIndex(0 if t == T_SURFACE or self.surf is None else 1)
        self._goto_task(t)
        self._refresh_tasks()

    def _row_button(self, task, text, slot, rule, tip, primary=False, name=None):
        b = QtWidgets.QPushButton(text)
        if primary:
            b.setObjectName("primary")
            b.setDefault(False)
        b.setAccessibleName(name or text)
        if slot is not None:
            b.clicked.connect(lambda _=False: slot())
        rl = self._rows[task]
        rl.insertWidget(rl.count(), b) if not primary else rl.insertWidget(0, b)
        self._bind(rule, b, tip)
        return b

    def _row_action(self, task, key, text):
        """Push button in a task's action row bound to an existing action (same rule, same slot)."""
        a = self.act[key]
        b = QtWidgets.QPushButton(text)
        b.setIcon(a.icon())
        b.setAccessibleName(text)
        b.clicked.connect(lambda _=False: a.trigger())
        self._rows[task].addWidget(b)
        rule = next(k for k, objs in self._rule_targets.items() if any(o is a for o, _ in objs))
        self._bind(rule, b, a.toolTip())
        return b

    def _build_outline_tab(self):
        sz = self.sz
        ow = QtWidgets.QWidget()
        ol = QtWidgets.QVBoxLayout(ow)
        ol.setContentsMargins(4, 4, 4, 4)
        row = QtWidgets.QHBoxLayout()
        for key, text in (("hide", "Gizle"), ("isolate", "Yalnız seçili"), ("showall", "Tümünü göster")):
            b = QtWidgets.QToolButton()
            b.setDefaultAction(self.act[key])
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setText(text)
            self.act[key].changed.connect(lambda b=b, t=text: b.setText(t))
            b.setIconSize(QtCore.QSize(sz.icon, sz.icon))
            row.addWidget(b)
        row.addStretch(1)
        ol.addLayout(row)
        self.outline = QtWidgets.QTreeWidget()
        self.outline.setObjectName("outline")
        self.outline.setHeaderLabels(["Bölge / yüz", "Tür", "Alan"])
        self.outline.setColumnWidth(0, sz.em(10))
        self.outline.setAccessibleName("Sınır bölgeleri ağacı")
        self.outline.setToolTip("Kutucuk: bölgeyi göster / gizle. Tıklama: bölgenin (veya yüzün) yüzlerini seç. "
                                "Sağ tık: bölge menüsü (tür, yeniden adlandır, sil).")
        self.outline.itemChanged.connect(self._outline_changed)
        self.outline.itemClicked.connect(self._outline_clicked)
        self.outline.currentItemChanged.connect(lambda *_: self._apply_rules())
        self.outline.setContextMenuPolicy(Qt.CustomContextMenu)
        self.outline.customContextMenuRequested.connect(self._outline_menu)
        ol.addWidget(self.outline, 1)
        return ow

    def _set_tab_order(self):
        """Keyboard focus order: workflow type, task tree, task settings, action row, 3D view, console."""
        chain = [self.cb_workflow, self.task_list, self.stack, self.action_stack, self.viewer.vtkw, self.console]
        for a, b in zip(chain, chain[1:]):
            QtWidgets.QWidget.setTabOrder(a, b)

    # --- persistent UI state
    def _restore_ui_state(self):
        qs = settings()
        geo = qs.value("ui/geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        for sp in (self.split_main, self.split_right, self.split_left):
            st = qs.value("ui/" + sp.objectName())
            if st is not None:
                sp.restoreState(st)
        pm = qs.value("ui/planarMerge")
        if pm is not None:
            self.act["planar_merge"].setChecked(str(pm).lower() not in ("false", "0"))
        tab = qs.value("ui/leftTab")
        if tab is not None:
            try:
                self.left_tabs.setCurrentIndex(int(tab))
            except (TypeError, ValueError):
                pass
        for key, name in (("panel_left", "ui/leftPanel"), ("panel_console", "ui/console")):
            self.act[key].setChecked(str(qs.value(name, "true")).lower() not in ("false", "0"))
        self._ribbon_restoring = True
        page = qs.value("ui/ribbonPage")
        # first start: the Ağ page (generate, clipping plane, mouse, display, examine) is the working page
        self.ribbon.set_current_page(str(page) if page is not None else "ag")
        self.ribbon.set_collapsed(str(qs.value("ui/ribbonCollapsed", "false")).lower() in ("true", "1"))
        self._ribbon_restoring = False

    def save_ribbon_state(self):
        """Current ribbon tab and collapsed state (kept between sessions)."""
        if getattr(self, "_ribbon_restoring", True):
            return
        qs = settings()
        page = self.ribbon.current_page()
        if page is not None:
            qs.setValue("ui/ribbonPage", page.name)
        qs.setValue("ui/ribbonCollapsed", self.ribbon.is_collapsed())

    def save_ui_state(self):
        qs = settings()
        qs.setValue("ui/geometry", self.saveGeometry())
        for sp in (self.split_main, self.split_right, self.split_left):
            qs.setValue("ui/" + sp.objectName(), sp.saveState())
        qs.setValue("ui/leftTab", self.left_tabs.currentIndex())
        qs.setValue("ui/planarMerge", self.act["planar_merge"].isChecked())
        qs.setValue("ui/leftPanel", self.act["panel_left"].isChecked())
        qs.setValue("ui/console", self.act["panel_console"].isChecked())
        qs.sync()

    def closeEvent(self, ev):
        self._closeEvent_inner(ev)
        if ev.isAccepted() and getattr(self, "_live", None) is not None:
            self._live_tick()
            self._live.close()
            self._live = None

    def _closeEvent_inner(self, ev):
        if job_watch is not None and isinstance(self.proc, job_watch.DetachedProc):
            if not self._close_detached():
                ev.ignore()
                return
        elif self.proc is not None:
            box = QtWidgets.QMessageBox(self)
            box.setIcon(QtWidgets.QMessageBox.Question)
            box.setWindowTitle(APP_NAME)
            box.setText("Bir arka uç işi çalışıyor. İş iptal edilip program kapatılsın mı?")
            yes = box.addButton("İptal et ve kapat", QtWidgets.QMessageBox.AcceptRole)
            box.addButton("Vazgeç", QtWidgets.QMessageBox.RejectRole)
            if not getattr(self, "_close_without_asking", False):
                box.exec_()
                if box.clickedButton() is not yes:
                    ev.ignore()
                    return
            self.cancel_job()
            if self.proc is not None:
                self.proc.waitForFinished(3000)
        self._walls_timer.stop()
        self._stop_walls()
        self.save_ui_state()
        if getattr(self, "_live_mcp", None) is not None:
            self._live_mcp.stop()
            self._live_mcp = None
        super().closeEvent(ev)

    # --- small widget helpers
    def _spin(self, val, lo=0.0, hi=1e9, dec=4, step=None, unit=None, tip=None, name=None):
        """Double spin box with the unit shown as suffix and the valid range in the tooltip.
        unit='len' follows the CAD length unit."""
        s = QtWidgets.QDoubleSpinBox()
        s.setDecimals(dec)
        s.setRange(lo, hi)
        s.setValue(val)
        s.setKeyboardTracking(False)
        if step:
            s.setSingleStep(step)
        s.setProperty("pmUnit", unit or "")
        s.setProperty("pmTip", tip or "")
        if name:
            s.setAccessibleName(name)
        if unit == "len":
            self._len_spins.append(s)
        self._spin_decorate(s)
        return s

    def _unit_text(self, unit):
        if unit == "len":
            return getattr(self, "state", {}).get("unit", "mm") if hasattr(self, "state") else "mm"
        return unit or ""

    def _spin_decorate(self, s):
        unit = self._unit_text(s.property("pmUnit"))
        if unit:
            s.setSuffix(" " + unit)
        lo, hi = s.minimum(), s.maximum()
        rng = f"Geçerli aralık: {lo:g} - {hi:g}" + (f" {unit}" if unit else "")
        tip = s.property("pmTip") or ""
        s.setToolTip((tip + "\n" if tip else "") + rng)

    def _mesher_changed(self):
        """Gmsh-only settings (tet algorithm, tet threads) are off while MiMesh is the mesher."""
        gm = self.cb_mesher.currentData() == "gmsh"
        for w in (self.cb_tet, self.sp_tet_threads, self.lbl_tet_threads_hint):
            w.setEnabled(gm)
        # the backend's own tools (--tessellate CAD view, --list) use the same kernel: with MiMesh no Gmsh at all
        os.environ["PM_MESHER"] = self.cb_mesher.currentData()

    def _int_spin(self, val, lo, hi, tip="", name=None, special=None, unit=""):
        s = QtWidgets.QSpinBox()
        s.setRange(lo, hi)
        if special:
            s.setSpecialValueText(special)
        s.setValue(val)
        if unit:
            s.setSuffix(" " + unit)
        s.setToolTip((tip + "\n" if tip else "") + f"Geçerli aralık: {lo} - {hi}")
        if name:
            s.setAccessibleName(name)
        return s

    @staticmethod
    def _title(layout, text, hint, detail=""):
        """One-line explanation under the task title (the title itself is shown above the settings, see
        lbl_task_title); the long explanation, if any, is its tooltip."""
        h = QtWidgets.QLabel(hint)
        h.setWordWrap(True)
        h.setObjectName("hint")
        if detail:
            h.setToolTip(detail)
        layout.addWidget(h)

    def _step_note(self, layout, task):
        """State line of a task panel: what is defined now and whether the step may be skipped (_refresh_tasks)."""
        lab = QtWidgets.QLabel("")
        lab.setObjectName("stepNote")
        lab.setWordWrap(True)
        layout.addWidget(lab)
        self._step_notes[task] = lab
        return lab

    def _vec_row(self, vals, dec=4, unit=None, name=""):
        w = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(2)
        spins = [self._spin(v, -1e9, 1e9, dec, unit=unit, name=f"{name} {c}") for v, c in zip(vals, "XYZ")]
        for s in spins:
            s.setMinimumWidth(self.sz.char_w * 7)
            h.addWidget(s)
        return w, spins

    @staticmethod
    def _form():
        f = QtWidgets.QFormLayout()
        f.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        f.setRowWrapPolicy(QtWidgets.QFormLayout.WrapLongRows)
        f.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        return f

    # --- task panels
    def _panel_import(self, w):
        v = QtWidgets.QVBoxLayout(w)
        self._title(v, "", "STEP veya SpaceClaim (.scdoc) dosyası seçin; akışkan hacmi katı (solid) olmalıdır.",
                    "STEP dosyası veya SpaceClaim belgesi (.scdoc) seçin; akışkan hacmi katı (solid) olmalıdır. "
                    "SCDOC'taki adlandırılmış seçimler (Named Selections) sınır bölgeleri olur. Sonraki görevlerdeki "
                    "boyutlar CAD dosyasının uzunluk birimindedir.")
        f = self._form()
        self.ed_geom = QtWidgets.QLineEdit()
        self.ed_geom.setAccessibleName("Geometri dosyası")
        self.ed_geom.setPlaceholderText("STEP (.step/.stp) veya SpaceClaim (.scdoc)")
        self.ed_geom.textChanged.connect(lambda *_: self._apply_rules())
        b = QtWidgets.QToolButton(text="Gözat...")
        b.setAccessibleName("Geometri dosyası seç")
        b.clicked.connect(self._browse_geometry)
        self._bind("file.browse", b, "Geometri dosyası seç")
        self.btn_browse_geom = b
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.ed_geom)
        row.addWidget(b)
        f.addRow("Dosya", row)
        self.cb_unit = QtWidgets.QComboBox()
        self.cb_unit.addItems([u for u, _ in UNITS])
        self.cb_unit.setAccessibleName("CAD uzunluk birimi")
        self.cb_unit.setToolTip("CAD dosyasındaki sayıların uzunluk birimi. SCDOC dosyaları her zaman mm olarak okunur.")
        self.cb_unit.currentTextChanged.connect(self._unit_changed)
        f.addRow("CAD uzunluk birimi", self.cb_unit)
        self.ed_workdir = QtWidgets.QLineEdit()
        self.ed_workdir.setPlaceholderText("varsayılan: geometri dosyasının yanında <dosya adı>_polyMesher")
        self.ed_workdir.setAccessibleName("Çalışma klasörü")
        f.addRow("Çalışma klasörü", self.ed_workdir)
        v.addLayout(f)
        self.lbl_geom = QtWidgets.QLabel("")
        self.lbl_geom.setWordWrap(True)
        self.lbl_geom.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(self.lbl_geom)
        self.lbl_regions = QtWidgets.QLabel("")  # above the panel: its contents are greyed while the box is not ticked
        self.lbl_regions.setWordWrap(True)
        self.lbl_regions.setVisible(False)
        v.addWidget(self.lbl_regions)
        self.regions_panel = RegionPanel()
        self.regions_panel.setVisible(False)
        self.regions_panel.suggest = self._suggest_regions
        self.regions_panel.changed.connect(self._regions_changed)
        self.regions_panel.visibilityChanged.connect(self._regions_visibility)
        self.regions_panel.wallPicked.connect(self._region_wall_picked)
        self.regions_panel.findRequested.connect(self._retry_walls)
        v.addWidget(self.regions_panel)
        v.addStretch(1)
        self.btn_import = self._row_button(T_IMPORT, "Geometriyi İçe Aktar", self.import_geometry, "file.import",
                                           "Geometriyi arka uçla yüzeylere ayır ve göster (Ctrl+I)", primary=True)
        self._cancel_row_buttons.append(self._row_action(T_IMPORT, "cancel", "İptal"))

    def _panel_zones(self, w):
        v = QtWidgets.QVBoxLayout(w)
        self._title(v, "", "3B görünümde yüz seçin, ad ve tür verip bölgeye atayın.",
                    "3B görünümde yüzlere tıklayın (Ctrl+tıklama seçime ekler) veya Ağaç sekmesinden seçin, sonra "
                    f"adlandırılmış bir bölgeye atayın. Atanmamış yüzler '{DEFAULT_ZONE}' duvar bölgesini oluşturur.")
        self._step_note(v, T_ZONES)
        self.lbl_sel = QtWidgets.QLabel("Seçili yüzler: yok")
        self.lbl_sel.setWordWrap(True)
        v.addWidget(self.lbl_sel)
        f = self._form()
        self.cb_zone_name = QtWidgets.QComboBox(editable=True)
        self.cb_zone_name.setAccessibleName("Bölge adı")
        self.cb_zone_name.setToolTip("Yeni bir ad yazın veya var olan bir bölgeyi seçin (boşluklar '_' olur).")
        self.cb_zone_type = QtWidgets.QComboBox()
        for t in ZONE_TYPES:
            self.cb_zone_type.addItem(ZONE_TYPE_TR[t], t)
        self.cb_zone_type.setAccessibleName("Bölge türü")
        f.addRow("Bölge adı", self.cb_zone_name)
        f.addRow("Bölge türü", self.cb_zone_type)
        v.addLayout(f)
        self.tbl_zones = QtWidgets.QTableWidget(0, 3)
        self.tbl_zones.setHorizontalHeaderLabels(["Bölge", "Tür", "Yüzler"])
        hh = self.tbl_zones.horizontalHeader()
        hh.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        hh.setStretchLastSection(True)
        self.tbl_zones.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.tbl_zones.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.tbl_zones.cellClicked.connect(self._zone_row_clicked)
        self.tbl_zones.itemSelectionChanged.connect(self._apply_rules)
        self.tbl_zones.setAccessibleName("Sınır bölgeleri tablosu")
        self.tbl_zones.setMinimumHeight(self.sz.em(6))
        v.addWidget(self.tbl_zones, 1)
        self._row_button(T_ZONES, "Bölgeye Ata", self.assign_selection, "zones.assign",
                         "Seçili yüzleri yukarıdaki ada ve türe sahip bölgeye ata", primary=True,
                         name="Seçimi bölgeye ata")
        self._row_button(T_ZONES, "Sil", self._delete_zone, "zones.delete",
                         "Tabloda seçili bölgeyi sil (yüzleri atanmamış duvar bölgesine döner)", name="Bölgeyi sil")

    PER_SHORT = "İki tarafın bölgelerini seçin; dönüşüm otomatik algılanır."
    PER_HINT = ("İsteğe bağlı. Uyumlu (conformal) periyodik çiftte iki tarafın yüzey ağı aynıdır; OpenFOAM'a yüz yüze "
                "eşlenen 'cyclic' yamalar olarak yazılır (Fluent'e periodic / shadow bölgeleri). Bu yüzden iki taraf, "
                "bölge 1'i bölge 2'ye taşıyan dönüşüm (bir eksen etrafında dönme veya öteleme) altında birbirinin tam "
                "kopyası olmalıdır. Bir tarafın yüzlerini 3B görünümde seçip düğmeleri kullanın veya var olan bölgeleri "
                "seçin; dönüşüm otomatik algılanır.")

    def _panel_periodic(self, w):
        v = QtWidgets.QVBoxLayout(w)
        self._title(v, "", self.PER_SHORT, self.PER_HINT)
        self._step_note(v, T_PERIODIC)
        self.lst_per = QtWidgets.QListWidget()  # right under the state line: what is defined is seen without scrolling
        self.lst_per.setAccessibleName("Periyodik çiftler")
        self.lst_per.setMaximumHeight(self.sz.em(5))
        self.lst_per.setVisible(False)
        v.addWidget(self.lst_per)
        f = self._form()
        self._per_form = f
        self.cb_per_a = QtWidgets.QComboBox()
        self.cb_per_b = QtWidgets.QComboBox()
        self.cb_per_a.setAccessibleName("Periyodik bölge 1")
        self.cb_per_b.setAccessibleName("Periyodik bölge 2")
        self.btn_per_a = QtWidgets.QPushButton("Seçimden")
        self.btn_per_b = QtWidgets.QPushButton("Seçimden")
        self.btn_per_a.setAccessibleName("Seçimi 1. taraf yap")
        self.btn_per_b.setAccessibleName("Seçimi 2. taraf yap")
        for b, side in ((self.btn_per_a, 1), (self.btn_per_b, 2)):
            self._bind("per.use", b, "3B görünümde seçili yüzlerden periodic_<k>%s (yama / patch) bölgesini oluşturur "
                                     "(veya günceller) ve burada seçer." % ("a" if side == 1 else "b"))
            b.clicked.connect(lambda _=False, sd=side: self.per_use_selection(sd))
        self.cb_per_kind = QtWidgets.QComboBox()
        self.cb_per_kind.addItem("dönel (rotational)", "rotational")
        self.cb_per_kind.addItem("öteleme (translational)", "translational")
        self.cb_per_kind.setAccessibleName("Periyodiklik türü")
        ow, self.sp_per_origin = self._vec_row((0, 0, 0), 6, "len", "Dönme merkezi")
        aw, self.sp_per_axis = self._vec_row((0, 0, 1), 6, None, "Dönme ekseni")
        self.sp_per_angle = self._spin(30, -360, 360, 6, unit="°", name="Açı")
        self.sp_per_n = self._int_spin(12, 0, 360, "Tam çemberdeki özdeş sektör sayısı: açı = 360 / N. Açı 360 / tamsayı "
                                       "değilse '-'.", "Sektör sayısı", "-")
        sw, self.sp_per_shift = self._vec_row((0, 0, 0), 6, "len", "Öteleme")
        for lab, cb, b in (("Bölge 1", self.cb_per_a, self.btn_per_a), ("Bölge 2", self.cb_per_b, self.btn_per_b)):
            roww = QtWidgets.QWidget()  # zone combo and "from the selection" on one row
            hl = QtWidgets.QHBoxLayout(roww)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(self.sz.spacing)
            hl.addWidget(cb, 1)
            hl.addWidget(b)
            f.addRow(lab, roww)
        f.addRow("Tür", self.cb_per_kind)
        f.addRow("Dönme merkezi", ow)
        f.addRow("Dönme ekseni", aw)
        f.addRow("Açı", self.sp_per_angle)
        f.addRow("Sektör sayısı N", self.sp_per_n)
        f.addRow("Öteleme", sw)
        v.addLayout(f)
        self.lbl_per_status = QtWidgets.QLabel("")
        self.lbl_per_status.setWordWrap(True)
        self.lbl_per_status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(self.lbl_per_status)
        v.addStretch(1)
        self.btn_per_add = self._row_button(T_PERIODIC, "Çifti Ekle", lambda: self.add_periodic(), "per.add",
                                            "Bölge 1 ile bölge 2'yi yukarıdaki dönüşümle periyodik çift olarak ekle "
                                            "(önce doğrulanır)", primary=True, name="Periyodik çifti ekle")
        self.btn_per_detect = self._row_button(T_PERIODIC, "Algıla", lambda: self.detect_periodic_pair(),
                                               "per.detect", "Bölge 1'i bölge 2'ye taşıyan dönmeyi veya ötelemeyi iki "
                                               "bölgenin CAD yüzeylerinden bulur (bölgeler seçilince kendiliğinden "
                                               "de çalışır).", name="Dönüşümü algıla")
        self._row_button(T_PERIODIC, "Kaldır", lambda: self._remove_from("periodics", self.lst_per), "per.remove",
                         "Listede seçili periyodik çifti kaldır", name="Çifti kaldır")
        self._per_timer = QtCore.QTimer(self, singleShot=True, interval=0)
        self._per_timer.timeout.connect(self._per_preview)
        self._per_auto_timer = QtCore.QTimer(self, singleShot=True, interval=0)
        self._per_auto_timer.timeout.connect(self._per_auto_detect)
        self.cb_per_a.currentTextChanged.connect(self._per_zones_changed)
        self.cb_per_b.currentTextChanged.connect(self._per_zones_changed)
        self.cb_per_kind.currentIndexChanged.connect(self._per_kind_edited)
        for sp in self.sp_per_origin + self.sp_per_axis + self.sp_per_shift:
            sp.valueChanged.connect(self._per_field_edited)
        self.sp_per_angle.valueChanged.connect(self._per_angle_edited)
        self.sp_per_n.valueChanged.connect(self._per_n_edited)
        self.lst_per.currentRowChanged.connect(self._per_list_selected)
        self.lst_per.currentRowChanged.connect(lambda *_: self._apply_rules())
        self._per_kind_visibility()

    BOI_TIP = ("Etki gövdesi (Body of Influence, BOI): BOI katısının kendisi ağlanmaz. İçinde hücre boyutu en çok hedef "
               "boyut olur; dışında boyut genel büyüme oranıyla artar. BOI, geometriyle aynı koordinat sisteminde ve "
               "aynı uzunluk biriminde olmalıdır.")
    # rows of the local-sizing form
    _R_ZONE, _R_BODY, _R_SRC, _R_FILE, _R_LO, _R_HI, _R_SIZE = 1, 2, 3, 4, 5, 6, 7

    def _panel_local(self, w):
        v = QtWidgets.QVBoxLayout(w)
        self._title(v, "", "Bir bölgede, gövdede veya etki gövdesinde (BOI) daha küçük hedef boyut.",
                    "İsteğe bağlı. Bir bölgenin yüzlerinde, bir katı gövdenin içinde veya bir etki gövdesinin (BOI) "
                    "içinde inceltme: STEP/SCDOC dosyasından bir CAD katısı, içe aktarılan geometrinin bir katısı "
                    "ya da bir kutu. BOI katısı ağlanmaz; içindeki hücreler en çok hedef boyutta olur, dışında boyut "
                    "genel büyüme oranıyla artar.")
        self._step_note(v, T_LOCAL)
        self.lst_loc = QtWidgets.QListWidget()  # right under the state line; hidden while empty
        self.lst_loc.setAccessibleName("Yerel boyut girdileri")
        self.lst_loc.setMaximumHeight(self.sz.em(6))
        self.lst_loc.setVisible(False)
        v.addWidget(self.lst_loc)
        f = self._form()
        self.cb_loc_kind = QtWidgets.QComboBox()
        self.cb_loc_kind.addItems(["Yüz boyutu (Face Size)", "Gövde boyutu (Body Size)", "Etki gövdesi (Body Of Influence)"])
        self.cb_loc_kind.setAccessibleName("Boyut kontrol türü")
        self.cb_loc_zone = QtWidgets.QComboBox()
        self.cb_loc_zone.setAccessibleName("Bölge")
        self.cb_loc_body = QtWidgets.QComboBox()
        self.cb_loc_body.setAccessibleName("Gövde")
        self.cb_boi_src = QtWidgets.QComboBox()
        self.cb_boi_src.addItem("CAD dosyası (STEP / SCDOC)", "file")
        self.cb_boi_src.addItem("İçe aktarılan geometrinin bir gövdesi", "volume")
        self.cb_boi_src.addItem("Kutu", "box")
        self.cb_boi_src.setToolTip(self.BOI_TIP)
        self.cb_boi_src.setAccessibleName("BOI kaynağı")
        self.ed_boi_file = QtWidgets.QLineEdit()
        self.ed_boi_file.setPlaceholderText("BOI katısının STEP veya SpaceClaim dosyası")
        self.ed_boi_file.setToolTip(self.BOI_TIP)
        self.ed_boi_file.setAccessibleName("BOI dosyası")
        bb = QtWidgets.QToolButton(text="Gözat...")
        bb.setToolTip("BOI dosyası seç")
        bb.setAccessibleName("BOI dosyası seç")
        bb.clicked.connect(self._browse_boi)
        self.w_boi_file = QtWidgets.QWidget()
        fl = QtWidgets.QHBoxLayout(self.w_boi_file)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.addWidget(self.ed_boi_file)
        fl.addWidget(bb)
        lw, self.sp_boi_lo = self._vec_row((0, 0, 0), 4, "len", "BOI kutusu en küçük")
        hw, self.sp_boi_hi = self._vec_row((1, 1, 1), 4, "len", "BOI kutusu en büyük")
        self.sp_loc_size = self._spin(1.0, 1e-9, 1e9, 5, unit="len", name="Hedef ağ boyutu",
                                      tip="Bu bölgede / gövdede izin verilen en büyük eleman boyutu.")
        f.addRow("Boyut kontrol türü", self.cb_loc_kind)
        f.addRow("Bölge", self.cb_loc_zone)
        f.addRow("Gövde", self.cb_loc_body)
        f.addRow("BOI kaynağı", self.cb_boi_src)
        f.addRow("BOI dosyası", self.w_boi_file)
        f.addRow("BOI kutusu en küçük", lw)
        f.addRow("BOI kutusu en büyük", hw)
        f.addRow("Hedef ağ boyutu", self.sp_loc_size)
        v.addLayout(f)
        self._loc_form = f
        # (label, field) of every row: a hidden form row still takes its spacing, so _loc_kind_changed keeps only
        # the rows of the chosen kind in the layout
        self._loc_rows = [(f.itemAt(r, QtWidgets.QFormLayout.LabelRole).widget(),
                           f.itemAt(r, QtWidgets.QFormLayout.FieldRole).widget()) for r in range(f.rowCount())]
        self.lbl_boi_hint = QtWidgets.QLabel("")
        self.lbl_boi_hint.setWordWrap(True)
        self.lbl_boi_hint.setObjectName("hint")
        v.addWidget(self.lbl_boi_hint)
        self.cb_loc_kind.currentIndexChanged.connect(self._loc_kind_changed)
        self.cb_boi_src.currentIndexChanged.connect(self._loc_kind_changed)
        self.lst_loc.currentRowChanged.connect(lambda *_: self._apply_rules())
        v.addStretch(1)
        self.btn_add_local = self._row_button(T_LOCAL, "Boyut Ekle", lambda: self.add_local(), "loc.add",
                                              "Yukarıdaki yerel boyut kontrolünü ekle", primary=True,
                                              name="Yerel boyut ekle")
        self._row_button(T_LOCAL, "Kaldır", lambda: self._remove_from("local", self.lst_loc), "loc.remove",
                         "Listede seçili yerel boyut girdisini kaldır", name="Seçili yerel boyutu kaldır")
        self._loc_kind_changed()

    def _panel_surface(self, w):
        v = QtWidgets.QVBoxLayout(w)
        self._title(v, "", "Genel boyut sınırları ve eğrilik inceltmesi.",
                    "Eğrilik inceltmeli genel boyut sınırları. Uzunluk büyüme oranı, hedef hücre uzunluğunun "
                    "sınırdan uzaklaştıkça ne kadar hızlı büyüyebileceğini sınırlar (hacim oranı veya katman "
                    "kalınlık büyümesi değildir).")
        f = self._form()
        self.sp_min = self._spin(0, 0, 1e9, 7, unit="len", name="Minimum boyut",
                                 tip="En küçük yüzey elemanı boyutu (eğrilik inceltmesinin alt sınırı). 0 = tanımsız.")
        self.sp_max = self._spin(0, 0, 1e9, 7, unit="len", name="Maksimum boyut", tip="En büyük yüzey elemanı boyutu.")
        self.sp_growth = self._spin(1.2, 1.0, 3, 3, 0.05, name=run_settings.LABEL_GROWTH_LENGTH,
                                    tip=run_settings.TIP_GROWTH_LENGTH)
        self.sp_curv = self._spin(18, 2, 90, 2, 1, unit="°", name="Eğrilik normal açısı",
                                  tip="Bir elemanın kapsayabileceği en büyük yüzey normali dönüşü.")
        f.addRow("Minimum boyut", self.sp_min)
        f.addRow("Maksimum boyut", self.sp_max)
        f.addRow(run_settings.LABEL_GROWTH_LENGTH, self.sp_growth)
        f.addRow("Eğrilik normal açısı", self.sp_curv)
        self.cb_face_sizing = QtWidgets.QComboBox()
        self.cb_face_sizing.addItems(list(run_settings.FACE_SIZINGS))
        self.cb_face_sizing.setAccessibleName("Yüz boyutlandırma")
        self._face_tip = ("auto: eğri yüzlerde yüz başına bir boyut, düz yüzlerde kenarlardan içeri "
                          "kademeli.\nuniform: CAD yüzü başına bir boyut.\ngraded: tüm yüzlerde eğrilik "
                          "kademeli boyut.\n" + run_settings.TIPS["faceSizing local"])
        self.cb_face_sizing.setToolTip(self._face_tip)
        self.sp_face_ratio = self._spin(1.5, 1.0, 10, 2, 0.1, name="Yüzler arası boyut oranı",
                                        tip="Komşu CAD yüzlerinin boyutları arasındaki en büyük oran.")
        f.addRow("Yüz boyutlandırma", self.cb_face_sizing)
        self.lbl_face_hint = QtWidgets.QLabel("")
        self.lbl_face_hint.setObjectName("hint")
        self.lbl_face_hint.setWordWrap(True)
        f.addRow("", self.lbl_face_hint)
        f.addRow("Yüzler arası boyut oranı", self.sp_face_ratio)
        self.cb_face_sizing.currentIndexChanged.connect(self._face_sizing_changed)
        self._face_sizing_changed()
        v.addLayout(f)
        # rarely used surface size options: collapsed group (all default = nothing written to the cfg)
        self.grp_surf_adv = Collapsible("Gelişmiş: yüzey boyut alanı",
                                        "Yerel eğrilik, yüz içi büyüme, yakınlık, dar yüz, özellik kenarı ve yüzey "
                                        "iyileştirme. Hepsi varsayılanda kapalıdır; dokunulmazsa cfg'ye hiçbir şey yazılmaz.",
                                        "Varsayılan değerlerde bu bölüm cfg'ye bir şey yazmaz; ağ eskisiyle aynıdır.")
        fa = self.grp_surf_adv.form
        T = run_settings.TIPS
        self.chk_surf_curv = QtWidgets.QCheckBox("Yerel eğrilik (surfaceCurvature)")
        self.chk_surf_curv.setToolTip(T["surfaceCurvature"])
        self.cb_surf_growth = QtWidgets.QComboBox()
        self.cb_surf_growth.addItem("uzunluk büyüme oranıyla aynı", "default")
        self.cb_surf_growth.addItem("değer gir", "value")
        self.cb_surf_growth.addItem("sınırsız (off)", "off")
        self.cb_surf_growth.setAccessibleName("Yüz içi büyüme")
        self.cb_surf_growth.setToolTip(T["surfaceGrowth"])
        self.sp_surf_growth = self._spin(1.2, 1.0, 3, 3, 0.05, name="Yüz içi büyüme oranı", tip=T["surfaceGrowth"])
        self.sp_gap_cells = self._int_spin(0, 0, 100, T["gapCells"], "Aralık boyunca hücre sayısı", special="kapalı")
        self.lst_gap = QtWidgets.QListWidget()
        self.lst_gap.setMaximumHeight(self.sz.em(5))
        self.lst_gap.setAccessibleName("Yakınlık uygulanacak duvar yamaları")
        self.lst_gap.setToolTip(T["gapPatches"])
        self.sp_gap_angle = self._spin(45, 1, 89, 1, 5, unit="°", name="Karşı duvar açısı", tip=T["gapAngle"])
        self.sp_narrow = self._int_spin(0, 0, 100, T["narrowFaceCells"], "Dar yüz hücre sayısı", special="kapalı")
        self.sp_narrow_spread = self._int_spin(0, 0, 100, T["narrowFaceSpread"], "Dar yüz boyutunun yayılma hücresi",
                                               special="kapalı")
        self.cb_feature = QtWidgets.QComboBox()
        self.cb_feature.addItem("BL kapağında (varsayılan)", "cap")
        self.cb_feature.addItem("duvar yüzeyinde (wall)", "wall")
        self.cb_feature.addItem("kapak + duvarda keskin (union)", "union")
        self.cb_feature.setAccessibleName("Özellik kenarı kararı")
        self.cb_feature.setToolTip(T["featureEdges"])
        self.chk_cad_features = QtWidgets.QCheckBox("CAD yüz sınırı özellik kenarı (cadFeatures)")
        self.chk_cad_features.setChecked(True)
        self.chk_cad_features.setToolTip(T["cadFeatures"])
        self.chk_cad_features.setAccessibleName("CAD yüz sınırı özellik kenarı")
        self.chk_surf_improve = QtWidgets.QCheckBox("Yüzey iyileştirme (surfaceImprove)")
        self.chk_surf_improve.setToolTip(T["surfaceImprove"])
        self.chk_boi_below = QtWidgets.QCheckBox("BOI boyutu minSize altına inebilir (boiBelowMinSize)")
        self.chk_boi_below.setToolTip(T["boiBelowMinSize"])
        self.chk_boi_below.setAccessibleName("BOI boyutu minSize altına inebilir")
        row = QtWidgets.QWidget()
        rh = QtWidgets.QHBoxLayout(row)
        rh.setContentsMargins(0, 0, 0, 0)
        rh.addWidget(self.cb_surf_growth, 1)
        rh.addWidget(self.sp_surf_growth)
        fa.addRow(self.chk_surf_curv)
        self._add_opt_row(fa, "Yüz içi büyüme", row, self.cb_surf_growth, self.sp_surf_growth)
        self._add_opt_row(fa, "Aralık hücresi (gapCells)", self.sp_gap_cells, self.sp_gap_cells)
        self._add_opt_row(fa, "gapCells yamaları", self.lst_gap, self.lst_gap)
        self._add_opt_row(fa, "Karşı duvar açısı", self.sp_gap_angle, self.sp_gap_angle)
        self._add_opt_row(fa, "Dar yüz hücresi (narrowFaceCells)", self.sp_narrow, self.sp_narrow)
        self._add_opt_row(fa, "Dar yüz yayılması (narrowFaceSpread)", self.sp_narrow_spread, self.sp_narrow_spread)
        self._add_opt_row(fa, "Özellik kenarı kararı", self.cb_feature, self.cb_feature)
        fa.addRow(self.chk_cad_features)
        fa.addRow(self.chk_surf_improve)
        fa.addRow(self.chk_boi_below)
        fa.addRow(hint_label("Sınırlar: gapCells şu an dar aralıklı vakalarda BL aralık payıyla kötü etkileşir; "
                             "faceSizing local yüzey boyutunu ve dolayısıyla en-boy oranı modunda BL ilk yüksekliğini "
                             "değiştirir (surfaceGrowth / gapCells ile birlikte kullanın). Ayrıntı: ipuçları."))
        v.addWidget(self.grp_surf_adv)
        self.lbl_surf = QtWidgets.QLabel("")
        self.lbl_surf.setWordWrap(True)
        v.addWidget(self.lbl_surf)
        self.surf_summary = SurfSummary()
        v.addWidget(self.surf_summary)
        v.addStretch(1)
        self.btn_surface = self._row_button(T_SURFACE, "Yüzey Ağını Üret", self.generate_surface, "surface.run",
                                            "Yüzey ağını arka uçla üret (F5)", primary=True)
        self._cancel_row_buttons.append(self._row_action(T_SURFACE, "cancel", "İptal"))

    def _add_opt_row(self, form, label, field, *controls):
        """Form row of an option that the backend may ignore: ``controls`` are enabled / disabled together by
        _options_changed and keep their normal tooltip (the reason is appended while disabled)."""
        lab = QtWidgets.QLabel(label)
        form.addRow(lab, field)
        for c in controls:
            self._opt_labels[c] = lab
        return lab

    def _panel_layers(self, w):
        v = QtWidgets.QVBoxLayout(w)
        self._title(v, "", "Duvar bölgelerinden büyütülen prizma katmanları.",
                    "Duvar bölgelerinden büyütülen çokgen prizma katmanları. Hiçbir bölge işaretli değilse "
                    "katmanlar tüm duvar bölgelerinde büyütülür.")
        self._step_note(v, T_LAYERS)
        self.grp_layers = QtWidgets.QGroupBox("Sınır tabakası ekle (Boundary Layer)")
        self.grp_layers.setCheckable(True)
        self.grp_layers.setAccessibleName("Sınır tabakası ekle")
        f = self._form()
        self._bl_form = f
        self.grp_layers.setLayout(f)
        self.cb_bl_algo = QtWidgets.QComboBox()
        self.cb_bl_algo.addItem("BL-önce (önerilen)", "first")
        self.cb_bl_algo.addItem("eski yöntem (poly ağından sonra)", "legacy")
        self.cb_bl_algo.setAccessibleName("Katman yöntemi")
        self.cb_bl_algo.setToolTip("BL-önce: prizma sütunları yüzey ağından, çekirdek tetlerinden ÖNCE üretilir; "
                                   "çekirdek katmanların bıraktığı hacmi doldurur.\neski yöntem: katmanlar bitmiş "
                                   "çokyüzlü ağa sonradan eklenir (karşılaştırma için; periyodik sınırlarla katman "
                                   "için gerekli). En-boy oranı modu yoktur.")
        self.lbl_bl_notice = QtWidgets.QLabel("")
        self.lbl_bl_notice.setWordWrap(True)
        self.lbl_bl_notice.setObjectName("noticeWarn")
        self.lbl_bl_notice.setVisible(False)
        self.cb_bl_mode = QtWidgets.QComboBox()
        self.cb_bl_mode.addItem("geçiş oranı (transition)", "transition")
        self.cb_bl_mode.addItem("en-boy oranı (aspect ratio)", "aspectRatio")
        self.cb_bl_mode.addItem("ilk yükseklik", "firstHeight")
        self.cb_bl_mode.addItem("ilk yükseklik: hücre boyuna oran", "firstHeightRel")
        self.cb_bl_mode.addItem("son katman oranı (Fluent last-ratio)", "lastRatio")
        self.cb_bl_mode.setCurrentIndex(self.cb_bl_mode.findData("firstHeightRel"))  # default: constant h1 + N
        self.cb_bl_mode.setAccessibleName("Kalınlık modu")
        self.cb_bl_mode.setToolTip("Katman yüksekliklerinin nasıl belirlendiği. h_i = h1 · r^(i-1), toplam "
                                   "T = h1 (r^N - 1)/(r - 1).")
        self.sp_bl_n = self._int_spin(4, 1, 50, "Prizma katmanı sayısı N.", "Katman sayısı")
        self.sp_bl_growth = self._spin(1.2, 1.0001, 3, 3, 0.05, name=run_settings.LABEL_GROWTH_LAYER,
                                       tip=run_settings.TIP_GROWTH_LAYER + "\n(r ≥ 1; küçülen profil desteklenmez.)")
        self.sp_bl_trans = self._spin(0.272, 0.01, 1, 3, 0.01, name="Geçiş oranı",
                                      tip="Son katman yüksekliği = geçiş oranı × yerel taban ölçüsü L_b; "
                                          "h1 = oran · L_b / r^(N-1).")
        self.sp_bl_ar = self._spin(5.0, 0.01, 1e6, 6, 0.5, name="En-boy oranı",
                                   tip="İlk katman yüksekliği h1 = L_b / A1. L_b: duvar düğümünün komşu düğümlerine "
                                       "ortalama uzaklığı (yerel taban ölçüsü). Yalnız BL-önce yönteminde.")
        self.sp_bl_first = self._spin(0.1, 1e-9, 1e9, 6, unit="len", name="İlk yükseklik",
                                      tip="Duvardaki ilk katmanın yüksekliği h1 (her yerde aynı).")
        self.sp_bl_first_rel = self._spin(0.05, 1e-7, 10, 7, 0.001, name="İlk yükseklik / hücre boyu",
                                          tip="h1 = oran × duvar hücre boyu (katmanlı duvarlardaki yerel taban ölçüsü "
                                              "L_b'nin medyanı). Tek bir değer hesaplanır, h1 tüm yüzeyde aynıdır. "
                                              "Yalnız BL-önce yönteminde.")
        # last-ratio needs two values: its own pair of fields (the state keys firstHeight / transition are shared)
        self.sp_bl_lr_first = self._spin(0.01, 1e-9, 1e9, 6, unit="len", name="Son katman oranı: ilk yükseklik",
                                         tip="Duvardaki ilk katmanın yüksekliği h1, her yerde aynı (sabit y+).")
        self.sp_bl_lr_trans = self._spin(0.272, 0.01, 1, 3, 0.01, name="Son katman oranı: geçiş oranı",
                                         tip="Son katman = oran × L_b. Büyüme oranı her sütunda "
                                             "r = (son / h1)^(1/(N-1)) olarak hesaplanır (r ≥ 1).")
        self.box_bl_lr = QtWidgets.QWidget()
        _lr = QtWidgets.QHBoxLayout(self.box_bl_lr)
        _lr.setContentsMargins(0, 0, 0, 0)
        _lr.addWidget(QtWidgets.QLabel("h1"))
        _lr.addWidget(self.sp_bl_lr_first, 1)
        _lr.addWidget(QtWidgets.QLabel("oran"))
        _lr.addWidget(self.sp_bl_lr_trans, 1)
        self.cb_bl_thick = QtWidgets.QComboBox()
        self.cb_bl_thick.addItem("yerel (düğüm başına)", "local")
        self.cb_bl_thick.addItem("yüz başına", "face")
        self.cb_bl_thick.setAccessibleName("Taban ölçüsü")
        self.cb_bl_thick.setProperty("pmTip", "yerel: L_b her duvar düğümünde komşu düğümlere ortalama uzaklıktır.\n"
                                              "yüz başına: L_b düğümün CAD yüzündeki L_b medyanıdır (yüz başına daha "
                                              "düzgün kalınlık).")
        self.cb_bl_thick.setToolTip(self.cb_bl_thick.property("pmTip"))
        self.lbl_bl_mode_hint = QtWidgets.QLabel("")
        self.lbl_bl_mode_hint.setObjectName("hint")
        self.lbl_bl_mode_hint.setWordWrap(True)
        f.addRow("Yöntem", self.cb_bl_algo)
        f.addRow(self.lbl_bl_notice)
        f.addRow("Kalınlık modu", self.cb_bl_mode)
        f.addRow("", self.lbl_bl_mode_hint)
        f.addRow("Katman sayısı", self.sp_bl_n)
        f.addRow(run_settings.LABEL_GROWTH_LAYER, self.sp_bl_growth)
        # value of the chosen thickness mode: one row whose label and field follow the mode
        self._bl_value_widgets = {"transition": ("Geçiş oranı", self.sp_bl_trans),
                                  "aspectRatio": ("En-boy oranı (A1)", self.sp_bl_ar),
                                  "firstHeight": ("İlk yükseklik", self.sp_bl_first),
                                  "firstHeightRel": ("İlk yükseklik / hücre boyu", self.sp_bl_first_rel),
                                  "lastRatio": ("İlk yükseklik / geçiş", self.box_bl_lr)}
        self.stk_bl_value = QtWidgets.QStackedWidget()
        for _label, wdg in self._bl_value_widgets.values():
            self.stk_bl_value.addWidget(wdg)
        self.stk_bl_value.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Fixed)
        self.lbl_bl_value = QtWidgets.QLabel("Geçiş oranı")
        f.addRow(self.lbl_bl_value, self.stk_bl_value)
        f.addRow("Taban ölçüsü", self.cb_bl_thick)
        self.chk_bl_const = QtWidgets.QCheckBox("Sabit h1 ve sabit katman sayısı")
        self.chk_bl_const.setChecked(True)
        self.chk_bl_const.setToolTip("layerConstant: ilk katman yüksekliği h1 tüm yüzeyde aynı kalır ve her duvar "
                                     "düğümünde N katman bulunur (firar kenarı, kanat-gövde birleşimi, dar aralık "
                                     "dahil). Yalnız sütunun büyüme oranı değişir; N × h1 bile sığmayan yerde "
                                     "katmanlar eşit sıkıştırılır ve kayda yazılır. Tek istisna keskin iç köşedir: "
                                     "orada üst katmanlar düşer (Gelişmiş: Keskin köşede de katman düşürme).\n"
                                     "Kalınlık modu: ilk yükseklik, hücre boyuna oran veya son katman oranı.")
        self.sp_bl_const_last = self._spin(0.4, 0.0, 1.0, 3, 0.05, name="Son katman / hücre boyu",
                                           tip="Sabit katman sayısında son katman ≈ oran × L_b olacak biçimde büyüme "
                                               "oranı her sütunda hesaplanır: r = (oran·L_b / h1)^(1/(N-1)). 0: "
                                               "her yerde Büyüme oranı alanı. Son katman oranı modunda o modun oranı "
                                               "kullanılır.")
        self.sp_bl_const_rmax = self._spin(1.5, 0.0, 3.0, 3, 0.05, name="En büyük büyüme oranı",
                                           tip="Sütun başına hesaplanan büyüme oranının üst sınırı (0: sınır yok).")
        self.box_bl_const = QtWidgets.QWidget()
        _cl = QtWidgets.QHBoxLayout(self.box_bl_const)
        _cl.setContentsMargins(0, 0, 0, 0)
        _cl.addWidget(QtWidgets.QLabel("son katman / L_b"))
        _cl.addWidget(self.sp_bl_const_last, 1)
        _cl.addWidget(QtWidgets.QLabel("en büyük r"))
        _cl.addWidget(self.sp_bl_const_rmax, 1)
        f.addRow(self.chk_bl_const)
        f.addRow("", self.box_bl_const)
        self.btn_bl_yplus = QtWidgets.QPushButton("y+ hesabı ve denetimi…")
        self.btn_bl_yplus.setToolTip("Hedef y+ için ilk katman yüksekliğini ve katman sayısını hesaplar; biten ağda ya da "
                                     "çözümde gerçek h1 ve y+ değerlerini duvar duvar gösterir (EWT için y+ ≈ 1).")
        self.btn_bl_yplus.setAccessibleName("y+ hesabı ve denetimi")
        self.btn_bl_yplus.clicked.connect(self._yplus_dialog)
        f.addRow("", self.btn_bl_yplus)
        self.chk_bl_const.toggled.connect(lambda *_: self._bl_method_changed())
        self.sp_bl_const_last.valueChanged.connect(lambda *_: self._bl_method_changed())
        self.lst_bl_zones = QtWidgets.QListWidget()
        self.lst_bl_zones.setMaximumHeight(self.sz.em(9))
        self.lst_bl_zones.setAccessibleName("Katman büyütülecek duvar bölgeleri")
        f.addRow("Büyütülecek bölgeler", self.lst_bl_zones)
        # rarely used options: collapsed "Gelişmiş" section
        self.btn_bl_adv = QtWidgets.QToolButton()
        self.btn_bl_adv.setText("Gelişmiş")
        self.btn_bl_adv.setCheckable(True)
        self.btn_bl_adv.setChecked(False)
        self.btn_bl_adv.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.btn_bl_adv.setArrowType(Qt.RightArrow)
        self.btn_bl_adv.setAccessibleName("Gelişmiş katman ayarlarını göster")
        self.btn_bl_adv.setToolTip("Seyrek kullanılan katman ayarlarını göster / gizle.")
        self.box_bl_adv = QtWidgets.QWidget()
        fa = self._form()
        fa.setContentsMargins(self.sz.em(1), 0, 0, 0)
        self.box_bl_adv.setLayout(fa)
        self.chk_bl_keep = QtWidgets.QCheckBox("İlk yüksekliği koru")
        self.chk_bl_keep.setToolTip("layerKeepFirstHeight: dar aralıklarda ilk katman yüksekliği küçültülmez. "
                                    "Varsayılan: kapalı.")
        self.cb_bl_keep_mode = QtWidgets.QComboBox()
        self.cb_bl_keep_mode.addItem("büyümeyi azalt (Fluent benzeri)", "grow")
        self.cb_bl_keep_mode.addItem("üst katmanları sıkıştır", "on")
        self.cb_bl_keep_mode.setAccessibleName("İlk yüksekliği koruma biçimi")
        self.cb_bl_keep_mode.setToolTip("büyümeyi azalt (grow): h1 sabit, sütunun büyüme oranı 1'e kadar düşürülür, "
                                        "yine sığmazsa üst katmanlar düşer; katmanlar h1'den incelmez.\n"
                                        "üst katmanları sıkıştır (on): h1 sabit, kalan katmanlar tek çarpanla "
                                        "küçülür (h1'den ince olabilir; swirler'de geçersiz ağ verdi).")
        self.chk_bl_keep.toggled.connect(self.cb_bl_keep_mode.setEnabled)
        self.cb_bl_keep_mode.setEnabled(False)
        self.chk_bl_offset = QtWidgets.QCheckBox("Mesafe düzeltmesi")
        self.chk_bl_offset.setToolTip("layerOffsetCorrection: yön değişiminden sonra h_yeni = h_eski / (n_ref · n_yeni) "
                                      "(çarpım ≥ 0.5 iken). Varsayılan: kapalı.")
        self.cb_bl_term = QtWidgets.QComboBox()
        self.cb_bl_term.addItem("tam (sütun tümüyle sonlanır)", "full")
        self.cb_bl_term.addItem("basamak (üst katmanlar düşer)", "stair")
        self.cb_bl_term.setAccessibleName("Sonlandırma")
        self.cb_bl_term.setToolTip("layerTermination: taban sıkıştırmayı engellediğinde sütunun ne olacağı. tam: sütun "
                                   "sonlanır, komşular rampayla iner (varsayılan). basamak: yalnız üst katmanlar düşer "
                                   "(basamakta yassı hücreler oluşabilir).")
        self.chk_bl_record = QtWidgets.QCheckBox("BL kayıt dosyası yaz (bl_kayit.json)")
        self.chk_bl_record.setChecked(True)
        self.chk_bl_record.setToolTip("blRecord: BL aşamasından hemen sonra sütun ayrıntılarını içeren kayıt yazılır "
                                      "(büyük modellerde onlarca MB olabilir). Kapalı: blRecord off.")
        self.chk_bl_sharp = QtWidgets.QCheckBox("Keskin köşede de katman düşürme")
        self.chk_bl_sharp.setToolTip("layerConstant sharpEdges keep: keskin iç köşede (dar kama ucu) de N katman kalır; "
                                     "sığmayan katmanlar h1'in altına sıkıştırılır, bu hücreler kalite sınırını aşabilir "
                                     "ve onarım uzun sürebilir.\nKapalı (varsayılan): köşede h1 korunur, üst katmanlar "
                                     "basamaklı düşer.")
        fa.addRow(self.chk_bl_sharp)
        fa.addRow(self.chk_bl_keep)
        fa.addRow("Koruma biçimi", self.cb_bl_keep_mode)
        fa.addRow(self.chk_bl_offset)
        fa.addRow("Sonlandırma", self.cb_bl_term)
        fa.addRow(self.chk_bl_record)
        self.box_bl_adv.setVisible(False)

        def _adv(on):
            self.btn_bl_adv.setArrowType(Qt.DownArrow if on else Qt.RightArrow)
            self.box_bl_adv.setVisible(on)
        self.btn_bl_adv.toggled.connect(_adv)
        f.addRow(self.btn_bl_adv)
        f.addRow(self.box_bl_adv)
        for wdg in (self.cb_bl_algo, self.cb_bl_mode):
            wdg.currentIndexChanged.connect(self._bl_method_changed)
        self.grp_layers.toggled.connect(lambda *_: self._bl_method_changed())
        v.addWidget(self.grp_layers)
        v.addStretch(1)
        self._row_button(T_LAYERS, "Ayarları Güncelle", self.apply_layers, "layers.apply",
                         "Sınır tabakası ayarlarını onayla. Ayarlar zaten kendiliğinden geçerlidir: hacim ağı bir "
                         "sonraki üretimde bunları kullanır.", name="Sınır tabakası ayarlarını güncelle")
        self._bl_method_changed()

    def _panel_volume(self, w):
        v = QtWidgets.QVBoxLayout(w)
        self._title(v, "", "Hacmi çokyüzlü (polyhedra) hücrelerle doldurur, sınır tabakalarını ekler, kaliteyi kontrol "
                           "eder ve sınırları aşan hücreleri onarır.")
        f = self._form()
        self.cb_fill = QtWidgets.QComboBox()
        self.cb_fill.addItem("çokyüzlü (polyhedra)", "polyhedra")
        self.cb_fill.setAccessibleName("Dolgu türü")
        self.cb_fill.setToolTip("Desteklenen tek dolgu yöntemi: çokyüzlü (tet ağının duali). Poly-hexcore desteklenmez.")
        self.sp_nonortho = self._spin(70, 30, 89, 1, 1, unit="°", name="En büyük non-ortogonallik",
                                      tip="OpenFOAM non-ortogonallik açısı sınırı (Fluent ortogonal kalitesi değildir).")
        self.sp_skew = self._spin(4, 0.5, 20, 2, 0.5, name="En büyük çarpıklık",
                                  tip="OpenFOAM çarpıklık (skewness) sınırı; Fluent'in 0-1 ölçeğiyle karıştırmayın.")
        self.chk_checkmesh = QtWidgets.QCheckBox("checkMesh hatası olmasın")
        self.chk_checkmesh.setChecked(True)
        self.chk_checkmesh.setAccessibleName("checkMesh hatası olmasın")
        self.chk_checkmesh.setToolTip(
            "Açık (varsayılan): OpenFOAM 'checkMesh -allGeometry' hataları hacim ağının kalite isteridir; biri bile varsa sonuç "
            "'tüm kalite sınırları sağlandı' sayılmaz:\n"
            "  - kalitesiz yüz ayrıştırma tetleri (face tets)\n"
            "  - determinantı 0.001'den küçük hücre (cell determinant)\n"
            "  - içbükey hücre (yüz düzlemlerine göre)\n"
            "  - interpolasyon ağırlığı 0.05'ten küçük yüz\n"
            "Hesap OpenFOAM'un tanımlarıyla yapılır (checkMesh ile aynı sayılar). Kapalı: yalnız raporlanır.")
        self.sp_feature = self._spin(40, 5, 90, 1, 5, unit="°", name="Özellik açısı",
                                     tip="Bu açıdan keskin kenarlar hacim ağında korunur.")
        self.ed_foam = QtWidgets.QLineEdit("foamCase")
        self.ed_foam.setAccessibleName("OpenFOAM durum klasörü")
        self.ed_foam.setToolTip("Çalışma klasöründe OpenFOAM durum (case) klasörü; ağ <klasör>/constant/polyMesh'e yazılır.")
        self.sp_threads = self._int_spin(0, 0, 256, "MiHAD Mesher'ın kendi döngülerinin iş parçacığı sayısı (kalite "
                                         "kontrolü, iyileştirici). Ağ bu değere bağlı değildir.", "İş parçacığı",
                                         "0 (tümü)")
        self.sp_cell_max = self._spin(0.0, 0.0, 1e9, 4, unit="len", name="En büyük hücre boyutu",
                                      tip="Hacim ağında izin verilen en büyük hücre boyutu (hücre hacminin küp kökü). "
                                          "0 = otomatik: iç bölge yüzey maksimum boyutuna kadar büyür. Daha büyük bir "
                                          "değer çekirdeğin yüzey ağından kaba olmasına izin verir; daha küçük bir değer "
                                          "yüzey maksimum boyutunu da küçültür (önizleme için yüzey ağını yeniden "
                                          "üretin). Son ağ raporu en büyük hücreyi yazar.")
        self.sp_cell_max.setSpecialValueText("otomatik")
        self.sp_tet_threads = self._int_spin(1, 0, 256, "Gmsh tet ağ üreticisinin iş parçacığı "
                                             "sayısı. 1 = tekrarlanabilir: aynı girdi her koşuda bayt bayt aynı ağı verir. "
                                             "0 = bütün çekirdekler. Daha fazla iş parçacığıyla hxt çok daha hızlıdır ama "
                                             "her çalıştırma biraz farklı ağ verir (kalite sınırları yine denetlenir). "
                                             "Kullanılan sayı günlükte [THREADS] satırında yazar.", "Tet iş parçacığı", "0 (tümü)")
        self.lbl_tet_threads_hint = QtWidgets.QLabel(
            "1 = tekrarlanabilir; çok çekirdekli makinede 0 = bütün çekirdekler, çok daha hızlı ama her koşuda ağ "
            "biraz farklı olur.")
        self.lbl_tet_threads_hint.setObjectName("hint")
        self.lbl_tet_threads_hint.setWordWrap(True)
        self.cb_tet = QtWidgets.QComboBox()
        self.cb_tet.addItem("hxt (hızlı)", "hxt")
        self.cb_tet.addItem("delaunay", "delaunay")
        self.cb_tet.setAccessibleName("Tet algoritması")
        self.cb_tet.setToolTip("Ara tetrahedral ağın üreticisi. hxt daha hızlıdır, aynı boyut alanını izler, iç bölgesi "
                               "biraz daha kabadır. delaunay daha eski ve yavaştır.")
        self.cb_mesher = QtWidgets.QComboBox()
        self.cb_mesher.addItem("MiMesh (yerli, Gmsh'siz)", "mimesh")
        self.cb_mesher.addItem("Gmsh", "gmsh")
        self.cb_mesher.setAccessibleName("Ağ üretici")
        self.cb_mesher.setToolTip("Eğri, yüzey ve tet ağını üreten çekirdek. MiMesh: polyMesher'in kendi ağ üreticisi "
                                  "(OCCT geometri); seçildiğinde Gmsh hiçbir aşamada kullanılmaz, MiMesh bir yüzü ya da "
                                  "hacmi ağlayamazsa koşu açık bir hatayla durur. Gmsh: eski çekirdek. Sınır tabakası, "
                                  "poly dönüşümü ve kalite adımları iki seçenekte de aynıdır.")
        self.cb_mesher.currentIndexChanged.connect(lambda _i: self._mesher_changed())
        self._mesher_changed()
        self.chk_polish = QtWidgets.QCheckBox("Yüz ayrıştırma tetlerini düzelt (parçacık izleme için gerekli)")
        self.chk_polish.setChecked(True)
        self.chk_polish.setToolTip("faceTetPolish: OpenFOAM'un yüz ayrıştırma tetrahedronlarının geçerliliğini sağlar.")
        self.chk_renumber = QtWidgets.QCheckBox("Hücreleri yeniden numarala (matris bant genişliğini azalt)")
        self.chk_renumber.setChecked(True)
        self.chk_renumber.setToolTip("Yazmadan önce ters Cuthill-McKee yeniden numaralandırma: renumberMesh çalıştırmadan "
                                     "OpenFOAM ve Fluent ağlarında düşük matris bant genişliği. Geometri ve sınır yüzleri "
                                     "(periyodik eşleşme) değişmez.")
        self.cb_mesh_format = QtWidgets.QComboBox()
        self.cb_mesh_format.addItem("ikili (varsayılan; küçük, hızlı)", "binary")
        self.cb_mesh_format.addItem("ascii (metin; v26/v27 ile aynı dosyalar)", "ascii")
        self.cb_mesh_format.setAccessibleName("Mesh dosya biçimi")
        self.cb_mesh_format.setToolTip(run_settings.TIPS["meshFormat"])
        self.cb_debug = QtWidgets.QComboBox()
        for key, text in DEBUG_LEVELS:
            self.cb_debug.addItem(text, key)
        self.cb_debug.setAccessibleName("Debug raporu")
        self.cb_debug.setToolTip(DEBUG_TIP)
        self.chk_fluent = QtWidgets.QCheckBox("Fluent ağı da yaz")
        self.chk_fluent.setToolTip("Hacim ağını ayrıca Fluent .msh dosyası olarak yaz.")
        self.ed_fluent = QtWidgets.QLineEdit("mesh.msh")
        self.ed_fluent.setAccessibleName("Fluent ağ dosyası")
        self.ed_fluent.setToolTip("Çalışma klasörüne göre Fluent ağ dosyası adı.")
        # the panel opens with the quality limits only; how the job runs and what it writes are set once and
        # rarely touched, so they sit in a closed section (cb_fill has a single choice: kept, not shown)
        self.cb_fill.setVisible(False)
        f.addRow("En büyük non-ortogonallik", self.sp_nonortho)
        f.addRow("En büyük çarpıklık (skewness)", self.sp_skew)
        f.addRow("checkMesh isterleri", self.chk_checkmesh)
        f.addRow("Özellik açısı", self.sp_feature)
        f.addRow("En büyük hücre boyutu", self.sp_cell_max)
        v.addLayout(f)
        self.grp_vol_run = Collapsible("Gelişmiş: çalıştırma ve çıktı",
                                       "Ağ üretici çekirdeği, iş parçacıkları, çıktı klasörü ve biçimi, debug raporu.")
        fr = self.grp_vol_run.form
        fr.addRow("Ağ üretici", self.cb_mesher)
        fr.addRow("İş parçacığı", self.sp_threads)
        fr.addRow("Tet algoritması", self.cb_tet)
        fr.addRow("Tet iş parçacığı", self.sp_tet_threads)
        self.lbl_tet_threads_hint.setVisible(False)  # its text is in the tooltip of the field
        self.sp_tet_threads.setToolTip(self.lbl_tet_threads_hint.text() + "\n\n" + self.sp_tet_threads.toolTip())
        fr.addRow("OpenFOAM durum klasörü", self.ed_foam)
        fr.addRow(self.chk_fluent, self.ed_fluent)
        fr.addRow("Mesh dosya biçimi", self.cb_mesh_format)
        fr.addRow("Debug raporu", self.cb_debug)
        fr.addRow(self.chk_polish)
        fr.addRow(self.chk_renumber)
        self._build_volume_options(v)
        v.addWidget(self.grp_vol_run)
        # pipeline stages of the running / last volume job and the boundary-layer / quality result (pmgui.bl_widgets)
        self.stage_list = StageList(self.sz)
        self.stage_list.setVisible(False)
        v.addWidget(self.stage_list)
        self.bl_summary = BLSummary(self.sz)
        v.addWidget(self.bl_summary)
        self.planar_summary = PlanarSummary()
        v.addWidget(self.planar_summary)
        self.volratio_summary = VolRatioSummary()
        v.addWidget(self.volratio_summary)
        # diagnosis summary of the shown volume mesh (<case>/polymesher_tani.json); hidden without the file
        self.tani_summary = TaniSummary()
        self.tani_summary.changed.connect(self._tani_overlay)
        self._tani_ov = False  # the viewer overlay currently shows a diagnosis set
        v.addWidget(self.tani_summary)
        self._bl_log = None  # BLLog of the running / last volume job
        self._bl_records = []  # [(label, path)] record files of the last volume job
        self.lbl_quality = QtWidgets.QLabel("")
        self.lbl_quality.setObjectName("quality")
        self.lbl_quality.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.lbl_quality.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lbl_quality.setWordWrap(True)
        v.addWidget(self.lbl_quality)
        v.addStretch(1)
        self.btn_volume = self._row_button(T_VOLUME, "Hacim Ağını Üret", self.generate_volume, "volume.run",
                                           "Hacim ağını arka uçla üret (F6)", primary=True)
        self._cancel_row_buttons.append(self._row_action(T_VOLUME, "cancel", "İptal"))
        self._row_action(T_VOLUME, "report_mesh", "Rapor")

    def _build_volume_options(self, v):
        """Three growth controls side by side (never one shared value) and the collapsed option groups."""
        T = run_settings.TIPS
        grp = QtWidgets.QGroupBox("Büyüme denetimleri")
        fg = self._form()
        grp.setLayout(fg)
        self.sp_growth_vol = self._spin(1.2, 1.0, 3, 3, 0.05, name=run_settings.LABEL_GROWTH_LENGTH + " (hacim paneli)",
                                        tip=run_settings.TIP_GROWTH_LENGTH + "\n(Yüzey Ağı panelindeki alanla aynı "
                                            "değerdir; ikisi birlikte değişir.)")
        self.sp_vol_ratio = self._spin(1.0, 1.0, 1000, 2, 0.5, name=run_settings.LABEL_VOLUME_RATIO,
                                       tip=run_settings.TIP_VOLUME_RATIO)
        self.sp_vol_ratio.setSpecialValueText("kapalı")
        self.lbl_layer_growth = QtWidgets.QLabel("1.2")
        self.lbl_layer_growth.setToolTip(run_settings.TIP_GROWTH_LAYER)
        self.lbl_layer_growth.setAccessibleName(run_settings.LABEL_GROWTH_LAYER + " (yalnız gösterim)")
        for text, wdg in ((run_settings.LABEL_GROWTH_LENGTH, self.sp_growth_vol),
                          (run_settings.LABEL_VOLUME_RATIO, self.sp_vol_ratio),
                          (run_settings.LABEL_GROWTH_LAYER, self.lbl_layer_growth)):
            lab = QtWidgets.QLabel(text)
            lab.setToolTip(wdg.toolTip())
            fg.addRow(lab, wdg)
        grp.setToolTip("Uzunluk büyüme oranı hücre uzunluğunun, komşu hacim oranı sınırı iki komşu hücrenin hacim "
                       "oranının, katman kalınlık büyümesi sınır tabakası katman kalınlığının büyümesidir. Katman "
                       "kalınlık büyümesi Sınır Tabakası panelinde değiştirilir.")
        v.addWidget(grp)
        # --- advanced: volume size field
        g = self.grp_size_adv = Collapsible("Gelişmiş: hacim boyut alanı",
                                            "Hacim boyut alanının kaynakları, yayılımı ve BL kapağından başlangıç boyutu. "
                                            "Varsayılanda cfg'ye bir şey yazılmaz.",
                                            "Varsayılan değerlerde ağ eskisiyle aynıdır. 'cap' ve 'capStart' deneysel "
                                            "öneridir (yalnız swirler üzerinde ölçüldü); capStart ilk çekirdek boyutunu "
                                            "son katman kalınlığına ve kalan aralığa göre sınırlar.")
        fa = g.form
        self.cb_size_growth = QtWidgets.QComboBox()
        for key, text in (("envelope", "envelope (varsayılan)"), ("graph", "graph"), ("source", "source")):
            self.cb_size_growth.addItem(text, key)
        self.cb_size_growth.setAccessibleName("Boyut yayılımı")
        self.cb_size_growth.setToolTip(T["sizeGrowth"])
        self.cb_size_mode = QtWidgets.QComboBox()
        self.cb_size_mode.addItem("geometric (varsayılan)", "geometric")
        self.cb_size_mode.addItem("field", "field")
        self.cb_size_mode.setAccessibleName("Boyut alanı modu")
        self.cb_size_mode.setToolTip(T["sizeFieldMode"])
        self.cb_size_sources = QtWidgets.QComboBox()
        self.cb_size_sources.addItem("wall (varsayılan)", "wall")
        self.cb_size_sources.addItem("cap (deneysel öneri)", "cap")
        self.cb_size_sources.setAccessibleName("Boyut kaynakları")
        self.cb_size_sources.setToolTip(T["sizeSources"])
        self.chk_cap_start = QtWidgets.QCheckBox("capStart (deneysel öneri)")
        self.chk_cap_start.setToolTip(T["capStart"])
        self.sp_cap_ratio = self._spin(3.0, 0, 50, 2, 0.5, name="capThicknessRatio", tip=T["capThicknessRatio"])
        self.sp_cap_ratio.setSpecialValueText("kapalı (0)")
        self.sp_cap_gap = self._spin(2.0, 0, 50, 2, 0.5, name="capGapCells", tip=T["capGapCells"])
        self.sp_cap_gap.setSpecialValueText("kapalı (0)")
        self.sp_vol_scale = self._spin(1.0, 0.05, 1.0, 3, 0.05, name="Hacim boyut ölçeği", tip=T["volumeSizeScale"])
        self._add_opt_row(fa, "Yayılım (sizeGrowth)", self.cb_size_growth, self.cb_size_growth)
        self._add_opt_row(fa, "Alan modu (sizeFieldMode)", self.cb_size_mode, self.cb_size_mode)
        self._add_opt_row(fa, "Kaynaklar (sizeSources)", self.cb_size_sources, self.cb_size_sources)
        fa.addRow(self.chk_cap_start)
        self._opt_labels[self.chk_cap_start] = None
        self._add_opt_row(fa, "Kalınlık oranı k (capThicknessRatio)", self.sp_cap_ratio, self.sp_cap_ratio)
        self._add_opt_row(fa, "Aralık hücresi n (capGapCells)", self.sp_cap_gap, self.sp_cap_gap)
        self._add_opt_row(fa, "Hacim boyut ölçeği (volumeSizeScale)", self.sp_vol_scale, self.sp_vol_scale)
        self.lbl_size_note = hint_label("")
        fa.addRow(self.lbl_size_note)
        v.addWidget(g)
        # --- face planarity
        g = self.grp_planar = Collapsible("Yüz düzleştirme (planarity)",
                                          "Yüz düzlemselliği: nokta taşıma ve gerekirse köşegenle kesme.",
                                          "Yüz eğriliği W = d / D_h. Sıfır toleranslı düzlemsellik iddia edilmez; "
                                          "toleransın üstünde kalan yüzler sayılır ve sonuçta gösterilir.")
        fa = g.form
        self.chk_planar = QtWidgets.QCheckBox("Yüz düzleştirme açık (planarFaces)")
        self.chk_planar.setToolTip(T["planarFaces"])
        self.sp_planar_tol = self._spin(0.05, 0.001, 1.0, 3, 0.01, name="Düzlemsellik toleransı",
                                        tip=T["facePlanarTol"])
        self.chk_planar_split = QtWidgets.QCheckBox("Kalan yüzleri kes (planarSplit)")
        self.chk_planar_split.setToolTip(T["planarSplit"])
        self.chk_planar_strict = QtWidgets.QCheckBox("Sıkı mod (planarStrict)")
        self.chk_planar_strict.setToolTip(T["planarStrict"])
        self.lbl_planar_warn = QtWidgets.QLabel("⚠ Sıkı mod kalite sınırlarını aşan kesimleri de yapar: bazı hücreler "
                                                "non-ortogonallik / çarpıklık / orthogonal quality sınırlarının "
                                                "dışında kalabilir.")
        self.lbl_planar_warn.setObjectName("noticeWarn")
        self.lbl_planar_warn.setWordWrap(True)
        self.lbl_planar_warn.setVisible(False)
        fa.addRow(self.chk_planar)
        self._add_opt_row(fa, "Tolerans W", self.sp_planar_tol, self.sp_planar_tol)
        fa.addRow(self.chk_planar_split)
        self._opt_labels[self.chk_planar_split] = None
        fa.addRow(self.chk_planar_strict)
        self._opt_labels[self.chk_planar_strict] = None
        fa.addRow(self.lbl_planar_warn)
        v.addWidget(g)
        # --- advanced: dual cleanup
        g = self.grp_dual = Collapsible("Gelişmiş: dual temizliği (tet → poly)",
                                        "Tet → poly dönüşümünden sonraki topolojik temizlik ve yumuşatma anahtarları.",
                                        "Hepsi varsayılanda açıktır. Dördü de kapalıyken ağ önceki sürümle bayt bayt "
                                        "aynıdır.")
        fa = g.form
        self.chk_edge_merge = QtWidgets.QCheckBox("Kısa kenar birleştirme (edgeMerge)")
        self.chk_small_face = QtWidgets.QCheckBox("Küçük yüz kaldırma (smallFace)")
        self.chk_smooth_target = QtWidgets.QCheckBox("Yumuşatma hedef arama (smoothTarget)")
        self.chk_smooth_perturb = QtWidgets.QCheckBox("Yumuşatma pertürbasyon (smoothPerturb)")
        for c, k in ((self.chk_edge_merge, "edgeMerge"), (self.chk_small_face, "smallFace"),
                     (self.chk_smooth_target, "smoothTarget"), (self.chk_smooth_perturb, "smoothPerturb")):
            c.setChecked(True)
            c.setToolTip(T[k])
            fa.addRow(c)
        v.addWidget(g)
        # signals: mirror of the length growth, option enabling
        self.sp_growth.valueChanged.connect(self._mirror_growth_to_volume)
        self.sp_growth_vol.valueChanged.connect(lambda x: self.sp_growth.setValue(x))
        self.sp_bl_growth.valueChanged.connect(lambda x: self.lbl_layer_growth.setText(f"{x:g}  (Sınır Tabakası panelinde)"))
        self.lbl_layer_growth.setText(f"{self.sp_bl_growth.value():g}  (Sınır Tabakası panelinde)")
        self.chk_planar_strict.toggled.connect(lambda on: self.lbl_planar_warn.setVisible(on))
        for c in (self.chk_surf_curv, self.chk_cap_start, self.chk_planar, self.chk_planar_split,
                  self.chk_surf_improve, self.chk_boi_below, self.chk_cad_features):
            c.toggled.connect(self._options_changed)
        for c in (self.cb_surf_growth, self.cb_size_growth, self.cb_size_mode, self.cb_size_sources, self.cb_face_sizing,
                  self.cb_bl_algo, self.cb_bl_mode, self.cb_feature):
            c.currentIndexChanged.connect(self._options_changed)
        for c in (self.sp_gap_cells, self.sp_narrow, self.sp_narrow_spread):
            c.valueChanged.connect(self._options_changed)
        self.grp_layers.toggled.connect(self._options_changed)
        self.lst_bl_zones.itemChanged.connect(self._options_changed)
        self.lst_gap.itemChanged.connect(self._gap_patches_changed)

    def _mirror_growth_to_volume(self, x):
        if abs(self.sp_growth_vol.value() - x) > 1e-12:
            self.sp_growth_vol.blockSignals(True)
            self.sp_growth_vol.setValue(x)
            self.sp_growth_vol.blockSignals(False)

    def _gap_patches_changed(self, *_):
        if self._loading:
            return
        self.state["sizing"]["gapPatches"] = [self.lst_gap.item(i).text() for i in range(self.lst_gap.count())
                                              if self.lst_gap.item(i).checkState() == Qt.Checked]

    def _option_widgets(self):
        """(settings key, widget list) of every option the backend may ignore; keys of run_settings.effects()."""
        return (("surfaceCurvature", [self.chk_surf_curv]), ("surfaceGrowth", [self.cb_surf_growth, self.sp_surf_growth]),
                ("gapPatches", [self.lst_gap]), ("gapAngle", [self.sp_gap_angle]),
                ("narrowFaceSpread", [self.sp_narrow_spread]),
                ("featureEdges", [self.cb_feature]), ("sizeSources", [self.cb_size_sources]),
                ("capStart", [self.chk_cap_start]), ("capThicknessRatio", [self.sp_cap_ratio]),
                ("capGapCells", [self.sp_cap_gap]), ("sizeFieldMode", [self.cb_size_mode]),
                ("facePlanarTol", [self.sp_planar_tol]), ("planarSplit", [self.chk_planar_split]),
                ("planarStrict", [self.chk_planar_strict]))

    def _options_changed(self, *_):
        """Grey out the options the backend ignores in the current combination (reason in the tooltip)."""
        if self._loading or not hasattr(self, "chk_planar_strict"):
            return
        self._collect_widgets()
        self._options_refresh()

    def _options_refresh(self):
        st = self.state
        eff = run_settings.effects(st["sizing"], st["volume"], st["layers"], self._layer_zones(),
                                   bool(st["periodics"]))
        self.sp_surf_growth.setEnabled(eff["surfaceGrowth"][0] and st["sizing"]["surfaceGrowthMode"] == "value")
        for key, widgets in self._option_widgets():
            en, why = eff[key]
            for wdg in widgets:
                if wdg not in self._opt_tips:
                    self._opt_tips[wdg] = wdg.toolTip()
                if wdg is not self.sp_surf_growth:
                    wdg.setEnabled(en)
                base = self._opt_tips[wdg]
                wdg.setToolTip(base if en else base + "\n\nKullanılamıyor: " + why)
                lab = self._opt_labels.get(wdg)
                if lab is not None:
                    lab.setEnabled(en)
        self.cb_feature.setEnabled(eff["featureEdges"][0])
        notes = []
        for key in ("capStart", "sizeSources", "sizeFieldMode"):
            if not eff[key][0] and eff[key][1] and key == "capStart":
                notes.append("capStart / sizeSources kullanılamıyor: " + eff[key][1])
        self.lbl_size_note.setText(" ".join(notes))
        self.lbl_size_note.setVisible(bool(notes))

    def _watch_parameters(self):
        """Parameter edits mark only the dependent results out of date (camera / view changes never do)."""
        def hook(task, *widgets):
            for wdg in widgets:
                if isinstance(wdg, (QtWidgets.QAbstractSpinBox,)):
                    wdg.valueChanged.connect(lambda *_, t=task: self._param_changed(t))
                elif isinstance(wdg, QtWidgets.QComboBox):
                    wdg.currentIndexChanged.connect(lambda *_, t=task: self._param_changed(t))
                elif isinstance(wdg, QtWidgets.QLineEdit):
                    wdg.textEdited.connect(lambda *_, t=task: self._param_changed(t))
                elif isinstance(wdg, (QtWidgets.QCheckBox, QtWidgets.QGroupBox)):
                    wdg.toggled.connect(lambda *_, t=task: self._param_changed(t))
                elif isinstance(wdg, QtWidgets.QListWidget):
                    wdg.itemChanged.connect(lambda *_, t=task: self._param_changed(t))
        hook(T_SURFACE, self.sp_min, self.sp_max, self.sp_growth, self.sp_curv, self.cb_face_sizing, self.sp_face_ratio,
             self.sp_cell_max, self.chk_surf_curv, self.cb_surf_growth, self.sp_surf_growth, self.sp_gap_cells,
             self.lst_gap, self.sp_gap_angle, self.sp_narrow, self.sp_narrow_spread, self.chk_surf_improve,
             self.chk_boi_below)
        hook(T_LAYERS, self.grp_layers, self.cb_bl_algo, self.cb_bl_mode, self.sp_bl_n, self.sp_bl_growth,
             self.sp_bl_trans, self.sp_bl_ar, self.sp_bl_first, self.cb_bl_thick, self.lst_bl_zones, self.chk_bl_keep,
             self.cb_bl_keep_mode, self.sp_bl_lr_first, self.sp_bl_lr_trans, self.chk_bl_offset, self.cb_bl_term, self.chk_bl_record,
             self.sp_bl_first_rel, self.chk_bl_const, self.sp_bl_const_last, self.sp_bl_const_rmax,
             self.chk_bl_sharp)
        hook(T_VOLUME, self.sp_nonortho, self.sp_skew, self.chk_checkmesh, self.sp_feature, self.cb_tet, self.cb_mesher, self.chk_polish, self.chk_renumber,
             self.chk_fluent, self.ed_fluent, self.ed_foam, self.sp_vol_ratio, self.cb_size_sources, self.chk_cap_start,
             self.sp_cap_ratio, self.sp_cap_gap, self.cb_size_growth, self.cb_size_mode, self.sp_vol_scale,
             self.cb_feature, self.chk_cad_features, self.chk_planar, self.sp_planar_tol, self.chk_planar_split, self.chk_planar_strict,
             self.chk_edge_merge, self.chk_small_face, self.chk_smooth_target, self.chk_smooth_perturb)
        for sp in (self.sp_min, self.sp_max):
            sp.valueChanged.connect(lambda *_: self._apply_rules())

    # ------------------------------------------------------------------ state <-> widgets
    def _refresh_all(self):
        s = self.state
        loading, self._loading = self._loading, True
        try:
            self.ed_geom.setText(s["geometry"])
            self.cb_unit.setCurrentText(s["unit"])
            self.ed_workdir.setText(s["workdir"])
            self.sp_min.setValue(s["sizing"]["minSize"])
            self.sp_max.setValue(s["sizing"]["maxSize"])
            self.sp_growth.setValue(s["sizing"]["growth"])
            self.sp_curv.setValue(s["sizing"]["curvAngle"])
            self.cb_face_sizing.setCurrentText(s["sizing"]["faceSizing"])
            self.sp_face_ratio.setValue(s["sizing"]["faceSizeRatio"])
            Z = s["sizing"] = run_settings.normalize_sizing(s["sizing"])
            self.chk_surf_curv.setChecked(Z["surfaceCurvature"])
            self.cb_surf_growth.setCurrentIndex(max(0, self.cb_surf_growth.findData(Z["surfaceGrowthMode"])))
            self.sp_surf_growth.setValue(Z["surfaceGrowth"])
            self.sp_gap_cells.setValue(Z["gapCells"])
            self.sp_gap_angle.setValue(Z["gapAngle"])
            self.sp_narrow.setValue(Z["narrowFaceCells"])
            self.sp_narrow_spread.setValue(Z["narrowFaceSpread"])
            self.chk_surf_improve.setChecked(Z["surfaceImprove"])
            self.chk_boi_below.setChecked(Z["boiBelowMinSize"])
            self.sp_growth_vol.setValue(Z["growth"])
            L = s["layers"] = bl_settings.normalize_layers(s["layers"])
            self.grp_layers.setChecked(L["enabled"])
            self.cb_bl_algo.setCurrentIndex(max(0, self.cb_bl_algo.findData(L["layerMethod"])))
            self.cb_bl_mode.setCurrentIndex(max(0, self.cb_bl_mode.findData(L["mode"])))
            self.sp_bl_n.setValue(L["n"])
            self.sp_bl_growth.setValue(L["growth"])
            self.sp_bl_trans.setValue(L["transition"])
            self.sp_bl_ar.setValue(L["aspectRatio"])
            self._first_height_decimals(s["unit"])
            self.sp_bl_first.setValue(L["firstHeight"])
            self.sp_bl_lr_first.setValue(L["firstHeight"])
            self.sp_bl_lr_trans.setValue(L["transition"])
            self.sp_bl_first_rel.setValue(L["firstHeightRel"])
            self.chk_bl_const.setChecked(bool(L["constant"]))
            self.sp_bl_const_last.setValue(L["constLastRatio"])
            self.sp_bl_const_rmax.setValue(L["constMaxGrowth"])
            self.chk_bl_sharp.setChecked(bool(L["constKeepSharp"]))
            self.cb_bl_thick.setCurrentIndex(max(0, self.cb_bl_thick.findData(L["thickness"])))
            self.chk_bl_keep.setChecked(bool(L["keepFirstHeight"]))
            self.cb_bl_keep_mode.setCurrentIndex(max(0, self.cb_bl_keep_mode.findData(L["keepFirstMode"])))
            self.cb_bl_keep_mode.setEnabled(bool(L["keepFirstHeight"]))
            self.chk_bl_offset.setChecked(bool(L["offsetCorrection"]))
            self.cb_bl_term.setCurrentIndex(max(0, self.cb_bl_term.findData(L["termination"])))
            self.chk_bl_record.setChecked(bool(L["blRecord"]))
            self._bl_method_changed()
            V = s["volume"]
            self.sp_nonortho.setValue(V["maxNonOrtho"])
            self.sp_skew.setValue(V["maxSkew"])
            self.sp_feature.setValue(V["featureAngle"])
            self.ed_foam.setText(V["foamCase"])
            self.chk_fluent.setChecked(V["fluent"])
            self.ed_fluent.setText(V["fluentFile"])
            self.chk_polish.setChecked(bool(V["faceTetPolish"]))
            self.chk_renumber.setChecked(bool(V.get("renumber", True)))
            self.sp_cell_max.setValue(float(V.get("maxCellSize", 0.0) or 0.0))
            self.sp_threads.setValue(int(V.get("threads", 0)))
            self.sp_tet_threads.setValue(int(V.get("tetThreads", 1)))
            self.cb_tet.setCurrentIndex(max(0, self.cb_tet.findData(V.get("tetAlgorithm", "hxt"))))
            self.cb_mesher.setCurrentIndex(max(0, self.cb_mesher.findData(V.get("mesher", "mimesh"))))
            self._mesher_changed()
            X = run_settings.normalize_volume(V)
            s["volume"].update({k: X[k] for k in run_settings.VOLUME_DEFAULTS})
            self.cb_mesh_format.setCurrentIndex(max(0, self.cb_mesh_format.findData(X["meshFormat"])))
            dbg = V.get("debug", "off") if V.get("debug", "off") in dict(DEBUG_LEVELS) else "off"
            s["volume"]["debug"] = dbg
            self.cb_debug.setCurrentIndex(max(0, self.cb_debug.findData(dbg)))
            self.sp_vol_ratio.setValue(X["maxVolumeRatio"] if X["maxVolumeRatio"] > 1 else 1.0)
            self.chk_checkmesh.setChecked(bool(X["checkMeshLimits"]))
            self.cb_size_sources.setCurrentIndex(max(0, self.cb_size_sources.findData(X["sizeSources"])))
            self.chk_cap_start.setChecked(X["capStart"])
            self.sp_cap_ratio.setValue(X["capThicknessRatio"])
            self.sp_cap_gap.setValue(X["capGapCells"])
            self.cb_size_growth.setCurrentIndex(max(0, self.cb_size_growth.findData(X["sizeGrowth"])))
            self.cb_size_mode.setCurrentIndex(max(0, self.cb_size_mode.findData(X["sizeFieldMode"])))
            self.sp_vol_scale.setValue(X["volumeSizeScale"])
            self.cb_feature.setCurrentIndex(max(0, self.cb_feature.findData(X["featureEdges"])))
            self.chk_cad_features.setChecked(X["cadFeatures"])
            self.chk_planar.setChecked(X["planarFaces"])
            self.sp_planar_tol.setValue(X["facePlanarTol"])
            self.chk_planar_split.setChecked(X["planarSplit"])
            self.chk_planar_strict.setChecked(X["planarStrict"])
            self.chk_edge_merge.setChecked(X["edgeMerge"])
            self.chk_small_face.setChecked(X["smallFace"])
            self.chk_smooth_target.setChecked(X["smoothTarget"])
            self.chk_smooth_perturb.setChecked(X["smoothPerturb"])
            self._refresh_lists()
        finally:
            self._loading = loading
        if hasattr(self, "chk_planar_strict"):
            self._options_refresh()
        self._refresh_tasks()
        if self.task_list.currentRow() < 0:
            self.task_list.setCurrentRow(0)

    def _unit_changed(self, unit):
        self.state["unit"] = unit
        for s in self._len_spins:
            self._spin_decorate(s)
        self._param_changed(T_SURFACE)  # the scale of the CAD changes the surface and the volume mesh

    # --- workflow status
    def _blocked_reason(self, i):
        if i == T_IMPORT:
            return ""
        if self._job is not None and self._job["task"] == T_IMPORT:
            return "Geometri içe aktarılıyor."
        if not self.faces:
            return rules.GEO
        return ""

    def _task_children(self, i):
        s = self.state
        if i == T_PERIODIC:
            return [(f"{p['a']} ↔ {p['b']}", self._per_text(p)) for p in s["periodics"]]
        if not self.faces:
            return []
        if i == T_LOCAL:
            return [(self._loc_text(l), self._loc_text(l)) for l in s["local"]]
        if i == T_LAYERS and s["layers"]["enabled"]:
            L = bl_settings.normalize_layers(s["layers"])
            val = {"transition": "geçiş oranı %g" % L["transition"], "aspectRatio": "en-boy oranı %g" % L["aspectRatio"],
                   "firstHeight": "ilk yükseklik %g %s" % (L["firstHeight"], s["unit"]),
                   "firstHeightRel": "ilk yükseklik %g × hücre boyu" % L["firstHeightRel"],
                   "lastRatio": "son katman oranı: h1 %g %s, oran %g" % (L["firstHeight"], s["unit"], L["transition"])}[L["mode"]]
            method, _ = bl_settings.effective_method(L, bool(s["periodics"]))
            meth = "BL-önce" if method == "first" else "eski yöntem"
            if L["constant"]:
                val += ", sabit h1 ve N"
            return [(f"{L['n']} katman, {val}",
                     f"{L['n']} katman, büyüme {L['growth']:g}, {val}, {meth}")]
        return []

    def display_status(self, i):
        """Displayed status key of task i: done / pending / running / stale / failed / blocked."""
        running = self._job is not None and self._job["task"] == i
        wt = self._wt
        if wt is not None:  # a watched job's own progress (its stages), not this project's results
            if self._job is not None and self._job.get("watch") and wt["running"] == i:
                return "running"
            if wt.get("failed") == i:
                return "failed"
            if i in wt["done"]:
                return "done"
        return display_status(self.status[i], running, self._blocked_reason(i))

    def _step_state(self, i):
        """What a settings task (zones, periodic pairs, local sizes, layers) holds now, from the project itself:
        (used, short text for the tree, sentence for the panel and the tooltip). None for the other tasks.
        These tasks run nothing, so "not used" is a valid end state: the step was skipped, not left unfinished."""
        s = self.state
        if i == T_ZONES:
            n = len(s["zones"])
            if n:
                return True, f"{n} bölge", f"{n} bölge tanımlı."
            return False, "Varsayılan", (f"Adlandırılmış bölge yok: tüm yüzler '{DEFAULT_ZONE}' duvar bölgesinde. Giriş / çıkış "
                                         "gerekmiyorsa bu adımı atlayabilirsiniz.")
        if i == T_PERIODIC:
            n = len(s["periodics"])
            if n:
                return True, f"{n} çift", f"{n} periyodik çift tanımlı."
            return False, UNUSED_TEXT, ("Tanımlı periyodik çift yok. Bu adım isteğe bağlıdır; periyodik sınır yoksa "
                                        "atlayın, ağ periyodik sınır olmadan üretilir.")
        if i == T_LOCAL:
            n = len(s["local"])
            if n:
                return True, f"{n} boyut", f"{n} yerel boyut tanımlı."
            return False, UNUSED_TEXT, ("Yerel boyut yok. Bu adım isteğe bağlıdır; genel boyutlar yeterliyse atlayın.")
        if i == T_LAYERS:
            L = s["layers"]
            if L.get("enabled"):
                return True, f"{L['n']} katman", f"Açık: hacim ağında {L['n']} katmanlı sınır tabakası üretilecek."
            return False, "Kapalı", "Kapalı: sınır tabakası üretilmeyecek. Bu adım isteğe bağlıdır."
        return None

    def _refresh_tasks(self):
        for i in range(len(TASKS)):
            st = self.display_status(i)
            text = STATUS_TEXT[st]
            if st == "pending" and i in OPTIONAL:
                text = OPTIONAL_PENDING_TEXT
            if st == "running":
                text += " " + self._elapsed_text()
            tip = f"{task_title(i)}\nDurum: {text}. {STATUS_HELP[st]}"
            icon, muted = None, False
            step = self._step_state(i)
            if step is not None and st in ("pending", "done", "stale"):
                # a settings task is never "waiting for action": show what it holds, or that it is not used
                used, text, sentence = step
                icon, muted = ("done" if used else UNUSED_ICON), not used
                tip = f"{task_title(i)}\n{sentence}"
            why = self._blocked_reason(i)
            if st == "blocked":
                tip += "\nNeden: " + why
            if st == "failed" and self._fail_info.get(i):
                tip += "\nHata özeti:\n" + self._fail_info[i]
            self.task_list.set_task(i, st, tip, self._task_children(i), text, icon=icon, muted=muted)
            if step is not None:
                if i in self._step_notes:
                    self._step_notes[i].setText(step[2] if self.faces else "")
                    self._step_notes[i].setVisible(bool(self.faces))
                    self._step_notes[i].setProperty("used", bool(step[0]))
                    self._step_notes[i].style().unpolish(self._step_notes[i])
                    self._step_notes[i].style().polish(self._step_notes[i])
                nb = self._next_buttons.get(i)
                if nb is not None:
                    skip = i in OPTIONAL and not step[0]
                    nb.setText("Atla ›" if skip else "Sonraki ›")
                    nb.setToolTip(f"Bu adımı atla ve '{TASKS_TR[i + 1]}' görevine geç" if skip
                                  else f"'{TASKS_TR[i + 1]}' görevine geç")
        for i, nb in self._next_buttons.items():
            if not nb.toolTip():
                nb.setToolTip(f"'{TASKS_TR[i + 1]}' görevine geç")
        for lst in (self.lst_per, self.lst_loc):  # an empty entry list is not shown (the state line says so)
            lst.setVisible(lst.count() > 0)
            if lst.count():  # as high as its entries (at most four rows, then it scrolls)
                lst.setFixedHeight(min(lst.count(), 4) * max(lst.sizeHintForRow(0), self.sz.control_h - 4) + 6)
        self._update_view_notice()
        self._apply_rules()

    def all_zone_names(self):
        names = [z["name"] for z in self.state["zones"]]
        if self.unassigned_faces():
            names.append(DEFAULT_ZONE)
        return names

    def unassigned_faces(self):
        used = {f for z in self.state["zones"] for f in z["faces"]} | self.boi_faces()
        return [t for t in sorted(self.faces) if t not in used]

    def boi_volume_ids(self):
        return {int(l["body"]) for l in self.state["local"] if l["kind"] == "boi" and l.get("source", "box") == "volume"}

    def boi_faces(self):
        """Faces of geometry solids used as BOI (not boundaries, not meshed); empty while the mapping is unknown."""
        ids = self.boi_volume_ids()
        if not ids or not self.facevol:
            return set()
        if self.facevol_all:  # a face shared with a fluid volume stays a boundary of the fluid
            return boi_auto.boi_faces(self.facevol_all, ids)
        return {f for f, v in self.facevol.items() if v in ids}

    def wall_zone_names(self):
        per = {p[k] for p in self.state["periodics"] for k in ("a", "b")}
        names = [z["name"] for z in self.state["zones"] if z["type"] == "wall" and z["name"] not in per]
        if self.unassigned_faces():
            names.append(DEFAULT_ZONE)
        return names

    def zone_of_face(self):
        m = {}
        for i, z in enumerate(self.state["zones"]):
            for f in z["faces"]:
                m[f] = i
        return m

    @staticmethod
    def _per_text(p):
        if p["kind"] == "rotational":
            n = p.get("n") or 0
            d = (f"dönel {p['angle']:.6g}°" + (f", N = {n}" if n else "") +
                 f", eksen {tuple(round(x, 6) for x in p['axis'])}, merkez {tuple(round(x, 6) for x in p['origin'])}")
        else:
            d = f"öteleme {tuple(round(x, 6) for x in p['shift'])}"
        if p.get("residual") is not None:
            d += f", artık {p['residual']:.2g}"
        return d

    @staticmethod
    def _loc_text(l):
        if l["kind"] == "boi":
            src = l.get("source", "box")
            tgt = {"file": lambda: f"dosya {os.path.basename(l.get('file', ''))}",
                   "volume": lambda: f"gövde {l['body']}" + (f" ({l['name']})" if l.get("name") else ""),
                   "box": lambda: f"kutu {tuple(l['box'][:3])} - {tuple(l['box'][3:])}"}[src]()
            return f"BOI: {tgt} - boyut {l['size']:g}" + (" (otomatik varsayılan, ayarlayın)" if l.get("auto") else "")
        tgt = {"face": lambda: f"bölge {l['zone']}", "body": lambda: f"gövde {l['body']}"}[l["kind"]]()
        return f"{ {'face': 'Yüz boyutu', 'body': 'Gövde boyutu'}[l['kind']] }: {tgt}, boyut {l['size']:g}"

    def _refresh_lists(self):
        s = self.state
        loading, self._loading = self._loading, True
        zones = s["zones"]
        self.tbl_zones.setRowCount(len(zones))
        for r, z in enumerate(zones):
            it = QtWidgets.QTableWidgetItem(z["name"])
            it.setData(Qt.DecorationRole, QtGui.QColor(*self._zone_rgb(r, z)))
            self.tbl_zones.setItem(r, 0, it)
            self.tbl_zones.setItem(r, 1, QtWidgets.QTableWidgetItem(ZONE_TYPE_TR.get(z["type"], z["type"])))
            self.tbl_zones.setItem(r, 2, QtWidgets.QTableWidgetItem(", ".join(map(str, z["faces"]))))
        names = self.all_zone_names()
        for cb in (self.cb_zone_name, self.cb_per_a, self.cb_per_b, self.cb_loc_zone):
            cur = cb.currentText()
            cb.blockSignals(True)
            cb.clear()
            cb.addItems([z["name"] for z in zones] if cb is self.cb_zone_name else
                        [n for n in names if n != DEFAULT_ZONE] if cb in (self.cb_per_a, self.cb_per_b) else names)
            if cur:
                cb.setCurrentText(cur)
            if (not cur or cb.currentText() != cur) and cb in (self.cb_per_a, self.cb_per_b):
                cb.setCurrentIndex(-1)  # the periodic zones are chosen explicitly
            cb.blockSignals(False)
        cur_body = self.cb_loc_body.currentText()
        self.cb_loc_body.clear()
        self.cb_loc_body.addItems([f"{v}  {self.volume_names[v]}" if self.volume_names.get(v) else str(v)
                                   for v, _ in self.volumes])  # the id is the first word (add_local)
        if cur_body:
            self.cb_loc_body.setCurrentText(cur_body)
        self.lst_per.blockSignals(True)
        self.lst_per.clear()
        for p in s["periodics"]:
            self.lst_per.addItem(f"{p['a']}  <->  {p['b']}   ({self._per_text(p)})")
        self.lst_per.blockSignals(False)
        self._refresh_regions()
        self.lst_loc.clear()
        for l in s["local"]:
            self.lst_loc.addItem(self._loc_text(l))
        chosen = set(s["layers"]["zones"])
        self.lst_bl_zones.clear()
        for n in self.wall_zone_names():
            it = QtWidgets.QListWidgetItem(n)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if n in chosen else Qt.Unchecked)
            self.lst_bl_zones.addItem(it)
        gap_chosen = set(s["sizing"].get("gapPatches", []))
        self.lst_gap.clear()
        for n in self.wall_zone_names():
            it = QtWidgets.QListWidgetItem(n)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if n in gap_chosen else Qt.Unchecked)
            self.lst_gap.addItem(it)
        self._loading = loading
        self._bl_notice_update()  # periodic pairs change which layer method is used
        self._refresh_outline()
        self._update_selection_label()
        self._loc_kind_changed()
        self._update_boi_display()
        self._per_schedule_preview()

    # --- multi-region (CHT) mesh: pmgui.cht, panel pmgui.cht_widgets
    def _region_volume_ids(self):
        """Solids that are meshed (bodies of influence left out)."""
        boi = self.boi_volume_ids()
        return [v for v, _ in self.volumes if v not in boi]

    def _face_volumes(self):
        """CAD face -> [solids it bounds]."""
        return self.facevol_all or {f: [v] for f, v in self.facevol.items()}

    def regions_on(self):
        return bool(self.state["regions"]["on"])

    def _refresh_regions(self):
        ids = self._region_volume_ids() if self._regions_ready else []
        reg = pm_cht.normalize(self.state["regions"], set(ids) if self._regions_ready else None)
        self.state["regions"] = reg
        self.regions_panel.set_geometry(ids, self.volume_names, reg)
        if reg["on"] and reg.get("pending"):  # the proposal follows the boundary zones until the user edits or accepts it
            self.state["regions"] = self.regions_panel.value()
        self._show_regions_hint()
        self._queue_walls()

    def _region_contacts(self):
        """How the meshed solids touch (pmgui.bolge_oneri), measured once per geometry and set of solids."""
        ids = self._region_volume_ids()
        if self.cad is None or not self._face_volumes() or len(ids) < 2:
            return {}
        if self._contacts is None or self._contacts[0] is not self.cad or self._contacts[1] != ids:
            self._contacts = (self.cad, ids, bolge_oneri.contacts(*self.cad, self.faces, self._face_volumes(), ids))
        return self._contacts[2]

    def _suggest_regions(self):
        ids = set(self._region_volume_ids())
        return pm_cht.suggest([x for x in self.volumes if x[0] in ids], self.volume_names, self._face_volumes(),
                              self.state["zones"], {f: x["label"] for f, x in self.faces.items()}, self._region_contacts())

    def _regions_hint(self):
        """Why the multi-region mesh is proposed ('' = no reason, or already switched on)."""
        if not self._regions_ready or self.regions_on():
            return ""
        ids = set(self._region_volume_ids())
        return bolge_oneri.hint([x for x in self.volumes if x[0] in ids], self._region_contacts())

    def _show_regions_hint(self):
        text = self._regions_hint()
        self.lbl_regions.setText(text and "<b>Öneri:</b> " + text + " Kullanmak için aşağıdaki kutuyu işaretleyin.")
        self.lbl_regions.setVisible(bool(text))

    def _regions_changed(self):
        self.state["regions"] = self.regions_panel.value()
        self._show_regions_hint()
        self._queue_walls()
        self._param_changed(T_VOLUME)
        self._apply_rules()

    def _hidden_volume_faces(self):
        """CAD faces all of whose solids are switched off in the region table."""
        hv = self.regions_panel.hidden_volumes()
        return {f for f, vols in self._face_volumes().items() if vols and set(vols) <= hv} if hv else set()

    def _regions_visibility(self):
        self._show_regions()
        self._redraw()

    def _show_regions(self):
        """Volume view of a multi-region mesh: the regions with a visible solid (all, when none is visible)."""
        if self._cht is None or self.mesh is None:
            return
        hv = self.regions_panel.hidden_volumes()
        off = {x["name"] for x in self.state["regions"]["list"] if set(x["volumes"]) <= hv}
        names = tuple(n for n in self._cht["meshes"] if n not in off) or tuple(self._cht["meshes"])
        if names == self._cht["shown"]:
            return
        rev = self._shown_rev.get(id(self.mesh))
        self.mesh = pm_cht.combine(PolyMeshData, [self._cht["meshes"][n] for n in names], self._cht["case"])
        self._cht["shown"], self._shown_rev[id(self.mesh)] = names, rev
        self._tani_refresh()
        self._refresh_outline_data()

    def _load_case_mesh(self, case_dir):
        """The volume mesh of an OpenFOAM case for display: constant/polyMesh or the regions of cht_ag.json together."""
        summary = pm_cht.read_summary(case_dir)
        if summary is None:
            m = self._load_polymesh(os.path.join(case_dir, "constant", "polyMesh"))
            self._cht = None
            return m
        meshes = {n: self._load_polymesh(d) for n, _t, d in pm_cht.region_dirs(case_dir, summary)}
        self._cht = {"case": case_dir, "summary": summary, "meshes": meshes, "shown": tuple(meshes)}
        return pm_cht.combine(PolyMeshData, list(meshes.values()), case_dir)

    def _region_wall_picked(self, faces):
        self.display_mode.setCurrentIndex(0)
        self.selection = [f for f in faces if f in self.faces]
        self._update_selection_label()
        self._redraw()

    def _regions_error(self, proposal_ok=False):
        """Why the region settings cannot be used ('' = fine or switched off); proposal_ok: also before they are accepted."""
        if not self.regions_on():
            return ""
        if self.backend and not pm_cht.backend_supports(self.backend):
            return "Bu polyMesher programı çok bölgeli ağı bilmiyor; güncel polyMesher gerekir."
        return pm_cht.check(self.state["regions"], self._region_volume_ids(), self.state["volume"].get("mesher", "mimesh"),
                            proposal_ok)

    # --- shared walls of the regions: found without a button, in a process of their own (the window stays usable and
    # is not 'busy'); a backend run stops the search, it starts again when the run ends
    def _walls_key(self):
        """What the shared walls and their names depend on (sizes do not matter)."""
        reg = self.state["regions"]
        return json.dumps([id(self.cad), self.workdir(), self.backend, reg["tol"], sorted(self.boi_volume_ids()),
                           [[x["name"], x["type"], x["volumes"]] for x in reg["list"]],
                           [[z["name"], z["type"], z["faces"]] for z in self.state["zones"]]])

    def _queue_walls(self):
        """Region, zone or geometry settings may have changed: show the known walls or look for them shortly."""
        if not self.regions_on() or not self._regions_ready or not self.faces:
            self._stop_walls()
            self._walls_timer.stop()
            return
        key = self._walls_key()
        if self._walls_found and self._walls_found[0] == key:
            self._stop_walls()
            self._walls_timer.stop()
            return self._show_walls()
        if self._walls_proc is None or self._walls_proc[1] != key:
            self._stop_walls()
            self._walls_timer.start()  # restarted by every edit: one search after the last of them
        self.regions_panel.set_wall_status("Ortak duvarlar aranıyor...")

    def _stop_walls(self):
        if self._walls_proc is None:
            return
        (p, _key, folder), self._walls_proc = self._walls_proc, None
        p.blockSignals(True)
        p.kill()
        p.waitForFinished(3000)
        p.deleteLater()
        shutil.rmtree(folder, ignore_errors=True)

    def _search_walls(self):
        """Start the search: the backend prepares the CAD only (cfg 'regionCheck on'), no mesh is made."""
        if self.busy() or self._walls_proc is not None or not self.regions_on() or not self._regions_ready:
            return  # _proc_finished queues it again
        key = self._walls_key()
        err = self._regions_error(proposal_ok=True)
        if not err and not (self.backend and os.path.isfile(self.backend)):
            err = "MiHAD Mesher arka uç programı bulunamadı."
        if err:
            self._walls_found = (key, None, err)
            return self._show_walls()
        folder = os.path.join(self.workdir(), STAGE_DIR + "_duvar")
        keep = ("geometry", "scale", "minSize", "maxSize", "mesher", "defaultPatch", "patch", "boiBody", "region", "regionTolerance")
        lines = [x for x in self._cfg_lines(False, staged=True) if x.split(" ", 1)[0] in keep]
        lines += [f"output openfoam {STAGE_DIR}_duvar/vaka", "regionCheck on"]
        try:
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, "bolge.cfg"), "w") as f:
                f.write("\n".join(lines) + "\n")
        except OSError as exc:
            self._walls_found = (key, None, f"çalışma klasörüne yazılamadı: {exc}")
            return self._show_walls()
        p = QtCore.QProcess(self)
        p.setProcessChannelMode(QtCore.QProcess.MergedChannels)
        p.setWorkingDirectory(self.workdir())
        p.finished.connect(lambda code, _s: self._walls_done(code))
        p.errorOccurred.connect(lambda e: self._walls_done(-1) if e == QtCore.QProcess.FailedToStart else None)
        self._walls_proc = (p, key, folder)
        p.start(self.backend, [f"{STAGE_DIR}_duvar/bolge.cfg"])

    def _walls_done(self, code):
        if self._walls_proc is None:
            return
        (p, key, folder), self._walls_proc = self._walls_proc, None
        out = bytes(p.readAllStandardOutput()).decode(errors="replace")
        p.deleteLater()
        shutil.rmtree(folder, ignore_errors=True)
        ok = code == 0 and "RESULT:" in out
        self._walls_found = (key, pm_cht.parse_walls(out) if ok else None, "" if ok else self.error_summary(out))
        if not ok:
            self.log("UYARI: ortak duvarlar bulunamadı: " + self._walls_found[2])
        self._queue_walls()  # shows them, or searches again when the settings changed meanwhile

    def _show_walls(self):
        _key, walls, err = self._walls_found
        if walls is None:
            self.regions_panel.set_wall_status("<b>Ortak duvarlar bulunamadı:</b> " + html.escape(err).replace("\n", "<br>"), retry=True)
        else:
            self.regions_panel.set_walls(walls, self.state["unit"])

    def _retry_walls(self):
        self._walls_found = None
        self._queue_walls()

    # --- outline tab: Geometri / Sınır Bölgeleri (grouped by type) / Ağ
    OUTLINE_TYPE_ORDER = ("inlet", "outlet", "wall", "symmetry", "patch", "periodic")

    def _outline_zone_items(self):
        """Zone items of the outline (below their type groups), in tree order."""
        root = getattr(self, "_ol_zones", None)
        if root is None:
            return []
        return [root.child(g).child(k) for g in range(root.childCount()) for k in range(root.child(g).childCount())]

    def _outline_zone_names(self):
        return {it.text(0) for it in self._outline_zone_items()}

    def _refresh_outline(self):
        hidden = self._hidden_zone_names()
        ol = self.outline
        # keep what the user collapsed / expanded and the current zone
        closed = set()
        opened = set()
        it = QtWidgets.QTreeWidgetItemIterator(ol)
        while it.value() is not None:
            node = it.value()
            key = node.data(0, Qt.UserRole)
            if node.childCount() and key:
                (opened if node.isExpanded() else closed).add(tuple(key))
            it += 1
        cur = ol.currentItem().data(0, Qt.UserRole) if ol.currentItem() is not None else None
        ol.blockSignals(True)
        ol.clear()
        bold = ol.font()
        bold.setBold(True)

        def group(text, key, icon_name, tip):
            g = QtWidgets.QTreeWidgetItem([text, "", ""])
            g.setData(0, Qt.UserRole, key)
            g.setFont(0, bold)
            g.setIcon(0, icons.icon(icon_name, self.sz.icon))
            g.setToolTip(0, tip)
            g.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            ol.addTopLevelItem(g)
            return g

        # geometry
        self._ol_geo = group("Geometri", ("group", "geometry"), "grp_geometry",
                             "İçe aktarılan CAD geometrisi. Tıklama: grafik penceresinde geometriyi göster.")
        if self.faces:
            name = os.path.basename(self.state["geometry"]) or "geometri"
            ch = QtWidgets.QTreeWidgetItem([name, f"{len(self.volumes)} katı", f"{len(self.faces)} yüz"])
            ch.setData(0, Qt.UserRole, ("data", 0))
            ch.setToolTip(0, self.state["geometry"])
            self._ol_geo.addChild(ch)
        # boundary zones grouped by type
        per = {p[k] for p in self.state["periodics"] for k in ("a", "b")}
        groups = [(z["name"], "periodic" if z["name"] in per else z["type"], z["faces"], self._zone_rgb(i, z))
                  for i, z in enumerate(self.state["zones"])]
        un = self.unassigned_faces()
        boif = self.boi_faces()
        if un:
            groups.append((DEFAULT_ZONE, "wall", un, self._wall_rgb()))
        self._ol_zones = group(f"Sınır Bölgeleri ({len(groups)})" if groups else "Sınır Bölgeleri", ("group", "zones"),
                               "grp_zones", "Sınır bölgeleri, türlerine göre. Kutucuk: göster / gizle. Sağ tık: bölge menüsü.")
        types = [t for t in self.OUTLINE_TYPE_ORDER if any(g[1] == t for g in groups)]
        types += sorted({g[1] for g in groups} - set(types))
        for typ in types:
            members = [g for g in groups if g[1] == typ]
            tg = QtWidgets.QTreeWidgetItem([ZONE_TYPE_TR.get(typ, typ), "", ""])
            tg.setData(0, Qt.UserRole, ("type", typ))
            tg.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            tg.setToolTip(0, f"Türü {ZONE_TYPE_TR.get(typ, typ)} olan bölgeler ({len(members)}). Tıklama: hepsinin "
                             "yüzlerini seç.")
            self._ol_zones.addChild(tg)
            for name, _typ, faces, col in members:
                area = sum(self.faces[f]['area'] for f in faces if f in self.faces and f not in boif)
                top = QtWidgets.QTreeWidgetItem([name, ZONE_TYPE_TR.get(typ, typ), f"{area:.4g}"])
                top.setFlags(top.flags() | Qt.ItemIsUserCheckable)
                top.setCheckState(0, Qt.Unchecked if name in hidden else Qt.Checked)
                top.setData(0, Qt.DecorationRole, QtGui.QColor(*col))
                top.setData(0, Qt.UserRole, ("zone", name))
                top.setToolTip(0, f"Bölge {name} ({ZONE_TYPE_TR.get(typ, typ)}): kutucuk görünürlüğü değiştirir; "
                                  "sağ tık: göster / gizle, tür, yeniden adlandır, sil.")
                for f in faces:
                    if f not in self.faces or f in boif:
                        continue
                    ch = QtWidgets.QTreeWidgetItem([f"Yüz {f}", self.faces[f]["type"], f"{self.faces[f]['area']:.4g}"])
                    ch.setData(0, Qt.UserRole, ("face", f))
                    top.addChild(ch)
                tg.addChild(top)
        # mesh products
        self._ol_mesh = group("Ağ", ("group", "mesh"), "grp_mesh",
                              "Üretilen ağlar. Tıklama: grafik penceresinde o ağı göster.")
        self._ol_surf = QtWidgets.QTreeWidgetItem(["Yüzey ağı", "", ""])
        self._ol_surf.setData(0, Qt.UserRole, ("data", 1))
        self._ol_vol = QtWidgets.QTreeWidgetItem(["Hacim ağı", "", ""])
        self._ol_vol.setData(0, Qt.UserRole, ("data", 2))
        self._ol_mesh.addChildren([self._ol_surf, self._ol_vol])
        # expansion: groups open, zones closed, unless the user changed it
        it = QtWidgets.QTreeWidgetItemIterator(ol)
        while it.value() is not None:
            node = it.value()
            key = node.data(0, Qt.UserRole)
            if node.childCount() and key:
                key = tuple(key)
                node.setExpanded(key in opened or (key not in closed and key[0] != "zone"))
                if cur is not None and key == tuple(cur):
                    ol.setCurrentItem(node)
            it += 1
        ol.blockSignals(False)
        self._refresh_outline_data()

    def _refresh_outline_data(self):
        """Texts of the mesh rows of the outline (what exists, cell count, validity)."""
        if getattr(self, "_ol_surf", None) is None:
            return
        try:
            self._ol_surf.setText(1, "var" if self.surf is not None else "henüz yok")
            if self.mesh is not None:
                self._ol_vol.setText(1, "GEÇERSİZ" if self.mesh_invalid else "var")
                self._ol_vol.setText(2, f"{self.mesh.n_cells:,} hücre".replace(",", "."))
            else:
                self._ol_vol.setText(1, "henüz yok")
                self._ol_vol.setText(2, "")
        except RuntimeError:  # items deleted with the tree (window closing)
            pass

    def _hidden_zone_names(self):
        return {it.text(0) for it in self._outline_zone_items() if it.checkState(0) == Qt.Unchecked}

    def _outline_zone_of(self, item):
        """Zone name an outline item belongs to (a zone row or one of its faces), else None."""
        while item is not None:
            key = item.data(0, Qt.UserRole)
            if key and key[0] == "zone":
                return key[1]
            item = item.parent()
        return None

    def _outline_menu(self, pos):
        item = self.outline.itemAt(pos)
        if item is None:
            return
        key = item.data(0, Qt.UserRole) or ("", None)
        kind, val = key[0], key[1]
        m = QtWidgets.QMenu(self)
        zone = self._outline_zone_of(item)
        if kind == "data":
            m.addAction("Grafik penceresinde göster", lambda: self.display_mode.setCurrentIndex(val))
        elif kind == "face":
            a = m.addAction(f"Yüzü gizle: {val}", lambda: self._face_hide({val}))
            b = m.addAction(f"Yalnız bu yüzü göster: {val}", lambda: self._face_isolate({val}))
            ok, why = self.rule_table()["vis.hideface"]
            face_view = not (self.display_mode.currentIndex() == 2 and self.mesh is not None)
            for x in (a, b):
                x.setEnabled(face_view)
            m.addAction(self.act["showfaces"])
        if zone is not None and kind in ("zone", "face"):
            if kind == "face":
                m.addSeparator()
            hidden = self._hidden_zone_names()
            if zone in hidden:
                m.addAction(icons.icon("show"), f"Bölgeyi göster: {zone}", lambda: self._set_hidden(hidden - {zone}))
            else:
                m.addAction(icons.icon("hide"), f"Bölgeyi gizle: {zone}", lambda: self._set_hidden(hidden | {zone}))
            m.addAction(icons.icon("isolate"), f"Yalnız bu bölgeyi göster: {zone}",
                        lambda: self._set_hidden(self._outline_zone_names() - {zone}))
        if kind == "type":
            names = {it.text(0) for it in self._outline_zone_items() if it.parent() is item}
            hidden = self._hidden_zone_names()
            m.addAction(icons.icon("hide"), "Bu türdeki bölgeleri gizle", lambda: self._set_hidden(hidden | names))
            m.addAction(icons.icon("isolate"), "Yalnız bu türdeki bölgeleri göster",
                        lambda: self._set_hidden(self._outline_zone_names() - names))
        if kind in ("zone", "face", "type", "group"):
            m.addAction(self.act["showall"])
        if kind == "zone":
            named = any(z["name"] == zone for z in self.state["zones"])
            periodic = zone in self._periodic_zone_names()
            busy = self.proc is not None
            m.addSeparator()
            sub = m.addMenu("Türü")
            cur = next((z["type"] for z in self.state["zones"] if z["name"] == zone), "wall")
            for t in ZONE_TYPES:
                a = sub.addAction(ZONE_TYPE_TR[t], lambda t=t: self.set_zone_type(zone, t))
                a.setCheckable(True)
                a.setChecked(t == cur)
            sub.setEnabled(named and not periodic and not busy)
            if not named:
                sub.setToolTip(f"'{DEFAULT_ZONE}' atanmamış yüzlerin duvar bölgesidir: önce yüzleri bir bölgeye atayın.")
            a = m.addAction(icons.icon("rename"), "Yeniden adlandır...", lambda: self.rename_zone(zone))
            a.setEnabled(named and not busy)
            a = m.addAction(icons.icon("delete"), "Bölgeyi sil", lambda: self.delete_zone(zone))
            a.setEnabled(named and not busy)
            m.addSeparator()
            m.addAction(self.act["task1"])
        if not m.isEmpty():
            m.exec_(self.outline.viewport().mapToGlobal(pos))

    def set_zone_type(self, name, ztype):
        z = next((z for z in self.state["zones"] if z["name"] == name), None)
        if z is None or ztype not in ZONE_TYPES or z["type"] == ztype:
            return
        if name in self._periodic_zone_names():
            return self._error(f"'{name}' bir periyodik çiftin parçası; türü patch kalır.")
        self._collect_widgets()
        z["type"] = ztype
        self.log(f"Bölge türü değişti: {name} -> {ZONE_TYPE_TR.get(ztype, ztype)}")
        self._refresh_lists()
        self._mark(T_ZONES, "done", T_PERIODIC)
        self._redraw()

    def rename_zone(self, name, new=None):
        """Rename a zone everywhere it is referred to (periodic pairs, face sizes, layer and gap zone lists)."""
        z = next((z for z in self.state["zones"] if z["name"] == name), None)
        if z is None:
            return
        if new is None:
            new, ok = QtWidgets.QInputDialog.getText(self, "Bölgeyi yeniden adlandır", "Yeni bölge adı:", text=name)
            if not ok:
                return
        new = str(new).strip().replace(" ", "_")
        if not new or new == name:
            return
        if new == DEFAULT_ZONE or any(o["name"] == new for o in self.state["zones"]):
            return self._error(f"'{new}' adı kullanılamaz: ayrılmış ya da başka bir bölgenin adı.")
        self._collect_widgets()
        hidden = self._hidden_zone_names()
        s = self.state
        z["name"] = new
        for p in s["periodics"]:
            for k in ("a", "b"):
                if p[k] == name:
                    p[k] = new
        for l in s["local"]:
            if l.get("zone") == name:
                l["zone"] = new
        s["layers"]["zones"] = [new if n == name else n for n in s["layers"]["zones"]]
        s["sizing"]["gapPatches"] = [new if n == name else n for n in s["sizing"].get("gapPatches", [])]
        self.log(f"Bölge yeniden adlandırıldı: {name} -> {new}")
        self._refresh_lists()
        if name in hidden:
            self._set_hidden((hidden - {name}) | {new})
        self._mark(T_ZONES, "done", T_PERIODIC)
        self._redraw()

    def delete_zone(self, name):
        r = next((i for i, z in enumerate(self.state["zones"]) if z["name"] == name), -1)
        if r < 0:
            return
        self.tbl_zones.setCurrentCell(r, 0)
        self._delete_zone()

    def _collect_widgets(self):
        s = self.state
        s["geometry"] = self.ed_geom.text().strip()
        s["unit"] = self.cb_unit.currentText()
        s["workdir"] = self.ed_workdir.text().strip()
        if self._regions_ready:  # before the import the table has no rows: the stored setting stays
            s["regions"] = self.regions_panel.value()
        s["sizing"] = {"minSize": self.sp_min.value(), "maxSize": self.sp_max.value(),
                       "growth": self.sp_growth.value(), "curvAngle": self.sp_curv.value(),
                       "faceSizing": self.cb_face_sizing.currentText(), "faceSizeRatio": self.sp_face_ratio.value(),
                       "surfaceCurvature": self.chk_surf_curv.isChecked(),
                       "surfaceGrowthMode": self.cb_surf_growth.currentData(),
                       "surfaceGrowth": self.sp_surf_growth.value(), "gapCells": self.sp_gap_cells.value(),
                       "gapPatches": [self.lst_gap.item(i).text() for i in range(self.lst_gap.count())
                                      if self.lst_gap.item(i).checkState() == Qt.Checked],
                       "gapAngle": self.sp_gap_angle.value(), "narrowFaceCells": self.sp_narrow.value(),
                       "narrowFaceSpread": self.sp_narrow_spread.value(),
                       "surfaceImprove": self.chk_surf_improve.isChecked(),
                       "boiBelowMinSize": self.chk_boi_below.isChecked()}
        zones = [self.lst_bl_zones.item(i).text() for i in range(self.lst_bl_zones.count())
                 if self.lst_bl_zones.item(i).checkState() == Qt.Checked]
        mode = self.cb_bl_mode.currentData()
        lr = mode == "lastRatio"  # the last-ratio fields own the shared firstHeight / transition keys in that mode
        s["layers"] = {"enabled": self.grp_layers.isChecked(), "method": bl_settings.legacy_method_name(mode),
                       "n": self.sp_bl_n.value(), "growth": self.sp_bl_growth.value(),
                       "transition": (self.sp_bl_lr_trans if lr else self.sp_bl_trans).value(),
                       "firstHeight": (self.sp_bl_lr_first if lr else self.sp_bl_first).value(),
                       "thickness": self.cb_bl_thick.currentData(), "zones": zones,
                       "layerMethod": self.cb_bl_algo.currentData(), "mode": mode,
                       "aspectRatio": self.sp_bl_ar.value(), "keepFirstHeight": self.chk_bl_keep.isChecked(),
                       "keepFirstMode": self.cb_bl_keep_mode.currentData(),
                       "offsetCorrection": self.chk_bl_offset.isChecked(), "termination": self.cb_bl_term.currentData(),
                       "blRecord": self.chk_bl_record.isChecked(),
                       "firstHeightRel": self.sp_bl_first_rel.value(), "constant": self.chk_bl_const.isChecked(),
                       "constLastRatio": self.sp_bl_const_last.value(), "constMaxGrowth": self.sp_bl_const_rmax.value(),
                       "constKeepSharp": self.chk_bl_sharp.isChecked()}
        _vol_old = dict(s.get("volume") or {})  # panelde karşılığı olmayan anahtarlar (ör. splitAngle) korunur
        s["volume"] = {"maxNonOrtho": self.sp_nonortho.value(), "maxSkew": self.sp_skew.value(),
                       "featureAngle": self.sp_feature.value(), "foamCase": self.ed_foam.text().strip() or "foamCase",
                       "fluent": self.chk_fluent.isChecked(), "fluentFile": self.ed_fluent.text().strip() or "mesh.msh",
                       "faceTetPolish": self.chk_polish.isChecked(), "renumber": self.chk_renumber.isChecked(),
                       "maxCellSize": self.sp_cell_max.value(), "threads": self.sp_threads.value(),
                       "tetThreads": self.sp_tet_threads.value(), "tetAlgorithm": self.cb_tet.currentData(),
                       "mesher": self.cb_mesher.currentData(),
                       "meshFormat": self.cb_mesh_format.currentData(),
                       "debug": self.cb_debug.currentData() or "off",
                       "maxVolumeRatio": (self.sp_vol_ratio.value() if self.sp_vol_ratio.value() > 1.0 else 0.0),
                       "checkMeshLimits": self.chk_checkmesh.isChecked(),
                       "sizeSources": self.cb_size_sources.currentData(), "capStart": self.chk_cap_start.isChecked(),
                       "capThicknessRatio": self.sp_cap_ratio.value(), "capGapCells": self.sp_cap_gap.value(),
                       "sizeGrowth": self.cb_size_growth.currentData(), "sizeFieldMode": self.cb_size_mode.currentData(),
                       "volumeSizeScale": self.sp_vol_scale.value(), "featureEdges": self.cb_feature.currentData(),
                       "cadFeatures": self.chk_cad_features.isChecked(),
                       "planarFaces": self.chk_planar.isChecked(), "facePlanarTol": self.sp_planar_tol.value(),
                       "planarSplit": self.chk_planar_split.isChecked(),
                       "planarStrict": self.chk_planar_strict.isChecked(), "edgeMerge": self.chk_edge_merge.isChecked(),
                       "smallFace": self.chk_small_face.isChecked(), "smoothTarget": self.chk_smooth_target.isChecked(),
                       "smoothPerturb": self.chk_smooth_perturb.isChecked()}
        for _k in ("splitAngle",):
            if _k in _vol_old:
                s["volume"][_k] = _vol_old[_k]

    # ------------------------------------------------------------------ small slots
    def _task_changed(self, row):
        if row >= 0:
            self.stack.setCurrentIndex(row)
            self.action_stack.setCurrentIndex(row)
            self.lbl_task_title.setText(TASKS_TR[row])
            self.lbl_task_title.setToolTip(task_title(row))
            self._per_preview()  # periodic highlight / overlay only while its task is shown
            self._apply_rules()  # the task commands (update / revert) follow the selected task

    def _task_child_selected(self, task, k):
        lst = {T_PERIODIC: self.lst_per, T_LOCAL: self.lst_loc}.get(task)
        if lst is not None and 0 <= k < lst.count():
            lst.setCurrentRow(k)

    def _goto_task(self, i):
        self.left_tabs.setCurrentIndex(0)
        self.task_list.setCurrentRow(i)
        self.task_list.setFocus()

    def _loc_kind_changed(self):
        k = self.cb_loc_kind.currentIndex()
        src = self.cb_boi_src.currentData()
        boi = k == 2
        show = {self._R_ZONE: k == 0, self._R_BODY: k == 1 or (boi and src == "volume"), self._R_SRC: boi,
                self._R_FILE: boi and src == "file", self._R_LO: boi and src == "box", self._R_HI: boi and src == "box"}
        f = self._loc_form
        while f.rowCount():
            f.takeRow(0)
        for row, (lab, fld) in enumerate(self._loc_rows):
            vis = show.get(row, True)
            if vis:
                f.addRow(lab, fld)
            lab.setVisible(vis)
            fld.setVisible(vis)
        hint = ""
        if boi and src == "volume":
            n = len(self.volumes)
            if n <= 1:
                hint = ("İçe aktarılan geometride tek katı var. Geometrinin bir gövdesi yalnız birden çok katı varsa "
                        "BOI olabilir; bunun yerine bir CAD dosyası veya kutu kullanın.")
            else:
                hint = "Seçilen katı ağlanmaz ve yüzleri sınır olmaz. En az bir katı ağlanmalıdır."
        elif boi and src == "file":
            hint = "BOI katısı ağlanmaz. Geometriyle aynı koordinat sisteminde ve birimde olmalıdır."
        auto = [l for l in self.state["local"] if l.get("auto") and l["kind"] == "boi"]
        if auto:  # automatic BOI entries (solid names BOI...): always visible in this panel
            hint = (hint + "\n\n" if hint else "") + boi_auto.describe(auto) + (
                " Boyutu değiştirmek için girdiyi listeden kaldırıp 'Etki gövdesi' > 'İçe aktarılan geometrinin bir "
                "gövdesi' ile istediğiniz boyutta yeniden ekleyin.")
        self.lbl_boi_hint.setText(hint)
        self.lbl_boi_hint.setVisible(bool(hint))

    def _browse_boi(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Etki gövdesi (BOI)", "",
                                                     "CAD dosyaları (*.step *.stp *.STEP *.STP *.scdoc *.scdocx);;Tüm dosyalar (*)")
        if p:
            self.ed_boi_file.setText(p)

    _BL_MODE_HINTS = {
        "transition": "Son katman = geçiş oranı × L_b (yerel taban ölçüsü); h1 = oran · L_b / r^(N-1).",
        "aspectRatio": "h1 = L_b / A1: ilk katmanın en-boy oranı her yerde A1 olur (L_b: yerel taban ölçüsü).",
        "firstHeight": "h1 her duvar düğümünde aynıdır (geometri biriminde).",
        "firstHeightRel": "h1 = oran × duvar hücre boyu (katmanlı duvarlarda L_b medyanı); tek değer, tüm yüzeyde "
                          "aynı. Yalnız BL-önce yönteminde.",
        "lastRatio": "Fluent last-ratio: h1 her yerde aynı (sabit y+), son katman = oran × L_b; büyüme oranı "
                     "sütun başına hesaplanır (Büyüme alanı kullanılmaz). Yalnız BL-önce yönteminde.",
    }

    def _bl_method_changed(self, *_):
        """Layer panel: value row of the chosen thickness mode, method-dependent enabling and the inline notice."""
        mode = self.cb_bl_mode.currentData()
        legacy = self.cb_bl_algo.currentData() == "legacy"
        # aspect ratio is a BL-first mode only
        for m in bl_settings.FIRST_ONLY_MODES:
            it = self.cb_bl_mode.model().item(self.cb_bl_mode.findData(m))
            it.setEnabled(not legacy)
            it.setToolTip("Eski yöntemde yok: yalnız BL-önce yönteminde kullanılabilir." if legacy else "")
        const = self.chk_bl_const.isChecked()
        self.sp_bl_growth.setEnabled(mode != "lastRatio" and not (const and self.sp_bl_const_last.value() > 0))
        self.box_bl_const.setEnabled(const and not legacy)
        self.sp_bl_const_last.setEnabled(const and mode != "lastRatio")
        self.chk_bl_const.setEnabled(not legacy)
        self.chk_bl_sharp.setEnabled(const and not legacy)
        label, wdg = self._bl_value_widgets.get(mode, self._bl_value_widgets["transition"])
        self.lbl_bl_value.setText(label)
        self.lbl_bl_value.setBuddy(wdg)
        self.stk_bl_value.setCurrentWidget(wdg)
        self.lbl_bl_mode_hint.setText(self._BL_MODE_HINTS.get(mode, ""))
        en = mode != "firstHeight" or const
        self.cb_bl_thick.setEnabled(en)
        base = self.cb_bl_thick.property("pmTip") or ""
        self.cb_bl_thick.setToolTip(base if en else base + "\n\nKullanılamıyor: ilk yükseklik modunda taban ölçüsü "
                                                         "kullanılmaz.")
        self.box_bl_adv.setEnabled(not legacy)
        self.btn_bl_adv.setToolTip("Seyrek kullanılan katman ayarlarını göster / gizle." +
                                   ("\n\nEski yöntemde bu ayarlar kullanılmaz." if legacy else ""))
        self._bl_notice_update()

    def _yplus_dialog(self):
        """y+ estimate / check window (pmgui.yplus_widgets); 'Uygula' fills the layer fields of this panel."""
        m = getattr(self, "mesh", None)
        case = os.path.dirname(os.path.dirname(m.polymesh_dir)) if getattr(m, "polymesh_dir", None) else ""
        dlg = YPlusDialog(case, self.sp_bl_growth.value(), self)
        dlg.apply.connect(self._apply_yplus)
        dlg.exec_()

    def _first_height_decimals(self, unit):
        """A micron-level first height in metres needs more than the usual 6 decimals."""
        for sp in (self.sp_bl_first, self.sp_bl_lr_first):
            sp.setDecimals(9 if unit == "m" else 6)

    def _apply_yplus(self, h1_m, layers):
        """h1 [m] and layer count of the y+ window -> layer fields (lastRatio keeps its mode, others: first height)."""
        h1 = h1_m / dict(UNITS)[self.cb_unit.currentText()]
        lr = self.cb_bl_mode.currentData() == "lastRatio"
        sp = self.sp_bl_lr_first if lr else self.sp_bl_first
        self._first_height_decimals(self.cb_unit.currentText())
        sp.setValue(float(f"{h1:.3g}"))
        if not lr:
            self.cb_bl_mode.setCurrentIndex(self.cb_bl_mode.findData("firstHeight"))
        if layers:
            self.sp_bl_n.setValue(layers)
        self.log(f"y+ hesabı: ilk yükseklik {sp.value():g} {self.cb_unit.currentText()}" +
                 (f", {layers} katman" if layers else "") + " katman ayarlarına yazıldı.")

    def _bl_notice_update(self):
        """Inline notice of the layer panel: periodic pairs force the old method; aspect ratio is then impossible."""
        if not hasattr(self, "lbl_bl_notice"):
            return
        has_per = bool(self.state["periodics"]) if hasattr(self, "state") else False
        L = {"enabled": self.grp_layers.isChecked(), "layerMethod": self.cb_bl_algo.currentData(),
             "mode": self.cb_bl_mode.currentData(), "constant": self.chk_bl_const.isChecked()}
        err = bl_settings.check_layers(L, has_per)
        _method, why = bl_settings.effective_method(L, has_per)
        msg, name = "", "noticeWarn"
        if err:
            msg, name = "⚠ " + err, "noticeBad"
        elif why:
            msg = ("⚠ Periyodik sınırlar tanımlı: BL-önce yöntemi periyodik yamalarla katmanı desteklemiyor, bu ağ "
                   "ESKİ YÖNTEMLE üretilecek (katmanlar poly ağından sonra eklenir).")
        elif L["enabled"] and L["layerMethod"] == "legacy":
            msg = ("Eski yöntem seçili: katmanlar bitmiş poly ağına sonradan eklenir (BL-önce sırası sağlanmaz; "
                   "katman sonuç tablosu üretilmez).")
        if self.lbl_bl_notice.objectName() != name:
            self.lbl_bl_notice.setObjectName(name)
            self.lbl_bl_notice.style().unpolish(self.lbl_bl_notice)
            self.lbl_bl_notice.style().polish(self.lbl_bl_notice)
        self.lbl_bl_notice.setText(msg)
        self.lbl_bl_notice.setVisible(bool(msg))
        self.lbl_bl_notice.updateGeometry()  # word-wrapped label in a form row: re-query its height for the new text
        if self.grp_layers.layout() is not None:
            self.grp_layers.layout().invalidate()

    _FACE_HINTS = {
        "auto": "Eğri yüzler, eğrilikten gelen yüz başına tek boyut alır; düz yüzler kenarlarından içeri büyüme oranıyla "
                "maksimum boyuta kadar kademelenir.",
        "uniform": "CAD yüzü başına tek boyut (düz yüzlerde daha ince, daha çok hücre).",
        "graded": "Tüm yüzlerin içinde eğrilik kademeli boyutlar.",
        "local": "Boyut konuma göre (yerel eğrilik, yüz boyutu, aralık, dar yüz) hesaplanır. Yüzey boyutunu ve "
                 "en-boy oranı modunda BL ilk yüksekliğini değiştirir; surfaceGrowth / gapCells ile birlikte "
                 "kullanın.",
    }

    def _face_sizing_changed(self):
        mode = self.cb_face_sizing.currentText()
        self.lbl_face_hint.setText(self._FACE_HINTS.get(mode, ""))
        en = mode in ("auto", "uniform")
        self.sp_face_ratio.setEnabled(en)
        self._spin_decorate(self.sp_face_ratio)
        if not en:
            self.sp_face_ratio.setToolTip(self.sp_face_ratio.toolTip() +
                                          "\n\nKullanılamıyor: yalnız 'auto' ve 'uniform' yüz boyutlandırmada kullanılır.")

    # --- dependencies: what becomes stale
    def _dependents(self, task):
        dep = list(DEPENDENTS[task])
        if task == T_ZONES and (self.state["periodics"] or any(l["kind"] == "face" for l in self.state["local"])):
            dep.insert(0, T_SURFACE)  # zone names are used by periodic pairs / face sizes of the surface mesh
        return dep

    def _invalidate(self, tasks):
        for t in tasks:
            self._rev[t] += 1
            if self.status[t] == "done":
                self.status[t] = "stale"

    def _param_changed(self, task):
        """A parameter of task changed: its own result (surface / volume) and the dependent results are out of date."""
        if self._loading:
            return
        targets = ([task] if task in (T_SURFACE, T_VOLUME) else []) + self._dependents(task)
        before = list(self.status)
        self._invalidate(targets)
        if self.status != before:
            self.log("Parametre değişti: " + ", ".join(TASKS_TR[t] for t in targets if before[t] != self.status[t])
                     + " artık güncel değil.")
        self._refresh_tasks()

    def _mark(self, task, status="done", stale_from=None):
        """Set the status of task; with stale_from, the results depending on task become stale (dependency graph,
        not the task order)."""
        self.status[task] = status
        if status == "done":
            self._fail_info.pop(task, None)
        if stale_from is not None:
            self._invalidate(self._dependents(task))
        self._refresh_tasks()

    def _update_view_notice(self):
        """Out-of-date notice in the 3D view and its header when the displayed mesh no longer matches the settings."""
        mode = self.display_mode.currentIndex()
        msg = ""
        if mode == 2 and self.mesh is not None and self._shown_rev.get(id(self.mesh)) == -1:
            msg = ("İzlenen işin ağı GEÇERSİZ (yalnız görüntüleme; bu pencerenin projesine aktarılmaz)" if self.mesh_invalid
                   else "İzlenen işin ağı (yalnız görüntüleme; bu pencerenin projesine aktarılmaz)")
        elif mode == 1 and self.surf is not None and self._shown_rev.get(id(self.surf)) == -1:
            msg = "İzlenen işin yüzey ağı (yalnız görüntüleme)"
        elif mode == 2 and self.mesh is not None:
            if self.mesh_invalid:
                msg = "Gösterilen hacim ağı GEÇERSİZ (geçerlilik kontrollerini geçmedi)"
            elif self.status[T_VOLUME] == "stale" or self._shown_rev.get(id(self.mesh)) != self._rev[T_VOLUME]:
                msg = "Hacim ağı güncel değil - parametreler değişti, yeniden üretin"
        elif mode == 1 and self.surf is not None:
            if self.status[T_SURFACE] == "stale" or self._shown_rev.get(id(self.surf)) != self._rev[T_SURFACE]:
                msg = "Yüzey ağı güncel değil - parametreler değişti, yeniden üretin"
        self.viewer.set_notice(msg)
        self.lbl_stale.setText(("⚠ " + msg) if msg else "")
        self.lbl_stale.setToolTip(msg)
        self.lbl_stale.setVisible(bool(msg))
        title = ["Geometri", "Yüzey ağı", "Hacim ağı"][mode]
        if mode == 1 and self.surf is None:
            title += " (henüz yok - geometri gösteriliyor)" if self.cad is not None else " (henüz yok)"
        if mode == 2 and self.mesh is None:
            title += " (henüz yok)"
        self.lbl_view_title.setText(title[title.index("("):] if "(" in title else "")
        self._refresh_outline_data()

    # --- enable / disable rules
    def _rule_ctx(self):
        a, b = self.cb_per_a.currentText(), self.cb_per_b.currentText()
        names = self.all_zone_names() if self.faces else []
        return rules.RuleContext(
            busy=self.proc is not None, has_geometry=bool(self.faces) and self.cad is not None,
            geometry_path_set=bool(self.ed_geom.text().strip()),
            backend_ok=bool(self.backend) and os.path.isfile(self.backend), selection_n=len(self.selection),
            zone_row=0 <= self.tbl_zones.currentRow() < len(self.state["zones"]) and bool(self.tbl_zones.selectedItems()),
            per_zones_ok=bool(a and b and a != b and a in names and b in names and DEFAULT_ZONE not in (a, b)),
            per_row=0 <= self.lst_per.currentRow() < len(self.state["periodics"]),
            loc_row=0 <= self.lst_loc.currentRow() < len(self.state["local"]),
            sizes_ok=self.sp_min.value() > 0 and self.sp_max.value() > 0,
            has_surface=self.surf is not None, has_mesh=self.mesh is not None,
            display_mode=self.display_mode.currentIndex(),
            viewer_has_model=self.viewer.pd is not None and bool(self.viewer.actor.GetVisibility()),
            edges_allowed=self._edges_allowed(), clip_on=self.clip_box.isChecked(),
            cam_back=self.viewer.can_back(), cam_fwd=self.viewer.can_forward(),
            vis_target=bool(self._vis_targets()), hidden_any=bool(self._hidden_zone_names()),
            face_view=not (self.display_mode.currentIndex() == 2 and self.mesh is not None) and self.cad is not None,
            hidden_faces_any=bool(self.hidden_faces),
            has_report=bool(self.lbl_quality.text().strip()),
            task_update_rule=("task.entries" if self.current_task() in (T_PERIODIC, T_LOCAL) else
                              self.TASK_UPDATE[self.current_task()][0]) if self.current_task() >= 0 else "",
            task_chain_n=len(self._chain_for(self.current_task())),
            task_revert_ok=self.current_task() >= 0 and self._can_revert(self.current_task()))

    def rule_table(self):
        return rules.compute(self._rule_ctx())

    def _apply_rules(self, *_):
        if not hasattr(self, "lbl_quality"):
            return  # still building the window
        table = self.rule_table()
        for key, objs in self._rule_targets.items():
            en, why = table[key]
            for obj, base in objs:
                if obj.isEnabled() != en:
                    obj.setEnabled(en)
                tip = base if en else ((base + "\n\n") if base else "") + "Kullanılamıyor: " + why
                if obj.toolTip() != tip:
                    obj.setToolTip(tip)
                if isinstance(obj, QtWidgets.QAction):
                    obj.setStatusTip(base if en else why)
                else:
                    obj.setStatusTip(base if en else why)
        busy = self.proc is not None
        for wdg in getattr(self, "_busy_only", ()):
            if wdg.isVisibleTo(wdg.parentWidget()) != busy:
                wdg.setVisible(busy)

    def log(self, text):
        self.console.appendPlainText(text.rstrip("\n"))
        if getattr(self, "_live", None) is not None:
            self._live.console(text.rstrip("\n"))

    # ------------------------------------------------------------------ live feed (pmgui/live_feed.py)
    def _init_live_feed(self):
        """Publishes what the user changes (settings, task, runs, console) for AI tools: the polymesher MCP's gui_watch
        reads it.  One snapshot per second; PM_GUI_CANLI=0 switches it off."""
        self._live = None
        self._live_err = None
        self._live_cfg_key = None
        self._live_cfg = None
        if not live_feed.enabled():
            return
        try:
            self._live = live_feed.LiveFeed()
        except Exception:  # noqa: BLE001 - the feed must never stop the GUI
            self._live = None
            return
        if not self._live.ok:
            self._live = None
            return
        self._live_timer = QtCore.QTimer(self, interval=1000)
        self._live_timer.timeout.connect(self._live_tick)
        self._live_timer.start()

    def _live_snapshot(self):
        self._collect_widgets()
        s = self.state
        row = self.task_list.currentRow()
        ayar = {k: s.get(k) for k in ("unit", "workdir", "zones", "periodics", "local", "sizing", "layers", "volume")}
        key = json.dumps(ayar, sort_keys=True, default=str)
        if key != self._live_cfg_key:  # the cfg the next volume run would write (only when a setting changed)
            self._live_cfg_key = key
            try:
                self._live_cfg = self._cfg_lines(False)
            except Exception as e:  # noqa: BLE001
                self._live_cfg = [f"# cfg önizlemesi yazılamadı: {e}"]
        out = self._out or ""
        res = [l for l in out.splitlines()[-400:] if l.startswith("RESULT:")]
        m = re.search(r"\[DEBUG\] tam debug raporu acik \(seviye \w+\): log=(.*?) json=(.*)", out)
        job = self._job or self._last_job or {}
        keys = LIVE_TASK_KEYS
        return {"gorev": keys[row] if 0 <= row < len(keys) else None,
                "gorev_baslik": task_title(row) if 0 <= row < len(TASKS) else None,
                "gorev_durumu": {keys[i]: str(self.status[i]) for i in range(min(len(keys), len(self.status)))},
                "mesgul": bool(self.proc), "is": {"etiket": job.get("label"), "gorev": job.get("task")} if job else None,
                "proje": self.project_file or None, "geometri": s.get("geometry") or None,
                "yuz_sayisi": len(self.faces or {}), "hacim_sayisi": len(self.volumes or []),
                "secim": list(self.selection or []), "ayarlar": ayar, "cfg_onizleme": self._live_cfg,
                "cfg_onizleme_yol": os.path.join(self.workdir(), "mesh.cfg") if self.workdir() else None,
                "son_sonuc": res[-1] if res else None, "son_ok": (bool(res) and "INVALID" not in res[-1]) if res else None,
                "son_hata": self._live_err,
                "debug_raporu": {"log": m.group(1).strip(), "json": m.group(2).strip()} if m else None,
                "izlenen_is": getattr(self, "_watch_info", None) if isinstance(getattr(self, "_watch_info", None), dict) else None,
                "pencere": self.windowTitle()}

    def _live_tick(self):
        if self._live is None or self._loading:
            return
        try:
            self._live.publish(self._live_snapshot())
        except Exception:  # noqa: BLE001 - the feed must never stop the GUI
            pass

    def _error(self, text):
        self._live_err = str(text)
        self.log("HATA: " + text)
        QtWidgets.QMessageBox.warning(self, APP_NAME, text)

    def _info(self, title, text):
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle(title)
        box.setText(text)
        box.setIcon(QtWidgets.QMessageBox.Information)
        box.exec_()

    # ------------------------------------------------------------------ selection / zones
    def _picked(self, tag, ctrl):
        if tag in self.boi_faces():  # faces of a BOI solid are no boundary: never part of a zone
            return
        if ctrl:
            self.selection = [t for t in self.selection if t != tag] if tag in self.selection else self.selection + [tag]
        else:
            self.selection = [tag]
        self._update_selection_label()
        self._redraw()

    # --- visibility of single CAD faces (display only: zones, sizing and meshes are not touched)
    def _face_hide(self, tags=None):
        if not isinstance(tags, (set, list, tuple)):  # QAction.triggered passes 'checked'
            tags = None
        tags = set(self.selection if tags is None else tags)
        if not tags:
            return
        self.hidden_faces |= tags
        self.selection = [f for f in self.selection if f not in tags]
        self._update_selection_label()
        self._report_hidden_faces()
        self._redraw()

    def _face_isolate(self, tags=None):
        if not isinstance(tags, (set, list, tuple)):  # QAction.triggered passes 'checked'
            tags = None
        tags = set(self.selection if tags is None else tags)
        if not tags:
            return
        self.hidden_faces = set(int(f) for f in self.faces) - tags
        self._report_hidden_faces()
        self._redraw()

    def _face_show_all(self):
        self.hidden_faces = set()
        self._report_hidden_faces()
        self._redraw()

    def _report_hidden_faces(self):
        n = len(self.hidden_faces)
        self.statusBar().showMessage(f"Gizli yüz: {n}" + (" (Alt+H: tümünü göster)" if n else ""), 6000)

    def _context_menu(self, tag, cid, pos):
        """Right click in the 3D view (without dragging): visibility commands for the clicked face / zone."""
        menu = QtWidgets.QMenu(self)
        volume = self.display_mode.currentIndex() == 2 and self.mesh is not None
        if volume:
            zone = None
            if 0 <= cid < len(getattr(self, "_draw_ids", []) or []):
                zi = int(self._draw_ids[cid])
                names = [p[0] for p in self.mesh.patches]
                zone = names[zi] if 0 <= zi < len(names) else None
            if zone:
                menu.addAction(f"Bölgeyi gizle: {zone}", lambda z=zone: self._set_hidden(self._hidden_zone_names() | {z}))
                menu.addAction(f"Yalnız bu bölgeyi göster: {zone}",
                               lambda z=zone: self._set_hidden(self._outline_zone_names() - {z}))
            a = menu.addAction("Tüm bölgeleri göster", self._vis_show_all)
            a.setEnabled(bool(self._hidden_zone_names()))
        else:
            if tag >= 0:
                menu.addAction(f"Yüzü gizle: {tag}", lambda t=tag: self._face_hide({t}))
                menu.addAction(f"Yalnız bu yüzü göster: {tag}", lambda t=tag: self._face_isolate({t}))
                zname = self._zone_name_of(tag)
                menu.addAction(f"Bölgesini gizle: {zname}", lambda z=zname: self._set_hidden(self._hidden_zone_names() | {z}))
            if self.selection and (tag < 0 or set(self.selection) != {tag}):
                menu.addSeparator()
                menu.addAction(f"Seçili yüzleri gizle ({len(self.selection)})", lambda: self._face_hide())
                menu.addAction(f"Yalnız seçili yüzleri göster ({len(self.selection)})", lambda: self._face_isolate())
            menu.addSeparator()
            a = menu.addAction(f"Tüm yüzleri göster ({len(self.hidden_faces)} gizli)", self._face_show_all)
            a.setEnabled(bool(self.hidden_faces))
            a = menu.addAction("Tüm bölgeleri göster", self._vis_show_all)
            a.setEnabled(bool(self._hidden_zone_names()))
        menu.addSeparator()
        menu.addAction(self.act["fit"])
        menu.exec_(pos)

    def _clear_selection(self):
        self.selection = []
        self._update_selection_label()
        self._redraw()

    def _update_selection_label(self):
        self.lbl_sel.setText("Seçili yüzler: " + (", ".join(map(str, sorted(self.selection))) or "yok"))
        if self.selection:
            zones = sorted({self._zone_name_of(f) for f in self.selection})
            shown = ", ".join(zones[:4]) + (f" ve {len(zones) - 4} bölge daha" if len(zones) > 4 else "")
            self.lbl_sel_info.setText(f"Seçim: {len(self.selection)} yüz | bölge: {shown}")
        else:
            self.lbl_sel_info.setText("Seçim: yok")
        self._apply_rules()

    # --- visibility of zones (hide / isolate / show all), through the outline check boxes
    def _vis_targets(self):
        """Names of the zones the visibility commands act on: zones of the selected faces, else the outline's
        current zone."""
        names = set()
        if self.selection:
            zof = self.zone_of_face()
            zones = self.state["zones"]
            for f in self.selection:
                names.add(zones[zof[f]]["name"] if f in zof else DEFAULT_ZONE)
        else:
            it = self.outline.currentItem()
            if it is not None:
                key = it.data(0, Qt.UserRole) or ("",)
                if key[0] == "type":  # a type group stands for all of its zones
                    names |= {z.text(0) for z in self._outline_zone_items() if z.parent() is it}
                elif self._outline_zone_of(it) is not None:
                    names.add(self._outline_zone_of(it))
        return names

    def _set_hidden(self, hidden):
        self.outline.blockSignals(True)
        for it in self._outline_zone_items():
            it.setCheckState(0, Qt.Unchecked if it.text(0) in hidden else Qt.Checked)
        self.outline.blockSignals(False)
        self._redraw()
        self._apply_rules()

    def _vis_hide(self):
        t = self._vis_targets()
        if t:
            self.selection = [f for f in self.selection if not t & {self._zone_name_of(f)}]
            self._update_selection_label()
            self._set_hidden(self._hidden_zone_names() | t)

    def _vis_isolate(self):
        t = self._vis_targets()
        if t:
            self._set_hidden(self._outline_zone_names() - t)

    def _vis_show_all(self):
        self._set_hidden(set())

    def _zone_name_of(self, f):
        zof = self.zone_of_face()
        return self.state["zones"][zof[f]]["name"] if f in zof else DEFAULT_ZONE

    def _outline_clicked(self, item, _col):
        key = item.data(0, Qt.UserRole)
        if not key:
            return
        kind, val = key[0], key[1]
        if kind == "data":  # geometry / surface mesh / volume mesh row: show it
            self.display_mode.setCurrentIndex(val)
            return
        if kind == "group":
            mode = {"geometry": 0}.get(val)
            if mode is not None:
                self.display_mode.setCurrentIndex(mode)
            return
        if kind == "face":
            self.selection = [val]
        elif kind == "type":
            self.selection = [f for z in self._outline_zone_items() if z.parent() is item
                              for f in self._zone_faces(z.text(0))]
        else:
            z = [z for z in self.state["zones"] if z["name"] == val]
            self.selection = list(z[0]["faces"]) if z else self.unassigned_faces()
        self._update_selection_label()
        self._redraw()

    def _outline_changed(self, *_):
        self._redraw()
        self._apply_rules()

    def _zone_row_clicked(self, row, _c):
        z = self.state["zones"][row]
        self.selection = list(z["faces"])
        self.cb_zone_name.setCurrentText(z["name"])
        self.cb_zone_type.setCurrentIndex(max(0, self.cb_zone_type.findData(z["type"])))
        self._update_selection_label()
        self._redraw()

    def assign_selection(self, name=None, ztype=None):
        name = (name or self.cb_zone_name.currentText()).strip().replace(" ", "_")
        ztype = ztype or self.cb_zone_type.currentData()
        if not name or not self.selection:
            return self._error("En az bir yüz seçin ve bir bölge adı girin.")
        if name == DEFAULT_ZONE:
            return self._error(f"'{DEFAULT_ZONE}' adı atanmamış yüzler için ayrılmıştır.")
        sel = set(self.selection) - self.boi_faces()  # faces of a BOI solid are no boundary
        if not sel:
            return self._error("Seçili yüzler etki gövdesi (BOI) katısına ait; bölgeye atanamaz.")
        for z in self.state["zones"]:
            z["faces"] = [f for f in z["faces"] if f not in sel]
        zone = next((z for z in self.state["zones"] if z["name"] == name), None)
        if zone is None:
            zone = {"name": name, "type": ztype, "faces": []}
            self.state["zones"].append(zone)
        zone["type"] = ztype
        zone["faces"] = sorted(set(zone["faces"]) | sel)
        self.state["zones"] = [z for z in self.state["zones"] if z["faces"]]
        self.selection = []
        self._prune_periodics()
        self._force_periodic_types()
        self._refresh_lists()
        self._mark(T_ZONES, "done", T_PERIODIC)
        self._redraw()

    def _delete_zone(self):
        r = self.tbl_zones.currentRow()
        if r < 0:
            return
        name = self.state["zones"][r]["name"]
        if name in self._periodic_zone_names():
            self.log(f"'{name}' bölgesi bir periyodik çiftin parçası; çift de kaldırıldı.")
        del self.state["zones"][r]
        self._prune_periodics()
        self._refresh_lists()
        self._mark(T_ZONES, "done", T_PERIODIC)
        self._redraw()

    # ------------------------------------------------------------------ periodic pairs
    def _zone_faces(self, name):
        if name == DEFAULT_ZONE:
            return self.unassigned_faces()
        z = next((z for z in self.state["zones"] if z["name"] == name), None)
        return list(z["faces"]) if z else []

    def _periodic_zone_names(self, skip=None):
        return {p[k] for i, p in enumerate(self.state["periodics"]) if i != skip for k in ("a", "b")}

    def _diag(self):
        b = self.bbox
        return float(np.linalg.norm(np.array(b[3:]) - np.array(b[:3]))) if b else 1.0

    def _side(self, name):
        """SideGeom of the faces of a zone (cached)."""
        faces = tuple(sorted(self._zone_faces(name)))
        key = (name, faces, id(self.cad))
        g = self._side_cache.get(key)
        if g is None:
            if len(self._side_cache) > 24:
                self._side_cache.clear()
            pts, tris, ftag = self.cad
            g = SideGeom(pts, tris, ftag, faces, self._diag())
            if self.faces and all(f in self.faces for f in faces):
                g.cad = [(f, np.asarray(self.faces[f]["com"], dtype=float), float(self.faces[f]["area"]))
                         for f in faces]
            b = self.bbox
            g.bbox_centre = (np.array(b[:3]) + np.array(b[3:])) / 2.0
            self._side_cache[key] = g
        return g

    def _per_spec(self):
        n = self.sp_per_n.value()
        return {"a": self.cb_per_a.currentText(), "b": self.cb_per_b.currentText(),
                "kind": self.cb_per_kind.currentData(), "origin": [s.value() for s in self.sp_per_origin],
                "axis": [s.value() for s in self.sp_per_axis], "angle": self.sp_per_angle.value(),
                "shift": [s.value() for s in self.sp_per_shift], "n": n}

    def _per_set_status(self, text, level="info"):
        self.lbl_per_status.setText(text)
        self.lbl_per_status.setObjectName({"ok": "statusOk", "warn": "statusWarn", "bad": "statusBad",
                                           "info": "statusInfo"}[level])
        self.lbl_per_status.style().unpolish(self.lbl_per_status)
        self.lbl_per_status.style().polish(self.lbl_per_status)

    def _per_kind_visibility(self):
        rot = self.cb_per_kind.currentData() == "rotational"
        f = self._per_form
        for wdg, vis in ((self.sp_per_origin[0].parentWidget(), rot), (self.sp_per_axis[0].parentWidget(), rot),
                         (self.sp_per_angle, rot), (self.sp_per_n, rot), (self.sp_per_shift[0].parentWidget(), not rot)):
            wdg.setVisible(vis)
            lab = f.labelForField(wdg)
            if lab is not None:
                lab.setVisible(vis)

    @staticmethod
    def _per_n_of(angle):
        return _nice_angle(angle)[1]

    def _per_apply(self, spec):
        """Fill the transformation widgets without triggering the edit handlers."""
        self._per_busy = True
        try:
            self.cb_per_kind.setCurrentIndex(max(0, self.cb_per_kind.findData(spec["kind"])))
            for sps, key in ((self.sp_per_origin, "origin"), (self.sp_per_axis, "axis"), (self.sp_per_shift, "shift")):
                for sp, val in zip(sps, spec.get(key, (0, 0, 0))):
                    sp.setValue(float(val))
            self.sp_per_angle.setValue(float(spec.get("angle", 0.0)))
            self.sp_per_n.setValue(int(spec.get("n") or self._per_n_of(float(spec.get("angle", 0.0)))))
            self._per_kind_visibility()
        finally:
            self._per_busy = False

    def _per_zones_changed(self, *_):
        if self._per_busy:
            return
        a, b = self.cb_per_a.currentText(), self.cb_per_b.currentText()
        if a and b and a != b and self.cad is not None:
            if not self._per_touched:
                self._per_auto_timer.start()
            else:
                self._per_set_status("Dönüşüm elle düzenlendi; bu bölgeler için yeniden hesaplamak üzere "
                                     "'Dönüşümü Algıla'ya basın.", "warn")
        else:
            self._per_set_status("")
        self._per_schedule_preview()

    def _per_kind_edited(self, *_):
        self._per_kind_visibility()
        if not self._per_busy:
            self._per_touched = True
            self._per_schedule_preview()

    def _per_field_edited(self, *_):
        if not self._per_busy:
            self._per_touched = True
            self._per_set_status("Dönüşüm elle düzenlendi.", "info")
            self._per_schedule_preview()

    def _per_angle_edited(self, *_):
        if self._per_busy:
            return
        self._per_busy = True
        try:
            self.sp_per_n.setValue(self._per_n_of(self.sp_per_angle.value()))
        finally:
            self._per_busy = False
        self._per_touched = True
        self._per_set_status("Dönüşüm elle düzenlendi.", "info")
        self._per_schedule_preview()

    def _per_n_edited(self, n):
        if self._per_busy or n <= 0:
            return
        self._per_busy = True
        try:
            sign = -1.0 if self.sp_per_angle.value() < 0 else 1.0
            self.sp_per_angle.setValue(sign * 360.0 / n)
        finally:
            self._per_busy = False
        self._per_touched = True
        self._per_set_status("Dönüşüm elle düzenlendi.", "info")
        self._per_schedule_preview()

    def _per_list_selected(self, row):
        if row < 0 or row >= len(self.state["periodics"]):
            return
        p = self.state["periodics"][row]
        self._per_busy = True
        try:
            for cb, key in ((self.cb_per_a, "a"), (self.cb_per_b, "b")):
                cb.setCurrentText(p[key])
        finally:
            self._per_busy = False
        self._per_apply(p)
        self._per_touched = False
        if self.cad is not None:
            ok, msgs, rel = self.validate_pair(p)
            self._per_set_status(("Çift geçerli: " if ok else "Çiftte sorun var: ") + " ".join(msgs or ["artık, sınır "
                                 f"kutusu köşegeninin {rel:.2g} katı."]), "ok" if ok else "bad")
        self._per_schedule_preview()

    def _per_auto_detect(self):
        a, b = self.cb_per_a.currentText(), self.cb_per_b.currentText()
        if a and b and a != b and not self._per_touched and self.cad is not None and not self._per_busy:
            self.detect_periodic_pair()

    def detect_periodic_pair(self, a=None, b=None):
        """Detect the transformation that maps zone 1 onto zone 2 and put it into the fields. Returns the result."""
        a = a or self.cb_per_a.currentText()
        b = b or self.cb_per_b.currentText()
        names = self.all_zone_names()
        if self.cad is None or not self.faces:
            self._per_set_status("Önce bir geometri içe aktarın.", "bad")
            return None
        if not a or not b or a == b or a not in names or b not in names:
            self._per_set_status("Önce iki farklı bölge seçin.", "bad")
            return None
        self.setCursor(Qt.BusyCursor)
        try:
            res = detect_periodic(self._side(a), self._side(b))
        finally:
            self.unsetCursor()
        self._per_res = res
        if res["kind"] == "rotational":
            self._per_apply(res)
        else:
            self._per_apply({"kind": "translational", "shift": res["shift"], "angle": self.sp_per_angle.value()})
        self._per_touched = False
        if res["kind"] == "rotational":
            what = (f"dönel, açı {res['angle']:.6g}°" + (f" (N = {res['n']} sektör)" if res["n"] else "") +
                    f", eksen ({res['axis'][0]:.6g}, {res['axis'][1]:.6g}, {res['axis'][2]:.6g}), merkez "
                    f"({res['origin'][0]:.6g}, {res['origin'][1]:.6g}, {res['origin'][2]:.6g})")
        else:
            what = f"öteleme ({res['shift'][0]:.6g}, {res['shift'][1]:.6g}, {res['shift'][2]:.6g})"
        if res["ok"]:
            txt = (f"Algılandı: {what}. Artık {res['res_max']:.3g} (sınır kutusu köşegeninin {res['rel']:.2g} katı)" +
                   (f"; not: {res['warn']}." if res.get("warn") else "."))
            self._per_set_status(txt, "ok")
        else:
            txt = ("Algılanamadı: " + res["note"] + ". Alanlar en iyi adaya ayarlandı ve düzenlenebilir.")
            self._per_set_status(txt, "bad")
        self.log(f"Periyodik {a} -> {b}: " + txt)
        self._per_schedule_preview()
        return res

    def validate_pair(self, spec):
        """Check a periodic pair: zones exist and differ, same number of CAD faces, same total area, and the
        transformation maps zone a onto zone b (or b onto a; the backend accepts either sense).
        Returns (ok, [problems], residual / bounding-box diagonal or None)."""
        a, b = spec.get("a", ""), spec.get("b", "")
        msgs = []
        names = self.all_zone_names()
        if not a or not b:
            msgs.append("İki bölge seçin.")
        elif a == b:
            msgs.append("İki taraf farklı bölgeler olmalı.")
        for n in (a, b):
            if n and n not in names:
                msgs.append(f"'{n}' bölgesi yok.")
        if msgs:
            return False, msgs, None
        if DEFAULT_ZONE in (a, b):
            msgs.append("Önce periyodik yüzleri adlandırılmış bölgelere atayın.")
            return False, msgs, None
        if self.cad is None or not self.faces:
            return False, ["Geometri içe aktarılmadı."], None
        fa, fb = self._zone_faces(a), self._zone_faces(b)
        if len(fa) != len(fb):
            msgs.append(f"Bölgelerin CAD yüzü sayıları farklı ({a}: {len(fa)}, {b}: {len(fb)}).")
        aa = sum(self.faces[f]["area"] for f in fa if f in self.faces)
        ab = sum(self.faces[f]["area"] for f in fb if f in self.faces)
        if abs(aa - ab) > PER_AREA_TOL * max(aa, ab, 1e-300):
            msgs.append(f"Toplam alanlar farklı ({a}: {aa:.6g}, {b}: {ab:.6g}).")
        if spec["kind"] == "rotational" and np.linalg.norm(np.asarray(spec["axis"], dtype=float)) < 1e-12:
            msgs.append("Dönme ekseni sıfır vektör.")
            return False, msgs, None
        A, B = self._side(a), self._side(b)
        diag = self._diag()
        tol = PER_TOL * diag + PER_SAG_FACTOR * max(A.sag, B.sag)  # display tessellations: allow their chord error
        R, t = spec_to_rt(spec)
        mx, _ = residual(R, t, A, B, tol)
        Rw, tw = R, t
        if mx > tol:  # the opposite sense is accepted by the backend as well
            mx2, _ = residual(R.T, -R.T @ t, A, B, tol)
            if mx2 < mx:
                mx, Rw, tw = mx2, R.T, -R.T @ t
        rel = mx / diag
        cad = pair_cad_test(R, t, A, B)
        if cad is not None and not cad[0] and not msgs:
            msgs.append(f"CAD yüzleri bu dönüşümle eşleşmiyor (ağ üretici de aynı denetimi yapar): {'; '.join(cad[2])}.")
        if mx > tol:
            if cad is not None and cad[0] and mx <= PER_SOFT_TOL * diag:
                return True, [f"CAD yüz merkezleri ve alanları eşleşiyor; görüntü üçgenlemeleri arasında {mx:.3g} fark "
                              f"var (izin {tol:.3g}), bu ağ üretimini etkilemez."], rel
            msgs.append(f"Dönüşüm '{a}' bölgesini '{b}' bölgesine taşımıyor: en büyük uzaklık {mx:.4g} "
                        f"(sınır kutusu köşegeninin {rel:.2g} katı, üçgenleme payı dahil izin {tol:.3g})"
                        f"{worst_place(Rw, tw, A, B, tol)}.")
        return not msgs, msgs, rel

    def _confirm(self, text, accept="Yine de ekle"):
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Warning)
        box.setWindowTitle(APP_NAME)
        box.setText(text)
        yes = box.addButton(accept, QtWidgets.QMessageBox.AcceptRole)
        box.addButton("Vazgeç", QtWidgets.QMessageBox.RejectRole)
        box.exec_()
        return box.clickedButton() is yes

    def add_periodic(self, spec=None, validate=True):
        if spec is None:
            spec = self._per_spec()
        spec = dict(spec)
        if not spec["a"] or not spec["b"] or spec["a"] == spec["b"]:
            return self._error("Periyodik çift için iki farklı bölge seçin.")
        if DEFAULT_ZONE in (spec["a"], spec["b"]):
            return self._error("Önce periyodik yüzleri adlandırılmış bölgelere atayın.")
        used = self._periodic_zone_names()
        for n in (spec["a"], spec["b"]):
            if n in used:
                return self._error(f"'{n}' bölgesi zaten bir periyodik çiftte. Önce o çifti kaldırın.")
        if validate:
            ok, msgs, rel = self.validate_pair(spec)
            if not ok:
                self.log("Periyodik çift kontrolü başarısız: " + " ".join(msgs))
                if not self._confirm("Periyodik çift geçerli değil:\n\n- " + "\n- ".join(msgs) +
                                     "\n\nArka uç büyük olasılıkla başarısız olur. Yine de eklensin mi?"):
                    return None
            spec["residual"] = None if rel is None else float(rel)
        if spec.get("kind") == "rotational":
            spec["n"] = int(spec.get("n") or self._per_n_of(float(spec["angle"])))
        self.state["periodics"].append(spec)
        self._force_periodic_types()
        self._refresh_lists()
        self._mark(T_PERIODIC, "done", T_LOCAL)
        self.lst_per.setCurrentRow(len(self.state["periodics"]) - 1)
        self.log(f"Periyodik çift {spec['a']} <-> {spec['b']} eklendi" +
                 (f" (artık: sınır kutusu köşegeninin {spec['residual']:.2g} katı)" if spec.get("residual") is not None
                  else "") + ".")
        return spec

    def _force_periodic_types(self):
        """Zones of a periodic pair are patches (the backend turns them into cyclic patches): no walls, no layers."""
        for z in self.state["zones"]:
            if z["name"] in self._periodic_zone_names() and z["type"] != "patch":
                self.log(f"'{z['name']}' bölgesi bir periyodik çiftin parçası: türü {z['type']} yerine patch yapıldı.")
                z["type"] = "patch"

    def _prune_periodics(self):
        """Remove the pairs whose zones no longer exist (deleted or emptied)."""
        names = {z["name"] for z in self.state["zones"]}
        keep = []
        for p in self.state["periodics"]:
            gone = [n for n in (p["a"], p["b"]) if n not in names]
            if gone:
                self.log(f"Periyodik çift {p['a']} <-> {p['b']} kaldırıldı: '{gone[0]}' bölgesi artık yok.")
            else:
                keep.append(p)
        if len(keep) != len(self.state["periodics"]):
            self.state["periodics"] = keep
            self._per_ov_key = None
            self.viewer.clear_overlay()
            self._tani_overlay(restore=True)

    def per_use_selection(self, side):
        """Create / update the zone periodic_<k>a (side 1) or periodic_<k>b (side 2) from the selected faces."""
        if not self.selection:
            return self._error("Önce bu tarafın yüzlerini 3B görünümde seçin (tıklama, Ctrl+tıklama ekler).")
        other = self.cb_per_b.currentText() if side == 1 else self.cb_per_a.currentText()
        cur = (self.cb_per_a if side == 1 else self.cb_per_b).currentText()
        used = self._periodic_zone_names()
        names = {z["name"] for z in self.state["zones"]}
        pat = re.compile(r"^periodic_(\d+)([ab])$")
        want = "a" if side == 1 else "b"
        m, k = pat.match(cur), None
        if m and m.group(2) == want and cur not in used:
            name = cur  # update the zone chosen for this side
        else:
            mo = pat.match(other)
            if mo and mo.group(2) != want and f"periodic_{mo.group(1)}{want}" not in used:
                k = int(mo.group(1))  # complete the pair of the other side
            else:
                nums = [int(pat.match(n).group(1)) for n in names | used if pat.match(n)]
                k = 1
                while k in nums:
                    k += 1
            name = f"periodic_{k}{want}"
        for z in self.state["zones"]:
            if z["name"] == name and name not in used:
                z["faces"] = []  # update = replace the faces
        self.assign_selection(name, "patch")
        self._per_busy = True
        try:
            (self.cb_per_a if side == 1 else self.cb_per_b).setCurrentText(name)
        finally:
            self._per_busy = False
        self._per_touched = False
        self.log(f"Bölge {name} (patch) = yüzler {self._zone_faces(name)}")
        self._per_zones_changed()
        return name

    def _periodics_ready(self):
        """Validate every pair before meshing; True when meshing may go on."""
        bad = []
        for p in self.state["periodics"]:
            ok, msgs, rel = self.validate_pair(p)
            if not ok:
                bad.append(f"{p['a']} <-> {p['b']}: " + " ".join(msgs))
            else:
                self.log(f"Periyodik çift {p['a']} <-> {p['b']} kontrol edildi: artık, sınır kutusu köşegeninin {rel:.2g} katı.")
        if not bad:
            return True
        self.log("Periyodik çift kontrolü başarısız: " + " | ".join(bad))
        return self._confirm("Bu periyodik çiftler geçerli değil:\n\n- " + "\n- ".join(bad) +
                             "\n\nArka uç büyük olasılıkla başarısız olur. Yine de ağ üretilsin mi?", "Yine de üret")

    def _per_schedule_preview(self):
        self._per_timer.start()

    def _per_preview(self):
        """Highlight the two zones of the pair being set up and draw side 1 mapped onto side 2 (translucent) with the
        rotation axis. Only while the periodic task is shown; the overlay geometry is rebuilt only when it changes."""
        self._per_timer.stop()
        a, b = self.cb_per_a.currentText(), self.cb_per_b.currentText()
        names = self.all_zone_names()
        hl, key = {}, None
        if (self.task_list.currentRow() == T_PERIODIC and self.cad is not None and a and b and a != b
                and a in names and b in names and DEFAULT_ZONE not in (a, b)):
            hl = {a: PER_COL_A, b: PER_COL_B}
            sp = self._per_spec()
            key = (a, b, tuple(sorted(self._zone_faces(a))), sp["kind"],
                   tuple(sp["origin"]) + tuple(sp["axis"]) + (sp["angle"],) if sp["kind"] == "rotational"
                   else tuple(sp["shift"]), id(self.cad))
        if key != self._per_ov_key:
            self._per_ov_key = key
            if key is None:
                self.viewer.clear_overlay()
                self._tani_overlay(restore=True)  # the diagnosis set comes back when the preview releases the overlay
            else:
                self.viewer.set_overlay(self._per_overlay_items(a, sp))
        if hl != self._per_hl:
            self._per_hl = hl
            self._redraw()

    def _per_overlay_items(self, a, sp):
        A = self._side(a)
        items = []
        if A.empty:
            return items
        R, t = spec_to_rt(sp)
        items.append((self._poly_from(A.V @ R.T + t, A.T), PER_COL_OVERLAY, PER_OVERLAY_OPACITY, 0))
        if sp["kind"] == "rotational" and np.linalg.norm(sp["axis"]) > 1e-12:
            u = np.asarray(sp["axis"], dtype=float)
            u = u / np.linalg.norm(u)
            o = np.asarray(sp["origin"], dtype=float)
            lo, hi = np.array(self.bbox[:3]), np.array(self.bbox[3:])
            corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
            sc = (corners - o) @ u
            pad = 0.1 * max(sc.max() - sc.min(), 1e-9)
            line = vtk.vtkLineSource()
            line.SetPoint1(*(o + u * (sc.min() - pad)))
            line.SetPoint2(*(o + u * (sc.max() + pad)))
            line.Update()
            items.append((line.GetOutput(), PER_COL_AXIS, 1.0, 3.0))
        return items

    def add_local(self, spec=None):
        if spec is None:
            k = ["face", "body", "boi"][self.cb_loc_kind.currentIndex()]
            spec = {"kind": k, "size": self.sp_loc_size.value(), "zone": self.cb_loc_zone.currentText(),
                    "body": int((self.cb_loc_body.currentText() or "1").split()[0]),
                    "box": [s.value() for s in self.sp_boi_lo] + [s.value() for s in self.sp_boi_hi]}
            if k == "boi":
                spec["source"] = self.cb_boi_src.currentData()
                if spec["source"] == "file":
                    spec["file"] = self._import_boi_file(self.ed_boi_file.text().strip())
                    if not spec["file"]:
                        return
                elif spec["source"] == "volume" and not self._check_volume_boi(spec["body"]):
                    return
                elif spec["source"] == "volume" and self.volume_names.get(spec["body"]):
                    spec["name"] = self.volume_names[spec["body"]]  # shown in the list (the cfg uses the id)
        if spec["kind"] == "face" and not spec["zone"]:
            return self._error("Yüz boyutu için bir bölge seçin.")
        self.state["local"].append(spec)
        if spec["kind"] == "boi" and spec.get("source") == "volume":
            self._strip_boi_faces_from_zones()
        self._refresh_lists()
        self._mark(T_LOCAL, "done", T_SURFACE)
        self._after_local_change(spec)

    def _after_local_change(self, spec=None):
        if spec is not None and spec["kind"] == "boi" and spec.get("source") == "file":
            self._queue_boi(spec["file"])
        if self.boi_volume_ids():
            self._redraw()  # BOI faces leave the zone assignment and the picking

    def _check_volume_boi(self, vid):
        ids = {v for v, _ in self.volumes}
        if len(ids) <= 1:
            self._error("İçe aktarılan geometride tek katı var; gövdelerinden hiçbiri etki gövdesi olamaz.")
            return False
        if vid not in ids:
            self._error(f"Gövde {vid} içe aktarılan geometride yok.")
            return False
        if vid in self.boi_volume_ids():
            self._error(f"Gövde {vid} zaten bir etki gövdesi.")
            return False
        if ids <= (self.boi_volume_ids() | {vid}):
            self._error("Geometrinin en az bir katısı ağlanmalı; tüm gövdeler etki gövdesi olamaz.")
            return False
        return True

    def _auto_boi_from_names(self):
        """Solids named BOI... (v33.9 backend: 'VOLUME <id> <V> name <ad>') become 'boiBody volume' entries with an
        automatic default size; their faces leave the zones (and periodic pairs). The last fluid solid is never marked.
        Returns the added entries."""
        s = self.state
        add, note = boi_auto.auto_boi_entries(self.volume_names, [v for v, _ in self.volumes], self.boi_volume_ids(),
                                              self.sp_max.value(), self.sp_min.value())
        if note:
            self.log("UYARI: " + note)
        if not add:
            return []
        s["local"].extend(add)
        if not self.facevol:
            self.log("NOT: arka uç yüz -> katı eşlemesini (FACEVOL) bildirmedi; BOI yüzleri bölgelerden çıkarılamadı.")
        self._strip_boi_faces_from_zones()
        self.log(boi_auto.describe(add))
        return add

    def _strip_boi_faces_from_zones(self):
        """Faces of 'boiBody volume' solids leave the zones (and so the periodic pairs); emptied zones and the pairs
        and layer choices that used them go too. Logged."""
        s = self.state
        s["zones"], removed = boi_auto.strip_faces(s["zones"], self.boi_faces())
        if removed:
            self.log("NOT: etki gövdesi yüzleri bölgelerden çıkarıldı (akış sınırı değiller): " +
                     "; ".join(f"{n}: {', '.join(map(str, f))}" for n, f in removed.items()))
            self._prune_periodics()
            chosen = {z["name"] for z in s["zones"]}
            s["layers"]["zones"] = [z for z in s["layers"]["zones"] if z in chosen or z == DEFAULT_ZONE]
        return removed

    def _import_boi_file(self, src):
        """Bring a BOI file into the working folder as boi_<n>.step (SCDOC converted, STEP copied, like the main
        geometry which is stored as <workdir>/geometry.step). Returns the file name relative to the working folder."""
        if not src or not os.path.isfile(src):
            self._error("BOI dosyası bulunamadı: " + (src or "(yok)"))
            return ""
        wd = self.workdir()
        if not wd or not os.path.isdir(wd):
            self._error("Önce geometriyi içe aktarın: BOI dosyası çalışma klasörüne kopyalanır.")
            return ""
        used = {os.path.basename(l.get("file", "")) for l in self.state["local"]}
        n = 1
        while f"boi_{n}.step" in used or os.path.exists(os.path.join(wd, f"boi_{n}.step")):
            n += 1
        name = f"boi_{n}.step"
        dst = os.path.join(wd, name)
        if is_scdoc(src):
            try:
                text, _manifest = convert_scdoc(src)
            except Exception as exc:  # noqa: BLE001
                self._error("SCDOC dosyası bağımsız CAD okuyucusuyla okunamadı.\n"
                            "BOI'yi SpaceClaim'den STEP olarak dışa aktarıp o dosyayı kullanın.\n\nAyrıntı: " + str(exc))
                return ""
            with open(dst, "w", encoding="ascii") as f:
                f.write(text)
            if self.state["unit"] != "mm":
                self.log("UYARI: SCDOC dosyaları milimetre STEP'e dönüştürülür, ancak geometri birimi "
                         f"{self.state['unit']}.")
        else:
            shutil.copyfile(src, dst)
        self.log(f"BOI dosyası {os.path.basename(src)}, {name} olarak kaydedildi")
        return name

    def _remove_from(self, key, widget):
        r = widget.currentRow()
        if r >= 0:
            gone = self.state[key][r]
            del self.state[key][r]
            if key == "periodics":
                self._per_ov_key = None
                self.viewer.clear_overlay()
                self._tani_overlay(restore=True)
            self._refresh_lists()
            if key == "periodics":  # nothing of the removed pair stays in the panel or the view
                for cb in (self.cb_per_a, self.cb_per_b):
                    cb.blockSignals(True)
                    cb.setCurrentIndex(-1)
                    cb.blockSignals(False)
                self._per_touched = False
                self._per_set_status("")
                self._per_preview()
            self._mark(T_PERIODIC if key == "periodics" else T_LOCAL, "done", T_SURFACE)
            if key == "local" and gone["kind"] == "boi" and gone.get("source") == "volume":
                self._redraw()

    # ------------------------------------------------------------------ bodies of influence (display)
    def boi_path(self, l):
        p = l.get("file", "")
        return p if os.path.isabs(p) else os.path.join(self.workdir(), p)

    @staticmethod
    def _poly_from(pts, tris):
        pd = vtk.vtkPolyData()
        vp = vtk.vtkPoints()
        vp.SetData(nps.numpy_to_vtk(np.ascontiguousarray(pts, dtype=np.float64), deep=True))
        pd.SetPoints(vp)
        legacy = np.hstack([np.full((len(tris), 1), 3, dtype=np.int64), np.asarray(tris, dtype=np.int64)]).ravel()
        ca = vtk.vtkCellArray()
        ids = nps.numpy_to_vtkIdTypeArray(np.ascontiguousarray(legacy), deep=True)
        if hasattr(ca, "ImportLegacyFormat"):
            ca.ImportLegacyFormat(ids)
        else:
            ca.SetCells(len(tris), ids)
        pd.SetPolys(ca)
        return pd

    def _update_boi_display(self):
        polys = []
        for l in self.state["local"]:
            if l["kind"] != "boi":
                continue
            src = l.get("source", "box")
            try:
                if src == "box":
                    b = l["box"]
                    key, owner = ("box", tuple(b)), None
                    if key not in self._boi_pd:
                        cube = vtk.vtkCubeSource()
                        cube.SetBounds(b[0], b[3], b[1], b[4], b[2], b[5])
                        cube.Update()
                        self._boi_pd[key] = (owner, cube.GetOutput())
                elif src == "file":
                    data = self._boi_cache.get(l.get("file", ""))
                    key, owner = ("file", l.get("file", "")), data
                    if data is None:
                        continue
                    if key not in self._boi_pd or self._boi_pd[key][0] is not data:
                        self._boi_pd[key] = (owner, self._poly_from(*data))
                elif src == "volume" and self.cad is not None and self.facevol:
                    pts, tris, face = self.cad
                    ids = sorted(f for f, v in self.facevol.items() if v == int(l["body"]))
                    key, owner = ("volume", tuple(ids)), self.cad
                    if key not in self._boi_pd or self._boi_pd[key][0] is not owner:
                        sel = np.isin(face, ids)
                        self._boi_pd[key] = (owner, self._poly_from(pts, tris[sel]) if sel.any() else None)
                else:
                    continue
                if self._boi_pd[key][1] is not None:
                    polys.append(self._boi_pd[key][1])
            except Exception as exc:  # noqa: BLE001
                self.log(f"UYARI: bir etki gövdesi gösterilemiyor: {exc}")
        self.viewer.set_boi(polys)

    def _queue_boi(self, name):
        if name and name not in self._boi_cache and name not in self._boi_pending:
            self._boi_pending.append(name)
        QtCore.QTimer.singleShot(0, self._pump_boi)

    def _queue_all_boi(self):
        for l in self.state["local"]:
            if l["kind"] == "boi" and l.get("source") == "file":
                self._queue_boi(l.get("file", ""))

    def _pump_boi(self):
        """Tessellate the next queued BOI file; one backend run at a time (runs started later wait for the queue)."""
        if self.busy() or not self._boi_pending:
            return
        name = self._boi_pending.pop(0)
        path = name if os.path.isabs(name) else os.path.join(self.workdir(), name)
        if not os.path.isfile(path):
            self.log(f"UYARI: BOI dosyası {path} bulunamadı; gösterilmiyor.")
            return self._pump_boi()
        if not self.workdir() or not os.path.isdir(self.workdir()) or not self.backend or not os.path.isfile(self.backend):
            self.log("UYARI: arka uç veya çalışma klasörü yok; etki gövdeleri gösterilmiyor.")
            self._boi_pending = []
            return
        out = os.path.splitext(name)[0] + ".vtk"
        self.run_backend(["--tessellate", name, out], lambda ok, _o, n=name, o=out: self._boi_done(ok, n, o),
                         f"Etki gövdesi yüzeylere ayrılıyor: {name}")

    def _boi_done(self, ok, name, out):
        vtk_path = out if os.path.isabs(out) else os.path.join(self.workdir(), out)
        try:
            if not ok:
                raise RuntimeError("arka uç çalıştırması başarısız")
            pts, tris, _face = self._read_vtk(vtk_path)
            self._boi_cache[name] = (pts, tris)
        except Exception as exc:  # noqa: BLE001  (missing / unreadable VTK file must not crash the GUI)
            self.log(f"UYARI: etki gövdesi {name} gösterilemiyor: {exc}")
        self._update_boi_display()

    @staticmethod
    def _parse_facevol(out):
        """Optional backend lines 'FACEVOL <faceId> <volumeId>' -> {face: volume}; {} when absent."""
        m = {}
        for line in out.splitlines():
            p = line.split()
            if len(p) >= 3 and p[0] == "FACEVOL":
                try:
                    m[int(p[1])] = int(p[2])
                except ValueError:
                    pass
        return m

    def apply_layers(self):
        self._collect_widgets()
        self._mark(T_LAYERS, "done", T_VOLUME)
        L = self.state["layers"]
        val = {"transition": f"geçiş oranı {L['transition']:g}", "aspectRatio": f"en-boy oranı {L['aspectRatio']:g}",
               "firstHeight": f"ilk yükseklik {L['firstHeight']:g}",
               "firstHeightRel": f"ilk yükseklik {L['firstHeightRel']:g} × hücre boyu",
               "lastRatio": f"son katman oranı (h1 {L['firstHeight']:g}, oran {L['transition']:g})"}[L["mode"]]
        method, _ = bl_settings.effective_method(L, bool(self.state["periodics"]))
        self.log("Sınır tabakaları: " + (f"{L['n']} katman, {val}, büyüme {L['growth']:g}, yöntem "
                                         f"{'BL-önce' if method == 'first' else 'eski'}, bölgeler: "
                                         f"{', '.join(self._layer_zones()) or 'yok'}" if L["enabled"] else "kapalı"))
        err = bl_settings.check_layers(L, bool(self.state["periodics"]))
        if err:
            self.log("UYARI: " + err)

    def _layer_zones(self):
        walls = self.wall_zone_names()
        chosen = [z for z in self.state["layers"]["zones"] if z in walls]
        return chosen or walls

    # ------------------------------------------------------------------ backend
    def workdir(self):
        return self.state["workdir"]

    def _convert_scdoc_dialog(self):
        src, _ = QtWidgets.QFileDialog.getOpenFileName(self, "SpaceClaim belgesi", "", "SpaceClaim belgeleri (*.scdoc *.scdocx)")
        if not src:
            return
        dst, _ = QtWidgets.QFileDialog.getSaveFileName(self, "STEP olarak kaydet", os.path.splitext(src)[0] + "_exact.step",
                                                       "STEP dosyaları (*.step)")
        if not dst:
            return
        try:
            text, manifest = convert_scdoc(src)
            with open(dst, "w", encoding="ascii") as f:
                f.write(text)
            with open(dst + ".json", "w", encoding="utf-8") as f:
                json.dump(manifest, f, ensure_ascii=False, indent=1)
        except Exception as exc:
            return self._error("SCDOC dönüştürme başarısız: " + str(exc))
        self.log(f"{dst} yazıldı ({len(manifest['face_identities'])} yüz; her STEP yüzü SpaceClaim kimliğini ad olarak taşır) "
                 f"ve {os.path.basename(dst)}.json (adlandırılmış seçimler: {', '.join(manifest['named_selections']) or 'yok'})")

    def _choose_backend(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "MiHAD Mesher arka uç programı")
        if p:
            self.backend = p
            self._apply_rules()

    def run_backend(self, args, on_done, label, task=None, cleanup=None, detach=False, role=None):
        """Start the backend asynchronously (QProcess); on_done(ok, output) runs when it ends (not after a cancel).
        task: workflow task shown as running; cleanup(): called after a cancel (staged outputs are discarded).
        detach: run as a detached job (pmgui.detjob) that survives closing the GUI; role: 'surface' | 'volume'."""
        if self.proc is not None:
            return self._error("Bir ağ oluşturma işi zaten çalışıyor.")
        self._stop_walls()
        self._wt = None
        if not self.backend or not os.path.isfile(self.backend):
            return self._error("MiHAD Mesher arka uç programı bulunamadı. Dosya > Arka uç programını seç... ile belirtin.")
        if self.cb_mesher.currentData() == "mimesh" and backend_lacks_mimesh(self.backend):
            return self._error("Seçili arka uç programında MiMesh yok (OCCT'li polyMesher derlemesi gerekir). Ağ üretici "
                               "olarak Gmsh'i seçin ya da Dosya > Arka uç programını seç... ile OCCT'li polyMesher'i belirtin.")
        if detach and job_watch is not None and os.environ.get("POLYMESHER_DETACH", "1") != "0":
            return self._run_detached(args, on_done, label, task, cleanup, role)
        self.log(f"\n>>> {label}")
        self._out, self._on_done = "", on_done
        self._cancelled = False
        self._job = {"task": task, "label": label, "rev": list(self._rev), "t0": time.monotonic(), "cleanup": cleanup}
        self.progress.setValue(0)
        self.lbl_job.setText(f"{label}: 0:00")
        self.statusBar().showMessage("")
        self.setCursor(Qt.BusyCursor)
        p = QtCore.QProcess(self)
        p.setProcessChannelMode(QtCore.QProcess.MergedChannels)
        p.setWorkingDirectory(self.workdir())
        p.readyReadStandardOutput.connect(self._proc_output)
        p.finished.connect(self._proc_finished)
        p.errorOccurred.connect(lambda e: self._proc_finished(-1, None) if e == QtCore.QProcess.FailedToStart else None)
        self.proc = p
        self._job_timer.start()
        self._refresh_tasks()
        p.start(self.backend, args)

    def _elapsed_text(self):
        if self._job is None:
            return ""
        t = int(time.monotonic() - self._job["t0"])
        return f"{t // 60}:{t % 60:02d}"

    def _job_tick(self):
        if self._job is None:
            self._job_timer.stop()
            return
        self.lbl_job.setText(f"{self._job['label']}: {self._elapsed_text()}")
        t = self._job["task"]
        if t is not None:
            it = self.task_list.item(t)
            it.setText(1, STATUS_TEXT["running"] + " " + self._elapsed_text())

    def cancel_job(self):
        """Stop the running backend job. Outputs are staged, so the previous valid results stay active and shown."""
        if self.proc is None:
            return
        if self._job and self._job.get("watch") and not self._confirm_stop_watched():
            return
        self._cancelled = True
        self.log("İptal isteniyor...")
        self.proc.kill()

    def _proc_output(self):
        if self.proc is None:
            return
        text = bytes(self.proc.readAllStandardOutput()).decode(errors="replace")
        self._out += text
        if self._bl_log is not None and self._job and (self._job.get("task") == T_VOLUME or self._job.get("watch")):
            self._bl_log.feed(text)
            self.stage_list.update_from(self._bl_log)
        watched = self._wt is not None and self._job is not None and self._job.get("watch")
        for line in text.splitlines():
            if line.startswith(("FACE ", "VOLUME ", "BBOX ", "MATCH ", "FACEVOL ")):
                continue
            if watched:
                self._watch_line(line)
            self.log(line)
            m = re.match(r"\[(\d)\]", line)
            if m:
                self.progress.setValue(int(m.group(1)))

    @staticmethod
    def error_summary(out, n=4):
        """A few lines of the backend output explaining a failure (error lines, else the last lines)."""
        keys = ("error", "fail", "invalid", "cannot", "could not", "exception", "terminate", "abort", "not found")
        lines = [l.strip() for l in out.splitlines() if l.strip() and
                 not l.startswith(("FACE ", "VOLUME ", "BBOX ", "MATCH ", "FACEVOL ", "[STAGE]"))]
        hits = [l for l in lines if any(k in l.lower() for k in keys)]
        pick = hits[-n:] if hits else lines[-n:]
        # the backend's diagnosis of the failure ([TANI] block: crossing CAD faces and the place) goes along
        tani, raw = [], out.splitlines()
        for i, l in enumerate(raw):
            if l.startswith("[TANI]"):
                tani.append(l.strip())
                for m in raw[i + 1:i + 8]:
                    if not m.startswith("    "):
                        break
                    tani.append(m.strip())
        if tani:
            pick = pick + ["", "Tanı:"] + tani
        return "\n".join(pick) or "(arka uç çıktı vermedi)"

    def _proc_finished(self, code, _status):
        if self.proc is None:
            return
        self._proc_output()
        detached = self._detached_finished(_status)
        self.proc.deleteLater()
        self.proc = None
        self.unsetCursor()
        job, self._job = self._job, None
        self._last_job = job
        self._job_timer.stop()
        took = int(time.monotonic() - job["t0"]) if job else 0
        took_s = f"{took // 60}:{took % 60:02d}"
        cb, self._on_done = self._on_done, None
        if self._bl_log is not None and job and (job.get("task") == T_VOLUME or job.get("watch")):
            self._bl_log.finish(cancelled=self._cancelled)
            self.stage_list.update_from(self._bl_log, finished=True)
            if self._cancelled:
                self.stage_list.lbl_head.setText("Aşamalar (iptal edildi)")
        if self._cancelled:
            self._cancelled = False
            self._chain = []
            self.progress.setValue(0)
            if detached:
                self._detached_collected(detached, job)
            if job and job.get("cleanup"):
                job["cleanup"]()
            self._stage_name = STAGE_DIR  # after an import into a side stage (a detached job owns STAGE_DIR)
            self.log(f"İptal edildi: {job['label'] if job else ''} ({took_s}). Önceki geçerli sonuçlar korunuyor.")
            self.lbl_job.setText(f"İptal edildi ({took_s})")
            self._refresh_tasks()
            QtCore.QTimer.singleShot(0, self._pump_boi)
            self._queue_walls()
            return
        ok = code == 0 and "RESULT:" in self._out
        self.progress.setValue(self.progress.maximum() if ok else 0)
        self.lbl_job.setText(("Bitti" if ok else "Başarısız") + f" ({took_s})")
        if not ok and job and job["task"] is not None:
            self._fail_info[job["task"]] = self.error_summary(self._out)
        if cb:
            cb(ok, self._out)
        self._chain_job_ended(job, ok)
        if job and job.get("task") == T_IMPORT:
            self._stage_name = STAGE_DIR  # after an import into a side stage (a detached job owns STAGE_DIR)
        if detached:
            self._detached_collected(detached, job)
        self._refresh_tasks()
        QtCore.QTimer.singleShot(0, self._pump_boi)  # start queued BOI tessellations
        self._queue_walls()

    def busy(self):
        return self.proc is not None

    # --- detached runs (pmgui.detjob): the backend survives closing the GUI; the GUI attaches to running jobs
    def _init_job_watch(self):
        """Watch strip (shown while a job of MiHAD / MCP is watched) and the scanner that attaches to jobs of the work
        folder: at start (DETJOB_WATCH, own job left running or finished while the GUI was closed) and later."""
        self._job_scanner = None
        if job_watch is None:
            return
        bar = QtWidgets.QFrame()
        bar.setObjectName("watchStrip")
        h = QtWidgets.QHBoxLayout(bar)
        h.setContentsMargins(self.sz.em(0.6), 2, self.sz.em(0.6), 2)
        self.lbl_watch = QtWidgets.QLabel("")
        self.lbl_watch.setAccessibleName("İzlenen iş")
        f = self.lbl_watch.font()
        f.setBold(True)
        self.lbl_watch.setFont(f)
        self.btn_release_watch = QtWidgets.QPushButton("İzlemeyi bırak")
        self.btn_release_watch.setToolTip("Bu işi izlemeyi bırak; iş arka planda sürer (durdurulmaz)")
        self.btn_release_watch.clicked.connect(self._release_watch)
        h.addWidget(self.lbl_watch, 1)
        h.addWidget(self.btn_release_watch)
        bar.setVisible(False)
        self.watch_strip = bar
        self.centralWidget().layout().insertWidget(1, bar)
        self._job_scanner = job_watch.JobScanner(lambda: (self.workdir(), self.project_file),
                                                 lambda: self.proc is None and not self._loading, self)
        self._job_scanner.jobFound.connect(self._attach_job)
        self._job_scanner.start()
        QtCore.QTimer.singleShot(0, self._job_scanner.scan)

    def _run_detached(self, args, on_done, label, task, cleanup, role):
        """run_backend as a detached job; returns False when it could not be started (run_backend then uses QProcess)."""
        wd = self.workdir()
        kind = role if role in ("surface", "volume") else None
        meta = {"role": role, "task": task, "label": label, "rev": list(self._rev),
                "fingerprint": self._fingerprint(kind) if kind else "", "stage": self._stage_name}
        try:
            job = detjob.start_chain(wd, job_watch.build_steps(self.backend, args, wd, os.path.join(wd, job_watch.LOG_NAME)),
                                     tool="polymesher", title=label, owner={"app": job_watch.GUI_APP, "pid": os.getpid()},
                                     meta=meta)
        except detjob.JobBusy as e:
            other = getattr(e, "job", None)
            self._error("Bu çalışma klasöründe başka bir arka plan işi sürüyor"
                        + (f" ({other.title}, {job_watch.owner_text(other)})" if other is not None else "")
                        + ". Bitmesini bekleyin ya da o işi durdurun.")
            return True
        except Exception as e:  # noqa: BLE001
            self.log(f"UYARI: arka plan işi başlatılamadı ({e}); iş bu programa bağlı çalıştırılıyor.")
            return False
        self.log(f"\n>>> {label}")
        self._out, self._on_done = "", on_done
        self._cancelled = False
        self._job = {"task": task, "label": label, "rev": list(self._rev), "t0": time.monotonic(), "cleanup": cleanup,
                     "job_id": job.job_id, "own": True, "role": role, "fingerprint": meta["fingerprint"]}
        self.progress.setValue(0)
        self.lbl_job.setText(f"{label}: 0:00")
        self.statusBar().showMessage("")
        self.setCursor(Qt.BusyCursor)
        self._watch_proc(job, True)
        if not getattr(job, "survives_parent_exit", True):
            self.log("UYARI: bu sistemde arka plan işi program kapanınca sonlanabilir (işletim sistemi iş nesnesi).")
        self._job_timer.start()
        self._refresh_tasks()
        return True

    def _watch_proc(self, job, own):
        p = job_watch.DetachedProc(job, self, from_start=True)
        p.readyReadStandardOutput.connect(self._proc_output)
        p.finished.connect(self._proc_finished)
        p.stateChanged.connect(self._watch_state)
        self.proc = p
        self._watch_info = {"job_id": job.job_id, "own": bool(own), "state": job.state, "title": job.title,
                            "owner": job_watch.owner_app(job), "job_dir": job.job_dir}
        if self._job_scanner is not None:
            self._job_scanner.mark_seen(job.job_id)
        if not own:
            self.lbl_watch.setText(f"İzleniyor: {job.title} ({job_watch.owner_text(job)})")
            self.btn_release_watch.setVisible(True)
            self.watch_strip.setVisible(True)

    def _watch_state(self, state):
        if self._watch_info is not None:
            self._watch_info["state"] = state
        if state == "stopping" and self._job:
            self.lbl_job.setText(f"{self._job['label']}: durduruluyor")

    def _attach_job(self, job, own):
        """Attach to a detached job (JobScanner.jobFound). own: a job of this GUI for this work folder - its result is
        taken over as after a normal run (on_done once, also when it finished while the GUI was closed); otherwise
        the job is only watched (log, stages, progress; at the end its mesh is shown, nothing is taken over)."""
        if job_watch is None or self.proc is not None:
            return False
        meta = job.meta or {}
        role = meta.get("role")
        on_done = {"surface": self._surface_done, "volume": self._volume_done}.get(role) if own else self._watched_done
        if on_done is None:
            self.log(f"NOT: arka plan işi {job.job_id} tanınmadı (rol: {role}); bağlanılmadı.")
            return False
        if own:
            # only the two known stage names: the job record is a file on disk (no path taken from it is cleaned)
            st = meta.get("stage")
            self._stage_name = st if st in (STAGE_DIR, STAGE_DIR + "_import") else STAGE_DIR
            label = meta.get("label") or job.title
        else:
            label = f"İzleniyor: {job.title}"
            self._reload_watched_settings()
            self._wt = {"running": None, "done": set(), "failed": None, "anchor": getattr(job, "anchor", "") or "",
                        "surf": None, "shown": False}
        start = job.started_ts or job.created_ts or time.time()
        self.log(f"\n>>> {label} (arka plan işi {job.job_id}, {job_watch.owner_text(job)}; "
                 + ("sürüyor" if job.active() else "program kapalıyken bitti") + ")")
        self._out, self._on_done = "", on_done
        self._cancelled = False
        self._job = {"task": meta.get("task") if own else None, "label": label, "rev": list(self._rev),
                     "t0": time.monotonic() - max(0.0, time.time() - float(start)),
                     "cleanup": self._clean_stage if own else None, "job_id": job.job_id, "own": bool(own),
                     "role": role, "fingerprint": meta.get("fingerprint", "") if own else "", "watch": not own}
        if role == "volume" or not own:
            self._bl_log = bl_log.BLLog()
            self.stage_list.reset(active=True)
            self.stage_list.setVisible(True)
            if own:
                self.bl_summary.clear()
                self.planar_summary.clear()
                self.volratio_summary.clear()
                self.tani_summary.clear()
        self.progress.setValue(0)
        self.lbl_job.setText(f"{label}: {self._elapsed_text()}")
        self._watch_proc(job, own)
        self._job_timer.start()
        self._refresh_tasks()
        return True

    def _detached_finished(self, info):
        """In _proc_finished: final JobInfo of a detached job (None for a QProcess run); a job stopped from outside
        counts as cancelled."""
        if job_watch is None or not isinstance(self.proc, job_watch.DetachedProc):
            return None
        info = info if info is not None and hasattr(info, "state") else self.proc.info
        if getattr(info, "state", "") == "lost":
            try:
                info = detjob.reap(info)
            except Exception:  # noqa: BLE001
                pass
            self.log("UYARI: arka plan işinin koşucusu kayboldu; iş başarısız sayıldı.")
        if getattr(info, "state", "") == "cancelled":
            self._cancelled = True
        self._last_watch = dict(self.proc.watch, anchor=getattr(info, "anchor", ""))
        if self._watch_info is not None:
            self._watch_info["state"] = getattr(info, "state", "")
        if self._watch_info is not None and not self._watch_info.get("own"):
            # a watched job of MiHAD / MCP ended: the strip stays as a reminder that this window only displays it -
            # meshes produced here are not handed back to MiHAD Workbench
            self.lbl_watch.setText(f"İzlenen iş bitti: {self._watch_info.get('title', '')}. Bu pencerede üretilen ağ "
                                   "MiHAD Workbench'e aktarılmaz; ayar değiştirmek için hücreyi Workbench'te "
                                   "Düzenle ile açın.")
            self.btn_release_watch.setVisible(False)
            self.watch_strip.setVisible(True)
        else:
            self.watch_strip.setVisible(False)
        return info

    def _detached_collected(self, info, job):
        """After the own job's result was handled: mark it collected (not handled again at the next start) and keep
        the job's settings fingerprint in the workflow record (settings changed meanwhile -> stale)."""
        if not job or not job.get("own"):
            return
        try:
            detjob.mark_collected(info, job_watch.GUI_APP)
        except Exception as e:  # noqa: BLE001
            self.log(f"UYARI: arka plan işi alındı olarak işaretlenemedi: {e}")
        kind, fp = job.get("role"), job.get("fingerprint")
        res = getattr(self, "_results", {})
        if fp and kind in ("surface", "volume") and kind in res:
            res[kind]["fingerprint"] = fp
            task = T_SURFACE if kind == "surface" else T_VOLUME
            if fp != self._fingerprint(kind) and self.status[task] == "done":
                self.log("NOT: iş başlatıldıktan sonra ayarlar değişmiş; sonuç güncel değil.")
                self._mark(task, "stale", task)
        try:
            detjob.prune(self.workdir(), keep=5)
        except Exception:  # noqa: BLE001
            pass

    def _watched_done(self, ok, out):
        """End of a watched (MiHAD / MCP) job: show its mesh only."""
        w = getattr(self, "_last_watch", {}) or {}
        bad = (not ok) or "MESH INVALID" in out
        written = self._written_polymesh(out, w.get("anchor"))
        if bad:
            # the job's permanent result folder (result_dir) still holds the PREVIOUS run's mesh after a failure:
            # only a mesh this run wrote itself (an invalid one stays in the stage folder) is shown
            pm = written
        elif w.get("result_dir"):
            pm = os.path.join(w["result_dir"], "constant", "polyMesh")
        else:
            pm = written
        self.log("İzlenen iş bitti" + (" (başarısız)." if not ok else " (ağ GEÇERSİZ)." if bad else "."))
        if self._wt is not None:
            if bad:
                t = self._wt["running"]
                if t is None:
                    t = T_VOLUME if T_SURFACE in self._wt["done"] else T_SURFACE
                self._wt["failed"] = t
                self._wt["done"].discard(t)
                self._fail_info[t] = self.error_summary(out)
            else:
                self._wt["done"].add(T_VOLUME)
            self._wt["running"] = None
            self._refresh_tasks()
        if bad and pm is None and self.mesh is not None and self._shown_rev.get(id(self.mesh)) == -1:
            self.log("NOT: bu koşu ağ yazmadı; görünümdeki ağ önceki izlenen koşunundur.")
        self._present_volume(out, pm)

    @staticmethod
    def _written_polymesh(out, anchor):
        """polyMesh folder the run wrote, from its log line '  wrote OpenFOAM mesh  <dir>' (<dir> is the case or
        already its constant/polyMesh; relative to the job's work folder), or None."""
        hits = re.findall(r"^\[CHT\]   toplam hucre .*?; vaka (.+?) \(constant/<bolge>/polyMesh", out, re.M) or \
            re.findall(r"^\s*wrote OpenFOAM mesh\s+(.+?)\s*$", out, re.M)
        if not hits:
            return None
        d = hits[-1].strip().strip('"')
        d = d if os.path.isabs(d) else os.path.join(anchor or "", d)
        d = os.path.normpath(d)
        if os.path.basename(d.rstrip("/\\")) != "polyMesh":
            d = os.path.join(d, "constant", "polyMesh")
        return d

    WATCH_SETTING_KEYS = ("sizing", "volume", "layers", "local", "zones", "periodics")

    PROJECT_WATCH_MS = 1500

    def _start_project_watch(self):
        """Canlı güncelleme: proje dosyası dışarıdan (MiHAD Workbench, MCP/ajan) değişince ayarlar pencere kapatılıp
        açılmadan panellere alınır. Geometri yeniden içe aktarılmaz; iş sürerken beklenir."""
        if getattr(self, "_proj_watch", None) is None:
            self._proj_watch = QtCore.QTimer(self, interval=self.PROJECT_WATCH_MS)
            self._proj_watch.timeout.connect(self._poll_project_file)
            self._proj_watch.start()

    def _poll_project_file(self):
        if self.proc is not None or getattr(self, "_loading", False) or self.cad is None:
            return
        if getattr(self, "_restore_after_import", None) is not None:
            return                                   # içe aktarma / kayıtlı sonuçların yüklenmesi sürüyor
        path = self.project_file
        if not path or not os.path.isfile(path):
            return
        try:
            mt = os.path.getmtime(path)
        except OSError:
            return
        if mt == getattr(self, "_project_mtime", None):
            return
        try:
            with open(path) as f:
                wf = (json.load(f) or {}).get("workflow")
        except (OSError, ValueError):
            return                                   # yarım yazılmış dosya: sonraki turda
        self._reload_watched_settings(reason="Proje dosyası dışarıdan değişti; ayarlar panellere alındı")
        saved = (wf or {}).get("status") if isinstance(wf, dict) else None
        if isinstance(saved, list):
            for t in (T_ZONES, T_PERIODIC, T_LOCAL, T_LAYERS):
                if t < len(saved) and saved[t] in ("done", "stale") and self.status[t] == "todo":
                    self.status[t] = "done"
        try:
            self._queue_all_boi()
        except Exception:  # noqa: BLE001 - görünüm yenilemesi yedektir
            pass
        self._refresh_tasks()
        self._redraw()

    def _reload_watched_settings(self, reason=None):
        """Before watching a job: if the project file changed on disk since it was loaded (MiHAD rewrites it with
        the settings of each run it starts), take its settings into the panels - only the settings, without
        importing the geometry again, so the window shows the settings the watched job runs with (e.g. the number of
        layers). Nothing is marked stale and nothing is saved."""
        path = self.project_file
        if not path or not os.path.isfile(path):
            return
        try:
            mt = os.path.getmtime(path)
        except OSError:
            return
        if mt == getattr(self, "_project_mtime", None):
            return
        try:
            with open(path) as f:
                loaded = json.load(f)
        except (OSError, ValueError) as exc:
            self.log(f"NOT: proje dosyası yeniden okunamadı ({exc}); paneller önceki ayarları gösteriyor.")
            return
        self._project_mtime = mt
        before = (self.state.get("layers") or {}).get("n")
        for k in self.WATCH_SETTING_KEYS:
            if k not in loaded:
                continue
            v = json.loads(json.dumps(loaded[k]))
            if k == "layers":
                v = bl_settings.normalize_layers(v)
            elif k == "sizing":
                v = run_settings.normalize_sizing(v)
            elif k == "volume":
                vol = dict(self.state.get("volume") or {})
                vol.update(v)
                v = dict(vol, **run_settings.normalize_volume(vol))
            elif k == "local":
                for l in v:
                    if l.get("kind") == "boi":
                        l.setdefault("source", "box")
            self.state[k] = v
        was, self._loading = self._loading, True
        try:
            self._refresh_all()
        finally:
            self._loading = was
        after = (self.state.get("layers") or {}).get("n")
        note = f" (katman sayısı {before} -> {after})" if before != after else ""
        self.log(f"{reason or 'İzlenen işin ayarları proje dosyasından yeniden okundu'}{note}.")

    # backend stages -> workflow tasks, for a watched job's progress in the task list
    WATCH_STAGE_TASK = {"SURFACE": T_SURFACE, "BL": T_LAYERS}
    WATCH_STAGE_SKIP = ("REGIONS",)  # between surface and layers: no task of its own

    def _watch_line(self, line):
        """One line of a watched job's log: '[STAGE] X begin/end' moves the task list along (SURFACE -> surface,
        BL -> layers, every later stage -> volume); at the end of SURFACE the saved surface mesh
        ('[SURFACE] kayit dosya="..."', surface.pmsurf) is read and shown, as after the GUI's own surface step."""
        wt = self._wt
        if line.startswith("[SURFACE] kayit dosya="):
            m = re.search(r'dosya="([^"]+)"', line)
            if m:
                wt["surf"] = m.group(1)
            return
        m = re.match(r"\[STAGE\] (\w+) (begin|end)\b", line)
        if not m:
            return
        stage, what = m.group(1), m.group(2)
        if stage in self.WATCH_STAGE_SKIP:
            return
        task = self.WATCH_STAGE_TASK.get(stage, T_VOLUME)
        if what == "begin":
            if task == T_SURFACE:  # a new pass of the chain (e.g. after AUTOREPAIR): its tasks start over
                wt["done"].clear()
                wt["failed"] = None
                # the window may have attached before MiHAD wrote this run's settings: look at the project file again
                self._reload_watched_settings()
            wt["running"] = task
            if task > T_SURFACE:  # a later stage: the surface stage is over
                wt["done"].add(T_SURFACE)
        else:
            if task != T_VOLUME:
                wt["done"].add(task)
            if wt["running"] == task and task != T_VOLUME:
                wt["running"] = None
            if stage == "SURFACE":
                self._show_watched_surface()
        self._refresh_tasks()

    def _show_watched_surface(self):
        """Show a watched job's surface mesh from its saved file (surface.pmsurf); nothing is copied or taken over."""
        wt = self._wt
        if wt is None or pmsurf is None:
            return
        anchor = wt.get("anchor") or self.workdir() or ""
        cands = []
        if wt.get("surf"):
            cands.append(wt["surf"] if os.path.isabs(wt["surf"]) else os.path.join(anchor, wt["surf"]))
        cands += [os.path.join(anchor, STAGE_DIR, SURF_SAVE), os.path.join(anchor, SURF_SAVE)]
        for f in cands:
            if not os.path.isfile(f):
                continue
            try:
                self.surf = pmsurf.read_pmsurf(f)
            except Exception as exc:  # noqa: BLE001
                self.log(f"NOT: izlenen işin yüzey ağı okunamadı ({os.path.basename(f)}: {exc})")
                continue
            wt["shown"] = True
            self._shown_rev[id(self.surf)] = -1  # not a result of this window's settings (view notice says so)
            self.lbl_surf.setText(f"{len(self.surf[1])} üçgen, {len(np.unique(self.surf[2]))} yüz (izlenen iş)")
            self.display_mode.setCurrentIndex(1)
            self._redraw()
            self.log(f"Yüzey ağı gösteriliyor: {len(self.surf[1]):,} üçgen (izlenen işin {os.path.basename(f)} dosyası)")
            return
        self.log("NOT: izlenen işin yüzey ağı dosyası bulunamadı; ağ iş bitince gösterilecek.")

    def _confirm_stop_watched(self):
        info = self._watch_info or {}
        r = QtWidgets.QMessageBox.question(
            self, APP_NAME, f"Bu iş başka bir program tarafından başlatıldı ({info.get('title', '')}).\n"
            "İş durdurulsun mu? Başlatan program işi başarısız/iptal olarak görür.",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
        return r == QtWidgets.QMessageBox.Yes

    def _release_watch(self):
        """'İzlemeyi bırak': stop watching the job; it keeps running and is not attached again in this session."""
        p = self.proc
        if job_watch is None or not isinstance(p, job_watch.DetachedProc):
            return
        p.detach()
        self._proc_output()
        p.deleteLater()
        self.proc, self._job, self._on_done = None, None, None
        self._job_timer.stop()
        self.unsetCursor()
        self.progress.setValue(0)
        self.lbl_job.setText("İzleme bırakıldı")
        self.watch_strip.setVisible(False)
        self._watch_info = None
        self._wt = None
        self.log("İzleme bırakıldı; iş arka planda sürüyor.")
        self._refresh_tasks()

    def _close_detached(self):
        """closeEvent with a detached job attached: no cancel - the job goes on and is taken over at the next start.
        Returns False when the user keeps the window open."""
        p = self.proc
        own = bool(self._job and self._job.get("own"))
        if own and getattr(p.job, "survives_parent_exit", True) is False \
                and not getattr(self, "_close_without_asking", False):
            r = QtWidgets.QMessageBox.question(
                self, APP_NAME, "Bu sistemde arka plan işi program kapanınca sonlanabilir. Yine de kapatılsın mı?",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
            if r != QtWidgets.QMessageBox.Yes:
                return False
        p.detach()
        if self._job_scanner is not None:
            self._job_scanner.stop()
        self.statusBar().showMessage("İş arka planda sürüyor")
        self.log("İş arka planda sürüyor" + ("; program yeniden açıldığında sonucu alınır." if own else "."))
        return True

    def _job_params_changed(self, task):
        """True when parameters of task changed while its job was running (the result is then already stale)."""
        j = self._last_job
        return bool(j) and j["rev"][task] != self._rev[task]

    # --- staged outputs: the backend writes into STAGE_DIR, results are moved into place only on success
    def _stage(self, *parts):
        return os.path.join(self.workdir(), self._stage_name, *parts)

    def _clean_stage(self):
        shutil.rmtree(self._stage(), ignore_errors=True)

    def _new_stage(self):
        self._clean_stage()
        os.makedirs(self._stage(), exist_ok=True)

    def _cfg_lines(self, surface_only, staged=False):
        self._collect_widgets()
        s = self.state
        scale = dict(UNITS)[s["unit"]]
        L = [f"# written by {APP_NAME} GUI", "geometry geometry.step", f"scale {scale:g}",
             f"minSize {s['sizing']['minSize']:g}", f"maxSize {s['sizing']['maxSize']:g}",
             f"growthRate {s['sizing']['growth']:g}", f"curvatureAngle {s['sizing']['curvAngle']:g}",
             f"faceSizing {s['sizing']['faceSizing']}", f"faceSizeRatio {s['sizing']['faceSizeRatio']:g}",
             f"featureAngle {s['volume']['featureAngle']:g}", f"maxNonOrtho {s['volume']['maxNonOrtho']:g}",
             f"maxSkewness {s['volume']['maxSkew']:g}", f"defaultPatch {DEFAULT_ZONE}",
             f"threads {s['volume']['threads']}"]
        if s["volume"].get("mesher", "mimesh") == "mimesh":
            L.append("mesher mimesh")
        dbg = s["volume"].get("debug", "off")
        if dbg in ("on", "full") and backend_supports_debug(self.backend):
            # report only, never the mesh; outside STAGE_DIR (relative to the work folder, the run's cwd) so that the
            # report of a failed run survives the clean-up of the staged outputs
            L.append(f"debug {dbg}")
            L.append(f"debugFile {DEBUG_DIR}/polyMesher_debug_{'yuzey' if surface_only else 'hacim'}.log")
        if float(s["volume"].get("maxCellSize", 0.0) or 0.0) > 0:
            L.append(f"maxCellSize {s['volume']['maxCellSize']:g}")
        if float(s["volume"].get("splitAngle", 0.0) or 0.0) > 0:  # keskin kenar hücre bölme eşiği (arka uç varsayılanı 215)
            L.append(f"splitAngle {s['volume']['splitAngle']:g}")
        L += run_settings.surface_cfg_lines(s["sizing"], self.wall_zone_names() if self.faces else None)
        for z in s["zones"]:
            L.append(f"patch {z['name']} type {z['type']} faces " + " ".join(map(str, z["faces"])))
        for p in s["periodics"]:
            if p["kind"] == "rotational":
                L.append("periodic {a} {b} rotational {o[0]:g} {o[1]:g} {o[2]:g} {x[0]:g} {x[1]:g} {x[2]:g} {ang:g}".format(
                    a=p["a"], b=p["b"], o=p["origin"], x=p["axis"], ang=p["angle"]))
            else:
                L.append("periodic {a} {b} translational {t[0]:g} {t[1]:g} {t[2]:g}".format(a=p["a"], b=p["b"], t=p["shift"]))
        for l in s["local"]:
            if l["kind"] == "face":
                L.append(f"faceSize {l['zone']} {l['size']:g}")
            elif l["kind"] == "body":
                L.append(f"bodySize {l['body']} {l['size']:g}")
            else:
                src = l.get("source", "box")
                if src == "file":
                    L.append(f"boiBody file \"{l['file']}\" {l['size']:g}")
                elif src == "volume":
                    L.append(f"boiBody volume {int(l['body'])} {l['size']:g}")
                else:
                    L.append("boi " + " ".join(f"{v:g}" for v in l["box"]) + f" {l['size']:g}")
        regions = self.regions_on() and not surface_only
        if regions:
            L += pm_cht.cfg_lines(s["regions"])
        if surface_only:
            if staged and backend_supports_surface_reuse(self.backend):
                # the run copy saves the surface (the user's surface.cfg stays as before: display only)
                L.append(f"surfaceSave {STAGE_DIR}/{SURF_SAVE}")
            L.append("surfaceOnly " + (f"{STAGE_DIR}/surface.vtk" if staged else "surface.vtk"))
        else:
            L += bl_settings.layer_cfg_lines(s["layers"], self._layer_zones(), bool(s["periodics"]))
            L += run_settings.volume_cfg_lines(s["volume"], s["sizing"], s["layers"], self._layer_zones(),
                                               bool(s["periodics"]))
            L.append(f"faceTetPolish {'on' if s['volume']['faceTetPolish'] else 'off'}")
            L.append(f"renumber {'on' if s['volume'].get('renumber', True) else 'off'}")
            if s["volume"].get("mesher", "mimesh") == "gmsh":  # Gmsh's tet mesher only (MiMesh: threads above)
                L.append(f"tetAlgorithm {s['volume']['tetAlgorithm']}")
                L.append(f"tetThreads {s['volume'].get('tetThreads', 1)}")
            # saved surface of the surface step: the backend re-uses it only if its fingerprint matches (a missing file
            # is not an error: the hand-run mesh.cfg still works without it)
            reuse = backend_supports_surface_reuse(self.backend) and not regions  # regions mesh their own surfaces
            fluent = s["volume"]["fluent"] and not regions  # a multi-region mesh is written for OpenFOAM only
            if reuse and self.workdir() and os.path.isfile(os.path.join(self.workdir(), SURF_SAVE)):
                L.append(f"surfaceLoad {SURF_SAVE}")
            if reuse and staged:
                L.append(f"surfaceSave {STAGE_DIR}/{SURF_SAVE}")
                L.append(f"output openfoam {STAGE_DIR}/foamCase")
                if fluent:
                    L.append(f"output fluent {STAGE_DIR}/fluent.msh")
            elif regions and staged:
                L.append(f"output openfoam {STAGE_DIR}/foamCase")
            else:
                L.append(f"output openfoam {s['volume']['foamCase']}")
                if fluent:
                    L.append(f"output fluent {s['volume']['fluentFile']}")
        return L

    def write_cfg(self, surface_only, staged=False):
        """Write surface.cfg / mesh.cfg (the user's copy, final output names: runnable by hand) or, with staged,
        the run copy in STAGE_DIR whose outputs go into STAGE_DIR. Returns the path."""
        L = self._cfg_lines(surface_only, staged)
        name = "surface.cfg" if surface_only else "mesh.cfg"
        path = self._stage(name) if staged else os.path.join(self.workdir(), name)
        with open(path, "w") as f:
            f.write("\n".join(L) + "\n")
        return path

    def _commit_surface(self):
        os.replace(self._stage("surface.vtk"), os.path.join(self.workdir(), "surface.vtk"))
        self._commit_saved_surface()

    def _commit_saved_surface(self):
        """Move the saved surface mesh of the staged run (if the backend wrote one) next to surface.vtk."""
        src = self._stage(SURF_SAVE)
        if os.path.isfile(src):
            try:
                os.replace(src, os.path.join(self.workdir(), SURF_SAVE))
            except OSError as e:  # not fatal: the next volume run meshes the surface again
                self.log(f"UYARI: kayıtlı yüzey ağı taşınamadı ({e})")

    def _log_surface_reuse(self, log):
        """Turkish line about the saved surface mesh (re-used / meshed again and why) in the console."""
        d = getattr(log, "surface_reuse", None) if log is not None else None
        if d:
            self.log(bl_log.surface_reuse_text(d))

    def _commit_volume(self, suffix=""):
        """Move the staged OpenFOAM polyMesh (and the Fluent file) into place; suffix '_invalid' keeps an invalid mesh
        apart from the active one. Returns the polyMesh folder used."""
        wd, V = self.workdir(), self.state["volume"]
        src = self._stage("foamCase", "constant", "polyMesh")
        case = V["foamCase"] + suffix
        dst = os.path.join(wd, case, "constant", "polyMesh")
        if pm_cht.read_summary(self._stage("foamCase")) is not None:
            pm_cht.commit(self._stage("foamCase"), os.path.join(wd, case), self._stage("eski"))
            return dst
        if os.path.isdir(src):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            old = None
            if os.path.exists(dst):
                old = self._stage("polyMesh_old")
                shutil.rmtree(old, ignore_errors=True)
                os.replace(dst, old)
            os.replace(src, dst)
            pm_cht.retire(os.path.join(wd, case))
            if old:
                shutil.rmtree(old, ignore_errors=True)
            self._commit_side_file(self._stage("foamCase", planar_view.FILE),
                                   os.path.join(wd, case, planar_view.FILE))
            # diagnosis summary of the run (the sets moved with constant/polyMesh); an older copy never stays
            self._commit_side_file(self._stage("foamCase", pm_tani.FILE), os.path.join(wd, case, pm_tani.FILE))
        if V["fluent"] and os.path.isfile(self._stage("fluent.msh")):
            target = V["fluentFile"]
            if suffix:
                root, ext = os.path.splitext(target)
                target = root + suffix + ext
            target = os.path.join(wd, target)
            os.makedirs(os.path.dirname(target) or wd, exist_ok=True)
            os.replace(self._stage("fluent.msh"), target)
            self._commit_side_file(self._stage("fluent_" + planar_view.FILE),
                                   os.path.splitext(target)[0] + "_" + planar_view.FILE)
        return dst

    def _commit_side_file(self, src, dst):
        """Move a file the backend writes next to the mesh (duzlem_parcalar.json) into place with it; when this run
        did not write it, an older copy is removed so that it is never matched with the new mesh."""
        try:
            if os.path.isfile(src):
                os.replace(src, dst)
            elif os.path.isfile(dst):
                os.remove(dst)
        except OSError as e:
            self.log(f"UYARI: {os.path.basename(dst)} taşınamadı ({e})")

    # ------------------------------------------------------------------ workflow actions
    def _browse_geometry(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Geometri seç", "",
                                                     "CAD dosyaları (*.step *.stp *.STEP *.STP *.scdoc *.scdocx);;"
                                                     "STEP dosyaları (*.step *.stp *.STEP *.STP);;SpaceClaim belgeleri "
                                                     "(*.scdoc *.scdocx);;Tüm dosyalar (*)")
        if p:
            self.ed_geom.setText(p)
        return p

    def _browse_and_show(self):
        self._goto_task(T_IMPORT)
        self._browse_geometry()

    def _import_action(self):
        self._goto_task(T_IMPORT)
        self.import_geometry()

    def import_geometry(self, keep_setup=False):
        self._collect_widgets()
        s = self.state
        if not os.path.isfile(s["geometry"]):
            return self._error("Geometri dosyası bulunamadı: " + (s["geometry"] or "(yok)"))
        # a folder holding another geometry's project is never reused (it would overwrite that project's files)
        wd, note = project_paths.choose_workdir(s["geometry"], s["workdir"])
        if note:
            self.log("NOT: " + note)
        if wd != s["workdir"]:
            s["workdir"] = wd
            self.ed_workdir.setText(wd)
        os.makedirs(s["workdir"], exist_ok=True)
        if job_watch is not None and job_watch.stage_in_use(s["workdir"]):
            self._stage_name = STAGE_DIR + "_import"  # a detached run's outputs are in STAGE_DIR: leave them alone
        self._new_stage()
        dst = self._stage("geometry.step")
        args = ["--tessellate", os.path.join(self._stage_name, "geometry.step"), os.path.join(self._stage_name, "cad.vtk")]
        named = {}
        staged = ["geometry.step", "cad.vtk"]
        if is_scdoc(s["geometry"]):
            # SpaceClaim document: analytic CAD -> STEP, face identities for the name matching
            try:
                text, manifest = convert_scdoc(s["geometry"])
            except Exception as exc:  # unsupported geometry, damaged file, missing reader package ...
                return self._error("SCDOC dosyası bağımsız CAD okuyucusuyla okunamadı "
                                   "(desteklenen: düzlem, silindir, koni, torus ve dönel yüzlü tek katı gövde).\n"
                                   "Modeli SpaceClaim'den STEP olarak dışa aktarıp o dosyayı açın.\n\nAyrıntı: " + str(exc))
            with open(dst, "w", encoding="ascii") as f:
                f.write(text)
            with open(self._stage("geometry_scdoc.json"), "w", encoding="utf-8") as f:
                json.dump({k: manifest[k] for k in ("source", "source_sha256", "step_sha256", "named_selections",
                                                    "body_name", "document_units", "face_record_monikers")}, f, indent=1)
            write_face_identities(manifest, self._stage("face_identities.txt"))
            named = dict(manifest["named_selections"])
            args.append(os.path.join(self._stage_name, "face_identities.txt"))
            staged += ["geometry_scdoc.json", "face_identities.txt"]
            self.cb_unit.blockSignals(True)
            self.cb_unit.setCurrentText("mm")  # the generated STEP is imported in millimetres
            self.cb_unit.blockSignals(False)
            s["unit"] = "mm"
            self.log(f"SCDOC okundu: gövde '{manifest['body_name']}', {len(manifest['face_identities'])} yüz, "
                     f"{len(named)} adlandırılmış seçim")
        else:
            shutil.copyfile(s["geometry"], dst)
        self._import_args = (keep_setup, named, staged)
        self.run_backend(args, self._import_done, "Geometriyi İçe Aktar", T_IMPORT, self._clean_stage)

    def _zones_from_named_selections(self, out):
        """Create the boundary zones from the SCDOC Named Selections (faces matched by the backend)."""
        tag_of = {}
        for line in out.splitlines():
            p = line.split()
            if line.startswith("MATCH ") and len(p) == 3:
                tag_of[p[2]] = int(p[1])
            elif line.startswith("MATCHERROR"):
                self.log("UYARI: adlandırılmış seçimler uygulanmadı - " + line[len("MATCHERROR"):].strip())
                return ""
        if not tag_of:
            self.log("UYARI: arka uç yüz eşleşmesi döndürmedi; adlandırılmış seçimler uygulanmadı "
                     "(polyMesher.exe güncel mi?).")
            return ""
        used, zones, notes = set(), [], []
        for name, monikers in self.named_selections.items():
            clean = re.sub(r"[^A-Za-z0-9_.\-]", "_", name)
            faces = sorted(tag_of[m] for m in monikers if m in tag_of)
            dup = [f for f in faces if f in used]
            faces = [f for f in faces if f not in used]
            if dup:
                notes.append(f"{clean}: {len(dup)} yüz zaten önceki bir seçime ait")
            if clean == DEFAULT_ZONE:  # these faces stay unassigned = the default wall zone of the same name
                continue
            if not faces:
                continue
            used.update(faces)
            zones.append({"name": clean, "type": zone_type_from_name(clean), "faces": faces})
        self.state["zones"] = zones
        for n in notes:
            self.log("NOT: " + n)
        return "\nAdlandırılmış seçimler: " + ", ".join(f"{z['name']} ({z['type']}, {len(z['faces'])})" for z in zones)

    def _import_done(self, ok, out):
        keep_setup, named, staged = self._import_args
        if not ok:
            self._clean_stage()
            self.status[T_IMPORT] = "failed" if not self.faces else self.status[T_IMPORT]
            return self._error("Geometri içe aktarılamadı - konsola bakın.\n\n" + self.error_summary(out))
        for name in staged:  # the new geometry becomes active only now
            os.replace(self._stage(name), os.path.join(self.workdir(), name))
        self._clean_stage()
        try:
            project_paths.write_marker(self.workdir(), self.state["geometry"])
        except OSError as e:
            self.log(f"UYARI: kaynak geometri işareti yazılamadı ({e})")
        s = self.state
        if not keep_setup:
            s["zones"], s["periodics"], s["local"] = [], [], []
            s["regions"] = pm_cht.default_regions()
            s["layers"]["zones"] = []
        self.named_selections = named
        self.faces, self.volumes = {}, []
        self.facevol = self._parse_facevol(out)
        self.facevol_all = boi_auto.parse_facevol_all(out.splitlines())
        self.volume_names = boi_auto.parse_volume_names(out.splitlines())
        for line in out.splitlines():
            p = line.split()
            if line.startswith("BBOX "):
                self.bbox = [float(x) for x in p[1:7]]
            elif line.startswith("VOLUME "):
                self.volumes.append((int(p[1]), float(p[2])))
            elif line.startswith("FACE "):
                self.faces[int(p[1])] = {"type": p[2], "area": float(p[3]), "com": [float(x) for x in p[4:7]],
                                         "label": " ".join(p[7:])}
        if not self.volume_names and len(self.volumes) > 1:
            # v33.9 oncesi arka uc katı adı yazmaz: adlar STEP metninden (katı sayısı eşitse, dosya sırasıyla)
            self.volume_names = boi_auto.fallback_volume_names(s.get("geometry"), [v for v, _ in self.volumes])
            if self.volume_names:
                self.log("NOT: katı adları STEP dosyasından okundu (arka uç ad vermedi): " +
                         ", ".join(f"{v} {n}" for v, n in sorted(self.volume_names.items())))
        *cad, self.cad_normals = self._read_vtk(os.path.join(self.workdir(), "cad.vtk"), with_normals=True)
        self.cad = tuple(cad)
        self.surf = self.mesh = self._cht = None
        self.mesh_invalid = False
        self._side_cache, self._per_ov_key = {}, None
        self.viewer.clear_overlay()
        self._tani_ov = False
        self.tani_summary.clear()
        self.selection = []
        if not keep_setup:
            self.hidden_faces = set()
        b = self.bbox
        diag = float(np.linalg.norm(np.array(b[3:]) - np.array(b[:3])))
        self._loading = True
        if not keep_setup or self.state["sizing"]["maxSize"] <= 0:
            # defaults as in Fluent Meshing (watertight workflow): longest bounding-box edge / 40 and / 1024
            longest = float(max(b[3] - b[0], b[4] - b[1], b[5] - b[2]))
            # full precision (as Fluent: 193 mm -> 4.825 / 0.1884766), not rounded to 3 digits
            self.sp_max.setValue(longest / 40)
            self.sp_min.setValue(longest / 1024)
        if not keep_setup:
            P = NEW_GEOMETRY_PROFILE
            s["sizing"]["faceSizing"], s["sizing"]["narrowFaceCells"] = P["faceSizing"], P["narrowFaceCells"]
            s["volume"]["volumeSizeScale"], s["volume"]["maxVolumeRatio"] = P["volumeSizeScale"], P["maxVolumeRatio"]
            s["layers"]["n"] = P["layers_n"]
            self.cb_face_sizing.setCurrentText(P["faceSizing"])
            self.sp_narrow.setValue(P["narrowFaceCells"])
            self.sp_vol_scale.setValue(P["volumeSizeScale"])
            self.sp_vol_ratio.setValue(P["maxVolumeRatio"])
            self.sp_bl_n.setValue(P["layers_n"])
            self.log("Yeni geometri: Fluent esdegeri baslangic ayarlari uygulandi (yuz boyutlandirma local, dar yuz hucresi 1, "
                     "hacim boyut olcegi 0.8, komsu hacim orani siniri 20, 3 katman).")
        for sp, val in zip(self.sp_boi_lo + self.sp_boi_hi, b):
            sp.setValue(sig(val, 5))
        self.sp_loc_size.setValue(sig(diag / 80))
        self._loading = False
        self.lbl_geom.setText(f"{len(self.volumes)} katı, {len(self.faces)} yüz\n"
                              f"Sınır kutusu: ({b[0]:.4g}, {b[1]:.4g}, {b[2]:.4g}) - ({b[3]:.4g}, {b[4]:.4g}, {b[5]:.4g}) {s['unit']}\n"
                              f"Hacim: {sum(v for _, v in self.volumes):.6g} {s['unit']}³")
        self.status = ["todo"] * len(TASKS)
        self._rev = [r + 1 for r in self._rev]
        self._fail_info = {}
        self._mark(T_IMPORT)
        if self.named_selections and not self.state["zones"]:
            info = self._zones_from_named_selections(out)
            if info:
                self.lbl_geom.setText(self.lbl_geom.text() + info)
                self.log("Sınır bölgeleri SCDOC adlandırılmış seçimlerinden oluşturuldu - türlerini sonraki görevde kontrol edin.")
        if self.state["zones"] and (keep_setup or self.named_selections):
            self._mark(T_ZONES)
        self._auto_boi_from_names()
        self._regions_ready = True
        if self.boi_volume_ids() and not self.facevol:
            self.log("NOT: arka uç hangi yüzün hangi katıya ait olduğunu bildirmedi (FACEVOL); "
                     "katı etki gövdeleri ayrı gösterilemez.")
        self._refresh_lists()
        self._queue_all_boi()
        self.display_mode.setCurrentIndex(0)
        self._redraw(reset=True)
        hint = self._regions_hint()
        if hint:
            self.log("ÖNERİ: " + hint + " Kutu: Geometri görevi, 'Çok bölgeli ağ (akışkan + katı, CHT)'.")
        self.task_list.setCurrentRow(T_IMPORT if hint and not keep_setup else T_ZONES)
        if keep_setup and getattr(self, "_restore_after_import", None):
            restore, self._restore_after_import = self._restore_after_import, None
            self._restore_results(restore)

    @staticmethod
    def _read_vtk(path, with_normals=False):
        r = vtk.vtkPolyDataReader()
        r.SetFileName(path)
        r.ReadAllScalarsOn()
        r.Update()
        pd = r.GetOutput()
        if pd is None or pd.GetPoints() is None:
            raise IOError(f"{path} okunamadı")
        pts = nps.vtk_to_numpy(pd.GetPoints().GetData()).copy()
        tris = nps.vtk_to_numpy(pd.GetPolys().GetData()).reshape(-1, 4)[:, 1:].copy()
        face = nps.vtk_to_numpy(pd.GetCellData().GetArray("face")).copy()
        if with_normals:  # point normals of the CAD display model (None for older cad.vtk files)
            n = pd.GetPointData().GetNormals()
            return pts, tris, face, (None if n is None else nps.vtk_to_numpy(n).copy())
        return pts, tris, face

    def _check_sizes(self):
        if self.state["sizing"]["maxSize"] <= 0 or self.state["sizing"]["minSize"] <= 0:
            self._error("Minimum ve maksimum boyut pozitif olmalı.")
            return False
        return True

    def generate_surface(self):
        if not self.faces:
            return self._error("Önce bir geometri içe aktarın.")
        self._collect_widgets()
        if not self._check_sizes() or not self._periodics_ready():
            return
        err = run_settings.check_surface(self.state["sizing"], self.wall_zone_names())
        if err:
            return self._error("Yüzey boyut ayarları geçersiz:\n" + err)
        self.surf_summary.clear()
        self.write_cfg(True)  # user copy
        self._new_stage()
        cfg = self.write_cfg(True, staged=True)
        self.run_backend([os.path.relpath(cfg, self.workdir())], self._surface_done, "Yüzey Ağını Üret", T_SURFACE,
                         self._clean_stage, detach=True, role="surface")

    def _surface_done(self, ok, out):
        if not ok or not os.path.isfile(self._stage("surface.vtk")):
            self._clean_stage()
            self.status[T_SURFACE] = "failed"
            self._fail_info[T_SURFACE] = self.error_summary(out)
            return self._error("Yüzey ağı üretilemedi - önceki yüzey ağı korunuyor.\n\nHata özeti:\n"
                               + self._fail_info[T_SURFACE])
        try:
            self._commit_surface()
        except OSError as exc:  # e.g. surface.vtk locked by another program: the new result stays in the stage folder
            self.status[T_SURFACE] = "failed"
            return self._error(f"Yüzey ağı etkinleştirilemedi ({exc}); yeni sonuç {self._stage()} içinde duruyor.")
        self._clean_stage()
        try:
            self.surf = self._read_vtk(os.path.join(self.workdir(), "surface.vtk"))
        except Exception as exc:  # noqa: BLE001
            self.status[T_SURFACE] = "failed"
            return self._error(f"Yüzey ağı okunamadı: {exc}")
        self.lbl_surf.setText(f"{len(self.surf[1])} üçgen, {len(self.faces)} yüz")
        self.surf_summary.show_log(bl_log.BLLog().feed(out).finish())  # [SURF] lines of this run
        for t in (T_PERIODIC, T_LOCAL):
            if self.status[t] == "todo":
                self.status[t] = "done"
        changed = self._job_params_changed(T_SURFACE)
        self._shown_rev[id(self.surf)] = self._last_job["rev"][T_SURFACE] if self._last_job else self._rev[T_SURFACE]
        self._mark(T_SURFACE, "stale" if changed else "done", T_LAYERS)
        self._results_meta("surface")
        self.display_mode.setCurrentIndex(1)
        self._redraw()
        self.task_list.setCurrentRow(T_LAYERS)

    def generate_volume(self):
        if not self.faces:
            return self._error("Önce bir geometri içe aktarın.")
        self._collect_widgets()
        if not self._check_sizes() or not self._periodics_ready():
            return
        err = bl_settings.check_layers(self.state["layers"], bool(self.state["periodics"])) \
            if self._layer_zones() else ""
        if err:
            return self._error("Sınır tabakası ayarları geçersiz:\n" + err)
        err = run_settings.check_surface(self.state["sizing"], self.wall_zone_names()) or \
            run_settings.check_volume(self.state["volume"])
        if err:
            return self._error("Hacim ağı ayarları geçersiz:\n" + err)
        err = self._regions_error()
        if err:
            return self._error("Bölge ayarları geçersiz:\n" + err)
        self.write_cfg(False)  # user copy (final output names)
        self._new_stage()
        cfg = self.write_cfg(False, staged=True)
        self._bl_log = bl_log.BLLog()
        self.stage_list.reset(active=True)
        self.stage_list.setVisible(True)
        self.bl_summary.clear()
        self.planar_summary.clear()
        self.volratio_summary.clear()
        self.tani_summary.clear()
        self.run_backend([os.path.relpath(cfg, self.workdir())], self._volume_done, "Hacim Ağını Üret", T_VOLUME,
                         self._clean_stage, detach=True, role="volume")

    _RECORD_LABEL = {"bl": "BL kaydı", "run": "Çalışma kaydı"}

    def _commit_records(self, dest_dir):
        """Move the record files of the staged run (bl_kayit.json, polyMesher_kayit.json) to dest_dir; returns
        [(label, absolute path)]. The backend prints the paths relative to the work folder (inside STAGE_DIR)."""
        log = self._bl_log or bl_log.BLLog()
        if os.path.isdir(self._stage("foamCase", "cht_bolge")):  # multi-region run: the records stay with the regions
            return []
        found = dict(log.records())
        if "run" not in found and os.path.isfile(self._stage("foamCase", "polyMesher_kayit.json")):
            found["run"] = os.path.join(STAGE_DIR, "foamCase", "polyMesher_kayit.json")  # failed run: no [RECORD] line
        out = []
        for kind in ("bl", "run"):
            p = found.get(kind)
            if not p:
                continue
            src = p if os.path.isabs(p) else os.path.join(self.workdir(), p)
            dst = os.path.join(dest_dir, os.path.basename(src))
            try:
                if os.path.normpath(src) != os.path.normpath(dst):
                    os.makedirs(dest_dir, exist_ok=True)
                    os.replace(src, dst)
            except OSError as e:
                self.log(f"UYARI: kayıt dosyası taşınamadı ({src}): {e}")
                continue
            out.append((self._RECORD_LABEL[kind], dst))
        return out

    def _show_bl_result(self, records):
        log = self._bl_log
        if log is None:
            return
        layers = self.state["layers"]
        self.bl_summary.show_log(log, records, layers_requested=bool(layers["enabled"] and self._layer_zones()),
                                 unit=self.state.get("unit", ""))
        self.planar_summary.show_log(log)
        self.volratio_summary.show_log(log)
        self._bl_records = records

    def _volume_done(self, ok, out):
        if self._bl_log is None:  # job started without generate_volume (tests): parse the whole output
            self._bl_log = bl_log.BLLog().feed(out).finish()
        self._present_volume(out)
        written = "wrote OpenFOAM mesh" in out and (os.path.isdir(self._stage("foamCase", "constant", "polyMesh"))
                                                    or pm_cht.read_summary(self._stage("foamCase")) is not None)
        self._log_surface_reuse(self._bl_log)
        self._commit_saved_surface()  # a surface saved by this run is valid even when a later stage failed
        werr = bl_log.write_failure(self._bl_log)
        if werr is not None:
            # the files could not be written (disk full, file locked): not an invalid mesh - nothing is committed
            self._show_bl_result(self._commit_records(
                os.path.join(self.workdir(), self.state["volume"]["foamCase"] + "_basarisiz_kayit")))
            self._clean_stage()
            self.status[T_VOLUME] = "failed"
            self._fail_info[T_VOLUME] = "Başarısız aşama: Yazma (WRITE)\n" + werr
            return self._error(bl_log.write_failure_text(werr))
        if not written:
            self._show_bl_result(self._commit_records(
                os.path.join(self.workdir(), self.state["volume"]["foamCase"] + "_basarisiz_kayit")))
            self._clean_stage()
            self.status[T_VOLUME] = "failed"
            fst = self._bl_log.failed_stage()
            self._fail_info[T_VOLUME] = (f"Başarısız aşama: {fst.title} ({fst.name})\n" if fst else "") + \
                self.error_summary(out)
            return self._error("Hacim ağı üretilemedi - önceki geçerli ağ korunuyor ve gösteriliyor.\n\nHata özeti:\n"
                               + self._fail_info[T_VOLUME])
        # the backend reports an invalid mesh with a non-zero exit code: it is kept apart (<case>_invalid) and shown
        # for inspection; the active (previous valid) mesh on disk is not replaced
        suffix = "" if ok else "_invalid"
        try:
            pm_dir = self._commit_volume(suffix)
        except OSError as e:  # e.g. the case folder is open in another program: keep the new mesh in the stage folder
            self.status[T_VOLUME] = "failed"
            return self._error(f"Ağ yazıldı ancak etkinleştirilemedi ({e}); yeni ağ {self._stage()} içinde duruyor.")
        self._show_bl_result(self._commit_records(os.path.dirname(os.path.dirname(pm_dir))))
        self._clean_stage()
        try:
            mesh = self._load_case_mesh(os.path.dirname(os.path.dirname(pm_dir)))
        except Exception as e:  # noqa: BLE001
            self.status[T_VOLUME] = "failed"
            return self._error(f"Ağ yazıldı ancak gösterilemedi: {e}")
        self.mesh, self.mesh_invalid = mesh, not ok
        self._tani_refresh()
        for t in (T_ZONES, T_PERIODIC, T_LOCAL, T_SURFACE, T_LAYERS):
            if self.status[t] == "todo":
                self.status[t] = "done"
        self._shown_rev[id(self.mesh)] = self._last_job["rev"][T_VOLUME] if self._last_job else self._rev[T_VOLUME]
        self._show_regions()
        if ok:
            self._mark(T_VOLUME, "stale" if self._job_params_changed(T_VOLUME) else "done")
            self._results_meta("volume")
        else:
            self._fail_info[T_VOLUME] = "Ağ geçerlilik kontrollerini geçmedi; " + self.error_summary(out, 2)
            self._mark(T_VOLUME, "failed")
        self.display_mode.setCurrentIndex(2)
        self._redraw()
        if not ok:
            self._error("Ağ yazıldı ancak tüm geçerlilik kontrollerini geçmiyor - kalite raporuna bakın.\n"
                        f"İnceleme için '{self.state['volume']['foamCase']}_invalid' klasörüne yazıldı ve gösteriliyor; "
                        "etkin (önceki) ağ değiştirilmedi.")

    def _present_volume(self, out, polymesh_dir=None):
        """Show a volume run's result without taking it over: the quality report of its output and, with
        polymesh_dir, the mesh in the viewer (watched jobs of MiHAD / MCP). Statuses, workflow record and the stage
        folder are not touched. Returns the loaded mesh or None."""
        if "[CHT] ozet" in out:  # multi-region run: the closing summary instead of one region's report
            self.lbl_quality.setText(pm_cht.result_text(out))
        elif "[7] final mesh" in out:
            rep = bl_log.strip_tag_lines(out[out.index("[7] final mesh"):].splitlines()[1:])
            self.lbl_quality.setText("\n".join(l.strip() for l in rep if l.strip()))
        if not polymesh_dir:
            return None
        case = os.path.dirname(os.path.dirname(polymesh_dir))
        if "[CHT] ozet" not in out or pm_cht.read_summary(case) is None:
            case = None
        if case is None and not os.path.isfile(os.path.join(polymesh_dir, "faces")):
            self.log(f"NOT: izlenen işin ağı bulunamadı ({polymesh_dir}).")
            return None
        try:
            mesh = self._load_case_mesh(os.path.dirname(os.path.dirname(polymesh_dir)))
        except Exception as e:  # noqa: BLE001
            self.log(f"UYARI: izlenen işin ağı gösterilemedi: {e}")
            return None
        self.mesh, self.mesh_invalid = mesh, "MESH INVALID" in out
        self._tani_refresh()
        self._shown_rev[id(mesh)] = -1  # not a result of this window's settings
        self._show_regions()
        self.log(f"İzlenen işin ağı gösteriliyor (yalnız görüntüleme): {polymesh_dir}")
        self.display_mode.setCurrentIndex(2)
        self._redraw()
        return mesh

    # ------------------------------------------------------------------ diagnosis sets (pmgui.tani)
    def _tani_refresh(self):
        """Fill the diagnosis panel from <case>/polymesher_tani.json of the shown volume mesh; hidden when the case
        has no such file or it belongs to another mesh (older backend, clean mesh: everything as before)."""
        data = None
        m = self.mesh
        if m is not None:
            try:
                data = pm_tani.read(m.polymesh_dir, m.n_cells, m.n_faces)
            except Exception as e:  # noqa: BLE001 - display aid only
                self.log(f"NOT: {pm_tani.FILE} okunamadı ({e}).")
        self.tani_summary.show_data(data)
        if data is not None and self.tani_summary.data is not None:
            self.log(f"Tanı özeti okundu ({pm_tani.FILE}): {pm_tani.summary_text(data)}")
        self._tani_overlay()

    def _tani_overlay(self, restore=False):
        """Show / remove the chosen diagnosis set in the 3D view with the viewer overlay (the mechanism of the
        periodic preview). The periodic preview has priority while it is shown; the faces drawn are the outer faces
        of the cell set (or the faces of a face set, or of the selected table row). restore: the overlay was just
        cleared by its other user."""
        ts = getattr(self, "tani_summary", None)
        if ts is None:
            return
        if restore:
            self._tani_ov = False
        if getattr(self, "_per_ov_key", None) is not None:
            self._tani_ov = False  # the periodic preview replaced the overlay
            return
        m, k = self.mesh, ts.current_set()
        faces = None
        if ts.show_requested() and m is not None and k is not None:
            try:
                faces = pm_tani.highlight_faces(m, m.polymesh_dir, k, ts.selected_ids())
            except Exception as e:  # noqa: BLE001 - display aid only
                self.log(f"NOT: tanı kümesi gösterilemedi ({e}).")
            ts.set_note("" if faces is not None and len(faces) else
                        "Küme dosyası okunamadı ya da bu ağa ait değil; gösterilecek yüz yok.")
        elif ts.data is not None:
            ts.set_note("")
        if faces is None or not len(faces):
            if self._tani_ov:
                self.viewer.clear_overlay()
                self._tani_ov = False
            return
        offsets, conn = m.poly_arrays(faces)
        used, inv = np.unique(conn, return_inverse=True)  # only the points of the shown faces
        self.viewer.set_overlay([(self._polys_from(m.pts[used], offsets, inv), TANI_COL_OVERLAY, 1.0, 0)])
        self._tani_ov = True

    @staticmethod
    def _polys_from(pts, offsets, conn):
        """vtkPolyData of polygons given as (offsets (n+1), connectivity) into pts."""
        pd = vtk.vtkPolyData()
        vp = vtk.vtkPoints()
        vp.SetData(nps.numpy_to_vtk(np.ascontiguousarray(pts, dtype=np.float64), deep=True))
        pd.SetPoints(vp)
        n = len(offsets) - 1
        legacy = np.empty(len(conn) + n, dtype=np.int64)
        pos = np.asarray(offsets[:-1], dtype=np.int64) + np.arange(n)
        legacy[pos] = np.diff(offsets)
        mask = np.ones(len(legacy), dtype=bool)
        mask[pos] = False
        legacy[mask] = conn
        ca = vtk.vtkCellArray()
        ids = nps.numpy_to_vtkIdTypeArray(np.ascontiguousarray(legacy), deep=True)
        if hasattr(ca, "ImportLegacyFormat"):
            ca.ImportLegacyFormat(ids)
        else:
            ca.SetCells(n, ids)
        pd.SetPolys(ca)
        return pd

    # ------------------------------------------------------------------ drawing
    def _load_polymesh(self, polymesh_dir):
        """PolyMeshData of a case. Meshes with fewer faces than ViewerPrefs.big_mesh_faces load synchronously as
        always; bigger ones load in a worker thread with a modal progress dialog (cancellable) and in 'big' mode
        (cut data computed on demand, boundary-only display by default)."""
        scale = 1.0 / dict(UNITS)[self.state["unit"]]
        if declared_faces(polymesh_dir) < self.prefs.big_mesh_faces:
            m = PolyMeshData(polymesh_dir, scale)
        else:
            self.log(f"Büyük ağ: {polymesh_dir} arka planda yükleniyor.")
            t0 = time.perf_counter()
            m = bigmesh.run_with_progress(self, "Hacim ağı yükleniyor",
                                          lambda pr: PolyMeshData(polymesh_dir, scale, pr, big=True))
            self.log(f"Büyük ağ yüklendi: {m.n_cells:,} hücre, {m.n_faces:,} yüz, {time.perf_counter() - t0:.1f} s.".replace(",", "."))
        note = getattr(m, "planar_note", "")
        if note and note != "yok":
            self.log(f"NOT: {planar_view.FILE} kullanılmadı ({note}); yüzler parçalı gösteriliyor.")
        return m

    def _mesh_cut_ready(self, m):
        """Cell centres for the clipping plane of a big mesh: computed once, on demand, with progress."""
        if m.cc_ready:
            return True
        try:
            bigmesh.run_with_progress(self, "Kesit hazırlanıyor", lambda pr: m.ensure_cc(pr), "Hücre merkezleri")
        except bigmesh.LoadCancelled:
            self.log("Kesit hazırlığı iptal edildi.")
            return False
        return True

    def _wall_rgb(self):
        return rgb255(self.prefs.wall) if hasattr(self, "prefs") else COL_UNASSIGNED

    def _zone_rgb(self, i, z):
        """Display colour of zone i (zone colours, or the type colours of the 'Classic' scheme)."""
        if getattr(self, "prefs", None) is not None and self.prefs.color_scheme == "type":
            typ = "periodic" if z["name"] in self._periodic_zone_names() else z["type"]
            c = TYPE_COLORS.get(typ)
            return c if c is not None else self._wall_rgb()
        return PALETTE[i % len(PALETTE)]

    def _zone_color_by_name(self):
        col = {z["name"]: self._zone_rgb(i, z) for i, z in enumerate(self.state["zones"])}
        col[DEFAULT_ZONE] = self._wall_rgb()
        return col

    def _schedule_redraw(self, *_):
        self._redraw_timer.start()

    def _edges_allowed(self):
        mode = self.display_mode.currentIndex()
        return (mode == 2 and self.mesh is not None) or (mode >= 1 and self.surf is not None)

    def _redraw(self, reset=False):
        """Show the current display mode. The geometry is rebuilt only when the displayed set of faces changes
        (data, hidden zones, clipping plane); selection and zone colours only recolour."""
        self._redraw_timer.stop()
        self._draw(reset)
        self._update_view_notice()
        self._apply_rules()

    def _draw(self, reset=False):
        mode = self.display_mode.currentIndex()
        hidden = self._hidden_zone_names()
        edges = self.chk_edges.isChecked() and self._edges_allowed()
        v = self.viewer
        cut_rgb = rgb255(self.prefs.surface)
        if mode == 2 and self.mesh is not None:
            m = self.mesh
            names = [p[0] for p in m.patches]
            hid = [i for i, n in enumerate(names) if n in hidden]
            clip = None
            if self.clip_box.isChecked():
                clip = (self.clip_axis.currentIndex(), self.clip_slider.value() / 100.0, self.clip_flip.isChecked())
                if m.big and not self._mesh_cut_ready(m):  # cancelled: stay with the boundary view
                    clip = None
                    self.clip_box.blockSignals(True)
                    self.clip_box.setChecked(False)
                    self.clip_box.blockSignals(False)
            cmap = self._zone_color_by_name()
            table = np.array([cmap.get(n, self._wall_rgb()) for n in names] + [cut_rgb], dtype=np.uint8)
            merge = self.planar_merge_on() and m.planar_groups is not None
            key = ("volume", tuple(hid), clip, self.prefs.max_draw_faces if m.big else 0, merge)
            cap = f"Hacim ağı: {m.n_cells:,} hücre".replace(",", ".")
            if clip:
                cap += f"  |  kesit {'XYZ'[clip[0]]} %{int(round(clip[1] * 100))}" + (" (ters)" if clip[2] else "")
            v.set_caption(cap + getattr(self, "_draw_note", "") if self._draw_src is m and self._draw_key == key else cap)
            if self._draw_src is m and self._draw_key == key and v.set_colors(table[self._draw_ids]):
                v.set_edges(edges)
                if reset:
                    v.view("iso")
                return
            idx, zone = m.select(hid, clip)
            dec = m.big and len(idx) > self.prefs.max_draw_faces
            # PLANAR pieces of a face as one flat polygon (display only; not for the decimated copy, which drops the
            # face structure anyway); pos: the face each polygon stands for (the first piece of a merged group)
            pos, offsets, conn, normals, n_merged = m.display_polys(idx, merge and not dec)
            if n_merged:
                zone = zone[pos]
            self._draw_src, self._draw_key, self._draw_ids = m, key, zone
            self._draw_faces = idx[pos] if n_merged else idx
            drawn = v.set_polys(m.pts, offsets, conn, table[zone], edges, None, reset, decimate=dec, normals=normals)
            self._draw_note = (f"  |  seyreltilmiş görünüm: {drawn:,} / {len(idx):,} yüz (kesit veya bölge gizleme ile ayrıntı)"
                               .replace(",", ".")) if dec else ""
            v.set_caption(cap + self._draw_note)
            return
        data = self.surf if (mode >= 1 and self.surf is not None) else self.cad
        if data is None:
            self._draw_src = None
            v.set_caption("")
            return v.clear()
        v.set_caption((f"Yüzey ağı: {len(data[1]):,} üçgen" if data is self.surf else
                       f"Geometri: {len(self.faces)} yüz").replace(",", "."))
        pts, tris, face = data
        zof = self.zone_of_face()
        zones = self.state["zones"]
        names = [z["name"] for z in zones]
        boif = self.boi_faces()
        maxtag = int(max(self.faces)) + 1 if self.faces else 1
        ntab = max(maxtag, int(face.max()) if len(face) else 0) + 1
        # per CAD face tag: visible? colour?
        tag_vis = np.full(ntab, DEFAULT_ZONE not in hidden, dtype=bool)
        table = np.tile(np.array(self._wall_rgb(), dtype=np.uint8), (ntab, 1))
        zcol = [self._zone_rgb(i, z) for i, z in enumerate(zones)]
        for f, zi in zof.items():
            if 0 <= f < ntab:
                tag_vis[f] = names[zi] not in hidden
                if f <= maxtag:
                    table[f] = zcol[zi]
        for f in boif:
            if 0 <= f < ntab:
                tag_vis[f] = False
        for f in self._hidden_volume_faces():  # solids switched off in the region table
            if 0 <= f < ntab:
                tag_vis[f] = False
        for f in self.hidden_faces:  # faces hidden one by one (display only)
            if 0 <= f < ntab:
                tag_vis[f] = False
        for zname, col in self._per_hl.items():  # periodic preview: the two sides in two colours
            for f in self._zone_faces(zname):
                if 0 <= f <= maxtag:
                    table[f] = col
        for f in self.selection:
            if 0 <= f <= maxtag:
                table[f] = COL_SELECTED
        key = ("tris", np.flatnonzero(~tag_vis).tobytes())
        if self._draw_src is data and self._draw_key == key and v.set_colors(table[self._draw_ids]):
            v.set_edges(edges)
            if reset:
                v.view("iso")
            return
        vis = tag_vis[face]
        tris, face = tris[vis], face[vis]
        offsets = np.arange(0, 3 * len(tris) + 1, 3, dtype=np.int64)
        self._draw_src, self._draw_key, self._draw_ids = data, key, face
        pn = self.cad_normals if (data is self.cad and self.cad_normals is not None
                                  and len(self.cad_normals) == len(pts)) else None
        v.set_polys(pts, offsets, tris.ravel(), table[face], edges, face, reset, point_normals=pn)

    # ------------------------------------------------------------------ view commands
    def planar_merge_on(self):
        return self.act["planar_merge"].isChecked()

    def _planar_merge_toggled(self, on):
        m = self.mesh
        if m is not None and getattr(m, "planar_groups", None) is not None:
            self.log(f"Bölünmüş yüzler {'birleşik' if on else 'parçalı'} gösteriliyor "
                     f"({len(m.planar_groups):,} düzlem parça grubu).".replace(",", "."))
        if hasattr(self, "display_mode") and self.display_mode.currentIndex() == 2:
            self._redraw()

    def _set_perspective(self, on):
        self.viewer.set_projection(not on)

    def _set_axes(self, on):
        self.viewer.marker.SetEnabled(1 if on else 0)
        if on:
            self.viewer.marker.InteractiveOff()
        self.viewer.render()

    def apply_viewer_prefs(self, p, save=True):
        """Apply viewer preferences (colours, background, projection, axes) without touching the camera, the
        selection, the opacity or the clipping state; save them for the user."""
        self.prefs = p
        self.viewer.apply_prefs(p)
        self.act["persp"].blockSignals(True)
        self.act["persp"].setChecked(p.projection != "parallel")
        self.act["persp"].blockSignals(False)
        self.act["axes"].blockSignals(True)
        self.act["axes"].setChecked(p.axes)
        self.act["axes"].blockSignals(False)
        if save:
            p.save()
        self._refresh_lists()  # zone colours in the tables follow the colour scheme / wall colour
        self._redraw()

    def _show_prefs(self):
        dlg = PreferencesDialog(self.prefs, self.apply_viewer_prefs, Viewer.background_supported, self)
        self._prefs_dialog = dlg
        dlg.exec_()
        self._prefs_dialog = None

    def _save_screenshot(self):
        start = os.path.join(self.workdir() or os.path.expanduser("~"), "polymesher_gorunum.png")
        p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Ekran görüntüsü kaydet", start, "PNG görüntüsü (*.png)")
        if p:
            if not p.lower().endswith(".png"):
                p += ".png"
            self.viewer.screenshot(p)
            self.log(f"Ekran görüntüsü kaydedildi: {p}")
            self.statusBar().showMessage("Kaydedildi: " + p, 5000)

    def _show_mesh_report(self):
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("Hacim ağı raporu")
        v = QtWidgets.QVBoxLayout(dlg)
        t = QtWidgets.QPlainTextEdit(readOnly=True)
        t.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        head = "Durum: " + STATUS_TEXT[self.display_status(T_VOLUME)] + "\n\n"
        t.setPlainText(head + self.lbl_quality.text())
        v.addWidget(t)
        bb = QtWidgets.QDialogButtonBox()
        bb.addButton("Kapat", QtWidgets.QDialogButtonBox.RejectRole)
        bb.rejected.connect(dlg.reject)
        v.addWidget(bb)
        dlg.resize(self.sz.em(40), self.sz.em(24))
        dlg.exec_()

    def _save_console(self):
        p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Konsolu kaydet",
                                                     os.path.join(self.workdir() or "", "konsol.txt"), "Metin (*.txt)")
        if p:
            with open(p, "w", encoding="utf-8") as f:
                f.write(self.console.toPlainText())

    SHORTCUT_KEYS = ("new", "open", "save", "saveas", "import", "surface", "volume", "cancel", "task0", "task1", "task2",
                     "task3", "task4", "task5", "task6", "fit", "iso", "prev", "next", "persp", "hide", "isolate",
                     "showall", "hideface", "isolateface", "showfaces", "screenshot", "prefs", "shortcuts", "exit")

    def shortcut_list(self):
        rows = []
        for k in self.SHORTCUT_KEYS:
            a = self.act[k]
            rows.append((a.shortcut().toString(QtGui.QKeySequence.NativeText), a.text().replace("&", "")))
        rows += [("F", "3B görünümde: tümünü sığdır"), ("Z", "3B görünümde: kutu yakınlaştırma"),
                 ("Esc", "3B görünümde: kutu yakınlaştırmayı iptal"), ("Ctrl+Sağ sürükle", "kutu yakınlaştırma"),
                 ("Tekerlek", "imleçte yakınlaştır"), ("Ctrl+tıklama", "yüzü seçime ekle / çıkar")]
        return rows

    def _show_shortcuts(self):
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("Klavye kısayolları")
        v = QtWidgets.QVBoxLayout(dlg)
        tbl = QtWidgets.QTableWidget(0, 2)
        tbl.setHorizontalHeaderLabels(["Kısayol", "Komut"])
        tbl.verticalHeader().setVisible(False)
        tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        rows = self.shortcut_list()
        tbl.setRowCount(len(rows))
        for r, (k, t) in enumerate(rows):
            tbl.setItem(r, 0, QtWidgets.QTableWidgetItem(k))
            tbl.setItem(r, 1, QtWidgets.QTableWidgetItem(t))
        tbl.resizeColumnsToContents()
        tbl.horizontalHeader().setStretchLastSection(True)
        v.addWidget(tbl)
        bb = QtWidgets.QDialogButtonBox()
        bb.addButton("Kapat", QtWidgets.QDialogButtonBox.RejectRole)
        bb.rejected.connect(dlg.reject)
        v.addWidget(bb)
        dlg.resize(self.sz.em(30), self.sz.em(30))
        dlg.exec_()

    def _show_about(self):
        self._info(f"{APP_NAME} hakkında",
                   f"{APP_NAME} {APP_VERSION}\nÇokyüzlü (polyhedral) ağ üretici - Su Geçirmez Geometri iş akışı.\n"
                   f"Arka uç: {self.backend or '(bulunamadı)'}\nVTK {vtk.vtkVersion.GetVTKVersion()}, "
                   f"Qt {QtCore.QT_VERSION_STR}, PyQt {QtCore.PYQT_VERSION_STR}")

    # ------------------------------------------------------------------ project files
    def _update_title(self):
        name = os.path.basename(self.project_file) if self.project_file else "adsız proje"
        self.setWindowTitle(f"{APP_NAME} - {name} - Su Geçirmez Geometri")

    def _new_project(self):
        self.state = default_state()
        self.project_file = ""
        self.faces, self.volumes, self.cad, self.surf, self.mesh, self.selection = {}, [], None, None, None, []
        self._cht, self._regions_ready = None, False
        self.mesh_invalid = False
        self.facevol, self._boi_cache, self._boi_pending = {}, {}, []
        self.facevol_all, self.volume_names = {}, {}
        self.status = ["todo"] * len(TASKS)
        self._fail_info = {}
        self._side_cache, self._per_ov_key, self._per_touched = {}, None, False
        self.viewer.clear_overlay()
        self._tani_ov = False
        self.lbl_geom.setText("")
        self.lbl_surf.setText("")
        self.lbl_quality.setText("")
        self._bl_log, self._bl_records = None, []
        self.stage_list.setVisible(False)
        self.bl_summary.clear()
        self.planar_summary.clear()
        self.volratio_summary.clear()
        self.tani_summary.clear()
        self.surf_summary.clear()
        self._refresh_all()
        self.viewer.clear()
        self._update_title()
        self._redraw()

    # results bookkeeping (stored in the project file as "workflow"): statuses, and per result the settings
    # fingerprint and file stamp it was produced with, so that a reloaded project shows them again only when they
    # are still consistent
    def _fingerprint(self, kind):
        self._collect_widgets()
        s = self.state
        keys = ["geometry", "unit", "zones", "periodics", "local", "sizing"]
        if kind == "volume":
            keys += ["layers", "volume"]
        sub = {k: s[k] for k in keys}
        if kind == "volume" and self.regions_on():  # key only when used: older fingerprints stay valid
            sub["regions"] = s["regions"]
        if kind == "volume":
            sub["volume"] = {k: v for k, v in s["volume"].items() if k not in ("threads", "tetThreads")}
        return json.dumps(sub, sort_keys=True)

    def _result_file(self, kind):
        wd = self.workdir()
        if kind == "surface":
            return os.path.join(wd, "surface.vtk")
        con = os.path.join(wd, self.state["volume"]["foamCase"], "constant")
        return os.path.join(con, pm_cht.SUMMARY) if self.regions_on() else os.path.join(con, "polyMesh", "faces")

    def _results_meta(self, kind):
        meta = getattr(self, "_results", {})
        f = self._result_file(kind)
        try:
            st = os.stat(f)
            meta[kind] = {"fingerprint": self._fingerprint(kind), "size": st.st_size, "mtime": st.st_mtime}
        except OSError:
            meta.pop(kind, None)
        self._results = meta

    def _workflow_record(self):
        rec = {"status": list(self.status), "results": getattr(self, "_results", {}),
               "quality": self.lbl_quality.text(), "version": 1}
        if self._bl_log is not None and self.mesh is not None:  # BL / quality summary of the shown volume mesh
            rec["blLog"] = {"lines": list(self._bl_log.tag_lines), "records": [list(r) for r in self._bl_records]}
        return rec

    def _restore_results(self, rec):
        """After the geometry of a loaded project is imported again: reload the surface / volume mesh found on disk
        when it matches the saved settings fingerprint and file stamp; restore the task statuses."""
        res = rec.get("results", {}) or {}
        saved = rec.get("status", [])
        restored = []
        for kind, task in (("surface", T_SURFACE), ("volume", T_VOLUME)):
            m = res.get(kind)
            f = self._result_file(kind)
            if not m or not os.path.isfile(f):
                continue
            st = os.stat(f)
            same_file = st.st_size == m.get("size") and abs(st.st_mtime - m.get("mtime", 0)) < 2.0
            if not same_file:
                self.log(f"NOT: {f} kayıttan sonra değişmiş; yüklenmedi.")
                continue
            try:
                if kind == "surface":
                    self.surf = self._read_vtk(f)
                    self._shown_rev[id(self.surf)] = self._rev[T_SURFACE]
                else:
                    self.mesh = self._load_case_mesh(os.path.join(self.workdir(), self.state["volume"]["foamCase"]))
                    self._shown_rev[id(self.mesh)] = self._rev[T_VOLUME]
                    self._tani_refresh()
            except Exception as exc:  # noqa: BLE001
                self.log(f"UYARI: {f} yüklenemedi: {exc}")
                continue
            current = m.get("fingerprint") == self._fingerprint(kind)
            self.status[task] = "done" if current else "stale"
            self._results = getattr(self, "_results", {})
            self._results[kind] = m
            restored.append(kind)
        for t in (T_ZONES, T_PERIODIC, T_LOCAL, T_LAYERS):
            if t < len(saved) and saved[t] in ("done", "stale"):
                self.status[t] = "done"
        if "volume" in restored and rec.get("quality"):
            self.lbl_quality.setText(rec["quality"])
        bl = rec.get("blLog") if "volume" in restored else None
        if isinstance(bl, dict) and bl.get("lines"):
            self._bl_log = bl_log.BLLog().feed("\n".join(bl["lines"]) + "\n").finish()
            self.stage_list.update_from(self._bl_log, finished=True)
            self.stage_list.setVisible(self._bl_log.has_stages)
            self._show_bl_result([tuple(r) for r in bl.get("records", []) if len(r) == 2])
        if restored:
            self.log("Kayıtlı sonuçlar yeniden yüklendi: " + ", ".join(
                {"surface": "yüzey ağı", "volume": "hacim ağı"}[k] for k in restored))
            self.display_mode.setCurrentIndex(2 if "volume" in restored else 1)
        self._refresh_tasks()
        self._redraw()

    def _save_project(self, ask=False):
        self._collect_widgets()
        if ask or not self.project_file:
            start = os.path.join(self.workdir() or "", "project.json")
            p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Projeyi kaydet", start, "MiHAD Mesher projesi (*.json)")
            if not p:
                return
            self.project_file = p
        data = dict(self.state)
        data["workflow"] = self._workflow_record()  # extra key: older versions ignore it
        with open(self.project_file, "w") as f:
            json.dump(data, f, indent=2)
        try:
            self._project_mtime = os.path.getmtime(self.project_file)   # kendi kaydımız: canlı izleme yeniden okumasın
        except OSError:
            pass
        self._update_title()
        self.statusBar().showMessage("Kaydedildi: " + self.project_file, 5000)

    def _open_project(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Proje aç", "", "MiHAD Mesher projesi (*.json)")
        if p:
            self.load_project(p)

    def load_project(self, path):
        with open(path) as f:
            loaded = json.load(f)
        rec = loaded.pop("workflow", None)
        st = default_state()
        for k, v in loaded.items():
            if isinstance(st.get(k), dict):
                st[k].update(v)
            else:
                st[k] = v
        st["regions"] = pm_cht.normalize(st["regions"])
        self._regions_ready = False
        st["layers"] = bl_settings.normalize_layers(loaded.get("layers"))  # old projects: new layer keys -> defaults
        st["sizing"] = run_settings.normalize_sizing(st["sizing"])  # old projects: surface option keys -> defaults
        st["volume"].update(run_settings.normalize_volume(st["volume"]))  # old projects: volume option keys -> defaults
        for l in st["local"]:  # old projects: a BOI had only a box
            if l.get("kind") == "boi":
                l.setdefault("source", "box")
        self.state, self.project_file = st, path
        try:
            self._project_mtime = os.path.getmtime(path)
        except OSError:
            self._project_mtime = None
        self.facevol, self._boi_cache, self._boi_pending = {}, {}, []
        self.facevol_all, self.volume_names = {}, {}
        self._results = {}
        self._restore_after_import = rec if isinstance(rec, dict) else None
        self._start_project_watch()
        self._refresh_all()
        self._update_title()
        if st["volume"].get("meshFormat") == "ascii":  # kept as saved (old projects stored the old default ascii)
            self.log("NOT: bu projede ağ dosya biçimi 'ascii' kayıtlı (v27.1 öncesi varsayılan). Yeni varsayılan ikili: "
                     "dosyalar ≈ 2 kat küçük, büyük ağ arayüzde çok daha hızlı açılır. Değiştirmek için Hacim Ağı → "
                     "Mesh dosya biçimi → ikili (hacim ağı yeniden üretilmelidir).")
        self._queue_all_boi()
        if os.path.isfile(st["geometry"]):
            self.import_geometry(keep_setup=True)


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--detjob-run" and detjob is not None:
        # detached job runner of a frozen build (pmgui.detjob.start_chain: <exe> --detjob-run <job_dir>)
        sys.exit(detjob.runner_main(sys.argv[2]))
    # high-DPI: must be set before the QApplication exists
    if hasattr(Qt, "AA_EnableHighDpiScaling"):
        QtWidgets.QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    if hasattr(Qt, "AA_UseHighDpiPixmaps"):
        QtWidgets.QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    if hasattr(QtGui.QGuiApplication, "setHighDpiScaleFactorRoundingPolicy"):
        QtGui.QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    from pmgui import taskbar_identity
    taskbar_identity.set_process_app_id("MiHAD.polyMesher")   # kendi görev çubuğu grubu / ikonu
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("polyMesher")   # depolama adı (QSettings / AppData); görünen ad APP_NAME
    app.setOrganizationName("polyMesher")
    ensure_theme(app)
    app.setWindowIcon(icons.app_icon())
    win = MainWindow()
    win.show()
    if len(sys.argv) > 1:
        arg = sys.argv[1]
        if arg.lower().endswith(".json"):
            win.load_project(arg)
        else:
            win.ed_geom.setText(os.path.abspath(arg))
            win.import_geometry()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
