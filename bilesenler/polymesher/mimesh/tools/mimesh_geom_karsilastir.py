#!/usr/bin/env python3
"""MiMesh geometri cekirdegini (mimesh/mm_geom.hpp) Gmsh ile karsilastirir (MiMesh Faz 1 kapisi).

Kullanim: python3 mimesh/tools/mimesh_geom_karsilastir.py <mm_geom_dump ikilisi> model1.step [model2.step ...]
Gerekenler: pip install gmsh==5.0.0 (Gmsh tarafi yalniz bu karsilastirmada kullanilir; 4.15.2 ile de calisir).

Karsilastirilanlar, her varlik icin: numara ve sayi (her boyutta), tur adi, ad, yukari/asagi komsuluklar, yonlu sinir,
sinir kutusu, kutle ve agirlik merkezi, parametre araligi; tum modelin sinir kutusu, birlesik ve ozyinelemeli sinir; her
yuzey ve egride 3 ornek noktanin izdusumu, parametresi, parametreden konum, egrilik, birinci turev ve (yuzeyde) normal;
her yuzun her sinir egrisinin 3 noktasinin ve koselerinin yuzey parametreleri (Faz 2; dikiste which 0 / 1 ayri ayri).
Topoloji tam esit olmali; sayilar goreli toleransla (varsayilan 1e-9, egrilik 1e-6) karsilastirilir.
Cikis kodu: 0 hepsi esit, 1 fark var.
"""
import json, math, os, subprocess, sys, tempfile

import gmsh

GMSH_MAJOR = int(gmsh.__version__.split(".")[0])
TOL = 1e-9
TOL_CURV = 1e-6


def gmsh_dump(step, samples_path):
    gmsh.initialize()
    gmsh.option.setNumber("General.Terminal", 0)
    try:
        gmsh.model.occ.importShapes(step)
        gmsh.model.occ.synchronize()
        ents, samples = [], []
        for d in (3, 2, 1, 0):
            for _, t in gmsh.model.getEntities(d):
                up, dn = gmsh.model.getAdjacencies(d, t)
                bnd = [x[1] for x in gmsh.model.getBoundary([(d, t)], False, True, False)] if d > 0 else []
                mc = []
                if d > 0:
                    mc = [gmsh.model.occ.getMass(d, t)] + list(gmsh.model.occ.getCenterOfMass(d, t))
                lo, hi = gmsh.model.getParametrizationBounds(d, t) if d in (1, 2) else ([], [])
                ents.append(dict(dim=d, tag=t, type=gmsh.model.getType(d, t), name=gmsh.model.getEntityName(d, t),
                                 up=[int(x) for x in up], dn=[int(x) for x in dn], bnd=[int(x) for x in bnd],
                                 bb=list(gmsh.model.getBoundingBox(d, t)), mc=mc, pmin=list(lo), pmax=list(hi)))
                if d in (1, 2):
                    bb = gmsh.model.getBoundingBox(d, t)
                    c = mc[1:]
                    h = max(bb[3] - bb[0], bb[4] - bb[1], bb[5] - bb[2], 1e-9)
                    for k, off in enumerate(((0.07, 0.03, 0.05), (-0.11, 0.13, -0.02), (0.02, -0.09, 0.17))):
                        p = [c[i] + off[i] * h for i in range(3)]
                        samples.append((d, t, p))
        allbb = list(gmsh.model.getBoundingBox(-1, -1))
        v = gmsh.model.getEntities(3)
        comb = [x[1] for x in gmsh.model.getBoundary(v, True, False, False)]
        rec = [x[1] for x in gmsh.model.getBoundary(v, True, False, True)]
        out, kept = [], []
        for d, t, p in samples:
            try:
                cp, par = gmsh.model.getClosestPoint(d, t, p)
                par = list(par)
                val = list(gmsh.model.getValue(d, t, par))
                cu = list(gmsh.model.getCurvature(d, t, par))
            except Exception:  # dejenere kenar (3B egrisi yok) ya da Gmsh'in degerlendiremedigi parametre: ornek atlanir
                continue
            kept.append((d, t, p))
            r = dict(dim=d, tag=t, cp=list(cp), par=par, val=val, curv=cu)
            if d == 2:
                kmax, kmin, dmax, dmin = gmsh.model.getPrincipalCurvatures(t, par)
                r.update(kmax=list(kmax), kmin=list(kmin), dmax=list(dmax), dmin=list(dmin))
            out.append(r)
        with open(samples_path, "w") as f:
            for d, t, p in kept:
                f.write("%d %d %.17g %.17g %.17g\n" % (d, t, *p))
        return dict(entities=ents, allbb=allbb, combined=comb, recursive=rec, samples=out)
    finally:
        gmsh.finalize()


def close(a, b, tol, scale):
    return abs(a - b) <= tol * max(scale, abs(a), abs(b), 1e-300)


