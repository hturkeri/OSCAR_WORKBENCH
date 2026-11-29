#!/usr/bin/env python3
"""olcekleme.py - polyMesher olcekleme olcumu: hucre sayisina karsi asama suresi, tepe RSS, ms/hucre, KB/hucre.

Vaka seti run/bench/*.cfg (kutu-silindir 35k / 300k / 1M, swirler 255k) tek komutla kosulur; her vaka ayri bir
calisma dizininde (geometri dosyasi oraya baglanir), ayri bir ara surecte (ru_maxrss yalniz o kosuya ait olsun).
Cikti: markdown tablo (stdout, --md ile dosyaya da) + asama paylari + dogrusal TAHMIN satirlari (olculmus degil).

Ornekler:
  tools/olcekleme.py --ikili ./polyMesher                          # kutu 35k, 300k, swirler (1M varsayilan disi)
  tools/olcekleme.py --ikili ./polyMesher --vaka kutu_35k,kutu_300k --is 2 --tekrar 3
  tools/olcekleme.py --ikili ./polyMesher --vaka hepsi --swirler-step /yol/geometry.step --json olc.json
  tools/olcekleme.py --ikili ./polyMesher --vaka kutu_1M --tahmin 5e6,2e7

--vaka: run/bench/ altindaki cfg adlari (virgullu), 'hepsi' (1M dahil) ya da 'varsayilan' (1M haric).
Swirler geometrisi repoda yok: --swirler-step ya da PM_SWIRLER_STEP ortam degiskeni (yoksa vaka atlanir).
--is: PM_THREADS (0: verilmez).  Duvar suresi paylasimli makinede gurultuludur: --tekrar N ile en kucuk alinir;
bellek (tepe RSS) tekrarla degismez, bu yuzden buyuk vakalar icin --tekrar 1 yeterlidir.
Tahmin: ayni aileden (kutu) olculen noktalara en kucuk kareler dogrusu  y = a + b N  (sure ve tepe RSS icin)."""
import argparse, json, os, re, resource, shutil, subprocess, sys, tempfile, time

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BENCH = os.path.join(KOK, 'run', 'bench')
ASAMA = ('SURFACE', 'REGIONS', 'BL', 'TET', 'TETREFINE', 'POLY', 'BLJOIN', 'POLYQUALITY', 'PLANAR', 'CHECK', 'WRITE')
VARSAYILAN = ('kutu_35k', 'kutu_300k', 'swirler_255k')


def kos(ikili, cfg, dizin, isp):
    kod = ("import resource,subprocess,sys,time,json\n"
           "t=time.time()\n"
           "p=subprocess.run(sys.argv[1:3],stdout=open('pm.log','w'),stderr=subprocess.STDOUT)\n"
           "r=resource.getrusage(resource.RUSAGE_CHILDREN)\n"
           "print(json.dumps({'rc':p.returncode,'duvar':time.time()-t,'user':r.ru_utime,'sys':r.ru_stime,'rss':r.ru_maxrss/1024.0}))\n")
    env = dict(os.environ)
    env.pop('PM_THREADS', None)
    if isp: env['PM_THREADS'] = str(isp)
    env['PM_MEM'] = '1'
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
    return r


def geometri(cfg_yol, swirler):
    """cfg'deki geometry dosyasinin gercek yolu (yoksa None)."""
    ad = next((l.split()[1] for l in open(cfg_yol) if l.startswith('geometry ')), None)
    if ad is None: return None
    if ad == 'geometry.step' and swirler: return swirler if os.path.isfile(swirler) else None
    for d in (os.path.dirname(cfg_yol), os.path.join(KOK, 'run', 'accept')):
        if os.path.isfile(os.path.join(d, ad)): return os.path.join(d, ad)
    return None


