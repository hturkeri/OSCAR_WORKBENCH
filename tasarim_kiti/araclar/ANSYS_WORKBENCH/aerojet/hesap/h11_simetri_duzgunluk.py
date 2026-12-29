"""Swirler çıkış düzgünlüğü ve vorteks simetrisi.
Düzgünlük γ = 1 − Σ|u − ū|A/(2ūΣA), x = −2 mm, u_x (rs < R). CoV = 45° dilimlerdeki debinin std/ort'u.
Ayna farkı: swirler ekseni düzleminde (z = 0) üst ve alt yarının farkı, 1,5 < x < 19, rs < 18,9 mm:
  100·rms|(u_x,u_r)_üst − (u_x,u_r)_alt| / rms|ortalama|   (önceki ayna.py tanımı; o betik 0,05 mm ızgara ve üç açı ortalaması, bu 0,5 mm en yakın hücre kullanır)
Sıfır = tam simetrik."""
import numpy as np
from aero_oku import YS
from h03_swirl_sayisi import kesit

def hesapla(s):
    A, u, _, th, q = kesit(s, -2., 9.9)['_']; ub = (u * A).sum() / A.sum(); g = np.histogram(th, np.arange(0, 361, 45), weights=q)[0]
    d = {'düzgünlük_gama_x-2': float(1 - (abs(u - ub) * A).sum() / (2 * abs(ub) * A.sum())), 'CoV_45°_dilim_%': float(100 * g.std() / g.mean())}
    x, r = np.meshgrid(np.arange(1.5, 19.01, .5), np.arange(.5, 18.9, .5)); f = lambda t: np.mean([s.nokta(np.stack([x, YS + r * np.cos(a), r * np.sin(a)], -1).reshape(-1, 3))[0] @ np.array([[1, 0], [0, np.cos(a)], [0, np.sin(a)]]) for a in np.radians([t - 5, t, t + 5])], 0)
    a, b = f(0), f(180); d['ayna_farkı_%'] = float(100 * np.sqrt(((a - b) ** 2).sum() / (((a + b) / 2) ** 2).sum())); return d
