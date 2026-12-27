"""polyMesher cfg anahtar kataloğu (WP3).

Katalog, derlenmiş motorun gerçekte kabul ettiği anahtarları kaynak koddan çıkarır:

* ``polyMesher.cpp`` içindeki ``readConfig`` (``key == "..."`` dalları)  -> ``recognised_by = "readConfig"``
* ``pm_captrans.hpp`` ``pct::readKey``                                    -> ``"pm_captrans"``
* ``pm_dual.hpp`` ``pmd::readKey``                                        -> ``"pm_dual"``
* üst bilgi yorumu (``polyMesher.cpp`` satır ~1-325) yalnız belgelenmiş, hiçbir ayrıştırıcıda olmayan
  camelCase anahtarlar -> ``"doc_only"``

Belgeler: üst bilgi yorumu (``doc_en``), ``DERLEME.txt`` cfg bölümü (``doc_tr_derleme``),
``pmgui.run_settings.TIPS`` (``doc_tr_tooltip``), etkilenen çıktı sınıfı ``pmgui.rev_deps.CFG_RULES``.

Qt/pmgui içe aktarılmaz: ``run_settings.py`` ve ``rev_deps.py`` ``ast`` ile salt okunur çözümlenir. Kaynak yoksa
(``polyMesher.cpp`` bulunamazsa) ``data/cfg_keys_snapshot.json`` anlık görüntüsüne düşülür.

Komut satırı: ``python -m polymesher_mcp.keyref --write-snapshot [--mesher-dir DIR]``.
"""
from __future__ import annotations

import ast
import difflib
import fnmatch
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

try:  # WP1
    from .errors import PmMcpError
except ImportError:  # pragma: no cover - WP1 modülü henüz yoksa
    class PmMcpError(Exception):  # type: ignore[no-redef]
        def __init__(self, message_tr: str = "", **_kw: Any) -> None:
            super().__init__(message_tr)
            self.message_tr = message_tr

CATALOG_VERSION = 1
PACKAGE_DIR = Path(__file__).resolve().parent
SNAPSHOT_PATH = PACKAGE_DIR / "data" / "cfg_keys_snapshot.json"

CATEGORIES = ("geometry", "sizing", "surface", "layers", "volume", "dual", "cap", "planar", "periodic", "boi",
              "output", "threads", "diagnostics", "records")
RECOGNISED = ("readConfig", "pm_dual", "pm_captrans", "doc_only")
DOC_TRIM = 600          # full_text=False iken doc_* alanları bu uzunlukta kırpılır
DOC_STORE_MAX = 6000    # katalogda saklanan doc_* üst sınırı

_KEY_RE = re.compile(r"^[a-z][A-Za-z0-9]*$")
_CAMEL_RE = re.compile(r"^[a-z][a-z0-9]*[A-Z][A-Za-z0-9]*$")

# ------------------------------------------------------------------------------------------------ sabit tablolar
#: karmaşık sözdizimli anahtarlar: (type, syntax, values)
SPECIAL_SYNTAX: dict[str, tuple[str, str, list[str]]] = {
    "geometry": ("path", "geometry <dosya.step>", []),
    "patch": ("complex", "patch <ad> [type wall|inlet|outlet|symmetry|patch|cyclic] [faces <id> ...] "
                         "[label <STEP-yüz-adı> ...] [near x y z]", ["wall", "inlet", "outlet", "symmetry", "patch", "cyclic"]),
    "defaultPatch": ("name", "defaultPatch <ad>", []),
    "faceSize": ("complex", "faceSize <yama> <boyut>", []),
    "bodySize": ("complex", "bodySize <hacim-no> <boyut>", []),
    "region": ("complex", "region <ad> fluid|solid volumes <no ...> [minSize h] [maxSize h] [maxCellSize h] [thicknessCells n]",
               ["fluid", "solid"]),
    "boi": ("complex", "boi x0 y0 z0 x1 y1 z1 <boyut>", []),
    "boiBody": ("complex", "boiBody file <yol> <boyut> | boiBody volume <no> <boyut>", ["file", "volume"]),
    "periodic": ("complex", "periodic <A> <B> rotational ox oy oz ax ay az <açı> | periodic <A> <B> translational dx dy dz",
                 ["rotational", "translational"]),
    "layers": ("complex", "layers n <N> growth <r> (firstHeight <h1> | firstHeightRel <oran> | aspectRatio <A1> | transition <oran> | "
                          "lastRatio <h1> <oran>) patches <duvar yamaları ...>",
               ["firstHeight", "firstHeightRel", "aspectRatio", "transition", "lastRatio"]),
    "layerConstant": ("complex", "layerConstant on|off [lastRatio <oran>] [maxGrowth <g>] [sharpEdges drop|keep]",
                      ["on", "off"]),
    "output": ("complex", "output openfoam <klasör> | output fluent <dosya.msh>", ["openfoam", "fluent"]),
    "gapCells": ("complex", "gapCells <N> [patches <duvar yamaları ...>]", []),
    "narrowFaceSpread": ("complex", "narrowFaceSpread <n> [aspect <A>] [maxGrowth <g>]", []),
    "layerThicknessSmooth": ("complex", "layerThicknessSmooth <eğim>|off [up <f>]", []),
    "layerNarrowEdges": ("complex", "layerNarrowEdges <lambda>|off", []),
    "layerJunctionThinning": ("complex", "layerJunctionThinning auto|on|off [end <e>] [passes <n>] [factor <f>] [rings <r>]",
                              ["auto", "on", "off"]),
    "surfaceGrowth": ("complex", "surfaceGrowth <g>|off", []),
    "maxVolumeRatio": ("complex", "maxVolumeRatio <tau>|off", []),
    "keepStages": ("flags", "keepStages bl|tet|none ...", ["bl", "tet", "none"]),
    "surfaceSave": ("path", "surfaceSave <dosya>", []),
    "surfaceLoad": ("path", "surfaceLoad <dosya>", []),
    "surfaceOnly": ("path", "surfaceOnly <dosya.vtk>", []),
    "blRecord": ("path", "blRecord <dosya>|off", []),
    "runRecord": ("path", "runRecord <dosya>|off", []),
    "capRecord": ("path", "capRecord <dosya>|off", []),
    "capSizeReach": ("complex", "capSizeReach <tam> <bitiş>", []),
    "diagSets": ("enum", "diagSets auto|on|off", ["auto", "on", "off"]),
}

