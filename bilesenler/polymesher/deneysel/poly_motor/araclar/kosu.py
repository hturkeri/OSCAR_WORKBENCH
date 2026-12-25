#!/usr/bin/env python3
"""kosu.py - deneysel poly motor olcumleri: ayni vaka x ikili x is parcacigi x tekrar.

Her kosu ayri dizinde. Kaydedilen: duvar/CPU, tepe RSS, asama sureleri, hucre/yuz, polyMesh SHA-1, native kalite
(polyMesher CHECK), istege bagli OpenFOAM checkMesh (-allGeometry -allTopology) ve hucre basina ek olcutler (metrik.py).
  kosu.py --ikili ad=yol [--ikili ad2=yol2] --vaka kutu_300k,sektor --is 1,2,4 --tekrar 3 --json ham.json [--cm] [--env K=V] [--sakla D]
--ikili ad=yol@K=V@K2=V2 : o ikiliye ozel ortam degiskenleri (ayni ikilinin varyantlari)."""
import argparse, glob, hashlib, json, os, re, shutil, statistics, subprocess, sys, tempfile
BU = os.path.dirname(os.path.abspath(__file__)); KOK = os.path.abspath(os.path.join(BU, '..', '..', '..'))
sys.path.insert(0, BU)
ACC = os.path.join(KOK, 'run', 'accept')
AERO = os.environ.get('PM_PERF_VERI', '/mnt/project-files/aerojet_swirl/geometri')
VAKA = {  # ad: (cfg, degisen satirlar, mesher)
 'kup':          (ACC+'/kutu_bl_yok.cfg', [], 'mimesh'),
 'kutu_bl':      (ACC+'/kutu_silindir.cfg', [], 'mimesh'),
 'boru_bl':      (ACC+'/boru.cfg', [], 'mimesh'),
 'aralik_bl':    (ACC+'/aralik_1x.cfg', [], 'mimesh'),
 'plaka_bl':     (ACC+'/ince_plaka.cfg', [], 'mimesh'),
 'basamak_bl':   (ACC+'/basamak.cfg', [], 'mimesh'),
 'kama_bl':      (ACC+'/keskin_kama.cfg', [], 'mimesh'),
 'sektor_bl':    (KOK+'/ornek/sektor.cfg', [], 'mimesh'),
 'kutu_300k':    (ACC+'/kutu_silindir.cfg', ['minSize 0.25','maxSize 0.5'], 'mimesh'),
 'aerojet_kaba': (AERO+'/temel.cfg', ['minSize 1.0','maxSize 5'], 'mimesh'),
 'aerojet':      (AERO+'/temel.cfg', [], 'mimesh'),
 'aerojet_bl':   (AERO+'/temel.cfg', ['layers n 3 growth 1.2 transition 0.272 patches swirler wall'], 'mimesh'),
}
COK = ('patch', 'layers', 'faceSize', 'boi', 'periodic', 'output')
KOD = ("import resource,subprocess,sys,time,json\nt=time.time()\n"
       "p=subprocess.run(sys.argv[1:3],stdout=open('pm.log','w'),stderr=subprocess.STDOUT)\n"
       "r=resource.getrusage(resource.RUSAGE_CHILDREN)\n"
       "print(json.dumps({'rc':p.returncode,'duvar':time.time()-t,'cpu':r.ru_utime+r.ru_stime,'rss':r.ru_maxrss/1024.0}))\n")

def hazirla(ad, dizin, ekle=(), mesher=None):
    cfg, deg, ms = VAKA[ad]
    satir = list(deg) + list(ekle) + ['mesher ' + (mesher or ms)]
    tek = {s.split()[0]: s for s in satir if s.split()[0] not in COK}
    out = []
    for l in open(cfg, encoding='utf-8', errors='replace').read().replace('\r', '').splitlines():
        k = l.split()[0] if l.split() else ''
        if k == 'geometry':
            g = l.split(None, 1)[1].strip()
            if not os.path.exists(os.path.join(dizin, g)): os.symlink(os.path.join(os.path.dirname(cfg), g), os.path.join(dizin, g))
        if k in tek or (k == 'output' and 'fluent' in l): continue
        out.append(l)
    open(os.path.join(dizin, 'vaka.cfg'), 'w').write('\n'.join(out + list(tek.values()) + [s for s in satir if s.split()[0] in COK]) + '\n')

def polymesh(dizin):
    a = [p for p in glob.glob(dizin + '/**/constant/polyMesh', recursive=True)]
    return a[0] if a else None

def checkmesh(case):
    o = subprocess.run(['bash', os.path.join(KOK, 'tools', 'checkmesh.sh'), case], capture_output=True, text=True).stdout
    def f(p, t=float):
        m = re.search(p, o); return t(m.group(1).rstrip('.')) if m else None
    return {'ok': 'Mesh OK.' in o, 'kalan': [s.strip() for s in o.splitlines() if '***' in s] ,
            'nonOrthMax': f(r'non-orthogonality Max: ([\d.eE+-]+)'), 'nonOrthOrt': f(r'non-orthogonality Max: \S+ average: ([\d.eE+-]+)'),
            'skewMax': f(r'Max skewness = ([\d.eE+-]+)'), 'arMax': f(r'Max aspect ratio = ([\d.eE+-]+)'),
            'icbukey': f(r'Concave cells.*?number of cells: (\d+)', int) or 0, 'minHacim': f(r'Min volume = ([\d.eE+-]+)'),
            'toplamHacim': f(r'Total volume = ([\d.eE+-]+)'), 'minYuz': f(r'Minimum face area = ([\d.eE+-]+)'),
            'duzlemMin': f(r'Face flatness.*?min = ([\d.eE+-]+)'), 'hucre': f(r'\n\s*cells:\s+(\d+)', int)}

