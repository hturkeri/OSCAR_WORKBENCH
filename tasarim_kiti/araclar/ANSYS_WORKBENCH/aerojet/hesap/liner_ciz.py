"""liner_ciz.py "<kayıt>": h17'nin metal sıcaklığını çizer -> sonuclar/<kayıt>_liner_kesit.png, _liner_egri.png, _liner_harita.png
    .venv\\Scripts\\python.exe aerojet\\hesap\\liner_ciz.py "Tur 12 it1200" [--kok ...] [--cikti ...]
1) z = 0 kesiti: CFD gaz sıcaklığı ve gerçek kalınlığında metal, aynı renk ölçeği (jet). Gri: hesaplanmayan katı (göbek/enjektör, çıkış kanalı).
2) x boyunca dış ve iç liner sıcaklığı: çevresel ortalama, en düşük–en yüksek bandı ve öteki iki h yöntemi.
3) Açılmış liner (x – açı) haritası. Vaka dosyalarını yalnız okur."""
import argparse, json, sys
from pathlib import Path
K = Path(__file__).resolve().parent; sys.path.insert(0, str(K))
import numpy as np
import h17_liner_sicakligi as h
from scipy.interpolate import LinearNDInterpolator
from scipy.spatial import Delaunay, cKDTree
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
plt.rcParams.update({'font.size': 17, 'axes.spines.top': False, 'axes.spines.right': False})


def kesit(s, M, R, ad, y):
    X, Y = np.meshgrid(np.arange(-9, 88, .1), np.arange(24, 73, .1)); P = np.stack([X, Y, 0 * X], -1).reshape(-1, 3)
    dv = np.concatenate([np.arange(b, b + n) for a, (n, b) in s.yama.items() if a.startswith('wall')]); dv = dv[abs(s.fc[dv, 2]) < 6]
    d, n = cKDTree(s.fc[dv]).query(P, k=3); f = dv[n]; w = 1 / (d + 1e-6) ** 2                             # duvar yüzlerinin akıştan dışa bakan yanı katıdır
    kati = ((np.einsum('ij,ikj->ik', P, s.Sf[f]) - np.einsum('ikj,ikj->ik', s.fc[f], s.Sf[f])) / np.linalg.norm(s.Sf[f], axis=2) * w).sum(1) > 0
    u = (abs(s.cc[:, 2]) < 3.5) & (s.x > -20) & (s.x < 96); T = LinearNDInterpolator(Delaunay(s.cc[u]), s.al('T')[u])(P); T[kati] = np.nan
    e, i = cKDTree(M['f']).query(P, k=6); q = np.einsum('ij,ikj->ik', P, M['n'][i]) - (M['f'][i] * M['n'][i]).sum(-1)     # q: sıcak yüzden metal içine derinlik [mm]
    t = M['t'][i] * 1e3; w = 1 / (e + .05) ** 2; w /= w.sum(1)[:, None]; z = np.clip(q / t, 0, 1); Tm = ((R['Th'][i] * (1 - z) + R['Tc'][i] * z) * w).sum(1); q, t = (q * w).sum(1), (t * w).sum(1)
    metal = (q > 0) & (q < t) & (e[:, 0] < 1.35)
    for d in M['delik']:                                                                                  # bu düzlemi kesen delikler boş kalır
        metal &= ~((abs(P[:, 1] - d['r']) < 4) & ((P[:, 0] - d['x']) ** 2 + (np.radians(d['aci']) * d['r']) ** 2 < d['A'] / np.pi))
    ince = np.isnan(T) & ~metal & (e[:, 0] < 2) & (q > -1.2) & (q < t + 1.2) & (P[:, 0] < h.X_SON - .5); T[ince] = s.al('T')[s.agac().query(P[ince])[1]]; T[metal] = 470   # kaba ağda duvar dibinde boş kalan pikseller komşu gazı alır; kalan katı gridir
    G = T.reshape(X.shape); Tm[~metal] = np.nan; Tm = Tm.reshape(X.shape)
    fig, ax = plt.subplots(figsize=(13.3, 8.6)); L = np.linspace(400, 2400, 101); ax.set_facecolor('#c4c7cc'); m = ax.contourf(X, Y, G, L, cmap='jet', extend='both'); ax.contourf(X, Y, Tm, L, cmap='jet', extend='both')
    ax.contour(X, Y, metal.reshape(X.shape).astype(float), [.5], colors='k', linewidths=1.3); ax.set(aspect='equal', xlabel='x (mm)', ylabel='r (mm)', xlim=(-9, 88), ylim=(24, 73)); ax.set_title('%s: gaz ve liner metali sıcaklığı' % ad, fontsize=21, pad=14)
    for x0, b, yy in ((20, 'dış', 70.6), (50, 'dış', 70.0), (68, 'dış', 64.5), (20, 'iç', 25.8), (47, 'iç', 25.8), (72, 'iç', 25.8)):
        k = (M['bolge'] == b) & (abs(M['x'] - x0) < 1.2) & (abs(M['aci']) < 2)
        if k.any(): ax.text(x0, yy, '%d K' % round(R['Tw'][k].mean()), ha='center', va='center', fontsize=17, bbox=dict(boxstyle='round,pad=.2', fc='white', ec='k', lw=.8))
    fig.colorbar(m, ax=ax, orientation='horizontal', label='Sıcaklık (K)', ticks=np.arange(400, 2401, 400), pad=.13, aspect=30); fig.tight_layout(); fig.savefig(y, dpi=110); plt.close(fig)


