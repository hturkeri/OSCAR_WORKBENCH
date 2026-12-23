"""WP3: cfg anahtar kataloğu (keyref)."""
from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

PKG = Path(__file__).resolve().parents[1]
if str(PKG) not in sys.path:
    sys.path.insert(0, str(PKG))

from polymesher_mcp import keyref  # noqa: E402
from polymesher_mcp.errors import PmMcpError  # noqa: E402

REPO = PKG.parents[1]
MESHER = REPO / "bilesenler" / "polymesher"

pytestmark = pytest.mark.skipif(not (MESHER / "polyMesher.cpp").is_file(), reason="polyMesher kaynağı yok")

REQUIRED_FIELDS = {"key", "syntax", "default", "values", "category", "since", "affects", "gui_exposed", "recognised_by",
                   "doc_en", "doc_tr_tooltip", "doc_tr_derleme", "type"}


@pytest.fixture(scope="module")
def catalog():
    return keyref.build_catalog(MESHER)


@pytest.fixture(scope="module")
def by_key(catalog):
    return keyref.index(catalog)


def _readconfig_keys() -> set[str]:
    src = (MESHER / "polyMesher.cpp").read_text(encoding="utf-8", errors="replace")
    a = src.index("static Config readConfig(")
    b = re.search(r"^// =+ mesh types", src[a:], re.M).start() + a
    return set(re.findall(r'key == "(\w+)"', src[a:b]))


def _hpp_keys(name: str) -> set[str]:
    src = (MESHER / name).read_text(encoding="utf-8", errors="replace")
    a = src.index("inline bool readKey(")
    b = src.index("\n}\n", a)
    return set(re.findall(r'key == "(\w+)"', src[a:b]))


# ------------------------------------------------------------------------------------------------ içerik
def test_catalog_has_every_readconfig_key(catalog, by_key):
    keys = _readconfig_keys()
    assert len(keys) >= 110
    missing = [k for k in keys if k not in by_key]
    assert not missing
    assert all(by_key[k]["recognised_by"] == "readConfig" for k in keys)
    assert catalog["stats"]["readConfig"] >= 110
    assert catalog["catalog_version"] == keyref.CATALOG_VERSION
    assert re.fullmatch(r"v\d+(\.\d+)*", catalog["release_version"])    # SURUM_NOTLARI_v*.txt içindeki en yeni sürüm
    assert len(catalog["source"]["cpp_sha256"]) == 64


def test_hpp_keys_are_attributed(by_key):
    cap, dual = _hpp_keys("pm_captrans.hpp"), _hpp_keys("pm_dual.hpp")
    assert len(cap) >= 15 and len(dual) >= 30
    for k in cap:
        assert by_key[k]["recognised_by"] == "pm_captrans", k
    for k in dual:
        assert by_key[k]["recognised_by"] == "pm_dual", k
    for k in ("dualCentre", "dualSafeZone", "smoothTarget", "smoothPerturb", "edgeMerge", "smallFace"):
        assert by_key[k]["recognised_by"] == "pm_dual"
    for k in ("capSeed", "capSeedRatio", "capSizeScale", "capRecord"):
        assert by_key[k]["recognised_by"] == "pm_captrans"


def test_every_entry_has_schema(catalog):
    seen = set()
    for e in catalog["entries"]:
        assert REQUIRED_FIELDS <= set(e), e["key"]
        assert e["key"] not in seen
        seen.add(e["key"])
        assert e["category"] in keyref.CATEGORIES
        assert e["recognised_by"] in keyref.RECOGNISED
        assert e["affects"] in ("all", "surface+volume", "volume", "none", "surface")
        assert isinstance(e["values"], list)
        assert e["syntax"].startswith(e["key"])


def test_defaults_spot_check(by_key):
    exp = {"maxNonOrtho": 70, "maxSkewness": 4, "growthRate": 1.2, "renumber": "on", "meshFormat": "binary",
           "faceSizing": "auto", "tetAlgorithm": "hxt", "threads": 0, "tetThreads": 1, "diagnostics": "light",
           "capSeedRatio": 1.5, "dualSafeZone": 0.04, "layerMethod": "first", "featureEdges": "union",
           "faceTetPolish": "on", "planarFaces": "on", "planarStrict": "off", "cadFeatures": "on",
           "dualCentre": "blend", "layerKeepFirstHeight": "off", "surfaceCleanup": "first", "faceTetGate": "tolerant",
           "layerThickness": "local", "sizeGrowth": "envelope", "sizeCompare": "off", "capStart": "off",
           "capThicknessRatio": 3, "capGapCells": 2}
    for k, v in exp.items():
        assert by_key[k]["default"] == v, (k, by_key[k]["default"])
    # işaretçi (negatif) varsayılanlar boş bırakılır, nedeni notta yazılır
    assert by_key["minSize"]["default"] is None and by_key["minSize"]["default_note_tr"]
    assert by_key["maxCellSize"]["default"] is None


