#!/usr/bin/env python3
"""gercek_kapi.py - gercek geometri kabul kapisi (docs/gercek_kapi.md).

tests/mimesh_kapi.sh yalniz "gecerli ag cikti mi" diye bakar; bu kapi logdan bir olcut kaydi cikarir ve tests/gercek_kapi.json
icindeki sinirlarla karsilastirir:
  - mutlak sinirlar           ("sinir":  olcut -> {"en_fazla" | "en_az" | "esit": deger}; "*", "mimesh", "gmsh" bolumleri)
  - Gmsh cekirdegine gore oran ("oran":   mimesh / gmsh; "fark": mimesh - gmsh)
  - istege bagli taban kaydi   (--taban dosya.json + "taban_tolerans")
Bugun bilinen ve henuz duzeltilmemis kusurlar "bilinen_acik" olarak yazilir: ihlal beklenir (kapi yesil kalir), ihlal
ortadan kalkarsa kapi KIRMIZI olur ("DUZELDI": girdiyi sil), baska her ihlal de kirmizidir.

Kademeler: hizli (saniyeler; kucultulmus varyantlar), orta (dakikalar), tam (gercek boyut). Depoda olmayan geometri
(${PM_PERF_VERI}/temel.cfg + temel.step) ortam degiskeniyle bulunur; yoksa vaka acik bir iletiyle atlanir.

Ornek (polymesher kokunden):
  PM_PERF_VERI=/veri tests/gercek_kapi.py --ikili ./polyMesher_occt                       # hizli kademe
  tests/gercek_kapi.py --ikili ./polyMesher_occt --kademe hizli,orta --json sonuc.json --log-dizin loglar
  tests/gercek_kapi.py --ikili yeni --taban taban.json                                    # taban kaydina gore de
  tests/gercek_kapi.py --log pm.log                                                       # yalniz bir logun olcutleri
Cikis kodu: 0 = yesil, 1 = ihlal ya da habersiz duzelen bilinen acik, 2 = kullanim hatasi."""
import argparse, json, os, re, resource, shutil, subprocess, sys, tempfile, threading, time

KOK = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
COKLU = ('patch', 'layers', 'faceSize', 'boi', 'periodic')   # cfg'de birden cok kez gecebilen anahtarlar
ADLI = ('patch', 'faceSize', 'boi')                           # ... bunlarda ikinci sozcuk addir
KADEME = ('hizli', 'orta', 'tam')
TEMEL = ('gecerli', 'zaman_asimi', 'cekirdek', 'sonuc')      # ag uretilemese de denetlenen olcutler


# ---------------------------------------------------------------- log -> olcut kaydi
def _f(s):
    try: return float(s)
    except (TypeError, ValueError): return None


def _son(desen, metin, grup=1, tip=float):
    m = None
    for m in re.finditer(desen, metin, re.M): pass
    return tip(m.group(grup)) if m else None


