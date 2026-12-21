"""Qt-free tests of pmgui.run_settings: defaults, the cfg line of every option, options the backend ignores, old /
invalid settings, the dependency rules, and the real backend accepting every written line (and giving the same mesh for
explicit defaults as for no line at all)."""
import ast
import filecmp
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, REPO)
from pmgui import bl_log, bl_settings, rev_deps, run_settings as rs  # noqa: E402

BACKEND = os.path.join(REPO, "polyMesher")
STEP = os.path.join(REPO, "run", "kutu_silindir.step")


def gui_default_state():
    tree = ast.parse(open(os.path.join(REPO, "polymesher_gui.py"), encoding="utf-8").read())
    for n in ast.walk(tree):
        if isinstance(n, ast.FunctionDef) and n.name == "default_state":
            return ast.literal_eval([x for x in n.body if isinstance(x, ast.Return)][0].value)


def S(**kw):
    d = rs.normalize_sizing({})
    d.update(kw)
    return d


def V(**kw):
    d = rs.normalize_volume({})
    d.update(kw)
    return d


LAY = dict(bl_settings.LAYER_DEFAULTS)
WALLS = ["walls"]


def vlines(volume=None, sizing=None, layers=None, zones=WALLS, per=False):
    return rs.volume_cfg_lines(volume or V(), sizing or S(), layers or LAY, zones, per)


class TestDefaults(unittest.TestCase):
    def test_gui_literals_match_the_module(self):
        st = gui_default_state()
        for k, v in rs.SIZING_DEFAULTS.items():
            self.assertEqual(st["sizing"][k], v, k)
        for k, v in rs.VOLUME_DEFAULTS.items():
            self.assertEqual(st["volume"][k], v, k)
        self.assertEqual(st["sizing"]["growth"], rs.GROWTH_DEFAULT)

    def test_untouched_writes_nothing(self):
        self.assertEqual(rs.surface_cfg_lines(S()), [])
        self.assertEqual(vlines(), [])
        self.assertEqual(vlines(zones=[]), [])
        self.assertEqual(vlines(layers=dict(LAY, enabled=False)), [])
        self.assertEqual(rs.surface_cfg_lines(rs.normalize_sizing(gui_default_state()["sizing"])), [])
        self.assertEqual(rs.volume_cfg_lines(gui_default_state()["volume"], gui_default_state()["sizing"], LAY, WALLS), [])

    def test_backend_defaults_are_the_documented_ones(self):
        v = rs.VOLUME_DEFAULTS
        self.assertEqual((v["sizeSources"], v["sizeGrowth"], v["sizeFieldMode"], v["volumeSizeScale"], v["maxVolumeRatio"],
                          v["capThicknessRatio"], v["capGapCells"], v["facePlanarTol"]), ("wall", "envelope", "geometric",
                                                                                          1.0, 0.0, 3.0, 2.0, 0.05))
        self.assertTrue(all(v[k] for k in ("planarFaces", "planarSplit", "edgeMerge", "smallFace", "smoothTarget",
                                           "smoothPerturb")))
        self.assertFalse(v["planarStrict"] or v["capStart"])
        self.assertEqual(v["meshFormat"], "binary")  # polyMesher.cpp: meshBinary = true (v27.1)


