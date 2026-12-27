"""Tests of the boundary-layer GUI logic without Qt: the backend log parser (pmgui.bl_log) and the layer settings /
cfg writer (pmgui.bl_settings), plus the dependency rules of the new layer keys.

The logs in tests/data/bl_log are real backend output (polyMesher of this repository, 2026-11-19):
  swirler_ar.log            run/swirler_ar.cfg (BL-first, aspect ratio, three wall patches)
  kutu_tr.log               kutu_silindir.step, layers n 3 transition 0.272 (BL-first)
  kutu_leg.log              same with layerMethod legacy (BL stage after POLY, BLJOIN skipped)
  kutu_nobl.log             no layers (BL and BLJOIN skipped)
  kutu_fail.log             layers on an unknown patch: [STAGE] REGIONS fail
  kutu_legar.log            legacy + aspectRatio: refused before any stage (no [STAGE] line at all)
  kutu_tr_eski_arka_uc.log  kutu_tr.log without its [STAGE] lines (stands for an older backend)
  periyodik_a30_yontemsiz.log  run/periodic/a30 (periodic pair + layers, no layerMethod line): backend NOTE, legacy
  kutu_tr_duzlem.log        run/kutu.cfg with the backend that has the PLANAR stage (2026-11-20; the logs above are
                            from the backend before it and have no PLANAR line: the stage stays "bekliyor" there)
An optional test runs the real backend (./polyMesher) with the cfg lines the GUI writes for every mode."""
import ast
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, REPO)
from pmgui import bl_log, bl_settings, rev_deps  # noqa: E402

DATA = os.path.join(REPO, "tests", "data", "bl_log")


def load(name, chunk=None):
    text = open(os.path.join(DATA, name), encoding="utf-8").read()
    log = bl_log.BLLog()
    if chunk:  # incremental feeding in arbitrary pieces, as QProcess delivers it
        for i in range(0, len(text), chunk):
            log.feed(text[i:i + chunk])
    else:
        log.feed(text)
    return log.finish()


def states(log):
    return {s.name: s.state for s in log.ordered_stages()}


