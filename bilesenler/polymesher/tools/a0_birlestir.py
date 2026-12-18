#!/usr/bin/env python3
"""A0 kanit deneyi (test amacli): iki bolge agini arayuz yamasinda (nokta koordinatlari bit-aynı) tek polyMesh'e birlestirir.

a0_birlestir.py <bolge1Case> <bolge2Case> <cikisCase> [yama=arayuz_1]
Bolge 2'nin arayuz noktalari bolge 1'inkilere bit-aynı koordinatla eslenir; arayuz yuzleri ic yuz olur (owner: bolge 1
hucresi, neighbour: bolge 2 hucresi). Ic yuzler (owner, neighbour) sirasina dizilir (ust ucgen sira); ayni adli yamalar
birlesir. Eslenemeyen nokta / yuz varsa durur (kosul: bit-aynılık).
"""
import sys, json
import numpy as np
sys.path.insert(0, __import__('os').path.dirname(__file__))
import a0_polymesh as P

def main():
    c1, c2, out = sys.argv[1:4]
    ad = sys.argv[4] if len(sys.argv) > 4 else 'arayuz_1'
    A, B = P.oku(c1), P.oku(c2)
    nP1, nC1 = len(A['points']), A['nCells']
    sA, kA = P.patch_faces(A, ad); sB, kB = P.patch_faces(B, ad)
    if kA != kB: raise SystemExit('arayuz yuz sayilari farkli: %d / %d' % (kA, kB))
    key1 = {}
    for f in A['faces'][sA:sA + kA]:
        for v in f: key1[A['points'][v].tobytes()] = int(v)
    # bolge 2 nokta eslemesi
    pmap = np.full(len(B['points']), -1, np.int64)
    ib = np.unique(np.concatenate(B['faces'][sB:sB + kB]))
    for v in ib:
        k = B['points'][v].tobytes()
        if k not in key1: raise SystemExit('bolge 2 arayuz noktasi %d bolge 1de bit-aynı yok' % v)
        pmap[v] = key1[k]
    rest = np.where(pmap < 0)[0]
    pmap[rest] = nP1 + np.arange(len(rest))
    pts = np.vstack([A['points'], B['points'][rest]])
    # arayuz yuzleri: bolge 1 yuzu -> bolge 2 hucresi
    fk2 = {}
    for i in range(kB):
        f = B['faces'][sB + i]
        fk2[tuple(sorted(int(pmap[v]) for v in f))] = int(B['owner'][sB + i])
    internal = []  # (owner, neigh, face)
    nI1, nI2 = len(A['neighbour']), len(B['neighbour'])
    for i in range(nI1): internal.append((int(A['owner'][i]), int(A['neighbour'][i]), A['faces'][i]))
    for i in range(nI2):
        o, n = int(B['owner'][i]) + nC1, int(B['neighbour'][i]) + nC1
        internal.append((o, n, pmap[B['faces'][i]]))
    for i in range(kA):
        f = A['faces'][sA + i]
        c2 = fk2.get(tuple(sorted(int(v) for v in f)))
        if c2 is None: raise SystemExit('arayuz yuzu %d bolge 2de yok' % i)
        internal.append((int(A['owner'][sA + i]), c2 + nC1, f))
    internal.sort(key=lambda t: (t[0], t[1]))
    faces = [t[2] for t in internal]; owner = [t[0] for t in internal]; neigh = [t[1] for t in internal]
    # yamalar (ada gore birlesik; sira: bolge 1 sirasi, sonra yalniz bolge 2'de olanlar)
    names = [p[0] for p in A['patches'] if p[0] != ad] + [p[0] for p in B['patches'] if p[0] != ad and p[0] not in [q[0] for q in A['patches']]]
    patches = []
    for nm in names:
        start = len(faces); tip, ek = 'patch', {}
        for M, off, mp in ((A, 0, None), (B, nC1, pmap)):
            for n, t, s, k, e in M['patches']:
                if n != nm: continue
                tip, ek = t, {kk: vv for kk, vv in e.items() if kk not in ('type', 'nFaces', 'startFace')}  # cyclic anahtarlari (neighbourPatch, transform, ...) korunur
                for i in range(s, s + k):
                    faces.append(M['faces'][i] if mp is None else mp[M['faces'][i]]); owner.append(int(M['owner'][i]) + off)
        patches.append((nm, tip, start, len(faces) - start, ek))
    M = {'points': pts, 'faces': [np.asarray(f, np.int64) for f in faces], 'owner': np.array(owner), 'neighbour': np.array(neigh),
         'patches': patches, 'nCells': nC1 + B['nCells']}
    P.yaz(out, M)
    r = {'nokta': len(pts), 'hucre': M['nCells'], 'yuz': len(faces), 'ic_yuz': len(neigh), 'arayuz_yuzu': kA, 'ortak_nokta': int(len(ib)),
         'hucre_1': nC1, 'hucre_2': B['nCells']}
    print(json.dumps(r))

if __name__ == '__main__':
    main()
