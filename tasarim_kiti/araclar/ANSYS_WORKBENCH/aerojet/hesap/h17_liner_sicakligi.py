"""Liner ve kubbe METAL sıcaklığı: korelasyonlarla ısı dengesi + metalde iki boyutlu iletim (yalnız yakıtlı koşular).
CFD'nin duvarı adyabatiktir, metal çözülmez. Burada sıcak yüzdeki her duvar yüzü bir metal parçasıdır (1 mm sac) ve her parçada
    C1 + R1 + (komşu metalden iletim) = C2 + R2 + (delik kenarı)        [W]
denge sağlanana kadar metal sıcaklığı aranır.
  C1 = h1 (T_ad − Tw,sıcak)       T_ad = duvara komşu ilk hücrenin gaz sıcaklığı (duvar adyabatik olduğu için adyabatik duvar sıcaklığıdır;
                                  duvar yanında akan soğuk havanın etkisi bunun içindedir, ayrıca film korelasyonu kullanılmaz)
  C2 = h2 (Tw,soğuk − Ta)         Ta = T3 + halkada o noktaya kadar alınan ısı/(debi·cp)
  h1 ve h2 dört yolla hesaplanabilir (h1_yontem, h2_yontem), çünkü en büyük belirsizlik buradadır:
    'kayma' (temel): h = ρ cp u*/T+(y+), Kader (1981) sıcaklık duvar yasası, y = 2 mm; u* CFD'nin duvar kaymasından
    'boru'         : h = 0,020 k/D^0,2 (ρU/μ)^0,8 (Lefebvre); ρU duvardan 2 mm uzaktaki CFD değeri, D = 2 x kanal ya da halka yüksekliği
    'ortalama'     : aynı bağıntı, sıcak yanda ρU = net debi/kesit (Lefebvre'nin özgün biçimi)
    'k'            : Kader yasası, u* = Cμ^¼ √k (k: duvardan 2 mm uzaktaki türbülans enerjisi). Genellikle en yüksek h'yi verir
  R1 = 0,5 σ (1+εw) εg Tg^1,5 (Tg^2,5 − Tw^2,5) ;  εg = 1 − exp(−290 p L (q lb)^0,5 Tg^−1,5)   (Lefebvre; p kPa, lb m)
       L = 336/H² (H: yakıttaki hidrojen, kütlece %) ; lb = 1,2 x kanal yüksekliği (dış), 1,0 x (iç ve kubbe) ; q = kesitteki yakıt/hava
       Tg = kesitte (±5 mm) hacimce <T⁴>^¼
  R2 = σ (Tw⁴ − T3⁴)/(1/εw + 1/εc − 1) ; dış gövde T3 sıcaklığında
  Delik kenarı = h_d t (kenar uzunluğu)(Tw − T3) ; h_d = 0,664 k/t Re_t^0,5 Pr^⅓ (sac kalınlığı boyunca laminer levha; ayrılma ve
       deliğe yaklaşan havanın hızlanması sayılmaz, bu yüzden delik çevresi gerçekte daha soğuk olabilir)
Kaplama (isteğe bağlı, yalnız dış ve iç linerin sıcak yüzü; kubbe kaplamasız): metal + bağ kaplaması + YSZ seri ısı dirençleridir, C1 + R1 = (Tyüzey − Tmetal) / (Σ kalınlık/k).
       Kaplama 1 mm metalin üstüne eklenir. YSZ yüzeyinin ışınım yutması ve yayması NASA TP-1190 (1978) bağıntısıyla kalınlığa ve sıcaklığa bağlıdır.
       Kaplamanın içinde yanal iletim, deliklerin kaplamayla daralması ve kaplamanın akışa etkisi sayılmaz; delik kenarı çıplak metaldir.
       turlar.json kaydında "h17": {"ysz_mm": 0.4, "bag_mm": 0.1} ile açılır; kayıttaki "h17" sözlüğü VARSAYIM'ın üstüne yazılır.
Yöntem, NASA TN (1973, NTRS 19730007232) ile aynı kurgudadır; orada hesap ölçülenden yaklaşık %7–8 yüksek çıkmış, birleşik hata payı ~%16 verilmiştir
(10–27 atm). Burada basınç 3,7 atm, yani o aralığın dışındadır. Malzeme, yayıcılık ve is miktarı BİLİNMİYOR: VARSAYIM sözlüğüne bakın.
"duyarlılık" bölümü her varsayımı tek tek değiştirip sonucu yeniden verir. Göbek/enjektör, kanatlar ve x > 86 mm hesaba katılmaz."""
import numpy as np
from scipy.sparse import coo_matrix, diags
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree

SB = 5.670374e-8
VARSAYIM = dict(
    eps_w=0.7,        # metal yüzey yayıcılığı (Lefebvre: Nimonic 0,7, paslanmaz çelik 0,8)
    eps_c=0.8,        # dış gövde yayıcılığı
    k_carpan=1.0,     # k(T) = Hastelloy X (aşağıda k_metal)
    is_carpan=1.0,    # L = is_carpan x 336/H² ; 1: korelasyonun kendi değeri
    h1_carpan=1.0, h2_carpan=1.0,
    h1_yontem='kayma', h2_yontem='kayma',   # 'kayma' | 'boru' | 'ortalama' (yalnız h1) | 'k' ; açıklama yukarıda
    T_ad_ek=0.0,      # gaz sıcaklığına eklenen [K]
    delik=1.0,        # delik kenarı soğutması çarpanı
    ysz_mm=0.0, bag_mm=0.0,                 # kaplama kalınlıkları; 0: kaplama yok
    ysz_k='püskürtme',                      # K_YSZ'deki adlardan biri ya da sabit bir sayı [W/mK]
    ysz_eps=None)     # None: TP-1190 bağıntısı; sayı verilirse sabit yayıcılık
H_YAKIT = 100 * 26 * 1.008 / (12 * 12.011 + 26 * 1.008)   # C12H26: %15,4
R_GOVDE = (74.0, 14.0)                                    # dış ve iç dış gövde yarıçapı [mm]
MESAFE = 2.0                                              # ρU'nun okunduğu duvar uzaklığı [mm]
X_SON = 86.0

def k_metal(T): return np.interp(T, [293, 373, 573, 873, 973, 1073, 1173], [9.7, 11.1, 14.7, 20.6, 22.8, 25.0, 27.4])   # W/mK, Hastelloy X veri sayfası (malzeme VARSAYIM)
K_YSZ = {                                                 # YSZ iletkenliği [W/mK]
    'püskürtme': lambda T: 1.0 + 0 * T,                    # plazma püskürtme (APS) 8YSZ, yeni kaplama: 1,0 (Zhu ve Miller, NTRS 19990047263); 30 saatte 990 °C'de 1,15, 1320 °C'de 1,5
    'püskürtme NASA 1979': lambda T: np.polyval([-3.077e-12, 1.324e-8, -1.896e-5, .011, -1.597], np.clip(T, 400, 1900)),   # NASA TP-1425, denklem 1 (basılı 0,11 T katsayısı yazım hatası: metindeki 0,50–1,4 aralığını yalnız 0,011 verir)
    'EB-PVD': lambda T: 1.6 + 0 * T}                       # 1,5–1,7, 100–900 °C arasında sıcaklıkla belirgin değişmez (Slifka ve Filla, NIST J. Res. 108, 2003)
def k_bag(T): return 9.41e-3 * np.clip(T, 367, 1367) + 2.89                                                                # NiCrAlY, plazma püskürtme, NASA TP-1425 denklem 2 (malzeme VARSAYIM)
def eps_ysz(T, mm): x = mm / 10; return 4.52 * np.exp(44 * x) * np.clip(T, 700, 2800) ** -(7.25 * x + .28)                  # NASA TP-1190 denklem 10 (x cm, en çok 0,051)
def mu(T): return 1.458e-6 * T ** 1.5 / (T + 110.4)       # hava, Sutherland
def cp(T): return np.interp(T, [300, 500, 700, 900, 1100, 1300, 1500, 1800, 2200, 2600], [1005, 1030, 1075, 1121, 1155, 1182, 1204, 1230, 1258, 1280])
def k_gaz(T): return mu(T) * cp(T) / 0.70                 # Pr = 0,70