class TestStages(unittest.TestCase):
    def test_swirler_all_stages_done_in_pipeline_order(self):
        log = load("swirler_ar.log", chunk=113)
        self.assertTrue(log.has_stages)
        # a log of the backend before the PLANAR stage: every stage it has is done, PLANAR (and the v32.1 AUTOREPAIR
        # stage) never appear
        self.assertEqual(log.stage_order, [n for n in bl_log.STAGE_NAMES if n not in ("PLANAR", "AUTOREPAIR")])
        self.assertTrue(all(s == bl_log.DONE for n, s in states(log).items() if n not in ("PLANAR", "AUTOREPAIR")),
                        states(log))
        self.assertEqual(log.stages["PLANAR"].state, bl_log.WAITING)
        self.assertEqual(log.planar, [])
        bl = log.stages["BL"]
        self.assertAlmostEqual(bl.seconds, 0.591)
        self.assertEqual(bl.info, {"sutun": 20062, "prizma": 120213, "sikistirilan": 323, "sonlandirilan": 0})
        self.assertEqual(log.stages["CHECK"].info, {"gecerli": "evet"})
        self.assertEqual(log.stages["WRITE"].info, {})
        self.assertFalse(log.legacy_order())
        self.assertEqual(log.result, "mesh valid, all quality limits met  (12.3s)")
        self.assertEqual(log.headers, [1, 2, 3, 4, 5, 6, 7])

    def test_chunking_does_not_change_the_result(self):
        a, b = load("swirler_ar.log"), load("swirler_ar.log", chunk=7)
        self.assertEqual([s.as_dict() for s in a.ordered_stages()], [s.as_dict() for s in b.ordered_stages()])
        self.assertEqual(a.bl_final, b.bl_final)
        self.assertEqual(a.tag_lines, b.tag_lines)

    def test_no_layers_skips(self):
        log = load("kutu_nobl.log")
        st = states(log)
        self.assertEqual(st["BL"], bl_log.SKIPPED)
        self.assertEqual(st["BLJOIN"], bl_log.SKIPPED)
        self.assertEqual(log.stages["BL"].reason, "katman-istenmedi")
        self.assertEqual(log.stages["BL"].state_text(), "atlandı (katman istenmedi)")
        self.assertEqual(log.stages["BLJOIN"].state_text(), "atlandı (katman yok)")
        self.assertEqual(log.bl_final, [])
        self.assertEqual(log.bl_record, "")
        self.assertEqual(log.run_record, "kutuNoBL/polyMesher_kayit.json")

    def test_legacy_order_and_warning(self):
        log = load("kutu_leg.log")
        self.assertTrue(log.legacy_order())
        self.assertEqual(log.stages["BLJOIN"].state, bl_log.SKIPPED)
        self.assertEqual(log.stages["BL"].info, {"yontem": "legacy-poly-sonrasi"})
        self.assertEqual(len(log.warnings), 1)
        self.assertIn("layerMethod legacy", log.warnings[0])
        self.assertEqual(log.bl_final, [])  # the legacy method has no final layer measurement
        self.assertEqual(len(log.tetq), 1)
        self.assertEqual(len(log.polyq), 1)

    def test_fail(self):
        log = load("kutu_fail.log")
        st = states(log)
        self.assertEqual(st["SURFACE"], bl_log.DONE)
        self.assertEqual(st["REGIONS"], bl_log.FAILED)
        self.assertTrue(all(st[n] == bl_log.WAITING for n in bl_log.STAGE_NAMES[2:]), st)
        self.assertIn("unknown patch 'yokboyle'", log.stages["REGIONS"].reason)
        self.assertEqual(log.failed_stage().name, "REGIONS")
        self.assertEqual(log.result, "")
        self.assertEqual(log.records(), [])  # the run record is written but no [RECORD] line is printed
        self.assertEqual(len(log.errors), 1)

    def test_refused_before_any_stage(self):
        log = load("kutu_legar.log")
        self.assertFalse(log.has_stages)
        self.assertIn("aspectRatio needs layerMethod first", log.errors[0])

    def test_log_without_stage_lines(self):
        log = load("kutu_tr_eski_arka_uc.log")
        self.assertFalse(log.has_stages)
        self.assertTrue(all(s == bl_log.WAITING for s in states(log).values()))
        self.assertEqual(log.headers, [1, 2, 3, 4, 5, 6, 7])  # the legacy progress headers are still there
        self.assertEqual(len(log.bl_final), 1)  # the result lines are parsed anyway
        self.assertEqual(log.result, "mesh valid, all quality limits met  (1.1s)")

    def test_running_then_cancel_or_crash(self):
        text = open(os.path.join(DATA, "swirler_ar.log"), encoding="utf-8").read()
        cut = text[:text.index("[STAGE] TET begin") + len("[STAGE] TET begin\n")]
        log = bl_log.BLLog().feed(cut)
        self.assertEqual(log.running_stage().name, "TET")
        self.assertEqual(log.stages["TET"].state_text(), "çalışıyor")
        self.assertEqual(log.stages["TETREFINE"].state, bl_log.WAITING)
        self.assertEqual(states(bl_log.BLLog().feed(cut).finish(cancelled=True))["TET"], bl_log.CANCELLED)
        crashed = bl_log.BLLog().feed(cut).finish()
        self.assertEqual(crashed.stages["TET"].state, bl_log.FAILED)
        self.assertEqual(crashed.stages["TET"].reason, "süreç sonlandı")

    def test_partial_line_waits_for_newline(self):
        log = bl_log.BLLog().feed("[STAGE] SURFACE beg")
        self.assertFalse(log.has_stages)
        log.feed("in\n[STAGE] SURFACE end 1.5s\n")
        self.assertEqual(log.stages["SURFACE"].state, bl_log.DONE)
        self.assertEqual(log.stages["SURFACE"].state_text(), "bitti 1.5 s")

    def test_planar_stage_in_pipeline_order(self):
        log = load("kutu_tr_duzlem.log", chunk=97)
        # a log of the backend before v32.1: it has no AUTOREPAIR stage
        self.assertEqual(log.stage_order, [n for n in bl_log.STAGE_NAMES if n != "AUTOREPAIR"])
        self.assertTrue(all(s == bl_log.DONE for n, s in states(log).items() if n != "AUTOREPAIR"), states(log))
        self.assertEqual(bl_log.STAGE_TR["PLANAR"], "Yüz düzleştirme")
        names = list(bl_log.STAGE_NAMES)
        self.assertEqual(names.index("PLANAR"), names.index("POLYQUALITY") + 1)
        self.assertEqual(names.index("AUTOREPAIR"), names.index("PLANAR") + 1)
        self.assertEqual(names.index("CHECK"), names.index("AUTOREPAIR") + 1)
        st = log.stages["PLANAR"]
        self.assertEqual(st.info["ustu_once"], 21512)
        self.assertEqual(st.info["ustu_sonra"], 43)
        self.assertIn("PLANAR", bl_log.STAGE_HELP)

    def test_autorepair_stage_shows_running(self):
        # v32.1: the automatic repairs between PLANAR and CHECK are their own stage, so the GUI has a running row
        log = bl_log.BLLog().feed("[STAGE] PLANAR begin\n[STAGE] PLANAR end 0.1s\n[STAGE] AUTOREPAIR begin\n")
        self.assertEqual(log.running_stage().name, "AUTOREPAIR")
        self.assertEqual(bl_log.STAGE_TR["AUTOREPAIR"], "Otomatik onarım")
        self.assertIn("AUTOREPAIR", bl_log.STAGE_HELP)
        log.feed("[STAGE] AUTOREPAIR end 95.2s yerel_onarim=tutuldu\n[STAGE] CHECK begin\n")
        self.assertEqual(log.stages["AUTOREPAIR"].state, bl_log.DONE)
        self.assertEqual(log.stages["AUTOREPAIR"].info["yerel_onarim"], "tutuldu")
        self.assertEqual(log.running_stage().name, "CHECK")

    def test_planar_stage_switched_off(self):
        log = bl_log.BLLog().feed("[STAGE] POLYQUALITY begin\n[STAGE] POLYQUALITY end 0.1s\n[STAGE] PLANAR skip kapali\n").finish()
        self.assertEqual(log.stages["PLANAR"].state, bl_log.SKIPPED)
        self.assertEqual(log.stages["PLANAR"].state_text(), "atlandı (kapalı)")

    def test_unknown_stage_is_kept(self):
        log = bl_log.BLLog().feed("[STAGE] NEWSTEP begin\n[STAGE] NEWSTEP end 0.1s\n").finish()
        self.assertEqual(log.ordered_stages()[-1].name, "NEWSTEP")
        self.assertEqual(log.ordered_stages()[-1].state, bl_log.DONE)


