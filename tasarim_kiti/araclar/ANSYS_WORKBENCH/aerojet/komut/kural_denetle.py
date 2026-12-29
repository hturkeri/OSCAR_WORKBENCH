"""kural_denetle.py <tur no | cc.step> : zorunlu tasarım kurallarını STEP yüzeylerinden ölçer.
    py -3.11 aerojet\\komut\\kural_denetle.py 13
Kural sayıları kurallar.json'dan gelir. Tur numarası verilirse sonuç turN/kural.json'a da yazılır.
Çıkış kodu: 0 = ölçülen kuralların hepsi tamam, 2 = uymayan var ya da ölçülemedi."""
import argparse, collections, json, math
from ortak import KURAL, step, sys
import numpy as np
from cad_oku import *

A = argparse.ArgumentParser(); A.add_argument('tur'); A = A.parse_args()
Y = step(A.tur); S, AD = step_oku(Y); I = Isin(S); Z = KURAL['zorunlu']; R = {}; B = {}
def cos_sin(a): return math.cos(math.radians(a)), math.sin(math.radians(a))

# --- göbek ---
G = []
for F in yuzler(S):
    if swirler_eksenli(F) and BRepAdaptor_Surface(F).GetType() == GeomAbs_Cylinder: G.append((round(BRepAdaptor_Surface(F).Cylinder().Radius(), 4), *(round(k, 3) for k in (kutu(F)[0], kutu(F)[3]))))
rg = Z['gobek_yaricapi_mm']; g = [k for k in G if abs(k[0] - rg['değer']) <= rg['tolerans']]
ince = [k for k in G if k not in g and k[0] < rg['değer'] + 1.5 and k[2] > -13]          # göbek boyunca başka çaplı bölüm
x_uc = max((k[2] for k in g), default=None)
R['4 göbek'] = (bool(g) and not ince, 'r = %.1f mm düz silindir x %.2f…%.2f' % (rg['değer'], min(k[1] for k in g), x_uc) if g else 'r = %.1f mm silindir yok; bulunanlar %s' % (rg['değer'], sorted(set(G)))) if not ince else (False, 'göbekte farklı çaplar var: %s' % ince)

def cidar(x, a):
    """Kanalın dış cidarı: göbek çevresinden dışa giden ışının akıştan metale ilk geçişi (kanatlar elenir)."""
    c, s = cos_sin(a); r0 = rg['değer'] + .05
    for q in I((x, YS + r0 * c, r0 * s), (0, c, s), 15.):
        if swirler_eksenli(q[2]) and cikiyor(q, (0, c, s)): return q[0] + r0, q
    return None
def cidar_r(x):
    L = [z[0] for a in np.arange(1.3, 360, 15.5) if (z := cidar(x, a))]; return max(L) if L else None

# --- kalınlık: sıcak yüzden dik ışın, metalin öbür yüzüne kadar ---
K = collections.defaultdict(list); atlanan = collections.Counter()
def kalinlik(bolge, q, d):
    n = normal(*q[2:])
    if n is None: return
    n = n if n @ np.array(d) > 0 else -n; p = q[1]; k = I((p.X(), p.Y(), p.Z()), n, 25.)
    if not k and abs(math.degrees(math.atan2(p.Z() + 1.02 * n[2], p.Y() + 1.02 * n[1]))) > 22.5: atlanan[bolge] += 1; return      # ışın metalin içinde sektör dışına çıkıyor
    K[bolge].append((round(k[0][0], 4) if k else 99., round(p.X(), 2), round(math.hypot(p.Y(), p.Z()), 2)))
r_uc = cidar_r(-8.) or cidar_r(-9.); B['swirler uç yarıçapı (mm)'] = r_uc and round(r_uc, 3)
for x in np.arange(-13., 2.2, .1):
    for a in (0, 97, 180, 263):
        z = cidar(x, a)
        if z: kalinlik('swirler gömleği ve çan', z[1], (0, *cos_sin(a)))
for t in (0, 11.25, 20, 22.4):
    c, s = cos_sin(t)
    for r in np.arange(29.3, 66.8, .15):
        if math.hypot(r * c - YS, r * s) < (r_uc or 9) + .8: continue
        q = I((10., r * c, r * s), (-1, 0, 0))
        if q and q[0][1].X() > -1: kalinlik('kubbe sacı ve köşeler', q[0], (-1, 0, 0))