def yuzey(s):
    """Sıcak yüzdeki metal parçaları, soğuk yüzdeki eşleri ve komşulukları. Yalnız geometri ve CFD; varsayımlara bağlı değildir."""
    if hasattr(s, '_metal'): return s._metal
    w = np.concatenate([np.arange(b, b + n) for a, (n, b) in s.yama.items() if a.startswith('wall') and 'blade' not in a])
    A = np.linalg.norm(s.Sf[w], axis=1); n = s.Sf[w] / A[:, None]; f = s.fc[w]; o = s.own[w]; x = f[:, 0]; r = np.hypot(f[:, 1], f[:, 2])
    er = np.stack([0 * r, f[:, 1] / r, f[:, 2] / r], 1); rs = np.hypot(f[:, 1] - YS, f[:, 2]); nr = (n * er).sum(1)
    ns = (n[:, 1] * (f[:, 1] - YS) + n[:, 2] * f[:, 2]) / np.maximum(rs, 1e-9)
    # delik kenarı (iç yüzeyi): delik ekseninden D/2 + 0,3 mm içinde ve normali saca dik değil
    D_ = [d for d in s.acik() if d['tip'] != 'swirler']; bore = np.zeros(len(w), bool); bh = np.full(len(w), -1); th = np.degrees(np.arctan2(f[:, 2], f[:, 1]))
    for j, d in enumerate(D_):
        c = 2 * np.sqrt(d['A'] / np.pi) / 2; da = (th - d['aci'] + 22.5) % 45 - 22.5; ya = np.radians(da) * d['r']
        m = (np.hypot(x - d['x'], ya) < c * 1.12 + .25) & (abs(nr) < .6) & (abs(r - d['r']) < 2.5); bore |= m; bh[m] = j
    gobek = (rs < 5.2) & (x < 1.6) & (ns < .5)
    gecit = ~s.tup[o] & (rs < 10.2) & (ns > .5) & (x > -15) & (x < 0)                 # swirler kılıfının iç yüzü (soğuk hava geçer)
    sic = ((s.tup[o] & (x < X_SON + 2)) | gecit) & ~bore & ~gobek
    sog = ~s.tup[o] & ~gecit & ~bore & ~gobek
    # soğuk eş: metalin öbür yüzü
    i = np.nonzero(sic)[0]; g = np.nonzero(sog)[0]; dd, q = cKDTree(f[g]).query(f[i], k=8, distance_upper_bound=3.); q = np.minimum(q, len(g) - 1); c = g[q]
    ic = np.einsum('ijk,ik->ij', n[c], n[i]); kal = np.einsum('ijk,ik->ij', f[c] - f[i][:, None], n[i]); uy = np.isfinite(dd) & (ic < -.6) & (kal > .3) & (kal < 2.); j = uy.argmax(1); var = uy.any(1) & (x[i] < X_SON)
    i, c, kal = i[var], c[np.arange(len(j)), j][var], kal[np.arange(len(j)), j][var]
    M = dict(yuz=w[i], es=w[c], x=x[i], r=r[i], aci=th[i], A=A[i] * 1e-6, t=kal * 1e-3, n=n[i], f=f[i]); N = len(i)
    M['bolge'] = np.where((rs[i] < 19.5) & (x[i] < 4.6) , 'kubbe', np.where(r[i] > 45, 'dış', 'iç'))
    # komşuluk: ortak kenarlar (delik kenarıyla paylaşılan kenarlar ayrı tutulur)
    sira = np.full(len(w), -1); sira[i] = np.arange(N); O, v = s.yuz_bas, s.yuz_nokta; kul = np.nonzero((sira >= 0) | bore)[0]; F = w[kul]; m = O[F + 1] - O[F]
    yer = np.repeat(np.arange(len(F)), m); bas = np.repeat(np.cumsum(m) - m, m); ic_ = np.arange(m.sum()) - bas; a = v[np.repeat(O[F], m) + ic_]; b = v[np.repeat(O[F], m) + (ic_ + 1) % np.repeat(m, m)]
    e = np.minimum(a, b) * (len(s.P) + 1) + np.maximum(a, b); L = np.linalg.norm(s.P[a] - s.P[b], axis=1); u = np.argsort(e, kind='stable'); es = e[u]; k = np.nonzero(es[1:] == es[:-1])[0]; p, q = kul[yer[u[k]]], kul[yer[u[k + 1]]]; Lk = L[u[k]]
    h = (sira[p] >= 0) & (sira[q] >= 0); P, Q, LL = sira[p[h]], sira[q[h]], Lk[h]; dm = np.linalg.norm(M['f'][P] - M['f'][Q], axis=1)
    kn = (sira[p] >= 0) != (sira[q] >= 0); mt = np.where(sira[p[kn]] >= 0, sira[p[kn]], sira[q[kn]]); bo = np.where(sira[p[kn]] >= 0, q[kn], p[kn]); M['kenar'] = (mt, bh[bo], Lk[kn] * 1e-3)
    # 45° periyodik kenar: +22,5° kenarının orta noktası −22,5° kenarına döndürülüp eşlenir
    tek = np.ones(len(e), bool); tek[u[k]] = tek[u[k + 1]] = False; om = (s.P[a] + s.P[b]) / 2; ak = np.degrees(np.arctan2(om[:, 2], om[:, 1])); sr = sira[kul[yer]]
    kp, km = np.nonzero(tek & (sr >= 0) & (ak > 22.49))[0], np.nonzero(tek & (sr >= 0) & (ak < -22.49))[0]; C, S = np.cos(np.pi / 4), np.sin(np.pi / 4)
    if len(kp) and len(km):
        R = lambda z: np.stack([z[:, 0], z[:, 1] * C + z[:, 2] * S, -z[:, 1] * S + z[:, 2] * C], 1); z, q = cKDTree(om[km]).query(R(om[kp])); ok = z < .3; I, J = sr[kp[ok]], sr[km[q[ok]]]
        P, Q, LL = np.r_[P, I], np.r_[Q, J], np.r_[LL, np.minimum(L[kp[ok]], L[km[q[ok]]])]; dm = np.r_[dm, np.linalg.norm(R(M['f'][I]) - M['f'][J], axis=1)]
    M['kom'] = (P, Q, LL / np.maximum(dm, .02))
    # CFD büyüklükleri
    U, ro, T, tke, Z = np.linalg.norm(s.al('U', 3), axis=1), s.al('rho'), s.al('T'), s.al('k'), s.al('Zmean')
    M['Tad'] = T[s.own[M['yuz']]]
    def oku(hucre, nokta, *Q):
        z, q = cKDTree(s.cc[hucre]).query(nokta, k=4); w_ = 1 / (z + .05) ** 2; w_ /= w_.sum(1)[:, None]; return [(y[hucre][q] * w_).sum(1) for y in Q]
    ich = np.nonzero(s.tup | ((s.rs < 10) & (s.x > -16) & (s.x < 0)))[0]; dh = np.nonzero(~s.tup & (s.x < 95))[0]
    M['G1'], M['ro1'], M['k1'], M['T1'] = oku(ich, M['f'] - MESAFE * M['n'], ro * U, ro, tke, T)
    M['G2'], M['k2'] = oku(dh, s.fc[M['es']] - MESAFE * n[c], ro * U, tke)
    for ad, F in (('1', M['yuz']), ('2', M['es'])):                                                      # duvar kayma hızı: ilk hücrenin duvara paralel hızından (y+ < 11 doğrusal, üstü logaritmik)
        o_ = s.own[F]; nn = s.Sf[F] / np.linalg.norm(s.Sf[F], axis=1)[:, None]; y_ = np.abs(((s.fc[F] - s.cc[o_]) * nn).sum(1)) * 1e-3; uu = s.al('U', 3)[o_]; ut = np.linalg.norm(uu - (uu * nn).sum(1)[:, None] * nn, axis=1); nu = mu(T[o_]) / ro[o_]; us = np.sqrt(nu * ut / y_)
        for _ in range(30): yp = us * y_ / nu; us = np.where(yp < 11, np.sqrt(nu * ut / y_), .5 * us + .5 * ut * .41 / np.log(9.793 * np.maximum(yp, 11)))
        M['us' + ad], M['yp' + ad], M['ro_d' + ad] = us, us * y_ / nu, ro[o_]
    # kesit büyüklükleri: kanal yüksekliği, Tg, q, net debiler
    X = np.arange(1., 92, 1.); rd = np.interp(X, *s.pro) - .5; H = rd - 29.; tu = s.tup
    tg, qq = [], []
    for x0 in X:
        m = tu & (abs(s.x - x0) < 5); tg.append((s.V[m] @ T[m] ** 4 / s.V[m].sum()) ** .25); z = ro[m] * s.V[m] @ Z[m] / (ro[m] @ s.V[m]); qq.append(z / (1 - z))
    M['kes'] = dict(X=X, H=H, Tg=np.array(tg), q=np.array(qq)); y = lambda k: np.interp(M['x'], X, M['kes'][k])
    M['H'], M['Tg'], M['q'] = y('H'), y('Tg'), y('q')
    M['Han'] = np.where(M['bolge'] == 'kubbe', 12., np.where(M['r'] > 45, R_GOVDE[0] - M['r'] - 1, M['r'] - 1 - R_GOVDE[1]))   # kubbe arkası: plenum, 12 mm kabul
    # alev tüpündeki net debi ve halka debileri (deliklerden geriye toplanır)
    sw = sum(d['q'] for d in s.acik() if d['tip'] == 'swirler'); M['m1'] = sw + np.array([(np.array([d['q'] for d in D_])[np.array([d['x'] for d in D_]) < z]).sum() for z in X])
    M['man'] = {b: np.array([sum(d['q'] for d in D_ if d['tip'] == b and d['x'] > z) for z in X]) for b in ('dış', 'iç')}; M['delik'] = D_
    s._metal = M; return M


