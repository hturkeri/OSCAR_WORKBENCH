"""Yakıt-hava karışımı (yalnız yakıtlı koşular).
phi = Z/(1−Z)·14,92 (Z = Zmean, buhar yakıtın karışım oranı). Pencere: Z = 0,025–0,14 (phi ≈ 0,38–2,43), önceki karisim.py tanımı:
altı yakıtça fakir, üstü yanamayacak kadar zengin sayılır.
UYARI: Yakıt dengesi (h16) kapanmıyorsa Z ve phi olduğundan büyüktür.
Buharlaşma = ZSource·V. Karışmamışlık (yerel) = Zvar/(Z(1−Z)), yakıt ağırlıklı ortalama. Kesit karışmamışlığı = std(Z)/ort(Z), debi ağırlıklı, x = 100 mm."""
import numpy as np
from h06_alev_tutunma import DILIM

def hesapla(s):
    Z, f = s.al('Zmean'), s.fi()
    if f is None: return None
    rho, S, T, Zv = s.al('rho'), s.al('ZSource'), s.al('T'), s.al('Zvar'); ic = (s.r > 28.5) & (s.r < 67.5); D = []; mb = rho * s.V
    ev = np.maximum(S, 0) * s.V * 1e-9 * 1e3 if S is not None else None            # g/s
    for a, b in DILIM[:7]:
        m = ic & (s.x >= a) & (s.x < b); v = s.V[m]; z = Z[m]; D.append({'x_mm': '%d-%d' % (a, b), 'fi_kütle_ort': (lambda q: q / (1 - q) * 14.92)(s.ort(Z, m & s.tup, mb)), 'fakir_%': float(100 * v[z <= .025].sum() / v.sum()), 'pencerede_%': float(100 * v[(z > .025) & (z < .14)].sum() / v.sum()),
            'zengin_%': float(100 * v[z >= .14].sum() / v.sum()), 'buharlaşma_payı_%': float(100 * ev[m].sum() / ev.sum()) if ev is not None and ev.sum() > 0 else None})
    m = s.tup & (s.x > 0) & (s.x < 30); zm = s.ort(Z, m, mb); d = {'fi_x0-30_kütle_ort': zm / (1 - zm) * 14.92, 'zengin_hacim_x10-20_%': D[1]['zengin_%'], 'fi_maks': float(f.max())}
    if ev is not None and ev.sum() > 0:
        d.update({'buharlaşma_g_s': float(ev.sum()), 'buharlaşma_merkezi_x_mm': float((ev * s.x).sum() / ev.sum()), 'buharlaşma_fi>1,9_%': float(100 * ev[f > 1.9].sum() / ev.sum()), 'buharlaşma_fi>4_%': float(100 * ev[f > 4].sum() / ev.sum())})
    w = rho * Z * s.V * s.tup; d['yerel_karışmamışlık'] = float((w * Zv / np.maximum(Z * (1 - Z), 1e-9))[Z > 1e-3].sum() / w[Z > 1e-3].sum()) if Zv is not None else None
    k, i = s.kesit(100); q = s.phi[k] * i; z = Z[s.yukari(k)]; zo = (q * z).sum() / q.sum(); d['kesit_karışmamışlığı_x100'] = float(np.sqrt((abs(q) * (z - zo) ** 2).sum() / abs(q).sum()) / zo); N = []
    for x0 in (10, 20, 30, 50, 85, 100):
        k, i = s.kesit(x0); q = s.phi[k] * i; z = Z[s.yukari(k)]; N.append({'x_mm': x0, 'net_yakıt_buharı_g_s': float((q * z).sum())})
    d['dilimler'] = D; d['yakıt_akısı'] = N
    return d