k0 = Z['kubbe_kalinligi_mm']; tum = K['kubbe sacı ve köşeler']; u = [k for k in tum if abs(k[0] - k0['değer']) > k0['tolerans']]
R['1 kubbe kalınlığı'] = (bool(tum) and not u, '%d noktada %.3f…%s mm (istenen %.1f)' % (len(tum), min(tum)[0], '%.3f' % max(tum)[0] if max(tum)[0] < 99 else '25+', k0['değer']) + ('; %d nokta dışarıda, örnek x=%.2f r=%.2f' % (len(u), *max(u, key=lambda k: abs(k[0] - k0['değer']))[1:]) if u else '')) if tum else (None, 'ölçülemedi')
if atlanan: B['sektör kenarında ölçülemeyen kalınlık noktası'] = dict(atlanan)
if K['swirler gömleği ve çan']: q = K['swirler gömleği ve çan']; B['swirler gömleği kalınlığı (mm)'] = [min(q)[0], max(q)[0]]

# --- birincil delik uzaklığı ---
D = delikler(S); x1 = min(k[1] for k in D) if D else None
if D:
    H = 1e9
    for a in np.arange(.7, 22, 1.7):            # deliğe denk gelen ışın uzun çıkar; en kısası gömlekler arasıdır
        c, s = cos_sin(a); q = [I((x1, YS * c, YS * s), (0, i * c, i * s)) for i in (1, -1)]
        if all(q): H = min(H, q[0][0][0] + q[1][0][0])
    c, s = cos_sin(22.4); xk = max(q[0][1].X() for r in (31, 40, 48, 56, 65) if (q := I((10., r * c, r * s), (-1, 0, 0)))); o = Z['birincil_uzaklik_orani']['değer']
    R['2 birincil delik uzaklığı'] = (x1 - xk >= o * H - 1e-3, 'delik x = %.2f, sıcak kubbe yüzü x = %.3f, uzaklık %.2f mm; en az %.1f x %.1f = %.2f mm (delik x ≥ %.2f)' % (x1, xk, x1 - xk, o, H, o * H, xk + o * H))
else: R['2 birincil delik uzaklığı'] = (None, 'delik bulunamadı')

# --- eğik köşe duvarı ---
W = []
for F in yuzler(S):
    a = BRepAdaptor_Surface(F); k = kutu(F)
    if a.GetType() == GeomAbs_Cone and k[3] < 8 and k[0] > -10 and abs(a.Cone().Axis().Location().Y()) < 1e-6: W.append((round(abs(math.degrees(a.Cone().SemiAngle())), 3), round(k[0], 2), round(k[3], 2)))
z = Z['kose_duvari_acisi_derece']
R['3 köşe duvarı açısı'] = (max(W)[0] <= z['en_çok'] + z['tolerans'], 'eksenle en çok %.2f° (sınır %.0f°)' % (max(W)[0], z['en_çok'])) if W else (None, 'eğik köşe konisi bulunamadı')

# --- bilgi ---
B['delikler'] = ['%s x=%.1f Ø%.2f, sektörde %d eksen' % (*k, len(v)) for k, v in D.items()]
if x_uc:
    X = np.arange(-7.9, x_uc, .06); rr = [(cidar_r(x) or 99, round(float(x), 2)) for x in X]; m = min(rr)
    if m[0] < 90: B['kanalın en dar yeri'] = 'x=%.2f, r=%.3f mm, halka %.1f mm²' % (m[1], m[0], math.pi * (m[0] ** 2 - rg['değer'] ** 2))
B['en kısa kenar (mm)'] = round(min(map(boy, kenarlar(S))), 4); B['akış hacmi (mm³)'] = round(hacim(S), 1); B['yüz grupları'] = {k: len(v) for k, v in AD.items()}
eksik = {'inlet', 'outlet', 'periodic_1', 'periodic_2', 'walls', 'wall_jets', 'wall_swirler_body', 'wall_swirler_blade'} - set(AD)
if eksik: B['UYARI'] = 'adı olmayan yüz grupları: %s' % sorted(eksik)

print('Kural denetimi:', Y)
for k in sorted(R): print('  %-28s %s  %s' % (k, {True: 'UYGUN  ', False: 'UYMUYOR', None: 'ÖLÇÜLEMEDİ'}[R[k][0]], R[k][1]))
print('  5 imalat                     GÖZLE    tek parça ve bilezik olmadığı kesit resminde görülmeli')
print('Bilgi (kural değil):')
for k, v in B.items(): print('  %s: %s' % (k, v))
if not A.tur.lower().endswith(('.step', '.stp')):
    y = Y.parent / 'kural.json'; y.write_text(json.dumps({'kurallar': {k: {'uygun': v[0], 'ölçüm': v[1]} for k, v in R.items()}, 'bilgi': B}, ensure_ascii=False, indent=1), 'utf-8'); print('yazıldı:', y)
sys.exit(0 if all(v[0] for v in R.values()) else 2)