def log_olcut(metin):
    """polyMesher logundan olcut kaydi. Otomatik onarim (AUTOREPAIR) boru hattini kendi icinde yeniden kosturabilir:
    asama sureleri, tohum / TETQ / sinir_alti_hucre ILK gecisten (onarim oncesi), son ag olcutleri logun sonundan alinir.
    Bulunamayan olcut None'dir (kayitta yer alir; sinir denetimi 'olcut yok' der)."""
    r = {'cekirdek': None, 'sonuc': 'hata', 'hata': None, 'hucre': None, 'sure_s': None}
    m = re.search(r'^\[MESHER\] cekirdek: (\w+)', metin, re.M)
    if m: r['cekirdek'] = m.group(1)
    m = None
    for m in re.finditer(r'^RESULT: (.*?)\s+\(([\d.]+)s\)', metin, re.M): pass
    if m:
        t = m.group(1)
        r['sure_s'] = float(m.group(2))
        r['sonuc'] = ('tam' if 'all quality limits met' in t else 'sinir_asimi' if t.startswith('mesh valid') else
                      'gecersiz' if 'INVALID' in t else 'yarim')
    m = re.search(r'^\[STAGE\] (\w+) fail (.*)$', metin, re.M)
    if m: r['hata'] = '%s: %s' % (m.group(1), m.group(2)[:160]); r['hata_asama'] = m.group(1)
    elif r['sonuc'] == 'hata':
        m = re.search(r'^error: (.*)$', metin, re.M)
        if m: r['hata'] = m.group(1)[:160]
    r['gecerli'] = r['sonuc'] in ('tam', 'sinir_asimi')
    r['sinirlar_tamam'] = r['sonuc'] == 'tam'

    # --- asamalar: AUTOREPAIR begin .. end arasindaki asama satirlari onarimin ic kosusudur
    asama, acpu, ic, bellek, derin = {}, {}, {}, {}, 0
    orgu = []                      # gecis basina tam cekirdek tet orgusu sayisi
    tet_acik = False
    for l in metin.splitlines():
        if not l.startswith('['):
            continue
        m = re.match(r'\[STAGE\] (\w+) (begin|end|skip|fail)(?: ([\d.]+)s)?(.*)', l)
        if m:
            ad, ne, sn, kalan = m.group(1), m.group(2), _f(m.group(3)), m.group(4)
            if ad == 'AUTOREPAIR':
                if ne == 'begin': derin = 1      # ic kosu kendi 'AUTOREPAIR begin' satirini yazar, 'end' tektir
                elif ne in ('end', 'fail'):
                    derin = 0
                    if ne == 'end':
                        asama['AUTOREPAIR'] = sn
                        mm = re.search(r'cpu_s=([\d.]+)', kalan)
                        if mm: acpu['AUTOREPAIR'] = float(mm.group(1))
                        mm = re.search(r'yerel_onarim=(\S+)', kalan)
                        r['onarim'] = mm.group(1) if mm else None
                elif ne == 'skip': asama.setdefault('AUTOREPAIR', 0.0); r['onarim'] = 'atlandi'
                continue
            if ad == 'TET':
                if ne == 'begin': tet_acik = True; orgu.append(None)
                elif tet_acik and ne in ('end', 'fail'):
                    tet_acik = False
                    if orgu[-1] is None: orgu[-1] = 1 if ne == 'end' else 0
            if ne == 'end':
                (ic if derin else asama)[ad] = (ic if derin else asama).get(ad, 0.0) + sn
                mm = re.search(r'cpu_s=([\d.]+)', kalan)
                if mm and not derin: acpu[ad] = acpu.get(ad, 0.0) + float(mm.group(1))
                if ad == 'POLYQUALITY':
                    mm = re.search(r'sinir_alti_hucre=(\d+)', kalan)
                    if mm and not derin and 'sinir_alti_hucre' not in r: r['sinir_alti_hucre'] = int(mm.group(1))
            continue
        m = re.match(r'\[MEM\] stage=(\w+) rss=([\d.]+) tepe=([\d.]+)', l)
        if m:
            if not derin or m.group(1) == 'AUTOREPAIR': bellek.setdefault(m.group(1), [float(m.group(2)), float(m.group(3))])
            r['tepe_rss_mb'] = float(m.group(3))
            continue
        m = re.match(r'\[MEM\] nokta=\S+ rss=[\d.]+ tepe=([\d.]+)', l)
        if m: r['tepe_rss_mb'] = float(m.group(1)); continue
        if l.startswith('[CAPTRANS] tohum cekirdek_orgusu='):
            n = int(re.match(r'\[CAPTRANS\] tohum cekirdek_orgusu=(\d+)', l).group(1))
            if orgu: orgu[-1] = n
            continue
        if derin: continue
        if l.startswith('[CAPTRANS] tohum sonuc') and 'tohum_uygulanan' not in r:
            m = re.search(r'uygulanan=(\d+) kotu_tet_nedeniyle_cikarilan_dugum=(\d+) geri_alindi=(\w+) neden=(\S+)', l)
            if m:
                r['tohum_uygulanan'] = int(m.group(1)); r['tohum_cikarilan'] = int(m.group(2))
                r['tohum_geri_alindi'] = 1 if m.group(3) == 'evet' else 0
                r['tohum_neden'] = m.group(4)
        elif l.startswith('[CAPTRANS] tohum dugum=') and 'tohum_plan' not in r:
            m = re.search(r'toplam_tohum=(\d+)', l)
            if m: r['tohum_plan'] = int(m.group(1))
        elif l.startswith('[CAPTRANS] tohum aday_denetimi') and 'tohum_sifir_hacim' not in r:
            m = re.search(r'sifir_hacim=(\d+).*tohumlu_kotu_tet=(\d+)', l)
            if m: r['tohum_sifir_hacim'] = int(m.group(1)); r['tohumlu_kotu_tet'] = int(m.group(2))
        elif l.startswith('[TETQ]') and 'tetq_min' not in r:
            m = re.search(r'min=([\d.eE+-]+) .*esik_alti=(\d+)', l)
            if m: r['tetq_min'] = float(m.group(1)); r['tetq_esik_alti'] = int(m.group(2))
        elif l.startswith('[MIMESH] 3B:') and 'tet' not in r:
            m = re.search(r'\((\d+) tet', l)
            if m: r['tet'] = int(m.group(1))
    if 'tet' not in r:
        m = re.search(r'^\s+\d+ nodes, (\d+) tets,', metin, re.M)
        if m: r['tet'] = int(m.group(1))
    r['asama'] = asama
    r['asama_cpu'] = acpu                              # asama CPU suresi (yuklu makinede duvar suresinden kararli)
    r['asama_onarim_ici'] = ic
    r['bellek'] = bellek
    orgu = [o for o in orgu if o is not None]
    r['cekirdek_orgu'] = orgu[0] if orgu else None            # ilk geciste tam cekirdek tet orgusu sayisi
    r['cekirdek_orgu_toplam'] = sum(orgu) if orgu else None   # onarimin ic kosulari dahil
    r['mimesh_3b'] = len(re.findall(r'^\[MIMESH\] 3B: [1-9]', metin, re.M))
    if 'tohum_plan' in r and r.get('tohum_uygulanan') is not None:
        r['tohum_kayip'] = r['tohum_plan'] - r['tohum_uygulanan']
        r['tohum_kayip_orani'] = round(r['tohum_kayip'] / r['tohum_plan'], 6) if r['tohum_plan'] else 0.0

    # --- son ag
    m = None
    for m in re.finditer(r'^\s+points (\d+)\s+faces (\d+).*cells (\d+)\s*$', metin, re.M): pass
    if m: r['nokta'], r['yuz'], r['hucre'] = int(m.group(1)), int(m.group(2)), int(m.group(3))
    m = None
    for m in re.finditer(r'orthogonal quality \(polyhedral.*?: min ([\d.eE+-]+);.*cells below 0\.10: (\d+), below 0\.20: (\d+)'
                         r'(?:, below 0\.25: (\d+))?', metin): pass
    if m:
        r['oq_min'] = float(m.group(1)); r['oq_010'] = int(m.group(2)); r['oq_020'] = int(m.group(3))
        if m.group(4): r['oq_025'] = int(m.group(4))
    m = None
    for m in re.finditer(r'faces above \d+ deg: (\d+), above skewness [\d.]+: (\d+); cells below the limits: (\d+)', metin): pass
    if m: r['nonortho_yuz'], r['skew_yuz'], r['sinir_disi_hucre'] = int(m.group(1)), int(m.group(2)), int(m.group(3))
    r['nonortho_max'] = _son(r'^\s+non-orthogonality max ([\d.]+)', metin)
    r['skew_max'] = _son(r'^\s+skewness max ([\d.]+)', metin)
    # sinir tabakasi kapsami: yama basina son 'layers on' satiri
    bl = {}
    for m in re.finditer(r'^\s+layers on (\S+): (\d+) wall faces, (\d+) with all \d+ layer cells, (\d+) transition.*?, '
                         r'(\d+) without a layer cell', metin, re.M):
        bl[m.group(1)] = [int(m.group(i)) for i in (2, 3, 4, 5)]
    if bl:
        r['bl_duvar_yuzu'] = sum(v[0] for v in bl.values()); r['bl_tam'] = sum(v[1] for v in bl.values())
        r['bl_gecis'] = sum(v[2] for v in bl.values()); r['bl_katmansiz'] = sum(v[3] for v in bl.values())
        r['bl_tam_orani'] = round(r['bl_tam'] / r['bl_duvar_yuzu'], 6) if r['bl_duvar_yuzu'] else None
    if r.get('tepe_rss_mb') and r.get('hucre'): r['kb_hucre'] = round(r['tepe_rss_mb'] * 1024.0 / r['hucre'], 3)
    if r.get('sure_s') and r.get('hucre'): r['us_hucre'] = round(1e6 * r['sure_s'] / r['hucre'], 1)
    return r


