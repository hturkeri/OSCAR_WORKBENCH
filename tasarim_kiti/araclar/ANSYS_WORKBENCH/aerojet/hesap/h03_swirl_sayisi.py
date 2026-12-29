"""Swirl sayısı ve swirler akış açısı. Kesit: x = x0 düzlemini izleyen ağ yüzleri, swirler ekseninden rs < 9,9 mm.
İntegraller çözücünün yüz debileriyle alınır (ρu_x dA = phi), bu yüzden kesit debisi swirler debisine eşit çıkar.
S (momentum)     = ∫ρ u_x u_t r dA / (R ∫ρ u_x² dA)         R = kesitteki en büyük akış yarıçapı
S (basınçlı)     = ∫ρ u_x u_t r dA / (R ∫(ρ u_x² + p − p_çevre) dA) ; p_çevre = kesitin dış kenarındaki basınç
Akış açısı       = atan(∫ṁ|u_t| / ∫ṁ u_x)
S (geometrik)    = 2/3 · (1 − z³)/(1 − z²) · tan θ,  z = r_göbek/r_uç   (kanat açısından; CFD'ye bağlı değildir)
İşaret yalnız dönüş yönüdür; burada mutlak değer verilir."""
import numpy as np
from aero_oku import YS

def kesit(s, x0, Rm):
    a, b = s.own[:s.ni], s.nei; f = s.fc[:s.ni]; r = np.hypot(f[:, 1] - YS, f[:, 2]); k = np.nonzero(((s.x[a] < x0) != (s.x[b] < x0)) & (r < Rm) & (abs(f[:, 0] - x0) < 3))[0]
    i = np.where(s.x[a[k]] < x0, 1., -1.); U, rho, p = s.al('U', 3), s.al('rho'), s.al('p'); o = lambda q: .5 * (q[a[k]] + q[b[k]]); u = o(U); r = r[k]
    q = s.phi[k] * i * 1e-3; A = s.Sf[k, 0] * i * 1e-6; ux = u[:, 0]; ut = (-f[k, 2] * u[:, 1] + (f[k, 1] - YS) * u[:, 2]) / r; pf = o(p)
    R = float(np.quantile(r, .999)); G = (q * ut * r).sum(); Ax = (q * ux).sum(); m = r > R - .5; pr = (pf[m] * A[m]).sum() / A[m].sum(); g = q > 0
    return {'x_mm': x0, 'R_mm': R, 'S': abs(G) / (R * Ax), 'S_basınçlı': abs(G) / (R * (Ax + ((pf - pr) * A).sum())), 'akış_açısı_derece': float(np.degrees(np.arctan2(abs((q * ut)[g].sum()), (q * ux)[g].sum()))),
            'ux_ort_m_s': float((q * ux)[g].sum() / q[g].sum()), 'ut_ort_m_s': float(abs((q * ut)[g].sum()) / q[g].sum()), 'debi_g_s': float(q.sum() * 1e3), 'alan_mm2': float(A.sum() * 1e6),
            '_': (A, ux, rho[a[k]], np.degrees(np.arctan2(f[k, 2], f[k, 1] - YS)) % 360, q)}

def hesapla(s):
    ru = s.bilgi['r_uç_mm']; L = [kesit(s, -2., 9.9), kesit(s, .9, 9.9)]; [z.pop('_') for z in L]; z = 4.6 / ru
    return {'S_x-2': L[0]['S'], 'S_x0,9': L[1]['S'], 'akış_açısı_x-2_derece': L[0]['akış_açısı_derece'], 'S_geometrik': 2 / 3 * (1 - z ** 3) / (1 - z ** 2) * np.tan(np.radians(s.bilgi['kanat_açısı'])), 'kesitler': L}
