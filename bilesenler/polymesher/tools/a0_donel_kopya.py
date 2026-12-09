#!/usr/bin/env python3
"""A0 kanit deneyi (b), test amacli: periyodik bir sektor agini N kez dondurup tam halka polyMesh'e birlestirir.

a0_donel_kopya.py <sektorCase> <cikisCase> <A yamasi> <B yamasi> <N> [ax ay az ox oy oz]
Tekillestirme INDEKSLE yapilir (koordinat aramasi yok): polyMesher'in esledigi yuz ciftleri (A'nin i. yuzu <-> B'nin i.
yuzu; ilk nokta ortak, dongu ters) nokta ciftlerini verir. Kopya k'nin B noktasi = kopya k+1'in A noktasi; son kopya
ilkine kapanir. Donus yonu verinin kendisinden secilir (R(+aci) A'yi B'ye goturuyorsa +, yoksa -). Eksen uzerindeki
noktalar (r < 1e-9 x ag boyutu) ayrica raporlanir ve tum kopyalarda tek noktaya indirgenir.
"""
import sys, json, math
import numpy as np
sys.path.insert(0, __import__('os').path.dirname(__file__))
import a0_polymesh as P

def rot(ax, ang):
    ax = ax / np.linalg.norm(ax); K = np.array([[0, -ax[2], ax[1]], [ax[2], 0, -ax[0]], [-ax[1], ax[0], 0]])
    return np.eye(3) + math.sin(ang) * K + (1 - math.cos(ang)) * (K @ K)

def main():
    a = sys.argv[1:]
    M = P.oku(a[0]); out = a[1]; pa, pb = a[2], a[3]; N = int(a[4])
    ax = np.array([float(x) for x in a[5:8]]) if len(a) > 5 else np.array([1.0, 0, 0])
    o = np.array([float(x) for x in a[8:11]]) if len(a) > 8 else np.zeros(3)
    X = M['points']; nP = len(X); nC = M['nCells']
    sA, kA = P.patch_faces(M, pa); sB, kB = P.patch_faces(M, pb)
    assert kA == kB
    # nokta ciftleri yuz ciftlerinden (indeks)
    pair = {}
    for i in range(kA):
        fa, fb = M['faces'][sA + i], M['faces'][sB + i]
        n = len(fa); assert len(fb) == n
        for k in range(n):
            b, a_ = int(fb[(n - k) % n]), int(fa[k])
            if pair.get(b, a_) != a_: raise SystemExit('tutarsiz nokta cifti')
            pair[b] = a_
    Bpts = np.array(sorted(pair)); Apts = np.array([pair[b] for b in Bpts])
    ang = 2 * math.pi / N
    errs = {}
    for s in (1, -1):
        R = rot(ax, s * ang)
        errs[s] = float(np.abs((X[Apts] - o) @ R.T + o - X[Bpts]).max())
    sgn = min(errs, key=errs.get)
    R1 = rot(ax, sgn * ang)
    # eksen uzerindeki noktalar
    L = float(np.ptp(X, axis=0).max())
    r = np.linalg.norm(np.cross(X - o, ax / np.linalg.norm(ax)), axis=1)
    onAxis = np.where(r < 1e-9 * L)[0]
    # global numara: kopya k, yerel nokta v
    isB = np.zeros(nP, bool); isB[Bpts] = True
    own = np.where(~isB)[0]          # her kopyanin kendi noktalari (A dahil, B haric)
    loc = -np.ones(nP, np.int64); loc[own] = np.arange(len(own))
    nOwn = len(own)
    axisMap = {}
    def gid(k, v):
        if v in axisSet: return axisMap[v]
        if isB[v]:
            return ((k + 1) % N) * nOwn + loc[pair[v]]
        return k * nOwn + loc[v]
    axisSet = set(int(x) for x in onAxis)
    if axisSet:
        raise SystemExit('eksen uzerinde %d nokta: ozel durum (bu betik raporlar, birlestirmez)' % len(axisSet))
    pts = np.zeros((N * nOwn, 3))
    for k in range(N):
        Rk = rot(ax, sgn * ang * k)
        pts[k * nOwn:(k + 1) * nOwn] = (X[own] - o) @ Rk.T + o
    G = np.zeros((N, nP), np.int64)
    for k in range(N):
        G[k] = [gid(k, v) for v in range(nP)]
    nI = len(M['neighbour'])
    internal = []
    for k in range(N):
        for i in range(nI):
            internal.append((int(M['owner'][i]) + k * nC, int(M['neighbour'][i]) + k * nC, G[k][M['faces'][i]]))
        # A yuzu kopya k <-> B yuzu kopya k-1 : ic yuz (A yuzu sahibi kopya k hucresi)
        km = (k - 1) % N
        for i in range(kA):
            ca, cb = int(M['owner'][sA + i]) + k * nC, int(M['owner'][sB + i]) + km * nC
            f = G[k][M['faces'][sA + i]]
            if ca < cb: internal.append((ca, cb, f))
            else: internal.append((cb, ca, f[::-1].copy()))
    internal.sort(key=lambda t: (t[0], t[1]))
    faces = [t[2] for t in internal]; owner = [t[0] for t in internal]; neigh = [t[1] for t in internal]
    patches = []
    for n_, t, s, kk, e in M['patches']:
        if n_ in (pa, pb): continue
        st = len(faces)
        for k in range(N):
            for i in range(s, s + kk):
                faces.append(G[k][M['faces'][i]]); owner.append(int(M['owner'][i]) + k * nC)
        patches.append((n_, t, st, len(faces) - st, {kk2: vv for kk2, vv in e.items() if kk2 in ('inGroups',)}))
    used = np.zeros(len(pts), bool); used[np.concatenate(faces)] = True
    Mo = {'points': pts, 'faces': faces, 'owner': np.array(owner), 'neighbour': np.array(neigh), 'patches': patches, 'nCells': N * nC}
    P.yaz(out, Mo)
    # kapanis: kopya N-1'in B noktalarinin dondurulmus koordinati ile kopya 0'in A noktasi arasindaki fark (indeksle birlesti)
    RN = rot(ax, sgn * ang * N)
    kap = float(np.abs((X[Apts] - o) @ RN.T + o - X[Apts]).max())
    print(json.dumps({'kopya': N, 'aci_isareti': sgn, 'A->B_hata_+': errs[1], 'A->B_hata_-': errs[-1], 'nokta_cifti': len(Bpts),
                      'eksen_noktasi': len(onAxis), 'nokta': len(pts), 'kullanilmayan_nokta': int((~used).sum()), 'hucre': N * nC,
                      'yuz': len(faces), 'ic_yuz': len(neigh), 'kapanis_R^N_hata': kap}))

if __name__ == '__main__':
    main()
