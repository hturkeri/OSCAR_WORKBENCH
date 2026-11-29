#!/usr/bin/env python3
"""Gerçek duvar çokgenlerini (görüntü üçgenleri değil) aynı kamera, aynı eksen sınırları ve düz gölgelemeyle çizer.

  python3 tools/yuzey_resim.py --cikti x.png --sektor 0,60 --kamera 30,-60 \
      c18=/tmp/yz/vtk/c18/iii_kanal.vtk c40=/tmp/yz/vtk/c40/iii_kanal.vtk

Girdi: tools/yuzey_olcum.py'nin yazdığı iii_<bölge>.vtk (POLYGONS, her çokgen kendi köşe listesiyle).  Çokgen kenarları
çizilir; renk = yüzey normalinin sabit ışık yönüyle noktasal çarpımı (düz gölgeleme, çokgen başına tek renk).
--sektor a0,a1: x ekseni etrafındaki açı aralığı [derece] (atan2(z, y)); yalnız o dilimdeki çokgenler.
--xlim/--ylim/--zlim verilmezse ilk dosyanın seçilen çokgenlerinin sınırları BÜTÜN panellerde ortak kullanılır.
"""
import argparse
import math

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from mpl_toolkits.mplot3d.art3d import Poly3DCollection  # noqa: E402


def oku(path):
    tok = open(path).read().split()
    i = tok.index("POINTS")
    n = int(tok[i + 1])
    P = np.array(tok[i + 3:i + 3 + 3 * n], float).reshape(-1, 3)
    j = tok.index("POLYGONS")
    m, tot = int(tok[j + 1]), int(tok[j + 2])
    a = np.array(tok[j + 3:j + 3 + tot], int)
    polys, k = [], 0
    for _ in range(m):
        s = a[k]
        polys.append(a[k + 1:k + 1 + s])
        k += s + 1
    return P, polys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("girdi", nargs="+", help="etiket=dosya.vtk")
    ap.add_argument("--cikti", required=True)
    ap.add_argument("--sektor", default=None)
    ap.add_argument("--kamera", default="30,-60")
    ap.add_argument("--baslik", default="")
    ap.add_argument("--isik", default="0.3,0.5,0.8")
    a = ap.parse_args()
    elev, azim = [float(x) for x in a.kamera.split(",")]
    L = np.array([float(x) for x in a.isik.split(",")])
    L /= np.linalg.norm(L)
    veri = []
    for g in a.girdi:
        et, yol = g.split("=", 1)
        P, polys = oku(yol)
        sel = []
        for p in polys:
            c = P[p].mean(0)
            if a.sektor:
                a0, a1 = [float(x) for x in a.sektor.split(",")]
                ang = math.degrees(math.atan2(c[2], c[1]))
                if not (a0 <= ang <= a1):
                    continue
            sel.append(p)
        veri.append((et, P, sel))
    allp = np.vstack([P[np.concatenate(sel)] for _, P, sel in veri[:1] if sel])
    lo, hi = allp.min(0), allp.max(0)
    mid, half = (lo + hi) / 2, (hi - lo).max() / 2 * 1.02
    fig = plt.figure(figsize=(6.2 * len(veri), 6.2))
    for k, (et, P, sel) in enumerate(veri):
        ax = fig.add_subplot(1, len(veri), k + 1, projection="3d")
        tris = [P[p] for p in sel]
        cols = []
        for p in sel:
            q = P[p]
            c = q.mean(0)
            n = np.zeros(3)
            for i in range(len(q)):
                n += np.cross(q[i] - c, q[(i + 1) % len(q)] - c)
            n /= max(np.linalg.norm(n), 1e-300)
            sh = 0.35 + 0.6 * abs(float(n @ L))
            cols.append((sh, sh, sh * 1.03 if sh < 0.97 else sh, 1.0))
        pc = Poly3DCollection(tris, facecolors=cols, edgecolors=(0.1, 0.1, 0.1, 1.0), linewidths=0.35)
        ax.add_collection3d(pc)
        ax.set_xlim(mid[0] - half, mid[0] + half)
        ax.set_ylim(mid[1] - half, mid[1] + half)
        ax.set_zlim(mid[2] - half, mid[2] + half)
        ax.view_init(elev=elev, azim=azim)
        ax.set_axis_off()
        ax.set_box_aspect((1, 1, 1), zoom=1.45)
        ax.set_title(f"{et}: {len(sel)} çokgen", fontsize=11)
    if a.baslik:
        fig.suptitle(a.baslik, fontsize=11)
    fig.subplots_adjust(left=0, right=1, bottom=0, top=0.92, wspace=0)
    fig.savefig(a.cikti, dpi=110)


if __name__ == "__main__":
    main()
