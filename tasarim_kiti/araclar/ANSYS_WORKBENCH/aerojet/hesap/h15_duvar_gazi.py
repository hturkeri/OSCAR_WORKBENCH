"""Duvara komşu ilk hücredeki gaz sıcaklığı (yalnız yakıtlı koşular), alan ağırlıklı. METAL SICAKLIĞI DEĞİLDİR: duvarlar çözümde adyabatiktir,
metal sıcaklığı için katı ısı iletimi (CHT) gerekir. Yalnız "hangi yüzey sıcak gaz görüyor" sorusuna yanıt verir."""
import numpy as np

def hesapla(s):
    if not s.bilgi.get('yakıt_g_s'): return None
    T = s.al('T'); k = np.concatenate([np.arange(b, b + n) for a, (n, b) in s.yama.items() if a.startswith('wall')]); k = k[s.tup[s.own[k]]]; f = s.fc[k]; A = np.linalg.norm(s.Sf[k], axis=1); n = s.Sf[k] / A[:, None]; r = np.hypot(f[:, 1], f[:, 2]); t = T[s.own[k]]; d = {}
    kub = (n[:, 0] < -.6) & (f[:, 0] < 9) & (f[:, 0] > .5); go = np.hypot(f[:, 1] - 48, f[:, 2]) < 4.7
    for ad, m in {'kubbe': kub & ~go, 'göbek_ucu': go & (f[:, 0] > -8) & (f[:, 0] < 4), 'dış_liner_x<30': ~kub & (r > 55) & (f[:, 0] > 6) & (f[:, 0] < 30), 'dış_liner_x30-60': (r > 55) & (f[:, 0] > 30) & (f[:, 0] < 60), 'iç_liner_x<30': (r < 29.6) & (f[:, 0] > 6) & (f[:, 0] < 30), 'iç_liner_x30-60': (r < 29.6) & (f[:, 0] > 30) & (f[:, 0] < 60)}.items():
        if m.any(): d[ad] = {'ort_K': float((t[m] * A[m]).sum() / A[m].sum()), 'maks_K': float(t[m].max()), '>1500K_alan_%': float(100 * A[m & (t > 1500)].sum() / A[m].sum())}
    return d
