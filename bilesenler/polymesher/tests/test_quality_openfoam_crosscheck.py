"""Cross-check of the OpenFOAM-family metrics against OpenFOAM v1912 checkMesh on real polyMesher meshes.

The comparison needs a case that was checked with
    checkMesh -case <case> -allGeometry -allTopology -writeAllFields > <case>/checkMesh.log
(the per-cell fields nonOrthoAngle, skewness, cellVolume, aspectRatio, cellDeterminant, faceWeight,
cellVolumeRatio are then in <case>/constant or <case>/0).  Usage as a script:

    python tests/test_quality_openfoam_crosscheck.py <case> [<case> ...]

As a unit test it runs on the cases listed in the environment variable PM_CROSSCHECK_CASES (os.pathsep
separated) and is skipped otherwise.
"""
import os
import re
import sys
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pmgui import quality as Q  # noqa: E402
from pmgui.meshio_poly import read_openfoam_polymesh  # noqa: E402

NUM = r"([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)"


def parse_checkmesh(log):
    s = open(log, encoding="latin-1").read()
    g = lambda pat, conv=float: (conv(re.search(pat, s).group(1)) if re.search(pat, s) else None)
    return {
        "max_non_ortho": g(r"non-orthogonality Max: " + NUM),
        "avg_non_ortho": g(r"non-orthogonality Max: [-+0-9.eE]+ average: " + NUM),
        "max_skewness": g(r"Max skewness = " + NUM),
        "min_volume": g(r"Min volume = " + NUM),
        "max_volume": g(r"Max volume = " + NUM),
        "total_volume": g(r"Total volume = " + NUM),
        "min_area": g(r"Minimum face area = " + NUM),
        "max_area": g(r"Maximum face area = " + NUM),
        "max_aspect": g(r"Max aspect ratio = " + NUM),
        "min_det": g(r"Cell determinant \(wellposedness\) : minimum: " + NUM),
        "avg_det": g(r"Cell determinant \(wellposedness\) : minimum: [-+0-9.eE]+ average: " + NUM),
        "n_det_fail": g(r"Cells with small determinant \(< [-+0-9.eE]+\) found, number of cells: (\d+)", int) or 0,
        "min_weight": g(r"Face interpolation weight : minimum: " + NUM),
        "avg_weight": g(r"Face interpolation weight : minimum: [-+0-9.eE]+ average: " + NUM),
        "n_weight_fail": g(r"small interpolation weight \(< 0.05\) found, number of faces: (\d+)", int) or 0,
        "min_volratio": g(r"Face volume ratio : minimum: " + NUM),
        "avg_volratio": g(r"Face volume ratio : minimum: [-+0-9.eE]+ average: " + NUM),
        "n_volratio_fail": g(r"volume ratio .*number of faces: (\d+)", int) or 0,
        "n_concave_cells": g(r"Concave cells \(using face planes\) found, number of cells: (\d+)", int) or 0,
        "n_face_tets": g(r"Error in face tets: (\d+) faces", int) or 0,
        "min_flatness": g(r"Face flatness \(1 = flat, 0 = butterfly\) : min = " + NUM),
        "avg_flatness": g(r"Face flatness \(1 = flat, 0 = butterfly\) : min = [-+0-9.eE]+  average = " + NUM),
        "n_warped": g(r"There are (\d+) faces with ratio between projected and actual area", int) or 0,
        "n_concave_faces": g(r"There are (\d+) faces with concave angles", int) or 0,
        "max_concave_angle": g(r"Max concave angle = " + NUM),
        "max_openness": g(r"Max cell openness = " + NUM),
        "min_edge": g(r"Min/max edge length = " + NUM),
        "max_edge": g(r"Min/max edge length = [-+0-9.eE]+ " + NUM),
        "n_pyramid_fail": g(r"Error in face pyramids: (\d+) faces", int) or 0,
    }


def read_cell_field(case, name):
    for sub in ("constant", "0"):
        p = os.path.join(case, sub, name)
        if os.path.exists(p):
            s = open(p, "rb").read()
            i = s.index(b"internalField")
            j = s.index(b"(", i)
            k = s.index(b")", j)
            return np.array(s[j + 1:k].split(), float)
    return None


