"""Alev tüpündeki havanın kaynağı (hangi açıklıktan girdi?). Yüz debileriyle taşınım denklemi, difüzyonsuz (önceki hava.py yöntemi):
    c_P·Σṁ_giren = Σ ṁ_giren·c_komşu ;  giriş açıklığında c = 1
Her açıklık grubu için çözülür (GMRES). Sonuç: x dilimlerinde kütle yüzdesi. Toplam %100'e kapanmalı (denetim)."""
import numpy as np
from scipy import sparse
from scipy.sparse.linalg import spilu, LinearOperator, gmres

def hesapla(s):
    I = np.nonzero(s.tup)[0]; n = len(I); g = -np.ones(s.nc, int); g[I] = np.arange(n); p1, p2 = s.yama_yuz('periodic_1'), s.yama_yuz('periodic_2')
    a = np.r_[s.own[:s.ni], s.own[p1]]; b = np.r_[s.nei, s.own[p2]]; F = np.r_[s.phi[:s.ni], s.phi[p1]]; k = s.tup[a] & s.tup[b]; a, b, F = a[k], b[k], F[k]
    A, B, F = np.where(F < 0, b, a), np.where(F < 0, a, b), abs(F); gi = s.kes_q > 0; h = g[s.ic_h[gi]]; q = s.kes_q[gi]
    et = s.kes_tip.astype(object).copy()
    for z in s.siralar(): et[z['m']] = z['bolge']
    et = et[gi]; D = np.bincount(g[B], F, n) + np.bincount(h, q, n); D[D == 0] = 1
    M = sparse.eye(n, format='csr') - sparse.csr_matrix((F / D[g[B]], (g[B], g[A])), (n, n)); il = spilu(M.tocsc(), drop_tol=1e-3, fill_factor=8); P = LinearOperator(M.shape, il.solve); K = {}
    for ad in ('swirler', 'birincil', 'ikincil', 'seyreltme', 'son'):
        m = et == ad
        if m.any():
            K[ad], inf = gmres(M, np.bincount(h[m], q[m], n) / D, rtol=1e-6, restart=60, maxiter=20, M=P); assert inf == 0, ad
    x = s.x[I]; w = (s.al('rho') * s.V)[I]; T = sum(K.values()); L = []
    for u, v in ((0, 10), (10, 20), (20, 30), (30, 40), (40, 50), (50, 65)):
        m = (x >= u) & (x < v); L.append({'x_mm': '%d-%d' % (u, v), **{ad: float(100 * np.average(c[m], weights=w[m])) for ad, c in K.items()}, 'toplam': float(100 * np.average(T[m], weights=w[m]))})
    return {'dilimler_%': L}
