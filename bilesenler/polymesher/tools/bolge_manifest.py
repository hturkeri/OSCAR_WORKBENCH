#!/usr/bin/env python3
"""A1 (DENEYSEL, v33.6): polyMesher bolge artefaktlarindan birlesik bolgeler.json v1 (docs/bolgeli_ag_sozlesmesi.md, bolum 3).

bolge_manifest.py <cikis/bolgeler.json> <artefakt> [<artefakt> ...] [--kok DIZIN] [--kesim BOLGE=JSON ...] [--goreli]
  <artefakt>   bolge_artefakt.json ya da onu iceren foamCase dizini (polyMesher 'interfaceWrite/Read' ile yazar)
  --kok        OSCAR cikti koku ('root'); verilmezse yazilmaz (OSCAR: --root > vaka dizini > root > manifest dizini)
  --kesim      bolgenin kesim tanimi, ornek: b1='{"type":"plane","point":[0.7,0,0],"normal":[1,0,0]}'
  --goreli     yollar manifest dizinine gore goreli yazilir (tasinabilir manifest)
Ornek sirasi = verilen artefakt sirasi (global hucre / nokta numaralamasi bu siraya gore; sozlesme bolum 4).
Her arayuz id'si icin tam bir 'write' ve bir 'read' artefakti olmali; a = yazan bolge, b = okuyan bolge.
Denetimler (HATA -> cikis 1): artefakt gecersiz ('valid' false), okuyanin pmif poly SHA'si yazaninkinden farkli, arayuz uyumsuz
('conformal' false), ayni bolge adi iki kez.  'snapped_points' > 0: UYARI (bit-aynilik yalniz snap ile saglanmis).
"""
import json
import os
import sys


def oku_artefakt(p):
    f = os.path.join(p, 'bolge_artefakt.json') if os.path.isdir(p) else p
    with open(f, encoding='utf-8') as h:
        a = json.load(h)
    if a.get('schema') != 'polymesher-region-artifact/1':
        raise SystemExit('HATA: %s: sema polymesher-region-artifact/1 degil' % f)
    a['_dosya'] = os.path.abspath(f)
    return a


def main():
    arg = sys.argv[1:]
    if len(arg) < 2 or arg[0] in ('-h', '--help'):
        print(__doc__)
        return 2
    cikis = os.path.abspath(arg[0])
    kok, goreli, kesim, art = None, False, {}, []
    i = 1
    while i < len(arg):
        a = arg[i]
        if a == '--kok':
            kok = os.path.abspath(arg[i + 1]); i += 2
        elif a == '--goreli':
            goreli = True; i += 1
        elif a == '--kesim':
            ad, js = arg[i + 1].split('=', 1)
            kesim[ad] = json.loads(js); i += 2
        else:
            art.append(oku_artefakt(a)); i += 1
    mdir = os.path.dirname(cikis)
    yol = (lambda p: os.path.relpath(p, mdir).replace(os.sep, '/')) if goreli else (lambda p: p.replace(os.sep, '/'))
    uyari, adlar = [], set()
    regions, instances = {}, []
    arayuz = {}  # id -> {'write': (bolge, patch, sha, pmif), 'read': [...]}
    for a in art:
        ad = a['region']
        if ad in adlar:
            raise SystemExit('HATA: bolge adi iki kez: %s' % ad)
        adlar.add(ad)
        if not a.get('valid'):
            raise SystemExit('HATA: %s: bolge agi gecersiz (valid=false); manifest yazilmadi' % a['_dosya'])
        regions[ad] = {'cfg': yol(a['cfg']), 'cfg_sha256': a['cfg_sha256'], 'geometry': yol(a['geometry']),
                       'geometry_sha256': a['geometry_sha256'], 'artifact': yol(a['_dosya']), 'n_cells': a['n_cells'],
                       'fingerprint': a.get('fingerprint'), 'cut': kesim.get(ad)}
        instances.append({'name': ad, 'region': ad, 'path': yol(a['mesh_dir']), 'transform': {'type': 'identity'}})
        for f in a['interfaces']:
            e = arayuz.setdefault(f['id'], {'write': [], 'read': []})
            e[f['role']].append((ad, f))
    interfaces = []
    for iid, e in arayuz.items():
        if len(e['write']) != 1 or len(e['read']) != 1:
            raise SystemExit('HATA: arayuz %s: %d yazan, %d okuyan bolge (tam 1 + 1 gerekli)' % (iid, len(e['write']), len(e['read'])))
        (wa, wf), (ra, rf) = e['write'][0], e['read'][0]
        if rf['pmif_poly_sha256'] != wf['pmif_poly_sha256']:
            raise SystemExit('HATA: arayuz %s: %s bolgesi %s kaydini degil baska bir kaydi okumus (poly SHA farkli)' % (iid, ra, wa))
        if not rf.get('conformal'):
            raise SystemExit('HATA: arayuz %s: okuyan bolgede uyumsuz (conformal=false)' % iid)
        if rf.get('snapped_points', 0):
            uyari.append('arayuz %s: %d nokta snap ile oturtuldu (bit-aynilik snap OLMADAN saglanmadi)' % (iid, rf['snapped_points']))
        if wf['n_faces'] != rf['n_faces']:
            raise SystemExit('HATA: arayuz %s: yuz sayilari farkli (%d / %d)' % (iid, wf['n_faces'], rf['n_faces']))
        interfaces.append({'id': iid, 'kind': 'region', 'a': {'instance': wa, 'patch': wf['patch']},
                           'b': {'instance': ra, 'patch': rf['patch']}, 'pmif': yol(wf['pmif']), 'writer': wa,
                           'n_faces': wf['n_faces'], 'pmif_poly_sha256': wf['pmif_poly_sha256']})
    m = {'schema': 'oscar-private-regions/1', 'contract': 'bolgeli_ag_sozlesmesi/1', 'scale': 1.0}
    if kok:
        m['root'] = yol(kok)
    m['match_tolerance'] = 1e-6
    m['regions'] = regions
    m['instances'] = instances
    m['interfaces'] = interfaces
    if uyari:
        m['note'] = 'UYARI: ' + '; '.join(uyari)
    os.makedirs(mdir, exist_ok=True)
    with open(cikis, 'w', encoding='utf-8') as h:
        json.dump(m, h, indent=1, ensure_ascii=False)
        h.write('\n')
    for u in uyari:
        print('UYARI:', u)
    print('bolgeler.json v1: %d bolge, %d arayuz -> %s' % (len(instances), len(interfaces), cikis))
    return 0


if __name__ == '__main__':
    sys.exit(main())
