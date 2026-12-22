#!/usr/bin/env python3
"""perf_olcum.py - polyMesher performans olcum seti: asama sureleri, CPU, tepe RSS, hucre sayisi, gecerlilik.

Her kosu ayri bir calisma dizininde ve ayri bir ara surecte yapilir (tepe RSS yalniz o kosuya ait olsun).
Vaka = (ad, cfg dosyasi, eklenecek / degistirilecek cfg satirlari). cfg'deki `geometry` dosyasi cfg'nin yanindan kopyalanir.

Ornek:
  tools/perf_olcum.py --ikili ./polyMesher_occt --set tools/perf_set.json --json sonuc.json --md sonuc.md
  tools/perf_olcum.py --ikili yeni --referans eski --set tools/perf_set.json --vaka sektor,kutu_300k   # once/sonra + cikti esitligi

Set dosyasi (JSON): {"vakalar": [{"ad": "...", "cfg": "goreli/yol.cfg", "ekle": ["minSize 0.5", ...],
                                    "mesher": ["mimesh", "gmsh"], "is": [1, 4], "tekrar": 1}]}
`cfg` yolu set dosyasina goredir; ${PM_PERF_VERI} ortam degiskeni ile depoda olmayan geometriler gosterilir (yoksa vaka atlanir).
--referans verilirse ayni vaka iki ikiliyle kosulur; yazilan polyMesh dosyalari bayt bayt karsilastirilir.
Duvar suresi paylasimli makinede gurultuludur: --tekrar N ile en kucuk alinir."""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, tempfile

ASAMA = ('SURFACE', 'REGIONS', 'BL', 'TET', 'TETREFINE', 'POLY', 'BLJOIN', 'POLYQUALITY', 'PLANAR', 'AUTOREPAIR',
         'CHECK', 'WRITE')
KOD = ("import resource,subprocess,sys,time,json\n"
       "t=time.time()\n"
       "p=subprocess.run(sys.argv[1:3],stdout=open('pm.log','w'),stderr=subprocess.STDOUT)\n"
       "r=resource.getrusage(resource.RUSAGE_CHILDREN)\n"
       "print(json.dumps({'rc':p.returncode,'duvar':time.time()-t,'user':r.ru_utime,'sys':r.ru_stime,"
       "'rss':r.ru_maxrss/1024.0}))\n")


def cfg_yaz(kaynak, hedef, ekle, mesher):
    """cfg'yi kopyalar; `ekle` satirlarinin anahtari (ilk sozcuk) cfg'de varsa o satir degistirilir."""
    ekle = list(ekle) + ['mesher ' + mesher]
    anahtar = {e.split()[0]: e for e in ekle if e.split()[0] not in ('patch', 'layers', 'faceSize', 'boi')}
    cok = [e for e in ekle if e.split()[0] in ('patch', 'layers', 'faceSize', 'boi')]
    out, geo = [], None
    for l in open(kaynak, encoding='utf-8', errors='replace').read().replace('\r', '').splitlines():
        k = l.split()[0] if l.split() else ''
        if k == 'geometry': geo = l.split(None, 1)[1].strip()
        if k in anahtar: continue
        out.append(l)
    out += list(anahtar.values()) + cok
    open(hedef, 'w').write('\n'.join(out) + '\n')
    return geo


def ozet(dizin):
    """Yazilan polyMesh dosyalarinin sha1'i (bayt bayt esitlik icin)."""
    h = {}
    for kok, _, ds in os.walk(dizin):
        if os.path.basename(kok) != 'polyMesh': continue
        for d in sorted(ds):
            if d in ('points', 'faces', 'owner', 'neighbour', 'boundary'):
                h[d] = hashlib.sha1(open(os.path.join(kok, d), 'rb').read()).hexdigest()
    return h


