"""liner_3b.py "<kayıt>": h17'nin metal sıcaklığını üç boyutlu liner üzerinde gösterir -> sonuclar/<kayıt>_liner_3b.png
    .venv\\Scripts\\python.exe aerojet\\hesap\\liner_3b.py "Tur 13 ortalama" [--kok ...] [--cikti ...]      (pyvista gerekir: pip install pyvista)
45° sektör motor ekseni (x) çevresinde sekiz kez çoğaltılır. Üstte dış linerin öndeki yarısı kaldırılmıştır: dış linerin sıcak yüzü, kubbe ve iç liner görünür.
Altta dış linerin dıştan görünüşü. Renk ölçeği 500–1200 K, jet; açılmış haritayla aynı. Vaka dosyalarını yalnız okur."""
import argparse, json, sys
from pathlib import Path
K = Path(__file__).resolve().parent; sys.path.insert(0, str(K))
import numpy as np
import h17_liner_sicakligi as h
from scipy.spatial import cKDTree


def sektor(s, M, R):
    """Metalin bütün yüzleri (sıcak, soğuk, delik kenarı): düğümler, yüz listesi, düğüm sıcaklığı."""
    w = np.concatenate([np.arange(b, b + n) for a, (n, b) in s.yama.items() if a.startswith('wall') and 'blade' not in a])
    w = w[(s.fc[w, 0] < h.X_SON) & (cKDTree(M['f']).query(s.fc[w])[0] < 1.6)]
    O, v = s.yuz_bas, s.yuz_nokta; L = [v[O[f]:O[f + 1]] for f in w]; u, k = np.unique(np.concatenate(L), return_inverse=True); n = np.array([len(l) for l in L])
    F = np.insert(k, np.cumsum(n) - n, n); P = s.P[u]; e, i = cKDTree(M['f']).query(P, k=8); g = 1 / (e + .3) ** 2; T = (R['Tw'][i] * g).sum(1) / g.sum(1)
    return P, F, T


def goruntu(s, M, R):
    """İki görüntü: dış linerin ön yarısı kaldırılmış ve dıştan."""
    import pyvista as pv
    P, F, T = sektor(s, M, R); pv.OFF_SCREEN = True
    def donen(a):
        c, q = np.cos(np.radians(a)), np.sin(np.radians(a)); m = pv.PolyData(np.stack([P[:, 0], P[:, 1] * c - P[:, 2] * q, P[:, 1] * q + P[:, 2] * c], 1), F); m['T'] = T; return m
    D = [donen(45 * j) for j in range(8)]; tam = D[0].merge(D[1:]).extract_surface().clip('x', origin=(h.X_SON - 1, 0, 0)).clip('-x', origin=(0, 0, 0))   # uçlar düzgün kesilir
    c = tam.cell_centers().points; ic = (np.hypot(c[:, 1], c[:, 2]) < 45) & (c[:, 0] > 4); G = []
    for L in ([tam.extract_cells(np.nonzero(ic)[0]), tam.extract_cells(np.nonzero(~ic)[0]).clip('z', origin=(0, 0, 0))], [tam]):
        p = pv.Plotter(window_size=(1500, 1250)); p.set_background('white')
        for m in L: p.add_mesh(m, scalars='T', cmap='jet', clim=(500, 1200), ambient=.82, diffuse=.2, specular=0, show_scalar_bar=False)
        p.camera_position = [(165, 85, 290), (41, 0, 0), (0, 1, 0)]; p.camera.zoom(1.2); G.append(p.screenshot(return_img=True)); p.close()
    return G


def ciz(s, M, R, ad, y):
    import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
    G = goruntu(s, M, R); fig, ax = plt.subplots(2, 1, figsize=(11, 19.5), layout='constrained')
    for a, g, u in zip(ax, G, ('Dış linerin ön yarısı kaldırıldı: iç liner ve dış linerin iç yüzü', 'Dış liner, dıştan')):
        a.imshow(g); a.axis('off'); a.set_title(u, fontsize=19)
    fig.colorbar(plt.cm.ScalarMappable(plt.Normalize(500, 1200), 'jet'), ax=ax, orientation='horizontal', aspect=35, pad=.01, ticks=range(500, 1201, 100)).set_label('Metal sıcaklığı (K)', fontsize=18)
    fig.axes[-1].tick_params(labelsize=16); fig.suptitle(ad + ': liner metal sıcaklığı', fontsize=23); fig.savefig(y, dpi=110); plt.close(fig)


if __name__ == '__main__':
    a = argparse.ArgumentParser(); a.add_argument('tur'); a.add_argument('--kok', default=str(K.parents[1])); a.add_argument('--cikti', default=str(K.parent / 'sonuclar')); a = a.parse_args()
    from aero_oku import Vaka
    T = json.loads((K / 'turlar.json').read_text('utf-8'))[a.tur]; s = Vaka(a.kok, T); M, R = h.coz(s); C = Path(a.cikti); C.mkdir(exist_ok=True); y = C / (a.tur.replace(' ', '_') + '_liner_3b.png'); ciz(s, M, R, a.tur, y); print('yazıldı:', y)
