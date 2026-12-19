#!/usr/bin/env python3
"""A0 kanit deneyi (test amacli, uretim degil): bir polyMesher vakasini bir duzlemle iki govdeye boler.

Gmsh/OCC fragment ile kesim; her bolge ayri STEP'e yazilir, yeniden okunup yuz numaralari geometriyle (en yakin nokta)
asil yuzlere eslenir, patch isimleri korunur; kesim yuzu 'arayuz_1' (type patch).  Her bolge icin cfg yazilir:
asil cfg'nin patch / periodic disindaki satirlari aynen, patch satirlari yeni yuz numaralariyla.

Kullanim:
  a0_bolge_bol.py <vaka.cfg> <cikis_dizini> px py pz nx ny nz [--arayuz <yama adi>] [--ek "anahtar deger" ...]
--arayuz: kesim yuzunun yama adi (varsayilan arayuz_1). Uc bolge icin ikinci kesim, ilk kesimin bir bolge cfg'sine
baska bir adla (ornegin arayuz_2) uygulanir; ilk kesimin arayuz yamasi siradan bir yama gibi korunur.
Cikis: bolge1.step bolge2.step bolge1.cfg bolge2.cfg (bolge1: n yonunun ters tarafi), harita.json
"""
import json, math, os, sys
import gmsh

def oku_cfg(path):
    satir, patch, period = [], [], []
    for s in open(path, encoding="utf-8"):
        t = s.split()
        if not t or t[0].startswith('#'):
            continue
        if t[0] == 'patch':
            i = t.index('faces')
            patch.append((t[1], t[3] if t[2] == 'type' else 'wall', [int(x) for x in t[i + 1:]]))
        elif t[0] == 'periodic':
            period.append(s.rstrip('\n'))
        elif t[0] in ('output', 'geometry', 'surfaceLoad', 'surfaceSave'):
            continue
        else:
            satir.append(s.rstrip('\n'))
    return satir, patch, period

def yuz_ornek(tag):
    """yuzun uzerinde bir nokta: parametre araliginin ortasina en yakin noktalar arasindan kutle merkezine en yakini"""
    c = gmsh.model.occ.getCenterOfMass(2, tag)
    p, _ = gmsh.model.getClosestPoint(2, tag, c)
    return list(p)

