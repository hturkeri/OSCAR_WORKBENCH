#!/usr/bin/env python3
"""Yerel taban ölçüsü L_b (BL_SARTNAME bölüm 15) -- üçgensel yüzey ağı üzerinde.

Tanım (genel üçgensel fan dalı): referans düğüm x0; x0'a bağlı (incident) yüzlerin bütün düğümleri toplanır,
x0 çıkarılır, düğüm KİMLİĞİNE göre tekrarlar kaldırılır -> benzersiz komşu kümesi J, m = |J|:
    L_b = (1/m) * sum_{j in J} |x_j - x0|,      h_istenen = L_b / A   (ilk katman: A = A_1)
Aynı komşu birden çok yüzde görünse de bir kez sayılır.  m = 0, sonlu olmayan koordinat, sıfır uzunluk veya
A <= 0 açık hata üretir (bölüm 15 son paragraf).  1, 2 veya 4 incident yüzlü düğümler bu genel dal için ayrıca
işaretlenir (--min-ucgen ile seçimden çıkarılabilir); onlar için farklı bir kural UYGULANMAZ.

Girdi:
  * Fluent yüzey ağı ``.msh.h5`` (hücresiz; yüz bölgeleri = 'zone'); 'origin-*' (CAD faset) bölgeleri atlanır.
  * polyMesher ``surfaceOnly`` çıktısı ``surface.vtk`` (POLYDATA üçgenler, CELL_DATA 'patch' ve 'face').
    Bölge = 'patch' indisi; ``--yama-adlari a,b,c`` ile indis -> ad verilebilir veya cfg'den (``--cfg``) okunur.

Seçim (sahibin 247 düğümlük örneği için, bkz. docs/bl_olcum_yontemi.md):
    --bolge plenum_wall --silindir-x 30 --x-min -12 --x-max 3 --sinir-disi --min-ucgen 5
  --silindir-x R: x eksenli silindir r=R üzerindeki düğümler (|r-R| <= --silindir-tol, varsayılan 1e-3*R)
  --sinir-disi : başka bir bölgenin yüzleriyle paylaşılan düğümleri dışla (bölge sınırı)

Kullanım:
    python3 tools/lb_olcum.py <yuzey.msh.h5|surface.vtk> [seçim] [--A 5.294117647058823] [--json f] [--csv f]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

import numpy as np

A1_VARSAYILAN = 5.294117647058823  # BL_SARTNAME 11.2'de kayıtlı referans A_1


class Yuzey:
    """Üçgen yüzey: points (N,3), tris (T,3) int, zone (T,) int, zone_names list."""

    def __init__(self, points, tris, zone, zone_names, kaynak, birim):
        self.points, self.tris, self.zone, self.zone_names = points, tris, zone, zone_names
        self.kaynak, self.birim = kaynak, birim


def oku_fluent_yuzey(path, origin_atla=True):
    import h5py  # tembel: yalnız referans dosyaları için
    with h5py.File(path, "r") as h:
        m = h["meshes/1"]
        nn = int(m.attrs["nodeCount"][0])
        units = m.attrs["units"]
        units = units.decode() if isinstance(units, bytes) else str(units)
        xyz = np.full((nn, 3), np.nan)
        for g in m["nodes/coords"].values():
            xyz[int(g.attrs["minId"][0]) - 1:int(g.attrs["maxId"][0])] = g[:]
        z = m["faces/zoneTopology"]
        names = z["name"][0]
        names = (names.decode() if isinstance(names, bytes) else str(names)).split(";")
        zmin, zmax = z["minId"][:].astype(np.int64), z["maxId"][:].astype(np.int64)
        tris, zone = [], []
        for key in sorted(m["faces/nodes"], key=int):
            g = m["faces/nodes/" + key]
            a, b = int(g.attrs["minId"][0]), int(g.attrs["maxId"][0])
            nnod = g["nnodes"][:]
            if not np.all(nnod == 3):
                raise ValueError(f"{path}: üçgen olmayan yüz var (blok {key})")
            t = g["nodes"][:].astype(np.int64).reshape(-1, 3) - 1
            ids = np.arange(a, b + 1)
            zi = np.full(len(ids), -1, np.int64)
            for k in range(len(names)):
                zi[(ids >= zmin[k]) & (ids <= zmax[k])] = k
            tris.append(t)
            zone.append(zi)
    tris = np.concatenate(tris)
    zone = np.concatenate(zone)
    if origin_atla:
        keep = np.array([not names[k].startswith("origin-") for k in zone])
        tris, zone = tris[keep], zone[keep]
    return Yuzey(xyz, tris, zone, names, os.path.abspath(path), units)


def oku_vtk_yuzey(path, yama_adlari=None):
    with open(path) as f:
        txt = f.read().split("\n")
    i = 0
    pts = tris = None
    data = {}
    while i < len(txt):
        ln = txt[i].strip()
        if ln.startswith("POINTS"):
            n = int(ln.split()[1])
            vals = []
            i += 1
            while len(vals) < 3 * n:
                vals.extend(txt[i].split())
                i += 1
            pts = np.array(vals[:3 * n], float).reshape(n, 3)
            continue
        if ln.startswith("POLYGONS"):
            n = int(ln.split()[1])
            arr = np.array(" ".join(txt[i + 1:i + 1 + n]).split(), np.int64).reshape(n, 4)
            if not np.all(arr[:, 0] == 3):
                raise ValueError("üçgen olmayan çokgen")
            tris = arr[:, 1:]
            i += 1 + n
            continue
        if ln.startswith("SCALARS"):
            name = ln.split()[1]
            i += 2
            data[name] = np.array(" ".join(txt[i:i + len(tris)]).split(), np.int64)
            i += len(tris)
            continue
        i += 1
    zone = data.get("patch", np.zeros(len(tris), np.int64))
    nz = int(zone.max()) + 1 if len(zone) else 0
    names = list(yama_adlari or [])
    names += [f"patch{k}" for k in range(len(names), nz)]
    return Yuzey(pts, tris, zone, names, os.path.abspath(path), "CAD")


def cfg_yama_adlari(cfg_path):
    """polyMesher cfg'deki 'patch' satırlarının sırası = yama indisi (getPatch sırası); defaultPatch en sona."""
    names, default = [], "walls"
    with open(cfg_path) as f:
        for ln in f:
            ln = ln.split("#")[0].split()
            if not ln:
                continue
            if ln[0] == "patch" and len(ln) > 1 and ln[1] not in names:
                names.append(ln[1])
            elif ln[0] == "defaultPatch":
                default = ln[1]
    if default not in names:
        names.append(default)
    return names


