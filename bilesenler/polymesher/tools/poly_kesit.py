#!/usr/bin/env python3
"""Düzlem kesiti dışa aktarımı (eş koşullu görüntüler için): bir düzlemin kestiği hücreleri VTK legacy ASCII
POLYDATA olarak yazar.

Kullanım:
    python3 tools/poly_kesit.py <vaka | dosya.msh.h5> --nokta x y z --normal nx ny nz --cikti ONEK
                                [--bolge ...] [--halka 3] [--olcek 1000]

Çıktılar:
  ONEK_hucreler.vtk   kesilen hücrelerin GERÇEK yüzleri (her yüz bir kez; çokgen olarak, yeniden üçgenlenmeden):
                      'kırpılmış (crinkle) kesit'.  Hücre verisi: yuz_id, sahip, komsu (-1 sınır), duzlem_a,
                      duzlem_c_derece, duzlem_b.
  ONEK_kesit.vtk      her kesilen hücre için düzlemle kesişim çokgeni (yüz kenarlarının düzlemle kesişim
                      noktaları, hücre içinde kenar anahtarlarıyla zincirlenir).  Hücre verisi: hucre_id, hacim,
                      SC, etiket (-1 BL, 0 son katman, 1..K çekirdek halkası, K+1 derin çekirdek), halka sayısı
                      kadar.  Bir hücre düzlemle birden çok kapalı eğri verirse her biri ayrı çokgendir.
Başlık satırına düzlem, vaka ve parmak izi yazılır.  İki mesh aynı düzlem / kamera / düz gölgelendirme ile
çizilebilir.  NOT: Görüntüleyicinin çokgenleri çizim için üçgenlemesi ve ışıklandırması mesh yüzleri DEĞİLDİR;
bükülmüş bir çokgen yüz ekranda katlanmış görünebilir, düz yüz de normal yumuşatmasıyla kıvrık görünebilir.
Gerçek yüz bükülmesini duzlem_* hücre verisi gösterir.
Düzlemde tam olarak bulunan düğüm (s = 0) '+' tarafta sayılır (tutarlı kural; çift sayılmayı önler).
"""
from __future__ import annotations

import argparse
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import poly_denetim as pd  # noqa: E402
import bl_arayuz  # noqa: E402


def kesilen_hucreler(mesh, nokta, normal):
    n = np.asarray(normal, float)
    n = n / np.linalg.norm(n)
    s = (mesh.points - np.asarray(nokta, float)) @ n
    pos = s >= 0
    fo, fn = mesh.face_offsets, mesh.face_nodes
    fid = np.repeat(np.arange(mesh.n_faces), np.diff(fo))
    fpos = np.bincount(fid, pos[fn], mesh.n_faces)
    fall = np.diff(fo)
    f_cut = (fpos > 0) & (fpos < fall)
    f_any_pos = fpos > 0
    f_any_neg = fpos < fall
    nc = mesh.n_cells
    cp = np.zeros(nc, bool)
    cn = np.zeros(nc, bool)
    for arr, val in ((cp, f_any_pos), (cn, f_any_neg)):
        np.logical_or.at(arr, mesh.owner, val)
        np.logical_or.at(arr, mesh.neighbour, val[:mesh.n_internal])
    return np.flatnonzero(cp & cn), s, f_cut


def kesit_cokgenleri(mesh, cells, s):
    """Her hücre için kesişim çokgen(ler)i: liste (hücre, [nokta dizisi])."""
    fo, fn = mesh.face_offsets, mesh.face_nodes
    coff, cf = mesh.cell_faces
    P = mesh.points
    out = []
    for c in cells:
        adj = {}
        pts = {}
        for f in cf[coff[c]:coff[c + 1]]:
            v = fn[fo[f]:fo[f + 1]]
            if mesh.owner[f] != c:
                v = v[::-1]
            sv = s[v]
            pv = sv >= 0
            cr = []
            k = len(v)
            for i in range(k):
                j = (i + 1) % k
                if pv[i] != pv[j]:
                    a, b = int(v[i]), int(v[j])
                    key = (min(a, b), max(a, b))
                    if key not in pts:
                        t = s[a] / (s[a] - s[b])
                        pts[key] = P[a] + t * (P[b] - P[a])
                    cr.append(key)
            for i in range(0, len(cr) - 1, 2):
                adj.setdefault(cr[i], []).append(cr[i + 1])
                adj.setdefault(cr[i + 1], []).append(cr[i])
        seen = set()
        for k0 in adj:
            if k0 in seen:
                continue
            loop = [k0]
            seen.add(k0)
            prev, cur = None, k0
            while True:
                nxt = [x for x in adj[cur] if x != prev and x not in seen]
                if not nxt:
                    break
                prev, cur = cur, nxt[0]
                loop.append(cur)
                seen.add(cur)
            if len(loop) >= 3:
                out.append((int(c), np.array([pts[k] for k in loop])))
    return out


