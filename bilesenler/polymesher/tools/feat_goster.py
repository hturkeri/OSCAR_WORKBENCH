#!/usr/bin/env python3
"""Duvar poligonlarini + CAD egrilerini bir merkez etrafinda ciz (feat_ihlal.py ihlallerinin gorsel denetimi).

  feat_goster.py --mesh <vaka> --cad cad.vtk --merkez x,y,z [--r 40] [--bakis nx,ny,nz] --png cikti.png
                 [--json feat_ihlal.json] [--patch walls] [--olcek 1000] [--haric-yuz 1,2,3,4,5,6]
merkez / r CAD biriminde.  Ihlalli poligonlar acik kirmizi, CAD egrileri mavi (etiket: yuz cifti ve aci).
"""
import argparse
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import feat_ihlal as fi  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--mesh', required=True)
    ap.add_argument('--cad', required=True)
    ap.add_argument('--merkez', required=True)
    ap.add_argument('--r', type=float, default=40.0)
    ap.add_argument('--bakis')
    ap.add_argument('--png', required=True)
    ap.add_argument('--olcek', type=float, default=None)
    ap.add_argument('--patch', default='walls')
    ap.add_argument('--json')
    ap.add_argument('--haric-yuz', default='')
    ap.add_argument('--baslik', default='')
    a = ap.parse_args(argv)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection, PolyCollection

    haric = [int(x) for x in a.haric_yuz.split(',') if x]
    cad = fi.cad_yukle(a.cad, haric, 40.0)
    Xm, off, idx, gid = fi.duvar_poligonlari(a.mesh, a.patch)
    olcek = a.olcek or fi.otomatik_olcek(Xm, cad)
    X = Xm * olcek
    pg = fi.Poligonlar(X, off, idx)
    c0 = np.array([float(v) for v in a.merkez.split(',')])
    near = np.where(np.linalg.norm(pg.cen - c0, axis=1) < a.r * 1.3)[0]
    if not len(near):
        print('merkez cevresinde poligon yok', file=sys.stderr)
        return 2
    nh = pg.nh[near]
    if a.bakis:
        vd = np.array([float(v) for v in a.bakis.split(',')])
    else:
        vd = nh[np.argsort(np.linalg.norm(pg.cen[near] - c0, axis=1))[:20]].mean(0)
    vd /= np.linalg.norm(vd)
    u = np.cross(vd, [0, 0, 1.0])
    u = u if np.linalg.norm(u) > 0.2 else np.cross(vd, [1.0, 0, 0])
    u /= np.linalg.norm(u)
    v = np.cross(vd, u)
    keep = (nh @ vd) > 0.05
    near = near[keep]
    nh = nh[keep]
    o = np.argsort((pg.cen[near] - c0) @ vd)
    near, nh = near[o], nh[o]
    bad = set()
    if a.json:
        bad = {o_['face'] for o_ in json.load(open(a.json))['ihlal']}
    B = np.stack([u, v], 1)
    polys = [(X[idx[off[i]:off[i + 1]]] - c0) @ B for i in near]
    sh = 0.35 + 0.6 * np.abs(nh @ vd)
    cols = [((1, .55, .55) if int(gid[i]) in bad else (s_, s_, s_)) for i, s_ in zip(near, sh)]
    fig, ax = plt.subplots(figsize=(11, 11))
    ax.add_collection(PolyCollection(polys, facecolors=cols, edgecolors='k', linewidths=0.4))
    mid = 0.5 * (cad.seg_a + cad.seg_b)
    m = np.linalg.norm(mid - c0, axis=1) < a.r * 1.3
    segs = [np.stack([(cad.seg_a[k] - c0) @ B, (cad.seg_b[k] - c0) @ B]) for k in np.where(m)[0]]
    ax.add_collection(LineCollection(segs, colors='b', linewidths=1.2))
    for k in np.where(m)[0][::max(1, int(m.sum()) // 30)]:
        p = (mid[k] - c0) @ B
        ang = cad.seg_aci[k]
        ax.text(p[0], p[1], '%d-%d %.0f' % (cad.seg_cift[k][0], cad.seg_cift[k][1], ang if np.isfinite(ang) else -1),
                fontsize=7, color='b')
    ax.set_xlim(-a.r, a.r)
    ax.set_ylim(-a.r, a.r)
    ax.set_aspect('equal')
    ax.set_title('%s merkez=%s bakis=%s' % (a.baslik, a.merkez, np.round(vd, 2)))
    fig.savefig(a.png, dpi=70, bbox_inches='tight')
    return 0


if __name__ == '__main__':
    sys.exit(main())