#: sayısal sınırlar: key -> (min, max, min_exclusive, max_exclusive)  (None = sınırsız)
RANGES: dict[str, tuple[Any, Any, bool, bool]] = {
    "growthRate": (1, None, False, False),
    "facePlanarTol": (0, None, True, False),
    "planarMinPieceArea": (0, 0.5, True, True),
    "planarVolumeKeep": (0, 1, False, True),
    "planarSoftNonOrtho": (0, 90, False, True),
    "planarSweeps": (0, None, False, False),
    "gapAngle": (0, 90, True, True),
    "cellEdgeFactor": (0, 1, True, False),
    "maxCellSize": (0, None, True, False),
    "sizeCarrierCoarsen": (1, None, False, False),
    "volumeSizeScale": (0, 1, True, False),
    "capThicknessRatio": (0, None, False, False),
    "capGapCells": (0, None, False, False),
    "volumeRatioEps": (0, None, True, False),
    "volumeRatioSweeps": (0, None, False, False),
    "threads": (0, None, False, False),
    "tetThreads": (0, None, False, False),
    "surfaceThreads": (0, None, False, False),
    "tetOptimize": (0, 1, False, False),
    "tetReproducible": (0, 1, False, False),
    "tetOptimizeThreshold": (0, 1, False, False),
    "layerGroupAngle": (0, 180, True, True),
    "layerTerminateAngle": (0, 90, True, True),
    "regionTolerance": (0, None, False, False),
    "dualSafeZone": (0, 0.25, False, True),
}

#: koddan çıkarılamayan varsayılanlar
DEFAULT_OVERRIDES: dict[str, Any] = {
    "faceSizing": "auto", "featureEdges": "union", "faceTetPolish": "on", "faceTetGate": "tolerant",
    "layerMethod": "first", "layerThickness": "local", "scale": 1, "defaultPatch": "walls",
    "layerKeepFirstHeight": "off", "layerTermination": "full",
}
#: kodla bulunan varsayılanı ezen değerler (çok anahtarlı dallar, işaretçi değerler, bileşik sözdizimi)
DEFAULT_FORCE: dict[str, Any] = {
    "sizeFaceLinks": "on", "sizeCompare": "off", "capStart": "off", "capThicknessRatio": 3, "capGapCells": 2,
    "surfaceCurvature": "off", "gapCells": 0, "narrowFaceCells": 0, "narrowFaceSpread": 0,
    "layerThicknessSmooth": "off", "layerNarrowEdges": "off", "maxVolumeRatio": "off", "layers": None,
    "capSizeReach": "3 8", "keepStages": None, "layerJunctionThinning": "auto", "diagSets": "auto",
}
#: üst bilgide / DERLEME'de olmayan anahtarlar için kısa İngilizce açıklama
SUPPLEMENTAL_DOC: dict[str, str] = {
    "geometry": "geometry <file.step>: the CAD file (only the first token is read, so no spaces; relative paths are "
                "taken from the working directory of the run). Required.",
    "scale": "scale <f>: factor from geometry units to metres used when the mesh is written (0.001 for a CAD in mm).",
    "patch": "patch <name> [type wall|inlet|outlet|symmetry|patch|cyclic] [faces <id> ...] [label <STEP face-name "
             "substring> ...] [near x y z]: assigns CAD faces (ids from --list / --tessellate, or faces whose STEP "
             "name contains a label; later lines override earlier ones; 'near' picks the face closest to a point) to "
             "a boundary patch (type default wall). Faces no patch line claims go to defaultPatch.",
    "defaultPatch": "defaultPatch <name>: patch (type wall, default 'walls') of every CAD face that no 'patch' line claims.",
    "faceSize": "faceSize <patch> <size>: upper limit of the surface mesh size on the CAD faces of that patch "
                "(raised to minSize if smaller).",
    "bodySize": "bodySize <volume-id> <size>: upper limit of the mesh size in that CAD volume (ids as printed by --list).",
    "region": "region <name> fluid|solid volumes <ids ...> [minSize h] [maxSize h] [maxCellSize h] [thicknessCells n]: "
              "multi-region (CHT) mesh, one line per region; every solid of the CAD belongs to one region. Each region "
              "gets constant/<name>/polyMesh; the shared walls have identical faces on both sides and are written as "
              "mappedWall pairs (default patch names <a>_to_<b> / <b>_to_<a>), with constant/regionProperties and the "
              "summary constant/cht_ag.json. Needs 'mesher mimesh' and 'output openfoam'. Boundary layers grow only in "
              "fluid regions. thicknessCells: least number of cells through the thickness of a solid.",
    "output": "output openfoam <dir> | output fluent <file.msh>: files written by a full run (relative to the working "
              "directory). Without any output / surfaceOnly the OpenFOAM mesh goes to 'polyCase'.",
    "surfaceOnly": "surfaceOnly <file.vtk>: write only the surface mesh to this VTK file and stop after the surface "
                   "stage (the GUI's surface step).",
    "curvatureAngle": "curvatureAngle <deg> (default 18): largest angle one surface element may span on a curved CAD face "
                      "(chord relation of the curvature-driven size).",
    "featureAngle": "featureAngle <deg> (default 40): angle between neighbouring wall face normals above which an edge "
                    "counts as a sharp feature edge.",
}