def olcut_al(kayit, yol):
    """'asama.AUTOREPAIR' gibi noktali yol; yoksa None."""
    v = kayit
    for p in yol.split('.'):
        if not isinstance(v, dict) or p not in v: return None
        v = v[p]
    return v


# ---------------------------------------------------------------- sinir denetimi
def kural_ihlali(deger, kural):
    """kural: {"en_fazla": x} | {"en_az": x} | {"esit": v} (birlikte de olur). Donus: ihlal metni ya da None."""
    if deger is None: return 'olcut yok'
    if 'esit' in kural and deger != kural['esit']: return '%s != %s' % (deger, kural['esit'])
    if 'en_fazla' in kural and deger > kural['en_fazla']: return '%s > %s' % (_kisa(deger), kural['en_fazla'])
    if 'en_az' in kural and deger < kural['en_az']: return '%s < %s' % (_kisa(deger), kural['en_az'])
    return None


def _kisa(v):
    return ('%.4g' % v) if isinstance(v, float) else str(v)


def _birlestir(*sozlukler):
    out = {}
    for s in sozlukler:
        for k, v in (s or {}).items():
            if v is None: out.pop(k, None)
            else: out[k] = v
    return out


def vaka_denetle(vaka, varsayilan, kayitlar, sablonlar=None):
    """kayitlar: {mesher: olcut kaydi}. Donus: denetim listesi; her biri
    {'tur': 'sinir'|'oran'|'fark', 'cekirdek', 'olcut', 'kural', 'deger', 'ihlal': metin|None, 'bilinen': not|None}.
    Sinirlar sirayla birlesir: varsayilan -> vakanin 'sablon' listesi -> vaka; ayni olcutte sonraki oncekini ezer,
    deger null ise siniri kaldirir."""
    sablonlar = sablonlar or {}
    out = []
    sab = [varsayilan] + [sablonlar[n] for n in vaka.get('sablon', [])]
    cs = vaka.get('sinir', {})
    for ms, k in kayitlar.items():
        kur = {}
        for s_ in sab: kur = _birlestir(kur, s_.get('sinir', {}).get('*'), s_.get('sinir', {}).get(ms))
        kur = _birlestir(kur, cs.get('*'), cs.get(ms))
        for olcut, kural in sorted(kur.items()):
            d = olcut_al(k, olcut)
            atla = not k.get('gecerli') and olcut not in TEMEL   # ag yoksa yalniz temel olcutler denetlenir
            out.append({'tur': 'sinir', 'cekirdek': ms, 'olcut': olcut, 'kural': kural, 'deger': d,
                        'ihlal': None if atla else kural_ihlali(d, kural), 'atlandi': atla})
    if 'mimesh' in kayitlar and 'gmsh' in kayitlar:
        a, b = kayitlar['mimesh'], kayitlar['gmsh']
        for tur in ('oran', 'fark'):
            for olcut, kural in sorted(_birlestir(*([s_.get(tur) for s_ in sab] + [vaka.get(tur)])).items()):
                x, y = olcut_al(a, olcut), olcut_al(b, olcut)
                if x is None or y is None: d = None
                elif tur == 'fark': d = x - y
                else: d = (x / y) if y else (1.0 if not x else float('inf'))
                atla = not (a.get('gecerli') and b.get('gecerli'))
                out.append({'tur': tur, 'cekirdek': 'mimesh', 'olcut': olcut, 'kural': kural, 'deger': d,
                            'ihlal': None if atla else kural_ihlali(d, kural), 'atlandi': atla})
    for d in out: d['bilinen'] = None
    kullanilan = set()
    for i, b in enumerate(vaka.get('bilinen_acik', [])):
        for d in out:
            if d['olcut'] == b['olcut'] and d['tur'] == b.get('tur', 'sinir') and d['cekirdek'] == b.get('cekirdek', 'mimesh'):
                d['bilinen'] = b.get('not', '-'); kullanilan.add(i)
    for i, b in enumerate(vaka.get('bilinen_acik', [])):
        if i not in kullanilan and b.get('cekirdek', 'mimesh') in kayitlar:   # yazim hatasi sessiz kalmasin
            out.append({'tur': b.get('tur', 'sinir'), 'cekirdek': b.get('cekirdek', 'mimesh'), 'olcut': b['olcut'], 'kural': {},
                        'deger': None, 'ihlal': 'bilinen_acik girdisinin karsiligi olan sinir yok', 'bilinen': None})
    return out


