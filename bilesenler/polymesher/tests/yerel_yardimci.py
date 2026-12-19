"""pmyerel testleri için yardımcılar: sentetik altıyüzlü polyMesh ve bir ağı hücre etiketine göre bölgelere ayırma."""
from __future__ import annotations

import numpy as np

from pmyerel.polymesh import PolyMesh, Yama, satir_sec


def kutu_agi(nx=4, ny=3, nz=2, boy=(4.0, 3.0, 2.0), periyodik=True) -> PolyMesh:
    """nx x ny x nz altıyüzlü kutu. Yamalar: inlet (x-), outlet (x+), per1 / per2 (y-, y+; cyclic ötelemeli) ya da
    yanlar (wall), walls (z-, z+)."""
    X, Y, Z = np.meshgrid(np.linspace(0, boy[0], nx + 1), np.linspace(0, boy[1], ny + 1), np.linspace(0, boy[2], nz + 1), indexing="ij")
    pts = np.stack([X.ravel(), Y.ravel(), Z.ravel()], 1)
    pid = lambda i, j, k: (i * (ny + 1) + j) * (nz + 1) + k
    cid = lambda i, j, k: (i * ny + j) * nz + k
    ic, sinir = [], {"inlet": [], "outlet": [], "per1": [], "per2": [], "walls": []}
    for i in range(nx + 1):
        for j in range(ny):
            for k in range(nz):
                f = [pid(i, j, k), pid(i, j + 1, k), pid(i, j + 1, k + 1), pid(i, j, k + 1)]   # +x normal
                if i == 0:
                    sinir["inlet"].append((cid(0, j, k), f[::-1]))
                elif i == nx:
                    sinir["outlet"].append((cid(nx - 1, j, k), f))
                else:
                    ic.append((cid(i - 1, j, k), cid(i, j, k), f))
    for j in range(ny + 1):
        for k in range(nz):          # per1 / per2: i. yüzler karşılıklı (aynı (k, i) sırası)
            for i in range(nx):
                f = [pid(i, j, k), pid(i, j, k + 1), pid(i + 1, j, k + 1), pid(i + 1, j, k)]   # +y normal
                if j == 0:
                    sinir["per1"].append((cid(i, 0, k), f[::-1]))
                elif j == ny:
                    sinir["per2"].append((cid(i, ny - 1, k), f))
                else:
                    ic.append((cid(i, j - 1, k), cid(i, j, k), f))
    for k in range(nz + 1):
        for i in range(nx):
            for j in range(ny):
                f = [pid(i, j, k), pid(i + 1, j, k), pid(i + 1, j + 1, k), pid(i, j + 1, k)]   # +z normal
                if k == 0:
                    sinir["walls"].append((cid(i, j, 0), f[::-1]))
                elif k == nz:
                    sinir["walls"].append((cid(i, j, nz - 1), f))
                else:
                    ic.append((cid(i, j, k - 1), cid(i, j, k), f))
    ic.sort(key=lambda t: (t[0], t[1]))
    yuzler = [t[2] for t in ic]
    sahip = [t[0] for t in ic]
    komsu = [t[1] for t in ic]
    yamalar = []
    for ad in ("inlet", "outlet", "per1", "per2", "walls"):
        bas = len(yuzler)
        for o, f in sinir[ad]:
            sahip.append(o)
            yuzler.append(f)
        if ad in ("per1", "per2"):
            if periyodik:
                ek = {"inGroups": "1(cyclic)", "matchTolerance": "0.0001", "neighbourPatch": "per2" if ad == "per1" else "per1",
                      "transform": "translational", "separationVector": "(0 %r 0)" % (boy[1] if ad == "per1" else -boy[1])}
                yamalar.append(Yama(ad, "cyclic", bas, len(sinir[ad]), ek))
            else:
                yamalar.append(Yama(ad, "wall", bas, len(sinir[ad]), {"inGroups": "1(wall)"}))
        else:
            yamalar.append(Yama(ad, "wall" if ad == "walls" else "patch", bas, len(sinir[ad]), {"inGroups": "1(wall)"} if ad == "walls" else {}))
    bas_ = np.arange(0, 4 * len(yuzler) + 1, 4, dtype=np.int64)
    return PolyMesh(pts, bas_, np.array(yuzler, np.int64).ravel(), np.array(sahip, np.int64), np.array(komsu, np.int64), yamalar, nx * ny * nz)


