#!/usr/bin/env python3
"""A0 (test amacli): bir duzlem (ya da eksen etrafinda aci) komsulugundaki ic yuzlerde non-orthogonality / skewness
(OpenFOAM tanimlari: yuz merkezi / alan vektoru ucgen yelpazesi, hucre merkezi piramit agirlikli; skewness
|Cf - Xi| / |d|). a0_kalite.py <case> --duzlem px py pz nx ny nz --bant b   (bant: duzleme uzaklik, ag birimi)"""
import sys, json
import numpy as np
sys.path.insert(0, __import__('os').path.dirname(__file__))
import a0_polymesh as P

def geometri(M):
    X = M['points']; F = M['faces']
    Cf = np.zeros((len(F), 3)); Sf = np.zeros((len(F), 3))
    for i, f in enumerate(F):
        p = X[f]; c0 = p.mean(0); q = np.roll(p, -1, 0)
        s = 0.5 * np.cross(p - c0, q - c0); a = np.linalg.norm(s, axis=1)
        ct = (p + q + c0) / 3.0
        S = s.sum(0); n = S / max(np.linalg.norm(S), 1e-300)
        w = s @ n
        Cf[i] = (ct * w[:, None]).sum(0) / w.sum() if abs(w.sum()) > 0 else c0; Sf[i] = S
    nC = M['nCells']; own = M['owner']; nb = M['neighbour']; nI = len(nb)
    cnt = np.bincount(own, minlength=nC) + np.bincount(nb, minlength=nC)
    cE = (np.add.reduceat if False else None)
    cE = np.zeros((nC, 3))
    np.add.at(cE, own, Cf[:len(own)]); np.add.at(cE, nb, Cf[:nI]); cE /= cnt[:, None]
    V = np.zeros(nC); C = np.zeros((nC, 3))
    def acc(cells, sign, idx):
        pv = sign * np.einsum('ij,ij->i', Sf[idx], Cf[idx] - cE[cells]) / 3.0
        pc = 0.75 * Cf[idx] + 0.25 * cE[cells]
        np.add.at(V, cells, pv); np.add.at(C, cells, pv[:, None] * pc)
    acc(own, 1.0, np.arange(len(own))); acc(nb, -1.0, np.arange(nI))
    C /= V[:, None]
    return Cf, Sf, C, V

def main():
    a = sys.argv[1:]
    M = P.oku(a[0])
    Cf, Sf, C, V = geometri(M)
    nI = len(M['neighbour']); o = M['owner'][:nI]; n = M['neighbour']
    d = C[n] - C[o]
    cosang = np.einsum('ij,ij->i', d, Sf[:nI]) / (np.linalg.norm(d, axis=1) * np.linalg.norm(Sf[:nI], axis=1))
    no = np.degrees(np.arccos(np.clip(cosang, -1, 1)))
    t = np.einsum('ij,ij->i', Sf[:nI], Cf[:nI] - C[o]) / np.einsum('ij,ij->i', Sf[:nI], d)
    Xi = C[o] + t[:, None] * d
    sk = np.linalg.norm(Cf[:nI] - Xi, axis=1) / np.linalg.norm(d, axis=1)
    i = a.index('--duzlem'); p0 = np.array([float(x) for x in a[i + 1:i + 4]]); nn = np.array([float(x) for x in a[i + 4:i + 7]])
    nn /= np.linalg.norm(nn); b = float(a[a.index('--bant') + 1])
    dist = np.abs((Cf[:nI] - p0) @ nn)
    sel = dist < b
    on = dist < 1e-9 * b + 1e-12 * np.abs(p0).max()  # yuz merkezi duzlemde (arayuz yuzleri)
    r = {'hucre': int(M['nCells']), 'ic_yuz': int(nI), 'min_hacim': float(V.min()),
         'tum_nonortho_max': float(no.max()), 'tum_nonortho_ort': float(no.mean()), 'tum_skew_max': float(sk.max()),
         'bant_yuz': int(sel.sum()), 'bant_nonortho_max': float(no[sel].max()), 'bant_nonortho_ort': float(no[sel].mean()),
         'bant_nonortho_p95': float(np.percentile(no[sel], 95)), 'bant_skew_max': float(sk[sel].max()), 'bant_skew_ort': float(sk[sel].mean()),
         'duzlem_yuz': int(on.sum())}
    if on.sum():
        r.update({'duzlem_nonortho_max': float(no[on].max()), 'duzlem_nonortho_ort': float(no[on].mean()), 'duzlem_skew_max': float(sk[on].max())})
    print(json.dumps(r))

if __name__ == '__main__':
    main()