class TestSurfaceLines(unittest.TestCase):
    def test_each_option_writes_exactly_its_line(self):
        cases = [
            (S(surfaceCurvature=True), ["surfaceCurvature on"]),
            (S(surfaceCurvature=True, surfaceGrowthMode="value", surfaceGrowth=1.3), ["surfaceCurvature on", "surfaceGrowth 1.3"]),
            (S(surfaceCurvature=True, surfaceGrowthMode="off"), ["surfaceCurvature on", "surfaceGrowth off"]),
            (S(gapCells=5), ["gapCells 5"]),
            (S(gapCells=5, gapPatches=["a", "b"]), ["gapCells 5 patches a b"]),
            (S(gapCells=3, gapAngle=30.0), ["gapCells 3", "gapAngle 30"]),
            (S(narrowFaceCells=1), ["narrowFaceCells 1"]),
            (S(narrowFaceCells=1, narrowFaceSpread=3), ["narrowFaceCells 1", "narrowFaceSpread 3"]),
            (S(narrowFaceSpread=3), []),  # nothing to limit without narrowFaceCells: greyed out, not written
            (S(surfaceImprove=True), ["surfaceImprove on"]),
            (S(boiBelowMinSize=True), ["boiBelowMinSize on"]),
            (S(faceSizing="local"), []),  # faceSizing itself is written by the GUI's fixed sizing lines
        ]
        for sizing, want in cases:
            self.assertEqual(rs.surface_cfg_lines(sizing), want, sizing)

    def test_local_implies_curvature_and_enables_growth(self):
        s = S(faceSizing="local", surfaceCurvature=True, surfaceGrowthMode="value", surfaceGrowth=1.1)
        self.assertEqual(rs.surface_cfg_lines(s), ["surfaceGrowth 1.1"])  # surfaceCurvature on would be redundant
        self.assertFalse(rs.surface_effects(s)["surfaceCurvature"][0])

    def test_surface_growth_needs_a_surface_size_request(self):
        s = S(surfaceGrowthMode="value", surfaceGrowth=1.1)
        self.assertFalse(rs.surface_effects(s)["surfaceGrowth"][0])
        self.assertEqual(rs.surface_cfg_lines(s), [])  # greyed out and not written: the backend ignores it
        for k, v in (("gapCells", 2), ("narrowFaceCells", 1), ("surfaceCurvature", True), ("faceSizing", "local")):
            s2 = dict(s, **{k: v})
            self.assertTrue(rs.surface_effects(s2)["surfaceGrowth"][0], k)
            self.assertIn("surfaceGrowth 1.1", rs.surface_cfg_lines(s2), k)

    def test_narrow_spread_needs_narrow_face_cells(self):
        self.assertFalse(rs.surface_effects(S(narrowFaceSpread=3))["narrowFaceSpread"][0])
        self.assertTrue(rs.surface_effects(S(narrowFaceCells=1, narrowFaceSpread=3))["narrowFaceSpread"][0])
        self.assertEqual(rs.normalize_sizing({"narrowFaceSpread": "x"})["narrowFaceSpread"], 0)
        self.assertEqual(rs.normalize_sizing({"narrowFaceSpread": -2})["narrowFaceSpread"], 0)

    def test_gap_options_need_gap_cells(self):
        e = rs.surface_effects(S(gapCells=0, gapAngle=30, gapPatches=["a"]))
        self.assertFalse(e["gapAngle"][0] or e["gapPatches"][0])
        self.assertEqual(rs.surface_cfg_lines(S(gapCells=0, gapAngle=30, gapPatches=["a"])), [])
        self.assertTrue(rs.surface_effects(S(gapCells=2))["gapAngle"][0])

    def test_gap_patches_are_cut_to_existing_walls(self):
        s = S(gapCells=4, gapPatches=["wall1", "gone"])
        self.assertEqual(rs.surface_cfg_lines(s, ["wall1", "wall2"]), ["gapCells 4 patches wall1"])
        self.assertEqual(rs.surface_cfg_lines(s, None), ["gapCells 4 patches wall1 gone"])
        self.assertIn("artık yok", rs.check_surface(S(gapCells=4, gapPatches=["gone"]), ["wall1"]))
        self.assertEqual(rs.check_surface(s, ["wall1"]), "")
        self.assertEqual(rs.check_surface(S(gapCells=4), ["wall1"]), "")

    def test_tooltips_state_the_documented_limits(self):
        T = rs.TIPS
        self.assertIn("BL aralık payı", T["gapCells"])
        self.assertIn("varsayılan değildir", T["gapCells"])
        self.assertIn("BL ilk yüksekliği", T["faceSizing local"])
        self.assertIn("surfaceGrowth", T["faceSizing local"])
        self.assertIn("gapCells", T["faceSizing local"])


