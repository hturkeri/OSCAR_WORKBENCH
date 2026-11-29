#!/usr/bin/env python3
"""perf_bellek.py - polyMesher performans / bellek olcumu ve referans ikiliyle bayt-ozdeslik denetimi.

Her durum (cfg + varyant) icin iki ikiliyi ayri calisma dizinlerinde kosturur, yazilan ag ve kayit dosyalarini bayt
bayt karsilastirir (points, faces, owner, neighbour, boundary, *.msh, bl_kayit.json, kap_arayuz.csv,
duzlem_parcalar.json), logun sure disindaki satirlarini karsilastirir ve asama surelerini, CPU (user+sys), duvar
suresini ve tepe RSS degerini tablolar.

Ornekler:
  tools/perf_bellek.py --ref ./polyMesher_ref --yeni ./polyMesher --durum kutu --durum new3ar --is 1,2,4 --tekrar 3
  tools/perf_bellek.py --yeni ./polyMesher --durum kutu --varyantlar          # varsayilan disi ayarlar (ozdeslik)
  tools/perf_bellek.py --yeni ./polyMesher_serial --durum kutu --is 0         # seri derleme (PM_THREADS verilmez)
  tools/perf_bellek.py --yeni ./polyMesher --durum ozel:run/periodic/a30.cfg

--durum adlari: kutu, new3ar, new4, sec, buyuk, ya da ozel:<cfg yolu> (cfg'nin dizininden kosulur).
--is: PM_THREADS degerleri (0 = ortam degiskeni verilmez).  Referans her durum icin bir kez (ilk is degeriyle)
kosulur: ag is parcacigi sayisindan bagimsiz oldugundan butun yeni kosular ayni referansla karsilastirilir.
Olcum notu: makine paylasimliysa duvar suresi gurultuludur; CPU suresi ve en kucuk deger daha guvenilirdir.
Tepe RSS: cocuk surecin ru_maxrss degeri (her kosu ayri bir ara surecte olculur)."""
import argparse, filecmp, json, os, re, resource, shutil, subprocess, sys, tempfile, time

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DURUM = {'kutu': 'run/kutu.cfg', 'new3ar': 'run/new3ar.cfg', 'new4': 'run/new4.cfg', 'sec': 'run/sec.cfg', 'buyuk': 'run/buyuk.cfg'}
# varsayilan disi ayarlar: (ad, silinecek anahtarlar, eklenecek satirlar)
VARYANT = [
    ('legacy', [], ['layerMethod legacy']),
    ('katmansiz', ['layers'], []),
    ('capSeed_off', [], ['capSeed off']),
    ('capSeedLayers2', [], ['capSeedLayers 2']),
    ('sizeSources_cap', [], ['sizeSources cap', 'capStart on']),
    ('sizeGrowth_graph', [], ['sizeGrowth graph']),
    ('faceSizing_local', [], ['faceSizing local', 'surfaceGrowth 1.2']),
    ('featureEdges_wall', [], ['featureEdges wall', 'surfaceImprove on']),
    ('boi', [], ['boi {boi}']),
    ('maxCellSize', [], ['maxCellSize {mcs}']),
    ('renumber_off', [], ['renumber off']),
    ('tet_delaunay', [], ['tetAlgorithm delaunay']),
    ('blRecord_off', [], ['blRecord off']),
    ('keepStages', [], ['keepStages bl tet']),
]
DOSYA = ('points', 'faces', 'owner', 'neighbour', 'boundary', 'bl_kayit.json', 'kap_arayuz.csv', 'duzlem_parcalar.json')
ASAMA = ('SURFACE', 'REGIONS', 'BL', 'TET', 'TETREFINE', 'POLY', 'BLJOIN', 'POLYQUALITY', 'PLANAR', 'CHECK', 'WRITE')


def kos(ikili, cfg, dizin, isp, env_ek=None):
    """Bir kosu; ara surecte olculur ki ru_maxrss yalniz bu kosuya ait olsun."""
    kod = ("import resource,subprocess,sys,time,json\n"
           "t=time.time()\n"
           "p=subprocess.run(sys.argv[1:3],stdout=open('pm.log','w'),stderr=subprocess.STDOUT)\n"
           "r=resource.getrusage(resource.RUSAGE_CHILDREN)\n"
           "print(json.dumps({'rc':p.returncode,'duvar':time.time()-t,'user':r.ru_utime,'sys':r.ru_stime,'rss':r.ru_maxrss/1024.0}))\n")
    env = dict(os.environ)
    env.pop('PM_THREADS', None)
    if isp: env['PM_THREADS'] = str(isp)
    env['PM_MEM'] = '1'
    if env_ek: env.update(env_ek)
    out = subprocess.run([sys.executable, '-c', kod, ikili, cfg], cwd=dizin, env=env, capture_output=True, text=True)
    try:
        r = json.loads(out.stdout.strip().splitlines()[-1])
    except Exception:
        raise SystemExit('kosu basarisiz: %s %s\n%s' % (ikili, cfg, out.stderr))
    log = open(os.path.join(dizin, 'pm.log'), errors='replace').read()
    r['asama'] = {m.group(1): float(m.group(2)) for m in re.finditer(r'^\[STAGE\] (\w+) end ([\d.]+)s', log, re.M)}
    r['bellek'] = {m.group(1): (float(m.group(2)), float(m.group(3))) for m in re.finditer(r'^\[MEM\] stage=(\w+) rss=([\d.]+) tepe=([\d.]+)', log, re.M)}
    m = re.search(r'points (\d+)\s+faces (\d+).*cells (\d+)', log)
    r['hucre'] = int(m.group(3)) if m else 0
    r['log'] = log
    return r


