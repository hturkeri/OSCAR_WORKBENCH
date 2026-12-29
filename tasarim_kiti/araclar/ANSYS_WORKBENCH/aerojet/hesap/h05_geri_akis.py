"""Geri akış (merkez geri dolaşım bölgesi, CRZ).
Eksen: swirler ekseninde (x = 1,5–60 mm, 0,5 mm aralık) u_x < 0 olan aralık ve en küçük u_x.
Kesit: x = x0 düzleminde (|x − x0| < 0,5 mm hücreleri) geri debi = Σ_{u_x<0} ρ|u_x|V / ΣV · A,  net = Σ phi (yüz debisi) ; oran = geri/net.
  Önceki hava.py / geri_akis.py tanımıdır. karisim.py'nin geri debisi basamaklı yüzeyden alınır; dönen akış basamaktan girip çıktığı için ondan büyüktür.
Hacim: u_x < 0 olan hacim payı.
Swirler kanalı: x = −2…−6 mm'de, rs < r_uç + 0,9 mm içinde geri giden debi (alevin kanala girme tehlikesi)."""
import numpy as np
from aero_oku import YS
from h03_swirl_sayisi import kesit

def geri(s, m, A):
    """m hücrelerinde u_x < 0 olan kütle akısının A [mm2] alanına taşınmış debisi [g/s]."""
    u = s.al('U', 3)[m, 0]; return float((np.maximum(-u, 0) * s.al('rho')[m] * s.V[m]).sum() / s.V[m].sum() * A * 1e-3)

def hesapla(s):
    U = s.al('U', 3); gx = np.arange(1.5, 60.1, .5); V, _ = s.nokta(np.stack([gx, 0 * gx + YS, 0 * gx], 1)); n = gx[V[:, 0] < 0]
    d = {'eksen_geri_akış_x_mm': [float(n.min()), float(n.max())] if len(n) else None, 'eksende_geri_pay_%': 100 * len(n) / len(gx), 'eksen_min_ux_m_s': float(V[:, 0].min())}
    K = []
    for x0 in (6, 10, 15, 20, 28, 34, 40, 46, 52, 60, 85):
        k, i = s.kesit(x0); net = float((s.phi[k] * i).sum()); A = abs((s.Sf[k, 0] * i).sum()); g = geri(s, s.tup & (abs(s.x - x0) < .5), A); K.append({'x_mm': x0, 'geri_g_s': g, 'net_g_s': net, 'geri/net': g / net})
    for a, b in ((0, 30), (30, 50)):
        m = s.tup & (s.x > a) & (s.x < b); d['geri_akış_hacmi_x%d-%d_%%' % (a, b)] = float(100 * s.V[m & (U[:, 0] < 0)].sum() / s.V[m].sum())
    d['en_büyük_geri_debi_x<30_g_s'] = max(z['geri_g_s'] for z in K if z['x_mm'] < 30); ru = s.bilgi['r_uç_mm']; C = []
    for x0 in (-2., -3., -4., -5., -6.):
        z = kesit(s, x0, ru + .9); m = (abs(s.x - x0) < .3) & (s.rs < ru + .9); C.append({'x_mm': x0, 'geri_g_s': geri(s, m, z['alan_mm2']), 'net_g_s': z['debi_g_s'], 'min_ux_m_s': float(U[m, 0].min())})
    d['kanala_geri_debi_x-2_g_s'] = C[0]['geri_g_s']; d['kanala_geri_debi_x-4_g_s'] = C[2]['geri_g_s']; d['kesitler'] = K; d['swirler_kanalı'] = C
    return d