def ag_bol(M: PolyMesh, bolge: np.ndarray, arayuz_adi=None) -> list:
    """M'yi hücre -> bölge etiketine göre bölge ağlarına ayırır (0..R-1). Komşu bölgeler (r, r+1) arasındaki yüzler iki tarafta
    da `arayuz_<r+1>` yaması olur: düşük bölgede asıl yönüyle, yüksek bölgede ters döngüyle (ilk nokta ortak), aynı sırayla."""
    R = int(bolge.max()) + 1
    nI = M.n_ic
    ad = arayuz_adi or (lambda a, b: f"arayuz_{a + 1}")
    out = []
    uz = np.diff(M.yuz_bas)
    for r in range(R):
        hc = np.flatnonzero(bolge == r)
        yeni_h = np.full(M.n_hucre, -1, np.int64)
        yeni_h[hc] = np.arange(len(hc))
        o, n = M.sahip[:nI], M.komsu
        ic = np.flatnonzero((bolge[o] == r) & (bolge[n] == r))
        sira = np.lexsort((yeni_h[n[ic]], yeni_h[o[ic]]))
        ic = ic[sira]
        secim = [ic]
        sahip = [yeni_h[o[ic]]]
        ters = [np.zeros(len(ic), bool)]
        yamalar = []
        bas = len(ic)
        for y in M.yamalar:
            f = y.bas + np.flatnonzero(bolge[M.sahip[y.bas:y.bas + y.n]] == r)
            if len(f) == 0:
                continue
            secim.append(f)
            sahip.append(yeni_h[M.sahip[f]])
            ters.append(np.zeros(len(f), bool))
            yamalar.append(Yama(y.ad, y.tip, bas, len(f), dict(y.ek)))
            bas += len(f)
        for diger in range(R):
            if diger == r:
                continue
            f = np.flatnonzero(((bolge[o] == r) & (bolge[n] == diger)) | ((bolge[o] == diger) & (bolge[n] == r)))
            if len(f) == 0:
                continue
            assert abs(diger - r) == 1, "yalnız ardışık bölgeler komşu olabilir"
            benim_sahip = bolge[o[f]] == r
            secim.append(f)
            sahip.append(yeni_h[np.where(benim_sahip, o[f], n[f])])
            ters.append(~benim_sahip)
            yamalar.append(Yama(ad(min(r, diger), max(r, diger)), "patch", bas, len(f), {}))
            bas += len(f)
        secim = np.concatenate(secim)
        ters = np.concatenate(ters)
        yb, yd = satir_sec(M.yuz_bas, M.yuz_nokta, secim)
        # ters çevrilecek yüzler: [v0, v(n-1), ..., v1]
        yd = yd.copy()
        for i in np.flatnonzero(ters):
            a, b = yb[i], yb[i + 1]
            yd[a + 1:b] = yd[a + 1:b][::-1]
        kull = np.unique(yd)
        yeni_p = np.full(M.n_nokta, -1, np.int64)
        yeni_p[kull] = np.arange(len(kull))
        out.append(PolyMesh(M.noktalar[kull].copy(), yb, yeni_p[yd], np.concatenate(sahip), yeni_h[n[ic]], yamalar, len(hc), M.bicim))
    return out


