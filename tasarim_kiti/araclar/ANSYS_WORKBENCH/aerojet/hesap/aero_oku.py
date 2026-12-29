"""aero_oku.py: OpenFOAM vakasını okuyan ortak modül (numpy + scipy). Dosyaları yalnız okur, hiçbir şey yazmaz.

Vaka(kok, bilgi) nesnesi:
  cc [mm]     hücre merkezleri            V [mm3]   hücre hacimleri
  fc [mm]     yüz merkezleri              Sf [mm2]  yüz alan vektörleri (sahipten komşuya)
  own, nei    yüzlerin iki yanındaki hücreler
  phi [g/s]   her yüzden geçen kütle debisi (iç yüzler + sınır yüzleri; + = sahipten dışa)
  al('U')     hücre alanı (yoksa None)
  turlar.json kaydında "ortalama": true varsa T, U, phi ... yerine çözücünün iterasyon ortalamaları (TMean, UMean, phiMean ...) okunur;
  ortalaması yazılmamış alanlar o andaki kayıttan gelir ve bu ekrana yazılır
  tup         alev tüpünün (liner içi) hücreleri; dis = halka/plenum tarafı
  kes_*       alev tüpünü çevreleyen açıklıkların yüzleri (swirler boğazı + her delik)

Paralel koşularda (processor*) alanlar cellProcAddressing / faceProcAddressing ile kök ağa taşınır,
yani hücre sırası her zaman kök ağın sırasıdır.
"""
import re
from pathlib import Path
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

YS = 48.0            # swirler ekseni y [mm] (z = 0); motor ekseni x
R_IC = 28.5          # iç liner duvarının orta yarıçapı [mm] (sıcak yüz 29, soğuk yüz 28)
X_BOGAZ = -2.0       # swirler debisinin ölçüldüğü kesit [mm]
AFR = 14.92          # n-dodekan stokiyometrik hava/yakıt kütle oranı (Z_st = 1/15,92)


# ---------- dosya okuma ----------
def _ikili(b):
    return re.search(rb'format\s+binary', b[:1500]) is not None

def _govde(b):
    i = b.find(b'FoamFile')
    return b.index(b'}', i) + 1 if i >= 0 else 0

def _liste(b, o, ikili, tip, k=1):
    """o'dan sonraki 'N ( ... )' listesini okur; (dizi, bitiş) döner."""
    m = re.compile(rb'(\d+)\s*\(').search(b, o)
    n = int(m[1]) * k
    if ikili:
        q = np.dtype(tip)
        return np.frombuffer(b, q, n, m.end()), m.end() + n * q.itemsize
    if k == 1:
        e = b.index(b')', m.end())
    else:
        e = b.find(b'\n)', m.end())
    h = b[m.end():e].replace(b'(', b' ').replace(b')', b' ')
    a = np.array(h.split(), dtype=np.float64)
    assert len(a) == n, (len(a), n)
    return (a if tip == '<f8' else a.astype(np.int64)), e + 1

def _etiket(yol):
    b = Path(yol).read_bytes()
    return np.asarray(_liste(b, _govde(b), _ikili(b), '<i4')[0], dtype=np.int64)

def _yuzler(yol):
    b = Path(yol).read_bytes(); i = _govde(b)
    if _ikili(b):
        o, e = _liste(b, i, True, '<i4'); v, _ = _liste(b, e, True, '<i4')
        return o.astype(np.int64), v.astype(np.int64)
    m = re.compile(rb'(\d+)\s*\(').search(b, i); n = int(m[1])
    t = b[m.end():b.rindex(b')')].replace(b'(', b' ').replace(b')', b' ')
    a = np.array(t.split(), dtype=np.int64)
    # biçim: "4(a b c d) 5(...)": önce adet, sonra düğümler
    o = np.zeros(n + 1, np.int64); v = np.empty(len(a) - n, np.int64); j = 0; L = a.tolist(); s = np.empty(n, np.int64)
    for f in range(n):
        s[f] = j; j += L[j] + 1
    c = a[s]; o[1:] = np.cumsum(c); m_ = np.ones(len(a), bool); m_[s] = False
    return o, a[m_]

def _yamalar(yol):
    s = re.sub(r'//.*', '', Path(yol).read_text('latin1'))
    return {a: (int(re.search(r'nFaces\s+(\d+)', g)[1]), int(re.search(r'startFace\s+(\d+)', g)[1]))
            for a, g in re.findall(r'(\w+)\s*\{([^{}]*)\}', s) if 'nFaces' in g}