class TestVolumeLines(unittest.TestCase):
    def test_each_option_writes_exactly_its_line(self):
        cases = [
            (V(maxVolumeRatio=5.0), ["maxVolumeRatio 5"]),
            (V(maxVolumeRatio=2.5), ["maxVolumeRatio 2.5"]),
            (V(sizeGrowth="graph"), ["sizeGrowth graph"]),
            (V(sizeGrowth="source"), ["sizeGrowth source"]),
            (V(sizeGrowth="graph", sizeFieldMode="field"), ["sizeGrowth graph", "sizeFieldMode field"]),
            (V(sizeSources="cap"), ["sizeSources cap"]),
            (V(capStart=True), ["capStart on"]),
            (V(capStart=True, capThicknessRatio=2.0), ["capStart on", "capThicknessRatio 2"]),
            (V(capStart=True, capGapCells=0.0), ["capStart on", "capGapCells 0"]),
            (V(capStart=True, capThicknessRatio=0.0, capGapCells=4.0), ["capStart on", "capThicknessRatio 0", "capGapCells 4"]),
            (V(volumeSizeScale=0.8), ["volumeSizeScale 0.8"]),
            (V(featureEdges="wall"), ["featureEdges wall"]),
            (V(featureEdges="cap"), ["featureEdges cap"]),
            (V(cadFeatures=False), ["cadFeatures off"]),
            (V(cadFeatures=False, featureEdges="wall"), ["featureEdges wall", "cadFeatures off"]),
            (V(planarFaces=False), ["planarFaces off"]),
            (V(facePlanarTol=0.02), ["facePlanarTol 0.02"]),
            (V(planarSplit=False), ["planarSplit off"]),
            (V(planarStrict=True), ["planarStrict on"]),
            (V(edgeMerge=False), ["edgeMerge off"]),
            (V(smallFace=False), ["smallFace off"]),
            (V(smoothTarget=False), ["smoothTarget off"]),
            (V(smoothPerturb=False), ["smoothPerturb off"]),
            (V(edgeMerge=False, smallFace=False, smoothTarget=False, smoothPerturb=False),
             ["edgeMerge off", "smallFace off", "smoothTarget off", "smoothPerturb off"]),
        ]
        for vol, want in cases:
            self.assertEqual(vlines(vol), want, vol)

    def test_cad_features_is_written_only_when_off_in_every_method(self):
        # v33.2: on is the backend default, so an old project's cfg stays byte-identical; the key is not an
        # "effects" control: the backend decides the CAD face border in every method (BL-first, legacy, no layers)
        self.assertEqual(rs.VOLUME_DEFAULTS["cadFeatures"], True)
        self.assertEqual(vlines(V()), [])
        self.assertEqual(vlines(V(cadFeatures=True)), [])
        self.assertNotIn("cadFeatures", rs.effects(S(), V(), LAY, WALLS))
        for layers, zones in ((LAY, WALLS), ({"enabled": False}, [])):
            self.assertEqual(rs.volume_cfg_lines(V(cadFeatures=False), S(), layers, zones), ["cadFeatures off"])
        # a project saved before v33.2 has no key: loads as on
        old = dict(rs.VOLUME_DEFAULTS)
        del old["cadFeatures"]
        self.assertTrue(rs.normalize_volume(old)["cadFeatures"])
        self.assertIs(rs.normalize_volume({"cadFeatures": 0})["cadFeatures"], False)

    def test_cap_start_implies_cap_sources_so_only_capstart_is_written(self):
        self.assertEqual(vlines(V(sizeSources="cap", capStart=True)), ["capStart on"])
        e = rs.effects(S(), V(sizeSources="cap", capStart=True), LAY, WALLS)
        self.assertFalse(e["sizeSources"][0])
        self.assertTrue(e["capThicknessRatio"][0] and e["capGapCells"][0])

    def test_checkmesh_limits_default_on_written_only_when_off(self):
        self.assertNotIn("checkMeshLimits off", vlines(V()))
        self.assertIn("checkMeshLimits off", vlines(V(checkMeshLimits=False)))

    def test_options_the_backend_ignores_are_greyed_and_not_written(self):
        # no layers / no wall / legacy method: no cap data, no wall-decided feature edges
        # (v33.8: periodic patches no longer force the legacy method, so they are not in this list)
        busy = V(sizeSources="cap", capStart=True, capThicknessRatio=2.0, featureEdges="wall")
        for layers, zones, per in ((dict(LAY, enabled=False), WALLS, False), (LAY, [], False),
                                   (dict(LAY, layerMethod="legacy"), WALLS, False), (dict(LAY, layerMethod="legacy"), WALLS, True)):
            e = rs.effects(S(), busy, layers, zones, per)
            for k in ("capStart", "sizeSources", "capThicknessRatio", "capGapCells", "featureEdges"):
                self.assertFalse(e[k][0], (k, layers, zones, per))
                self.assertTrue(e[k][1], k)  # the reason is given
            self.assertEqual(rs.volume_cfg_lines(busy, S(), layers, zones, per), [], (layers, zones, per))
        self.assertEqual(vlines(busy), ["capStart on", "capThicknessRatio 2", "featureEdges wall"])

    def test_cap_needs_a_size_field_it_can_renew(self):
        # envelope + faceSizing uniform / graded: the backend warns and keeps the old field
        for fs in ("uniform", "graded"):
            e = rs.effects(S(faceSizing=fs), V(), LAY, WALLS)
            self.assertFalse(e["capStart"][0], fs)
            self.assertEqual(vlines(V(capStart=True), S(faceSizing=fs)), [], fs)
            # graph / source carriers use the cap sources in every mode
            self.assertEqual(vlines(V(capStart=True, sizeGrowth="graph"), S(faceSizing=fs)),
                             ["sizeGrowth graph", "capStart on"], fs)
        for fs in ("auto", "local"):
            self.assertTrue(rs.effects(S(faceSizing=fs), V(), LAY, WALLS)["capStart"][0])

    def test_size_sources_only_matters_for_the_envelope(self):
        self.assertTrue(rs.effects(S(), V(), LAY, WALLS)["sizeSources"][0])
        e = rs.effects(S(), V(sizeGrowth="graph"), LAY, WALLS)
        self.assertFalse(e["sizeSources"][0])
        self.assertEqual(vlines(V(sizeGrowth="graph", sizeSources="cap")), ["sizeGrowth graph"])

    def test_field_mode_needs_graph_or_source(self):
        self.assertFalse(rs.effects(S(), V(), LAY, WALLS)["sizeFieldMode"][0])
        self.assertEqual(vlines(V(sizeFieldMode="field")), [])  # backend NOTE: no effect with envelope
        self.assertTrue(rs.effects(S(), V(sizeGrowth="source"), LAY, WALLS)["sizeFieldMode"][0])

    def test_planar_dependencies(self):
        e = rs.effects(S(), V(planarFaces=False), LAY, WALLS)
        self.assertFalse(e["facePlanarTol"][0] or e["planarSplit"][0] or e["planarStrict"][0])
        self.assertEqual(vlines(V(planarFaces=False, facePlanarTol=0.01, planarSplit=False, planarStrict=True)),
                         ["planarFaces off"])
        e = rs.effects(S(), V(planarSplit=False), LAY, WALLS)
        self.assertFalse(e["planarStrict"][0])  # strict concerns the cuts
        self.assertEqual(vlines(V(planarSplit=False, planarStrict=True)), ["planarSplit off"])
        self.assertEqual(vlines(V(facePlanarTol=0.02, planarStrict=True)), ["facePlanarTol 0.02", "planarStrict on"])

    def test_strict_warning_is_in_the_tooltip(self):
        t = rs.TIPS["planarStrict"]
        self.assertIn("KALİTE SINIRLARININ ÖNÜNE", t)
        self.assertIn("dışında kalabilir", t)

    def test_the_three_growth_controls_are_different_texts(self):
        tips = {rs.TIP_GROWTH_LENGTH, rs.TIP_VOLUME_RATIO, rs.TIP_GROWTH_LAYER}
        self.assertEqual(len(tips), 3)
        labels = {rs.LABEL_GROWTH_LENGTH, rs.LABEL_VOLUME_RATIO, rs.LABEL_GROWTH_LAYER}
        self.assertEqual(labels, {"Uzunluk büyüme oranı", "Komşu hacim oranı sınırı", "Katman kalınlık büyümesi"})
        self.assertIn("1.728", rs.TIP_GROWTH_LENGTH)
        self.assertIn("g³", rs.TIP_GROWTH_LENGTH)
        self.assertIn("zorlanmaz", rs.TIP_GROWTH_LENGTH)
        self.assertIn("UZUNLUĞU", rs.TIP_GROWTH_LENGTH)
        self.assertIn("bağımsız", rs.TIP_VOLUME_RATIO)
        self.assertIn("kapalı", rs.TIP_VOLUME_RATIO)
        for t in (rs.TIP_GROWTH_LAYER,):  # the layer growth cross-references the other two
            self.assertIn("growthRate", t)
            self.assertIn("maxVolumeRatio", t)
        self.assertIn("deneysel öneri", rs.EXPERIMENTAL)
        self.assertIn("Deneysel öneri", rs.TIPS["capStart"])
        self.assertIn("Deneysel öneri", rs.TIPS["sizeSources"])