DEFAULT_NOTES_TR: dict[str, str] = {
    "minSize": "Verilmezse en uzun sınırlayıcı kutu kenarı / 1024.",
    "maxSize": "Verilmezse en uzun sınırlayıcı kutu kenarı / 40.",
    "maxCellSize": "Verilmezse maxSize.",
    "surfaceGrowth": "Verilmezse growthRate.",
    "layerBlendSlope": "-1: yüz kipinde 0.3, yerel kipte BL-önce 0.3 (eski tet-önce yolunda 0.2).",
    "tetOptimizeThreshold": "Verilmezse Gmsh'in kendi değeri (0.3).",
    "volumeRatioEps": "Verilmezse 1e-12 x ortalama hücre hacmi.",
    "smallFaceMinArea": "Negatif: sliver ölçeği 1e-8 Lmin^2 / N.",
    "capSeed": "layerMethod first + tetAlgorithm hxt iken varsayılan açık; delaunay'da yalnız açıkça yazılırsa.",
    "output": "Hiç çıktı verilmezse OpenFOAM çıktısı 'polyCase' klasörüne yazılır.",
    "featureAngle": "Derece.",
    "gapCells": "0 = kapalı.", "narrowFaceCells": "0 = kapalı.", "narrowFaceSpread": "0 = kapalı.",
    "maxVolumeRatio": "off / 0 = yalnız rapor (sınır yok).", "surfaceCurvature": "off; faceSizing local ile örtük olarak açık.",
    "layerThicknessSmooth": "off = kapalı.", "layerNarrowEdges": "off = kapalı.",
    "capSizeReach": "3 8 (tam etki / bitiş, kapak boyutu katı olarak).",
}

#: run_settings.TIPS içinde ipucu olan ama arayüzün cfg'ye yazmadığı anahtarlar (``gui_exposed`` yanlış çıkmasın)
TIP_ONLY_KEYS = frozenset({"diagSets", "diagFields"})

_CATEGORY_EXACT = {
    "region": "geometry", "regionTolerance": "geometry", "regionCheck": "geometry", "regionName": "records",
    "geometry": "geometry", "scale": "geometry", "patch": "geometry", "defaultPatch": "geometry",
    "minSize": "sizing", "maxSize": "sizing", "growthRate": "sizing", "curvatureAngle": "sizing",
    "faceSizing": "sizing", "faceSizeRatio": "sizing", "faceSize": "sizing", "bodySize": "sizing",
    "maxCellSize": "sizing", "cellEdgeFactor": "sizing", "sizeGrowth": "sizing", "sizeFieldMode": "sizing",
    "sizeSources": "sizing", "sizeStorage": "sizing", "sizeCarrierCoarsen": "sizing", "sizeFaceLinks": "sizing",
    "sizeCompare": "sizing",
    "featureEdges": "dual", "cadFeatures": "dual", "featureAngle": "dual", "faceCentre": "dual",
    "periodic": "periodic",
    "output": "output", "meshFormat": "output", "renumber": "output", "surfaceOnly": "output",
    "surfaceSave": "output", "surfaceLoad": "output",
    "threads": "threads", "tetThreads": "threads", "surfaceThreads": "threads", "tetReproducible": "threads",
    "diagnostics": "diagnostics", "diagSets": "diagnostics", "diagFields": "diagnostics",
    "blRecord": "records", "runRecord": "records", "keepStages": "records", "capRecord": "records",
    "orthoPolish": "layers", "layers": "layers",
    "boi": "boi", "boiBody": "boi", "boiBelowMinSize": "boi",
    "gapCells": "surface", "gapAngle": "surface", "cadFastParam": "surface", "splitAngle": "volume",
}
_CATEGORY_PREFIX = (("surface", "surface"), ("narrowFace", "surface"), ("layer", "layers"), ("cap", "cap"),
                    ("dual", "dual"), ("edgeMerge", "dual"), ("smallFace", "dual"), ("cleanup", "dual"),
                    ("smooth", "dual"), ("planar", "planar"), ("facePlanar", "planar"), ("boi", "boi"))

_TR_FOLD = str.maketrans({"ç": "c", "Ç": "c", "ğ": "g", "Ğ": "g", "ı": "i", "İ": "i", "ö": "o", "Ö": "o",
                          "ş": "s", "Ş": "s", "ü": "u", "Ü": "u", "â": "a", "î": "i", "û": "u"})


def fold(s: str) -> str:
    """Küçük harf + Türkçe harf katlama (arama için)."""
    return (s or "").translate(_TR_FOLD).lower()


def category_of(key: str) -> str:
    if key in _CATEGORY_EXACT:
        return _CATEGORY_EXACT[key]
    for pre, cat in _CATEGORY_PREFIX:
        if key.startswith(pre):
            return cat
    return "volume"