def test_diag_keys(by_key):
    """Tanı çıktısı anahtarları (docs/tani_ciktilari.md): katalogda, anlık görüntüde, 'ağı değiştirmez' sınıfında."""
    s, f = by_key["diagSets"], by_key["diagFields"]
    assert s["type"] == "enum" and s["values"] == ["auto", "on", "off"] and s["default"] == "auto"
    assert s["syntax"] == "diagSets auto|on|off"
    assert f["type"] == "onoff" and f["default"] == "off"
    for e in (s, f):
        assert e["recognised_by"] == "readConfig" and e["category"] == "diagnostics"
        assert e["affects"] == "none" and e["affects_unclassified"] is False        # pmgui.rev_deps: ağı değiştirmez
        assert e["doc_en"] and e["doc_tr_tooltip"] and not e["gui_exposed"]
    assert "polymesher_tani.json" in s["doc_en"] and "taniKodu" in f["doc_en"]
    snap = {e["key"]: e for e in json.loads(keyref.SNAPSHOT_PATH.read_text(encoding="utf-8"))["entries"]}
    assert snap["diagSets"]["values"] == ["auto", "on", "off"] and snap["diagFields"]["affects"] == "none"


def test_diag_keys_validate(catalog):
    from polymesher_mcp import cfgtools

    def V(text):
        return cfgtools.validate(text, cfg_dir=Path("/nonexistent_dir"), sandbox=None, catalog=catalog, max_threads=2)
    ok = V("geometry a.step\ndiagSets on\ndiagFields on\n")
    assert not [e for e in ok["errors"] + ok["warnings"] if e.get("key") in ("diagSets", "diagFields")]
    bad = V("geometry a.step\ndiagSets belki\n")
    assert [e for e in bad["errors"] if e.get("key") == "diagSets" and e.get("code") == "enum"]


def test_values_types_and_ranges(by_key):
    assert by_key["renumber"]["type"] == "onoff" and by_key["renumber"]["values"] == ["on", "off"]
    assert set(by_key["faceSizing"]["values"]) == {"auto", "uniform", "graded", "local"}
    assert set(by_key["layerKeepFirstHeight"]["values"]) == {"on", "off", "grow"}
    assert by_key["growthRate"]["min"] == 1 and not by_key["growthRate"]["min_exclusive"]
    assert by_key["capSeedRatio"]["min"] == 0.25 and by_key["capSeedRatio"]["max"] == 100
    assert by_key["dualSafeZone"]["max"] == 0.25 and by_key["dualSafeZone"]["max_exclusive"]
    assert by_key["layers"]["type"] == "complex" and "aspectRatio" in by_key["layers"]["values"]
    assert by_key["layerSmoothIter"]["legacy"] is True


def test_docs_attached(by_key):
    assert "maxNonOrtho" in by_key["maxNonOrtho"]["doc_en"] or "limits" in by_key["maxNonOrtho"]["doc_en"]
    assert by_key["dualSafeZone"]["doc_en"]
    assert by_key["cadFeatures"]["doc_en"] and by_key["cadFeatures"]["doc_tr_derleme"]
    assert by_key["cadFeatures"]["since"] == "v33.2"
    assert by_key["geometry"]["doc_en"]           # tamamlayıcı belge
    assert by_key["minSize"]["doc_tr_derleme"]   # 'minSize/maxSize verilmezse' satırı


def test_tips_attached(catalog, by_key):
    from polymesher_mcp import pmlib
    tips = pmlib.pmgui("run_settings").TIPS
    n = 0
    for tk in tips:
        first = tk.split()[0]
        if first in by_key:
            n += 1
            assert by_key[first]["doc_tr_tooltip"], tk
    assert n >= 15
    assert "growthRate" in by_key and by_key["growthRate"]["doc_tr_tooltip"]
    assert by_key["maxVolumeRatio"]["doc_tr_tooltip"]
    assert by_key["layers"]["doc_tr_tooltip"]


def test_affects_matches_rev_deps(by_key):
    from polymesher_mcp import pmlib
    rules = pmlib.pmgui("rev_deps").CFG_RULES
    label = {("geometry", "surface", "volume"): "all", ("surface", "volume"): "surface+volume", ("volume",): "volume",
             (): "none"}
    checked = 0
    for k, kinds in rules.items():
        if k in by_key:
            assert by_key[k]["affects"] == label[tuple(kinds)], k
            checked += 1
    assert checked >= 60
    # sınıflandırılmamış anahtar -> all (rev_deps davranışı)
    assert by_key["planarSweeps"]["affects"] == "all" and by_key["planarSweeps"]["affects_unclassified"] is True


def test_gui_exposed(by_key):
    for k in ("maxNonOrtho", "layers", "faceSizing", "meshFormat", "edgeMerge"):
        assert by_key[k]["gui_exposed"], k
    for k in ("dualCentre", "capSeedRatio", "tetOptimize"):
        assert not by_key[k]["gui_exposed"], k


