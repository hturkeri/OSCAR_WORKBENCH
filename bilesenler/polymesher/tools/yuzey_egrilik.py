#!/usr/bin/env python3
"""Son yüzey üçgenlerinin YEREL eğrilik şartını gerçekten sağlayıp sağlamadığını ölçer (boyut alanını değil, SONUCU).

  python3 tools/yuzey_egrilik.py s.vtk --step run/geometry.step --aci 18 --hmin 0.559 [--json o.json]

Her eğri (Plane olmayan) CAD yüzü F'nin içindeki her üçgen kenarı (iki komşu üçgeni de F'de) için:
  phi      = kenarın iki ucundaki CAD yüz normalleri arasındaki açı [derece]   (yerel normal değişimi; ölçüt: phi <= aci)
  sapma    = kenar orta noktasının CAD yüzüne uzaklığı d                        (geometrik hata)
  s_istek  = R (1 - cos(aci/2)), R = 1 / kappa_max(orta nokta)                  (daire bağıntısı: kappa_max yönünde izinli sehim) [MAT]
  h_min_bagli = iki uçtan birinde 2 sin(aci/2) / kappa_max < hmin               (minSize yüzünden şart sağlanamaz; AYRI sayılır)
Kiriş bağıntıları test olarak kullanılır (dairede phi = kiriş açısı); genel yüzeyde phi doğrudan CAD normallerinden gelir.
Bölgeler: docs/yuzey_temel/bolgeler.json (yuzey_olcum ile aynı seçim: üçgen alan merkezi; kenar, komşu iki üçgenden biri bölgedeyse sayılır)."""
import argparse
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import yuzey_olcum as yo  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def dag(v):
    v = np.asarray(v, float)
    if len(v) == 0:
        return None
    return {"adet": int(len(v)), "medyan": float(np.median(v)), "p90": float(np.percentile(v, 90)), "p95": float(np.percentile(v, 95)),
            "p99": float(np.percentile(v, 99)), "maks": float(v.max())}