def bnd_equal(k, gb, m, me):
    """Yonlu sinir esit mi. MiMesh, Gmsh 4.15 kuralini korur (mm_surfmesh.hpp buna gore yazildi): hacmin yuzleri hacme gore
    isaretli, yuzun egrileri CAD yuzunun kendi yonune (FORWARD) gore. Gmsh 5.0 kurali degistirdi (olculdu, 5.0.0): hacmin
    yuzleri isaretsiz doner; yuzun egrileri yuzun hacimdeki yonune gore doner, yani hacminde ters (REVERSED) duran yuzde
    4.15 listesinin tum isaretleri cevrilmis halidir. Sira ve goreli isaretler iki kuralda da ayni olmalidir."""
    mb = m["bnd"]
    if GMSH_MAJOR < 5 or k[0] != 2 and k[0] != 3:
        return gb == mb
    if k[0] == 3:
        return gb == [abs(x) for x in mb]
    signs = set()
    for v in m["up"]:
        for x in me.get((3, v), {}).get("bnd", []):
            if abs(x) == k[1]:
                signs.add(x > 0)
    neg = [-x for x in mb]
    if signs == {True}:
        return gb == mb
    if signs == {False}:
        return gb == neg
    return gb in (mb, neg)  # iki hacmin paylastigi ya da hacimsiz yuz: yon iki hacimde farkli