class TestValidation(unittest.TestCase):
    def test_old_and_invalid_settings(self):
        old = {"minSize": 0.5, "maxSize": 8.0, "growth": 1.2, "curvAngle": 18.0, "faceSizing": "auto", "faceSizeRatio": 1.5}
        s = rs.normalize_sizing(old)
        for k, v in rs.SIZING_DEFAULTS.items():
            self.assertEqual(s[k], v, k)
        self.assertEqual((s["minSize"], s["maxSize"], s["faceSizeRatio"]), (0.5, 8.0, 1.5))
        bad = rs.normalize_sizing({"growth": 0.5, "faceSizing": "x", "surfaceGrowthMode": "y", "gapCells": -3,
                                   "gapAngle": 95, "narrowFaceCells": "z", "gapPatches": None})
        self.assertEqual((bad["growth"], bad["faceSizing"], bad["surfaceGrowthMode"], bad["gapCells"], bad["gapAngle"],
                          bad["narrowFaceCells"], bad["gapPatches"]), (1.2, "auto", "default", 0, 45.0, 0, []))
        self.assertEqual(rs.normalize_sizing({"growth": 1.0})["growth"], 1.0)  # constant size is allowed (backend: >= 1)
        v = rs.normalize_volume({"maxNonOrtho": 70.0})
        for k, d in rs.VOLUME_DEFAULTS.items():
            self.assertEqual(v[k], d, k)
        self.assertEqual(v["maxNonOrtho"], 70.0)
        bad = rs.normalize_volume({"maxVolumeRatio": 0.5, "sizeSources": "x", "sizeGrowth": "y", "volumeSizeScale": 3,
                                   "capThicknessRatio": -1, "featureEdges": "z", "facePlanarTol": 0})
        self.assertEqual((bad["maxVolumeRatio"], bad["sizeSources"], bad["sizeGrowth"], bad["volumeSizeScale"],
                          bad["capThicknessRatio"], bad["featureEdges"], bad["facePlanarTol"]),
                         (0.0, "wall", "envelope", 1.0, 3.0, "union", 0.05))
        self.assertEqual(rs.normalize_volume(None), rs.VOLUME_DEFAULTS)

    def test_check_volume_blocks_invalid_limits(self):
        self.assertEqual(rs.check_volume(V()), "")
        self.assertEqual(rs.check_volume({"maxVolumeRatio": 1.5, "volumeSizeScale": 1.0}), "")
        for bad in (0.5, 1.0, -2):
            self.assertIn("1'den büyük", rs.check_volume({"maxVolumeRatio": bad, "volumeSizeScale": 1.0}), bad)
        self.assertIn("(0, 1]", rs.check_volume({"maxVolumeRatio": 0, "volumeSizeScale": 1.5}))
        self.assertIn("sayı", rs.check_volume({"maxVolumeRatio": "x"}))