def coz(s, **deg):
    """Metal sıcaklığını çözer; (M, sonuç sözlüğü) döner. deg: VARSAYIM'da değiştirilecek değerler."""
    V = {**VARSAYIM, **s.bilgi.get('h17', {}), **deg}; M = yuzey(s); T3, p = float(s.bilgi['T3_K']), s.bilgi['p_çıkış_Pa'] / 1e3; N = len(M['x']); A, t = M['A'], M['t']; X = M['kes']['X']
    Tad = M['Tad'] + V['T_ad_ek'] * (M['Tad'] > T3 + 50); D1 = 2 * M['H'] * 1e-3; m1 = mu(Tad)
    def duvar(u, ro_, T_):                                                                                # Kader sıcaklık yasası: h = ρ cp u*/T+(y+), y = 2 mm
        yp = np.maximum(u * MESAFE * 1e-3 * ro_ / mu(T_), .1); G = .01 * (.7 * yp) ** 4 / (1 + 5 * .7 ** 3 * yp); Tp = .7 * yp * np.exp(-G) + (2.12 * np.log(1 + yp) + (3.85 * .7 ** (1 / 3) - 1.3) ** 2 + 2.12 * np.log(.7)) * np.exp(-1 / np.maximum(G, 1e-9)); return ro_ * cp(T_) * u / Tp
    y1, y2 = V['h1_yontem'], V['h2_yontem']; r_ = np.interp(X, *s.pro) - .5; ro3 = p * 1e3 / 287 / T3
    if y1 == 'k': h1 = duvar(.09 ** .25 * np.sqrt(M['k1']), M['ro1'], M['T1'])
    elif y1 == 'kayma': h1 = duvar(M['us1'], M['ro_d1'], Tad)
    else: G = M['G1'] if y1 == 'boru' else np.interp(M['x'], X, M['m1'] * 1e-3 / (np.pi / 8 * (r_ ** 2 - 29 ** 2) * 1e-6)); h1 = .020 * k_gaz(Tad) / D1 ** .2 * (G / m1) ** .8
    h2s = duvar(.09 ** .25 * np.sqrt(M['k2']), ro3, T3) if y2 == 'k' else duvar(M['us2'], M['ro_d2'], T3) if y2 == 'kayma' else None
    h1 = np.maximum(h1, 8 * k_gaz(Tad) / D1)                                                              # durgun yerlerde laminer alt sınır, Nu = 8
    h1 = h1 * V['h1_carpan']; D2 = 2 * np.maximum(M['Han'], 1) * 1e-3
    L = V['is_carpan'] * 336 / H_YAKIT ** 2; lb = np.where(M['bolge'] == 'dış', 1.2, 1.) * M['H'] * 1e-3; eg = 1 - np.exp(-290 * p * L * np.sqrt(M['q'] * lb) * M['Tg'] ** -1.5)
    sicak = M['x'] > 1.5; eg = np.where(sicak, eg, 0.)                                                    # swirler kılıfının içi alevi görmez
    mt, dl, Lk = M['kenar']; sk = np.zeros(N); a3 = dict(m=mu(T3), k=k_gaz(T3)); hd = []
    for d in M['delik']: G = abs(d['q']) * 1e-3 / (d['A'] * 1e-6); hd.append(.664 * a3['k'] / 1e-3 * np.sqrt(G * 1e-3 / a3['m']) * .7 ** (1 / 3))
    np.add.at(sk, mt, np.array(hd)[dl] * Lk * t[mt] * V['delik'])
    P, Q, g = M['kom']; Ta = np.full(N, T3); Tw = np.full(N, 900.); er = 1 / (1 / V['eps_w'] + 1 / V['eps_c'] - 1)
    kap = M['bolge'] != 'kubbe'; ys, bg = np.where(kap, V['ysz_mm'], 0.) * 1e-3, np.where(kap, V['bag_mm'], 0.) * 1e-3; ky = K_YSZ.get(V['ysz_k'], lambda T: float(V['ysz_k']) + 0 * T); Ts = Tb = Th = Tw
    for it in range(80):
        km = k_metal(Tw) * V['k_carpan']; qt = None; h2 = np.maximum(.020 * k_gaz(Ta) / D2 ** .2 * (M['G2'] / mu(Ta)) ** .8 if h2s is None else h2s, 8 * k_gaz(Ta) / D2) * V['h2_carpan']
        # sıcak taraf: gaz -> (YSZ -> bağ kaplaması ->) metalin ortası; yüzey sıcaklığı Ts Newton ile
        Rm, Rb, Ry = t / (2 * km), bg / k_bag((Tb + Th) / 2), ys / ky((Ts + Tb) / 2); Rt = Rm + Rb + Ry
        yut = np.where(ys > 0, eps_ysz(M['Tg'], V['ysz_mm']) if V['ysz_eps'] is None else V['ysz_eps'], V['eps_w']); yay = np.where(ys > 0, eps_ysz(Ts, V['ysz_mm']) if V['ysz_eps'] is None else V['ysz_eps'], V['eps_w'])
        c1 = .5 * SB * eg * M['Tg'] ** 1.5
        for _ in range(8): R1 = c1 * ((1 + yut) * M['Tg'] ** 2.5 - (1 + yay) * Ts ** 2.5); dR1 = c1 * (1 + yay) * 2.5 * Ts ** 1.5; Ts = Ts + (h1 * (Tad - Ts) + R1 - (Ts - Tw) / Rt) / (h1 + dR1 + 1 / Rt)
        C1 = h1 * (Tad - Ts); q1 = C1 + R1; Tb = Ts - q1 * Ry; Th = Tb - q1 * Rb; g1 = (h1 + dR1) / (1 + (h1 + dR1) * Rt)
        Tc = Tw - q1 * t / (2 * km)
        R2 = SB * er * (Tc ** 4 - T3 ** 4); dR2 = 4 * SB * er * Tc ** 3; C2 = h2 * (Tc - Ta)
        res = A * (C1 + R1 - C2 - R2) - sk * (Tw - T3); c = .5 * (km[P] + km[Q]) * .5 * (t[P] + t[Q]) * g; K = coo_matrix((np.r_[c, c], (np.r_[P, Q], np.r_[Q, P])), (N, N)).tocsr(); K = diags(np.asarray(K.sum(1)).ravel()) - K
        res = res - K @ Tw; d = spsolve((K + diags(A * (g1 + h2 + dR2) + sk)).tocsc(), res); Tw = Tw + np.clip(d, -300, 300)
        for b in ('dış', 'iç'):                                                                           # halka havasının ısınması
            m = M['bolge'] == b; qx = np.bincount(np.clip(np.searchsorted(X, M['x'][m]), 0, len(X) - 1), (A * C2)[m], len(X)); Ta[m] = np.interp(M['x'][m], X, T3 + np.cumsum(qx / (np.maximum(M['man'][b], .5) * 1e-3 * cp(T3))))
        if it > 3 and abs(d).max() < .01: break
    R = dict(Tw=Tw, Ts=Ts, Tb=Tb, Th=Th, Tc=Tc,   # Ts: gaza bakan yüzey, Tb: YSZ–bağ arayüzü, Th: metalin sıcak yüzü (kaplamasızda üçü aynı)
              C1=C1, R1=R1, C2=C2, R2=R2, h1=h1, h2=h2, eg=eg, Ta=Ta, delik_W=sk * (Tw - T3), adim=it + 1, denge_W=float((A * (C1 + R1 - C2 - R2)).sum() - (sk * (Tw - T3)).sum()), L=L)
    return M, R