def main():
    a = sys.argv[1:]
    cfg, out = a[0], a[1]
    P = [float(x) for x in a[2:5]]
    N = [float(x) for x in a[5:8]]
    ek = []
    if '--ek' in a:
        ek = a[a.index('--ek') + 1:]
        a = a[:a.index('--ek')]
    arayuz = 'arayuz_1'
    if '--arayuz' in a:
        arayuz = a[a.index('--arayuz') + 1]
    nn = math.sqrt(sum(x * x for x in N)); N = [x / nn for x in N]
    os.makedirs(out, exist_ok=True)
    base = os.path.dirname(os.path.abspath(cfg))
    geo = None
    for s in open(cfg, encoding="utf-8"):
        t = s.split()
        if t and t[0] == 'geometry':
            geo = os.path.join(base, s.split(None, 1)[1].strip())
    satir, patch, period = oku_cfg(cfg)
    gmsh.initialize(); gmsh.option.setNumber('General.Terminal', 0)
    # asil model: yuz -> patch
    gmsh.model.add('asil')
    gmsh.model.occ.importShapes(geo); gmsh.model.occ.synchronize()
    asilYuz = [t for _, t in gmsh.model.getEntities(2)]
    pyuz = {}
    for nm, ty, fl in patch:
        for f in fl:
            pyuz[f] = (nm, ty)
    xmin, ymin, zmin, xmax, ymax, zmax = gmsh.model.getBoundingBox(-1, -1)
    R = 2.0 * math.dist((xmin, ymin, zmin), (xmax, ymax, zmax))
    def esle(pt):
        gmsh.model.setCurrent('asil')
        best = (1e300, None)
        for f in asilYuz:
            q, _ = gmsh.model.getClosestPoint(2, f, pt)
            d = math.dist(q, pt)
            if d < best[0]: best = (d, f)
        return best
    harita = {}
    for k in (1, 2):
        nm = 'bolge%d' % k
        gmsh.model.add(nm)
        v = gmsh.model.occ.importShapes(geo)
        vols = [x for x in v if x[0] == 3]
        disk = gmsh.model.occ.addDisk(P[0], P[1], P[2], R, R, zAxis=N)
        o, om = gmsh.model.occ.fragment(vols, [(2, disk)])
        gmsh.model.occ.synchronize()
        V = [t for d, t in gmsh.model.getEntities(3)]
        if len(V) != 2:
            raise SystemExit('kesim %d govde verdi (2 bekleniyor)' % len(V))
        def taraf(vt):
            c = gmsh.model.occ.getCenterOfMass(3, vt)
            return sum((c[i] - P[i]) * N[i] for i in range(3))
        V.sort(key=taraf)  # bolge1: negatif taraf
        sil = [(3, V[1 if k == 1 else 0])]
        gmsh.model.occ.remove(sil, recursive=True)
        gmsh.model.occ.synchronize()
        # govdeye ait olmayan disk artiklarini sil
        bnd = set(t for _, t in gmsh.model.getBoundary([(3, V[k - 1])], oriented=False))
        art = [(2, t) for _, t in gmsh.model.getEntities(2) if t not in bnd]
        if art:
            gmsh.model.occ.remove(art, recursive=True); gmsh.model.occ.synchronize()
        sp = os.path.join(out, nm + '.step')
        gmsh.write(sp)
        # yeniden oku: polyMesher'in gorecegi numaralar
        gmsh.model.add(nm + '_oku')
        gmsh.model.occ.importShapes(sp); gmsh.model.occ.synchronize()
        yuz = [t for _, t in gmsh.model.getEntities(2)]
        ornek = {}
        for t in yuz:
            gmsh.model.setCurrent(nm + '_oku')
            ornek[t] = yuz_ornek(t)
        grup = {}
        hk = {}
        for t in yuz:
            pt = ornek[t]
            dpl = abs(sum((pt[i] - P[i]) * N[i] for i in range(3)))
            d, f = esle(pt)
            # duzlem uzerinde ve asil yuzlerin hicbirinde degilse: arayuz
            if dpl < 1e-9 * R and d > 1e-7 * R:
                key = (arayuz, 'patch')
            else:
                if d > 1e-6 * R:
                    raise SystemExit('yuz %d asil yuzlere eslenemedi (d=%g)' % (t, d))
                key = pyuz.get(f, (None, None))
                if key[0] is None:
                    if not any(x.split()[0] == 'defaultPatch' for x in satir):
                        raise SystemExit('asil yuz %d hicbir patch\'te degil' % f)
                    hk[t] = {'asil': f, 'patch': None}  # defaultPatch'e kalir
                    continue
            grup.setdefault(key, []).append(t)
            hk[t] = {'asil': f if key[0] != arayuz else None, 'patch': key[0]}
        harita[nm] = hk
        with open(os.path.join(out, nm + '.cfg'), 'w', encoding='utf-8') as c:
            c.write('# A0 kanit deneyi: tools/a0_bolge_bol.py ile uretildi (%s, duzlem P=%s n=%s)\n' % (os.path.basename(cfg), P, N))
            c.write('geometry %s.step\n' % nm)
            for s in satir:
                c.write(s + '\n')
            for (pn, ty), fl in sorted(grup.items()):
                c.write('patch %s type %s faces %s\n' % (pn, ty, ' '.join(map(str, sorted(fl)))))
            for s in period:
                c.write(s + '\n')
            for s in ek:
                c.write(s.replace('{BOLGE}', nm) + '\n')
            c.write('output openfoam %sCase\n' % nm)
    json.dump(harita, open(os.path.join(out, 'harita.json'), 'w'), indent=1)
    gmsh.finalize()
    print('tamam', out)

if __name__ == '__main__':
    main()
