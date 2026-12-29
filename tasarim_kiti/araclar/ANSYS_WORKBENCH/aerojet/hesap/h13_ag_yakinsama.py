"""Ağ ve yakınsama: hücre sayısı, y+ (son kayıt, yama ortalaması), kütle dengesi, son 100 iterasyonun ilk kalıntı ortalaması,
giriş basıncının son 200 iterasyondaki oynaması (std/kayıp).  "oturmuş" = oynama ≤ %2 ve |giriş+yakıt−çıkış| ≤ %0,5 (bu klasörde seçilen eşikler)."""
import re, numpy as np

def hesapla(s):
    d = {'hücre': s.nc, 'iterasyon': round(float(s.t) * 1e5)}; y = s.bilgi.get('yakıt_g_s') or 0; f = sorted((s.C / 'postProcessing/yPlus').glob('*/yPlus.dat'), key=lambda f: float(f.parent.name))
    if f:
        z = [l.split() for g in f for l in g.read_text().splitlines() if l and l[0] != '#']; z = [l for l in z if float(l[0]) <= float(s.t) + 1e-9]
        if z: d['y+_ort'] = {l[1]: float(l[4]) for l in z if l[0] == z[-1][0]}
    d['kütle_farkı_%'] = 100 * (s.cikis - s.giris - y) / s.giris; se = s.seri('p_inlet')
    if se is not None: v = se[1][-200:]; d['basınç_oynaması_%'] = 100 * v.std() / (v.mean() - s.bilgi['p_çıkış_Pa'])
    L = s.gunluk()[-600000:]; R = {}
    for a, v in re.findall(r'Solving for (\w+), Initial residual = ([-\d.e+]+)', L): R.setdefault(a, []).append(float(v))
    d['ilk_kalıntı_son100'] = {a: float(np.mean(v[-100:])) for a, v in R.items()} if R else None
    if 'basınç_oynaması_%' in d: d['oturmuş'] = bool(d['basınç_oynaması_%'] <= 2 and abs(d['kütle_farkı_%']) <= .5)
    return d
