"""Parsers of the volume-transition, planarity and surface-size log lines (pmgui.run_log, Qt-free) on REAL backend logs.

tests/data/run_log (tag lines of real runs of ./polyMesher, 2026-11-20):
  kutu_varsayilan.log      run/kutu.cfg, everything default (PLANAR on, no limit: tau=kapali)
  kutu_ayarli.log          kutu_silindir.step with faceSizing local, surfaceCurvature, surfaceGrowth, gapCells 2,
                           narrowFaceCells 1, featureEdges wall, surfaceImprove on, sizeSources cap, capStart on,
                           sizeGrowth graph, maxVolumeRatio 5, planarStrict on, facePlanarTol 0.02
  kutu_planar_kapali.log   planarFaces off (+ the four dual switches off): [STAGE] PLANAR skip kapali
  swirler_varsayilan.log   run/new3ar.cfg (three wall patches, aspect ratio)
  kutu_yuzey_yerel.log     surface-only run: faceSizing local + gapCells 2
  swirler_yuzey_yerel.log  surface-only swirler: faceSizing local, gapCells 5, narrowFaceCells 1, surfaceImprove on
tests/data/bl_log/*.log are logs of the older backend: none of the new lines (must not break anything)."""
import glob
import os
import sys
import unittest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, REPO)
from pmgui import bl_log, run_log  # noqa: E402

DATA = os.path.join(REPO, "tests", "data", "run_log")
OLD = os.path.join(REPO, "tests", "data", "bl_log")


def load(name, folder=DATA, chunk=None):
    text = open(os.path.join(folder, name), encoding="utf-8").read()
    log = bl_log.BLLog()
    if chunk:
        for i in range(0, len(text), chunk):
            log.feed(text[i:i + chunk])
    else:
        log.feed(text)
    return log.finish()