def taban_denetle(ad, ms, kayit, taban, tolerans):
    """taban: {'ad/mesher': kayit}. tolerans: {olcut: {'bagil': r, 'mutlak': a, 'yon': 'ust'|'alt'|'iki'}}."""
    out = []
    t = taban.get('%s/%s' % (ad, ms))
    if t is None: return out
    for olcut, tol in sorted(tolerans.items()):
        x, y = olcut_al(kayit, olcut), olcut_al(t, olcut)
        if y is None: continue
        ihlal = None
        if x is None: ihlal = 'olcut yok (taban %s)' % _kisa(y)
        elif isinstance(y, (int, float)) and not isinstance(y, bool):
            pay = abs(y) * tol.get('bagil', 0.0) + tol.get('mutlak', 0.0)
            yon = tol.get('yon', 'iki')
            if yon in ('ust', 'iki') and x > y + pay: ihlal = '%s > taban %s (+%s)' % (_kisa(x), _kisa(y), _kisa(pay))
            if yon in ('alt', 'iki') and x < y - pay: ihlal = '%s < taban %s (-%s)' % (_kisa(x), _kisa(y), _kisa(pay))
        elif x != y: ihlal = '%s != taban %s' % (x, y)
        out.append({'tur': 'taban', 'cekirdek': ms, 'olcut': olcut, 'kural': tol, 'deger': x, 'ihlal': ihlal, 'bilinen': None})
    return out