def ozet(M, R, m):
    A = M['A'][m]; o = lambda q: float((q[m] * A).sum() / A.sum()); T = R['Tw'][m]; i = np.nonzero(m)[0][T.argmax()]; u = np.argsort(T); w = np.cumsum(A[u]) / A.sum()
    return {'ort_K': o(R['Tw']), 'maks_K': float(T.max()), 'p99_K': float(T[u][np.searchsorted(w, .99)]), 'min_K': float(T.min()), 'maks_yeri_x_mm': float(M['x'][i]), 'maks_yeri_açı_derece': float(M['aci'][i]), '>1200K_alan_%': float(100 * A[T > 1200].sum() / A.sum()),
            'C1_kW_m2': o(R['C1']) / 1e3, 'R1_kW_m2': o(R['R1']) / 1e3, 'C2_kW_m2': o(R['C2']) / 1e3, 'R2_kW_m2': o(R['R2']) / 1e3, 'h1_W_m2K': o(R['h1']), 'h2_W_m2K': o(R['h2']), 'T_ad_K': o(M['Tad']), 'alan_cm2': float(A.sum() * 1e4),
            **({k + '_%s' % z: v for k, q in (('YSZ_yüzeyi', R['Ts']), ('YSZ_bağ_arayüzü', R['Tb']), ('metal_sıcak_yüzü', R['Th'])) for z, v in (('ort_K', o(q)), ('maks_K', float(q[m].max())))} if (R['Ts'] - R['Th'])[m].any() else {})}

