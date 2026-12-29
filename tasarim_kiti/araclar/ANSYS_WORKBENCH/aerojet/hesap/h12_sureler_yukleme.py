"""Kalış süresi, yükleme, ısı yoğunluğu, türbülans.
Kalış süresi τ = Σ ρV / ṁ (bölgedeki kütle / bölgeden geçen debi).
Yükleme θ = ṁ_hava/(V·p^1,8) [kg/(s·m³·atm^1,8)] (Lefebvre yükleme parametresinin sıcaklık çarpanı olmayan biçimi).
Isı yoğunluğu = ṁ_yakıt·44,1 MJ/kg/(V·p) [MW/(m³·atm)] (yakıtın tamamı yandı varsayımı; alev sönmüşse yazılmaz).
Türbülans şiddeti Tu = sqrt(2k/3)/|U| yerine kesit hızına bölünür: sqrt(2k/3)/U_ort. Karışma süresi = k/ε (kütle ortalamalı ortanca).
Damköhler = karışma süresi/kimyasal süre, kimyasal süre = ρ·C/ω_C, ω_C'nin en büyüğünün %1'inden büyük olduğu hücrelerde hacim ortancası."""
import numpy as np

def hesapla(s):
    rho, U, k, e, p = s.al('rho'), s.al('U', 3), s.al('k'), s.al('epsilon'), s.al('p'); M = rho * s.V * 1e-9; d = {}; b = {}
    for t, q in zip(s.kes_tip, s.kes_q): b[t] = b.get(t, 0) + q
    bir = b['swirler'] + sum(z['q'] for z in s.siralar() if z['bolge'] == 'birincil'); m = s.tup & (s.x < 30); V = s.V[s.tup].sum() * 1e-9; pa = s.ort(p, s.tup) / 101325; y = s.bilgi.get('yakıt_g_s') or 0
    d['alev_tüpü_hacmi_cm3'] = V * 1e6; d['kalış_süresi_tüm_ms'] = float(M[s.tup].sum() / (s.cikis * 1e-3) * 1e3); d['kalış_süresi_birincil_x<30_ms'] = float(M[m].sum() / (bir * 1e-3) * 1e3); d['yükleme'] = s.giris * 1e-3 / (V * pa ** 1.8)
    yan = y and s.al('T').max() > 1000
    if yan: d['ısı_yoğunluğu_MW_m3_atm'] = y * 1e-3 * 44.1 / (V * pa)
    if k is not None:
        um = float((M[m] * np.linalg.norm(U[m], axis=1)).sum() / M[m].sum()); d['hız_ort_x<30_m_s'] = um; d['türbülans_şiddeti_x<30_%'] = float(100 * (M[m] * np.sqrt(2 * k[m] / 3)).sum() / M[m].sum() / um); tm = k / np.maximum(e, 1e-12); d['karışma_süresi_x<30_ms'] = float(np.median(tm[m]) * 1e3)
        w, C = s.al('fgm_omega_C_kg_m3_s'), s.al('C')
        if yan and w is not None and w.max() > 1e-3:
            h = s.tup & (w > .01 * w.max()); o = np.argsort(q := (tm * w / np.maximum(rho * C, 1e-12))[h]); c = np.cumsum(s.V[h][o]); d['Damköhler_ortanca'] = float(q[o][np.searchsorted(c, c[-1] / 2)])
    return d