def dogru(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx else 0.0
    return my - b * mx, b


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--ikili', default=os.path.join(KOK, 'polyMesher'))
    ap.add_argument('--vaka', default='varsayilan')
    ap.add_argument('--is', dest='isp', default='2', help='PM_THREADS (0: verilmez)')
    ap.add_argument('--tekrar', type=int, default=1)
    ap.add_argument('--swirler-step', default=os.environ.get('PM_SWIRLER_STEP'))
    ap.add_argument('--tahmin', default='5e6,2e7', help='dogrusal tahmin hucre sayilari (bos: yok)')
    ap.add_argument('--md', default=None)
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    ikili = os.path.abspath(a.ikili)
    ad = sorted(f[:-4] for f in os.listdir(BENCH) if f.endswith('.cfg'))
    sec = ad if a.vaka == 'hepsi' else [v for v in ad if v in VARSAYILAN] if a.vaka == 'varsayilan' else a.vaka.split(',')
    tmp = tempfile.mkdtemp(prefix='pmolcek_')
    ham, sat = [], []
    bas = '| vaka | hucre | duvar s | CPU s | tepe RSS MB | ms/hucre (duvar) | KB/hucre (tepe) | ' + ' | '.join(ASAMA) + ' |'
    print(bas + '\n|' + '---|' * (7 + len(ASAMA)), flush=True)
    sat += [bas, '|' + '---|' * (7 + len(ASAMA))]
    pay = []
    for v in sec:
        cfg = os.path.join(BENCH, v + '.cfg')
        if not os.path.isfile(cfg): raise SystemExit('vaka yok: ' + cfg)
        g = geometri(cfg, a.swirler_step)
        if not g:
            print('| %s | atlandi: geometri yok (--swirler-step / PM_SWIRLER_STEP) |' % v, flush=True)
            continue
        rs = []
        for k in range(a.tekrar):
            d = os.path.join(tmp, v)
            shutil.rmtree(d, ignore_errors=True)
            os.makedirs(d)
            os.symlink(os.path.abspath(g), os.path.join(d, os.path.basename(next(l.split()[1] for l in open(cfg) if l.startswith('geometry ')))))
            shutil.copy(cfg, os.path.join(d, 'case.cfg'))
            rs.append(kos(ikili, 'case.cfg', d, int(a.isp)))
        r0 = min(rs, key=lambda r: r['user'] + r['sys'])
        n = r0['hucre']
        dv, cpu = min(r['duvar'] for r in rs), min(r['user'] + r['sys'] for r in rs)
        rss = max(r['rss'] for r in rs)
        asama = {s: min(r['asama'][s] for r in rs if s in r['asama']) for s in ASAMA if any(s in r['asama'] for r in rs)}
        s = '| %s | %d | %.1f | %.1f | %.0f | %.3f | %.2f | %s |' % (
            v, n, dv, cpu, rss, dv * 1000.0 / n if n else 0, rss * 1024.0 / n if n else 0,
            ' | '.join('%.2f' % asama[x] if x in asama else '-' for x in ASAMA))
        sat.append(s); print(s, flush=True)
        tp = max((p for _, p in r0['bellek'].values()), default=0)
        ham.append({'vaka': v, 'hucre': n, 'duvar': dv, 'cpu': cpu, 'tepe_rss_mb': rss, 'tepe_mem_satiri_mb': tp,
                    'asama': asama, 'bellek': r0['bellek'], 'rc': [r['rc'] for r in rs], 'is': int(a.isp), 'tekrar': a.tekrar})
        shutil.rmtree(os.path.join(tmp, v), ignore_errors=True)
    shutil.rmtree(tmp, ignore_errors=True)
    # asama paylari (toplam asama suresine gore, %)
    if ham:
        ph = '\n| vaka | ' + ' | '.join(ASAMA) + ' |\n|' + '---|' * (1 + len(ASAMA))
        sat.append(ph); print(ph)
        for h in ham:
            tot = sum(h['asama'].values())
            l = '| %s | %s |' % (h['vaka'], ' | '.join('%.1f %%' % (100 * h['asama'][x] / tot) if x in h['asama'] else '-' for x in ASAMA))
            sat.append(l); print(l)
    # dogrusal tahmin (kutu ailesi)
    fam = [h for h in ham if h['vaka'].startswith('kutu')]
    if len(fam) >= 2 and a.tahmin:
        xs = [h['hucre'] for h in fam]
        aS, bS = dogru(xs, [h['duvar'] for h in fam])
        aM, bM = dogru(xs, [h['tepe_rss_mb'] for h in fam])
        t = '\n| TAHMIN (olculmedi; %d kutu noktasina dogrusal) | hucre | duvar s | tepe RSS GB | KB/hucre |\n|---|---|---|---|---|' % len(fam)
        sat.append(t); print(t)
        for q in a.tahmin.split(','):
            n = float(q)
            l = '| tahmin | %.0f | %.0f | %.1f | %.2f |' % (n, aS + bS * n, (aM + bM * n) / 1024.0, (aM + bM * n) * 1024.0 / n)
            sat.append(l); print(l)
            ham.append({'tahmin': True, 'hucre': n, 'duvar': aS + bS * n, 'tepe_rss_mb': aM + bM * n})
    if a.md: open(a.md, 'w').write('\n'.join(sat) + '\n')
    if a.json: json.dump(ham, open(a.json, 'w'), indent=1)


sys.exit(main())