DUYARLILIK = {'h iki yanda: Lefebvre boru korelasyonu': dict(h1_yontem='boru', h2_yontem='boru'), 'h iki yanda: türbülans enerjisinden': dict(h1_yontem='k', h2_yontem='k'), 'en sıcak birleşim (h1 türbülanstan, h2 boru)': dict(h1_yontem='k', h2_yontem='boru'), 'en soğuk birleşim (h1 ortalama debi, h2 türbülanstan)': dict(h1_yontem='ortalama', h2_yontem='k'),
              'yayıcılık 0,4': dict(eps_w=.4), 'yayıcılık 0,9': dict(eps_w=.9), 'metal iletkenliği yarı': dict(k_carpan=.5), 'metal iletkenliği 2 kat': dict(k_carpan=2.), 'is ışınımı 3 kat': dict(is_carpan=3.), 'is ışınımı 10 kat': dict(is_carpan=10.),
              'gaz −100 K': dict(T_ad_ek=-100.), 'gaz +100 K': dict(T_ad_ek=100.), 'delik kenarı soğutması yok': dict(delik=0.)}

KAPLAMA_DUYARLILIK = {'YSZ: NASA 1979 eğrisi (düşük iletkenlik)': dict(ysz_k='püskürtme NASA 1979'), 'YSZ: 1,5 W/mK (yaşlanmış püskürtme)': dict(ysz_k=1.5), 'YSZ: EB-PVD, 1,6 W/mK': dict(ysz_k='EB-PVD'), 'YSZ yayıcılığı 0,7': dict(ysz_eps=.7), 'YSZ yayıcılığı 0,3': dict(ysz_eps=.3), 'kaplamasız': dict(ysz_mm=0., bag_mm=0.)}

