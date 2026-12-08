#!/usr/bin/env python3
"""A0: iki bolge aginin arayuz yamasini karsilastirir (bit-aynilik, indeks eslemesiyle).

a0_arayuz_karsilastir.py <bolge1Case> <bolge2Case> [yama=arayuz_1] [--json cikti.json]
Noktalar: koordinat ucluleri (float64 bitleri) ile esleme; yuzler: nokta kumesi + dongu sirasi (bolge 2'de ters yon).
"""
import sys, json
import numpy as np
from scipy.spatial import cKDTree
sys.path.insert(0, __import__('os').path.dirname(__file__))
import a0_polymesh as P

def arayuz(M, ad):
    s, k = P.patch_faces(M, ad)
    F = M['faces'][s:s + k]
    ids = np.unique(np.concatenate(F))
    return F, ids

def main():
    a = sys.argv[1:]
    ad = 'arayuz_1'
    js = None
    if '--json' in a:
        js = a[a.index('--json') + 1]; a = a[:a.index('--json')]
    if len(a) > 2: ad = a[2]
    M1, M2 = P.oku(a[0]), P.oku(a[1])
    F1, i1 = arayuz(M1, ad); F2, i2 = arayuz(M2, ad)
    X1, X2 = M1['points'][i1], M2['points'][i2]
    r = {'yuz1': len(F1), 'yuz2': len(F2), 'nokta1': len(i1), 'nokta2': len(i2)}
    # bit-aynı nokta eslemesi
    k1 = {X1[j].tobytes(): int(i1[j]) for j in range(len(i1))}
    k2 = {X2[j].tobytes(): int(i2[j]) for j in range(len(i2))}
    ortak = set(k1) & set(k2)
    r['bit_ayni_nokta'] = len(ortak)
    # en yakin esleme ile sapma
    T = cKDTree(X2)
    d, j = T.query(X1)
    # yerel kenar uzunlugu (bolge 1 arayuz yuzlerinden)
    h = np.full(len(M1['points']), np.inf)
    for f in F1:
        p = M1['points'][f]; e = np.linalg.norm(p - np.roll(p, -1, axis=0), axis=1)
        for v, l1, l2 in zip(f, e, np.roll(e, 1)):
            h[v] = min(h[v], l1, l2)
    hl = h[i1]
    r['sapma_max'] = float(d.max()) if len(d) else 0.0
    r['sapma_max_goreli'] = float((d / hl).max()) if len(d) else 0.0
    r['sapma_gt_1e-6_goreli'] = int((d / hl > 1e-6).sum())
    r['esleme_birebir'] = bool(len(set(j.tolist())) == len(j))
    # topoloji: yuzleri bolge-2 nokta indeksine cevir (en yakin esleme), dongu ters sirada esit mi
    m12 = {int(i1[q]): int(i2[j[q]]) for q in range(len(i1))}
    def anahtar(f): return tuple(sorted(int(x) for x in f))
    S2 = {anahtar(f): idx for idx, f in enumerate(F2)}
    esles, sira_ok, yon_ters = 0, 0, 0
    eksik = []
    perm = []
    for idx, f in enumerate(F1):
        g = [m12[int(v)] for v in f]
        q = S2.get(anahtar(g))
        if q is None:
            eksik.append(idx); continue
        esles += 1
        h2 = [int(x) for x in F2[q]]
        n = len(g)
        rev = [g[0]] + g[1:][::-1]
        ok = any(h2[s:] + h2[:s] == rev for s in range(n))
        sira_ok += ok
        perm.append((idx, q))
    r['yuz_eslesen'] = esles; r['yuz_ters_dongu_ayni'] = sira_ok; r['yuz_eslesmeyen_1'] = len(eksik)
    r['yuz_eslesmeyen_2'] = len(F2) - esles
    r['yuz_sirasi_ayni'] = bool(all(i == q for i, q in perm)) and esles == len(F1) == len(F2)
    r['bit_ayni'] = bool(r['bit_ayni_nokta'] == len(i1) == len(i2) and sira_ok == len(F1) == len(F2))
    # eslesmeyen yuzlerin yeri (arayuz kenarina uzaklik icin x,y,z merkezi)
    if eksik:
        C = np.array([M1['points'][F1[i]].mean(0) for i in eksik])
        r['eslesmeyen_merkez_ornek'] = C[:5].tolist()
    print(json.dumps(r, indent=1))
    if js: json.dump(r, open(js, 'w'), indent=1)

if __name__ == '__main__':
    main()