def durum(denetimler):
    """Vaka durumu: HATA (bilinmeyen ihlal) > DUZELDI (bilinen acik artik gecuyor) > BILINEN > GECTI."""
    d = 'GECTI'
    for x in denetimler:
        if x['ihlal'] and not x['bilinen']: return 'HATA'
        if x.get('atlandi'): continue
        if not x['ihlal'] and x['bilinen']: d = 'DUZELDI'
        elif x['ihlal'] and x['bilinen'] and d == 'GECTI': d = 'BILINEN'
    return d


# ---------------------------------------------------------------- kosu
def cfg_yaz(kaynak, hedef, ekle, mesher):
    """cfg'yi kopyalar. `ekle` satiri cfg'deki ayni anahtarli satirin yerine gecer: tekil anahtarda ilk sozcuk, adli coklu
    anahtarda (patch, faceSize, boi) ilk iki sozcuk eslesir; layers / periodic satirlari eklenir. '-anahtar' cfg'deki o
    anahtarin butun satirlarini siler (ornek: '-layers')."""
    ekle = list(ekle) + ['mesher ' + mesher]
    sil = {e[1:].strip() for e in ekle if e.startswith('-')}
    ekle = [e for e in ekle if not e.startswith('-')]

    def anahtar(l):
        p = l.split()
        if not p: return None
        return (p[0], p[1]) if p[0] in ADLI and len(p) > 1 else (p[0],) if p[0] not in COKLU else None

    degis = {anahtar(e) for e in ekle} - {None}
    out, geo = [], None
    for l in open(kaynak, encoding='utf-8', errors='replace').read().replace('\r', '').splitlines():
        k = l.split()[0] if l.split() else ''
        if k == 'geometry': geo = l.split(None, 1)[1].strip()
        if k in sil or anahtar(l) in degis: continue
        out.append(l)
    out += ekle
    with open(hedef, 'w', encoding='utf-8') as f: f.write('\n'.join(out) + '\n')
    return geo


