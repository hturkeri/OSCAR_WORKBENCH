#!/usr/bin/env python3
"""MIMESH_PROFIL dosyalarinin cekirdek basina toplami. Kullanim: profil_ozet.py <kok>  (<kok>/<vaka>/<gmsh|mimesh>/profil.txt)"""
import glob,collections,sys
root=sys.argv[1]
T={'gmsh':collections.defaultdict(lambda:[0,0.0,0]),'mimesh':collections.defaultdict(lambda:[0,0.0,0])}
ncase=collections.Counter()
for f in glob.glob(root+'/*/*/profil.txt'):
    k=f.split('/')[-2]; ncase[k]+=1
    for ln in open(f):
        if ln.startswith('#'): continue
        op,c,s,it=ln.split(); a=T[k][op]; a[0]+=int(c); a[1]+=float(s); a[2]+=int(it)
print(ncase)
ops=sorted(set(T['gmsh'])|set(T['mimesh']),key=lambda o:-(T['gmsh'][o][1]+T['mimesh'][o][1]))
print(f"{'islem':34s} {'g_cagri':>9s} {'g_s':>8s} {'g_us/c':>8s} | {'m_cagri':>9s} {'m_s':>8s} {'m_us/c':>8s}")
for o in ops:
    g=T['gmsh'][o]; m=T['mimesh'][o]
    if g[0]+m[0]==0: continue
    print(f"{o:34s} {g[0]:9d} {g[1]:8.3f} {1e6*g[1]/max(g[0],1):8.1f} | {m[0]:9d} {m[1]:8.3f} {1e6*m[1]/max(m[0],1):8.1f}")
