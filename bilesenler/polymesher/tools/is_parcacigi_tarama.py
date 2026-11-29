#!/usr/bin/env python3
"""is_parcacigi_tarama.py - ayni vakayi farkli is parcacigi sayilari (ve istege bagli ikinci bir ikili, or. mimalloc'lu
exe) ile kosar; asama basina duvar / CPU suresini ve hizlanmayi tablo olarak verir.  Windows'ta da calisir (yalniz
standart kutuphane; 'resource' modulu kullanilmaz).  Agi DEGISTIRMEZ: is parcacigi sayisi ve bellek ayiricisi sonucu
etkilemez (polyMesher'in kurali); --karsilastir ile cikti dosyalarinin bayt bayt ayni oldugu da denetlenir.

Ornek (Windows cmd, vaka klasorunde):
  python tools\\is_parcacigi_tarama.py --ikili polyMesher.exe --cfg swirler.cfg --is 28,20,16,8
  python tools\\is_parcacigi_tarama.py --ikili polyMesher.exe --ikili2 polyMesher_v26_mimalloc.exe --cfg swirler.cfg --is 28
  python tools\\is_parcacigi_tarama.py ... --tekrar 2 --md sonuc.md --karsilastir

Her kosu ayri bir alt klasorde yapilir (cfg ve cfg'deki 'geometry' dosyasi kopyalanir).  Ortam: PM_THREADS=<n>,
PM_PROF verilmez (olcum ek yuku olmasin).  Kosulari sirayla yapar; arada makineyi baska isle yuklemeyin.
Okunan satirlar: '[STAGE] <AD> end <s>s ... cpu_s=<s> is_parcacigi=<n>' ve 'time <zamanlayici> <s>s'.
"""
import argparse, filecmp, os, re, shutil, subprocess, sys, time

ASAMA = ('SURFACE', 'REGIONS', 'BL', 'TET', 'TETREFINE', 'POLY', 'BLJOIN', 'POLYQUALITY', 'PLANAR', 'CHECK', 'WRITE')


def oku(log):
    st, tm = {}, {}
    for ln in open(log, errors='replace'):
        m = re.match(r'\[STAGE\] (\S+) end ([0-9.]+)s.*cpu_s=([0-9.]+)', ln)
        if m:
            w, c = float(m.group(2)), float(m.group(3))
            a = m.group(1)
            if a in st:  # (yeniden kullanimli SURFACE iki kez yazilabilir: toplanir)
                w, c = w + st[a][0], c + st[a][1]
            st[a] = (w, c)
        m = re.match(r'\s+time (.+?)\s+([0-9.]+)s\s+\(', ln)
        if m:
            tm[m.group(1).strip()] = float(m.group(2))
    return st, tm


