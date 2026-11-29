"""Compare pmgui's Fluent Orthogonal Quality with a live Fluent observation (validation tool, not a unit test).

    python tests/fluent_oq_reference_check.py <mesh.msh.h5> --spec <SARTNAME.txt>
    python tests/fluent_oq_reference_check.py <mesh.msh.h5> --min A --max B --mean C --counts n1,...,n10

The reference values are NOT stored in the code: they are parsed from the owner's specification text (line
"Orthogonal: min=..., max=..., mean=... Histogram counts=(...)") or given on the command line.  Needs h5py.

Besides the registered (documented) definition it evaluates the documented-variant matrix:
  face centroid:  area centroid (OpenFOAM fan algorithm) | vertex mean
  cell centroid:  volume centroid (pyramid decomposition) | mean of face centroids | mean of distinct vertices
  boundary faces: f-vector term only (documented) | ignored completely
and reports min / max / mean and the 10-bin histogram difference.  Fluent's 'Auto Set Range' histogram spans
[min, max] of the computed values; the bins are compared both on our own [min, max] and on the reference range.
"""
import argparse
import os
import re
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pmgui import quality as Q  # noqa: E402
from pmgui.meshio_poly import read_fluent_h5  # noqa: E402
from pmgui.quality_fluent import OrthogonalQualityEvaluator  # noqa: E402
from pmgui.quality_geometry import QualityGeometry  # noqa: E402


def parse_spec(path):
    s = open(path, encoding="utf-8").read()
    m = re.search(r"Orthogonal:\s*min=([0-9.eE+-]+),\s*max=([0-9.eE+-]+),\s*mean=([0-9.eE+-]+)\.\s*"
                  r"Histogram counts=\(([0-9,\s]+)\)", s)
    if not m:
        raise SystemExit("reference line not found in spec")
    return float(m.group(1)), float(m.group(2)), float(m.group(3)), [int(x) for x in m.group(4).split(",")]


def hist(v, lo, hi, n=10):
    e = np.linspace(lo, hi, n + 1)
    inside = (v >= lo) & (v <= hi)
    k = np.minimum(np.searchsorted(e, v[inside], side="right") - 1, n - 1)
    return np.bincount(k, minlength=n)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mesh")
    ap.add_argument("--spec")
    ap.add_argument("--min", type=float)
    ap.add_argument("--max", type=float)
    ap.add_argument("--mean", type=float)
    ap.add_argument("--counts")
    a = ap.parse_args()
    if a.spec:
        rmin, rmax, rmean, rcounts = parse_spec(a.spec)
    else:
        rmin, rmax, rmean, rcounts = a.min, a.max, a.mean, [int(x) for x in a.counts.split(",")]
    rcounts = np.array(rcounts)
    t = time.perf_counter()
    m = read_fluent_h5(a.mesh)
    print(f"read {time.perf_counter() - t:.2f} s: {m.n_cells} cells, {m.n_faces} faces; {m.notes[0]}")
    t = time.perf_counter()
    r = Q.evaluate_cells(m, "fluent_orthogonal_quality")
    print(f"registered metric (geometry + OQ) {time.perf_counter() - t:.2f} s")
    s = r.summary()
    h_own = r.histogram(10)
    h_ref = r.histogram(10, (rmin, rmax))
    print(f"\n{'':24s} {'Fluent (owner)':>16s} {'pmgui':>16s} {'difference':>12s}")
    print(f"{'min':24s} {rmin:16.7f} {s['min']:16.7f} {s['min'] - rmin:12.2e}")
    print(f"{'max':24s} {rmax:16.8f} {s['max']:16.8f} {s['max'] - rmax:12.2e}")
    print(f"{'mean':24s} {rmean:16.8f} {s['mean']:16.8f} {s['mean'] - rmean:12.2e}")
    print(f"{'cells':24s} {int(rcounts.sum()):16d} {s['valid']:16d}   (invalid {s['invalid']}, N/A {s['na']})")
    print("\nbin  Fluent   pmgui(own range)  diff   pmgui(ref range)  diff")
    for k in range(10):
        print(f"{k:3d} {rcounts[k]:7d} {h_own.counts[k]:12d} {h_own.counts[k] - rcounts[k]:9d} {h_ref.counts[k]:12d} "
              f"{h_ref.counts[k] - rcounts[k]:9d}")
    print(f"sum |diff|: own range {int(np.abs(h_own.counts - rcounts).sum())}, ref range "
          f"{int(np.abs(h_ref.counts - rcounts).sum())} (below ref min: {h_ref.below})")
    print("\nDocumented-variant matrix (L1 = sum |bin difference| on the reference range):")
    g_area = Q.get_geometry(m)
    g_vm = QualityGeometry(m, face_centre="vertex_mean")
    for gname, G in (("face centroid=area", g_area), ("face centroid=vertex mean", g_vm)):
        for cen in ("volume", "face_mean", "vertex_mean"):
            for b in ("face_vector", "none"):
                v = OrthogonalQualityEvaluator(m, G, centroid=cen, boundary=b).orthogonal_quality()
                L1 = int(np.abs(hist(v, rmin, rmax) - rcounts).sum())
                print(f"  {gname:26s} cell={cen:11s} boundary={b:11s} min {v.min():.7f} max {v.max():.8f} "
                      f"mean {v.mean():.8f} L1 {L1}")


if __name__ == "__main__":
    main()