def compare(step, dump_bin):
    with tempfile.TemporaryDirectory() as tmp:
        sp = os.path.join(tmp, "ornekler.txt")
        G = gmsh_dump(step, sp)
        S = [list(map(float, l.split()[2:])) for l in open(sp)]
        r = subprocess.run([dump_bin, step, sp], capture_output=True, text=True)
        if r.returncode != 0:
            return ["MiMesh dokumu basarisiz: " + r.stderr.strip()], {}, 0, 0
        M = json.loads(r.stdout)
    # egrilikler MiMesh'in parametresinde Gmsh ile de hesaplanir (Gmsh'in egri izdusumu parametre dondurmeyebilir)
    gmsh.initialize()
    gmsh.option.setNumber("General.Terminal", 0)
    try:
        gmsh.model.occ.importShapes(step)
        gmsh.model.occ.synchronize()
        for g, m in zip(G["samples"], M["samples"]):
            d, t = g["dim"], g["tag"]
            g["curv"] = list(gmsh.model.getCurvature(d, t, m["par"]))
            g["der"] = list(gmsh.model.getDerivative(d, t, m["par"]))
            if d == 2:
                kmax, kmin, dmax, dmin = gmsh.model.getPrincipalCurvatures(t, m["par"])
                g.update(kmax=list(kmax), kmin=list(kmin), dmax=list(dmax), dmin=list(dmin))
                g["nrm"] = list(gmsh.model.getNormal(t, m["par"]))
        # Faz 2: egri / kose -> yuzey parametreleri, MiMesh'in sordugu her durum icin Gmsh'e de sorulur
        G["reparam"] = []
        for r in M.get("reparam", []):
            try:
                uv = list(gmsh.model.reparametrizeOnSurface(r["dim"], r["tag"], r["t"], r["f"], r["which"]))
            except Exception:
                uv = None
            lo, hi = gmsh.model.getParametrizationBounds(2, r["f"])
            same = None
            if uv is not None and r["dim"] == 0 and len(r["uv"]) == 2:  # dikis kosesi: iki gecerli (u, v), ayni nokta
                same = math.dist(gmsh.model.getValue(2, r["f"], uv), gmsh.model.getValue(2, r["f"], r["uv"]))
            G["reparam"].append(dict(uv=uv, scale=max(hi[0] - lo[0], hi[1] - lo[1]), same=same))
    finally:
        gmsh.finalize()
    errs = []
    loose = [0]
    bb = G["allbb"]
    diag = math.dist(bb[:3], bb[3:])
    ge = {(e["dim"], e["tag"]): e for e in G["entities"]}
    me = {(e["dim"], e["tag"]): e for e in M["entities"]}
    for d in range(4):
        gn = sorted(t for (dd, t) in ge if dd == d)
        mn = sorted(t for (dd, t) in me if dd == d)
        if gn != mn:
            errs.append("boyut %d: Gmsh %d varlik, MiMesh %d" % (d, len(gn), len(mn)))
    for k, g in ge.items():
        m = me.get(k)
        if m is None:
            continue
        for f in ("type", "name", "up", "dn"):
            if g[f] != m[f]:
                errs.append("%s %s: Gmsh %r, MiMesh %r" % (k, f, g[f], m[f]))
        if not bnd_equal(k, g["bnd"], m, me):
            errs.append("%s bnd: Gmsh %r, MiMesh %r" % (k, g["bnd"], m["bnd"]))
        for f, sc in (("bb", diag), ("pmin", diag), ("pmax", diag)):
            if len(g[f]) != len(m[f]) or not all(close(a, b, TOL, sc) for a, b in zip(g[f], m[f])):
                # OCCT'nin yuzey kutusu siki degildir ve surume baglidir: Gmsh 5.0 (OCCT 8) simit yamasinda 7.x'ten farkli,
                # yine gevsek bir kutu verir (enjektor_09DB01 yuz 5: gercek yaricap 0.270, kutular 0.345 ve 0.347).
                # Kutunun en buyuk kenarinin %1'ine kadar fark sayilir, hata degildir.
                ext = max([g[f][i + 3] - g[f][i] for i in range(3)]) if f == "bb" and len(g[f]) == 6 else 0.0
                if GMSH_MAJOR >= 5 and k[0] == 2 and ext > 0 and len(m[f]) == 6 and all(abs(a - b) <= 0.01 * ext for a, b in zip(g[f], m[f])):
                    loose[0] += 1
                    continue
                errs.append("%s %s: Gmsh %r, MiMesh %r" % (k, f, g[f], m[f]))
        if g["mc"]:
            msc = diag ** k[0]
            ok = close(g["mc"][0], m["mc"][0], TOL, msc) and all(close(a, b, TOL, diag) for a, b in zip(g["mc"][1:], m["mc"][1:]))
            if not ok:
                errs.append("%s kutle/merkez: Gmsh %r, MiMesh %r" % (k, g["mc"], m["mc"]))
    if not all(close(a, b, TOL, diag) for a, b in zip(G["allbb"], M["allbb"])):
        errs.append("model sinir kutusu: Gmsh %r, MiMesh %r" % (G["allbb"], M["allbb"]))
    for f in ("combined", "recursive"):
        if G[f] != M[f]:
            errs.append("%s sinir: Gmsh %r, MiMesh %r" % (f, G[f], M[f]))
    nearer = 0
    pts = S
    for (g, m), p in zip(zip(G["samples"], M["samples"]), pts):
        k = (g["dim"], g["tag"])
        if not all(close(a, b, 1e-7, diag) for a, b in zip(g["cp"], m["cp"])):
            # Gmsh bazen yerel bir en yakin noktada kalir: MiMesh'in noktasi en az onun kadar yakinsa kabul edilir
            dg, dm = math.dist(p, g["cp"]), math.dist(p, m["cp"])
            if dm <= dg + 1e-9 * diag:
                nearer += 1
            else:
                errs.append("%s izdusum: Gmsh %r (uzaklik %.6g), MiMesh %r (uzaklik %.6g)" % (k, g["cp"], dg, m["cp"], dm))
        # konum(parametre) MiMesh'in kendi izdusumuyle tutarli olmali (Gmsh'in getValue'su egrilerde bazen bos deger dondurur)
        if not all(close(a, b, 1e-9, diag) for a, b in zip(m["cp"], m["val"])):
            errs.append("%s parametreden konum: izdusum %r, konum %r" % (k, m["cp"], m["val"]))
        csc = 1.0 / diag
        for f in ("curv", "kmax", "kmin"):
            if f in g and not all(close(a, b, TOL_CURV, csc) for a, b in zip(g[f], m[f])):
                errs.append("%s %s: Gmsh %r, MiMesh %r" % (k, f, g[f], m[f]))
        dsc = max([abs(x) for x in g["der"]] + [1e-300])
        if len(g["der"]) != len(m["der"]) or not all(close(a, b, TOL, dsc) for a, b in zip(g["der"], m["der"])):
            errs.append("%s turev: Gmsh %r, MiMesh %r" % (k, g["der"], m["der"]))
        if "nrm" in g and (len(g["nrm"]) != len(m["nrm"]) or not all(close(a, b, TOL, 1.0) for a, b in zip(g["nrm"], m["nrm"]))):
            errs.append("%s normal: Gmsh %r, MiMesh %r" % (k, g["nrm"], m["nrm"]))
    for g, m in zip(G["reparam"], M.get("reparam", [])):
        if g["uv"] is None:
            continue
        k = "yuz %d %s %d which %d" % (m["f"], "egri" if m["dim"] == 1 else "kose", m["tag"], m["which"])
        if len(g["uv"]) != len(m["uv"]) or not all(close(a, b, TOL, g["scale"]) for a, b in zip(g["uv"], m["uv"])):
            if g["same"] is not None and g["same"] <= 1e-9 * diag:
                continue
            errs.append("%s uv: Gmsh %r, MiMesh %r" % (k, g["uv"], m["uv"]))
    return errs, M.get("facenames", {}), nearer, loose[0]


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    dump_bin, files = sys.argv[1], sys.argv[2:]
    bad = 0
    for f in files:
        errs, names, nearer, loose = compare(f, dump_bin)
        tag = "ESIT" if not errs else "FARK (%d)" % len(errs)
        extra = " | STEP yuz adlari: %d" % len(names) if names else ""
        extra += " | %d izdusumde MiMesh Gmsh'ten yakin" % nearer if nearer else ""
        extra += " | %d yuzde gevsek kutu OCCT surumune gore farkli" % loose if loose else ""
        print("%-45s %s%s" % (os.path.basename(f), tag, extra))
        for e in errs[:12]:
            print("    " + e)
        bad += bool(errs)
    print("%d / %d model esit" % (len(files) - bad, len(files)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