def hesapla(s):
    if not s.bilgi.get('yakıt_g_s'): return None
    M, R = coz(s); B = {b: M['bolge'] == b for b in ('kubbe', 'dış', 'iç')}; d = {'varsayım': {**VARSAYIM, **s.bilgi.get('h17', {})}, 'is_katsayısı_L': R['L'], 'parça_sayısı': len(M['x']), 'enerji_dengesi_W': R['denge_W'], 'sıcak_yüzden_giren_W': float((M['A'] * (R['C1'] + R['R1'])).sum()), 'delik_kenarından_çıkan_W': float(R['delik_W'].sum()), 'sac_kalınlığı_mm': float(np.median(M['t']) * 1e3)}
    for b, m in B.items(): d[b] = ozet(M, R, m)
    d['x_profili'] = {b: [[float(x0), *(float(z) for z in (R['Tw'][m] @ M['A'][m] / M['A'][m].sum(), R['Tw'][m].max(), R['Tw'][m].min()))] for x0 in np.arange(5, 86, 2.) if (m := B[b] & (abs(M['x'] - x0) < 1)).any()] for b in ('dış', 'iç')}
    d['duyarlılık'] = {}
    for ad, k in {**DUYARLILIK, **(KAPLAMA_DUYARLILIK if s.bilgi.get('h17', {}).get('ysz_mm') else {})}.items():
        _, r = coz(s, **k); d['duyarlılık'][ad] = {b: {'ort_K': float(r['Tw'][m] @ M['A'][m] / M['A'][m].sum()), 'maks_K': float(r['Tw'][m].max())} for b, m in B.items()}
    return d

from aero_oku import YS
