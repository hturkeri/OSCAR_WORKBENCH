"""Delik jetleri: momentum akısı oranı ve nüfuz.
J = (ρU²)_jet/(ρU²)_ana akış ; jet: delikteki debi ortalaması; ana akış: deliğin 3 mm önündeki kesitte eksenel net debi ve alan ortalaması yoğunluk.
Holdeman C = (S/H)·sqrt(J), S = delik aralığı (jet ucu yarıçapında), H = kanal yüksekliği (r_dış − 29).
En iyi karışım (Holdeman): karşılıklı sıralar C ≈ 1,25, tek taraf C ≈ 2,5, kaydırılmış karşılıklı C ≈ 5.
Nüfuz tahmini Y_maks = 1,15·D·sqrt(J)·sin90° (Lefebvre).  Ölçülen nüfuz: delik ekseninin düzleminde radyal hızın çıkıştaki değerin %20'sine düştüğü derinlik."""
import numpy as np

def hesapla(s):
    rho, U = s.al('rho'), s.al('U', 3); L = []
    for z in s.siralar():
        if z['x'] > 65: continue
        q = abs(s.kes_q[z['m']]); h = s.dis_h[z['m']]; rj = (rho[h] * q).sum() / q.sum(); A = z['A']; vj = z['q'] * 1e-3 / (rj * A * 1e-6); n = len(z['d']); D = float(np.sqrt(4 * A / n / np.pi)); x0 = z['x'] - D / 2 - 3
        k, i = s.kesit(x0); net = (s.phi[k] * i).sum() * 1e-3; m = s.tup & (abs(s.x - x0) < 1); ro = s.ort(rho, m); rd = np.interp(x0, *s.pro) - .5; Ak = np.pi / 8 * (rd ** 2 - 29 ** 2) * 1e-6; vm = net / (ro * Ak)
        J = rj * vj ** 2 / (ro * vm ** 2); H = rd - 29; R0 = np.interp(z['x'], *s.pro) - .5 if z['tip'] == 'dış' else 29.; S = 2 * np.pi * R0 / (8 * n); P = []
        for d in z['d']:
            a = np.radians(d['aci']); e = np.array([0, np.cos(a), np.sin(a)]); t = np.arange(.5, H, .5); yon = -1 if z['tip'] == 'dış' else 1; xs = z['x'] + np.arange(-3, 9.1, 1.); G = np.stack([xs[:, None] + 0 * t, (R0 + yon * t) * e[1] + 0 * xs[:, None], (R0 + yon * t) * e[2] + 0 * xs[:, None]], -1)
            V, _ = s.nokta(G.reshape(-1, 3)); w = (yon * (V * e).sum(1)).reshape(len(xs), -1).max(0); b = np.nonzero(w < .2 * w[:4].max())[0]; P.append(t[b[0]] if len(b) else H)
        L.append({'liner': z['tip'], 'x_mm': z['x'], 'çap_mm': D, 'jet_hızı_m_s': vj, 'J': J, 'Holdeman_C': S / H * np.sqrt(J), 'nüfuz_tahmin_mm': 1.15 * D * np.sqrt(J), 'nüfuz_ölçülen_mm': float(np.mean(P)), 'kanal_yüksekliği_mm': H})
    return {'sıralar': L}