def _ic(b, k):
    """internalField: (N,k) dizi ya da tekdüze değer."""
    i = b.index(b'internalField')
    m = re.compile(rb'internalField\s+uniform\s+(\(?[^;]*?\)?)\s*;').match(b, i)
    if m:
        return np.array(m[1].strip(b'() ').split(), float)
    return _liste(b, i, _ikili(b), '<f8', k)[0].reshape(-1, k)

def _sinir(b):
    """boundaryField: {yama: dizi | tekdüze sayı | None} (dosyadaki sırayla)."""
    ik = _ikili(b); p = b.index(b'{', b.index(b'boundaryField')) + 1; Y = {}
    ad_ = re.compile(rb'\s*([\w.]+|".*?")\s*\{'); al = re.compile(rb'\s*(\w+)\s+([^;(]*?)\s*(;|\()')
    while True:
        m = ad_.match(b, p)
        if not m: return Y
        ad = m[1].decode(); p = m.end(); d = None
        while True:
            e = re.compile(rb'\s*\}').match(b, p)
            if e: p = e.end(); break
            q = al.match(b, p)
            if q[3] == b';':
                w = q[2].split()
                if q[1] == b'value': d = float(w[1]) if w[0] == b'uniform' else np.zeros(0)
                p = q.end()
            elif q[1] == b'value' and b'List' in q[2]:
                d, p = _liste(b, q.start(2), ik, '<f8'); p = b.index(b';', p) + 1
            else:                                   # (1 0 0) gibi vektör
                p = b.index(b';', p) + 1
        Y[ad] = d