# ------------------------------------------------------------------------------------------------ dosya yardımcıları
def _read(path: Path) -> str:
    data = Path(path).read_bytes()
    for enc in ("utf-8", "cp1254"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _collapse(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


# ------------------------------------------------------------------------------------------------ ast değerlendirici
def _eval(node: ast.AST, env: dict[str, Any]) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return env[node.id]
    if isinstance(node, (ast.Tuple, ast.List)):
        return tuple(_eval(e, env) for e in node.elts)
    if isinstance(node, ast.Dict):
        return {_eval(k, env): _eval(v, env) for k, v in zip(node.keys, node.values) if k is not None}
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _eval(node.left, env) + _eval(node.right, env)
    raise ValueError("desteklenmeyen ifade")


def _module_env(tree: ast.Module) -> dict[str, Any]:
    env: dict[str, Any] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                env[node.targets[0].id] = _eval(node.value, env)
            except Exception:  # noqa: BLE001
                continue
    return env


def _parse_py(path: Path) -> ast.Module | None:
    try:
        return ast.parse(_read(path))
    except (OSError, SyntaxError, ValueError):
        return None


def _load_tips(mesher_dir: Path) -> dict[str, str]:
    """run_settings.TIPS + TIP_GROWTH_* sabitleri -> {cfg anahtarı: ipucu}."""
    tree = _parse_py(mesher_dir / "pmgui" / "run_settings.py")
    if tree is None:
        return {}
    env = _module_env(tree)
    tips: dict[str, str] = {}
    raw = env.get("TIPS")
    if isinstance(raw, dict):
        for k, v in raw.items():
            if isinstance(k, str) and isinstance(v, str):
                tips[k] = v
    # TIPS sözlüğü bazı değerler Name içeriyorsa _module_env atlamış olabilir: düğümü tek tek çöz
    if not tips:
        for node in tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "TIPS" \
                    and isinstance(node.value, ast.Dict):
                for kn, vn in zip(node.value.keys, node.value.values):
                    try:
                        tips[_eval(kn, env)] = _eval(vn, env)
                    except Exception:  # noqa: BLE001
                        continue
    for const, key in (("TIP_GROWTH_LENGTH", "growthRate"), ("TIP_VOLUME_RATIO", "maxVolumeRatio"),
                       ("TIP_GROWTH_LAYER", "layers")):
        if isinstance(env.get(const), str):
            tips.setdefault(key, env[const])
    return tips


def _load_cfg_rules(mesher_dir: Path) -> dict[str, tuple[str, ...]]:
    tree = _parse_py(mesher_dir / "pmgui" / "rev_deps.py")
    if tree is None:
        return {}
    env = _module_env(tree)
    rules = env.get("CFG_RULES")
    if not isinstance(rules, dict):
        return {}
    return {k: tuple(v) for k, v in rules.items()}


def _gui_written_keys(mesher_dir: Path) -> set[str]:
    """GUI'nin cfg'ye yazdığı anahtarlar: polymesher_gui.py / run_settings.py / bl_settings.py içindeki kısa metin
    sabitlerinin ilk sözcüğü (docstring ve uzun ipucu metinleri hariç)."""
    out: set[str] = set()
    for rel in ("polymesher_gui.py", "pmgui/run_settings.py", "pmgui/bl_settings.py"):
        p = mesher_dir / rel
        if not p.is_file():
            continue
        tree = _parse_py(p)
        if tree is None:
            continue
        doc_nodes: set[int] = set()
        for n in ast.walk(tree):
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body:
                first = n.body[0]
                if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                    doc_nodes.add(id(first.value))
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in doc_nodes:
                v = n.value.strip()
                if 0 < len(v) <= 90 and "\n" not in v:
                    tok = v.split()[0]
                    if _KEY_RE.match(tok):
                        out.add(tok)
    return out


# ------------------------------------------------------------------------------------------------ C++ ayrıştırma
def _branches(lines: list[str], indent: int) -> list[dict[str, Any]]:
    """``if (key == "a" [|| key == "b"])`` / ``else if (...)`` dallarını (verilen girintide) ayır."""
    hdr = re.compile(r"^ {%d}(?:else )?if \(key == \"" % indent)
    end = re.compile(r"^ {%d}else\s*(?://.*)?$" % indent)
    out: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for ln in lines:
        if hdr.match(ln):
            if cur:
                out.append(cur)
            keys = re.findall(r'key == "(\w+)"', ln)
            cur = {"keys": keys, "body": [ln]}
        elif cur is not None and end.match(ln):
            out.append(cur)
            cur = None
        elif cur is not None:
            cur["body"].append(ln)
    if cur:
        out.append(cur)
    for b in out:
        b["text"] = "\n".join(b["body"])
    return out


def _brace_block(text: str, pattern: str) -> str:
    m = re.search(pattern, text)
    if not m:
        return ""
    i = text.find("{", m.end() - 1)
    if i < 0:
        return ""
    depth = 0
    for j in range(i, len(text)):
        c = text[j]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[i + 1:j]
    return text[i + 1:]


def _parse_literal(s: str) -> Any:
    s = s.strip()
    if s == "true":
        return True
    if s == "false":
        return False
    m = re.fullmatch(r"([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)[fF]?", s)
    if m:
        t = m.group(1)
        if re.fullmatch(r"[-+]?\d+", t):
            return int(t)
        return float(t)
    m = re.fullmatch(r'"([^"]*)"', s)
    if m:
        return m.group(1)
    return None


def _struct_defaults(block: str) -> dict[str, dict[str, Any]]:
    """{alan: {value, comment}} (``double a = 1, b = 2;`` biçimi de dahil)."""
    out: dict[str, dict[str, Any]] = {}
    for raw in block.splitlines():
        code, _, comment = raw.partition("//")
        m = re.match(r"^\s*(?:static\s+|const\s+)*(?:bool|int|long|double|float|unsigned|std::string)\s+(.+?);\s*$", code)
        if not m:
            continue
        for part in re.split(r",(?![^()]*\))", m.group(1)):
            mm = re.match(r"\s*(\w+)\s*=\s*(.+?)\s*$", part)
            if mm:
                val = _parse_literal(mm.group(2))
                if val is not None or mm.group(2).strip() in ("0", "1"):
                    out[mm.group(1)] = {"value": val, "comment": comment.strip()}
    return out


def _infer_spec(key: str, text: str) -> dict[str, Any]:
    """Dal metninden tür / değerler çıkar."""
    spec: dict[str, Any] = {"type": "text", "values": []}
    vals = [v for v in re.findall(r'\b[vw]\s*!=\s*"(\w+)"', text)]
    seen: list[str] = []
    for v in vals:
        if v not in seen:
            seen.append(v)
    if "onOff(" in text or "onoff()" in text or set(seen) == {"on", "off"}:
        spec.update(type="onoff", values=["on", "off"])
    elif seen:
        spec.update(type="enum", values=seen)
    elif re.search(r"\bint\(\s*(?:pos\()?num\(", text) or "int(pos(num()" in text:
        spec["type"] = "int"
    elif re.search(r"\bnum\(|\bnum\s*\(s\)|std::stod", text):
        spec["type"] = "number"
    elif re.search(r"s >> c\.\w+|s >> o\.\w+|s >> p\.\w+", text):
        spec["type"] = "text"
    return spec


def _hpp_ranges(key: str, text: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    m = re.search(r"\bnum\(\s*([-\d.eE+]+)\s*,\s*([-\d.eE+]+)\s*\)", text)
    if m:
        lo, hi = float(m.group(1)), float(m.group(2))
        out["min"] = int(lo) if lo == int(lo) else lo
        if hi < 1e5:
            out["max"] = int(hi) if hi == int(hi) else hi
        return out
    m = re.search(r"pos\(\s*num\(\)\s*(?:,\s*(true))?\s*\)", text)
    if m:
        out["min"] = 0
        if not m.group(1):
            out["min_exclusive"] = True
    return out


def _assigned_fields(text: str) -> list[str]:
    seen: list[str] = []
    for m in re.finditer(r"(?<![\w.])[co]\.(\w+(?:\.\w+)?)\s*=(?!=)", text):
        f = m.group(1)
        if f not in seen:
            seen.append(f)
    for m in re.finditer(r"\(key == \"\w+\" \? [co]\.(\w+) : key == \"\w+\" \? [co]\.(\w+) : [co]\.(\w+)\)", text):
        for f in m.groups():
            if f not in seen:
                seen.append(f)
    return seen


def _bool_of(v: Any) -> bool | None:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    return None


def _default_from_code(key: str, spec: dict[str, Any], text: str,
                       defaults: dict[str, dict[str, Any]]) -> tuple[Any, str, str]:
    """(varsayılan, not, alan yorumu) - kod yapısından."""
    fields = [f for f in _assigned_fields(text) if f in defaults]
    typ, values = spec["type"], spec["values"]
    if not fields:
        return None, "", ""
    fcomment = defaults[fields[0]]["comment"]
    # tek anahtar: alan adı ile anahtar eşleşmesi önceliği yok; ilk atanan alan
    for f in fields:
        d = defaults[f]
        v = d["value"]
        if typ in ("onoff", "enum") and isinstance(v, int) and not isinstance(v, bool) and v < 0:
            continue  # -1: "verilmedi" işaretçisi
        if typ == "onoff":
            b = _bool_of(v)
            if b is not None:
                m = re.search(r"\.%s\s*=\s*[vw]\s*(==|!=)\s*\"on\"" % re.escape(f), text)
                if m and m.group(1) == "!=":
                    b = not b
                return ("on" if b else "off"), "", fcomment
        if typ == "enum":
            # A) FIELD = v == "x" (iki değerli)
            m = re.search(r"\.%s\s*=\s*[vw]\s*(==|!=)\s*\"(\w+)\"\s*;" % re.escape(f), text)
            if m and len(values) == 2 and m.group(2) in values:
                b = _bool_of(v)
                if b is not None:
                    other = [x for x in values if x != m.group(2)][0]
                    want = m.group(2) if (b if m.group(1) == "==" else not b) else other
                    return want, "", fcomment
            # B) FIELD = v == "x" ? 1 : v == "y" ? 2 : 0
            m = re.search(r"\.%s\s*=\s*((?:[vw]\s*==\s*\"\w+\"\s*\?\s*-?\d+\s*:\s*)+)(-?\d+)\s*;" % re.escape(f), text)
            if m and isinstance(v, int):
                pairs = re.findall(r"[vw]\s*==\s*\"(\w+)\"\s*\?\s*(-?\d+)", m.group(1))
                mp = {int(n): name for name, n in pairs}
                rest = [x for x in values if x not in [p[0] for p in pairs]]
                if len(rest) == 1:
                    mp[int(m.group(2))] = rest[0]
                if v in mp:
                    return mp[v], "", fcomment
        if typ in ("number", "int"):
            if isinstance(v, bool):
                continue
            if isinstance(v, (int, float)):
                if v < 0:  # negatif işaretçi: "verilmedi / türetilir"
                    return None, d["comment"], fcomment
                return v, "", fcomment
    return None, "", fcomment


def _default_from_text(values: list[str], *texts: str) -> Any:
    if not values:
        return None
    for t in texts:
        if not t:
            continue
        for v in values:
            ev = re.escape(v)
            pats = (rf"(?<![\w-]){ev}(?:\s*\([^)]*?default)", rf"\(\s*{ev}\s*,\s*default", rf"default[: ]+{ev}(?![\w-])",
                    rf"varsayilan\s+{ev}(?![\w-])", rf"{ev}\s*\(varsayilan")
            if any(re.search(p, t) for p in pats):
                return v
    return None


# ------------------------------------------------------------------------------------------------ belge ayrıştırma
def _header_lines(cpp: str) -> list[str]:
    out: list[str] = []
    for ln in cpp.splitlines():
        if ln.startswith("//"):
            out.append(ln[2:])
        elif ln.strip() == "":
            out.append("")
        else:
            break
    return out


def parse_header_docs(cpp: str, known: set[str]) -> dict[str, dict[str, Any]]:
    """Üst bilgi yorumundan {anahtar: {doc, since_hint, primary}}; ``known`` dışındaki camelCase başlıklar da gelir."""
    entries: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for ln in _header_lines(cpp):
        if not ln.strip():
            cur = None
            continue
        indent = len(ln) - len(ln.lstrip(" "))
        text = ln.strip()
        if indent == 3:
            tok = text.split()[0]
            tok_clean = tok.rstrip(",:")
            if _KEY_RE.match(tok_clean) and (tok_clean in known or _CAMEL_RE.match(tok_clean)):
                cur = {"first": text, "cont": [], "key": tok_clean}
                entries.append(cur)
            else:
                cur = None
        elif indent > 3 and cur is not None:
            cur["cont"].append(text)
        else:
            cur = None
    docs: dict[str, dict[str, Any]] = {}

    def add(key: str, doc: str, primary: str) -> None:
        d = docs.setdefault(key, {"doc": [], "primary": primary})
        if doc and doc not in d["doc"]:
            d["doc"].append(doc)

    for e in entries:
        joined = _collapse(" ".join([e["first"], *e["cont"]]))
        # birinci satırdaki anahtar dilimleri
        pieces = re.split(r"\s{2,}", e["first"])
        sec: list[str] = []
        for pc in pieces:
            stop = False
            for part in re.split(r",\s+", pc):
                t0 = part.split()[0].rstrip(",:") if part.split() else ""
                if t0 and _KEY_RE.match(t0) and (t0 in known or _CAMEL_RE.match(t0)):
                    sec.append(t0)
                else:
                    stop = True
                    break
            if stop:
                break
        keys = [e["key"], *[k for k in sec if k != e["key"]]]
        # ';' ve ':' işaretli ek anahtarlar
        markers: list[tuple[int, str]] = []
        for m in re.finditer(r";\s*(%s)\s+[-+\d.<]" % "|".join(sorted(map(re.escape, known), key=len, reverse=True)) if known else r"$^",
                             joined):
            markers.append((m.start(1), m.group(1)))
        for m in re.finditer(r"(?<![\w-])(%s)\s+[^\s:;]+(?:\s*\|\s*[^\s:;]+)*:" % "|".join(sorted(map(re.escape, known), key=len, reverse=True))
                             if known else r"$^", joined):
            if m.start(1) > 0 and m.group(1) not in keys:
                markers.append((m.start(1), m.group(1)))
        markers.sort()
        cut = markers[0][0] if markers else len(joined)
        for k in keys:
            add(k, joined[:cut].strip(), e["key"])
        for i, (pos, k) in enumerate(markers):
            end = markers[i + 1][0] if i + 1 < len(markers) else len(joined)
            add(k, joined[pos:end].strip(" ;"), e["key"])
    return {k: {"doc": " ".join(v["doc"]), "primary": v["primary"]} for k, v in docs.items()}


def parse_derleme(text: str, known: set[str]) -> dict[str, str]:
    """DERLEME.txt 'cfg anahtarlari' bölümü -> {anahtar: Türkçe(ASCII) açıklama}."""
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines) if l.lower().startswith("cfg anahtarlari")), None)
    if start is None:
        return {}
    out: dict[str, list[str]] = {}
    cur: list[str] = []
    for ln in lines[start + 1:]:
        if not ln.strip():
            cur = []
            continue
        indent = len(ln) - len(ln.lstrip(" "))
        s = ln.strip()
        if indent == 0:
            cur = []
            m = re.match(r"^(\w+)/(\w+)\s+verilmezse(.*)", s)
            if m:
                for k in (m.group(1), m.group(2)):
                    out.setdefault(k, []).append(s)
            continue
        if indent == 2:
            pieces = re.split(r"\s{2,}", s)
            keys: list[str] = []
            for pc in pieces:
                stop = False
                for part in re.split(r",\s+", pc):
                    t0 = part.split()[0].rstrip(",:") if part.split() else ""
                    if t0 and _KEY_RE.match(t0) and (t0 in known or _CAMEL_RE.match(t0)):
                        keys.append(t0)
                    else:
                        stop = True
                        break
                if stop:
                    break
            if keys:
                cur = []
                for k in dict.fromkeys(keys):
                    lst = out.setdefault(k, [])
                    lst.append(s)
                    cur.append(lst)  # type: ignore[arg-type]
            else:
                cur = []
        elif cur:
            for lst in cur:  # type: ignore[assignment]
                lst.append(s)
    return {k: _collapse(" ".join(v)) for k, v in out.items()}