def kos(ikili, cfg, ekle, mesher, isp, zaman_asimi, log_hedef=None):
    """Tek kosu, ayri gecici dizinde. Donus: olcut kaydi (+ 'duvar_s', 'rss_mb' (ru_maxrss), 'zaman_asimi')."""
    dizin = tempfile.mkdtemp(prefix='pmkapi_')
    try:
        geo = cfg_yaz(cfg, os.path.join(dizin, 'vaka.cfg'), ekle, mesher)
        gk = os.path.join(os.path.dirname(cfg), geo)
        try: os.symlink(os.path.abspath(gk), os.path.join(dizin, geo))     # geometri kopyalanmaz
        except OSError: shutil.copy(gk, os.path.join(dizin, geo))
        env = dict(os.environ, PM_MEM='1')
        env.pop('PM_DIAG', None)
        if isp: env['PM_THREADS'] = str(isp); env['OMP_NUM_THREADS'] = str(isp)
        t0 = time.time()
        logyol = os.path.join(dizin, 'pm.log')
        with open(logyol, 'w') as lf:
            p = subprocess.Popen([os.path.abspath(ikili), 'vaka.cfg'], cwd=dizin, env=env, stdout=lf, stderr=subprocess.STDOUT)
            asti = []
            zam = threading.Timer(zaman_asimi, lambda: (asti.append(1), p.kill())) if zaman_asimi else None
            if zam: zam.start()
            _, st, ru = os.wait4(p.pid, 0)
            if zam: zam.cancel()
        r = log_olcut(open(logyol, errors='replace').read())
        r['duvar_s'] = round(time.time() - t0, 2)
        r['rss_mb'] = round(ru.ru_maxrss / 1024.0, 1)
        r['cpu_s'] = round(ru.ru_utime + ru.ru_stime, 2)
        r['cikis'] = os.waitstatus_to_exitcode(st) if hasattr(os, 'waitstatus_to_exitcode') else st
        r['tepe_rss_mb'] = r['rss_mb']                      # surecin gercek tepesi ([MEM] yalniz asama sonlarinda okunur)
        if r.get('hucre'): r['kb_hucre'] = round(r['rss_mb'] * 1024.0 / r['hucre'], 3)
        if asti:
            r['sonuc'] = 'zaman_asimi'; r['gecerli'] = False; r['sinirlar_tamam'] = False
            r['hata'] = 'zaman asimi (%d s)' % zaman_asimi
        r['zaman_asimi'] = 1 if asti else 0
        if log_hedef:
            os.makedirs(os.path.dirname(log_hedef), exist_ok=True); shutil.copy(logyol, log_hedef)
        return r
    finally:
        shutil.rmtree(dizin, ignore_errors=True)


SUTUN = (('vaka', '%-18s'), ('cekirdek', '%-6s'), ('sonuc', '%-11s'), ('hucre', '%8s'), ('orgu', '%4s'), ('tohum', '%11s'),
         ('tetq_min', '%8s'), ('tetq<', '%5s'), ('s_alti', '%6s'), ('oq_min', '%7s'), ('oq<.1', '%5s'), ('katmansiz', '%9s'),
         ('onarim_s', '%8s'), ('sure_s', '%7s'), ('tepe_MB', '%7s'), ('KB/hucre', '%8s'), ('durum', '%-7s'))


def satir(ad, ms, k, dr):
    g = lambda a, f='%s': '-' if k.get(a) is None else f % k[a]
    toh = '-' if k.get('tohum_plan') is None else '%s/%s' % (k.get('tohum_uygulanan', '?'), k['tohum_plan'])
    on = k.get('asama', {}).get('AUTOREPAIR')
    h = (ad, ms, k['sonuc'], g('hucre'), g('cekirdek_orgu_toplam'), toh, g('tetq_min', '%.4f'), g('tetq_esik_alti'),
         g('sinir_alti_hucre'), g('oq_min', '%.4f'), g('oq_010'), g('bl_katmansiz'), '-' if on is None else '%.1f' % on,
         g('duvar_s', '%.1f'), g('tepe_rss_mb', '%.0f'), g('kb_hucre', '%.2f'), dr)
    return ' '.join(f % v for (_, f), v in zip(SUTUN, h))