class TestResultLines(unittest.TestCase):
    def test_swirler_bl_final_rows(self):
        log = load("swirler_ar.log")
        self.assertEqual([d["patch"] for d in log.bl_final], ["plenum_wall", "chamber_wall", "swirler_wall"])
        self.assertEqual([d["patch"] for d in log.bl_request], ["plenum_wall", "chamber_wall", "swirler_wall"])
        sw = log.bl_final[2]
        self.assertEqual(sw["yuz"], 17492)
        self.assertEqual(sw["pozitif_olmayan_izdusum"], 98)
        self.assertAlmostEqual(sw["T"], 0.462611322)
        self.assertEqual(bl_log.growth_ratios(sw), [("r21", 1.2), ("r32", 1.2)])
        rows = bl_log.bl_rows(log)
        self.assertEqual(rows[0][0], ["plenum_wall", "2697", "2697", "0", "0", "0.3946", "1.436", "1.200", "0", "0"])
        self.assertEqual(rows[0][1], {})
        self.assertEqual(rows[2][1], {"pozitif_olmayan_izdusum": True})
        self.assertEqual(log.bl_request[2]["sikistirilan"], 323)

    def test_quality_lines_are_kept_apart(self):
        log = load("swirler_ar.log")
        self.assertEqual(len(log.tetq), 1)
        self.assertEqual(len(log.polyq), 1)
        self.assertEqual(log.tetq[0]["metric"], "gamma_6sqrt6_V_over_Lmax_A")
        self.assertEqual(log.polyq[0]["metric"], "orthogonal_quality")
        txt, warn = bl_log.quality_text(log.tetq[0], "tet")
        self.assertTrue(txt.startswith("Tet kalitesi (gamma_6sqrt6_V_over_Lmax_A, büyük daha iyi): min 0.2421"))
        self.assertFalse(warn)
        txt, warn = bl_log.quality_text(log.polyq[0], "poly")
        self.assertTrue(txt.startswith("Poly kalitesi (orthogonal_quality"))
        self.assertNotIn("maks", txt)  # the poly line has no max
        self.assertFalse(warn)

    def test_warnings(self):
        log = load("swirler_ar.log")
        self.assertEqual(bl_log.summary_warnings(log), ["swirler_wall: pozitif olmayan izdüşüm 98"])
        log = bl_log.BLLog().feed(
            "[BL] final patch=w n_istenen=3 yuz=10 tam=9 gecis=1 katmansiz=0 d1=0.1 r21=1.2 r32=1.25 T=0.4 "
            "min_izdusum=0.1 sira_ihlali=2 pozitif_olmayan_izdusum=0\n"
            "[TETQ] metric=m yon=high min=0.01 max=0.9 esik=0.1 esik_alti=4\n"
            "[POLYQ] metric=orthogonal_quality yon=high min=0.05 esik=0.1 esik_alti=7\n").finish()
        cells, warn = bl_log.bl_rows(log)[0]
        self.assertEqual(warn, {"sira_ihlali": True})
        self.assertEqual(cells[7], "1.200–1.250")
        self.assertEqual(bl_log.summary_warnings(log), ["w: sıra ihlali 2", "tet kalitesi: eşik 0.1 altında 4 hücre",
                                                        "poly kalitesi: eşik 0.1 altında 7 hücre"])
        self.assertTrue(bl_log.quality_text(log.tetq[0], "tet")[1])
        self.assertTrue(bl_log.quality_text(log.polyq[0], "poly")[1])

    def test_planar_result_line(self):
        log = load("kutu_tr_duzlem.log")
        self.assertEqual(len(log.planar), 1)
        p = log.planar[0]
        self.assertEqual((p["yuz"], p["tolerans"], p["ustu_once"], p["ustu_sonra"]), (143847, 0.05, 21512, 43))
        self.assertEqual((p["tasinan_nokta"], p["bolunen_yuz"], p["eklenen_yuz"]), (29871, 917, 1001))
        txt, warn = bl_log.planar_text(p)
        self.assertTrue(txt.startswith("Yüz düzlemselliği (W = d/D_h, tolerans 0.05): tolerans üstü yüz 21512 → 43"), txt)
        self.assertTrue(warn)  # faces left above the tolerance are a warning, never hidden
        self.assertTrue(any(w.startswith("yüz düzlemselliği: 43 yüz toleransın") for w in bl_log.summary_warnings(log)))
        self.assertTrue(any(l.startswith("[PLANAR]") for l in log.tag_lines))
        clean = bl_log.BLLog().feed("[PLANAR] yuz=10 tolerans=0.05 ustu_once=3 tasinan_nokta=2 bolunen_yuz=1 eklenen_yuz=1 "
                                    "ustu_sonra=0 en_kotu=0.04 en_kotu_once=0.2\n").finish()
        self.assertFalse(bl_log.planar_text(clean.planar[0])[1])
        self.assertEqual(bl_log.summary_warnings(clean), [])

    def test_records(self):
        log = load("swirler_ar.log")
        self.assertEqual(log.records(), [("bl", "new3ar/bl_kayit.json"), ("run", "new3ar/polyMesher_kayit.json")])
        self.assertEqual(load("kutu_leg.log").records(), [("run", "kutuLeg/polyMesher_kayit.json")])

    def test_periodic_fallback_note(self):
        log = load("periyodik_a30_yontemsiz.log")
        self.assertEqual(len(log.notes), 1)
        self.assertIn("using layerMethod legacy", log.notes[0])
        self.assertTrue(log.legacy_order())
        self.assertEqual(log.stages["BLJOIN"].state_text(), "atlandı (eski yöntem)")
        self.assertEqual(log.bl_final, [])

    def test_notes(self):
        log = bl_log.BLLog().feed("NOTE: periodic patches with boundary layers: layerMethod first does not support "
                                  "this yet, using layerMethod legacy\n").finish()
        self.assertEqual(len(log.notes), 1)
        self.assertIn("using layerMethod legacy", log.notes[0])

    def test_report_without_tag_lines(self):
        text = open(os.path.join(DATA, "swirler_ar.log"), encoding="utf-8").read()
        rep = text[text.index("[7] final mesh"):].splitlines()[1:]
        kept = bl_log.strip_tag_lines(rep)
        self.assertTrue(any("orthogonal quality (polyhedral" in l for l in kept))
        self.assertFalse(any(l.lstrip().startswith(("[STAGE]", "[BL]", "[POLYQ]", "[RECORD]")) for l in kept))

    def test_tag_lines_replay(self):
        a = load("swirler_ar.log")
        b = bl_log.BLLog().feed("\n".join(a.tag_lines) + "\n").finish()
        self.assertEqual(bl_log.bl_rows(a), bl_log.bl_rows(b))
        self.assertEqual([s.as_dict() for s in a.ordered_stages()], [s.as_dict() for s in b.ordered_stages()])
        self.assertEqual(a.records(), b.records())

    def test_parse_kv(self):
        self.assertEqual(bl_log.parse_kv("a=1 b=-0.5 c=1e-3 d=x e=0.552 f="),
                         {"a": 1, "b": -0.5, "c": 0.001, "d": "x", "e": 0.552, "f": ""})