def egri(s, M, R, ad, y):
    D = {'Lefebvre boru': h.coz(s, h1_yontem='boru', h2_yontem='boru')[1]['Tw'], 'türbülanstan': h.coz(s, h1_yontem='k', h2_yontem='k')[1]['Tw']}; fig, ax = plt.subplots(2, 1, figsize=(11, 11.5), sharex=True, sharey=True)
    for a, b in zip(ax, ('dış', 'iç')):
        m = M['bolge'] == b; x0 = np.arange(6, 85.6, 1.); k = [m & (abs(M['x'] - z) < .75) for z in x0]; o = lambda q: [q[j] @ M['A'][j] / M['A'][j].sum() for j in k]
        a.fill_between(x0, [R['Tw'][j].min() for j in k], [R['Tw'][j].max() for j in k], color='#d1495b', alpha=.22, lw=0, label='çevre boyunca en düşük–en yüksek'); a.plot(x0, o(R['Tw']), color='#b3202f', lw=3, label='çevresel ortalama')
        for (g, q), l in zip(D.items(), ('--', ':')): a.plot(x0, o(q), color='#333', lw=2, ls=l, label='ortalama, h: ' + g)
        for z in s.siralar():
            if z['tip'] == b: a.axvline(z['x'], color='#2b6cb0', lw=1, alpha=.6)
        a.set_title('Dış liner' if b == 'dış' else 'İç liner', loc='left', fontsize=19); a.set_ylabel('Metal sıcaklığı (K)'); a.grid(alpha=.3)
    ax[0].legend(fontsize=14, loc='upper left', frameon=False); ax[0].set_ylim(450, 1400); ax[1].set_xlabel('x (mm); ince mavi çizgiler delik sıraları'); fig.suptitle(ad + ': liner metal sıcaklığı', fontsize=21); fig.tight_layout(); fig.savefig(y, dpi=100); plt.close(fig)


def harita(s, M, R, ad, y):
    fig, ax = plt.subplots(2, 1, figsize=(12, 13), sharex=True)
    for a, b in zip(ax, ('dış', 'iç')):
        m = M['bolge'] == b; X, Y = np.meshgrid(np.arange(6, 85.9, .2), np.arange(-22.5, 22.51, .2)); g = np.c_[M['x'][m], M['aci'][m]]; T = R['Tw'][m]; r0 = 60. if b == 'dış' else 29.; c = np.pi / 180 * r0
        G = np.concatenate([g, g + [0, 45], g - [0, 45]]) * [1, c]; T = np.tile(T, 3); Z = LinearNDInterpolator(Delaunay(G), T)(X, Y * c)
        for d in M['delik']:
            if d['tip'] == b:
                rr = np.sqrt(d['A'] / np.pi); da = (Y - d['aci'] + 22.5) % 45 - 22.5; Z[np.hypot(X - d['x'], np.radians(da) * d['r']) < rr] = np.nan
        a.set_facecolor('white'); L = np.linspace(500, 1200, 71); q = a.contourf(X, Y, Z, L, cmap='jet', extend='both'); a.set_ylabel('Açı (°)'); a.set_yticks(np.arange(-20, 21, 10)); a.set_title('Dış liner (beyaz: delikler)' if b == 'dış' else 'İç liner', loc='left', fontsize=19); fig.colorbar(q, ax=a, label='Metal sıcaklığı (K)', ticks=np.arange(500, 1201, 100))
    ax[1].set_xlabel('x (mm)'); fig.suptitle(ad + ': açılmış liner, 45° sektör', fontsize=21); fig.tight_layout(); fig.savefig(y, dpi=100); plt.close(fig)


if __name__ == '__main__':
    a = argparse.ArgumentParser(); a.add_argument('tur'); a.add_argument('--kok', default=str(K.parents[1])); a.add_argument('--cikti', default=str(K.parent / 'sonuclar')); a = a.parse_args()
    from aero_oku import Vaka
    T = json.loads((K / 'turlar.json').read_text('utf-8'))[a.tur]; s = Vaka(a.kok, T); M, R = h.coz(s); C = Path(a.cikti); C.mkdir(exist_ok=True); g = a.tur.replace(' ', '_')
    for f, u in ((kesit, 'kesit'), (egri, 'egri'), (harita, 'harita')): f(s, M, R, a.tur, C / ('%s_liner_%s.png' % (g, u))); print('yazıldı:', C / ('%s_liner_%s.png' % (g, u)))