def kos(ikili, env2, ad, isp, ekle=(), mesher=None, cm=False, sakla=None, metrik=False, extra=None):
    d = tempfile.mkdtemp(prefix='dny_')
    try:
        hazirla(ad, d, ekle, mesher)
        env = dict(os.environ, PM_THREADS=str(isp), OMP_NUM_THREADS=str(isp)); env.update(env2)
        o = subprocess.run([sys.executable, '-c', KOD, os.path.abspath(ikili), 'vaka.cfg'], cwd=d, env=env, capture_output=True, text=True)
        r = json.loads(o.stdout.strip().splitlines()[-1]); log = open(d + '/pm.log', errors='replace').read()
        r['asama'] = {}
        for m in re.finditer(r'^\[STAGE\] (\w+) end ([\d.]+)s', log, re.M): r['asama'][m.group(1)] = r['asama'].get(m.group(1), 0) + float(m.group(2))
        m = re.search(r'\[STAGE\] CHECK end.*gecerli=(\w+)', log); r['gecerli'] = m.group(1) if m else '?'
        m = re.findall(r'points (\d+)\s+faces (\d+).*cells (\d+)', log)
        if m: r['nokta'], r['yuz'], r['hucre'] = map(int, m[-1])
        r['deney'] = [l for l in log.splitlines() if '[DENEY]' in l]
        pmd = polymesh(d)
        if pmd:
            h = hashlib.sha1()
            for x in ('points', 'faces', 'owner', 'neighbour', 'boundary'): h.update(open(os.path.join(pmd, x), 'rb').read())
            r['sha'] = h.hexdigest()[:16]
            if cm: r['cm'] = checkmesh(os.path.dirname(os.path.dirname(pmd)))
            if metrik:
                import metrik as M; r['metrik'] = M.olc(pmd)
        if sakla:
            shutil.rmtree(sakla, ignore_errors=True); shutil.copytree(d, sakla, symlinks=True)
        return r
    finally: shutil.rmtree(d, ignore_errors=True)

def medyan(l): return statistics.median(l) if l else None
def main():
    a = argparse.ArgumentParser(); a.add_argument('--ikili', action='append', required=True); a.add_argument('--vaka', required=True)
    a.add_argument('--is', dest='isp', default='4'); a.add_argument('--tekrar', type=int, default=1); a.add_argument('--json', required=True)
    a.add_argument('--cm', action='store_true'); a.add_argument('--metrik', action='store_true'); a.add_argument('--ekle', action='append', default=[])
    a.add_argument('--mesher'); a.add_argument('--sakla'); a = a.parse_args()
    ik = []
    for s in a.ikili:
        ad, y = s.split('=', 1); p = y.split('@'); ik.append((ad, p[0], dict(e.split('=', 1) for e in p[1:])))
    son = []
    for v in a.vaka.split(','):
        for isp in map(int, a.isp.split(',')):
            top = {x[0]: [] for x in ik}
            for t in range(a.tekrar):               # ikililer donusumlu: makine gurultusu hepsine esit duser
                for ad, yol, env in ik:
                    top[ad].append(kos(yol, env, v, isp, a.ekle, a.mesher, a.cm and t == 0, a.sakla and f'{a.sakla}/{v}_{ad}' if t == 0 else None, a.metrik and t == 0))
            for ad, _, env in ik:
                R = top[ad]; k = {'vaka': v, 'ikili': ad, 'env': env, 'is': isp, 'tekrar': R, 'duvar_medyan': medyan([r['duvar'] for r in R]), 'rss_medyan': medyan([r['rss'] for r in R]),
                     'asama_medyan': {s: medyan([r['asama'].get(s, 0) for r in R]) for s in R[0]['asama']}, 'sha_ayni': len({r.get('sha') for r in R}) == 1, 'sha': R[0].get('sha')}
                son.append(k); c = R[0].get('cm') or {}
                print(f"{v:13s} {ad:12s} is={isp} {k['duvar_medyan']:7.2f}s rss {k['rss_medyan']:6.0f} hucre {R[0].get('hucre',0):8d} gecerli={R[0]['gecerli']} sha={k['sha']} tekrarli={k['sha_ayni']}"
                      + (f" cm={c['ok']} NO={c['nonOrthMax']}/{c['nonOrthOrt']} sk={c['skewMax']} AR={c['arMax']} icb={c['icbukey']}" if c else '') + ('' if R[0]['rc'] == 0 else f" RC={R[0]['rc']}"), flush=True)
                json.dump(son, open(a.json, 'w'), indent=1)
if __name__ == '__main__': main()