def main(argv=None):
    ap = argparse.ArgumentParser(description='polyMesher gercek geometri kabul kapisi')
    ap.add_argument('--ikili'); ap.add_argument('--set', default=os.path.join(KOK, 'tests', 'gercek_kapi.json'))
    ap.add_argument('--kademe', default='hizli', help='virgullu: hizli, orta, tam (ya da hepsi)')
    ap.add_argument('--vaka', default=''); ap.add_argument('--mesher', default='')
    ap.add_argument('--json', help='olcut kayitlari + denetimler'); ap.add_argument('--log-dizin')
    ap.add_argument('--taban', help='taban kaydi (onceki --json ciktisi); spec "taban_tolerans" ile karsilastirilir')
    ap.add_argument('--atlama-hata', action='store_true', help='atlanan vaka (geometri yok) hata sayilsin')
    ap.add_argument('--duzeleni-kabul', action='store_true', help='duzelen bilinen acik yalniz bildirilsin (cikis kodu 0)')
    ap.add_argument('--log', help='yalniz bu logun olcut kaydini yaz ve cik')
    a = ap.parse_args(argv)
    if a.log:
        json.dump(log_olcut(open(a.log, errors='replace').read()), sys.stdout, indent=1, ensure_ascii=False); print(); return 0
    if not a.ikili or not os.path.isfile(a.ikili): print('hata: --ikili yok:', a.ikili, file=sys.stderr); return 2
    spec = json.load(open(a.set, encoding='utf-8'))
    kok = os.path.dirname(os.path.abspath(a.set))
    kademe = set(KADEME) if a.kademe == 'hepsi' else set(filter(None, a.kademe.split(',')))
    if kademe - set(KADEME): print('hata: bilinmeyen kademe', sorted(kademe - set(KADEME)), file=sys.stderr); return 2
    sec = set(filter(None, a.vaka.split(',')))
    taban = {}
    if a.taban:
        for v in json.load(open(a.taban, encoding='utf-8')).get('vakalar', []):
            for ms, k in v.get('kayit', {}).items(): taban['%s/%s' % (v['ad'], ms)] = k
    var = spec.get('varsayilan', {})
    print(' '.join(f % n for n, f in SUTUN), flush=True)
    sonuc, ihlaller, bilinenler, duzelenler, atlanan = [], [], [], [], []
    t0 = time.time()
    for v in spec['vakalar']:
        if sec and v['ad'] not in sec: continue
        if not sec and v.get('kademe', 'hizli') not in kademe: continue
        cfg = os.path.expandvars(v['cfg'])
        if '$' in cfg:
            atlanan.append('%s: PM_PERF_VERI tanimli degil (temel.cfg + temel.step bulunan dizin)' % v['ad']); continue
        cfg = cfg if os.path.isabs(cfg) else os.path.join(kok, cfg)
        if not os.path.isfile(cfg): atlanan.append('%s: cfg yok: %s' % (v['ad'], cfg)); continue
        kay = {}
        for ms in (a.mesher.split(',') if a.mesher else v.get('mesher', ['mimesh', 'gmsh'])):
            if ms not in v.get('mesher', ['mimesh', 'gmsh']): continue
            lh = os.path.join(a.log_dizin, '%s_%s.log' % (v['ad'], ms)) if a.log_dizin else None
            kay[ms] = kos(a.ikili, cfg, v.get('ekle', []), ms, v.get('is', var.get('is', 4)),
                          v.get('zaman_asimi_s', var.get('zaman_asimi_s', 0)), lh)
        den = vaka_denetle(v, var, kay, spec.get('sablon', {}))
        for ms, k in kay.items(): den += taban_denetle(v['ad'], ms, k, taban, spec.get('taban_tolerans', {}))
        for ms, k in kay.items():
            dr = durum([d for d in den if d['cekirdek'] == ms])
            print(satir(v['ad'], ms, k, dr), flush=True)
        for d in den:
            et = '%s/%s %s:%s' % (v['ad'], d['cekirdek'], d['tur'], d['olcut'])
            if d['ihlal'] and d['bilinen']: bilinenler.append('%s  %s  [%s]' % (et, d['ihlal'], d['bilinen']))
            elif d['ihlal']:
                ek = kay[d['cekirdek']].get('hata') if d['olcut'] in ('gecerli', 'sonuc') else None
                ihlaller.append('%s  %s%s' % (et, d['ihlal'], ('  (%s)' % ek) if ek else ''))
            elif d['bilinen'] and not d.get('atlandi'): duzelenler.append('%s  deger %s, kural %s  [%s]' % (et, _kisa(d['deger']), json.dumps(d['kural']), d['bilinen']))
        sonuc.append({'ad': v['ad'], 'kademe': v.get('kademe', 'hizli'), 'kayit': kay, 'denetim': den})
        if a.json:
            with open(a.json, 'w', encoding='utf-8') as f: json.dump({'vakalar': sonuc}, f, indent=1, ensure_ascii=False)
    print('\n%d vaka, %.0f s' % (len(sonuc), time.time() - t0))
    for b, liste in (('ATLANDI', atlanan), ('BILINEN ACIK (beklenen ihlal)', bilinenler),
                     ('DUZELDI (bilinen acik artik geciyor: tests/gercek_kapi.json girdisini silin)', duzelenler), ('IHLAL', ihlaller)):
        if liste:
            print('\n%s: %d' % (b, len(liste)))
            for l in liste: print('  ' + l)
    kirmizi = bool(ihlaller) or (bool(duzelenler) and not a.duzeleni_kabul) or (bool(atlanan) and a.atlama_hata) or not (sonuc or atlanan)
    print('\nKAPI: %s' % ('KIRMIZI' if kirmizi else 'YESIL'))
    return 1 if kirmizi else 0


if __name__ == '__main__':
    sys.exit(main())
