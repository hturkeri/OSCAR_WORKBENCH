#!/usr/bin/env python3
"""A0 tani (PM_TEST_HOOKS=1 PM_A0_DIAG=1): iki surecin arayuz yuzlerini asama asama karsilastirir.
a0_asama_karsilastir.py <dosya1.pmif> <dosya2.pmif>  (yanlarindaki <pmif>.<asama>.txt dosyalari)"""
import sys, glob, os
import numpy as np
from scipy.spatial import cKDTree
def oku(fn):
    F = []
    for s in open(fn):
        pts = [tuple(float.fromhex(x) for x in p.split()) for p in s.split('|') if p.strip()]
        if pts: F.append(pts)
    return F
a, b = sys.argv[1:3]
for f1 in sorted(glob.glob(a + '.*.txt')):
    tag = f1[len(a) + 1:-4]
    f2 = b + '.' + tag + '.txt'
    if not os.path.exists(f2): continue
    F1, F2 = oku(f1), oku(f2)
    P1 = sorted(set(p for f in F1 for p in f)); P2 = sorted(set(p for f in F2 for p in f))
    ortak = len(set(P1) & set(P2))
    d, _ = cKDTree(np.array(P2)).query(np.array(P1))
    k1 = set(frozenset(f) for f in F1); k2 = set(frozenset(f) for f in F2)
    # tolerансли yuz eslemesi: 1e-9 yuvarlama
    r = lambda f: frozenset(tuple(round(x, 9) for x in p) for p in f)
    t1 = set(r(f) for f in F1); t2 = set(r(f) for f in F2)
    print('%-12s yuz %4d/%4d nokta %4d/%4d bit_ayni_nokta %4d max_sapma %.3g | yuz bit_ayni %4d, 1e-9 ile %4d' %
          (tag, len(F1), len(F2), len(P1), len(P2), ortak, d.max(), len(k1 & k2), len(t1 & t2)))
