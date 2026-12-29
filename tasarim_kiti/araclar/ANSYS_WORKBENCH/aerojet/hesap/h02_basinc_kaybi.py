"""Basınç kaybı.
Statik: 100·(p_giriş − p_çıkış)/p_giriş ; p'ler yama alan ortalaması (önceki raporlardaki tanım).
Toplam: 100·(pt_giriş − pt_çıkış)/pt_giriş ; pt = p + ρU²/2, debi ağırlıklı (yama komşusu hücrelerden).
Liner: alev tüpünün iki yanı arasındaki fark, x = 20–45 mm.  Seri varsa son 200 iterasyonun ortalaması ve oynaması da verilir."""
import numpy as np

def hesapla(s):
    p, rho, U = s.al('p'), s.al('rho'), s.al('U', 3); pt = p + .5 * rho * (U ** 2).sum(1); d = {}
    def yama(ad):
        k = s.yama_yuz(ad); A = np.linalg.norm(s.Sf[k], axis=1); h = s.own[k]; q = abs(s.phi[k]); return (p[h] * A).sum() / A.sum(), (pt[h] * q).sum() / q.sum()
    (p1, t1), (p2, t2) = yama('inlet'), yama('outlet'); se = s.seri('p_inlet'); pc = s.bilgi['p_çıkış_Pa']
    if se is not None:
        z = se[1]; p1 = z[-1]; d['p_giriş_son200_ort_Pa'] = z[-200:].mean(); d['p_giriş_son200_std_Pa'] = z[-200:].std(); d['statik_kayıp_son200_%'] = 100 * (1 - pc / z[-200:].mean())
    d.update({'p_giriş_Pa': p1, 'p_çıkış_Pa': pc, 'dp_Pa': p1 - pc, 'statik_kayıp_%': 100 * (1 - pc / p1), 'pt_giriş_Pa': t1, 'pt_çıkış_Pa': t2, 'toplam_kayıp_%': 100 * (1 - t2 / t1)})
    a = s.dis & (s.x > 20) & (s.x < 45); b = s.tup & (s.x > 20) & (s.x < 45); d['liner_dp_Pa'] = s.ort(p, a) - s.ort(p, b); d['liner_dp_%'] = 100 * d['liner_dp_Pa'] / t1
    return d
