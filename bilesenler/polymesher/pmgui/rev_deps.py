"""Data-driven dependency map: which parameters invalidate which stored outputs (acceptance e).

Two views of the same knowledge:
  * STATE_RULES - keys of the GUI project state (``default_state()``), dotted: ``sizing.maxSize``;
  * CFG_RULES   - keywords of the backend .cfg file (used for adopted revisions that have no recorded state).

Rules are checked in order, the first matching glob wins.  A key that matches no rule is treated as affecting
EVERYTHING ("unclassified"): a forgotten new parameter makes outputs stale (safe) instead of silently stale-free.
Add new GUI parameters here; ``tests/test_revisions.py`` checks every key of ``default_state()`` is classified.
"""
import fnmatch
import json

ALL = ("geometry", "surface", "volume")
SV = ("surface", "volume")
V = ("volume",)
NONE = ()

# (glob over the flattened dotted key, affected kinds, why)
STATE_RULES = [
    ("workdir", NONE, "location of the project folder"),
    ("geometry", ALL, "source geometry"),
    ("unit", ALL, "length unit of the geometry"),
    ("zones", SV, "boundary zones / patches"),
    ("periodics", SV, "periodic (cyclic) pairs"),
    ("local", SV, "local sizing (face / body / BOI)"),
    ("sizing.*", SV, "size controls"),
    ("layers.*", V, "boundary layers"),
    ("volume.threads", NONE, "number of CPU threads (does not change the result)"),
    # HXT with more than one thread gives a different mesh on every run: the value matters
    ("volume.tetThreads", V, "number of tet-meshing threads (HXT with > 1 thread is not reproducible)"),
    # below maxSize it lowers the surface max size as well (polyMesher.cpp: cfg.maxSize = cfg.maxCellSize)
    ("volume.maxCellSize", SV, "largest cell size (also caps the surface mesh size)"),
    ("volume.*", V, "volume meshing / quality / output options"),
    ("regions.pending", NONE, "proposed regions not accepted yet (no mesh is made from them)"),
    ("regions.*", V, "regions of the multi-region (CHT) mesh"),
    # viewer / display settings never touch a mesh
    ("viewer*", NONE, "viewer"), ("view*", NONE, "viewer"), ("display*", NONE, "viewer"),
    ("camera*", NONE, "viewer"), ("clip*", NONE, "viewer"), ("selection*", NONE, "viewer"),
    ("hidden*", NONE, "viewer"), ("ui*", NONE, "viewer"), ("colors*", NONE, "viewer"),
    ("window*", NONE, "viewer"), ("recent*", NONE, "viewer"),
]

# backend cfg keyword -> kinds
CFG_RULES = {
    "geometry": ALL, "scale": ALL,
    "minSize": SV, "maxSize": SV, "growthRate": SV, "curvatureAngle": SV, "faceSizing": SV, "faceSizeRatio": SV,
    "patch": SV, "periodic": SV, "faceSize": SV, "bodySize": SV, "boi": SV, "boiBody": SV, "defaultPatch": SV,
    "threads": NONE, "tetThreads": V, "surfaceThreads": SV, "surfaceOnly": NONE,
    "layers": V, "layerThickness": V, "layerBlendSlope": V, "layerPinAngle": V, "featureAngle": V,
    # boundary-layer keywords of the BL-first method (written by the GUI layer panel; blRecord / runRecord only
    # change the record files of the volume run, they are volume outputs too)
    "layerMethod": V, "layerKeepFirstHeight": V, "layerOffsetCorrection": V, "layerTermination": V, "blRecord": V, "layerJunctionThinning": V,
    "layerConstant": V, "layerFirstHeightRef": V,
    "runRecord": V,
    "maxNonOrtho": V, "maxSkewness": V, "optimizeSweeps": V, "optimizeMargin": V, "faceTetPolish": V,
    "renumber": V, "tetAlgorithm": V, "mesher": SV, "maxCellSize": SV, "output": V, "splitAngle": V,
    # saved surface mesh: written / read by the runs, never a parameter (the backend checks its fingerprint)
    "surfaceSave": NONE, "surfaceLoad": NONE,
    # surface size options (pmgui.run_settings; the surface run writes them, the volume run builds the surface again)
    "surfaceCurvature": SV, "surfaceGrowth": SV, "gapCells": SV, "gapAngle": SV, "narrowFaceCells": SV, "narrowFaceSpread": SV,
    "surfaceImprove": SV, "boiBelowMinSize": SV, "surfaceImproveSweeps": SV, "surfaceImproveGain": SV,
    # volume size field, volume transition, planarity, dual cleanup: the volume run only.  featureEdges and
    # cadFeatures are decided in the dual stage (never touch the surface mesh).
    "sizeSources": V, "capStart": V, "capThicknessRatio": V, "capGapCells": V, "sizeGrowth": V, "sizeFieldMode": V,
    "volumeSizeScale": V, "maxVolumeRatio": V, "featureEdges": V, "cadFeatures": V,
    "planarFaces": V, "facePlanarTol": V, "planarSplit": V, "planarStrict": V,
    "edgeMerge": V, "smallFace": V, "smoothTarget": V, "smoothPerturb": V,
    # v21 / v22 volume options and the output file format (changes the written files)
    "cellEdgeFactor": V, "planarVolumeKeep": V, "planarSoftNonOrtho": V, "meshFormat": V,
    # diagnostics light (default since v27) | full: log / report detail only, never the mesh
    "diagnostics": NONE,
    # diagnosis files next to the mesh (docs/tani_ciktilari.md): constant/polyMesh/sets, polymesher_tani.json and the
    # 0/katmanNo, 0/sutunNo, 0/taniKodu fields; the mesh files (points, faces, owner, neighbour, boundary) stay the same
    "diagSets": NONE, "diagFields": NONE,
    # full debug report (polyMesher debug off|on|full, debugFile): log / report files only, never the mesh
    "debug": NONE, "debugFile": NONE,
    # v25: local repair of poor seeded tets (TET stage of the volume run)
    "capSeedRepair": V,
    # v25: Gmsh tet optimisation options (evaluation; defaults unchanged) and the partial acceptance of the cleanup
    "tetOptimize": V, "tetOptimizeThreshold": V, "cleanupPartial": V, "planarColoring": V,
    # Gmsh Mesh.Reproducible for multi-threaded tets (evaluation option, default off)
    "tetReproducible": V,
    # v29: face-tet gate of the volume-transition improvement (cfg only, not in the GUI)
    "faceTetGate": V,
    # multi-region (CHT) mesh; regionCheck only lists the shared walls
    "region": V, "regionTolerance": V, "regionCheck": NONE,
    # v33.1: surface cleanup of CAD micro features at REGIONS of the volume run (cfg only, rollback / A-B switch)
    "surfaceCleanup": V,
}

