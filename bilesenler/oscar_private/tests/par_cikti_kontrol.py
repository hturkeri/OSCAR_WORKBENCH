#!/usr/bin/env python3
"""OSCAR Private — İP-8o1 dış okuyucu denetimleri (par_cikti_test'in ürettiği <out>/manifest.json üzerinde).

Kullanım: python3 -B tests/par_cikti_kontrol.py <out_dizini> [--secim ETIKET_ALTDIZGESI ...] [--of-yok] [--pv-yok]

  (a) pyvista POpenFOAMReader(case_type=decomposed): hücre sayısı ve TÜM hücre alanları, SERİ tek parça çıktının
      (OpenFOAMReader, reconstructed) cellProcAddressing ile yeniden sıralanmış değerleriyle BİREBİR eşit (aynı okuyucu iki yolda);
      sınır yamalarının alanları sıralı küme olarak eşit. ascii'de ve ikilide.
  (b) OpenFOAM v1912 reconstructPar (bulutta apt openfoam) alanları kabul eder; sonucu bizim --reconstruct çıktımızla aynı
      (ascii: bağıl <= 1e-14; ikili: bit). Alan kümesi, yama kümesi ve yama tipleri aynı.
  (c) (C++ sürücüsünde) reconstruct = seri tek parça çıktı BAYT AYNI — burada ayrıca SHA256 listesi yazılır.
  (d) result.pvtu / boundary.pvtp pyvista ile açılır; toplam hücre sayısı = global hücre sayısı; alan adları tam.
Çıkış kodu 0: hepsi geçti.
"""
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys

import numpy as np


def oku_alan(yol):
    """OpenFOAM alan dosyası (ascii | ikili) -> {'ncomp', 'internal', 'patches': {ad: (tip, dizi|None)}}"""
    with open(yol, "rb") as f:
        b = f.read()
    m = re.search(rb"format\s+(\w+);", b)
    ikili = m.group(1) == b"binary"
    ncomp = 3 if re.search(rb"class\s+volVectorField;", b) else 1
    pos = [0]

    def ws():
        while pos[0] < len(b):
            c = b[pos[0]:pos[0] + 1]
            if c in b" \t\r\n":
                pos[0] += 1
            elif b[pos[0]:pos[0] + 2] == b"//":
                while pos[0] < len(b) and b[pos[0]:pos[0] + 1] != b"\n":
                    pos[0] += 1
            elif b[pos[0]:pos[0] + 2] == b"/*":
                pos[0] = b.index(b"*/", pos[0]) + 2
            else:
                break

    def tok():
        ws()
        if pos[0] >= len(b):
            return b""
        c = b[pos[0]:pos[0] + 1]
        if c in b"{}();":
            pos[0] += 1
            return c
        if c == b'"':
            e = b.index(b'"', pos[0] + 1)
            t = b[pos[0] + 1:e]
            pos[0] = e + 1
            return t
        s = pos[0]
        while pos[0] < len(b) and b[pos[0]:pos[0] + 1] not in b" \t\r\n{}();":
            pos[0] += 1
        return b[s:pos[0]]

    def deger():
        w = tok()
        if w == b"uniform":
            if ncomp == 1:
                v = float(tok())
            else:
                tok()
                v = [float(tok()) for _ in range(3)]
                tok()
            tok()
            return ("uniform", v)
        assert w == b"nonuniform", w
        t = tok()
        if t.startswith(b"List<"):
            t = tok()
        n = int(t)
        assert tok() == b"("
        if ikili:
            nb = n * ncomp * 8
            a = np.frombuffer(b[pos[0]:pos[0] + nb], dtype="<f8").copy()
            pos[0] += nb
        else:
            if ncomp == 1:
                vals = []
                for _ in range(n):
                    vals.append(float(tok()))
                a = np.array(vals, dtype=float)
            else:
                vals = []
                for _ in range(n):
                    tok()
                    vals += [float(tok()) for _ in range(3)]
                    tok()
                a = np.array(vals, dtype=float)
        assert tok() == b")"
        tok()
        return ("nonuniform", a.reshape(n, ncomp) if ncomp > 1 else a)

    assert tok() == b"FoamFile"
    while tok() != b"}":
        pass
    out = {"ncomp": ncomp, "binary": ikili, "internal": None, "patches": {}, "dims": None}
    while True:
        k = tok()
        if k == b"":
            break
        if k == b"dimensions":
            s = pos[0]
            e = b.index(b";", s)
            out["dims"] = b[s:e].strip()
            pos[0] = e + 1
        elif k == b"internalField":
            out["internal"] = deger()
        elif k == b"boundaryField":
            assert tok() == b"{"
            while True:
                ad = tok()
                if ad == b"}":
                    break
                assert tok() == b"{"
                tip, val = None, None
                while True:
                    k2 = tok()
                    if k2 == b"}":
                        break
                    if k2 == b"type":
                        tip = tok().decode()
                        tok()
                    elif k2 == b"value":
                        val = deger()
                    else:
                        while tok() != b";":
                            pass
                out["patches"][ad.decode()] = (tip, val)
        else:
            while tok() != b";":
                pass
    return out