_SINCE_RE = re.compile(r"\(v(\d+(?:\.\d+)?)\b")


def _since(*texts: str) -> str | None:
    for t in texts:
        m = _SINCE_RE.search(t or "")
        if m:
            return "v" + m.group(1)
    return None


# ------------------------------------------------------------------------------------------------ katalog
_AFFECTS = {("geometry", "surface", "volume"): "all", ("surface", "volume"): "surface+volume", ("volume",): "volume",
            (): "none", ("surface",): "surface"}


def _affects(key: str, rules: dict[str, tuple[str, ...]]) -> str:
    if not rules:
        return "all"
    kinds = rules.get(key)
    if kinds is None:
        return "all"  # rev_deps: sınıflandırılmamış anahtar her şeyi etkiler
    return _AFFECTS.get(tuple(kinds), "+".join(kinds))


def _input_files(mesher_dir: Path) -> list[Path]:
    names = ["polyMesher.cpp", "pm_captrans.hpp", "pm_dual.hpp", "DERLEME.txt", "pmgui/run_settings.py",
             "pmgui/rev_deps.py", "polymesher_gui.py", "pmgui/bl_settings.py"]
    return [mesher_dir / n for n in names]


def inputs_digest(mesher_dir: Path) -> str:
    h = hashlib.sha256()
    h.update(f"v{CATALOG_VERSION}".encode())
    for p in _input_files(mesher_dir):
        h.update(p.name.encode())
        if p.is_file():
            h.update(_sha256(p).encode())
    return h.hexdigest()