class Vaka:
    def __init__(s, kok, bilgi):
        s.bilgi = bilgi; s.kok = Path(kok); s.C = s.kok / bilgi['vaka']; s.t = str(bilgi['zaman']); s.ek = 'Mean' if bilgi.get('ortalama') else ''
        s._ag(); s._debi(); s._bolge(); s._alan = {}

    # ---------- ağ geometrisi ----------
    def _ag(s):
        M = s.C / 'constant/polyMesh'
        b = (M / 'points').read_bytes(); P = _liste(b, _govde(b), _ikili(b), '<f8', 3)[0].reshape(-1, 3) * 1e3
        O, v = _yuzler(M / 'faces'); s.own = _etiket(M / 'owner'); s.nei = _etiket(M / 'neighbour'); s.yama = _yamalar(M / 'boundary')
        nf = len(s.own); O = O[:nf + 1]; n = np.diff(O); s.nf, s.ni = nf, len(s.nei); s.nc = int(s.own.max()) + 1
        f = np.repeat(np.arange(nf), n); nx = np.arange(len(v)) + 1; nx[O[1:] - 1] = O[:-1]
        c0 = np.stack([np.bincount(f, P[v, j], nf) for j in range(3)], 1) / n[:, None]
        a, b_ = P[v], P[v[nx]]; cr = np.cross(a - c0[f], b_ - c0[f]) / 2; w = np.linalg.norm(cr, axis=1); g = (a + b_ + c0[f]) / 3
        s.Sf = np.stack([np.bincount(f, cr[:, j], nf) for j in range(3)], 1)
        W = np.maximum(np.bincount(f, w, nf), 1e-30); s.fc = np.stack([np.bincount(f, g[:, j] * w, nf) for j in range(3)], 1) / W[:, None]
        k = np.bincount(s.own, minlength=s.nc) + np.bincount(s.nei, minlength=s.nc)
        c = np.stack([(np.bincount(s.own, s.fc[:, j], s.nc) + np.bincount(s.nei, s.fc[:s.ni, j], s.nc)) / k for j in range(3)], 1)
        # hacim ve ağırlık merkezi: piramitler (OpenFOAM ile aynı yöntem)
        po = np.einsum('ij,ij->i', s.Sf, s.fc - c[s.own]) / 3; pn = -np.einsum('ij,ij->i', s.Sf[:s.ni], s.fc[:s.ni] - c[s.nei]) / 3
        s.V = np.bincount(s.own, po, s.nc) + np.bincount(s.nei, pn, s.nc)
        s.cc = np.stack([(np.bincount(s.own, po * (.75 * s.fc[:, j] + .25 * c[s.own, j]), s.nc) + np.bincount(s.nei, pn * (.75 * s.fc[:s.ni, j] + .25 * c[s.nei, j]), s.nc)) / s.V for j in range(3)], 1)
        s.P, s.yuz_nokta, s.yuz_bas = P, v, O
        s.r = np.hypot(s.cc[:, 1], s.cc[:, 2]); s.x = s.cc[:, 0]; s.rs = np.hypot(s.cc[:, 1] - YS, s.cc[:, 2])
        s.islemci = sorted((d for d in s.C.glob('processor[0-9]*') if (d / s.t).is_dir()), key=lambda d: int(d.name[9:]))
        s.cadr = [_etiket(d / 'constant/polyMesh/cellProcAddressing') for d in s.islemci]

    def yama_yuz(s, ad):
        n, b = s.yama[ad]; return slice(b, b + n)

    # ---------- yüz debileri ----------
    def _debi(s):
        phi = np.full(s.nf, np.nan)
        if not s.islemci:
            b = (s.C / s.t / ('phi' + s.ek)).read_bytes(); phi[:s.ni] = _ic(b, 1)[:, 0]
            for ad, d in _sinir(b).items():
                if ad in s.yama: phi[s.yama_yuz(ad)] = 0. if d is None or (isinstance(d, np.ndarray) and not len(d)) else d
        for d in s.islemci:
            a = _etiket(d / 'constant/polyMesh/faceProcAddressing'); b = (d / s.t / ('phi' + s.ek)).read_bytes(); q = _ic(b, 1)[:, 0]
            g, isr = np.abs(a) - 1, np.sign(a); n = len(q); phi[g[:n]] = isr[:n] * q
            B = _sinir(b); e = len(a)                       # işlemci yamaları sonda: sondan başa yerleştir
            for ad in reversed(list(B)):
                if not ad.startswith('procBoundary'): break
                D = B[ad]; m = len(D) if isinstance(D, np.ndarray) else 1
                phi[g[e - m:e]] = isr[e - m:e] * D; e -= m
            j = n
            gy = g[n:e]
            for ad, (nn, bb) in s.yama.items():             # olağan yamalar
                k = np.nonzero((gy >= bb) & (gy < bb + nn))[0]
                if len(k) and ad in B:
                    D = B[ad]; phi[gy[k]] = 0. if D is None else D
        assert not np.isnan(phi).any(), 'debisi okunamayan yüz: %d' % np.isnan(phi).sum()
        s.phi = phi * 1e3                                   # kg/s -> g/s
        s.giris = -s.phi[s.yama_yuz('inlet')].sum(); s.cikis = s.phi[s.yama_yuz('outlet')].sum()

    # ---------- hücre alanları ----------
    def al(s, ad, k=1):
        if ad in s._alan: return s._alan[ad]
        ds = ad + s.ek                                      # dosya adı: ortalama istenmişse <ad>Mean
        if s.ek and not all((d / s.t / ds).exists() for d in s.islemci or [s.C]):
            ds = ad; print('uyarı: %s ortalaması yok, o andaki kayıt kullanılıyor' % ad)
        if not s.islemci:
            y = s.C / s.t / ds
            if not y.exists(): s._alan[ad] = None; return None
            q = _ic(y.read_bytes(), k); A = np.broadcast_to(q, (s.nc, k)).copy() if q.ndim == 1 else q
        else:
            if not all((d / s.t / ds).exists() for d in s.islemci): s._alan[ad] = None; return None
            A = np.empty((s.nc, k))
            for d, c in zip(s.islemci, s.cadr): A[c] = _ic((d / s.t / ds).read_bytes(), k)
        s._alan[ad] = A if k > 1 else A[:, 0]
        return s._alan[ad]

    # ---------- alev tüpü ve açıklıklar ----------
    def _bolge(s):
        """Alev tüpünü bulur. Üç yüzey kesilir: dış linerin orta yüzeyi, iç linerin orta yüzeyi (r = 28,5 mm) ve
        swirler boğazı (x = -2 mm, eksenden < 9,9 mm). Kalan ağda (x = 55 mm, r = 45 mm) noktasına bağlı hücreler alev tüpüdür.
        Böylece açıklıkların toplam debisi yapısı gereği çıkış debisine kapanır."""
        duv = np.concatenate([np.arange(b, b + n) for a, (n, b) in s.yama.items() if a.startswith('wall') and 'swirler' not in a])
        rw = np.hypot(s.fc[duv, 1], s.fc[duv, 2]); xw = s.fc[duv, 0]
        X = np.arange(41, 86, 1.); lo = np.interp(X, [40, 57, 61, 68, 75, 85], [67.5, 64.6, 63.2, 60, 56.1, 51.6]); M = []
        for X0, l in zip(X, lo):                            # eğik bölümde orta yüzey, duvar yüzlerinden
            q = np.sort(rw[(abs(xw - X0) < .5) & (abs(rw - l) < 2.2)]); h = np.diff(q); i = h.argmax() if len(h) else 0
            M.append((q[:i + 1].mean() + q[i + 1:].mean()) / 2 if len(q) > 2 and h.max() > .4 else np.nan)
        M = np.array(M); k = ~np.isnan(M); s.pro = (np.r_[-9, 5.93, 40.2, X[k]], np.r_[67.5, 67.5, 67.5, M[k]])
        rf = lambda q: np.interp(q, *s.pro)
        a, b = s.own[:s.ni], s.nei; xa, xb = s.x[a], s.x[b]; f = s.fc[:s.ni]; r_ = np.hypot(f[:, 1], f[:, 2])
        d1 = (s.r[a] < rf(xa)) != (s.r[b] < rf(xb)); d1 &= (f[:, 0] > 4) & (f[:, 0] < 88) & (abs(r_ - rf(f[:, 0])) < 1.5)
        d2 = (s.r[a] > R_IC) != (s.r[b] > R_IC); d2 &= (f[:, 0] > 4) & (f[:, 0] < 92) & (abs(r_ - R_IC) < 1.5)
        d3 = (xa > X_BOGAZ) != (xb > X_BOGAZ); d3 &= np.hypot(f[:, 1] - YS, f[:, 2]) < 9.9
        kes = d1 | d2 | d3; n = ~kes
        G = coo_matrix((np.ones(n.sum()), (a[n], b[n])), (s.nc, s.nc)); et = connected_components(G, directed=False)[1]
        toh = np.argmin((s.x - 55) ** 2 + (s.r - 45) ** 2 + (s.cc[:, 2]) ** 2); s.tup = et == et[toh]
        assert not s.tup[s.own[s.yama_yuz('inlet')]].any(), 'alev tüpü giriş plenumuna bağlı kaldı: orta yüzey açıklığı tam kesmiyor'
        s.dis = ~s.tup & (et == et[s.own[s.yama_yuz('inlet')][0]])
        k = np.nonzero(s.tup[a] != s.tup[b])[0]; s.kes = k; s.kes_isr = np.where(s.tup[b[k]], 1., -1.)   # + = alev tüpüne giren
        s.kes_q = s.phi[k] * s.kes_isr; s.kes_tip = np.where(d3[k], 'swirler', np.where(d1[k], 'dış', 'iç'))
        s.ic_h = np.where(s.tup[a[k]], a[k], b[k]); s.dis_h = np.where(s.tup[a[k]], b[k], a[k])

    # ---------- yardımcılar ----------
    def acik(s):
        """Her deliği ayrı bir öbek olarak bulur: ortak ağ düğümü paylaşan kesme yüzleri aynı deliktir.
        Sektör kenarında ikiye bölünen delikler 45° periyoduyla birleştirilir."""
        if hasattr(s, '_acik'): return s._acik
        k = s.kes; n = len(k); O, v = s.yuz_bas, s.yuz_nokta
        i = np.concatenate([np.full(O[f + 1] - O[f], j) for j, f in enumerate(k)]); p = np.concatenate([v[O[f]:O[f + 1]] for f in k])
        u, p = np.unique(p, return_inverse=True); B = coo_matrix((np.ones(len(i)), (i, p)), (n, len(u))).tocsr()
        _, et = connected_components(B @ B.T, directed=False); L = []
        for e in range(et.max() + 1):
            m = et == e; q = s.kes_q[m]; S = (s.Sf[k[m]] * s.kes_isr[m, None]).sum(0); A = np.linalg.norm(S); w = np.linalg.norm(s.Sf[k[m]], axis=1)
            pk = s.P[np.concatenate([v[O[f]:O[f + 1]] for f in k[m]])]; kenar = float(np.degrees(np.arctan2(pk[:, 2], pk[:, 1])).__abs__().max())
            c = (s.fc[k[m]] * w[:, None]).sum(0) / w.sum(); tip = s.kes_tip[m][0]
            if A < .05: continue
            L.append(dict(tip=str(tip), x=c[0], r=float(np.hypot(c[1], c[2])), aci=float(np.degrees(np.arctan2(c[2], c[1]))), A=float(A), q=float(q.sum()), yuz=int(m.sum()), kenar=kenar, m=m))
        J = []
        for d in L:                                         # periyodik kenarda bölünen yarımlar: yüzleri ±22,5° düzlemine değer
            if d['tip'] != 'swirler' and d['kenar'] > 22.45:
                e = next((e for e in J if e['tip'] == d['tip'] and abs(e['x'] - d['x']) < .8 and e['kenar'] > 22.45 and e['aci'] * d['aci'] < 0), None)
                if e:
                    e['q'] += d['q']; e['A'] += d['A']; e['m'] = e['m'] | d['m']; e['yuz'] += d['yuz']; e['aci'] = 22.5; e['kenar'] = 0; continue
            J.append(d)
        s._acik = J
        return J

    def siralar(s):
        """Delik sıraları: aynı tarafta x farkı 1,2 mm'den küçük delikler bir sıradır."""
        S = []
        for d in sorted((d for d in s.acik() if d['tip'] != 'swirler'), key=lambda d: (d['tip'], d['x'])):
            if S and S[-1]['tip'] == d['tip'] and d['x'] - S[-1]['d'][-1]['x'] < 1.2: S[-1]['d'].append(d)
            else: S.append(dict(tip=d['tip'], d=[d]))
        for z in S:
            z['x'] = float(np.mean([d['x'] for d in z['d']])); z['q'] = sum(d['q'] for d in z['d']); z['A'] = sum(d['A'] for d in z['d']); z['m'] = np.any([d['m'] for d in z['d']], 0)
            z['bolge'] = 'birincil' if z['x'] < 30 else 'ikincil' if z['x'] < 47.5 else 'seyreltme' if z['x'] < 65 else 'son'
        return S

    def kesit(s, x0, m=None):
        """x = x0 düzlemini basamaklı yüzeyle keser: (yüz no, işaret) ; + = +x yönü. Yalnız alev tüpü."""
        a, b = s.own[:s.ni], s.nei; k = np.nonzero(((s.x[a] < x0) != (s.x[b] < x0)) & s.tup[a] & s.tup[b])[0]
        return k, np.where(s.x[a[k]] < x0, 1., -1.)

    def yukari(s, k):
        """Yüzde akışın geldiği (yukarı akış) hücre."""
        return np.where(s.phi[k] >= 0, s.own[k], s.nei[k])

    def fi(s):
        """Eşdeğerlik oranı phi = Z/(1-Z) * 14,92 (n-dodekan, stokiyometrik hava/yakıt kütle oranı)."""
        Z = s.al('Zmean'); return None if Z is None or Z.max() < 1e-6 else Z / np.maximum(1 - Z, 1e-9) * AFR

    def seri(s, ad):
        """postProcessing/<ad>/*/*.dat zaman serisi (vakanın zamanına kadar): (iterasyon, değer)."""
        L = [np.loadtxt(f, comments='#', ndmin=2)[:, :2] for f in sorted((s.C / 'postProcessing' / ad).glob('*/*.dat'), key=lambda f: float(f.parent.name))]
        if not L: return None
        a = np.concatenate(L); a = a[a[:, 0] <= float(s.t) + 1e-9]; return np.round(a[:, 0] * 1e5), a[:, 1]

    def gunluk(s):
        """Çözücü günlüğünün vakanın zamanına kadar olan bölümü."""
        T = ''
        for y in (s.C / 'log.simpleSprayFGMFOAM.onceki', s.C / 'log.simpleSprayFGMFOAM'):
            if y.exists(): T += y.read_text('latin1')
        m = [m.start() for m in re.finditer(r'^Time = (\S+)$', T, re.M) if float(m[1]) > float(s.t) + 1e-9]
        return T[:m[0]] if m else T

    def ort(s, q, m, w=None):
        w = s.V[m] if w is None else w[m]
        return float((q[m] * w).sum() / w.sum()) if m.any() else None

    def agac(s):
        if not hasattr(s, '_agac'):
            from scipy.spatial import cKDTree
            s._agac = cKDTree(s.cc)
        return s._agac

    def nokta(s, P, ad='U', k=3):
        """P [mm] noktalarında en yakın hücre değeri (önceki betiklerle aynı yöntem); uzaklık da döner."""
        d, i = s.agac().query(P); return s.al(ad, k)[i], d