def kos(ikili, cfg_kaynak, ekle, mesher, isp, tekrar, tut=None):
    en = None
    for _ in range(max(1, tekrar)):
        dizin = tempfile.mkdtemp(prefix='pmperf_')
        try:
            geo = cfg_yaz(cfg_kaynak, os.path.join(dizin, 'vaka.cfg'), ekle, mesher)
            shutil.copy(os.path.join(os.path.dirname(cfg_kaynak), geo), os.path.join(dizin, geo))
            env = dict(os.environ, PM_MEM='1')
            env.pop('PM_THREADS', None)
            if isp: env['PM_THREADS'] = str(isp); env['OMP_NUM_THREADS'] = str(isp)
            o = subprocess.run([sys.executable, '-c', KOD, os.path.abspath(ikili), 'vaka.cfg'], cwd=dizin, env=env,
                               capture_output=True, text=True)
            r = json.loads(o.stdout.strip().splitlines()[-1])
            log = open(os.path.join(dizin, 'pm.log'), errors='replace').read()
            r['asama'] = {m.group(1): float(m.group(2)) for m in re.finditer(r'^\[STAGE\] (\w+) end ([\d.]+)s', log, re.M)}
            r['asama_cpu'] = {m.group(1): float(m.group(2))
                              for m in re.finditer(r'^\[STAGE\] (\w+) end [\d.]+s.*?cpu_s=([\d.]+)', log, re.M)}
            m = re.search(r'points (\d+)\s+faces (\d+).*cells (\d+)', log)
            r['hucre'] = int(m.group(3)) if m else 0
            m = re.search(r'\[STAGE\] CHECK end.*gecerli=(\w+)', log)
            r['gecerli'] = m.group(1) if m else '?'
            m = re.search(r'\((\d+) tet,', log)
            r['tet'] = int(m.group(1)) if m else 0
            r['ozet'] = ozet(dizin)
            if tut:
                os.makedirs(tut, exist_ok=True); shutil.copy(os.path.join(dizin, 'pm.log'), tut)
            if en is None or r['duvar'] < en['duvar']: en = r
        finally:
            shutil.rmtree(dizin, ignore_errors=True)
    return en


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ikili', required=True); ap.add_argument('--referans')
    ap.add_argument('--set', required=True); ap.add_argument('--vaka', default='')
    ap.add_argument('--mesher', default=''); ap.add_argument('--is', dest='isp', default='')
    ap.add_argument('--tekrar', type=int, default=0)
    ap.add_argument('--json'); ap.add_argument('--md'); ap.add_argument('--log-dizin')
    a = ap.parse_args()
    kok = os.path.dirname(os.path.abspath(a.set))
    sec = set(filter(None, a.vaka.split(',')))
    sonuc = []
    for v in json.load(open(a.set))['vakalar']:
        if sec and v['ad'] not in sec: continue
        cfg = os.path.expandvars(v['cfg'])
        if '$' in cfg: print('atlandi (PM_PERF_VERI yok):', v['ad'], file=sys.stderr); continue
        cfg = cfg if os.path.isabs(cfg) else os.path.join(kok, cfg)
        if not os.path.isfile(cfg): print('atlandi (cfg yok):', v['ad'], cfg, file=sys.stderr); continue
        for ms in (a.mesher.split(',') if a.mesher else v.get('mesher', ['mimesh'])):
            for isp in ([int(x) for x in a.isp.split(',')] if a.isp else v.get('is', [4])):
                tek = a.tekrar or v.get('tekrar', 1)
                kay = {'ad': v['ad'], 'mesher': ms, 'is': isp}
                for etiket, ikili in (('ref', a.referans), ('yeni', a.ikili)):
                    if not ikili: continue
                    tut = os.path.join(a.log_dizin, '%s_%s_%d_%s' % (v['ad'], ms, isp, etiket)) if a.log_dizin else None
                    kay[etiket] = kos(ikili, cfg, v.get('ekle', []), ms, isp, tek, tut)
                if a.referans: kay['ayni'] = kay['ref']['ozet'] == kay['yeni']['ozet'] and bool(kay['yeni']['ozet'])
                sonuc.append(kay)
                y = kay['yeni']
                print('%-16s %-6s is=%d  %8.1fs cpu %8.1fs rss %6.0f MB  hucre %8d  gecerli=%s%s' % (
                    v['ad'], ms, isp, y['duvar'], y['user'] + y['sys'], y['rss'], y['hucre'], y['gecerli'],
                    ('  ref %.1fs (x%.2f) ayni=%s' % (kay['ref']['duvar'], kay['ref']['duvar'] / max(y['duvar'], 1e-9),
                                                       kay['ayni'])) if a.referans else ''), flush=True)
                if a.json: json.dump(sonuc, open(a.json, 'w'), indent=1)
    if a.md:
        with open(a.md, 'w') as f:
            f.write('| vaka | cekirdek | is | hucre | duvar s | CPU s | tepe RSS MB | us/hucre | ' + ' | '.join(ASAMA) + ' |\n')
            f.write('|' + '---|' * (8 + len(ASAMA)) + '\n')
            for k in sonuc:
                y = k['yeni']
                f.write('| %s | %s | %d | %d | %.1f | %.1f | %.0f | %.0f | %s |\n' % (
                    k['ad'], k['mesher'], k['is'], y['hucre'], y['duvar'], y['user'] + y['sys'], y['rss'],
                    1e6 * y['duvar'] / max(y['hucre'], 1), ' | '.join('%.1f' % y['asama'].get(s, 0) for s in ASAMA)))


if __name__ == '__main__':
    main()