# ------------------------------------------------------------------------------------------------ hpp yok -> doc_only
def test_header_only_keys_without_hpp(tmp_path):
    d = tmp_path / "polymesher"
    (d / "pmgui").mkdir(parents=True)
    for n in ("polyMesher.cpp", "DERLEME.txt"):
        shutil.copy(MESHER / n, d / n)
    for n in ("run_settings.py", "rev_deps.py", "bl_settings.py"):
        shutil.copy(MESHER / "pmgui" / n, d / "pmgui" / n)
    cat = keyref.build_catalog(d)
    by = keyref.index(cat)
    assert cat["stats"]["readConfig"] >= 110
    for k in ("dualCentre", "dualSafeZone", "smoothTarget", "smoothPerturb", "capSeedRatio", "capSizeReach"):
        assert by[k]["recognised_by"] == "doc_only", k
        assert by[k]["doc_en"]
    assert by["capSeed"]["recognised_by"] == "doc_only"
    assert cat["stats"].get("pm_dual", 0) == 0 and cat["stats"]["doc_only"] >= 30


def test_build_without_cpp_raises(tmp_path):
    with pytest.raises(PmMcpError):
        keyref.build_catalog(tmp_path)


# ------------------------------------------------------------------------------------------------ snapshot / önbellek
def test_snapshot_fallback_without_cpp(tmp_path):
    cfg = SimpleNamespace(mesher_dir=tmp_path / "yok", state_dir=tmp_path / "st")
    cat = keyref.load_catalog(cfg)
    assert cat["source"]["from_snapshot"] is True
    assert cat["stats"]["readConfig"] >= 110
    res = keyref.search(cat, keys=["maxNonOrtho"])
    assert res["source"]["from_snapshot"] is True and res["entries"][0]["default"] == 70


def test_snapshot_matches_sources(catalog):
    snap = json.loads(keyref.SNAPSHOT_PATH.read_text(encoding="utf-8"))
    assert snap["source"]["cpp_sha256"] == catalog["source"]["cpp_sha256"], \
        "polyMesher.cpp değişti: python -m polymesher_mcp.keyref --write-snapshot ile anlık görüntüyü yenileyin"
    assert [(e["key"], e["recognised_by"], e["default"]) for e in snap["entries"]] == \
           [(e["key"], e["recognised_by"], e["default"]) for e in catalog["entries"]]


def test_catalog_cache_file(tmp_path, monkeypatch):
    cfg = SimpleNamespace(mesher_dir=MESHER, state_dir=tmp_path / "state")
    keyref._MEM.clear()
    cat = keyref.load_catalog(cfg)
    assert cat["source"]["from_snapshot"] is False
    files = list((tmp_path / "state").glob("cfg_keys_*.json"))
    assert len(files) == 1 and re.fullmatch(r"cfg_keys_[0-9a-f]{16}\.json", files[0].name)
    # ikinci yükleme önbellekten: derleme çağrılmamalı
    keyref._MEM.clear()
    monkeypatch.setattr(keyref, "build_catalog", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("derlendi")))
    cat2 = keyref.load_catalog(cfg)
    assert cat2["stats"] == cat["stats"]


# ------------------------------------------------------------------------------------------------ arama
def test_search_by_keys_and_glob(catalog):
    r = keyref.search(catalog, keys=["maxnonortho", "layerG*", "yokBoyleBirAnahtar"])
    names = [e["key"] for e in r["entries"]]
    assert names[0] == "maxNonOrtho" and "layerGroupAngle" in names and "layerGapClearance" in names
    assert r["not_found"] == ["yokBoyleBirAnahtar"]
    assert r["total"] == len(names)


def test_search_query_turkish_and_ranking(catalog):
    r = keyref.search(catalog, query="katman büyüme")
    names = [e["key"] for e in r["entries"]]
    assert "layers" in names[:10]
    r = keyref.search(catalog, query="layerTermination")
    assert r["entries"][0]["key"] == "layerTermination"
    r = keyref.search(catalog, query="skewness")
    assert any(e["key"] == "maxSkewness" for e in r["entries"])


def test_search_category_limit_truncation(catalog):
    r = keyref.search(catalog, category="dual", limit=5)
    assert r["returned"] == 5 and r["total"] > 5 and r["truncated"] is True
    assert all(e["category"] == "dual" for e in r["entries"])
    with pytest.raises(PmMcpError):
        keyref.search(catalog, category="bilinmeyen")
    r = keyref.search(catalog, category="cap", limit=300)
    assert {e["key"] for e in r["entries"]} >= {"capSeed", "capStart", "capSeedRatio"}


def test_search_trims_text_unless_full(catalog):
    short = keyref.search(catalog, keys=["layerJunctionThinning"])["entries"][0]
    full = keyref.search(catalog, keys=["layerJunctionThinning"], full_text=True)["entries"][0]
    assert len(short["doc_en"]) <= keyref.DOC_TRIM + 3 and len(full["doc_en"]) > keyref.DOC_TRIM
    assert short["doc_en"].endswith("…")


def test_suggest(catalog):
    assert "maxNonOrtho" in keyref.suggest("maxNonOrto", catalog)
    assert keyref.suggest("zzzzzzzz", catalog) == []