def lb_hesapla(yz: Yuzey, dugumler=None):
    """Bütün (veya verilen) düğümler için L_b, m (benzersiz komşu sayısı), incident üçgen sayısı."""
    T = yz.tris
    n = len(yz.points)
    # (düğüm, komşu) çiftleri: her üçgenin her düğümü için öteki iki düğüm
    a = np.concatenate([T[:, 0], T[:, 0], T[:, 1], T[:, 1], T[:, 2], T[:, 2]])
    b = np.concatenate([T[:, 1], T[:, 2], T[:, 0], T[:, 2], T[:, 0], T[:, 1]])
    keep = a != b  # bozuk üçgende x0 kendisi -> çıkar
    a, b = a[keep], b[keep]
    key = np.unique(a * np.int64(n) + b)  # düğüm kimliğine göre tekrarlar kaldırılır
    a, b = key // n, key % n
    d = np.linalg.norm(yz.points[a] - yz.points[b], axis=1)
    m = np.bincount(a, minlength=n)
    s = np.bincount(a, d, minlength=n)
    with np.errstate(invalid="ignore", divide="ignore"):
        L = s / m
    L[m == 0] = np.nan
    ntri = np.bincount(T.ravel(), minlength=n)
    hata = np.zeros(n, np.int8)  # 0 tamam, 1 m=0, 2 sonlu değil, 3 sıfır uzunluk
    hata[m == 0] = 1
    bad = ~np.all(np.isfinite(yz.points), axis=1)
    hata[bad] = 2
    zero = np.zeros(n, bool)
    np.logical_or.at(zero, a, d <= 0)
    hata[zero & (hata == 0)] = 3
    return L, m, ntri, hata


def sec(yz: Yuzey, bolge=None, x_min=None, x_max=None, silindir_x=None, silindir_tol=None, sinir_disi=False,
        min_ucgen=None):
    n = len(yz.points)
    used = np.zeros(n, bool)
    used[yz.tris.ravel()] = True
    sel = used.copy()
    info = {}
    if bolge is not None:
        k = yz.zone_names.index(bolge)
        inz = np.zeros(n, bool)
        inz[yz.tris[yz.zone == k].ravel()] = True
        sel &= inz
        info["bolge"] = bolge
        if sinir_disi:
            other = np.zeros(n, bool)
            other[yz.tris[yz.zone != k].ravel()] = True
            sel &= ~other
            info["sinir_disi"] = "başka bölgenin yüzleriyle paylaşılan düğümler dışlandı"
    P = yz.points
    if x_min is not None:
        sel &= P[:, 0] >= x_min
    if x_max is not None:
        sel &= P[:, 0] <= x_max
    if silindir_x is not None:
        tol = silindir_tol if silindir_tol is not None else 1e-3 * silindir_x
        r = np.hypot(P[:, 1], P[:, 2])
        sel &= np.abs(r - silindir_x) <= tol
        info["silindir"] = {"eksen": "x", "yaricap": silindir_x, "tol": tol}
    if min_ucgen is not None:
        ntri = np.bincount(yz.tris.ravel(), minlength=n)
        sel &= ntri >= min_ucgen
    return np.flatnonzero(sel), info