def kos(ikili, cfg, kok, ad, isp):
    d = os.path.join(kok, ad)
    if os.path.isdir(d):
        shutil.rmtree(d)
    os.makedirs(d)
    shutil.copy(cfg, d)
    for ln in open(cfg, errors='replace'):
        p = ln.split()
        if len(p) >= 2 and p[0] == 'geometry':
            g = p[1] if os.path.isabs(p[1]) else os.path.join(os.path.dirname(os.path.abspath(cfg)), p[1])
            if os.path.exists(g):
                shutil.copy(g, d)
    env = dict(os.environ)
    env.pop('PM_PROF', None)
    env['PM_THREADS'] = str(isp)
    t = time.time()
    with open(os.path.join(d, 'log.txt'), 'w') as lf:
        rc = subprocess.run([os.path.abspath(ikili), os.path.basename(cfg)], cwd=d, env=env, stdout=lf, stderr=subprocess.STDOUT).returncode
    return d, rc, time.time() - t


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--ikili', required=True)
    ap.add_argument('--ikili2', help='ikinci ikili (or. mimalloc ile derlenmis exe); ayni is parcacigi sayilariyla kosulur')
    ap.add_argument('--cfg', required=True)
    ap.add_argument('--is', dest='isler', default='28,20,16,8', help='virgullu PM_THREADS listesi (ilk deger hizlanmanin tabani degil: 1 verilirse taban 1 olur)')
    ap.add_argument('--tekrar', type=int, default=1, help='her ayar icin kosu sayisi (en kucuk duvar suresi alinir)')
    ap.add_argument('--kok', default='tarama_kosulari')
    ap.add_argument('--md', help='tabloyu bu dosyaya da yaz')
    ap.add_argument('--karsilastir', action='store_true', help='kosularin polyMesh / .msh dosyalarini ilk kosununkiyle bayt bayt karsilastir')
    a = ap.parse_args()
    isler = [int(x) for x in a.isler.split(',')]
    ikililer = [('A', a.ikili)] + ([('B', a.ikili2)] if a.ikili2 else [])
    sonuc = {}  # (ikili, is) -> (stage dict, timers, toplam)
    ilk = None
    for etiket, ik in ikililer:
        for n in isler:
            en_iyi = None
            for r in range(a.tekrar):
                d, rc, top = kos(ik, a.cfg, a.kok, f'{etiket}_t{n}_r{r}', n)
                st, tm = oku(os.path.join(d, 'log.txt'))
                print(f'[{etiket}] is={n} tekrar={r + 1} rc={rc} toplam {top:.1f}s', flush=True)
                if rc != 0:
                    print(f'  HATA: {d}/log.txt'); continue
                if a.karsilastir:
                    if ilk is None:
                        ilk = d
                    else:
                        fark = []
                        for kokd, _, dosyalar in os.walk(ilk):
                            for f in dosyalar:
                                p = os.path.join(kokd, f)
                                q = os.path.join(d, os.path.relpath(p, ilk))
                                if (f.endswith('.msh') or 'polyMesh' in os.path.relpath(p, ilk).replace('\\', '/').split('/')[:-1]) and os.path.exists(q) and not filecmp.cmp(p, q, shallow=False):
                                    fark.append(os.path.relpath(p, ilk))
                        print('  cikti ilk kosuyla ' + ('AYNI' if not fark else 'FARKLI: ' + ', '.join(fark[:5])))
                if en_iyi is None or top < en_iyi[2]:
                    en_iyi = (st, tm, top)
            if en_iyi:
                sonuc[(etiket, n)] = en_iyi
    taban = sonuc.get(('A', isler[0]))
    satirlar = ['| asama | ' + ' | '.join(f'{e} is={n} duvar / cpu (cpu/duvar)' for e, n in sonuc) + ' |',
                '|---|' + '---|' * len(sonuc)]
    for asama in ASAMA + ('TOPLAM',):
        hucre = []
        for k, (st, tm, top) in sonuc.items():
            if asama == 'TOPLAM':
                w, c = sum(v[0] for v in st.values()), sum(v[1] for v in st.values())
            elif asama in st:
                w, c = st[asama]
            else:
                hucre.append('-'); continue
            hucre.append(f'{w:.1f} / {c:.1f} ({c / w if w > 0 else 0:.1f})')
        satirlar.append(f'| {asama} | ' + ' | '.join(hucre) + ' |')
    # en uzun zamanlayicilar (taban kosusuna gore), her kosuda
    if taban:
        uzun = sorted(taban[1].items(), key=lambda kv: -kv[1])[:25]
        satirlar += ['', '| zamanlayici (taban kosusunun en uzun 25) | ' + ' | '.join(f'{e} is={n}' for e, n in sonuc) + ' |',
                     '|---|' + '---|' * len(sonuc)]
        for ad, _ in uzun:
            satirlar.append(f'| {ad} | ' + ' | '.join(f"{tm.get(ad, 0):.2f}" for st, tm, top in sonuc.values()) + ' |')
    metin = '\n'.join(satirlar)
    print(metin)
    if a.md:
        open(a.md, 'w').write(metin + '\n')


if __name__ == '__main__':
    sys.exit(main())