class TestVolRatio(unittest.TestCase):
    def test_default_run_is_report_only(self):
        vr = load("kutu_varsayilan.log").volratio
        self.assertTrue(vr.present)
        self.assertIsNone(vr.tau)
        self.assertEqual(vr.ozet["tau"], "kapali")
        self.assertEqual(set(vr.r), {"tum", "core-core", "BL-core", "BL-BL"})
        self.assertEqual(set(vr.sc), {"tum", "core", "BL", "core_yalniz_core_komsu"})
        r = vr.r["core-core"]
        self.assertEqual((r["n"], r["p50"], r["p90"], r["p99"], r["max"]), (69989, 1.30419, 3.3698, 6.11786, 18.7413))
        sc = vr.sc["BL"]
        self.assertEqual((sc["n"], sc["p50"], sc["max"]), (17049, 1.9089, 5.98022))
        self.assertEqual(vr.ozet["tau_ustu_yuz"], 0)

    def test_view_two_separate_tables_without_limit_column(self):
        v = run_log.volratio_view(load("kutu_varsayilan.log").volratio)
        self.assertIsNone(v["tau"])
        self.assertEqual(v["r_header"], ["Kapsam", "Sayı", "Medyan", "P90", "P99", "Maks"])
        self.assertEqual([r[0] for r in v["r_rows"]], ["tümü", "core–core", "BL–core", "BL–BL"])
        self.assertEqual([r[0] for r in v["sc_rows"]], ["tümü", "core", "BL"])  # R per face and SC per cell are apart
        self.assertEqual(v["r_rows"][1][1], ["69989", "1.304", "3.37", "6.118", "18.74"])
        self.assertEqual(v["sc_rows"][0][1][0], "28242")
        self.assertTrue(all(tc is None for _l, _c, tc in v["r_rows"] + v["sc_rows"]))  # nothing is flagged
        self.assertEqual(v["improve"], [])

    def test_interface_numbers(self):
        v = run_log.volratio_view(load("kutu_varsayilan.log").volratio)
        labels = [x[0] for x in v["iface"]]
        self.assertEqual(labels, ["d_n / t_N", "d_t / h_kap"])
        self.assertIn("medyan 1.616", v["iface"][0][1])
        self.assertIn("maks 2.496", v["iface"][0][1])
        self.assertIn("medyan 0.0498", v["iface"][1][1])
        f = load("kutu_varsayilan.log").volratio.iface
        self.assertEqual(f["yuz"], 5695)
        self.assertEqual(f["d_n"], {"p50": 0.420515})
        self.assertEqual(f["d_n/t_N"]["p99"], 2.2129)
        self.assertEqual(f["d_t/h_kap"]["max"], 0.3729)

    def test_limit_counts_and_improvement(self):
        log = load("kutu_ayarli.log")
        vr = log.volratio
        self.assertEqual(vr.tau, 5.0)
        v = run_log.volratio_view(vr)
        self.assertEqual(v["r_header"][-1], "τ üstü")
        self.assertEqual([tc for _l, _c, tc in v["r_rows"]], [1038, 1035, 1, 2])
        self.assertEqual([tc for _l, _c, tc in v["sc_rows"]], [915, 910, 5])
        self.assertTrue(any("1660 → 491" in t for t in v["improve"]))
        self.assertTrue(any("25.02 → 17.09" in t for t in v["improve"]))
        self.assertTrue(any("kalan aday hücre 406" in t for t in v["improve"]))
        im = vr.improve
        self.assertEqual(im["core_tau_ustu_yuz"], (1660, 491))
        self.assertEqual(im["tum_tau_ustu_yuz"], (1663, 494))
        self.assertEqual(im["tau"], 5)
        self.assertEqual(im["orthogonal quality min"], (0.2501, 0.2099))

    def test_swirler(self):
        vr = load("swirler_varsayilan.log").volratio
        self.assertTrue(vr.present and vr.tau is None)
        self.assertEqual(set(vr.r), {"tum", "core-core", "BL-core", "BL-BL"})
        self.assertGreater(vr.iface["yuz"], 0)

    def test_chunked_feeding_gives_the_same(self):
        a, b = load("kutu_ayarli.log"), load("kutu_ayarli.log", chunk=97)
        self.assertEqual(a.volratio.r, b.volratio.r)
        self.assertEqual(a.volratio.iface, b.volratio.iface)
        self.assertEqual(a.surf, b.surf)

    def test_ring_and_unknown_lines_do_not_break(self):
        vr = run_log.VolRatio()
        self.assertTrue(run_log.parse_volratio_line("[IFACE] halka=1 cekirdek_hucre=5 V_p50=1", vr))
        self.assertEqual(vr.iface, {})
        self.assertTrue(run_log.parse_volratio_line("[VOLRATIO] olcu=R_yuz kapsam=neu n=3 p50=1", vr))
        self.assertTrue(run_log.parse_volratio_line("[VOLRATIO] zukunft x=1", vr))
        self.assertFalse(run_log.parse_volratio_line("[BL] final patch=x", vr))
        self.assertEqual(run_log.volratio_view(vr)["r_rows"], [])  # a scope this GUI does not know is not shown


class TestPlanar(unittest.TestCase):
    def test_default_kutu(self):
        log = load("kutu_varsayilan.log")
        v = run_log.planar_view(log.planar[-1])
        self.assertEqual((v["tolerans"], v["once"], v["tasima_sonrasi"], v["sonra"]), (0.05, 21535, 975, 43))
        self.assertEqual((v["bolunen"], v["eklenen"], v["tasinan_nokta"]), (939, 1057, 29862))
        self.assertEqual((v["en_kotu_once"], v["en_kotu"]), (0.444817, 0.340137))
        self.assertTrue(v["warn"])
        self.assertEqual([(n, k) for n, k, _t in v["nedenler"]], [("Kalite sınırı", 42), ("Alan / köşegen", 1)])
        self.assertEqual(v["kalite_asan"], 0)

    def test_strict_run_reports_faces_beyond_the_quality_limit(self):
        v = run_log.planar_view(load("kutu_ayarli.log").planar[-1])
        self.assertEqual((v["tolerans"], v["once"], v["sonra"], v["kalite_asan"]), (0.02, 47289, 63, 77))

    def test_no_warning_without_faces_left(self):
        v = run_log.planar_view({"tolerans": 0.05, "ustu_once": 10, "ustu_sonra": 0, "bolunen_yuz": 2})
        self.assertFalse(v["warn"])
        self.assertEqual(v["nedenler"], [])
        self.assertEqual(run_log.planar_view(None), {})
        self.assertEqual(run_log.planar_view({"yuz": 5})["sonra"], None)  # an older / odd line: no exception

    def test_stage_position_and_switched_off(self):
        log = load("kutu_varsayilan.log")
        names = [s.name for s in log.ordered_stages()]
        self.assertEqual(names.index("PLANAR"), names.index("POLYQUALITY") + 1)
        self.assertEqual(names.index("AUTOREPAIR"), names.index("PLANAR") + 1)
        self.assertEqual(names.index("CHECK"), names.index("AUTOREPAIR") + 1)
        self.assertEqual(log.stages["PLANAR"].state, bl_log.DONE)
        self.assertEqual(bl_log.STAGE_TR["PLANAR"], "Yüz düzleştirme")
        off = load("kutu_planar_kapali.log")
        self.assertEqual(off.stages["PLANAR"].state_text(), "atlandı (kapalı)")
        self.assertEqual(off.planar, [])

    def test_summary_warning_text_for_faces_left(self):
        w = bl_log.summary_warnings(load("kutu_varsayilan.log"))
        self.assertTrue(any("43 yüz toleransın" in x for x in w), w)


