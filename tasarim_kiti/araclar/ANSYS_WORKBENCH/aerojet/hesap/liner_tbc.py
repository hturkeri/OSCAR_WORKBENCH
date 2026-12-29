"""liner_tbc.py "<kaplamalı kayıt>": kaplamanın (YSZ + bağ kaplaması) metal sıcaklığına etkisi, aynı CFD alanıyla kaplamalı ve kaplamasız
    .venv\\Scripts\\python.exe aerojet\\hesap\\liner_tbc.py "Tur 13 ortalama TBC" [--kok ...] [--cikti ...] [--uc_boyut_yok]
Çıktı: <kayıt>_liner_tbc_egri.png (x boyunca çevresel ortalamalar: YSZ yüzeyi, bağ kaplaması, metal, kaplamasız metal) ve
<kayıt>_liner_tbc_3b.png (solda kaplamasız, sağda kaplamalı METAL sıcaklığı; pyvista gerekir). Kayıtta "h17": {"ysz_mm": .., "bag_mm": ..} olmalı."""
import argparse, json, sys
from pathlib import Path
K = Path(__file__).resolve().parent; sys.path.insert(0, str(K))
import numpy as np
import h17_liner_sicakligi as h
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
plt.rcParams.update({'font.size': 17, 'axes.spines.top': False, 'axes.spines.right': False})


def egri(M, R, R0, ad, y):
    fig, ax = plt.subplots(2, 1, figsize=(11, 13), sharex=True, sharey=True); x0 = np.arange(6, 85.6, 1.)
    for a, b in zip(ax, ('dış', 'iç')):
        k = [(M['bolge'] == b) & (abs(M['x'] - z) < .75) for z in x0]; o = lambda q: [q[j] @ M['A'][j] / M['A'][j].sum() for j in k]
        a.plot(x0, o(R['Ts']), color='#e07b00', lw=3, label='YSZ yüzeyi (gaza bakan)'); a.plot(x0, o((R['Tb'] + R['Th']) / 2), color='#6b4fa0', lw=2.5, ls='--', label='bağ kaplaması')
        a.fill_between(x0, [R['Tw'][j].min() for j in k], [R['Tw'][j].max() for j in k], color='#2b6cb0', alpha=.18, lw=0); a.plot(x0, o(R['Tw']), color='#2b6cb0', lw=3, label='metal, kaplamalı'); a.plot(x0, o(R0['Tw']), color='#b3202f', lw=3, label='metal, kaplamasız')
        a.set_title('Dış liner' if b == 'dış' else 'İç liner', loc='left', fontsize=19); a.set_ylabel('Sıcaklık (K)'); a.grid(alpha=.3)
    ax[0].legend(frameon=False, fontsize=15, loc='lower right'); ax[1].set_xlabel('x (mm); çevresel ortalama, mavi bant kaplamalı metalde en düşük–en yüksek'); fig.suptitle(ad, fontsize=21); fig.tight_layout(); fig.savefig(y, dpi=100); plt.close(fig)


def uc_boyut(s, M, R, R0, ad, y):
    from liner_3b import goruntu
    fig, ax = plt.subplots(2, 2, figsize=(16, 14.6), layout='constrained')
    for j, (r, u) in enumerate(((R0, 'Kaplamasız'), (R, 'Kaplamalı'))):
        for a, g in zip(ax[:, j], goruntu(s, M, r)): a.imshow(g); a.axis('off')
        ax[0, j].set_title(u, fontsize=23)
    c = fig.colorbar(plt.cm.ScalarMappable(plt.Normalize(500, 1200), 'jet'), ax=ax, orientation='horizontal', aspect=40, pad=.01, ticks=range(500, 1201, 100)); c.set_label('Metal sıcaklığı (K)', fontsize=20); c.ax.tick_params(labelsize=18)
    fig.suptitle(ad, fontsize=25); fig.savefig(y, dpi=100); plt.close(fig)


if __name__ == '__main__':
    a = argparse.ArgumentParser(); a.add_argument('tur'); a.add_argument('--kok', default=str(K.parents[1])); a.add_argument('--cikti', default=str(K.parent / 'sonuclar')); a.add_argument('--uc_boyut_yok', action='store_true'); a = a.parse_args()
    from aero_oku import Vaka
    T = json.loads((K / 'turlar.json').read_text('utf-8'))[a.tur]; v = T['h17']; s = Vaka(a.kok, T); M, R = h.coz(s); _, R0 = h.coz(s, ysz_mm=0., bag_mm=0.); C = Path(a.cikti); C.mkdir(exist_ok=True); g = str(C / a.tur.replace(' ', '_'))
    ad = '%s: %s mm YSZ + %s mm bağ kaplaması' % (a.tur.replace(' TBC', ''), *(str(v[k]).replace('.', ',') for k in ('ysz_mm', 'bag_mm'))); egri(M, R, R0, ad, g + '_liner_tbc_egri.png'); print('yazıldı:', g + '_liner_tbc_egri.png')
    if not a.uc_boyut_yok: uc_boyut(s, M, R, R0, ad, g + '_liner_tbc_3b.png'); print('yazıldı:', g + '_liner_tbc_3b.png')