class TestDependencyRules(unittest.TestCase):
    def test_surface_keys_make_surface_and_volume_stale(self):
        for k in rs.SIZING_DEFAULTS:
            self.assertEqual(rev_deps.classify_key("sizing." + k)[0], ("surface", "volume"), k)
        self.assertEqual(rev_deps.classify_key("sizing.growth")[0], ("surface", "volume"))
        for kw in ("surfaceCurvature", "surfaceGrowth", "gapCells", "gapAngle", "narrowFaceCells", "narrowFaceSpread",
                   "surfaceImprove", "boiBelowMinSize"):
            self.assertEqual(rev_deps.CFG_RULES[kw], rev_deps.CFG_RULES["faceSizing"], kw)

    def test_volume_keys_make_only_the_volume_stale(self):
        for k in rs.VOLUME_DEFAULTS:
            self.assertEqual(rev_deps.classify_key("volume." + k)[0], ("volume",), k)
        for kw in ("maxVolumeRatio", "sizeSources", "capStart", "capThicknessRatio", "capGapCells", "sizeGrowth",
                   "sizeFieldMode", "volumeSizeScale", "featureEdges", "cadFeatures", "planarFaces", "facePlanarTol",
                   "planarSplit", "planarStrict", "edgeMerge", "smallFace", "smoothTarget", "smoothPerturb"):
            self.assertEqual(rev_deps.CFG_RULES[kw], ("volume",), kw)
        old = "growthRate 1.2\n"
        self.assertEqual(rev_deps.diff_cfg(old, old + "maxVolumeRatio 5\n", "surface"), [])
        self.assertEqual(len(rev_deps.diff_cfg(old, old + "maxVolumeRatio 5\n", "volume")), 1)
        self.assertEqual(len(rev_deps.diff_cfg(old, old + "gapCells 3\n", "surface")), 1)

    def test_every_new_key_is_classified(self):
        st = gui_default_state()
        for k, v in st["sizing"].items():
            self.assertNotEqual(rev_deps.classify_key("sizing." + k)[1], "(unclassified)", k)
        for k, v in st["volume"].items():
            self.assertNotEqual(rev_deps.classify_key("volume." + k)[1], "(unclassified)", k)