def kutu_yz(cx=10.0, r=4.0, L=40.0, W=20.0, H=20.0, delik2=None) -> dict:
    """Sentetik --faces-json: z boyunca silindirik deliği olan L x W x H kutu (polyMesher'ın verdiği alanlarla)."""
    import math
    egri, yuz = [], []

    def e_ekle(tur, uz, merkez, kutu):
        egri.append({"id": len(egri) + 1, "type": tur, "length": uz, "centre": list(merkez), "bbox": list(kutu)})
        return len(egri)

    def cizgi(a, b):
        return e_ekle("Line", math.dist(a, b), [(a[i] + b[i]) / 2 for i in range(3)], [min(a[i], b[i]) for i in range(3)] + [max(a[i], b[i]) for i in range(3)])

    def daire(x, y, z, rr):
        return e_ekle("Circle", 2 * math.pi * rr, (x, y, z), [x - rr, y - rr, z, x + rr, y + rr, z])

    K = {}
    for adi, a, b in [("x0y0", (0, 0, 0), (0, 0, H)), ("x0y1", (0, W, 0), (0, W, H)), ("x1y0", (L, 0, 0), (L, 0, H)), ("x1y1", (L, W, 0), (L, W, H)),
                      ("x0z0", (0, 0, 0), (0, W, 0)), ("x0z1", (0, 0, H), (0, W, H)), ("x1z0", (L, 0, 0), (L, W, 0)), ("x1z1", (L, 0, H), (L, W, H)),
                      ("y0z0", (0, 0, 0), (L, 0, 0)), ("y0z1", (0, 0, H), (L, 0, H)), ("y1z0", (0, W, 0), (L, W, 0)), ("y1z1", (0, W, H), (L, W, H))]:
        K[adi] = cizgi(a, b)
    delikler = [(cx, r)] + ([delik2] if delik2 else [])
    dz0, dz1, dik = [], [], []
    for x, rr in delikler:
        dz0.append(daire(x, W / 2, 0, rr))
        dz1.append(daire(x, W / 2, H, rr))
        dik.append(cizgi((x + rr, W / 2, 0), (x + rr, W / 2, H)))

    def y_ekle(tur, alan, merkez, kutu, egriler):
        uz = [egri[c - 1]["length"] for c in egriler]
        yuz.append({"id": len(yuz) + 1, "type": tur, "area": alan, "centre": list(merkez), "bbox": list(kutu), "name": "", "n_curves": len(egriler),
                    "perimeter": sum(uz), "curves": list(egriler), "curve_lengths": uz, "n_vertices": 4, "volumes": [1]})

    y_ekle("Plane", W * H, (0, W / 2, H / 2), (0, 0, 0, 0, W, H), [K["x0y0"], K["x0y1"], K["x0z0"], K["x0z1"]])
    y_ekle("Plane", L * H, (L / 2, 0, H / 2), (0, 0, 0, L, 0, H), [K["x0y0"], K["x1y0"], K["y0z0"], K["y0z1"]])
    da = sum(math.pi * rr * rr for _, rr in delikler)
    mx = (L * W * L / 2 - sum(math.pi * rr * rr * x for x, rr in delikler)) / (L * W - da)
    y_ekle("Plane", L * W - da, (mx, W / 2, H), (0, 0, H, L, W, H), [K["x0z1"], K["x1z1"], K["y0z1"], K["y1z1"]] + dz1)
    y_ekle("Plane", L * H, (L / 2, W, H / 2), (0, W, 0, L, W, H), [K["x0y1"], K["x1y1"], K["y1z0"], K["y1z1"]])
    y_ekle("Plane", L * W - da, (mx, W / 2, 0), (0, 0, 0, L, W, 0), [K["x0z0"], K["x1z0"], K["y0z0"], K["y1z0"]] + dz0)
    y_ekle("Plane", W * H, (L, W / 2, H / 2), (L, 0, 0, L, W, H), [K["x1y0"], K["x1y1"], K["x1z0"], K["x1z1"]])
    for i, (x, rr) in enumerate(delikler):
        y_ekle("Cylinder", 2 * math.pi * rr * H, (x, W / 2, H / 2), (x - rr, W / 2 - rr, 0, x + rr, W / 2 + rr, H), [dz1[i], dik[i], dz0[i]])
    return {"schema": "polymesher-faces/1", "kernel": "sentetik", "bbox": [0, 0, 0, L, W, H],
            "volumes": [{"id": 1, "volume": L * W * H - da * H, "centre": [mx, W / 2, H / 2], "bbox": [0, 0, 0, L, W, H], "faces": list(range(1, len(yuz) + 1))}],
            "faces": yuz, "curves": egri}


KUTU_CFG = """# deneme
geometry g.step
scale 0.001
mesher mimesh
patch inlet type inlet faces 1
patch outlet type outlet faces 6
patch walls type wall faces 2 3 4 5 7
layers n 3 growth 1.2 transition 0.272 patches walls
output openfoam vakaCase
"""