class TestSurf(unittest.TestCase):
    def test_kutu_lines(self):
        log = load("kutu_ayarli.log")
        kinds = [d["tip"] for d in log.surf]
        self.assertEqual(kinds, ["egrilik", "yakinlik", "yakinlik_h_min", "dar_yuz", "yuz_ici_buyume", "alan", "iyilestirme",
                                 "iyilestirme_kalite", "ozellik_kenari"])
        eg = log.surf[0]
        self.assertEqual((eg["dugum"], eg["dugum_toplam"], eg["aci"]), (648, 5253, 18))
        im = log.surf[6]
        self.assertEqual((im["tur"], im["aday"], im["tasinan"], im["izdusum"]), (3, 8765, 303, 30))
        q = log.surf[7]
        self.assertEqual((q["q_min"], q["q_p5"]), ((0.7942, 0.8362), (0.941, 0.9475)))
        self.assertEqual(q["en_buyuk_tasinma"], 0.1842)
        ok = log.surf[8]
        self.assertEqual((ok["kaynak"], ok["kenar"], ok["ozellik"]), ("duvar", 15543, 372))

    def test_swirler_surface_only_log(self):
        log = load("swirler_yuzey_yerel.log")
        by = {d["tip"]: d for d in log.surf}
        self.assertEqual(by["yakinlik"]["N"], 5)
        self.assertEqual(by["yakinlik"]["karsi_duvar"], 5973)
        self.assertEqual(by["dar_yuz"]["h_min_engeli_dugum"], 235)
        self.assertEqual(by["yuz_ici_buyume"]["azaltilan_dugum"], 5144)
        text = dict((t.split(":")[0], w) for t, w in run_log.surf_lines_tr(log.surf))
        # nodes that cannot reach the requested size because of minSize are flagged
        self.assertTrue(text["Dar yüz (narrowFaceCells 1)"])
        lines = [t for t, _w in run_log.surf_lines_tr(log.surf)]
        self.assertTrue(any("karşı duvar bulunan 5973" in t for t in lines), lines)
        self.assertTrue(any("en dar aralık D_min 3.273" in t for t in lines), lines)
        self.assertTrue(any("0.4988 → 0.4988" in t and "0.8794 → 0.9041" in t for t in lines), lines)

    def test_feature_edge_text_is_a_volume_run_line(self):
        self.assertEqual(run_log.feature_edge_text(load("kutu_yuzey_yerel.log").surf), "")
        t = run_log.feature_edge_text(load("kutu_ayarli.log").surf)
        self.assertIn("duvar yüzeyi", t)
        self.assertIn("15543 kenardan 372 özellik", t)
        # the readable surface list leaves it out
        self.assertFalse(any("Özellik kenarı" in x for x, _w in run_log.surf_lines_tr(load("kutu_ayarli.log").surf)))

    def test_feature_edge_line_with_cad_face_rule(self):
        # v33.2 'cadFeatures on': the two fields are appended only when the CAD face rule promoted / left out an edge
        line = ("[SURF] ozellik_kenari kaynak=kapak+duvar (featureEdges union) kenar=9258 ozellik=443 (yama_siniri=201 aci=110) "
                "CAD_egrisi_uzerinde=443 (ozellik=443 puruzsuz_dikis=0) yuz_ici_aci_ozelligi=0 | kalkmis_kenar=6633 kapak_acisi_farkli: "
                "yalniz_kapakta=0 yalniz_duvarda=126 cad_siniri=132 igne_korumasi=0")
        d = run_log.parse_surf_line(line)
        self.assertEqual((d["tip"], d["kenar"], d["ozellik"], d["yalniz_duvarda"]), ("ozellik_kenari", 9258, 443, 126))
        self.assertEqual((d["cad_siniri"], d["igne_korumasi"]), (132, 0))
        t = run_log.feature_edge_text([d])
        self.assertIn("9258 kenardan 443 özellik", t)
        self.assertIn("CAD yüz sınırı: 132 kenar", t)
        # without the fields (cadFeatures off / no CAD face border edge): the v33.1 text
        self.assertNotIn("CAD yüz", run_log.feature_edge_text(load("kutu_ayarli.log").surf))

    def test_default_run_has_no_surf_lines(self):
        self.assertEqual(load("kutu_varsayilan.log").surf, [])
        self.assertEqual(run_log.surf_lines_tr([]), [])

    def test_unknown_and_short_lines(self):
        self.assertIsNone(run_log.parse_surf_line("[VOLRATIO] x"))
        d = run_log.parse_surf_line("[SURF] zukunft a=1 b=text")
        self.assertEqual((d["tip"], d["a"], d["b"]), ("zukunft", 1, "text"))
        self.assertEqual(run_log.surf_lines_tr([d]), [])
        d = run_log.parse_surf_line("[SURF] yakinlik")  # fields missing: shown with dashes, no exception
        self.assertTrue(run_log.surf_lines_tr([d])[0][0].startswith("Yakınlık"))
        self.assertEqual(run_log.parse_surf_line("[SURF]")["tip"], "")