@unittest.skipUnless(os.path.isfile(BACKEND) and os.path.isfile(STEP), "needs ./polyMesher and run/kutu_silindir.step")
class TestBackendAcceptsTheLines(unittest.TestCase):
    """Every combination of lines the GUI can write is accepted by the real backend; explicit defaults = no lines."""

    def run_cfg(self, lines, surface_only=False):
        d = tempfile.mkdtemp(prefix="pm_ayar_")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        shutil.copy(STEP, os.path.join(d, "g.step"))
        body = ["geometry g.step", "scale 0.001", "minSize 0.5", "maxSize 2"] + lines
        body += ["surfaceOnly s.vtk"] if surface_only else ["output openfoam case"]
        with open(os.path.join(d, "m.cfg"), "w") as f:
            f.write("\n".join(body) + "\n")
        p = subprocess.run([BACKEND, "m.cfg"], cwd=d, capture_output=True, text=True, timeout=300)
        return p, d

    def test_surface_options(self):
        s = S(faceSizing="local", surfaceGrowthMode="value", surfaceGrowth=1.15, gapCells=3, gapPatches=["walls"],
              gapAngle=30.0, narrowFaceCells=1, surfaceImprove=True)
        lines = ["faceSizing local"] + rs.surface_cfg_lines(s, ["walls"])
        self.assertEqual(lines, ["faceSizing local", "surfaceGrowth 1.15", "gapCells 3 patches walls", "gapAngle 30",
                                 "narrowFaceCells 1", "surfaceImprove on"])
        p, d = self.run_cfg(lines, surface_only=True)
        self.assertEqual(p.returncode, 0, p.stdout[-800:] + p.stderr[-400:])
        log = bl_log.BLLog().feed(p.stdout).finish()
        self.assertGreaterEqual(len(log.surf), 5)
        s2 = S(surfaceCurvature=True, surfaceGrowthMode="off")
        p, _ = self.run_cfg(rs.surface_cfg_lines(s2), surface_only=True)
        self.assertEqual(p.returncode, 0, p.stdout[-800:])

    def test_volume_options_with_layers(self):
        layers = ["layers n 3 growth 1.2 transition 0.272 patches walls"]
        v = V(maxVolumeRatio=6.0, capStart=True, capThicknessRatio=2.5, capGapCells=3.0, sizeGrowth="graph",
              volumeSizeScale=0.9, featureEdges="wall", planarStrict=True, facePlanarTol=0.03, edgeMerge=False,
              smallFace=False)
        lines = layers + rs.volume_cfg_lines(v, S(), LAY, WALLS)
        p, d = self.run_cfg(lines)
        self.assertEqual(p.returncode, 0, p.stdout[-1200:] + p.stderr[-400:])
        log = bl_log.BLLog().feed(p.stdout).finish()
        self.assertEqual(log.volratio.tau, 6.0)
        self.assertEqual(log.planar[-1]["tolerans"], 0.03)
        self.assertTrue(log.volratio.improve)
        self.assertTrue(any(d.get("tip") == "ozellik_kenari" for d in log.surf))
        self.assertEqual(log.stages["PLANAR"].state, bl_log.DONE)

    def test_envelope_cap_sources_field_mode_and_planar_off(self):
        layers = ["layers n 3 growth 1.2 transition 0.272 patches walls"]
        p, _ = self.run_cfg(layers + rs.volume_cfg_lines(V(sizeSources="cap", planarFaces=False), S(), LAY, WALLS))
        self.assertEqual(p.returncode, 0, p.stdout[-800:])
        log = bl_log.BLLog().feed(p.stdout).finish()
        self.assertEqual(log.stages["PLANAR"].state, bl_log.SKIPPED)
        self.assertEqual(log.stages["PLANAR"].reason, "kapali")
        p, _ = self.run_cfg(layers + rs.volume_cfg_lines(V(sizeGrowth="source", sizeFieldMode="field", planarSplit=False,
                                                           smoothTarget=False, smoothPerturb=False), S(), LAY, WALLS))
        self.assertEqual(p.returncode, 0, p.stdout[-800:])

    def test_backend_rejects_what_the_gui_blocks(self):
        for bad in ("growthRate 0.9", "maxVolumeRatio 1", "volumeSizeScale 1.5", "gapAngle 90", "surfaceGrowth 0.9",
                    "capStart maybe", "sizeSources foo", "facePlanarTol 0", "narrowFaceSpread -1",
                    "narrowFaceSpread 2.5", "narrowFaceSpread 3 foo 1", "narrowFaceSpread 3 aspect 0.5"):
            p, _ = self.run_cfg([bad], surface_only=True)
            self.assertNotEqual(p.returncode, 0, bad)
            self.assertIn("error:", p.stdout + p.stderr, bad)

    def test_feature_edges_union_and_face_tet_gate(self):
        # v29: featureEdges union = cap decision + the sharp edges of the wall surface.  On the box-cylinder the cap
        # keeps every sharp edge (no edge is sharp on the wall only), so the mesh is the one of featureEdges cap.
        layers = ["layers n 3 growth 1.2 transition 0.272 patches walls"]
        a, da = self.run_cfg(layers)
        b, db = self.run_cfg(layers + ["featureEdges union"])
        self.assertEqual((a.returncode, b.returncode), (0, 0), b.stdout[-600:])
        self.assertIn("[SURF] ozellik_kenari kaynak=kapak+duvar (featureEdges union)", b.stdout)
        self.assertRegex(b.stdout, r"yalniz_duvarda=0\b")
        log = bl_log.BLLog().feed(b.stdout).finish()
        self.assertTrue(any(d.get("tip") == "ozellik_kenari" and d.get("kaynak") == "kapak+duvar" for d in log.surf))
        pa, pb = (os.path.join(x, "case", "constant", "polyMesh") for x in (da, db))
        for n in sorted(os.listdir(pa)):
            self.assertTrue(filecmp.cmp(os.path.join(pa, n), os.path.join(pb, n), shallow=False), n)
        # faceTetGate strict / repair run; the volume-transition improvement runs (maxVolumeRatio)
        for gate in ("strict", "repair"):
            p, _ = self.run_cfg(layers + ["maxVolumeRatio 6", "faceTetGate " + gate])
            self.assertEqual(p.returncode, 0, p.stdout[-800:])
            self.assertIn("[VOLRATIO] iyilestirme tau=6", p.stdout)
        for bad in ("faceTetGate maybe", "featureEdges both"):
            p, _ = self.run_cfg(layers + [bad])
            self.assertNotEqual(p.returncode, 0, bad)

    def test_surface_cleanup_modes(self):
        # v33.1 surfaceCleanup first (default) | onFail (v33) | off: the box-cylinder has no CAD micro feature, so the three
        # modes give the same mesh, with and without layers, and no [AUTO-SURF] line
        for layers in (["layers n 3 growth 1.2 transition 0.272 patches walls"], []):
            a, da = self.run_cfg(layers)
            self.assertEqual(a.returncode, 0, a.stdout[-600:])
            self.assertNotIn("[AUTO-SURF]", a.stdout)
            pa = os.path.join(da, "case", "constant", "polyMesh")
            for mode in ("first", "onFail", "off"):
                b, db = self.run_cfg(layers + ["surfaceCleanup " + mode])
                self.assertEqual(b.returncode, 0, b.stdout[-600:])
                self.assertNotIn("[AUTO-SURF]", b.stdout)
                pb = os.path.join(db, "case", "constant", "polyMesh")
                for n in sorted(os.listdir(pa)):
                    self.assertTrue(filecmp.cmp(os.path.join(pa, n), os.path.join(pb, n), shallow=False), (mode, n))
        for bad in ("surfaceCleanup always", "surfaceCleanup"):
            p, _ = self.run_cfg([bad], surface_only=True)
            self.assertNotEqual(p.returncode, 0, bad)
            self.assertIn("surfaceCleanup", p.stdout + p.stderr, bad)

    def test_explicit_defaults_give_the_same_mesh_as_no_lines(self):
        layers = ["layers n 3 growth 1.2 transition 0.272 patches walls"]
        explicit = ["maxVolumeRatio off", "sizeGrowth envelope", "sizeFieldMode geometric", "sizeSources wall",
                    "capStart off", "capThicknessRatio 3", "capGapCells 2", "volumeSizeScale 1", "featureEdges cap", "cadFeatures on",
                    "planarFaces on", "facePlanarTol 0.05", "planarSplit on", "planarStrict off", "edgeMerge on",
                    "smallFace on", "smoothTarget on", "smoothPerturb on", "surfaceCurvature off", "gapCells 0",
                    "narrowFaceCells 0", "narrowFaceSpread 0", "surfaceImprove off", "boiBelowMinSize off", "surfaceGrowth 1.2",
                    "meshFormat binary",
                    "faceTetGate tolerant", "surfaceCleanup first"]
        a, da = self.run_cfg(layers)
        b, db = self.run_cfg(layers + explicit)
        self.assertEqual((a.returncode, b.returncode), (0, 0), b.stdout[-600:])
        pa, pb = (os.path.join(x, "case", "constant", "polyMesh") for x in (da, db))
        names = sorted(os.listdir(pa))
        self.assertEqual(names, sorted(os.listdir(pb)))
        self.assertIn("points", names)
        for n in names:
            self.assertTrue(filecmp.cmp(os.path.join(pa, n), os.path.join(pb, n), shallow=False), n)


if __name__ == "__main__":
    unittest.main()