def _make_entry(key: str, recognised_by: str) -> dict[str, Any]:
    return {"key": key, "syntax": "", "default": None, "default_note_tr": "", "values": [], "type": "text",
            "category": category_of(key), "since": None, "affects": "all", "gui_exposed": False,
            "recognised_by": recognised_by, "legacy": False, "min": None, "max": None, "min_exclusive": False,
            "max_exclusive": False, "doc_en": "", "doc_tr_tooltip": "", "doc_tr_derleme": ""}


def _generic_syntax(key: str, typ: str, values: list[str]) -> str:
    if typ in ("onoff", "enum"):
        return f"{key} " + "|".join(values)
    if typ == "int":
        return f"{key} <tamsayı>"
    if typ == "number":
        return f"{key} <sayı>"
    return f"{key} <değer>"


def build_catalog(mesher_dir: Path) -> dict[str, Any]:
    """Kaynaklardan katalog üret. ``polyMesher.cpp`` yoksa PmMcpError."""
    mesher_dir = Path(mesher_dir)
    cpp_path = mesher_dir / "polyMesher.cpp"
    if not cpp_path.is_file():
        raise PmMcpError(f"polyMesher.cpp bulunamadı: {cpp_path}")
    cpp = _read(cpp_path)
    cpp_lines = cpp.splitlines()
    try:
        i0 = next(i for i, l in enumerate(cpp_lines) if l.startswith("static Config readConfig("))
        i1 = next(i for i in range(i0, len(cpp_lines)) if re.match(r"^// =+ mesh types", cpp_lines[i]))
    except StopIteration as exc:
        raise PmMcpError("polyMesher.cpp içinde readConfig bölümü bulunamadı.") from exc
    rc_lines = cpp_lines[i0:i1]
    rc_branches = _branches(rc_lines, 8)

    config_defaults = _struct_defaults(_brace_block(cpp, r"\nstruct Config\s*\n?\{"))
    # iç içe yapı alanları (BoiBody.size vb.) yanlış eşleşmesin diye yalnız bilinen alan adları kullanılır
    entries: dict[str, dict[str, Any]] = {}

    def add_branch(b: dict[str, Any], recog: str, defaults: dict[str, dict[str, Any]]) -> None:
        for k in b["keys"]:
            e = _make_entry(k, recog)
            spec = _infer_spec(k, b["text"])
            e["type"], e["values"] = spec["type"], list(spec["values"])
            if recog != "readConfig":
                for kk, vv in _hpp_ranges(k, b["text"]).items():
                    e[kk] = vv
            dv, note, fcom = _default_from_code(k, spec, b["text"], defaults)
            e["default"] = dv
            if note:
                e["default_note_en"] = note
            e["_field_comment"] = fcom
            e["_branch_text"] = b["text"]
            e["legacy"] = "legacyLayerKeys.push_back" in b["text"]
            entries[k] = e

    for b in rc_branches:
        add_branch(b, "readConfig", config_defaults)

    for fname, recog, struct_pat in (("pm_captrans.hpp", "pm_captrans", r"\nstruct Options\s*\n?\{"),
                                      ("pm_dual.hpp", "pm_dual", r"\nstruct Settings\s*\n?\{")):
        p = mesher_dir / fname
        if not p.is_file():
            continue
        src = _read(p)
        lines = src.splitlines()
        try:
            j0 = next(i for i, l in enumerate(lines) if re.match(r"^inline bool readKey\(", l))
        except StopIteration:
            continue
        j1 = next((i for i in range(j0 + 1, len(lines)) if lines[i].startswith("}")), len(lines))
        defaults = _struct_defaults(_brace_block(src, struct_pat))
        for b in _branches(lines[j0:j1], 4):
            add_branch(b, recog, defaults)

    # ----- belgeler
    known = set(entries)
    header_docs = parse_header_docs(cpp, known)
    derleme_path = mesher_dir / "DERLEME.txt"
    derleme = parse_derleme(_read(derleme_path), known | set(header_docs)) if derleme_path.is_file() else {}
    tips = _load_tips(mesher_dir)
    rules = _load_cfg_rules(mesher_dir)
    gui_keys = _gui_written_keys(mesher_dir) - TIP_ONLY_KEYS

    # doc_only anahtarlar: belgelenmiş ama hiçbir ayrıştırıcıda olmayan camelCase başlıklar
    for k, d in header_docs.items():
        if k not in entries and _CAMEL_RE.match(k):
            entries[k] = _make_entry(k, "doc_only")
    for k in derleme:
        if k not in entries and _CAMEL_RE.match(k):
            entries[k] = _make_entry(k, "doc_only")

    tip_by_key: dict[str, list[str]] = {}
    for tk, tv in tips.items():
        first = tk.split()[0]
        if first in entries:
            tip_by_key.setdefault(first, []).append(tv if tk == first else f"[{tk}] {tv}")

    for k, e in entries.items():
        e["doc_en"] = (header_docs.get(k, {}).get("doc") or SUPPLEMENTAL_DOC.get(k) or e.get("_field_comment") or "")[:DOC_STORE_MAX]
        e["doc_tr_derleme"] = (derleme.get(k) or "")[:DOC_STORE_MAX]
        e["doc_tr_tooltip"] = "\n".join(tip_by_key.get(k, []))[:DOC_STORE_MAX]
        e["affects"] = _affects(k, rules)
        e["affects_unclassified"] = bool(rules) and k not in rules
        e["gui_exposed"] = k in gui_keys
        e["since"] = _since(e["doc_en"], e["doc_tr_derleme"])
        e["default_note_tr"] = DEFAULT_NOTES_TR.get(k, "")
        if k in SPECIAL_SYNTAX:
            typ, syn, vals = SPECIAL_SYNTAX[k]
            e["type"], e["syntax"], e["values"] = typ, syn, list(vals)
        else:
            e["syntax"] = _generic_syntax(k, e["type"], e["values"])
        if k in DEFAULT_FORCE:
            e["default"] = DEFAULT_FORCE[k]
        if e["default"] is None and k in DEFAULT_OVERRIDES:
            e["default"] = DEFAULT_OVERRIDES[k]
        if e["default"] is None and e["type"] == "enum":
            e["default"] = _default_from_text(e["values"], e["doc_en"], e["doc_tr_derleme"])
        if k in RANGES:
            lo, hi, lx, hx = RANGES[k]
            e["min"], e["max"], e["min_exclusive"], e["max_exclusive"] = lo, hi, lx, hx
        e["category"] = category_of(k)
        e.pop("_branch_text", None)
        e.pop("_field_comment", None)

    # sabit sıra: readConfig, pm_captrans, pm_dual, doc_only (kaynak sırası korunur)
    order = {"readConfig": 0, "pm_captrans": 1, "pm_dual": 2, "doc_only": 3}
    ordered = sorted(entries.values(), key=lambda e: order[e["recognised_by"]])  # sort kararlı
    from .knowledge import release_version  # gecikmeli: döngüsel içe aktarmayı önler
    try:
        rel = release_version(mesher_dir)
    except Exception:  # noqa: BLE001
        rel = None
    stats: dict[str, int] = {}
    for e in ordered:
        stats[e["recognised_by"]] = stats.get(e["recognised_by"], 0) + 1
    return {
        "catalog_version": CATALOG_VERSION,
        "release_version": rel,
        "source": {"cpp_sha256": _sha256(cpp_path), "from_snapshot": False,
                   "inputs_digest": inputs_digest(mesher_dir)},
        "stats": {"total": len(ordered), **stats},
        "entries": ordered,
    }