def log_cekirdek(log):
    """Logun sure / bellek disindaki icerigi (sonuc sayilari): karsilastirma icin."""
    out = []
    for l in log.splitlines():
        if l.startswith('[MEM]') or l.startswith('  time ') or l.startswith('Info') or l.startswith('Warning'): continue
        l = re.sub(r'^(\[STAGE\] \w+ end) [\d.]+s', r'\1', l)
        l = re.sub(r'\s+\d+\.\d+s\s*$', '', l)                 # satir sonundaki gecen sure
        l = re.sub(r'\(\d+\.\d+s\)\s*$', '', l)                # RESULT ... (12.3s)
        l = re.sub(r'\b(sure\w*)=\d+(\.\d+)?s?\b', r'\1=', l)        # sure=, sure_tasiyici_s= ... (olculen sureler)
        out.append(l)
    return out


def dosyalar(dizin):
    r = {}
    for kok, _, fs in os.walk(dizin):
        for f in fs:
            if f in DOSYA or f.endswith('.msh') or f.endswith('.vtk') or f.endswith('_bl_kayit.json') or f.endswith('_kap_arayuz.csv') or f.endswith('_duzlem_parcalar.json'):
                r[os.path.relpath(os.path.join(kok, f), dizin)] = os.path.join(kok, f)
    return r


def karsilastir(dref, dyeni, lref, lyeni):
    a, b = dosyalar(dref), dosyalar(dyeni)
    fark = [k for k in sorted(set(a) | set(b)) if k not in a or k not in b or not filecmp.cmp(a[k], b[k], shallow=False)]
    ca, cb = log_cekirdek(lref), log_cekirdek(lyeni)
    lf = [(x, y) for x, y in zip(ca, cb) if x != y]
    if len(ca) != len(cb): lf.append(('<satir sayisi %d>' % len(ca), '<satir sayisi %d>' % len(cb)))
    return len(a), fark, lf


