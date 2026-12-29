"""Hava debisi dağılımı.
Alev tüpü üç yüzeyle kapatılır (aero_oku._bolge); her açıklıktan geçen debi çözücünün kendi yüz debilerinin (phi) toplamıdır:
    m_i = Σ phi_f          pay_i = m_i / m_giriş
Delik alanı A = |Σ S_f| (deliğin orta kesiti), çap D = sqrt(4A/π).
Akış katsayısı  C_d = m_i / (A · sqrt(2 ρ Δp)),  Δp = halka tarafındaki toplam basınç − aynı x'te alev tüpündeki ortalama statik basınç.
Bölgeler: birincil x<30, ikincil 30–47,5, seyreltme 47,5–65, son x>65 mm (sıcak liner yüzünde)."""
import numpy as np

def hesapla(s):
    p, rho, U = s.al('p'), s.al('rho'), s.al('U', 3); pt = p + .5 * rho * (U ** 2).sum(1); g = s.giris; T = {}
    sw = s.kes_tip == 'swirler'; T['swirler'] = s.kes_q[sw].sum(); R = []
    for z in s.siralar():
        T[z['bolge']] = T.get(z['bolge'], 0) + z['q']
        h = s.dis_h[z['m']]; yak = s.dis & (abs(s.x - z['x']) < 3) & ((s.r > 60) if z['tip'] == 'dış' else (s.r < 29))
        ic = s.tup & (abs(s.x - z['x']) < 1.5); q = abs(s.kes_q[z['m']]); ro = (rho[h] * q).sum() / q.sum()
        dp = s.ort(pt, yak) - s.ort(p, ic); cd = z['q'] * 1e-3 / (z['A'] * 1e-6 * np.sqrt(2 * ro * dp)) if dp > 0 else None
        R.append({'liner': z['tip'], 'x_mm': z['x'], 'bölge': z['bolge'], 'sektörde_delik': len(z['d']), 'çap_mm': float(np.sqrt(4 * z['A'] / len(z['d']) / np.pi)),
                  'debi_g_s': z['q'], 'pay_%': 100 * z['q'] / g, 'jet_hızı_m_s': z['q'] * 1e-3 / (ro * z['A'] * 1e-6), 'dp_Pa': dp, 'Cd': cd})
    d = {'giriş_g_s': g, 'çıkış_g_s': s.cikis, 'açıklık_toplamı_g_s': s.kes_q.sum(), 'swirler_g_s': T['swirler'], 'swirler_payı_%': 100 * T['swirler'] / g}
    for b in ('birincil', 'ikincil', 'seyreltme', 'son'): d[b + '_payı_%'] = 100 * T.get(b, 0) / g
    d['birincil_bölge_havası_g_s'] = T['swirler'] + T.get('birincil', 0); y = s.bilgi.get('yakıt_g_s') or 0
    if y:
        d['fi_yalnız_swirler'] = y * 14.92 / T['swirler']; d['fi_swirler_birincil'] = y * 14.92 / d['birincil_bölge_havası_g_s']; d['fi_genel'] = y * 14.92 / g
    d['sıralar'] = R
    return d