def _vtk_yaz(path, baslik, points, polys, cell_data):
    with open(path, "w") as f:
        f.write("# vtk DataFile Version 3.0\n" + baslik.replace("\n", " ")[:250] + "\nASCII\nDATASET POLYDATA\n")
        f.write(f"POINTS {len(points)} double\n")
        np.savetxt(f, points, fmt="%.17g")
        tot = sum(len(p) + 1 for p in polys)
        f.write(f"POLYGONS {len(polys)} {tot}\n")
        for p in polys:
            f.write(f"{len(p)} " + " ".join(map(str, p)) + "\n")
        f.write(f"CELL_DATA {len(polys)}\nFIELD FieldData {len(cell_data)}\n")
        for ad, v in cell_data.items():
            v = np.asarray(v)
            isint = np.issubdtype(v.dtype, np.integer)
            f.write(f"{ad} 1 {len(v)} {'int' if isint else 'double'}\n")
            np.savetxt(f, v, fmt="%d" if isint else "%.9g")


def disa_aktar(path, nokta, normal, onek, bolge=None, halka=3, olcek=1.0):
    m, kim = pd.vaka_oku(path)
    yg = pd.YuzGeometrisi(m)
    hm = pd.HucreOlculeri(m, yg)
    V = hm.hacim_yelpaze
    hg = pd.hacim_gecisi(m.owner[:m.n_internal], m.neighbour, V, m.n_cells, eps=1e-300)
    _, _, _, _, sutun = pd.bl_yuzleri(m, 12)
    sk = bl_arayuz.son_katman(m, sutun)
    lab, _ = bl_arayuz.halka_etiketleri(m, sk["bm"], sk["son"], halka)
    cells, s, _ = kesilen_hucreler(m, nokta, normal)
    b = bl_arayuz.bolge_coz(bolge)
    if b:
        cells = cells[bl_arayuz.bolge_icinde(b, hm.merkez[cells])]
    baslik = (f"poly_kesit vaka={kim.get('ad')} iz={str(kim.get('parmak_izi') or kim.get('sha256'))[:16]} "
              f"nokta={tuple(nokta)} normal={tuple(normal)} bolge={b.get('metin') if b else '-'} cikti_olcek={olcek:g}")
    # gerçek yüzler
    coff, cf = m.cell_faces
    faces = np.unique(np.concatenate([cf[coff[c]:coff[c + 1]] for c in cells])) if len(cells) else np.zeros(0, int)
    fo, fn = m.face_offsets, m.face_nodes
    used = np.unique(np.concatenate([fn[fo[f]:fo[f + 1]] for f in faces])) if len(faces) else np.zeros(0, int)
    remap = -np.ones(m.n_points, np.int64)
    remap[used] = np.arange(len(used))
    polys = [remap[fn[fo[f]:fo[f + 1]]].tolist() for f in faces]
    nei = np.full(len(faces), -1, np.int64)
    inner = faces < m.n_internal
    nei[inner] = m.neighbour[faces[inner]]
    _vtk_yaz(onek + "_hucreler.vtk", baslik, m.points[used] * olcek, polys,
             {"yuz_id": faces.astype(np.int64), "sahip": m.owner[faces], "komsu": nei,
              "duzlem_a": np.nan_to_num(yg.duzlem_a[faces], nan=-1), "duzlem_b": np.nan_to_num(yg.duzlem_b[faces], nan=-1),
              "duzlem_c_derece": np.nan_to_num(yg.duzlem_c[faces], nan=-1)})
    # kesit çokgenleri
    cps = kesit_cokgenleri(m, cells, s)
    pts, pl, cid = [], [], []
    k = 0
    for c, X in cps:
        pts.append(X)
        pl.append(list(range(k, k + len(X))))
        k += len(X)
        cid.append(c)
    cid = np.array(cid, np.int64)
    _vtk_yaz(onek + "_kesit.vtk", baslik, np.vstack(pts) * olcek if pts else np.zeros((0, 3)), pl,
             {"hucre_id": cid, "hacim": V[cid] if len(cid) else np.zeros(0),
              "SC": np.where(hg["komsu_yok"][cid], -1.0, hg["SC"][cid]) if len(cid) else np.zeros(0),
              "etiket": lab[cid] if len(cid) else np.zeros(0, np.int64)})
    return {"kesilen_hucre": int(len(cells)), "gercek_yuz": int(len(faces)), "kesit_cokgeni": int(len(cps)),
            "dosyalar": [onek + "_hucreler.vtk", onek + "_kesit.vtk"], "baslik": baslik}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Düzlem kesiti VTK dışa aktarımı")
    ap.add_argument("vaka")
    ap.add_argument("--nokta", nargs=3, type=float, required=True)
    ap.add_argument("--normal", nargs=3, type=float, required=True)
    ap.add_argument("--cikti", required=True)
    ap.add_argument("--bolge")
    ap.add_argument("--halka", type=int, default=3)
    ap.add_argument("--olcek", type=float, default=1.0, help="yalnız yazılan koordinatlara çarpan (ör. m -> mm: 1000); "
                                                            "nokta/normal/bölge mesh biriminde; hacim verisi ölçeklenmez")
    a = ap.parse_args(argv)
    r = disa_aktar(a.vaka, a.nokta, a.normal, a.cikti, a.bolge, a.halka, a.olcek)
    print(r)
    return 0


if __name__ == "__main__":
    sys.exit(main())