def ours(case):
    t0 = time.perf_counter()
    m = read_openfoam_polymesh(case)
    t_read = time.perf_counter() - t0
    t0 = time.perf_counter()
    no = Q.evaluate_faces(m, "of_non_orthogonality")
    sk = Q.evaluate_faces(m, "of_skewness")
    vol = Q.evaluate_cells(m, "cell_volume")
    fa = Q.evaluate_faces(m, "face_area")
    ar = Q.evaluate_cells(m, "of_aspect_ratio")
    de = Q.evaluate_cells(m, "of_cell_determinant")
    w = Q.evaluate_faces(m, "of_face_weight")
    vr = Q.evaluate_faces(m, "of_volume_ratio")
    cc = Q.evaluate_cells(m, "of_concave_cells")
    ft = Q.evaluate_faces(m, "of_face_tets")
    fl = Q.evaluate_faces(m, "of_face_flatness")
    fcv = Q.evaluate_faces(m, "of_face_concavity")
    op = Q.evaluate_cells(m, "of_cell_openness")
    py = Q.evaluate_faces(m, "of_face_pyramids")
    t_eval = time.perf_counter() - t0
    r = {
        "max_non_ortho": no.aggregates["checkmesh_max_deg"], "avg_non_ortho": no.aggregates["checkmesh_average_deg"],
        "mean_angle_polymesher_style": no.aggregates["mean_angle_deg"],
        "max_skewness": sk.summary()["max"], "min_volume": vol.aggregates["checkmesh_min"],
        "max_volume": vol.aggregates["checkmesh_max"], "total_volume": vol.aggregates["total"],
        "min_area": fa.aggregates["checkmesh_min"], "max_area": fa.aggregates["checkmesh_max"],
        "max_aspect": ar.aggregates["checkmesh_max"], "min_det": de.aggregates["checkmesh_min"],
        "avg_det": de.aggregates["checkmesh_average"], "n_det_fail": de.aggregates["n_lt_0p001"],
        "min_weight": w.aggregates["checkmesh_min"], "avg_weight": w.aggregates["checkmesh_average"],
        "n_weight_fail": w.aggregates["n_lt_0p05"], "min_volratio": vr.aggregates["checkmesh_min"],
        "avg_volratio": vr.aggregates["checkmesh_average"], "n_volratio_fail": vr.aggregates["n_lt_0p01"],
        "n_concave_cells": cc.aggregates["n_concave"], "n_face_tets": ft.aggregates["n_failed"],
        "min_flatness": fl.aggregates["checkmesh_min"], "avg_flatness": fl.aggregates["checkmesh_average"],
        "n_warped": fl.aggregates["n_lt_0p8"], "n_concave_faces": fcv.aggregates["n_concave"],
        "max_concave_angle": fcv.aggregates["max_concave_angle_deg"], "max_openness": op.aggregates["checkmesh_max"],
        "min_edge": fa.aggregates["min_edge_length"], "max_edge": fa.aggregates["max_edge_length"],
        "n_pyramid_fail": py.aggregates["n_negative"], "n_face_tets_roundoff": ft.aggregates["n_failed_roundoff_band"],
    }
    fields = {}
    for fld, mid in (("nonOrthoAngle", "of_cell_non_orthogonality"), ("skewness", "of_cell_skewness"),
                     ("cellVolume", "cell_volume"), ("aspectRatio", "of_aspect_ratio"),
                     ("cellDeterminant", "of_cell_determinant")):
        ref = read_cell_field(case, fld)
        if ref is not None:  # relative to the field scale (cells with angle ~0 would blow a pointwise ratio)
            v = Q.evaluate_cells(m, mid).values
            fields[fld] = float(np.max(np.abs(v - ref) / np.maximum(np.abs(ref), 1e-3 * np.abs(ref).max())))
    ref = read_cell_field(case, "cellVolumeRatio")
    if ref is not None:  # cell field = min over the cell's faces of volRatio (boundary faces 1)
        r_ = Q.evaluate_faces(m, "of_volume_ratio")
        fv = np.where(r_.status == 0, r_.values, 1.0)
        c = np.full(m.n_cells, np.inf)
        np.minimum.at(c, m.owner, fv)
        np.minimum.at(c, m.neighbour, fv[:m.n_internal])
        fields["cellVolumeRatio"] = float(np.max(np.abs(c - ref) / np.maximum(np.abs(ref), 1e-300)))
    ref = read_cell_field(case, "faceWeight")
    if ref is not None:
        # writeFields 'faceWeight' is NOT the checkMesh weight min(dN,dP)/(dN+dP): it is the minimum over the
        # cell's faces of the owner-side interpolation weight dN/(dP+dN) (mesh.weights(), boundary 1) -- found
        # by comparison; checked here with the geometry of pmgui
        g = Q.get_geometry(m)
        ni = m.n_internal
        ids, ncc = g.neighbour_centres()  # internal + cyclic faces (transformed neighbour centre)
        sf, fc = g.face_areas[ids], g.face_centres[ids]
        dP = np.abs(np.einsum("ij,ij->i", sf, fc - g.cell_centres[m.owner[ids]]))
        dN = np.abs(np.einsum("ij,ij->i", sf, ncc - fc))
        w = np.ones(m.n_faces)
        w[ids] = dN / (dP + dN)
        c = np.full(m.n_cells, np.inf)
        np.minimum.at(c, m.owner, w)
        np.minimum.at(c, m.neighbour, w[:ni])
        fields["faceWeight(owner-side)"] = float(np.max(np.abs(c - ref) / np.maximum(np.abs(ref), 1e-300)))
    return m, r, fields, {"read_s": t_read, "eval_s": t_eval}


