#!/usr/bin/env python3
"""A1 (DENEYSEL): bolgeli ayristirma kokune global constant/polyMesh/boundary yazar (OSCAR --reconstruct bunu ister).

bolge_kok_boundary.py <kok> <bolgeler.json>
OSCAR '--decompose N --regions' kokte global boundary yazmaz (A2'ye devredildi).  Global yamalar sozlesmenin numaralama
kuralindandir (docs/bolgeli_ag_sozlesmesi.md bolum 4): arayuzde kullanilmayan yamalar ADA gore birlesir, ilk gorulme sirasi
(ornek, yama); nFaces toplanir; startFace = global ic yuz sayisi (kokteki decomp.json 'global.nInternalFaces') + onceki
yamalarin toplami.  Yalniz yama listesi yazilir (nokta / yuz dosyasi yok: global ag kurulmaz).
"""
import json
import os
import re
import sys


def yamalar(boundary):
    t = open(boundary, encoding='latin-1').read()
    t = re.sub(r'/\*.*?\*/', '', t, flags=re.S)
    t = re.sub(r'//[^\n]*', '', t)
    t = t[t.index('}') + 1:]  # FoamFile basligi
    i = t.index('(')
    out = []
    for m in re.finditer(r'(\w+)\s*\{([^}]*)\}', t[i:]):
        d = {}
        for k, v in re.findall(r'(\w+)\s+([^;]+);', m.group(2)):
            d[k] = v.strip()
        out.append((m.group(1), d))
    return out


def main():
    kok, man = sys.argv[1], sys.argv[2]
    M = json.load(open(man, encoding='utf-8'))
    mdir = os.path.dirname(os.path.abspath(man))
    D = json.load(open(os.path.join(kok, 'decomp.json'), encoding='utf-8'))
    nInt = D['global']['nInternalFaces']
    kullan = set()
    for f in M.get('interfaces', []):
        for s in ('a', 'b'):
            kullan.add((f[s]['instance'], f[s]['patch']))
    sira, top, tip = [], {}, {}
    for ins in M['instances']:
        p = ins['path'] if os.path.isabs(ins['path']) else os.path.join(mdir, ins['path'])
        b = p if os.path.basename(p) == 'boundary' else os.path.join(p, 'boundary')
        if not os.path.exists(b):
            b = os.path.join(p, 'constant', 'polyMesh', 'boundary')
        for ad, d in yamalar(b):
            if (ins['name'], ad) in kullan:
                continue
            if ad not in top:
                sira.append(ad); top[ad] = 0; tip[ad] = d
            top[ad] += int(d['nFaces'])
    if sum(top.values()) + nInt != D['global']['nFaces']:
        raise SystemExit('HATA: yama yuzleri + ic yuzler (%d) != global nFaces (%d)' % (sum(top.values()) + nInt, D['global']['nFaces']))
    o = os.path.join(kok, 'constant', 'polyMesh')
    os.makedirs(o, exist_ok=True)
    s = ['FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       polyBoundaryMesh;\n    location    "constant/polyMesh";\n'
         '    object      boundary;\n}\n// bolge_kok_boundary.py (A1): bolgeli ayristirmanin global yama listesi\n\n%d\n(\n' % len(sira)]
    st = nInt
    for ad in sira:
        d = tip[ad]
        s.append('    %s\n    {\n        type            %s;\n' % (ad, d.get('type', 'patch')))
        if 'inGroups' in d:
            s.append('        inGroups        %s;\n' % d['inGroups'])
        s.append('        nFaces          %d;\n        startFace       %d;\n    }\n' % (top[ad], st))
        st += top[ad]
    s.append(')\n')
    open(os.path.join(o, 'boundary'), 'w').write(''.join(s))
    print('global boundary: %d yama -> %s' % (len(sira), os.path.join(o, 'boundary')))


if __name__ == '__main__':
    main()
