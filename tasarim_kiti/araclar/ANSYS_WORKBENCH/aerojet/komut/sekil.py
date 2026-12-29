"""sekil.py "<kayıt>" : hesap/turlar.json'daki kaydın kesit resimleri -> sonuclar/<kayıt>_kesit.png
    .venv\\Scripts\\python.exe aerojet\\komut\\sekil.py "Tur 13 it500"
Satırlar: eksenel hız (beyaz çizgi u_x = 0); reaktif kayıtta ayrıca sıcaklık ve φ (siyah çizgi φ = 1). Sütunlar: swirler ekseni ve birincil delik düzlemi.
Renk aralıkları sabittir, turlar yan yana karşılaştırılabilir. Vaka dosyalarını yalnız okur."""
import json
from ortak import AERO, KOK, dur, sys
sys.path.insert(0, str(AERO / 'hesap'))
import numpy as np
from aero_oku import Vaka
from scipy.interpolate import LinearNDInterpolator
from scipy.spatial import Delaunay, cKDTree
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
if len(sys.argv) < 2: dur('kayıt adı verin, örnek: "Tur 12 it500"')
ad = sys.argv[1]; T = json.loads((AERO / 'hesap/turlar.json').read_text('utf-8'))
if ad not in T: dur('"%s" turlar.json içinde yok; önce tur.py kayit' % ad)
s = Vaka(KOK, T[ad]); U = s.al('U', 3); Q = [('Eksenel hız u_x (m/s)', U[:, 0], -60, 120)]; fi = s.fi()
if T[ad]['tip'] == 'reaktif': Q += [('Sıcaklık (K)', s.al('T'), 400, 2400)] + ([('φ (buhar)', np.minimum(fi, 9), 0, 4)] if fi is not None else [])
X, Y = np.meshgrid(np.arange(-16, 96, .2), np.arange(27, 70, .2))
dv = np.concatenate([np.arange(b, b + n) for a, (n, b) in s.yama.items() if a.startswith('wall')]); duvar = cKDTree(s.fc[dv])
aci = [d['aci'] for d in s.acik() if d['tip'] == 'dış' and d['x'] < 30 and d['kenar'] < 22.45]; a1 = min(map(abs, aci)) if aci else 11.25
fig, ax = plt.subplots(len(Q), 2, figsize=(19, 4.6 * len(Q) + .6), squeeze=False)
for j, (th, bas) in enumerate(((0., 'swirler ekseni düzlemi'), (a1, 'birincil delik düzlemi (%.1f°)' % a1))):
    c, z = np.cos(np.radians(th)), np.sin(np.radians(th)); P = np.stack([X, Y * c, Y * z], -1).reshape(-1, 3)
    d, n = duvar.query(P, k=3); f = dv[n]; w = 1 / (d + 1e-6) ** 2                                     # metal: en yakın duvar yüzlerinin akıştan dışa bakan yanında kalan noktalar
    bos = ((np.einsum('ij,ikj->ik', P, s.Sf[f]) - np.einsum('ikj,ikj->ik', s.fc[f], s.Sf[f])) / np.linalg.norm(s.Sf[f], axis=2) * w).sum(1).reshape(X.shape) > 0
    u = abs(s.cc[:, 2] * c - s.cc[:, 1] * z) < 3.5; u &= (s.cc[:, 0] > -20) & (s.cc[:, 0] < 100); G = Delaunay(s.cc[u])      # düzleme yakın hücre merkezleri arasında doğrusal ara değer
    def g(q):
        q = LinearNDInterpolator(G, q[u])(P).reshape(X.shape); q[bos] = np.nan; return q
    ux = g(U[:, 0])
    for i, (e, q, lo, hi) in enumerate(Q):
        o = ax[i, j]; m = o.contourf(X, Y, g(q), np.linspace(lo, hi, 101), cmap='jet', extend='both'); fig.colorbar(m, ax=o, label=e, ticks=np.linspace(lo, hi, 7 if lo < 0 else 5)); o.contour(X, Y, ux, [0], colors='w', linewidths=.9)
        if e.startswith('φ'): o.contour(X, Y, g(q), [1], colors='k', linewidths=.9)
        o.set(aspect='equal', xlabel='x (mm)', ylabel='r (mm)', title='%s, %s' % (ad, bas)); o.set_facecolor('#c9ccd1')
fig.tight_layout(); y = AERO / 'sonuclar' / (ad.replace(' ', '_') + '_kesit.png'); fig.savefig(y, dpi=100); print('yazıldı:', y)