def hazirla(cfg_yol, varyant, tmp, ad):
    """Calisma dizini: cfg'nin dizinindeki girdiler (step, tr ...) baglanir, cfg (varyantli) yazilir."""
    src = os.path.dirname(os.path.abspath(cfg_yol))
    d = os.path.join(tmp, ad)
    os.makedirs(d)
    for f in os.listdir(src):
        p = os.path.join(src, f)
        if os.path.isfile(p) and not f.endswith('.cfg') and not f.endswith('.msh') and not f.endswith('.png'): os.symlink(p, os.path.join(d, f))
    satir = open(cfg_yol).read().splitlines()
    if varyant:
        _, sil, ekle = varyant
        satir = [l for l in satir if not (l.split() and l.split()[0] in sil)]
        cik = [i for i, l in enumerate(satir) if l.startswith('output')]
        satir[cik[0] if cik else len(satir):cik[0] if cik else len(satir)] = ekle
    open(os.path.join(d, 'case.cfg'), 'w').write('\n'.join(satir) + '\n')
    return d


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--ref', default=os.path.join(KOK, 'polyMesher_ref'))
    ap.add_argument('--yeni', default=os.path.join(KOK, 'polyMesher'))
    ap.add_argument('--durum', action='append', default=[])
    ap.add_argument('--is', dest='isp', default='2', help='PM_THREADS listesi, or. 1,2,4 (0: verilmez)')
    ap.add_argument('--tekrar', type=int, default=1, help='zaman olcumu tekrar sayisi (en kucuk ve yayilim raporlanir)')
    ap.add_argument('--varyantlar', nargs='?', const='hepsi', default=None, help='varsayilan disi ayarlar (hepsi ya da virgullu adlar)')
    ap.add_argument('--boi', default=None, help="boi varyantinin kutusu: 'x0 y0 z0 x1 y1 z1 boyut'")
    ap.add_argument('--mcs', default=None, help='maxCellSize varyantinin degeri')
    ap.add_argument('--ref-tekrar', type=int, default=None, help='referansin tekrar sayisi (varsayilan: --tekrar)')
    ap.add_argument('--md', default=None, help='tablo bu dosyaya da yazilir (markdown)')
    ap.add_argument('--json', default=None, help='ham olcumler')
    ap.add_argument('--tmp', default=None)
    a = ap.parse_args()
    ref, yeni = os.path.abspath(a.ref), os.path.abspath(a.yeni)
    isl = [int(x) for x in a.isp.split(',')]
    tmp = a.tmp or tempfile.mkdtemp(prefix='pmperf_')
    os.makedirs(tmp, exist_ok=True)
    satirlar, ham, hata = [], [], 0
    bas = '| durum | ikili | is | hucre | ozdes | duvar s (min / maks) | CPU s (min) | tepe RSS MB | MB / bin hucre | ' + ' | '.join(ASAMA) + ' |'
    satirlar += [bas, '|' + '---|' * (9 + len(ASAMA))]
    print(bas, flush=True)
    for dn in a.durum or ['kutu']:
        cfg = dn[5:] if dn.startswith('ozel:') else os.path.join(KOK, DURUM[dn])
        vl = [None]
        if a.varyantlar:
            sec = None if a.varyantlar == 'hepsi' else a.varyantlar.split(',')
            vl = [v for v in VARYANT if sec is None or v[0] in sec]
        for v in vl:
            if v:
                ek = [e.format(boi=a.boi or '', mcs=a.mcs or '') for e in v[2]]
                if (v[0] == 'boi' and not a.boi) or (v[0] == 'maxCellSize' and not a.mcs): continue
                v = (v[0], v[1], ek)
            ad = os.path.basename(cfg)[:-4] + ('+' + v[0] if v else '')

            def olc(ikili, etiket, isp, n):
                rs = []
                for k in range(n):
                    d = os.path.join(tmp, '%s_%s_%d' % (ad, etiket, isp))
                    shutil.rmtree(d, ignore_errors=True)
                    d = hazirla(cfg, v, tmp, '%s_%s_%d' % (ad, etiket, isp))
                    rs.append(kos(ikili, 'case.cfg', d, isp))
                return d, rs

            def satir(etiket, isp, rs, ozdes):
                r0 = min(rs, key=lambda r: r['user'] + r['sys'])
                dv = [r['duvar'] for r in rs]
                cpu = [r['user'] + r['sys'] for r in rs]
                rss = max(r['rss'] for r in rs)
                asama = ' | '.join('%.2f' % min(r['asama'].get(s, 0) for r in rs) if any(s in r['asama'] for r in rs) else '-' for s in ASAMA)
                s = '| %s | %s | %d | %d | %s | %.1f / %.1f | %.1f | %.0f | %s | %s |' % (
                    ad, etiket, isp, r0['hucre'], ozdes, min(dv), max(dv), min(cpu), rss, '%.2f' % (rss / (r0['hucre'] / 1000.0)) if r0['hucre'] else '-', asama)
                satirlar.append(s)
                print(s, flush=True)
                ham.append({'durum': ad, 'ikili': etiket, 'is': isp, 'hucre': r0['hucre'], 'ozdes': ozdes, 'duvar': dv, 'cpu': cpu, 'rss': [r['rss'] for r in rs],
                            'asama': [r['asama'] for r in rs], 'bellek': rs[0]['bellek'], 'rc': [r['rc'] for r in rs]})

            dref, rref = olc(ref, 'ref', isl[0], a.ref_tekrar if a.ref_tekrar is not None else a.tekrar)
            satir('ref', isl[0], rref, '-')
            for isp in isl:
                dy, ry = olc(yeni, 'yeni', isp, a.tekrar)
                nd, fark, lf = karsilastir(dref, dy, rref[-1]['log'], ry[-1]['log'])
                rcok = all(r['rc'] == rref[-1]['rc'] for r in ry)
                ok = not fark and not lf and rcok and nd > 0
                hata += not ok
                satir('yeni', isp, ry, 'EVET (%d dosya)' % nd if ok else 'HAYIR')
                if not ok:
                    print('   FARK dosyalar: %s rc: %s/%s' % (fark, [r['rc'] for r in ry], rref[-1]['rc']), flush=True)
                    for x, y in lf[:6]: print('   LOG ref : %s\n   LOG yeni: %s' % (x[:300], y[:300]), flush=True)
                shutil.rmtree(dy, ignore_errors=True)
            shutil.rmtree(dref, ignore_errors=True)
    if a.md: open(a.md, 'w').write('\n'.join(satirlar) + '\n')
    if a.json: json.dump(ham, open(a.json, 'w'), indent=1)
    if not a.tmp: shutil.rmtree(tmp, ignore_errors=True)
    print('SONUC: %s' % ('butun kosular referansla bayt-ozdes' if not hata else '%d kosu FARKLI' % hata))
    return 1 if hata else 0


sys.exit(main())
