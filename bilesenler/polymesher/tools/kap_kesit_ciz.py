#!/usr/bin/env python3
"""BL kap -> çekirdek geçişi için ÖNCE / SONRA kesit resmi (docs/kap_gecisi/).

tools/poly_kesit.py'nin yazdığı ONEK_kesit.vtk dosyalarını (her hücrenin düzlemle GERÇEK kesişim çokgeni; yeniden
üçgenleme yok) aynı düzlem, aynı pencere, aynı ölçek ve düz (gölgelendirmesiz) dolguyla yan yana çizer.
Renk: hücre etiketi (poly_kesit: -1 BL, 0 son BL katmanı, 1..K çekirdek halkası, K+1 derin çekirdek).
Yargı resme göre değil sayılara göre verilir; resim yalnız yerleşimi gösterir.

Kullanım:
  python3 tools/kap_kesit_ciz.py --kesit once_kesit.vtk sonra_kesit.vtk --ad "önce" "sonra" \
          --eksen y z --pencere ymin ymax zmin zmax --cikti resim.png [--baslik "..."]
"""
from __future__ import annotations

import argparse

import numpy as np


def oku(yol):
    L = open(yol).read().split("\n")
    i = next(k for k, l in enumerate(L) if l.startswith("POINTS"))
    n = int(L[i].split()[1])
    vals = []
    k = i + 1
    while len(vals) < 3 * n:
        vals += L[k].split()
        k += 1
    P = np.array(vals, float).reshape(-1, 3)
    j = next(q for q in range(k, len(L)) if L[q].startswith("POLYGONS"))
    m = int(L[j].split()[1])
    polys = []
    for q in range(j + 1, j + 1 + m):
        t = [int(x) for x in L[q].split()]
        polys.append(t[1:1 + t[0]])
    data = {}
    q = j + 1 + m
    while q < len(L):
        t = L[q].split()
        # FIELD dizileri: "<ad> <bileşen> <adet> <tip>" satırını değerler izler
        if len(t) == 4 and t[1].isdigit() and t[2].isdigit() and int(t[2]) == m and not t[0].replace(".", "").replace("-", "").isdigit():
            ad, nb = t[0], int(t[1])
            v = []
            q += 1
            while len(v) < m * nb and q < len(L):
                v += L[q].split()
                q += 1
            data[ad] = np.array(v[:m * nb], float).reshape(m, nb)[:, 0]
        else:
            q += 1
    return P, polys, data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kesit", nargs="+", required=True)
    ap.add_argument("--ad", nargs="+", required=True)
    ap.add_argument("--eksen", nargs=2, default=["x", "y"])
    ap.add_argument("--pencere", nargs=4, type=float, required=True)
    ap.add_argument("--cikti", required=True)
    ap.add_argument("--baslik", default="")
    a = ap.parse_args()
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import PolyCollection
    ix = ["xyz".index(e) for e in a.eksen]
    renk = {-1: "#9ecae1", 0: "#3182bd", 1: "#fdae6b", 2: "#fdd0a2", 3: "#feedde"}
    n = len(a.kesit)
    w = a.pencere
    oran = (w[3] - w[2]) / (w[1] - w[0])
    fig, axs = plt.subplots(1, n, figsize=(8 * n, 8 * oran + 0.9), squeeze=False)
    for k, (yol, ad) in enumerate(zip(a.kesit, a.ad)):
        P, polys, data = oku(yol)
        et = data.get("etiket", np.zeros(len(polys)))
        verts, cols = [], []
        for p, e in zip(polys, et):
            v = P[p][:, ix]
            if v[:, 0].max() < w[0] or v[:, 0].min() > w[1] or v[:, 1].max() < w[2] or v[:, 1].min() > w[3]:
                continue
            verts.append(v)
            cols.append(renk.get(int(e), "#f0f0f0"))
        ax = axs[0][k]
        ax.add_collection(PolyCollection(verts, facecolors=cols, edgecolors="k", linewidths=0.5))
        ax.set_xlim(w[0], w[1])
        ax.set_ylim(w[2], w[3])
        ax.set_aspect("equal")
        ax.set_xlabel(a.eksen[0])
        ax.set_ylabel(a.eksen[1])
        ax.set_title(f"{ad}  ({len(verts)} hücre kesiti pencerede)")
    if a.baslik:
        fig.suptitle(a.baslik + "\nmavi: BL (koyu: son katman), turuncu: çekirdek halkası 1, 2, 3 (açılarak), gri: derin çekirdek", fontsize=10)
    fig.tight_layout()
    fig.savefig(a.cikti, dpi=110)
    print(a.cikti)


if __name__ == "__main__":
    main()