def compare(case, rtol=2e-5):
    ref = parse_checkmesh(os.path.join(case, "checkMesh.log"))
    m, r, fields, t = ours(case)
    rows = []
    for k, v in ref.items():
        if v is None:
            continue
        o = r[k]
        if isinstance(v, int):
            ok = o == v
        elif k in ("max_openness",):
            ok = abs(o) < 1e-12 and abs(v) < 1e-12  # round-off level on both sides
        else:
            ok = abs(o - v) <= rtol * max(abs(v), 1e-300) + 1e-12 * (k.startswith("max_concave"))
        rows.append((k, v, o, ok))
    return m, rows, fields, r, t


class TestOpenFOAMCrossCheck(unittest.TestCase):
    def test_cases(self):
        cases = [c for c in os.environ.get("PM_CROSSCHECK_CASES", "").split(os.pathsep) if c]
        if not cases:
            self.skipTest("PM_CROSSCHECK_CASES not set")
        for c in cases:
            m, rows, fields, r, t = compare(c)
            bad = [(k, v, o) for k, v, o, ok in rows if not ok and k != "n_face_tets"]
            self.assertEqual(bad, [], c)
            ft = [(v, o) for k, v, o, ok in rows if k == "n_face_tets"][0]
            self.assertLessEqual(abs(ft[0] - ft[1]), r["n_face_tets_roundoff"], c)
            for f, d in fields.items():
                self.assertLess(d, 1e-4, f"{c} {f}")  # checkMesh writes 6 significant digits


def main(argv):
    for case in argv:
        m, rows, fields, r, t = compare(case)
        print(f"\n=== {case}: {m.n_cells} hücre, {m.n_faces} yüz  (okuma {t['read_s']:.2f} s, ölçütler {t['eval_s']:.2f} s)")
        print(f"{'büyüklük':22s} {'checkMesh':>14s} {'pmgui':>14s}  eşleşme")
        for k, v, o, ok in rows:
            print(f"{k:22s} {v!s:>14s} {o:>14.6g}  {'OK' if ok else 'FARK'}")
        print(f"{'(polyMesher ort. açı)':22s} {'':>14s} {r['mean_angle_polymesher_style']:>14.6g}  mean(angle)")
        print(f"{'(face tets |q|<=1e-15)':22s} {'':>14s} {r['n_face_tets_roundoff']:>14d}  yuvarlama bandı")
        for f, d in fields.items():
            print(f"  alan {f:16s} maks. bağıl fark {d:.2e}")


if __name__ == "__main__":
    main(sys.argv[1:])