# ------------------------------------------------------------------------------------------- settings / cfg writer
def gui_default_layers():
    tree = ast.parse(open(os.path.join(REPO, "polymesher_gui.py"), encoding="utf-8").read())
    for n in ast.walk(tree):
        if isinstance(n, ast.FunctionDef) and n.name == "default_state":
            ret = [x for x in n.body if isinstance(x, ast.Return)][0]
            return ast.literal_eval(ret.value)["layers"]
    raise AssertionError("default_state not found")


BASE = bl_settings.normalize_layers({})


def L(**kw):
    d = dict(BASE)
    d.update(kw)
    return d


class TestLayerSettings(unittest.TestCase):
    def test_gui_defaults_match_module(self):
        self.assertEqual(gui_default_layers(), bl_settings.LAYER_DEFAULTS)
        d = bl_settings.LAYER_DEFAULTS
        self.assertEqual((d["layerMethod"], d["mode"], d["transition"], d["n"], d["growth"], d["aspectRatio"]),
                         ("first", "firstHeightRel", 0.272, 4, 1.2, 5.0))
        self.assertEqual((d["constant"], d["firstHeightRel"], d["method"]), (True, 0.05, "uniform"))

    def test_transition(self):
        self.assertEqual(bl_settings.layer_cfg_lines(L(mode="transition", constant=False), ["walls"]), [
            "layerMethod first", "layerThickness local", "layerKeepFirstHeight off", "layerOffsetCorrection off",
            "layerTermination full", "layerConstant off", "layers n 4 growth 1.2 transition 0.272 patches walls"])
        self.assertEqual(bl_settings.layer_cfg_lines(L(), ["walls"])[-2:], [
            "layerConstant on lastRatio 0.4 maxGrowth 1.5", "layers n 4 growth 1.2 firstHeightRel 0.05 patches walls"])

    def test_aspect_ratio(self):
        lines = bl_settings.layer_cfg_lines(L(mode="aspectRatio", aspectRatio=5.294117647058823, n=3), ["a", "b"])
        self.assertEqual(lines[-1], "layers n 3 growth 1.2 aspectRatio 5.294117647058823 patches a b")
        self.assertEqual(lines[0], "layerMethod first")

    def test_first_height(self):
        lines = bl_settings.layer_cfg_lines(L(mode="firstHeight", firstHeight=0.05, growth=1.15), ["walls"])
        self.assertEqual(lines[-1], "layers n 4 growth 1.15 firstHeight 0.05 patches walls")

    def test_advanced_options(self):
        lines = bl_settings.layer_cfg_lines(L(keepFirstHeight=True, offsetCorrection=True, termination="stair",
                                              blRecord=False, thickness="face"), ["walls"])
        self.assertEqual(lines[:6], ["layerMethod first", "layerThickness face", "layerKeepFirstHeight grow",
                                     "layerOffsetCorrection on", "layerTermination stair", "layerConstant on lastRatio 0.4 maxGrowth 1.5"])
        self.assertEqual(lines[6], "blRecord off")
        self.assertFalse(any(l.startswith("layerJunctionThinning") for l in lines))  # v31: automatic in the backend
        # an old project saved with the (removed) checkbox ticked: the key is dropped on load and never written
        old = bl_settings.normalize_layers({"junctionThinning": True, "n": 3})
        self.assertNotIn("junctionThinning", old)
        self.assertFalse(any(l.startswith("layerJunctionThinning") for l in bl_settings.layer_cfg_lines(old, ["walls"])))

    def test_constant_first_height_and_layer_count(self):
        # micron-level h1: absolute or as a ratio of the cell size, written with enough digits
        lines = bl_settings.layer_cfg_lines(L(mode="firstHeight", firstHeight=5e-6, n=30, constant=True), ["w"])
        self.assertEqual(lines[-1], "layers n 30 growth 1.2 firstHeight 5e-06 patches w")
        self.assertIn("layerConstant on lastRatio 0.4 maxGrowth 1.5", lines)
        lines = bl_settings.layer_cfg_lines(L(mode="firstHeightRel", firstHeightRel=0.002, constant=True,
                                              constLastRatio=0, constMaxGrowth=0), ["w"])
        self.assertEqual(lines[-1], "layers n 4 growth 1.2 firstHeightRel 0.002 patches w")
        self.assertIn("layerConstant on", lines)
        # lastRatio mode: the mode's own ratio is the last-layer target, not repeated on the layerConstant line
        lines = bl_settings.layer_cfg_lines(L(mode="lastRatio", firstHeight=0.01, constant=True), ["w"])
        self.assertIn("layerConstant on maxGrowth 1.5", lines)
        self.assertIn("layerConstant off", bl_settings.layer_cfg_lines(L(constant=False), ["w"]))
        # N layers at sharp concave edges too: written only when asked for (older backends refuse the words)
        lines = bl_settings.layer_cfg_lines(L(mode="firstHeight", constant=True, constKeepSharp=True), ["w"])
        self.assertIn("layerConstant on lastRatio 0.4 maxGrowth 1.5 sharpEdges keep", lines)
        self.assertIn("Sabit katman", bl_settings.check_layers(L(mode="transition", constant=True), False))
        # the legacy method (chosen or forced by periodic pairs) ignores layerConstant: no block
        self.assertEqual(bl_settings.check_layers(L(mode="firstHeight", constant=True, layerMethod="legacy"), False), "")
        self.assertEqual(bl_settings.check_layers(L(mode="firstHeight", constant=True), True), "")
        self.assertEqual(bl_settings.check_layers(L(mode="firstHeightRel", constant=True), False), "")
        self.assertIn("eski yöntemde yok", bl_settings.check_layers(L(layerMethod="legacy", mode="firstHeightRel"), False))
        old = bl_settings.normalize_layers({"n": 3})  # older project, smooth-transition: stays without constant N
        self.assertEqual((old["mode"], old["constant"], old["firstHeightRel"]), ("transition", False, 0.05))
        old = bl_settings.normalize_layers({"n": 3, "method": "uniform"})  # older project, first height: constant N
        self.assertEqual((old["mode"], old["constant"]), ("firstHeight", True))

    def test_last_ratio_and_keep_first_grow(self):
        lines = bl_settings.layer_cfg_lines(L(mode="lastRatio", firstHeight=0.01, transition=0.272, n=5,
                                              keepFirstHeight=True, keepFirstMode="grow"), ["walls"])
        self.assertIn("layerKeepFirstHeight grow", lines)
        self.assertEqual(lines[-1], "layers n 5 growth 1.2 lastRatio 0.01 0.272 patches walls")
        self.assertIn("layerKeepFirstHeight off", bl_settings.layer_cfg_lines(L(keepFirstMode="grow"), ["w"]))
        # a project saved with the box ticked before 'grow' existed keeps the squeeze rule
        old = bl_settings.normalize_layers({"keepFirstHeight": True})
        self.assertEqual(old["keepFirstMode"], "on")
        self.assertIn("layerKeepFirstHeight on", bl_settings.layer_cfg_lines(old, ["w"]))
        self.assertEqual(bl_settings.normalize_layers({"keepFirstMode": "x"})["keepFirstMode"], "grow")
        self.assertIn("eski yöntemde yok", bl_settings.check_layers(L(layerMethod="legacy", mode="lastRatio"), False))
        self.assertEqual(bl_settings.check_layers(L(mode="lastRatio"), True), "")  # v33.8: BL-first with periodic pairs

    def test_legacy(self):
        lines = bl_settings.layer_cfg_lines(L(layerMethod="legacy", mode="transition", keepFirstHeight=True, blRecord=False), ["walls"])
        self.assertEqual(lines, ["layerMethod legacy", "layerThickness local",
                                 "layers n 4 growth 1.2 transition 0.272 patches walls"])
        self.assertIn("eski yöntemde yok", bl_settings.check_layers(L(layerMethod="legacy", mode="aspectRatio"), False))

    def test_periodic_keeps_bl_first(self):
        # v33.8: periodic pairs are built as exact images by the BL-first generator, no forced legacy method
        T = L(mode="transition", constant=False)
        self.assertEqual(bl_settings.effective_method(T, True), ("first", ""))
        self.assertNotEqual(bl_settings.layer_cfg_lines(T, ["walls"], has_periodics=True)[0], "layerMethod legacy")
        self.assertEqual(bl_settings.check_layers(T, True), "")
        self.assertEqual(bl_settings.check_layers(L(), True), "")
        self.assertEqual(bl_settings.check_layers(L(mode="lastRatio"), True), "")
        self.assertIn("eski yöntemde yok", bl_settings.check_layers(L(layerMethod="legacy", mode="lastRatio"), True))
        self.assertEqual(bl_settings.effective_method(L(enabled=False), True), ("first", ""))

    def test_layers_off_or_no_wall(self):
        self.assertEqual(bl_settings.layer_cfg_lines(L(enabled=False), ["walls"]), [])
        self.assertEqual(bl_settings.layer_cfg_lines(L(), []), [])
        self.assertEqual(bl_settings.check_layers(L(enabled=False, mode="aspectRatio", layerMethod="legacy"), True), "")

    def test_old_settings_dict(self):
        old_uniform = {"enabled": True, "method": "uniform", "n": 3, "growth": 1.3, "transition": 0.3,
                       "firstHeight": 0.02, "thickness": "local", "zones": ["w1"]}
        n = bl_settings.normalize_layers(old_uniform)
        self.assertEqual(n["mode"], "firstHeight")
        self.assertEqual((n["layerMethod"], n["aspectRatio"], n["termination"], n["blRecord"]), ("first", 5.0, "full", True))
        self.assertEqual(n["zones"], ["w1"])
        self.assertEqual(bl_settings.layer_cfg_lines(n, ["w1"])[-1], "layers n 3 growth 1.3 firstHeight 0.02 patches w1")
        old_smooth = dict(old_uniform, method="smooth-transition")
        self.assertEqual(bl_settings.normalize_layers(old_smooth)["mode"], "transition")
        self.assertEqual(bl_settings.normalize_layers(None), bl_settings.LAYER_DEFAULTS)
        bad = bl_settings.normalize_layers({"mode": "x", "layerMethod": "y", "termination": "z"})
        self.assertEqual((bad["mode"], bad["layerMethod"], bad["termination"]), ("transition", "first", "full"))
        # the old 'method' key stays consistent for older GUI versions
        self.assertEqual(bl_settings.normalize_layers({"mode": "aspectRatio"})["method"], "aspect-ratio")

    def test_junction_thinning_pass_restart_drops_the_old_summaries(self):
        log = bl_log.BLLog().feed("[BL] patch=w n_istenen=3\n[TETQ] min=0.1\n"
                                  "[JT] pass 1 -> 2: 3 seed columns (0 squeezed ...), 30 columns get a factor ramped over 2 rings; "
                                  "the mesh is built again\n[BL] patch=w n_istenen=3\n").finish()
        self.assertEqual(len(log.bl_request), 1)
        self.assertEqual(log.tetq, [])

    def test_auto_bl_restart_and_summary(self):
        log = bl_log.BLLog().feed("[BL] patch=w n_istenen=3\n[TETQ] min=0.1\n[BL] final patch=w n_istenen=3 sira_ihlali=2\n"
                                  "[AUTO-BL] pass 1 fails after the local repair (turned-over layer steps 0, invalid faces 0, cells beyond the "
                                  "limits 4): junction thinning on, the mesh is built again\n[BL] patch=w n_istenen=3\n"
                                  "[BL] final patch=w n_istenen=3 sira_ihlali=0\n"
                                  "[AUTO-BL] ozet sira_onarilan_sutun=7 yerel_onarim=1 tutulan=1 yerel_nokta=622 birlesim_inceltme=evet gecis=2\n"
                                  "RESULT: mesh valid, all quality limits met  (1.0s)\n").finish()
        self.assertEqual(len(log.bl_request), 1)
        self.assertEqual(log.tetq, [])
        self.assertEqual([d["sira_ihlali"] for d in log.bl_final], [0])
        self.assertEqual(log.auto_bl["yerel_nokta"], 622)
        w = " ".join(bl_log.summary_warnings(log))
        self.assertIn("otomatik BL onarımı", w)
        self.assertIn("7 sütunda", w)
        self.assertIn("ikinci geçiş", w)
        self.assertTrue(any(l.startswith("[AUTO-BL]") for l in log.tag_lines))
        self.assertEqual(bl_log.strip_tag_lines(["[AUTO-BL] local repair: x", "  points 1"]), ["  points 1"])
        # a mesh that needed nothing: no summary line, no warning
        log = bl_log.BLLog().feed("RESULT: mesh valid, all quality limits met  (1.0s)\n").finish()
        self.assertEqual(log.auto_bl, {})
        self.assertFalse(any("otomatik" in x for x in bl_log.summary_warnings(log)))

    def test_auto_bl_pass1_restored(self):
        # v33: the junction-thinning pass is not better; the backend restores the first pass (not built again): the
        # summaries of the first pass come back, the CHECK lines that follow are added to them
        log = bl_log.BLLog().feed("[BL] patch=w n_istenen=3 sikistirilan=1\n[TETQ] min=0.1\n"
                                  "[AUTO-BL] pass 1 fails after the local repair (turned-over layer steps 0, invalid faces 0, cells beyond the "
                                  "limits 4): junction thinning on, the mesh is built again\n[BL] patch=w n_istenen=3 sikistirilan=2\n[TETQ] min=0.2\n"
                                  "[AUTO-BL] junction-thinning pass: score 5 (pass 1: 4; score = ...): not better, pass 1 is restored "
                                  "(kept in memory, not meshed again)\n"
                                  "[BL] final patch=w n_istenen=3 sira_ihlali=0\n"
                                  "[AUTO-BL] ozet sira_onarilan_sutun=0 yerel_onarim=1 tutulan=0 yerel_nokta=0 birlesim_inceltme=hayir gecis=3\n"
                                  "RESULT: mesh valid, some cells exceed the quality limits  (1.0s)\n").finish()
        self.assertEqual([d["sikistirilan"] for d in log.bl_request], [1])
        self.assertEqual(len(log.tetq), 1)
        self.assertEqual([d["sira_ihlali"] for d in log.bl_final], [0])
        self.assertEqual(log.auto_bl["birlesim_inceltme"], "hayir")
        # the pass that would build the same mesh is not built: nothing is dropped
        log = bl_log.BLLog().feed("[BL] patch=w n_istenen=3\n[TETQ] min=0.1\n"
                                  "[AUTO-BL] pass 1 fails after the local repair (turned-over layer steps 0, invalid faces 0, cells beyond the "
                                  "limits 4), but a junction-thinning pass would build the same mesh (...): not built, pass 1 is kept\n").finish()
        self.assertEqual((len(log.bl_request), len(log.tetq)), (1, 1))

    def test_auto_surf_restart_and_summary(self):
        # v32 [AUTO-SURF]: the failed raw pass is dropped, the summary of the cleaned pass is shown
        log = bl_log.BLLog().feed("[BL] patch=w n_istenen=3\n[TETQ] min=0.1\n"
                                  "[AUTO-SURF] pass 1 fails (open cells yes, turned-over layer steps 0, invalid faces 24, cells beyond the limits 66) "
                                  "and the surface has 24 CAD micro edge(s) / 2 fin(s) at 8 site(s): they are collapsed and the mesh is built again\n"
                                  "[BL] patch=w n_istenen=3\n"
                                  "[AUTO-SURF] ozet mikro_kenar=24 igne_ucgen=40 kanat=2 bolge=8 cokertilen_mikro=20 kose_birlesimi=10 cokertilen_kanat=4 "
                                  "kalan=0 tutulan=temiz gecis=2\n"
                                  "RESULT: mesh valid, all quality limits met  (1.0s)\n").finish()
        self.assertEqual(len(log.bl_request), 1)
        self.assertEqual(log.tetq, [])
        self.assertEqual(log.auto_surf["mikro_kenar"], 24)
        self.assertEqual(log.auto_surf["tutulan"], "temiz")
        w = " ".join(bl_log.summary_warnings(log))
        self.assertIn("CAD mikro kenarları", w)
        self.assertIn("8 bölgede", w)
        self.assertTrue(any(l.startswith("[AUTO-SURF]") for l in log.tag_lines))
        self.assertEqual(bl_log.strip_tag_lines(["[AUTO-SURF] surface cleanup: x", "  points 1"]), ["  points 1"])
        log = bl_log.BLLog().feed("[AUTO-SURF] ozet mikro_kenar=3 igne_ucgen=4 kanat=0 bolge=1 cokertilen_mikro=0 kose_birlesimi=0 "
                                  "cokertilen_kanat=0 kalan=3 tutulan=ham gecis=3 reddedildi: x y\n").finish()
        self.assertEqual(log.auto_surf["tutulan"], "ham")
        self.assertIn("ham yüzey", " ".join(bl_log.summary_warnings(log)))
        # nothing needed: no summary
        log = bl_log.BLLog().feed("RESULT: mesh valid, all quality limits met  (1.0s)\n").finish()
        self.assertEqual(log.auto_surf, {})
        self.assertFalse(any("mikro" in x for x in bl_log.summary_warnings(log)))

    def test_new_keys_mark_only_the_volume_stale(self):
        for k in ("layerMethod", "mode", "aspectRatio", "keepFirstHeight", "offsetCorrection", "termination", "blRecord"):
            self.assertEqual(rev_deps.classify_key("layers." + k), (("volume",), "layers.*"), k)
            self.assertEqual(rev_deps.classify_key("layers." + k), rev_deps.classify_key("layers.transition"))
        for kw in ("layerMethod", "layerKeepFirstHeight", "layerOffsetCorrection", "layerTermination", "blRecord",
                   "layerJunctionThinning"):
            self.assertEqual(rev_deps.CFG_RULES[kw], rev_deps.CFG_RULES["layers"], kw)
        old = "layers n 4 growth 1.2 transition 0.272 patches walls\n"
        new = "layerMethod legacy\n" + old
        self.assertEqual(rev_deps.diff_cfg(old, new, "surface"), [])
        self.assertEqual(len(rev_deps.diff_cfg(old, new, "volume")), 1)


