#!/usr/bin/env python3
"""mm_islem_karsilastir ciktilarinin (ISLEM satirlari) modeller uzerinden ozeti. Kullanim: islem_ozet.py <dizin>/*.txt"""
import sys
import glob,collections,re
R=collections.defaultdict(dict)  # (op,kernel) -> model -> (calls,s,metrics)
for f in sorted(sys.argv[1:]):
    for ln in open(f):
        if not ln.startswith('ISLEM'): continue
        p=ln.split(); m,op,k,c,s=p[1],p[2],p[3],int(p[4]),float(p[5])
        met={}
        for x in p[6:]:
            if '=' in x: a,b=x.split('=',1); met[a]=b; last=a
            else: met[last]+=' '+x
        R[(op,k)][m]=(c,s,met)
ops=[]
for (op,k) in R:
    if op not in ops: ops.append(op)
for op in ops:
    for k in ('gmsh','mimesh'):
        d=R.get((op,k),{})
        if not d: continue
        C=sum(v[0] for v in d.values()); S=sum(v[1] for v in d.values())
        agg={}
        for v in d.values():
            for a,b in v[2].items():
                try: b=float(b)
                except: agg.setdefault(a,[]).append(b); continue
                agg.setdefault(a,[]).append(b)
        def red(a,vals):
            if any(isinstance(x,str) for x in vals): return f"{a}:{collections.Counter(vals).most_common(3)}"
            if a in ('ucgen','tet','parca','yuz','egri','dugum'): return f"{a}={sum(vals):.0f}"
            if 'min' in a or 'en_kucuk' in a: return f"{a}={min(vals):.3g}"
            if a.endswith('_yuzde') and ('alti' in a or 'uzak' in a or 'disi' in a): return f"{a}(ort)={sum(vals)/len(vals):.3g}"
            return f"{a}(maks)={max(vals,key=abs):.3g}"
        print(f"{op:26s} {k:6s} n={len(d):2d} cagri={C:7d} s={S:8.3f} us/c={1e6*S/max(C,1):9.1f}  "+'  '.join(red(a,v) for a,v in agg.items()))
