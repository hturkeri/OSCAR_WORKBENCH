"""liner_karsilastir.py "<kayıt 1>" "<kayıt 2>": iki kaydın h17 liner sıcaklık eğrileri üst üste -> sonuclar/<kayıt 2>_liner_fark.png
Yalnız sonuclar/*.json okur; önce iki kayıt için hepsi.py --hesap h17 çalıştırılmış olmalı."""
import json, sys
from pathlib import Path
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
C = Path(__file__).resolve().parents[1] / 'sonuclar'; plt.rcParams.update({'font.size': 17, 'axes.spines.top': False, 'axes.spines.right': False})
ad = sys.argv[1:3]; H = [json.loads((C / (a.replace(' ', '_') + '.json')).read_text('utf-8'))['h17_liner_sicakligi']['x_profili'] for a in ad]
fig, ax = plt.subplots(2, 1, figsize=(11, 11), sharex=True, sharey=True)
for a, b in zip(ax, ('dış', 'iç')):
    for h, l, r in zip(H, ad, ('#2b6cb0', '#c2410c')):
        x, o, u, d = zip(*h[b]); a.fill_between(x, d, u, color=r, alpha=.18, lw=0); a.plot(x, o, color=r, lw=3, label=l)
    a.set_title('Dış liner' if b == 'dış' else 'İç liner', loc='left', fontsize=19); a.set_ylabel('Metal sıcaklığı (K)'); a.grid(alpha=.3)
ax[0].legend(frameon=False, loc='lower right'); ax[1].set_xlabel('x (mm); çizgi çevresel ortalama, bant en düşük–en yüksek'); fig.suptitle('Liner metal sıcaklığı', fontsize=21); fig.tight_layout(); y = C / (ad[1].replace(' ', '_') + '_liner_fark.png'); fig.savefig(y, dpi=100); print('yazıldı:', y)
