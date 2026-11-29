#!/usr/bin/env python3
"""massif cikti dosyasinin ozeti: anlik goruntu zaman cizelgesi ve secilen (ya da tepe) ayrintili goruntude
bellegi tutan cagri zincirleri (std:: / ayirici cerceveleri atilir, ayni zincirler toplanir).
kullanim: massif_ozet.py massif.out [goruntu_no | peak] [en_cok_satir]"""
import re, sys
from collections import defaultdict

def oku(dosya):
    snaps, cur = [], None
    for l in open(dosya, errors='replace'):
        if l.startswith('snapshot='):
            cur = {'n': int(l.split('=')[1]), 'tree': []}
            snaps.append(cur)
        elif cur is not None:
            m = re.match(r'(time|mem_heap_B|mem_heap_extra_B|mem_stacks_B)=(\d+)', l)
            if m: cur[m.group(1)] = int(m.group(2))
            elif l.startswith('heap_tree='): cur['kind'] = l.strip().split('=')[1]
            else:
                m = re.match(r'(\s*)n(\d+): (\d+) (.*)', l)
                if m: cur['tree'].append((len(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)))
    return snaps

def ad(s):
    m = re.match(r'0x[0-9A-F]+: (.*?)( \(in [^)]*\)| \([^()]*:\d+\))?$', s)
    f = m.group(1) if m else s
    lib = 'gmsh' if 'libgmsh' in s or 'libTK' in s else ''
    f = re.sub(r'\(.*', '', f)
    return f, lib, (m.group(2) or '') if m else ''

ATLA = ('std::', '__gnu_cxx', 'operator new', 'void std::', 'malloc', 'calloc', 'realloc', 'void* std', 'decltype', 'bool std::', 'auto std::')

def yapraklar(tree):
    out, stack = [], []
    for i, (dep, nch, b, txt) in enumerate(tree):
        stack = stack[:dep] + [txt]
        if nch == 0: out.append((b, list(stack[1:])))
    return out

def main():
    snaps = oku(sys.argv[1])
    sec = sys.argv[2] if len(sys.argv) > 2 else 'peak'
    nmax = int(sys.argv[3]) if len(sys.argv) > 3 else 40
    if sec == 'list':
        for s in snaps:
            print('%4d t=%8.2fGi toplam=%8.1f MB %s' % (s['n'], s['time'] / 1e9, (s['mem_heap_B'] + s['mem_heap_extra_B']) / 1e6, s.get('kind', '')))
        return
    det = [s for s in snaps if s.get('kind') in ('detailed', 'peak')]
    s = next((x for x in det if x.get('kind') == 'peak'), det[-1]) if sec == 'peak' else min(det, key=lambda x: abs(x['n'] - int(sec)))
    print('goruntu %d (%s): yigin %.1f MB + ek yuk %.1f MB' % (s['n'], s['kind'], s['mem_heap_B'] / 1e6, s['mem_heap_extra_B'] / 1e6))
    agg, gm = defaultdict(int), 0
    for b, chain in yapraklar(s['tree']):
        names = []
        isg = False
        for c in chain:
            f, lib, loc = ad(c)
            if lib: isg = True
            if any(f.startswith(a) for a in ATLA) or 'in all' in c: continue
            if loc and not re.search(r'\((polyMesher\.cpp|pm_\w+\.hpp):', loc) and ' (in ' not in loc: continue  # libstdc++ satir ici cerceveler
            m = re.search(r':(\d+)\)$', loc)
            names.append(f[:60] + (':' + m.group(1) if m else ''))
        if isg: gm += b
        key = ' < '.join(names[:6]) if names else '(esik alti toplam)'
        agg[('[gmsh] ' if isg else '') + key] += b
    print('Gmsh/OCC kutuphanesi icinden ayrilan: %.1f MB' % (gm / 1e6))
    for k, b in sorted(agg.items(), key=lambda kv: -kv[1])[:nmax]:
        print('%8.1f MB  %s' % (b / 1e6, k))

main()
