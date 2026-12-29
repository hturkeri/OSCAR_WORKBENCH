"""Oda çıkışı (x ≈ 110 mm yaması). Bütün ortalamalar debi ağırlıklıdır.
T4 = Σṁ T/Σṁ ;  desen katsayısı PF = (T_maks − T4)/(T4 − T3) ;  profil katsayısı = (yarıçap bandı ortalaması en büyük − T4)/(T4 − T3), 10 bant.
Mach = U/sqrt(γRT), γ = 1,33 (sıcak) ya da 1,4 (soğuk), R = 287 J/kgK (kabul).
EI_CO = 1000·Y_CO/yakıt kütle oranı [g/kg yakıt].  Yanma verimi = 1 − (Y_CO·10,1 + Y_C12H26·44,1)/(Z·44,1)  (alt ısıl değerler MJ/kg; öteki yarı ürünler sayılmaz, bu yüzden üst sınırdır).
Yakıt kapanması = çıkıştaki toplam yakıt (Zmean akısı)/verilen yakıt. 1'den %10'dan fazla uzaksa 'güvenilir' = false: PF, EI_CO ve verim kullanılmamalıdır (bkz. h16)."""
import numpy as np

def hesapla(s):
    k = s.yama_yuz('outlet'); q = s.phi[k]; h = s.own[k]; o = lambda a: float((q * a[h]).sum() / q.sum()); T, U, p = s.al('T'), s.al('U', 3), s.al('p'); y = s.bilgi.get('yakıt_g_s') or 0
    v = np.linalg.norm(U, axis=1); g = 1.33 if y else 1.4; T4, T3 = o(T), s.bilgi['T3_K']; d = {'debi_g_s': float(q.sum()), 'T4_K': T4, 'hız_ort_m_s': o(v), 'Mach_ort': o(v / np.sqrt(g * 287 * T))}
    r = np.hypot(s.fc[k, 1], s.fc[k, 2]); u = U[h]; ut = (-s.fc[k, 2] * u[:, 1] + s.fc[k, 1] * u[:, 2]) / r; d['girdap_açısı_derece'] = float(np.degrees(np.arctan2((q * ut).sum(), (q * u[:, 0]).sum())))
    if not y: return d
    B = np.linspace(r.min(), r.max(), 11); L = [float((q[m] * T[h][m]).sum() / q[m].sum()) for a, b in zip(B[:-1], B[1:]) if (m := (r >= a) & (r <= b)).sum() > 1]
    d.update({'T_maks_K': float(T[h].max()), 'PF': (T[h].max() - T4) / (T4 - T3), 'profil_katsayısı': (max(L) - T4) / (T4 - T3)}); Z = o(s.al('Zmean')); d['fi_çıkış'] = Z / (1 - Z) * 14.92; d['yakıt_kapanması'] = Z * q.sum() / y
    d['güvenilir'] = bool(abs(d['yakıt_kapanması'] - 1) < .1)
    co, c2, f = s.al('fgm_Y_CO'), s.al('fgm_Y_CO2'), s.al('fgm_Y_NC12H26')
    if co is not None and f is not None: d.update({'Y_CO': o(co), 'Y_CO2': o(c2), 'EI_CO_g_kg': 1000 * o(co) / Z, 'yanmamış_C12H26_%': 100 * o(f) / Z, 'yanma_verimi_%': 100 * (1 - (o(co) * 10.1 + o(f) * 44.1) / (Z * 44.1))})
    return d
