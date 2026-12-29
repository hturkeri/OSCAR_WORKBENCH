"""Sprey (çözücü günlüğündeki sprayCloud bloklarından, vakanın zamanındaki son blok).
Parsel kaybı = duvara yapışan/çıkan + çıkıştan kaçan parsellerin kütlesi / verilen kütle."""
import re

def hesapla(s):
    if not s.bilgi.get('yakıt_g_s'): return None
    L = s.gunluk(); i = L.rfind('Cloud: sprayCloud\n')
    if i < 0: return None
    b = L[i:i + 6000]; g = lambda k: (lambda m: float(m[1]) if m else None)(re.search(k + r'\s*=\s*([-\d.e+]+)', b)); d = {}
    d['havadaki_parsel'] = g('Current number of parcels'); d['havadaki_kütle_mg'] = (g('Current mass in system') or 0) * 1e6; ver = g('mass introduced') or 0; d['verilen_kütle_mg'] = ver * 1e6; d['buharlaşan_kütle_mg'] = (g('Mass transfer phase change') or 0) * 1e6
    d['buharlaşan_%'] = 100 * d['buharlaşan_kütle_mg'] / d['verilen_kütle_mg'] if ver else None
    kayip = sum(float(m[2]) for m in re.finditer(r'- (?:escape|stick)\s*=\s*(\d+),\s*([-\d.e+]+)', b)); d['parsel_kaybı_%'] = 100 * kayip / ver if ver else None
    m = re.search(r'D10, D32, Dmax \(mu\)\s*=\s*([\d.]+), ([\d.]+)', b); d['D32_mikron'] = float(m[2]) if m else None
    p = g(r'Liquid penetration 95% mass \(m\)'); d['sıvı_nüfuzu_%95_mm'] = p * 1e3 if p else None; m = re.search(r'Temperature min/max\s*=\s*([\d.]+), ([\d.]+)', b); d['damla_sıcaklığı_K'] = [float(m[1]), float(m[2])] if m else None
    m = re.search(r'FGM spray transfer \[kg/s\]: ([\d.e+-]+)', b); d['gaza_geçen_yakıt_g_s'] = float(m[1]) * 1e3 if m else None
    return d