BACKEND = os.path.join(REPO, "polyMesher")
STEP = os.path.join(REPO, "run", "kutu_silindir.step")


@unittest.skipUnless(os.path.isfile(BACKEND) and os.path.isfile(STEP), "needs ./polyMesher and run/kutu_silindir.step")
class TestBackendAcceptsGuiLines(unittest.TestCase):
    """The cfg lines written for every mode are accepted by the real backend and give the expected stages."""

    def run_case(self, layers, zones=("walls",)):
        d = tempfile.mkdtemp(prefix="pm_bllines_")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        shutil.copy(STEP, os.path.join(d, "g.step"))
        lines = ["geometry g.step", "scale 0.001", "minSize 0.5", "maxSize 2"]
        lines += bl_settings.layer_cfg_lines(layers, list(zones))
        lines += ["output openfoam case"]
        with open(os.path.join(d, "m.cfg"), "w") as f:
            f.write("\n".join(lines) + "\n")
        p = subprocess.run([BACKEND, "m.cfg"], cwd=d, capture_output=True, text=True, timeout=300)
        return p.returncode, bl_log.BLLog().feed(p.stdout + p.stderr).finish(), d

    def test_modes(self):
        for kw in ({}, {"mode": "aspectRatio", "constant": False}, {"mode": "firstHeight", "firstHeight": 0.1},
                   {"mode": "transition", "constant": False},
                   {"keepFirstHeight": True, "offsetCorrection": True, "termination": "stair", "blRecord": False}):
            with self.subTest(**kw):
                rc, log, d = self.run_case(L(n=2, **kw))
                self.assertEqual(rc, 0, log.errors)
                self.assertTrue(all(s.state == bl_log.DONE for s in log.ordered_stages()), states(log))
                self.assertEqual([r["patch"] for r in log.bl_final], ["walls"])
                self.assertEqual(log.bl_final[0]["n_istenen"], 2)
                self.assertEqual(bool(log.bl_record), kw.get("blRecord", True))

    def test_legacy(self):
        rc, log, _ = self.run_case(L(n=2, layerMethod="legacy", mode="transition"))
        self.assertEqual(rc, 0, log.errors)
        self.assertTrue(log.legacy_order())
        self.assertEqual(log.stages["BLJOIN"].state, bl_log.SKIPPED)


if __name__ == "__main__":
    unittest.main()
