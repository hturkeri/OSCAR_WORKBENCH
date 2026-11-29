#!/usr/bin/env python3
"""Yüz düzlemselliği - bağımsız denetim (numpy; yazılmış OpenFOAM polyMesh dosyalarını okur).

Backend'in kendi sayılarını kullanmaz: constant/polyMesh içindeki points / faces / owner / neighbour / boundary
dosyalarından her yüz için aşağıdaki ölçüleri yeniden hesaplar (tanımlar docs/duzlem_yuzler.md ile aynı):

  W      = d / D_h   (yöneten ölçüt)   d   = köşelerin ortalama düzleme (köşe ortalamasından geçen, normali alan
                                             vektörü S/|S| olan düzlem) işaretli uzaklıklarının yarı aralığı
                                             (max - min) / 2
                                       D_h = 4 A / P  (A = |S|, P = çevre; yüzün hidrolik çapı)
  d/sqrt(A)                            aynı uzaklık, alanın kareköküne oranla
  flatness (OpenFOAM)                  |sum S_i| / sum |S_i|, yüz merkezi etrafındaki üçgen yelpazesi (1 = düz)
  aci                                  köşe ortalaması etrafındaki yelpaze üçgenlerinin normalleri ile yüz normali
                                       arasındaki en büyük açı [derece]

Üçgenler tanım gereği düzlemdir (W = 0).

kullanım: duzlem_denetim.py <case | polyMesh dizini> [--tol 0.01] [--esikler 0.05,0.02,0.01,0.005,0.002]
                            [--json dosya] [--en-kotu 5]
Çıkış kodu: 0 = bütün yüzler tolerans içinde (W <= tol), 1 = toleransı aşan yüz var, 2 = okunamadı.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from pmgui.meshio_poly import read_openfoam_polymesh  # noqa: E402


def yuz_olculeri(points, face_offsets, face_nodes):
    """Her yüz için ölçüler: dict(W, d_sqrtA, flat, aci, alan, n_kose).  Tamamen vektörel."""
    fo = np.asarray(face_offsets, np.int64)
    fn = np.asarray(face_nodes, np.int64)
    pts = np.asarray(points, np.float64)
    nf = len(fo) - 1
    sz = np.diff(fo)
    fid = np.repeat(np.arange(nf), sz)
    p = pts[fn]
    nxt = np.arange(1, len(fn) + 1)
    nxt[fo[1:] - 1] = fo[:-1]
    q = pts[fn[nxt]]

    def topla(v):
        return np.stack([np.bincount(fid, v[:, k], nf) for k in range(3)], 1)

    avg = topla(p) / np.maximum(sz, 1)[:, None]
    tri = 0.5 * np.cross(p - avg[fid], q - avg[fid])          # yelpaze üçgenlerinin alan vektörleri (köşe ortalaması)
    tri_a = np.linalg.norm(tri, axis=1)
    S = topla(tri)
    A = np.linalg.norm(S, axis=1)
    sum_a = np.bincount(fid, tri_a, nf)
    n = S / np.maximum(A, 1e-300)[:, None]
    # OpenFOAM yüz merkezi (alan ağırlıklı) ve flatness (merkez etrafındaki yelpaze)
    ctr = topla(tri_a[:, None] * (p + q + avg[fid]) / 3.0) / np.maximum(sum_a, 1e-300)[:, None]
    tri_c = 0.5 * np.cross(p - ctr[fid], q - ctr[fid])
    sum_c = np.bincount(fid, np.linalg.norm(tri_c, axis=1), nf)
    flat = np.where(sum_c > 0, A / np.maximum(sum_c, 1e-300), 1.0)
    # düzlem dışı uzaklık: yarı aralık
    h = np.einsum("ij,ij->i", p - avg[fid], n[fid])
    hmax = np.full(nf, -np.inf)
    hmin = np.full(nf, np.inf)
    np.maximum.at(hmax, fid, h)
    np.minimum.at(hmin, fid, h)
    d = 0.5 * (hmax - hmin)
    per = np.bincount(fid, np.linalg.norm(q - p, axis=1), nf)
    dh = 4.0 * A / np.maximum(per, 1e-300)
    W = np.where(sz > 3, d / np.maximum(dh, 1e-300), 0.0)
    d_sqrt = np.where(sz > 3, d / np.sqrt(np.maximum(A, 1e-300)), 0.0)
    # yelpaze normali - yüz normali açısı
    cosv = np.einsum("ij,ij->i", tri, n[fid]) / np.maximum(tri_a, 1e-300)
    ang = np.degrees(np.arccos(np.clip(cosv, -1.0, 1.0)))
    ang[tri_a <= 1e-12 * A[fid]] = 0.0                         # yozlaşmış yelpaze üçgeni: normali tanımsız
    amax = np.zeros(nf)
    np.maximum.at(amax, fid, ang)
    amax[sz <= 3] = 0.0
    flat = np.where(sz > 3, flat, 1.0)
    return {"W": W, "d_sqrtA": d_sqrt, "flat": flat, "aci": amax, "alan": A, "n_kose": sz}


def ozet(mesh, olc, esikler, tol):
    nI = mesh.n_internal
    nf = mesh.n_faces
    gruplar = [("ic", np.arange(nf) < nI), ("sinir", np.arange(nf) >= nI)]
    for k, p in enumerate(mesh.patches):
        if p.size:
            m = np.zeros(nf, bool)
            m[p.start:p.stop] = True
            gruplar.append(("yama:" + p.name, m))
    gruplar.insert(0, ("hepsi", np.ones(nf, bool)))
    out = {"yuz": int(nf), "ic_yuz": int(nI), "hucre": int(mesh.n_cells), "nokta": int(mesh.n_points), "tolerans": tol,
           "olcut": "W = d / D_h", "gruplar": {}}
    for ad, m in gruplar:
        W = olc["W"][m]
        g = {"yuz": int(m.sum()), "ucgen": int((olc["n_kose"][m] == 3).sum()),
             "en_kotu_W": float(W.max()) if len(W) else 0.0,
             "en_kotu_d_sqrtA": float(olc["d_sqrtA"][m].max()) if len(W) else 0.0,
             "en_dusuk_flatness": float(olc["flat"][m].min()) if len(W) else 1.0,
             "flatness_0.8_alti": int((olc["flat"][m] < 0.8).sum()),
             "en_buyuk_aci_derece": float(olc["aci"][m].max()) if len(W) else 0.0,
             "ustu": {repr(float(e)): int((W > e).sum()) for e in esikler}}
        if tol is not None:
            g["tolerans_ustu"] = int((W > tol).sum())
        out["gruplar"][ad] = g
    return out


def _alan_vektorleri(mesh):
    """Yüz alan vektörleri (köşe ortalaması etrafında yelpaze) ve köşe ortalamaları."""
    fo, fn = mesh.face_offsets, mesh.face_nodes
    nf = mesh.n_faces
    sz = np.diff(fo)
    fid = np.repeat(np.arange(nf), sz)
    p = mesh.points[fn]
    nxt = np.arange(1, len(fn) + 1)
    nxt[fo[1:] - 1] = fo[:-1]
    q = mesh.points[fn[nxt]]
    avg = np.stack([np.bincount(fid, p[:, k], nf) for k in range(3)], 1) / np.maximum(sz, 1)[:, None]
    tri = 0.5 * np.cross(p - avg[fid], q - avg[fid])
    S = np.stack([np.bincount(fid, tri[:, k], nf) for k in range(3)], 1)
    return S, avg


def hacim(mesh):
    """Toplam hacim (sınır yüzlerinden, diverjans teoremi; her yüz köşe ortalaması etrafında üçgenlenir)."""
    fo, fn = mesh.face_offsets, mesh.face_nodes
    nI = mesh.n_internal
    v = 0.0
    ref = mesh.points.mean(0)
    for f in range(nI, mesh.n_faces):
        P = mesh.points[fn[fo[f]:fo[f + 1]]] - ref
        c = P.mean(0)
        v += float(np.einsum("ij,ij->", np.cross(P, np.roll(P, -1, 0)), np.broadcast_to(c, P.shape))) / 6.0
    return v


def karsilastir(once, sonra, tol_bagil=1e-12):
    """Düzleştirme ÖNCESİ (planarFaces off) ve SONRASI aynı cfg'nin iki mesh'i: korunanlar ve değişenler, ayrı ayrı.
    Noktalar aynı sırada yazılır (aşama nokta eklemez / silmez)."""
    o = {"hucre": [int(once.n_cells), int(sonra.n_cells)], "nokta": [int(once.n_points), int(sonra.n_points)],
         "yuz": [int(once.n_faces), int(sonra.n_faces)], "ic_yuz": [int(once.n_internal), int(sonra.n_internal)]}
    o["hucre_sayisi_ayni"] = once.n_cells == sonra.n_cells
    o["nokta_sayisi_ayni"] = once.n_points == sonra.n_points
    if not o["nokta_sayisi_ayni"]:
        return o
    d = np.linalg.norm(sonra.points - once.points, axis=1)
    olcek = float(np.linalg.norm(once.points.max(0) - once.points.min(0)))
    sinir = np.zeros(once.n_points, bool)
    sinir[once.face_nodes[once.face_offsets[once.n_internal]:]] = True
    o["tasinan_nokta"] = int((d > 0).sum())
    o["en_buyuk_tasima"] = float(d.max()) if len(d) else 0.0
    o["sinir_noktasi"] = int(sinir.sum())
    o["tasinan_sinir_noktasi"] = int((d[sinir] > 0).sum())
    Sa, _ = _alan_vektorleri(once)
    Sb, _ = _alan_vektorleri(sonra)
    yamalar = {}
    ayni = len(once.patches) == len(sonra.patches)
    for pa, pb in zip(once.patches, sonra.patches):
        va, vb = Sa[pa.start:pa.stop].sum(0), Sb[pb.start:pb.stop].sum(0)
        aa, ab = float(np.linalg.norm(Sa[pa.start:pa.stop], axis=1).sum()), float(np.linalg.norm(Sb[pb.start:pb.stop], axis=1).sum())
        ayni = ayni and pa.name == pb.name and pa.type == pb.type
        # kenar düğümleri aynı kaldığı için yamanın VEKTÖR alanı (kenar çevriminin fonksiyonu) korunur; skaler alan
        # toplamı, eğri yüzler parçalara bölününce parçaların düzlem alanları toplamına döner (çok az değişir)
        yamalar[pa.name] = {"tip": [pa.type, pb.type], "yuz": [int(pa.size), int(pb.size)],
                            "vektor_alan_farki_bagil": float(np.linalg.norm(vb - va) / max(aa, 1e-300)),
                            "alan": [aa, ab], "alan_farki_bagil": (ab - aa) / max(aa, 1e-300)}
    o["yamalar"] = yamalar
    o["yama_adlari_tipleri_ayni"] = bool(ayni)
    va, vb = hacim(once), hacim(sonra)
    o["hacim"] = [va, vb]
    o["hacim_farki_bagil"] = (vb - va) / max(abs(va), 1e-300)
    o["sinir_korundu"] = bool(o["tasinan_sinir_noktasi"] == 0 and ayni and
                              all(y["vektor_alan_farki_bagil"] <= 1e-9 for y in yamalar.values()))
    o["olcek"] = olcek
    return o


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("case")
    ap.add_argument("--tol", type=float, default=None, help="yöneten tolerans (W = d / D_h); verilirse çıkış kodu buna göre")
    ap.add_argument("--esikler", default="0.05,0.02,0.01,0.005,0.002,0.001")
    ap.add_argument("--json")
    ap.add_argument("--en-kotu", type=int, default=0, help="en kötü N yüzü listele")
    ap.add_argument("--yamalar", action="store_true", help="yama bazında satırlar")
    ap.add_argument("--karsilastir", metavar="ONCEKI", help="aynı cfg'nin planarFaces off ile yazılmış mesh'i: korunan sınır, "
                                                             "alan, hacim ve sayılar ayrı ayrı raporlanır")
    a = ap.parse_args(argv)
    try:
        mesh = read_openfoam_polymesh(a.case)
    except Exception as e:  # noqa: BLE001
        print("okunamadı:", e, file=sys.stderr)
        return 2
    esik = [float(x) for x in a.esikler.split(",") if x]
    olc = yuz_olculeri(mesh.points, mesh.face_offsets, mesh.face_nodes)
    o = ozet(mesh, olc, esik, a.tol)
    print(f"yüz {o['yuz']} (iç {o['ic_yuz']})  hücre {o['hucre']}  nokta {o['nokta']}")
    bas = "grup".ljust(26) + "yüz".rjust(9) + "üçgen".rjust(8) + "".join((">" + repr(e)).rjust(9) for e in esik)
    bas += "  enkötü_W  d/sqrtA  minflat  flat<0.8  maxaçı"
    print(bas)
    for ad, g in o["gruplar"].items():
        if ad.startswith("yama:") and not a.yamalar:
            continue
        s = ad.ljust(26) + str(g["yuz"]).rjust(9) + str(g["ucgen"]).rjust(8)
        s += "".join(str(g["ustu"][repr(float(e))]).rjust(9) for e in esik)
        s += f"  {g['en_kotu_W']:8.5f} {g['en_kotu_d_sqrtA']:8.5f} {g['en_dusuk_flatness']:8.5f} {g['flatness_0.8_alti']:8d} {g['en_buyuk_aci_derece']:7.2f}"
        print(s)
    if a.en_kotu:
        idx = np.argsort(-olc["W"])[:a.en_kotu]
        for f in idx:
            print(f"  yüz {int(f)} ({'iç' if f < mesh.n_internal else 'sınır'}): köşe {int(olc['n_kose'][f])} W {olc['W'][f]:.5f} "
                  f"flatness {olc['flat'][f]:.5f} açı {olc['aci'][f]:.2f}")
    if a.karsilastir:
        k = karsilastir(read_openfoam_polymesh(a.karsilastir), mesh)
        o["karsilastirma"] = k
        print(f"karşılaştırma (önce -> sonra): hücre {k['hucre'][0]} -> {k['hucre'][1]}, nokta {k['nokta'][0]} -> {k['nokta'][1]}, "
              f"yüz {k['yuz'][0]} -> {k['yuz'][1]}")
        if k["nokta_sayisi_ayni"]:
            print(f"  taşınan nokta {k['tasinan_nokta']} (en büyük {k['en_buyuk_tasima']:.3e}); sınır noktası {k['sinir_noktasi']}, "
                  f"taşınan sınır noktası {k['tasinan_sinir_noktasi']}")
            print(f"  hacim {k['hacim'][0]:.9g} -> {k['hacim'][1]:.9g} (bağıl fark {k['hacim_farki_bagil']:.2e})")
            for ad, y in k["yamalar"].items():
                print(f"  yama {ad:18s} yüz {y['yuz'][0]:7d} -> {y['yuz'][1]:7d}  vektör alan farkı {y['vektor_alan_farki_bagil']:.1e}  "
                      f"alan bağıl fark {y['alan_farki_bagil']:+.2e}")
            print("  sınır korundu: " + ("evet" if k["sinir_korundu"] else "HAYIR"))
    if a.json:
        with open(a.json, "w") as fh:
            json.dump(o, fh, indent=1)
    if a.tol is not None:
        n = o["gruplar"]["hepsi"]["tolerans_ustu"]
        print(f"SONUÇ: tolerans W <= {a.tol:g}: {'bütün yüzler düzlem' if n == 0 else str(n) + ' yüz toleransın üstünde'}")
        return 0 if n == 0 else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