# ------------------------------------------------------------------------------------------------ yükleme / önbellek
_MEM: dict[tuple, dict[str, Any]] = {}


def _load_snapshot() -> dict[str, Any]:
    try:
        cat = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PmMcpError(f"cfg anahtar anlık görüntüsü okunamadı: {SNAPSHOT_PATH} ({exc})") from exc
    cat.setdefault("source", {})["from_snapshot"] = True
    return cat


def load_catalog(cfg: Any) -> dict[str, Any]:
    """Katalog: ``state_dir/cfg_keys_<cpp sha16>.json`` önbelleği; kaynak yoksa/okunamazsa anlık görüntü.

    ``cfg``: ServerConfig (``mesher_dir``, ``state_dir`` kullanılır) ya da doğrudan mesher_dir (Path/str)."""
    if isinstance(cfg, (str, Path)):
        mesher_dir, state_dir = Path(cfg), None
    else:
        mesher_dir, state_dir = Path(cfg.mesher_dir), getattr(cfg, "state_dir", None)
    cpp = mesher_dir / "polyMesher.cpp"
    if not cpp.is_file():
        return _load_snapshot()
    stamp = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) if p.is_file() else (str(p), 0, 0)
                  for p in _input_files(mesher_dir))
    if stamp in _MEM:
        return _MEM[stamp]
    cat: dict[str, Any] | None = None
    try:
        digest = inputs_digest(mesher_dir)
        cache = None
        if state_dir is not None:
            cache = Path(state_dir) / f"cfg_keys_{_sha256(cpp)[:16]}.json"
            if cache.is_file():
                try:
                    cached = json.loads(cache.read_text(encoding="utf-8"))
                    if cached.get("source", {}).get("inputs_digest") == digest:
                        cat = cached
                except (OSError, ValueError):
                    cat = None
        if cat is None:
            cat = build_catalog(mesher_dir)
            if cache is not None:
                try:
                    cache.parent.mkdir(parents=True, exist_ok=True)
                    tmp = cache.with_suffix(".tmp")
                    tmp.write_text(json.dumps(cat, ensure_ascii=False), encoding="utf-8")
                    tmp.replace(cache)
                except OSError:
                    pass
    except Exception:  # noqa: BLE001 - derleme hatası: anlık görüntüye düş
        cat = None
    if cat is None:
        cat = _load_snapshot()
    _MEM[stamp] = cat
    return cat