class TestOlderBackend(unittest.TestCase):
    """Logs without any of the new lines: nothing breaks, every summary is empty."""

    def test_all_old_logs(self):
        files = sorted(glob.glob(os.path.join(OLD, "*.log")))
        self.assertGreaterEqual(len(files), 8)
        for f in files:
            log = load(os.path.basename(f), folder=OLD)
            self.assertEqual(log.surf, [], f)
            self.assertFalse(log.volratio.present, f)
            v = run_log.volratio_view(log.volratio)
            self.assertEqual((v["r_rows"], v["sc_rows"], v["iface"], v["improve"], v["present"]), ([], [], [], [], False), f)
            self.assertEqual(run_log.feature_edge_text(log.surf), "")

    def test_old_log_keeps_its_stage_result(self):
        log = load("kutu_tr_eski_arka_uc.log", folder=OLD)
        self.assertFalse(log.has_stages)
        self.assertEqual(log.stages["PLANAR"].state, bl_log.WAITING)
        self.assertTrue(log.bl_final)


class TestReport(unittest.TestCase):
    def test_diagnostic_tags_are_not_part_of_the_quality_report(self):
        lines = ["[7] final mesh   2.4s", "  points 97874", "[OQ] tanim=min_yuz", "[TOPO] son kenar: x", "[FACEGEOM] yuz=1",
                 "[SIZE] yontem=envelope", "[VOLRATIO] ozet x=1", "[IFACE] halka=1", "[SURF] alan dugum=1",
                 "  non-orthogonality max 64.98"]
        self.assertEqual(bl_log.strip_tag_lines(lines[1:]), ["  points 97874", "  non-orthogonality max 64.98"])

    def test_tag_lines_replay_restores_the_summaries(self):
        a = load("kutu_ayarli.log")
        self.assertTrue(any(l.startswith("[VOLRATIO]") for l in a.tag_lines))
        self.assertTrue(any(l.startswith("[IFACE]") for l in a.tag_lines))
        self.assertTrue(any(l.startswith("[SURF]") for l in a.tag_lines))
        b = bl_log.BLLog().feed("\n".join(a.tag_lines) + "\n").finish()
        self.assertEqual(run_log.volratio_view(a.volratio), run_log.volratio_view(b.volratio))
        self.assertEqual(a.surf, b.surf)
        self.assertEqual(a.planar, b.planar)


if __name__ == "__main__":
    unittest.main()