def dagilim(v):
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    if not len(v):
        return {"adet": 0}
    p = np.percentile(v, [5, 50, 95])
    return {"adet": int(len(v)), "min": float(v.min()), "p5": float(p[0]), "medyan": float(p[1]), "p95": float(p[2]),
            "maks": float(v.max()), "ortalama": float(v.mean())}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Yerel taban ölçüsü L_b ve h_istenen = L_b/A (BL_SARTNAME bölüm 15)")
    ap.add_argument("yuzey", help="Fluent yüzey .msh.h5 veya polyMesher surface.vtk")
    ap.add_argument("--bolge", help="bölge (zone / patch) adı")
    ap.add_argument("--x-min", type=float)
    ap.add_argument("--x-max", type=float)
    ap.add_argument("--silindir-x", type=float, help="x eksenli silindir yarıçapı (düğüm seçimi)")
    ap.add_argument("--silindir-tol", type=float)
    ap.add_argument("--sinir-disi", action="store_true", help="bölge sınırındaki düğümleri dışla")
    ap.add_argument("--min-ucgen", type=int, help="en az bu kadar incident üçgen")
    ap.add_argument("--A", type=float, default=A1_VARSAYILAN, help="etkin aspect ratio (varsayılan referans A_1)")
    ap.add_argument("--cfg", help="surface.vtk için yama adlarını bu polyMesher cfg'sinden al")
    ap.add_argument("--yama-adlari", help="surface.vtk yama indisi -> ad, virgülle")
    ap.add_argument("--olcek-mm", type=float, default=1.0, help="koordinat -> mm çarpanı (CAD mm ise 1)")
    ap.add_argument("--json")
    ap.add_argument("--csv", help="seçilen düğümler: id, x, y, z, m, incident üçgen, L_b, h_istenen")
    a = ap.parse_args(argv)
    if not (a.A > 0 and np.isfinite(a.A)):
        print("HATA: A > 0 ve sonlu olmalı", file=sys.stderr)
        return 2
    if a.yuzey.lower().endswith(".h5"):
        yz = oku_fluent_yuzey(a.yuzey)
    else:
        names = a.yama_adlari.split(",") if a.yama_adlari else (cfg_yama_adlari(a.cfg) if a.cfg else None)
        yz = oku_vtk_yuzey(a.yuzey, names)
    yz.points = yz.points * a.olcek_mm
    L, m, ntri, hata = lb_hesapla(yz)
    ids, info = sec(yz, a.bolge, a.x_min, a.x_max, a.silindir_x, a.silindir_tol, a.sinir_disi, a.min_ucgen)
    herr = hata[ids]
    if np.any(herr):
        print(f"UYARI: {int(np.count_nonzero(herr))} seçili düğümde L_b hesaplanamadı "
              f"(m=0: {int((herr == 1).sum())}, sonlu değil: {int((herr == 2).sum())}, sıfır uzunluk: {int((herr == 3).sum())})")
    ok = ids[herr == 0]
    low = ids[np.isin(ntri[ids], (1, 2, 4))]
    res = {"kaynak": yz.kaynak, "birim": "mm", "secim": info, "A": a.A, "dugum_sayisi": int(len(ids)),
           "gecerli": int(len(ok)), "dusuk_valans_1_2_4_ucgen": int(len(low)),
           "L_b_mm": dagilim(L[ok]), "h_istenen_mm": dagilim(L[ok] / a.A),
           "m_dagilimi": {str(int(k)): int(c) for k, c in zip(*np.unique(m[ok], return_counts=True))},
           "incident_ucgen_dagilimi": {str(int(k)): int(c) for k, c in zip(*np.unique(ntri[ok], return_counts=True))},
           "tanim": "L_b = benzersiz komşu (incident üçgenlerin düğümleri, x0 hariç, kimliğe göre tekil) uzaklıklarının "
                    "ortalaması; h_istenen = L_b/A; yüzdelikler numpy 'linear'"}
    print(f"L_b ölçümü: {yz.kaynak}")
    print(f"  seçim: {info}; x [{a.x_min}, {a.x_max}]; min üçgen {a.min_ucgen} -> {len(ids)} düğüm ({len(ok)} geçerli)")
    for k, nm in (("L_b_mm", "L_b"), ("h_istenen_mm", f"h_istenen (A={a.A:.15g})")):
        d = res[k]
        if d["adet"]:
            print(f"  {nm:28s} min {d['min']:.9f}  P5 {d['p5']:.9f}  medyan {d['medyan']:.9f}  P95 {d['p95']:.9f}  "
                  f"maks {d['maks']:.9f} mm")
    print(f"  benzersiz komşu sayısı m: {res['m_dagilimi']}; incident üçgen: {res['incident_ucgen_dagilimi']}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1, ensure_ascii=False)
    if a.csv:
        with open(a.csv, "w", encoding="utf-8") as f:
            f.write("id,x,y,z,m,incident_ucgen,L_b_mm,h_istenen_mm\n")
            for i in ok:
                p = yz.points[i]
                f.write(f"{i},{p[0]:.10g},{p[1]:.10g},{p[2]:.10g},{m[i]},{ntri[i]},{L[i]:.10g},{L[i] / a.A:.10g}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
