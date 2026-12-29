"""Alev var mı, tutunuyor mu? (yalnız yakıtlı koşular)
Ölçüler: en yüksek sıcaklık; x dilimlerinde hacim ortalaması sıcaklık (28,5 < r < 67,5 mm, önceki alev.py tanımı) ve > 1500 K hacim payı;
C kaynağının ağırlık merkezi (alevin eksenel yeri).
Karar kuralı (bu klasörde seçilen eşikler, hepsi aşağıda sabit):
  SÖNDÜ       : en yüksek sıcaklık < 1000 K
  KUBBEYE YAKIN YANIYOR : x = 10–30 mm'de hacmin en az %30'u > 1500 K
  AŞAĞI KAYMIŞ: x = 30–50 mm'de hacmin en az %30'u > 1500 K, ama x = 10–30 mm'de %30'un altında
  ZAYIF       : bunların dışında, sıcak hücre var
Karar tek kayda bakar; "kalıcı mı?" sorusu için iki kayıt arasındaki değişim (zaman_degisimi.py) gerekir."""
import re
import numpy as np
ESIK_T, ESIK_PAY, ESIK_SON = 1500., 30., 1000.
DILIM = ((0, 10), (10, 20), (20, 30), (30, 40), (40, 50), (50, 65), (65, 80), (80, 95), (95, 111))

def hesapla(s):
    T, C, w = s.al('T'), s.al('C'), s.al('fgm_omega_C_kg_m3_s'); y = s.bilgi.get('yakıt_g_s') or 0
    if not y: return None
    ic = (s.r > 28.5) & (s.r < 67.5); D = []
    pay = lambda m: float(100 * s.V[m & (T > ESIK_T)].sum() / s.V[m].sum())
    for a, b in DILIM:
        m = ic & (s.x >= a) & (s.x < b); D.append({'x_mm': '%d-%d' % (a, b), 'T_ort_K': s.ort(T, m), 'T_maks_K': float(T[m].max()), '>1500K_%': pay(m)})
    a, b = pay(ic & (s.x >= 10) & (s.x < 30)), pay(ic & (s.x >= 30) & (s.x < 50)); tm = float(T.max())
    k = 'SÖNDÜ' if tm < ESIK_SON else 'KUBBEYE YAKIN YANIYOR' if a >= ESIK_PAY else 'AŞAĞI KAYMIŞ' if b >= ESIK_PAY else 'ZAYIF'
    d = {'karar': k, 'T_maks_K': tm, 'sıcak_pay_x10-30_%': a, 'sıcak_pay_x30-50_%': b, 'T_ort_x30-40_K': D[3]['T_ort_K']}
    if w is not None:
        q = np.maximum(w, 0) * s.V * s.tup
        if q.sum() > 0: d['alev_merkezi_x_mm'] = float((q * s.x).sum() / q.sum()); d['C_üretimi_x<30_%'] = float(100 * q[s.x < 30].sum() / q.sum())
    H = [(int(round(float(a) * 1e5)), float(b)) for a, b in re.findall(r'^Time = (\S+)$.*?^T gas min/max = \S+, (\S+)$', s.gunluk(), re.M | re.S)]
    d['T_maks_geçmişi_K'] = {i: v for i, v in H if i % 100 == 0 and i > H[-1][0] - 700}
    d['dilimler'] = D
    return d
