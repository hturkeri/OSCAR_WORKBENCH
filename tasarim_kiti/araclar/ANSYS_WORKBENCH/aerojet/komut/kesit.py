"""kesit.py <tur> [karşılaştırılacak tur] : z = 0 kesit resmi (kubbe + swirler ve bütün alev tüpü). Çizgiler STEP'ten gelir.
    py -3.11 aerojet\\komut\\kesit.py 13 12      -> turN/kesit.png"""
import argparse
from ortak import step
from cad_oku import kesit_yolu, step_oku
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import PathPatch
A = argparse.ArgumentParser(); A.add_argument('tur'); A.add_argument('onceki', nargs='?'); A.add_argument('--cikti'); A = A.parse_args()
y = step(A.tur); a = kesit_yolu(step_oku(y)[0]); b = kesit_yolu(step_oku(step(A.onceki))[0]) if A.onceki else None
fig, ax = plt.subplots(1, 3, figsize=(24, 10), gridspec_kw={'width_ratios': [2.05, 1, 1.35]})
for o, (xl, yl, t) in zip(ax, (((-22, 95), (22, 74), 'Alev tüpü'), ((-19, 12), (26, 70), 'Kubbe ve swirler'), ((-10, 7), (49.5, 66), 'Kanal çıkışı'))):
    o.set_facecolor('#aeb3bb'); o.add_patch(PathPatch(a, fc='#dcebf7', ec='#123a5e', lw=1.6))
    if b is not None: o.add_patch(PathPatch(b, fc='none', ec='#c2410c', lw=1.2, ls=(0, (5, 3))))
    o.set(xlim=xl, ylim=yl, aspect='equal'); o.set_title(t, fontsize=14); o.set_xlabel('x, motor ekseni (mm)', fontsize=12); o.set_ylabel('y (mm)', fontsize=12); o.grid(alpha=.25); o.axhline(48, color='#222', lw=.6, ls=':')
h = [plt.Rectangle((0, 0), 1, 1, fc='#aeb3bb', ec='#123a5e'), plt.Rectangle((0, 0), 1, 1, fc='#dcebf7', ec='#123a5e')]; e = ['Tur %s metal' % A.tur, 'Tur %s akış hacmi' % A.tur]
if b is not None: h.append(Line2D([], [], color='#c2410c', ls=(0, (5, 3)))); e.append('Tur %s' % A.onceki)
fig.legend(h, e, loc='lower center', ncol=3, fontsize=12); fig.suptitle('Tur %s, z = 0 kesiti' % A.tur, fontsize=16); fig.tight_layout(rect=(0, .05, 1, 1))
c = A.cikti or y.parent / 'kesit.png'; fig.savefig(c, dpi=100); print('yazıldı:', c)