# kinds whose staleness is also triggered by a change of the PARENT's content fingerprint.  The volume run meshes
# the geometry itself (it does not read surface.vtk), so the surface revision is recorded as provenance only.
LINEAGE = {"surface": ("geometry",), "volume": ("geometry",)}


def _jsonable(v):
    return json.loads(json.dumps(v, default=str))


def flatten_state(state):
    """{'sizing.maxSize': 8.95, 'zones': [...], ...}: nested dicts are flattened, lists stay whole values."""
    out = {}

    def rec(prefix, v):
        if isinstance(v, dict) and v:
            for k, x in v.items():
                rec(f"{prefix}.{k}" if prefix else str(k), x)
        else:
            out[prefix] = _jsonable(v)
    for k, v in (state or {}).items():
        rec(str(k), v)
    return out


def classify_key(key):
    """(kinds affected, rule glob).  Unknown keys affect everything."""
    for pat, kinds, _why in STATE_RULES:
        if fnmatch.fnmatchcase(key, pat):
            return kinds, pat
    return ALL, "(unclassified)"


def affected_kinds(changed_keys):
    out = set()
    for k in changed_keys:
        out.update(classify_key(k)[0])
    return sorted(out, key=ALL.index) if out <= set(ALL) else sorted(out)


def state_slice(state, kind):
    """The part of the flattened state that determines ``kind``'s outputs (stored in the manifest)."""
    return {k: v for k, v in flatten_state(state).items() if kind in classify_key(k)[0]}


def _short(v, n=70):
    s = json.dumps(v, ensure_ascii=False, sort_keys=True)
    return s if len(s) <= n else s[:n - 3] + "..."


def diff_state(stored_slice, current_state, kind):
    """Reasons (strings) why a stored slice differs from the current state for ``kind``."""
    cur = {k: v for k, v in flatten_state(current_state).items() if kind in classify_key(k)[0]}
    reasons = []
    for k in sorted(set(stored_slice) | set(cur)):
        a, b = stored_slice.get(k), cur.get(k)
        if (k in stored_slice) != (k in cur) or a != b:
            kinds, rule = classify_key(k)
            note = " (unclassified parameter: assumed to affect everything)" if rule == "(unclassified)" else ""
            reasons.append(f"{k}: {_short(a)} -> {_short(b)}{note}")
    return reasons


def parse_cfg(text):
    """[(keyword, rest of line)] of a backend cfg; comments and blank lines dropped."""
    out = []
    for line in (text or "").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            parts = line.split(None, 1)
            out.append((parts[0], parts[1] if len(parts) > 1 else ""))
    return out


def diff_cfg(old_text, new_text, kind):
    """Reasons for ``kind`` from a keyword-level comparison of two cfg texts (state-less fallback)."""
    def group(text):
        g = {}
        for k, rest in parse_cfg(text):
            g.setdefault(k, []).append(rest)
        return g
    a, b = group(old_text), group(new_text)
    reasons = []
    for k in sorted(set(a) | set(b)):
        kinds = CFG_RULES.get(k, ALL)
        if kind in kinds and a.get(k) != b.get(k):
            reasons.append(f"cfg {k}: {_short(a.get(k))} -> {_short(b.get(k))}")
    return reasons