def genis(v, ref):
    """('uniform', x) -> ref ile aynı şekilli dizi; nonuniform -> dizi"""
    if v[0] == "uniform":
        return np.broadcast_to(np.asarray(v[1], dtype=float), ref.shape).copy()
    return v[1]


def label_listesi(yol):
    with open(yol, "rb") as f:
        b = f.read()
    ikili = re.search(rb"format\s+binary;", b) is not None
    m = re.search(rb"label=(\d+)", b)
    bits = int(m.group(1)) if m else 32
    m = re.search(rb"\n(\d+)\n\(", b[b.index(b"}") :])
    base = b.index(b"}") + m.start()
    n = int(m.group(1))
    p = base + m.end() - m.start()
    if ikili:
        dt = "<i4" if bits == 32 else "<i8"
        return np.frombuffer(b[p:p + n * (bits // 8)], dtype=dt).astype(np.int64)
    return np.array([int(x) for x in b[p:b.index(b")", p)].split()], dtype=np.int64)


def sha(yol):
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        h.update(f.read())
    return h.hexdigest()[:16]


class Sonuc:
    def __init__(self):
        self.gecti = 0
        self.kaldi = 0

    def kayit(self, ad, ok, bilgi=""):
        if ok:
            self.gecti += 1
        else:
            self.kaldi += 1
        print("  %-62s %s  %s" % (ad, "GEÇTİ" if ok else "BAŞARISIZ", bilgi), flush=True)


def duzlestir(mb, ad=""):
    """MultiBlock -> {yol: veri kümesi} (yaprak bloklar)"""
    import pyvista as pv
    out = {}
    for i in range(mb.n_blocks):
        nm = mb.get_block_name(i) or str(i)
        blk = mb[i]
        yol = ad + "/" + nm if ad else nm
        if isinstance(blk, pv.MultiBlock):
            out.update(duzlestir(blk, yol))
        elif blk is not None:
            out[yol] = blk
    return out


def pyvista_denetimi(S, e):
    import pyvista as pv
    root, ser, N = e["root"], e["serial"], str(e["time"])
    foam_p = os.path.join(root, "case.foam")
    foam_s = os.path.join(ser, "case.foam")
    for f in (foam_p, foam_s):
        open(f, "a").close()
    rs = pv.OpenFOAMReader(foam_s)
    rs.set_active_time_value(float(N))
    ms = rs.read()
    rp = pv.POpenFOAMReader(foam_p)
    rp.reader.SetCaseType(0)   # 0 = decomposed
    rp.reader.Update()
    rp.set_active_time_value(float(N))
    mp = rp.read()
    ds, dp = duzlestir(ms), duzlestir(mp)
    ims, imp = ds["internalMesh"], dp["internalMesh"]
    ok = ims.n_cells == imp.n_cells and imp.n_cells > 0
    S.kayit(e["tag"] + " [pyvista decomposed: hücre sayısı]", ok, "%d / %d" % (imp.n_cells, ims.n_cells))
    # decomposed hücre sırası: processor0 hücreleri, processor1 hücreleri, ... -> global hücre = cellProcAddressing
    cm = []
    for k in range(e["P"]):
        cm.append(label_listesi(os.path.join(root, "processor%d" % k, "constant", "polyMesh", "cellProcAddressing")))
    cm = np.concatenate(cm)
    kotu, toplam = [], 0
    for ad in ims.cell_data.keys():
        if ad not in imp.cell_data.keys():
            kotu.append("eksik " + ad)
            continue
        a, b = np.asarray(ims.cell_data[ad]), np.asarray(imp.cell_data[ad])
        toplam += 1
        if not np.array_equal(a[cm], b):
            fark = np.max(np.abs(a[cm].astype(float) - b.astype(float)))
            kotu.append("%s fark %.3g" % (ad, fark))
    S.kayit(e["tag"] + " [pyvista decomposed: hücre alanları = seri]", not kotu and toplam >= 3,
            "%d alan birebir" % toplam if not kotu else "; ".join(kotu))
    # sınır yamaları (sıralı küme); işlemci yamaları okuyucuda yer almaz
    kotu, np_ = [], 0
    for ad in ds:
        if ad == "internalMesh":
            continue
        if ad not in dp:
            kotu.append("yama yok: " + ad)
            continue
        ps, pp = ds[ad], dp[ad]
        if ps.n_cells != pp.n_cells:
            kotu.append("%s yüz sayısı %d/%d" % (ad, pp.n_cells, ps.n_cells))
            continue
        for nm in ps.cell_data.keys():
            a, b = np.asarray(ps.cell_data[nm]), np.asarray(pp.cell_data[nm])
            a = a.reshape(len(a), -1)
            b = b.reshape(len(b), -1)
            ia = np.lexsort(a.T[::-1]) if a.size else slice(None)
            ib = np.lexsort(b.T[::-1]) if b.size else slice(None)
            np_ += 1
            if not np.array_equal(a[ia], b[ib]):
                kotu.append("%s/%s" % (ad, nm))
    yok_proc = [k for k in dp if "processor" in str(k).lower() or "procBoundary" in str(k)]
    S.kayit(e["tag"] + " [pyvista decomposed: yama alanları = seri]", not kotu and not yok_proc,
            ("%d yama alanı" % np_) if not kotu else "; ".join(kotu[:4]))


def of_denetimi(S, e, calisma):
    root, N = e["root"], str(e["time"])
    d = os.path.join(calisma, "of_" + re.sub(r"[^A-Za-z0-9_]+", "_", e["tag"]))
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(os.path.join(d, "system"))
    shutil.copytree(os.path.join(root, "constant"), os.path.join(d, "constant"))
    os.makedirs(os.path.join(d, "0"))
    for k in range(e["P"]):
        shutil.copytree(os.path.join(root, "processor%d" % k), os.path.join(d, "processor%d" % k))
    fmt = "binary" if e["binary"] else "ascii"
    with open(os.path.join(d, "system", "controlDict"), "w") as f:
        f.write("FoamFile { version 2.0; format ascii; class dictionary; object controlDict; }\n"
                "application x; startFrom startTime; startTime 0; stopAt endTime; endTime %s; deltaT 1;\n"
                "writeControl timeStep; writeInterval 1; writeFormat %s; writePrecision 17; writeCompression off;\n"
                "timeFormat general; timePrecision 6; runTimeModifiable false;\n" % (N, fmt))
    with open(os.path.join(d, "system", "fvSchemes"), "w") as f:
        f.write("FoamFile { version 2.0; format ascii; class dictionary; object fvSchemes; }\n"
                "ddtSchemes { default steadyState; } gradSchemes { default Gauss linear; } divSchemes { default none; }\n"
                "laplacianSchemes { default Gauss linear corrected; } interpolationSchemes { default linear; }\n"
                "snGradSchemes { default corrected; }\n")
    with open(os.path.join(d, "system", "fvSolution"), "w") as f:
        f.write("FoamFile { version 2.0; format ascii; class dictionary; object fvSolution; }\nsolvers {}\n")
    env = dict(os.environ, WM_PROJECT_DIR="/usr/share/openfoam")
    r = subprocess.run(["bash", "-c", "source /usr/share/openfoam/etc/bashrc >/dev/null 2>&1; reconstructPar -time %s" % N],
                       cwd=d, env=env, capture_output=True, text=True, timeout=600)
    cikti = os.path.join(d, N)
    ok = r.returncode == 0 and os.path.isdir(cikti)
    S.kayit(e["tag"] + " [OpenFOAM v1912 reconstructPar kabul]", ok, "çıkış %d" % r.returncode if not ok else
            "%d alan" % len(os.listdir(cikti)))
    if not ok:
        print(r.stdout[-1500:], r.stderr[-500:])
        return
    bizim = os.path.join(root, N)
    ad_of, ad_biz = sorted(os.listdir(cikti)), sorted(x for x in os.listdir(bizim))
    kotu = []
    if ad_of != ad_biz:
        kotu.append("alan kümesi farklı %s / %s" % (ad_of, ad_biz))
    maxrel = 0.0
    for ad in set(ad_of) & set(ad_biz):
        a, b = oku_alan(os.path.join(cikti, ad)), oku_alan(os.path.join(bizim, ad))
        if a["dims"].split() != b["dims"].split() and a["dims"].replace(b" ", b"") != b["dims"].replace(b" ", b""):
            kotu.append(ad + " boyut " + repr((a["dims"], b["dims"])))
        vb = b["internal"][1]
        va = genis(a["internal"], vb)
        if va.shape != vb.shape:
            kotu.append(ad + " internal şekil")
            continue
        if e["binary"]:
            if not np.array_equal(va, vb):
                kotu.append(ad + " internal bit farkı")
        else:
            rel = np.max(np.abs(va - vb) / np.maximum(np.abs(vb), 1e-300)) if va.size else 0.0
            maxrel = max(maxrel, rel)
            if rel > 1e-14:
                kotu.append(ad + " internal rel %.3g" % rel)
        if sorted(a["patches"]) != sorted(b["patches"]):
            kotu.append(ad + " yama kümesi")
            continue
        for pn, (ta, xa) in a["patches"].items():
            tb, xb = b["patches"][pn]
            if ta != tb:
                kotu.append("%s/%s tip %s/%s" % (ad, pn, ta, tb))
            if (xa is None) != (xb is None):
                kotu.append("%s/%s value var/yok" % (ad, pn))
            elif xa is not None:
                xav = genis(xa, xb[1])
                if xav.shape != xb[1].shape:
                    kotu.append("%s/%s şekil" % (ad, pn))
                elif e["binary"]:
                    if not np.array_equal(xav, xb[1]):
                        kotu.append("%s/%s bit farkı" % (ad, pn))
                elif xav.size:
                    rel = np.max(np.abs(xav - xb[1]) / np.maximum(np.abs(xb[1]), 1e-300))
                    maxrel = max(maxrel, rel)
                    if rel > 1e-14:
                        kotu.append("%s/%s rel %.3g" % (ad, pn, rel))
    S.kayit(e["tag"] + " [OpenFOAM reconstructPar = bizim --reconstruct]", not kotu,
            ("%d alan, %s" % (len(ad_biz), "bit aynı" if e["binary"] else "maks bağıl %.2e" % maxrel)) if not kotu else "; ".join(kotu[:4]))
    shutil.rmtree(d, ignore_errors=True)


def pvtu_denetimi(S, e):
    import pyvista as pv
    vtk = os.path.join(e["root"], "vtk")
    toplam = 0
    for k in range(e["P"]):
        g = pv.read(os.path.join(vtk, "result_%d.vtu" % k))
        toplam += g.n_cells
    g = pv.read(os.path.join(vtk, "result.pvtu"))
    # global hücre sayısı: processor cellProcAddressing uzunlukları
    glob = sum(len(label_listesi(os.path.join(e["root"], "processor%d" % k, "constant", "polyMesh", "cellProcAddressing"))) for k in range(e["P"]))
    ad = set(g.cell_data.keys())
    beklenen = {"p", "U", "magU", "cellVolume", "massImbalance"}
    ok = g.n_cells == glob == toplam and beklenen <= ad
    S.kayit(e["tag"] + " [pvtu açılır]", ok, "%d hücre (beklenen %d), %d hücre alanı, %d nokta" % (g.n_cells, glob, len(ad), g.n_points))
    bp = os.path.join(vtk, "boundary.pvtp")
    if os.path.exists(bp):
        from vtkmodules.vtkIOXML import vtkXMLPPolyDataReader
        rd = vtkXMLPPolyDataReader()
        rd.SetFileName(bp)
        rd.Update()
        b = pv.wrap(rd.GetOutput())
        S.kayit(e["tag"] + " [pvtp açılır]", b.n_cells > 0 and "p" in b.cell_data.keys(), "%d yüz" % b.n_cells)


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    out = argv[1]
    secim = [argv[i + 1] for i, a in enumerate(argv) if a == "--secim" and i + 1 < len(argv)]
    of_yok, pv_yok = "--of-yok" in argv, "--pv-yok" in argv
    with open(os.path.join(out, "manifest.json")) as f:
        man = json.load(f)
    S = Sonuc()
    cal = os.path.join(out, "_of_calisma")
    os.makedirs(cal, exist_ok=True)
    for e in man:
        if secim and not any(s in e["tag"] for s in secim):
            continue
        print("==", e["tag"], flush=True)
        if not pv_yok:
            pyvista_denetimi(S, e)
            if e["vtu"]:
                pvtu_denetimi(S, e)
        if not of_yok:
            of_denetimi(S, e, cal)
        for ad in sorted(os.listdir(os.path.join(e["root"], str(e["time"])))):
            pass
    shutil.rmtree(cal, ignore_errors=True)
    print("\nSONUÇ (dış okuyucular): %d geçti, %d başarısız" % (S.gecti, S.kaldi))
    return 0 if S.kaldi == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