def index(catalog: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """{anahtar: giriş}."""
    return {e["key"]: e for e in catalog.get("entries", [])}


# ------------------------------------------------------------------------------------------------ arama
def _trim(text: str, n: int) -> str:
    if len(text) <= n:
        return text
    cut = text[:n].rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:") + " …"


def shape_entry(e: dict[str, Any], full_text: bool = False) -> dict[str, Any]:
    out = {k: v for k, v in e.items() if not k.startswith("_")}
    if not full_text:
        for f in ("doc_en", "doc_tr_tooltip", "doc_tr_derleme"):
            out[f] = _trim(out.get(f, ""), DOC_TRIM)
    return out


def search(catalog: dict[str, Any], query: str | None = None, keys: list[str] | None = None,
           category: str | None = None, limit: int = 25, full_text: bool = False) -> dict[str, Any]:
    """Katalogda ara. ``keys``: tam ad (büyük/küçük harf duyarsız, ``*``/``?`` joker) ; ``query``: serbest metin
    (Türkçe harfler katlanır; tüm sözcükler eşleşmezse herhangi biri); ``category``: kategori süzgeci."""
    entries: list[dict[str, Any]] = list(catalog.get("entries", []))
    limit = max(1, min(int(limit or 25), 300))
    not_found: list[str] = []
    if category:
        cat = category.strip().lower()
        if cat not in CATEGORIES:
            raise PmMcpError(f"Bilinmeyen kategori '{category}'. Geçerli kategoriler: {', '.join(CATEGORIES)}.")
    else:
        cat = None
    selected: list[dict[str, Any]]
    if keys:
        by_lower = {e["key"].lower(): e for e in entries}
        selected, seen = [], set()
        for k in keys:
            kl = str(k).strip().lower()
            hit = [by_lower[kl]] if kl in by_lower else [e for e in entries if fnmatch.fnmatchcase(e["key"].lower(), kl)] \
                if any(c in kl for c in "*?[") else []
            if not hit:
                not_found.append(k)
            for e in hit:
                if e["key"] not in seen:
                    seen.add(e["key"])
                    selected.append(e)
    else:
        selected = entries
    if cat:
        selected = [e for e in selected if e["category"] == cat]
    if query and query.strip():
        toks = [t for t in re.split(r"[\s,;]+", fold(query)) if t]

        def score(e: dict[str, Any], toks_: list[str]) -> tuple[int, int]:
            key = e["key"].lower()
            hay_doc = fold(" ".join([e.get("doc_en", ""), e.get("doc_tr_tooltip", ""), e.get("doc_tr_derleme", "")]))
            hay_syn = fold(e.get("syntax", "") + " " + e["category"] + " " + " ".join(e.get("values", [])))
            total, hit = 0, 0
            for t in toks_:
                s = 0
                if key == t:
                    s = 100
                elif key.startswith(t):
                    s = 60
                elif t in key:
                    s = 40
                elif t in hay_syn:
                    s = 15
                elif t in hay_doc:
                    s = 5
                if s:
                    hit += 1
                    total += s
            return hit, total

        scored = [(score(e, toks), i, e) for i, e in enumerate(selected)]
        full = [x for x in scored if x[0][0] == len(toks)]
        pool = full if full else [x for x in scored if x[0][0] > 0]
        pool.sort(key=lambda x: (-x[0][0], -x[0][1], x[1]))
        selected = [x[2] for x in pool]
    total = len(selected)
    shown = selected[:limit]
    return {"catalog_version": catalog.get("catalog_version", CATALOG_VERSION),
            "release_version": catalog.get("release_version"),
            "source": {"cpp_sha256": catalog.get("source", {}).get("cpp_sha256"),
                       "from_snapshot": bool(catalog.get("source", {}).get("from_snapshot"))},
            "total": total, "returned": len(shown), "truncated": total > len(shown), "not_found": not_found,
            "entries": [shape_entry(e, full_text) for e in shown]}


def suggest(key: str, catalog: dict[str, Any], n: int = 3) -> list[str]:
    """Yazım hatası için en yakın anahtarlar."""
    names = [e["key"] for e in catalog.get("entries", []) if e["recognised_by"] != "doc_only"]
    low = {k.lower(): k for k in names}
    close = difflib.get_close_matches(key.lower(), list(low), n=n, cutoff=0.7)
    return [low[c] for c in close]


# ------------------------------------------------------------------------------------------------ CLI
def write_snapshot(mesher_dir: Path, out: Path | None = None) -> Path:
    cat = build_catalog(mesher_dir)
    out = Path(out) if out else SNAPSHOT_PATH
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(cat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="polyMesher cfg anahtar kataloğu")
    ap.add_argument("--mesher-dir", default=None)
    ap.add_argument("--write-snapshot", action="store_true")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    md = Path(a.mesher_dir) if a.mesher_dir else PACKAGE_DIR.parents[2] / "bilesenler" / "polymesher"
    if a.write_snapshot:
        p = write_snapshot(md, Path(a.out) if a.out else None)
        print(f"yazıldı: {p}", file=sys.stderr)
        return 0
    cat = build_catalog(md)
    print(json.dumps(cat["stats"], ensure_ascii=False, indent=1), file=sys.stderr)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