def olc(vtk, step, aci, hmin, bolge_dosyasi):
    Y = yo.ucgen_yuzey_oku(vtk)
    cad = yo.Cad(step)
    g = cad.gmsh
    tri = Y.nod.reshape(-1, 3)
    # kenar -> komşu üçgenler
    e = np.sort(np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1)
    t = np.tile(np.arange(len(tri)), 3)
    o = np.lexsort((e[:, 1], e[:, 0]))
    e, t = e[o], t[o]
    same = (e[1:] == e[:-1]).all(1)
    i = np.where(same)[0]
    ea, eb, t1, t2 = e[i, 0], e[i, 1], t[i], t[i + 1]
    ic = Y.cad[t1] == Y.cad[t2]
    ea, eb, t1, t2 = ea[ic], eb[ic], t1[ic], t2[ic]
    fc = Y.cad[t1]
    th = np.radians(aci)
    rows = {k: [] for k in ("phi", "d", "s", "h", "bagli", "t1", "t2", "yuz")}
    for f in np.unique(fc):
        if cad.tip.get(int(f)) == "Plane":
            continue
        m = np.where(fc == f)[0]
        A, B = Y.P[ea[m]], Y.P[eb[m]]
        M = 0.5 * (A + B)
        try:
            uA = g.model.getParametrization(2, int(f), A.ravel().tolist())
            uB = g.model.getParametrization(2, int(f), B.ravel().tolist())
            nA = np.array(g.model.getNormal(int(f), uA)).reshape(-1, 3)
            nB = np.array(g.model.getNormal(int(f), uB)).reshape(-1, 3)
            cp, uM = g.model.getClosestPoint(2, int(f), M.ravel().tolist())
            kA = np.maximum(*[np.abs(np.array(x)) for x in g.model.getPrincipalCurvatures(int(f), uA)[:2]])
            kB = np.maximum(*[np.abs(np.array(x)) for x in g.model.getPrincipalCurvatures(int(f), uB)[:2]])
            kM = np.maximum(*[np.abs(np.array(x)) for x in g.model.getPrincipalCurvatures(int(f), uM)[:2]])
        except Exception as ex:  # noqa: BLE001
            print("uyari: yuz", f, ex, file=sys.stderr)
            continue
        phi = np.degrees(np.arccos(np.clip((nA * nB).sum(1), -1, 1)))
        d = np.linalg.norm(np.array(cp).reshape(-1, 3) - M, axis=1)
        with np.errstate(divide="ignore"):
            s = np.where(kM > 1e-12, (1 - np.cos(th / 2)) / np.maximum(kM, 1e-300), np.inf)
            hreq = np.where(np.maximum(kA, kB) > 1e-12, 2 * np.sin(th / 2) / np.maximum(np.maximum(kA, kB), 1e-300), np.inf)
        rows["phi"].append(phi), rows["d"].append(d), rows["s"].append(s), rows["h"].append(np.linalg.norm(A - B, axis=1))
        rows["bagli"].append(hreq < hmin), rows["t1"].append(t1[m]), rows["t2"].append(t2[m]), rows["yuz"].append(np.full(len(m), f))
    R = {k: np.concatenate(v) if v else np.zeros(0) for k, v in rows.items()}
    R["bagli"] = R["bagli"].astype(bool)

    def ozet(mask):
        if not mask.any():
            return None
        phi, d, s, b, h = R["phi"][mask], R["d"][mask], R["s"][mask], R["bagli"][mask], R["h"][mask]
        ser = ~b
        fin = np.isfinite(s) & (s > 0)
        out = {"kenar": int(mask.sum()), "h_min_bagli_kenar": int(b.sum()),
               "phi_derece": dag(phi), "phi_ustu_aci_orani": float((phi > aci * 1.001).mean()),
               "serbest": {"kenar": int(ser.sum()), "phi_derece": dag(phi[ser]),
                           "phi_ustu_aci_orani": float((phi[ser] > aci * 1.001).mean()) if ser.any() else None,
                           "phi_ustu_1_25_aci_orani": float((phi[ser] > aci * 1.25).mean()) if ser.any() else None},
               "sapma_bolu_h": dag(d / np.maximum(h, 1e-300)),
               "sapma_bolu_istenen_sehim": dag((d / s)[fin]),
               "sapma_bolu_istenen_sehim_serbest": dag((d / s)[fin & ser])}
        return out

    G = Y.geo()
    sonuc = {"vtk": vtk, "aci": aci, "hmin": hmin, "tanim": __doc__, "tum": ozet(np.ones(len(R["phi"]), bool))}
    for bm in json.load(open(bolge_dosyasi))["bolgeler"]:
        B = yo.Bolge(bm)
        m, _ = B.maske(Y)
        sonuc[B.ad] = ozet(m[R["t1"].astype(int)] | m[R["t2"].astype(int)]) if len(R["phi"]) else None
    return sonuc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("vtk")
    ap.add_argument("--step", required=True)
    ap.add_argument("--aci", type=float, default=18.0)
    ap.add_argument("--hmin", type=float, required=True)
    ap.add_argument("--bolge-dosyasi", default=os.path.join(ROOT, "docs", "yuzey_temel", "bolgeler.json"))
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    r = olc(a.vtk, a.step, a.aci, a.hmin, a.bolge_dosyasi)
    for k in ("tum", "kanal", "donus", "dik_duz", "genis_oda"):
        v = r.get(k)
        if not v:
            print(k, "-")
            continue
        sv = v["serbest"]
        f = lambda x: "-" if x is None else f"{x:.3g}"  # noqa: E731
        print(f"{k}: kenar {v['kenar']} (h_min bagli {v['h_min_bagli_kenar']}) | phi med {f(v['phi_derece']['medyan'])} p95 {f(v['phi_derece']['p95'])} "
              f"maks {f(v['phi_derece']['maks'])} | phi>aci {f(v['phi_ustu_aci_orani'])} | SERBEST: phi p95 {f(sv['phi_derece'] and sv['phi_derece']['p95'])} "
              f"p99 {f(sv['phi_derece'] and sv['phi_derece']['p99'])} maks {f(sv['phi_derece'] and sv['phi_derece']['maks'])} phi>aci {f(sv['phi_ustu_aci_orani'])} "
              f">1.25aci {f(sv['phi_ustu_1_25_aci_orani'])} | sapma/sehim_istek p95 {f(v['sapma_bolu_istenen_sehim'] and v['sapma_bolu_istenen_sehim']['p95'])} "
              f"maks {f(v['sapma_bolu_istenen_sehim'] and v['sapma_bolu_istenen_sehim']['maks'])}")
    if a.json:
        json.dump(r, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
