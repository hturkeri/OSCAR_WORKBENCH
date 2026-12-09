#!/usr/bin/env python3
"""Feature cizgisi (CAD egrisi) ihlali olcumu - polyMesher duvar poligonlari icin BAGIMSIZ capraz denetim.

Bu arac mesher'in kendi kararindan / sayacindan bagimsizdir: yalniz ag (polyMesh ya da ucgen yuzey VTK) ve cad.vtk
(`polyMesher --tessellate geometry.step cad.vtk`) okur.  Birincil kabul olcutu mesher'in kesin (topolojik) sayacidir
(`cad_siniri ... asan_diger`); bu arac onu geometrik olarak dogrular.

OLCUM 1 - CAD yuz atamasina dayali ihlal
  Duvar poligonunun her kosesi KESIN en yakin CAD ucgenine izdusurulur (nokta-ucgen uzakligi, poligon normaliyle ters
  bakan CAD ucgenleri elenir) ve en yakin CAD egrisine uzakligi dc hesaplanir.  dc > max(tol_rel*h, tol_abs) olan kose
  "ic nokta"dir (h = sqrt(poligon alani)).  Iki farkli CAD yuzunde ic noktasi olan poligon CAD egrisini asiyordur; derinlik =
  azinlik taraftaki en derin ic noktanin dc'si; ihlal = derinlik > esik*h.  Sonuc, CAD'in inceltilmesine / sabit bir olcege
  BAGLI DEGILDIR: en yakin ucgen, ucgen merkezleri uzerinde yaricap-sertifikali (kesin) aramayla bulunur; tum toleranslar
  yerel ag boyutuna (h) ya da modelin kutusuna goredir.
  Siniflar (CAD cifti dihedral aci medyani theta):
    keskin   theta >= featureAngle      yumusak  5 <= theta < featureAngle      teget  theta < 5
    igne          poligon, mesher kaydindaki `igne_noktalari`ndan birine <= 2 h  (bilinen sivri serit ucu; kapiya girmez)
    olcum_belirsiz  theta >= featureAngle ve poligonun yelpaze-normal sapmasi < theta/4: boyle bir poligon o kirigi asamaz
                    (neredeyse duzlemsel), yani yuz atamasi olcum artefaktidir; ihlal sayilmaz, ayri raporlanir
    komsu_degil  iki CAD yuzu ortak bir egriyi paylasmiyor (ayri raporlanir)
  `dar` bayragi: poligonun dokundugu CAD yuzlerinden biri < 2h genislikte (bilgi; kapiya etkisi yok).

OLCUM 2 - CAD yuz atamasina HIC dayanmayan ikinci olcut (yalniz cad egrileri + poligonun kendi geometrisi)
  cizgi_icinden : CAD egrisinden alinan ornek noktalardan biri poligonun ic kismina (sinira > esik*h, duzleme <= 0.3 h)
                  dusuyor.  Egri sinifi egrinin kendi theta'sindan.
  bukulme       : theta >= 5 olan egriye <= 0.5 h yakin poligonlardan, yelpaze-normal sapmasi >= theta/2 olanlar
                  (poligon kirigi uzerinde bukuluyor).  Teget (theta < 5) yakalanmaz, cizgi_icinden yakalar.
  duzlemsellik  : poligon koselerinin ortalama duzleme uzakligi / h dagilimi (bilgi).

Kullanim:
  feat_ihlal.py --mesh <vaka | polyMesh> --cad cad.vtk [--haric-yuz 1,2,3,4,5,6] [--patch walls] [--json x.json]
                [--vtk ihlal.vtk] [--kayit polyMesher_kayit.json] [--kapi] [--asama PM_STAGE_DUMP] [--egri-nokta]
                [--feature-angle 40] [--esik 0.10] [--esik-bagimsiz 0.15] [--belirsiz-oran 0.25] [--hmax r_cap]
  feat_ihlal.py --yuzey surface.vtk --cad cad.vtk [--haric-yuz ...]        (ucgen yuzey agini ayni olcutle denetler)
  olcek: ag koordinati * olcek = CAD birimi.  Verilmezse kayittaki birim.olcek, yoksa kutu oranindan (10 kuvveti).
  --hmax: yalniz hiz/bellek knob'u (buyuk CAD ucgenlerinin arama icin parcalanma yaricapi); SONUC DEGISMEZ.
  --kayit: igne_noktalari CAD biriminde ([x,y,z,...] ya da [[x,y,z],...]; polyMesher_kayit.json "uzunluklar CAD biriminde").
Cikis kodu: --kapi ile keskin + yumusak + teget > 0 ise 1; mesh/CAD okunamazsa 2.
"""
import argparse
import collections
import json
import os
import re
import sys
import time

import numpy as np

try:  # scipy varsa cKDTree, yoksa numpy izgarasi (ayni arayuz, ayni sonuc)
    from scipy.spatial import cKDTree
    HAVE_SCIPY = True
except Exception:  # pragma: no cover - scipy yokken
    cKDTree = None
    HAVE_SCIPY = False

SINIFLAR = ('keskin', 'yumusak', 'teget', 'igne', 'olcum_belirsiz', 'komsu_degil')
KAPI_SINIFLARI = ('keskin', 'yumusak', 'teget')
ASAMA_SIRASI = ['BLJOIN', 'TOPO_temizlik', 'optimize_onarim', 'katman_duzeltme', 'face_tet_polish', 'orto_polish',
                'smooth_volratio', 'PLANAR_oncesi', 'PLANAR']


# ------------------------------------------------------------------------------------------ uzamsal ag
class _IzgaraAgac:
    """scipy yokken: duzgun izgara.  query(Q, k) ve ball(Q, R) cKDTree ile ayni sonucu verir (siralama haric)."""

    def __init__(self, P):
        self.P = np.asarray(P, float)
        n = len(self.P)
        self.lo = self.P.min(0) if n else np.zeros(3)
        ext = (self.P.max(0) - self.lo) if n else np.ones(3)
        emax = max(float(ext.max()), 1e-300)
        vol = float(np.prod(np.maximum(ext, 0.02 * emax)))        # duz (tek yuzeyli) dagilimlarda hucre boyutu cokmesin
        self.cs = max(float((vol / max(n, 1) * 2.0) ** (1.0 / 3.0)), emax / 512.0, 1e-300)
        self.dim = np.maximum(np.ceil(ext / self.cs).astype(np.int64) + 1, 1)
        c = self._cell(self.P)
        key = self._key(c)
        self.order = np.argsort(key, kind='stable')
        self.skey = key[self.order]
        self.ukey, self.start = np.unique(self.skey, return_index=True)
        self.end = np.append(self.start[1:], len(self.skey))

    def _cell(self, X):
        return np.clip(np.floor((X - self.lo) / self.cs).astype(np.int64), 0, self.dim - 1)

    def _key(self, c):
        return (c[:, 0] * self.dim[1] + c[:, 1]) * self.dim[2] + c[:, 2]

    def _gather(self, cell, r):
        """cell +- r bloktaki noktalarin indeksleri."""
        out = []
        rng = np.arange(-r, r + 1)
        for dx in rng:
            x = cell[0] + dx
            if x < 0 or x >= self.dim[0]:
                continue
            for dy in rng:
                y = cell[1] + dy
                if y < 0 or y >= self.dim[1]:
                    continue
                zs = cell[2] + rng
                zs = zs[(zs >= 0) & (zs < self.dim[2])]
                keys = (x * self.dim[1] + y) * self.dim[2] + zs
                pos = np.searchsorted(self.ukey, keys)
                ok = pos < len(self.ukey)
                ok[ok] = self.ukey[pos[ok]] == keys[ok]
                for p in pos[ok]:
                    out.append(self.order[self.start[p]:self.end[p]])
        return np.concatenate(out) if out else np.zeros(0, np.int64)

    def query(self, Q, k=1):
        Q = np.asarray(Q, float)
        n = len(Q)
        k = int(k)
        kk = min(k, len(self.P))
        D = np.full((n, k), np.inf)
        I = np.full((n, k), len(self.P), np.int64)
        qc = self._cell(Q)
        qk = self._key(qc)
        for key in np.unique(qk):
            m = np.where(qk == key)[0]
            cell = qc[m[0]]
            r = 1
            while True:
                cand = self._gather(cell, r)
                if len(cand) >= kk or r > int(self.dim.max()):
                    d = np.linalg.norm(Q[m][:, None, :] - self.P[cand][None, :, :], axis=2)
                    o = np.argsort(d, axis=1)[:, :kk]
                    dk = np.take_along_axis(d, o, 1)
                    if r > int(self.dim.max()) or dk[:, -1].max() <= r * self.cs:
                        D[m, :kk] = dk
                        I[m, :kk] = cand[o]
                        break
                r += 1
        return (D[:, 0], I[:, 0]) if k == 1 else (D, I)

    def query_ball_point(self, Q, r, return_sorted=False):
        Q = np.asarray(Q, float)
        rr = np.broadcast_to(np.asarray(r, float), (len(Q),))
        res = [None] * len(Q)
        qc = self._cell(Q)
        qk = self._key(qc)
        for key in np.unique(qk):
            m = np.where(qk == key)[0]
            rc = int(np.ceil(rr[m].max() / self.cs))
            cand = self._gather(qc[m[0]], rc)
            d = np.linalg.norm(Q[m][:, None, :] - self.P[cand][None, :, :], axis=2)
            for j, q in enumerate(m):
                res[q] = cand[d[j] <= rr[q]].tolist()
        return res


def Agac(P):
    P = np.ascontiguousarray(P, float)
    return cKDTree(P) if HAVE_SCIPY else _IzgaraAgac(P)


def _ball_pairs(tree, Q, R, K0=16):
    """(qi, pi, d): tree noktalarindan Q[i]'ye R[i] icinde olanlar (d = merkez uzakligi).
    scipy: C'de sinirli-kNN (uzaklik ust siniri R'nin 2^(1/2) basamaklarina yuvarlanir, doyan sorgular K'yi 4 katlar);
    numpy izgarasi: query_ball_point."""
    Q = np.asarray(Q, float)
    R = np.broadcast_to(np.asarray(R, float), (len(Q),))
    if len(Q) == 0:
        return np.zeros(0, np.int64), np.zeros(0, np.int64), np.zeros(0)
    if not HAVE_SCIPY or not isinstance(tree, cKDTree):
        res = tree.query_ball_point(Q, R)
        cnt = np.fromiter((len(r) for r in res), np.int64, count=len(res))
        if cnt.sum() == 0:
            return np.zeros(0, np.int64), np.zeros(0, np.int64), np.zeros(0)
        qi = np.repeat(np.arange(len(res)), cnt)
        pi = np.concatenate([np.asarray(r, np.int64) for r in res if len(r)])
        return qi, pi, np.linalg.norm(Q[qi] - tree.data[pi], axis=1) if hasattr(tree, 'data') else np.linalg.norm(Q[qi] - tree.P[pi], axis=1)
    n = tree.n
    rt = max(float(R.max()) * 1e-9, 1e-300)
    bin_ = np.ceil(np.log2(np.maximum(R, rt) / rt) * 2.0).astype(np.int64)
    Oq, Op, Od = [], [], []
    for b in np.unique(bin_):
        sel = np.where(bin_ == b)[0]
        ub = rt * 2.0 ** (b / 2.0) * (1 + 1e-12)
        K = min(K0, n)
        todo = sel
        while len(todo):
            d, I = tree.query(Q[todo], k=K, distance_upper_bound=ub)
            d = d.reshape(len(todo), -1)
            I = I.reshape(len(todo), -1)
            fin = np.isfinite(d)
            sat = fin[:, -1] & (K < n)
            ok = ~sat
            m = fin & ok[:, None]
            r_, c_ = np.nonzero(m)
            Oq.append(todo[r_])
            Op.append(I[r_, c_])
            Od.append(d[r_, c_])
            todo = todo[sat]
            K = min(K * 4, n)
    qi = np.concatenate(Oq)
    pi = np.concatenate(Op)
    d = np.concatenate(Od)
    k = d <= R[qi]
    return qi[k], pi[k], d[k]


# ------------------------------------------------------------------------------------------ geometri
def nokta_ucgen_uzaklik2(p, a, b, c):
    """Vektorlu Ericson: p'nin ucgen (a,b,c)'ye en yakin noktasinin uzakliginin karesi.  (n,3) girdiler."""
    ab = b - a
    ac = c - a
    ap = p - a
    d1 = (ab * ap).sum(1)
    d2 = (ac * ap).sum(1)
    bp = p - b
    d3 = (ab * bp).sum(1)
    d4 = (ac * bp).sum(1)
    cp = p - c
    d5 = (ab * cp).sum(1)
    d6 = (ac * cp).sum(1)
    va = d3 * d6 - d5 * d4
    vb = d5 * d2 - d1 * d6
    vc = d1 * d4 - d3 * d2
    with np.errstate(divide='ignore', invalid='ignore'):
        den = va + vb + vc
        den = np.where(np.abs(den) < 1e-300, 1.0, den)
        v = vb / den
        w = vc / den
        res = a + ab * v[:, None] + ac * w[:, None]           # ic bolge (yuz)
        t_ab = np.clip(d1 / np.where(d1 - d3 == 0, 1.0, d1 - d3), 0, 1)
        t_ac = np.clip(d2 / np.where(d2 - d6 == 0, 1.0, d2 - d6), 0, 1)
        t_bc = np.clip((d4 - d3) / np.where((d4 - d3) + (d5 - d6) == 0, 1.0, (d4 - d3) + (d5 - d6)), 0, 1)
    done = np.zeros(len(p), bool)

    def put(mask, val):
        m = mask & ~done
        res[m] = val[m]
        done[m] = True
    put((d1 <= 0) & (d2 <= 0), a)
    put((d3 >= 0) & (d4 <= d3), b)
    put((vc <= 0) & (d1 >= 0) & (d3 <= 0), a + ab * t_ab[:, None])
    put((d6 >= 0) & (d5 <= d6), c)
    put((vb <= 0) & (d2 >= 0) & (d6 <= 0), a + ac * t_ac[:, None])
    put((va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0), b + (c - b) * t_bc[:, None])
    d = res - p
    return (d * d).sum(1)


def nokta_dogru_uzaklik2(p, a, b):
    ab = b - a
    t = np.clip(((p - a) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-300), 0, 1)
    d = a + ab * t[:, None] - p
    return (d * d).sum(1)


class KesinEnYakin:
    """Yaricap-sertifikali KESIN en yakin ilkel (ucgen / dogru parcasi) aramasi.

    Her ilkel icin bir merkez c ve yaricap r (ilkelin her noktasi c'ye <= r) verilir.  Uzaklik(q, ilkel) >= |q-c| - r
    oldugundan, bulunmus en iyi uzaklik b iken ancak |q-c| < b + r olan ilkeller daha yakin olabilir: her seviyede
    (yaricaplar 2'nin kuvvetlerine gore gruplu) bu yaricapli bir top sorgusu YAPILIR ve adaylarin tamami gercek uzakliklariyla
    degerlendirilir.  Sonuc ilkel boyutundan, inceltmeden ve k seciminden bagimsizdir; bellek O(ilkel).
    mesafe2(ids, qi) -> kare uzaklik (n,), gecersizler +inf.
    """

    def __init__(self, merkez, yaricap, mesafe2, max_seviye=14):
        self.c = np.ascontiguousarray(merkez, float)
        self.r = np.asarray(yaricap, float)
        self.mesafe2 = mesafe2
        self.n = len(self.c)
        pos = self.r[self.r > 0]
        r0 = max(float(np.median(pos)) / 4.0, 1e-300) if len(pos) else 1.0
        lv = np.clip(np.ceil(np.log2(np.maximum(self.r, r0) / r0)).astype(int), 0, max_seviye)
        self.seviyeler = []
        for l in np.unique(lv):
            ids = np.where(lv == l)[0]
            self.seviyeler.append((ids, Agac(self.c[ids]), float(self.r[ids].max())))
        self.seviyeler.sort(key=lambda s: s[2])        # ince -> kaba

    def sorgu(self, Q, ust=None, ek=(), parca=4096, k0=4):
        """Q (n,3) -> (en_iyi_uzaklik (n,), ilkel_id (n,));  ust: bu uzakligin otesi aranmaz (inf / -1 doner).
        ek: sorgu basina yardimci diziler (n,...) - mesafe2(prim, qidx, Q, ek) ile gecersizlik hesabinda kullanilir."""
        Q = np.asarray(Q, float)
        n = len(Q)
        best2 = np.full(n, np.inf)
        bid = np.full(n, -1, np.int64)
        cap = np.full(n, np.inf) if ust is None else np.broadcast_to(np.asarray(ust, float), (n,))
        if n == 0 or self.n == 0:
            return np.sqrt(best2), bid
        for s0 in range(0, n, parca):
            sl = slice(s0, min(n, s0 + parca))
            self._parca(Q[sl], cap[sl], best2[sl], bid[sl], k0, tuple(e if isinstance(e, str) else e[sl] for e in ek))
        d = np.sqrt(best2)
        return d, bid

    def _parca(self, Q, cap, best2, bid, k0, ek):
        m = len(Q)
        qi_all = np.arange(m)
        for ids, tree, rmax in self.seviyeler:
            # 1) bu seviyedeki en yakin merkez: ilk ust sinir
            d, I = tree.query(Q, k=1)
            self._guncelle(Q, ids[I.ravel()], qi_all, best2, bid, cap, ek)
            # 2) sertifika: |q-c| < b + r olan TUM ilkeller (b = o ana kadar bulunan en iyi, ust ile sinirli)
            b = np.minimum(np.sqrt(best2), cap)
            R = b + rmax
            act = np.where(np.isfinite(R))[0]
            if len(act):
                qi, pi, dc = _ball_pairs(tree, Q[act], R[act])
                if len(qi):
                    gid_ = ids[pi]
                    qg = act[qi]
                    # ilkele ozgu yaricapla ele: uzaklik >= |q-c| - r >= b ise daha yakin olamaz
                    k = (dc - self.r[gid_]) <= b[qg]
                    if k.any():
                        self._guncelle(Q, gid_[k], qg[k], best2, bid, cap, ek)
            # 3) hic gecerli bulunamadi ve ust yok: gecerli bulunana dek k'yi buyut
            miss = np.where(~np.isfinite(best2) & ~np.isfinite(cap))[0]
            kk = 1
            while len(miss) and kk < len(ids):
                kk = min(len(ids), kk * 4)
                d, I = tree.query(Q[miss], k=kk)
                I = I.reshape(len(miss), -1)
                self._guncelle(Q, ids[I.ravel()], np.repeat(miss, I.shape[1]), best2, bid, cap, ek)
                miss = miss[~np.isfinite(best2[miss])]

    def _guncelle(self, Q, prim, qidx, best2, bid, cap, ek):
        if len(prim) == 0:
            return
        d2 = self.mesafe2(prim, qidx, Q, ek)
        d2 = np.where(d2 <= cap[qidx] ** 2, d2, np.inf)
        # her sorgu icin en kucuk
        o = np.lexsort((d2, qidx))
        qs = qidx[o]
        first = np.concatenate([[True], qs[1:] != qs[:-1]])
        qf = qs[first]
        d2f = d2[o][first]
        pf = prim[o][first]
        better = d2f < best2[qf]
        best2[qf[better]] = d2f[better]
        bid[qf[better]] = pf[better]


# ------------------------------------------------------------------------------------------ girdi
_VTK_ANAHTAR = re.compile(rb"^(POINTS|POLYGONS|CELL_DATA|POINT_DATA|SCALARS|FIELD|VERTICES|LINES|"
                          rb'TRIANGLE_STRIPS|METADATA|NORMALS|VECTORS)\b', re.M)


def _sayilar(b, dtype=float):
    a = np.fromstring(b.decode('latin1').replace(',', ' '), sep=' ')
    return a if dtype is float else a.astype(dtype)


def oku_vtk(yol):
    """ASCII POLYDATA -> (P (n,3), T (m,3) ucgenler, skalerler {ad: (m,)}).  Dortgenler yelpazeyle ucgenlenir."""
    d = open(yol, 'rb').read()
    kons = [(m.start(), m.group(1)) for m in _VTK_ANAHTAR.finditer(d)]
    kons.append((len(d), b'SON'))
    P = T = None
    sk = {}
    ncell = None
    sira = None
    for (s, ad), (e, _) in zip(kons[:-1], kons[1:]):
        satir_sonu = d.find(b'\n', s)
        ilk = d[s:satir_sonu].split()
        govde = d[satir_sonu + 1:e]
        if ad == b'POINTS':
            n = int(ilk[1])
            P = _sayilar(govde)[:3 * n].reshape(n, 3)
        elif ad == b'POLYGONS':
            m, tot = int(ilk[1]), int(ilk[2])
            a = _sayilar(govde, np.int64)[:tot]
            if tot == 4 * m and (a[0::4] == 3).all():
                T = a.reshape(m, 4)[:, 1:4]
                sira = np.arange(m)
            else:  # karisik poligonlar: yelpazeyle ucgenle, hucre indeksini koru
                tris, hc, i, c = [], [], 0, 0
                while i < len(a):
                    k = int(a[i])
                    v = a[i + 1:i + 1 + k]
                    for j in range(1, k - 1):
                        tris.append((v[0], v[j], v[j + 1]))
                        hc.append(c)
                    i += k + 1
                    c += 1
                T = np.array(tris, np.int64)
                sira = np.array(hc, np.int64)
            ncell = m
        elif ad == b'SCALARS':
            ad_s = ilk[1].decode()
            kalan = govde.split(b'\n', 1)[1] if govde.lstrip().startswith(b'LOOKUP_TABLE') else govde
            sk[ad_s] = _sayilar(kalan)
        elif ad == b'LOOKUP_TABLE':
            pass
    if P is None or T is None:
        raise ValueError('VTK okunamadi (POINTS/POLYGONS yok): %s' % yol)
    out = {}
    for k, v in sk.items():
        if ncell is not None and len(v) >= ncell:
            out[k] = v[:ncell][sira]
    return P, T, out


def _of_listeler(d, dtype, ncomp=1, ascii_=False):
    """OpenFOAM liste dosyasi: ikili ya da ASCII -> liste of numpy dizileri (faceCompactList icin iki liste)."""
    pos = d.find(b'}') + 1
    res = []
    pat = re.compile(rb'(?:\s|//[^\n]*\n)*(\d+)\s*\(')
    while True:
        m = pat.match(d, pos)
        if not m:
            break
        n = int(m.group(1))
        st = m.end()
        if ascii_:
            # ")" ile biten blok: parantezleri sayarak
            depth, i = 1, st
            while depth:
                j1, j2 = d.find(b'(', i), d.find(b')', i)
                if j2 < 0:
                    raise ValueError('ASCII liste kapanmiyor')
                if 0 <= j1 < j2:
                    depth += 1
                    i = j1 + 1
                else:
                    depth -= 1
                    i = j2 + 1
            blok = d[st:i - 1]
            res.append(blok)
            pos = i
        else:
            it = np.dtype(dtype).itemsize
            res.append(np.frombuffer(d, dtype=dtype, count=n * ncomp, offset=st).copy())
            pos = st + n * ncomp * it + 1
    return res


def _format(d):
    m = re.search(rb'format\s+(\w+)', d[:2000])
    return m.group(1).decode() if m else 'binary'


def oku_polymesh(yol, yamalar=None):
    """polyMesh -> (points (n,3), faceOffsets, faceNodes, patches {ad: (startFace, nFaces)}).  Yalniz gereken dosyalar."""
    if os.path.isdir(os.path.join(yol, 'constant', 'polyMesh')):
        yol = os.path.join(yol, 'constant', 'polyMesh')
    dp = open(os.path.join(yol, 'points'), 'rb').read()
    asc = _format(dp) == 'ascii'
    if asc:
        blok = _of_listeler(dp, float, 3, True)[0]
        pts = _sayilar(blok.replace(b'(', b' ').replace(b')', b' ')).reshape(-1, 3)
    else:
        pts = _of_listeler(dp, '<f8', 3)[0].reshape(-1, 3)
    df = open(os.path.join(yol, 'faces'), 'rb').read()
    if _format(df) == 'ascii':
        blok = _of_listeler(df, int, 1, True)[0]
        tok = _sayilar(blok.replace(b'(', b' ').replace(b')', b' '), np.int64)
        offs, nodes, i = [0], [], 0
        while i < len(tok):
            k = int(tok[i])
            nodes.append(tok[i + 1:i + 1 + k])
            offs.append(offs[-1] + k)
            i += k + 1
        fo = np.array(offs, np.int64)
        fn = np.concatenate(nodes) if nodes else np.zeros(0, np.int64)
    else:
        a, b = _of_listeler(df, '<i4')[:2]
        fo, fn = a.astype(np.int64), b.astype(np.int64)
    txt = open(os.path.join(yol, 'boundary'), 'rb').read().decode('latin1')
    patches = {}
    for m in re.finditer(r'(\w+)\s*\{([^}]*)\}', txt[txt.find('}') + 1:]):
        nf = re.search(r'nFaces\s+(\d+)', m.group(2))
        sf = re.search(r'startFace\s+(\d+)', m.group(2))
        if nf and sf:
            patches[m.group(1)] = (int(sf.group(1)), int(nf.group(1)))
    return pts, fo, fn, patches


# ------------------------------------------------------------------------------------------ CAD dizini
class CadIndex:
    """cad.vtk ucgenleri + CAD egrileri (her CAD yuzunun kendi sinir kenarlari, komsu yuz ucgeniyle eslenmis)."""

    def __init__(self, P, T, F, haric=(), feature_angle=40.0, cift_tol=0.5, log=None):
        P = np.asarray(P, float)
        keep = ~np.isin(F, list(haric)) if len(haric) else np.ones(len(T), bool)
        self.P, self.T, self.F = P, np.asarray(T)[keep], np.asarray(F)[keep].astype(np.int64)
        self.feature_angle = float(feature_angle)
        A, B, C = P[self.T[:, 0]], P[self.T[:, 1]], P[self.T[:, 2]]
        self.A, self.B, self.C = A, B, C
        nv = np.cross(B - A, C - A)
        alan2 = np.linalg.norm(nv, axis=1)
        self.n = nv / np.maximum(alan2, 1e-300)[:, None]
        self.alan = 0.5 * alan2
        cen = (A + B + C) / 3.0
        r = np.max(np.stack([np.linalg.norm(A - cen, axis=1), np.linalg.norm(B - cen, axis=1),
                             np.linalg.norm(C - cen, axis=1)]), axis=0)
        lo, hi = P[self.T].reshape(-1, 3).min(0), P[self.T].reshape(-1, 3).max(0)
        self.lo, self.hi = lo, hi
        self.diag = float(np.linalg.norm(hi - lo))
        self.max_parca = 1_500_000
        self._ara_kur(self.A, self.B, self.C, np.arange(len(self.T)))
        self.r_cap = None
        self._egriler(cift_tol)
        self.log = log

    # -- en yakin ucgen -------------------------------------------------------------------
    def _ara_kur(self, A, B, C, par):
        """Arama ilkelleri = (A,B,C) parcalari; par: ana ucgen indeksi.  Duzlemsel ucgenin parcalara bolunmesi geometriyi
        degistirmez: parcalara en kisa uzaklik = ana ucgene uzaklik (KESIN).  Yalniz aramayi hizlandirir."""
        self.pA, self.pB, self.pC, self.par = A, B, C, par
        cen = (A + B + C) / 3.0
        r = np.max(np.stack([np.linalg.norm(A - cen, axis=1), np.linalg.norm(B - cen, axis=1),
                             np.linalg.norm(C - cen, axis=1)]), axis=0)
        self.tri_ara = KesinEnYakin(cen, r, self._tri_mesafe2)

    def hazirla_ara(self, r_cap, max_parca=None):
        """Buyuk ucgenleri orta nokta bolmesiyle yaricapi <= r_cap olana dek parcala (bellek siniri max_parca).
        SONUC DEGISMEZ (kesin arama); yalniz hiz / bellek.  r_cap None: bolme yok."""
        if max_parca:
            self.max_parca = max_parca
        A, B, C, par = self.A, self.B, self.C, np.arange(len(self.T))
        if r_cap is None:
            self._ara_kur(A, B, C, par)
            self.r_cap = None
            return
        cen = (A + B + C) / 3.0
        r0 = np.max(np.stack([np.linalg.norm(A - cen, axis=1), np.linalg.norm(B - cen, axis=1),
                              np.linalg.norm(C - cen, axis=1)]), axis=0)
        while True:     # parca sayisi tahmini: her bolme yaricapi ~yariya indirir, parca sayisi x4
            k = np.maximum(0, np.ceil(np.log2(np.maximum(r0, 1e-300) / r_cap))).astype(np.float64)
            if float((4.0 ** k).sum()) <= self.max_parca:
                break
            r_cap *= 1.5
        if self.r_cap == r_cap:
            return
        while True:
            cen = (A + B + C) / 3.0
            r = np.max(np.stack([np.linalg.norm(A - cen, axis=1), np.linalg.norm(B - cen, axis=1),
                                 np.linalg.norm(C - cen, axis=1)]), axis=0)
            big = r > r_cap
            if not big.any():
                break
            a, b, c, pp = A[big], B[big], C[big], par[big]
            m01, m12, m20 = (a + b) / 2, (b + c) / 2, (c + a) / 2
            A = np.concatenate([A[~big], a, m01, m20, m01])
            B = np.concatenate([B[~big], m01, b, m12, m12])
            C = np.concatenate([C[~big], m20, m12, c, m20])
            par = np.concatenate([par[~big], pp, pp, pp, pp])
        self._ara_kur(A, B, C, par)
        self.r_cap = r_cap

    def _tri_mesafe2(self, prim, qi, Q, ek):
        d2 = nokta_ucgen_uzaklik2(Q[qi], self.pA[prim], self.pB[prim], self.pC[prim])
        mod = ek[0] if len(ek) else None
        par = self.par[prim]
        if mod == 'yon':       # poligon normaliyle ters bakan CAD ucgenlerini ele
            d2 = np.where((self.n[par] * ek[1][qi]).sum(1) < -0.2, np.inf, d2)
        elif mod == 'baska_yuz':
            d2 = np.where(self.F[par] == ek[1][qi], np.inf, d2)
        elif mod == 'yuz':
            d2 = np.where(self.F[par] != ek[1][qi], np.inf, d2)
        return d2

    def sorgu_ucgen(self, Q, ust=None, ek=()):
        """Kesin en yakin ANA ucgen: (uzaklik, ana ucgen indeksi (-1: yok))."""
        d, t = self.tri_ara.sorgu(Q, ust=ust, ek=ek)
        return d, np.where(t >= 0, self.par[np.maximum(t, 0)], -1)

    def en_yakin_yuz(self, Q, nrm=None):
        """Q (n,3) -> (CAD yuz kimligi, uzaklik, ucgen indeksi).  nrm: disa (CAD yonune) poligon normali -> ters bakanlar elenir."""
        Q = np.asarray(Q, float)
        n = len(Q)
        if nrm is None:
            d, t = self.sorgu_ucgen(Q)
        else:
            d, t = self.sorgu_ucgen(Q, ek=('yon', nrm))
            kayip = np.where(t < 0)[0]
            if len(kayip):     # hic uygun yonlu ucgen yoksa yonsuz
                d2, t2 = self.sorgu_ucgen(Q[kayip])
                d[kayip], t[kayip] = d2, t2
        return self.F[np.maximum(t, 0)], d, t

    # -- egriler ---------------------------------------------------------------------------
    def _egriler(self, cift_tol):
        P, T, F = self.P, self.T, self.F
        tol = 1e-7 * self.diag
        key = np.round(P / tol).astype(np.int64)
        _, w = np.unique(key, axis=0, return_inverse=True)
        w = w.ravel()
        Tw = w[T]
        e_loc = np.array([[0, 1], [1, 2], [2, 0]])
        E = np.sort(Tw[:, e_loc], axis=2).reshape(-1, 2)
        tri = np.repeat(np.arange(len(T)), 3)
        eloc = np.tile(np.arange(3), len(T))
        yuz = F[tri]
        K = np.column_stack([yuz, E])
        _, inv, cnt = np.unique(K, axis=0, return_inverse=True, return_counts=True)
        sinir = cnt[inv.ravel()] == 1
        tri, eloc, yuz = tri[sinir], eloc[sinir], yuz[sinir]
        a = P[T[tri, e_loc[eloc, 0]]]
        b = P[T[tri, e_loc[eloc, 1]]]
        L = np.linalg.norm(b - a, axis=1)
        ok = L > 1e-9 * self.diag
        tri, yuz, a, b, L = tri[ok], yuz[ok], a[ok], b[ok], L[ok]
        mid = 0.5 * (a + b)
        # komsu yuz: kenar ortasina en yakin BASKA YUZUN ucgeni (kesin), uzaklik <= cift_tol * kenar boyu
        d, nbt = self.sorgu_ucgen(mid, ust=cift_tol * L + 1e-9 * self.diag,
                                    ek=('baska_yuz', yuz))
        var = nbt >= 0
        ang = np.full(len(mid), np.nan)
        ang[var] = np.degrees(np.arccos(np.clip((self.n[tri[var]] * self.n[nbt[var]]).sum(1), -1, 1)))
        nb = np.where(var, F[np.maximum(nbt, 0)], -1)
        # yuz genisligi ~ 2A / cevre (yalniz bilgi: dar serit)
        Af = np.zeros(int(F.max()) + 2)
        np.add.at(Af, F, self.alan)
        per = np.zeros_like(Af)
        np.add.at(per, yuz, L)
        self.genislik = {int(f): float(2 * Af[f] / per[f]) if per[f] > 0 else np.inf for f in np.unique(F)}
        # sadece komsusu olan kenarlar egridir (tek yuzun dikisi / acik sinir degil)
        self.seg_a, self.seg_b, self.seg_L = a[var], b[var], L[var]
        self.seg_aci = ang[var]
        self.seg_n1 = self.n[tri[var]]                    # egrinin iki yanindaki ucgen normalleri (egrinin kendi ozelligi)
        self.seg_n2 = self.n[nbt[var]]
        self.seg_cift = np.stack([np.minimum(yuz[var], nb[var]), np.maximum(yuz[var], nb[var])], 1)
        self.n_kenar_toplam = len(L)
        self.n_kenar_komsusuz = int((~var).sum())
        # cift tablosu
        self.cift_aci, self.cift_boy = {}, {}
        if len(self.seg_L):
            o = np.lexsort((self.seg_cift[:, 1], self.seg_cift[:, 0]))
            cs = self.seg_cift[o]
            bas = np.concatenate([[True], (cs[1:] != cs[:-1]).any(1)])
            idx = np.where(bas)[0]
            bit = np.append(idx[1:], len(cs))
            for s_, e_ in zip(idx, bit):
                k = (int(cs[s_, 0]), int(cs[s_, 1]))
                g = o[s_:e_]
                self.cift_aci[k] = float(np.median(self.seg_aci[g]))
                self.cift_boy[k] = float(self.seg_L[g].sum()) / 2.0     # iki yuzun sinirindan iki kez sayilir
        mid_c = 0.5 * (self.seg_a + self.seg_b)
        self.egri_ara = KesinEnYakin(mid_c, 0.5 * self.seg_L, self._seg_mesafe2) if len(mid_c) else None

    def _seg_mesafe2(self, prim, qi, Q, ek):
        return nokta_dogru_uzaklik2(Q[qi], self.seg_a[prim], self.seg_b[prim])

    def egri_uzakligi(self, Q, ust=None):
        """Q -> (en yakin CAD egrisine kesin uzaklik, parca indeksi); ust'ten uzaksa (inf, -1)."""
        Q = np.asarray(Q, float)
        if self.egri_ara is None:
            return np.full(len(Q), np.inf), np.full(len(Q), -1, np.int64)
        return self.egri_ara.sorgu(Q, ust=ust)

    def egri_ornekleri(self, s):
        """Egri parcalarini <= s aralikla orneklendir -> (nokta (m,3), parca indeksi (m,))."""
        if not len(self.seg_L):
            return np.zeros((0, 3)), np.zeros(0, np.int64)
        ns = np.maximum(1, np.ceil(self.seg_L / s).astype(np.int64))
        sid = np.repeat(np.arange(len(ns)), ns)
        j = np.arange(ns.sum()) - np.repeat(np.cumsum(ns) - ns, ns)
        t = (j + 0.5) / ns[sid]
        return self.seg_a[sid] + (self.seg_b - self.seg_a)[sid] * t[:, None], sid

    def aci_sinifi(self, aci):
        if aci is None or not np.isfinite(aci):
            return 'komsu_degil'
        return 'keskin' if aci >= self.feature_angle else ('yumusak' if aci >= 5.0 else 'teget')

    def cift_acisi(self, f1, f2, ref, h):
        """(f1,f2) ortak egri paylasiyorsa medyan aci; paylasmiyorsa ref noktasina yakin ucgenlerden (eslenmis
        kenar yoksa bile ES DUZLEMLI cift 0.0 verir).  Ucgenler birbirinden > 2h uzaktaysa None (komsu degil)."""
        k = (min(f1, f2), max(f1, f2))
        if k in self.cift_aci:
            return self.cift_aci[k]
        q = np.asarray(ref, float)[None, :]
        n = len(q)
        d1, t1 = self.sorgu_ucgen(q, ek=('yuz', np.array([f1])))
        d2, t2 = self.sorgu_ucgen(q, ek=('yuz', np.array([f2])))
        if t1[0] < 0 or t2[0] < 0:
            return None
        # iki ucgen arasi uzaklik: t1'in en yakin noktasi - t2'ye
        c1 = (self.A[t1[0]] + self.B[t1[0]] + self.C[t1[0]]) / 3
        d12 = np.sqrt(nokta_ucgen_uzaklik2(c1[None, :], self.A[t2], self.B[t2], self.C[t2])[0])
        if d12 > 2.0 * h:
            return None
        return float(np.degrees(np.arccos(np.clip(np.dot(self.n[t1[0]], self.n[t2[0]]), -1, 1))))


# ------------------------------------------------------------------------------------------ poligon geometrisi
class Poligonlar:
    """Poligon i: idx[off[i]:off[i+1]] (X'in satirlari).  Merkez = kose ortalamasi; alan vektoru yelpazeden."""

    def __init__(self, X, off, idx):
        self.X, self.off, self.idx = X, np.asarray(off), np.asarray(idx)
        self.n = len(self.off) - 1
        self.cnt = np.diff(self.off)
        self.pid = np.repeat(np.arange(self.n), self.cnt)
        V = X[self.idx]
        cen = np.zeros((self.n, 3))
        np.add.at(cen, self.pid, V)
        cen /= self.cnt[:, None]
        self.cen = cen
        nxt = np.arange(len(self.idx)) + 1
        nxt[self.off[1:] - 1] = self.off[:-1]
        self.nxt = nxt
        S = np.zeros((self.n, 3))
        np.add.at(S, self.pid, 0.5 * np.cross(V - cen[self.pid], V[nxt] - cen[self.pid]))
        self.S = S
        self.alan = np.linalg.norm(S, axis=1)
        self.h = np.sqrt(self.alan)
        self.nh = S / np.maximum(self.alan, 1e-300)[:, None]
        self.R = np.zeros(self.n)
        np.maximum.at(self.R, self.pid, np.linalg.norm(V - cen[self.pid], axis=1))

    def yelpaze_sapma(self, sec=None):
        """Yelpaze ucgenlerinin (merkez, kose k, kose k+1) normalleri arasi en buyuk aci (derece).
        Alani kucuk ucgenler (< ortalama alanin %5'i) gurultu olmasin diye atlanir."""
        sec = np.arange(self.n) if sec is None else np.asarray(sec)
        out = np.zeros(len(sec))
        c = self.cnt[sec]
        for m in np.unique(c):
            g = np.where(c == m)[0]
            p = sec[g]
            ii = self.off[p][:, None] + np.arange(m)[None, :]
            V = self.X[self.idx[ii]]
            Vn = self.X[self.idx[self.nxt[ii]]]
            cen = self.cen[p][:, None, :]
            nv = np.cross(V - cen, Vn - cen)
            a = np.linalg.norm(nv, axis=2)
            ok = a >= 0.05 * a.mean(1, keepdims=True) / 1.0
            u = nv / np.maximum(a, 1e-300)[:, :, None]
            dot = np.einsum('gij,gkj->gik', u, u)
            mask = ok[:, :, None] & ok[:, None, :]
            dot = np.where(mask, dot, 1.0)
            out[g] = np.degrees(np.arccos(np.clip(dot.min(axis=(1, 2)), -1, 1)))
        return out

    def duzlemsellik(self):
        """Kose ortalama duzleme uzakligi (max) / h."""
        V = self.X[self.idx]
        z = np.abs(((V - self.cen[self.pid]) * self.nh[self.pid]).sum(1))
        m = np.zeros(self.n)
        np.maximum.at(m, self.pid, z)
        return m / np.maximum(self.h, 1e-300)


# ------------------------------------------------------------------------------------------ denetim
class Ayar:
    def __init__(self, **kw):
        self.tol_rel = 0.05      # ic nokta: egriye uzaklik > max(tol_rel*h, tol_abs)
        self.tol_abs_goreli = 1e-6   # tol_abs = tol_abs_goreli * CAD kutu kosegeni
        self.esik = 0.10         # ihlal: derinlik > esik*h
        self.esik_bag = 0.15     # cizgi_icinden: egri ornegi sinira > esik_bag*h iceride (projeksiyon / kiris payi)
        self.igne_yaricap = 2.0  # igne: kayittaki noktaya <= 2 h
        self.belirsiz_oran = 0.25   # olcum_belirsiz: yelpaze sapmasi < theta * oran (theta >= featureAngle)
        self.bukulme_oran = 0.5     # bukulme: sapma >= theta * oran
        self.bukulme_mesafe = 0.5   # bukulme: egriye <= 0.5 h
        self.duzlem_kapi = 0.3      # cizgi_icinden: duzleme <= 0.3 h
        self.taraf_kapi = 0.2       # cizgi_icinden: poligon normali . egri yuzey normali > 0.2 (ayni taraf)
        self.ornek_oran = 0.25      # egri ornek araligi = oran * (p10 poligon h)
        self.max_ornek = 3_000_000
        self.r_cap = None           # CAD ucgen parcalama yaricapi (hiz/bellek; sonuc degismez); None: ag h'sinden
        self.r_cap_oran = 3.0       # r_cap = oran * ortanca poligon h
        self.max_parca = 1_500_000  # parca sayisi ust siniri (bellek); asilirsa r_cap buyutulur
        self.__dict__.update(kw)


def _egri_icinden(pg, cad, aday, nrm, ay, log):
    """CAD yuz atamasina dayanmayan olcut: CAD egrisinden ornek noktalar poligonun IC kismina dusuyor mu."""
    if not len(aday) or not len(cad.seg_L):
        return np.zeros(len(aday), bool), np.zeros(len(aday)), np.full(len(aday), -1, np.int64)
    s = ay.ornek_oran * float(np.percentile(pg.h[aday], 10))
    toplam = float(cad.seg_L.sum())
    s = max(s, toplam / ay.max_ornek, 1e-12)
    pts, sid = cad.egri_ornekleri(s)
    tree = Agac(pts)
    qi, pi, _ = _ball_pairs(tree, pg.cen[aday], pg.R[aday] + 0.5 * s)
    p = aday[qi]
    q = pts[pi]
    z = ((q - pg.cen[p]) * pg.nh[p]).sum(1)
    k = np.abs(z) <= ay.duzlem_kapi * pg.h[p]
    # taraf kapisi: poligon normali egrinin iki yanindaki yuzeyin en az biriyle ayni yone bakmali (ince levhanin
    # ters tarafindaki egriyi saymasin).  Yalniz egrinin kendi ucgen normallerini kullanir, yuz atamasi yok.
    al = np.maximum((nrm[p] * cad.seg_n1[sid[pi]]).sum(1), (nrm[p] * cad.seg_n2[sid[pi]]).sum(1))
    k &= al > ay.taraf_kapi
    qi, pi, p, q = qi[k], pi[k], p[k], q[k]
    pos_l, dep_l, sid_l = [], [], []
    cnt = pg.cnt[p]
    for m in np.unique(cnt):
        g = np.where(cnt == m)[0]
        pp = p[g]
        ii = pg.off[pp][:, None] + np.arange(m)[None, :]
        V = pg.X[pg.idx[ii]] - pg.cen[pp][:, None, :]
        nn = pg.nh[pp]
        e1 = V[:, 0, :] - (V[:, 0, :] * nn).sum(1, keepdims=True) * nn
        e1 /= np.maximum(np.linalg.norm(e1, axis=1), 1e-300)[:, None]
        e2 = np.cross(nn, e1)
        vx = (V * e1[:, None, :]).sum(2)
        vy = (V * e2[:, None, :]).sum(2)
        qq = q[g] - pg.cen[pp]
        qx = (qq * e1).sum(1)[:, None]
        qy = (qq * e2).sum(1)[:, None]
        x1, y1 = vx, vy
        x2, y2 = np.roll(vx, -1, 1), np.roll(vy, -1, 1)
        cross = ((y1 > qy) != (y2 > qy))
        with np.errstate(divide='ignore', invalid='ignore'):
            xi = (x2 - x1) * (qy - y1) / np.where(y2 == y1, 1.0, y2 - y1) + x1
        ic = (cross & (qx < xi)).sum(1) % 2 == 1
        ex, ey = x2 - x1, y2 - y1
        with np.errstate(divide='ignore', invalid='ignore'):
            t = np.clip(((qx - x1) * ex + (qy - y1) * ey) / np.maximum(ex * ex + ey * ey, 1e-300), 0, 1)
        dist = np.sqrt((x1 + ex * t - qx) ** 2 + (y1 + ey * t - qy) ** 2).min(1)
        pos_l.append(qi[g])
        dep_l.append(np.where(ic, dist, 0.0))
        sid_l.append(sid[pi[g]])
    derin = np.zeros(len(aday))
    seg = np.full(len(aday), -1, np.int64)
    if pos_l:
        pos, dep, sd = np.concatenate(pos_l), np.concatenate(dep_l), np.concatenate(sid_l)
        o = np.lexsort((dep, pos))          # her poligonun en derin ornegi son sirada
        pos, dep, sd = pos[o], dep[o], sd[o]
        son = np.concatenate([pos[1:] != pos[:-1], [True]])
        derin[pos[son]] = dep[son]
        seg[pos[son]] = sd[son]
    bayrak = derin > ay.esik_bag * pg.h[aday]
    return bayrak, derin, seg


def denetle(cad, X, off, idx, ay=None, igne_noktalari=None, ek_bilgi=None, log=print):
    """Duvar poligonlarini denetler.  X: koordinatlar (CAD birimi), poligon i = idx[off[i]:off[i+1]].
    Donus: dict(ihlal=[...], sayac=..., bagimsiz=..., bilgi=...)."""
    ay = ay or Ayar()
    t0 = time.time()
    pg = Poligonlar(X, off, idx)
    tol_abs = ay.tol_abs_goreli * cad.diag
    cad.hazirla_ara(ay.r_cap if ay.r_cap else ay.r_cap_oran * float(np.median(pg.h)), ay.max_parca)
    log('[ARAMA] cad_ucgen=%d parca=%d r_cap=%.4g' % (len(cad.T), len(cad.par), cad.r_cap or 0.0))
    # yon: poligon normali ile en yakin CAD ucgeni normali ayni mi (OpenFOAM sinir yuzu govdenin icine bakar -> ters)
    smp = np.linspace(0, pg.n - 1, min(pg.n, 4000)).astype(int)
    _, _, t = cad.en_yakin_yuz(pg.cen[smp])
    isaret = np.median((cad.n[t] * pg.nh[smp]).sum(1))
    flip = 1.0 if isaret >= 0 else -1.0
    nrm = pg.nh * flip
    tol_i = np.maximum(ay.tol_rel * pg.h, tol_abs)
    itree = Agac(np.asarray(igne_noktalari, float)) if igne_noktalari is not None and len(igne_noktalari) else None
    # --- aday: merkezden egriye uzaklik <= R + tol (egri poligonun kuresinden gecmiyorsa ihlal imkansiz)
    dcen, seg_c = cad.egri_uzakligi(pg.cen, ust=pg.R + tol_i)
    aday = np.where(np.isfinite(dcen))[0]
    # --- kose duzeyi: egriye uzaklik (benzersiz nokta), yalniz adaylar
    cp = pg.cnt[aday]
    ci = np.concatenate([np.arange(pg.off[p], pg.off[p + 1]) for p in aday]) if len(aday) else np.zeros(0, np.int64)
    c_pid = pg.pid[ci]                    # global poligon
    c_v = pg.idx[ci]
    uv, inv = np.unique(c_v, return_inverse=True)
    ust_v = np.zeros(len(uv))
    np.maximum.at(ust_v, inv, 3.0 * pg.R[c_pid])
    dv_u, seg_u = cad.egri_uzakligi(X[uv], ust=ust_v)
    dv = dv_u[inv]
    dv = np.where(np.isfinite(dv), dv, 3.0 * pg.R[c_pid])      # ust'ten uzak: en az o kadar
    ic = dv > tol_i[c_pid]
    nic = np.bincount(c_pid[ic], minlength=pg.n)
    sec = ic & (nic[c_pid] >= 2)
    # --- ic koselerin CAD yuzu (poligon normaliyle yon suzgecli kesin en yakin ucgen)
    k_pid, k_v, k_dv = c_pid[sec], c_v[sec], dv[sec]
    # once benzersiz noktalar icin yonsuz kesin en yakin ucgen; yalniz poligon normaliyle ters bakanlar yonlu yeniden sorgulanir
    # (yonsuz en yakin ucgen yon suzgecini geciyorsa suzgecli en yakin da odur: sonuc ayni)
    uk, ik = np.unique(k_v, return_inverse=True)
    fu, _, tu = cad.en_yakin_yuz(X[uk])
    fv = fu[ik]
    ters = np.where((cad.n[tu[ik]] * nrm[k_pid]).sum(1) < -0.2)[0] if len(k_v) else np.zeros(0, np.int64)
    if len(ters):
        fv[ters], _, _ = cad.en_yakin_yuz(X[k_v[ters]], nrm=nrm[k_pid[ters]])
    log('[YUZ] ic_kose=%d benzersiz=%d yonlu_yeniden=%d' % (len(k_v), len(uk), len(ters)))
    ihl = []
    cift_listesi = []
    if len(k_pid):
        o = np.lexsort((fv, k_pid))
        kp, kf, kd = k_pid[o], fv[o], k_dv[o]
        bas = np.concatenate([[True], (kp[1:] != kp[:-1]) | (kf[1:] != kf[:-1])])
        gi = np.where(bas)[0]
        gp, gf = kp[gi], kf[gi]
        gd = np.maximum.reduceat(kd, gi)
        o2 = np.lexsort((-gd, gp))
        gp, gf, gd = gp[o2], gf[o2], gd[o2]
        pb = np.concatenate([[True], gp[1:] != gp[:-1]])
        pi_ = np.where(pb)[0]
        pn = np.append(pi_[1:], len(gp)) - pi_
        for s_, c_ in zip(pi_, pn):
            if c_ < 2:
                continue
            cift_listesi.append((int(gp[s_]), int(gf[s_]), int(gf[s_ + 1]), float(gd[s_ + 1])))
    toplam_asan = len(cift_listesi)
    adaylar = [c for c in cift_listesi if c[3] > ay.esik * pg.h[c[0]]]
    # sapma: yalniz ihlal adaylari icin
    sapma = {}
    if adaylar:
        pids = np.array([c[0] for c in adaylar])
        sp = pg.yelpaze_sapma(pids)
        sapma = dict(zip(pids.tolist(), sp.tolist()))
    # igne
    igne_p = np.zeros(pg.n, bool)
    if itree is not None:
        pa = np.array([c[0] for c in adaylar], np.int64)
        if len(pa):
            d, _ = itree.query(pg.cen[pa])
            igne_p[pa[d <= ay.igne_yaricap * pg.h[pa]]] = True
    # dar bayragi icin dokunulan yuzler
    touch = collections.defaultdict(set)
    adayset = {c[0] for c in adaylar}
    if adayset:
        m = np.isin(k_pid, list(adayset))
        for p_, f_ in zip(k_pid[m], fv[m]):
            touch[int(p_)].add(int(f_))
    ihlal = []
    for p, f1, f2, depth in adaylar:
        h = float(pg.h[p])
        pair = (min(f1, f2), max(f1, f2))
        ang = cad.cift_acisi(f1, f2, pg.cen[p], h)
        sn = cad.aci_sinifi(ang)
        sp = sapma.get(p, 0.0)
        if igne_p[p]:
            sn = 'igne'
        elif sn == 'keskin' and sp < ay.belirsiz_oran * ang:
            sn = 'olcum_belirsiz'
        yuzler = touch[p] | {f1, f2}
        if seg_c[p] >= 0:                     # merkeze en yakin CAD egrisinin iki yuzu de (serit yuzu koselere dusmeyebilir)
            yuzler |= {int(cad.seg_cift[seg_c[p], 0]), int(cad.seg_cift[seg_c[p], 1])}
        wmin = min(cad.genislik.get(f, np.inf) for f in yuzler)
        ihlal.append(dict(face=int(p), cad=list(pair), derinlik=depth, h=h, rel=depth / h if h > 0 else 0.0,
                          aci=None if ang is None else float(ang), sinif=sn, merkez=pg.cen[p].tolist(),
                          sapma=float(sp), dar_genislik=float(wmin), dar=bool(wmin < 2.0 * h)))
    # --- BAGIMSIZ olcut (CAD yuz atamasi yok)
    t1 = time.time()
    bag = dict(cizgi_icinden=dict(toplam=0, keskin=0, yumusak=0, teget=0, yok=0), bukulme=0, bukulme_aday=0,
               bukulme_yakin=0, bukulme_yakin_aday=0)
    ic_p = []
    if len(aday):
        bay, derin, sg = _egri_icinden(pg, cad, aday, nrm, ay, log)
        jj = np.where(bay)[0]
        th_j = np.array([cad.seg_aci[sg[j]] if sg[j] >= 0 else np.nan for j in jj])
        sp_j = pg.yelpaze_sapma(aday[jj]) if len(jj) else np.zeros(0)
        for j, a_, sp_ in zip(jj, th_j, sp_j):
            pj = int(aday[j])
            sn_ = cad.aci_sinifi(a_)
            if itree is not None and itree.query(pg.cen[pj][None, :])[0][0] <= ay.igne_yaricap * pg.h[pj]:
                sn_ = 'igne'
            elif sn_ == 'keskin' and sp_ < ay.belirsiz_oran * a_:
                sn_ = 'olcum_belirsiz'
            ic_p.append(dict(face=pj, derinlik=float(derin[j]), h=float(pg.h[pj]),
                             aci=None if not np.isfinite(a_) else float(a_), sinif=sn_, sapma=float(sp_),
                             merkez=pg.cen[pj].tolist()))
        c_ = collections.Counter(o_['sinif'] for o_ in ic_p)
        bag['cizgi_icinden'] = dict(toplam=sum(c_[k] for k in KAPI_SINIFLARI), keskin=c_['keskin'], yumusak=c_['yumusak'],
                                    teget=c_['teget'], igne=c_['igne'], olcum_belirsiz=c_['olcum_belirsiz'],
                                    yok=c_['komsu_degil'])
        # bukulme (cizgi icinden gecen poligonlar): theta >= 5 ve yelpaze sapmasi >= theta/2
        kk = np.isfinite(th_j) & (th_j >= 5.0) & np.array([o_['sinif'] in KAPI_SINIFLARI for o_ in ic_p], bool)
        bag['bukulme_aday'] = int(kk.sum())
        bag['bukulme'] = int((sp_j[kk] >= ay.bukulme_oran * th_j[kk]).sum()) if kk.any() else 0
        # bukulme_yakin (plan tanimi): theta >= 5 egriye <= 0.5 h yakin poligonlar, sapma >= theta/2  (bilgi: yalniz
        # yakinlik -> duz ama egri yuzeyde de tetiklenir, ayirt ediciligi dusuk)
        near = np.where(np.isfinite(dcen) & (dcen <= ay.bukulme_mesafe * pg.h))[0]
        th = np.where(seg_c[near] >= 0, cad.seg_aci[np.maximum(seg_c[near], 0)], np.nan) if len(near) else np.zeros(0)
        k2 = np.isfinite(th) & (th >= 5.0)
        bag['bukulme_yakin_aday'] = int(k2.sum())
        if k2.any():
            sp2 = pg.yelpaze_sapma(near[k2])
            bag['bukulme_yakin'] = int((sp2 >= ay.bukulme_oran * th[k2]).sum())
    bag['cizgi_icinden_poligon'] = ic_p[:5000]
    dz = pg.duzlemsellik()
    bag['duzlemsellik'] = dict(p50=float(np.percentile(dz, 50)), p99=float(np.percentile(dz, 99)), max=float(dz.max()),
                               adayda_p99=float(np.percentile(dz[aday], 99)) if len(aday) else 0.0)
    sayac = collections.Counter(o_['sinif'] for o_ in ihlal)
    return dict(ihlal=ihlal, sayac={k: sayac[k] for k in SINIFLAR}, tum_asan=toplam_asan, n_poligon=int(pg.n),
                n_aday=int(len(aday)), bagimsiz=bag, yon_cevrildi=bool(flip < 0), pg=pg, sure=time.time() - t0,
                sure_bagimsiz=time.time() - t1,
                dar=collections.Counter(o_['sinif'] for o_ in ihlal if o_['dar']))


# ------------------------------------------------------------------------------------------ CLI yardimcilari
def _tepe_bellek_mb():
    try:
        import resource
        v = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return v / 1024.0 if sys.platform != 'darwin' else v / 1048576.0
    except Exception:
        return float('nan')


def _kayit_oku(yol):
    if not yol or not os.path.isfile(yol):
        return None
    try:
        return json.load(open(yol))
    except Exception:
        return None


def _bul_anahtar(o, ad):
    if isinstance(o, dict):
        if ad in o:
            return o[ad]
        for v in o.values():
            r = _bul_anahtar(v, ad)
            if r is not None:
                return r
    elif isinstance(o, list):
        for v in o:
            r = _bul_anahtar(v, ad)
            if r is not None:
                return r
    return None


def igne_noktalari(kayit):
    """polyMesher kaydindaki cad_ozellik.igne_noktalari (CAD biriminde; duz [x,y,z,...] ya da [[x,y,z],...])."""
    v = _bul_anahtar(kayit, 'igne_noktalari') if kayit else None
    if not v:
        return None
    a = np.asarray(v, float)
    return a.reshape(-1, 3) if a.size % 3 == 0 else None


def kayit_olcek(kayit):
    """kayit.birim.olcek = metreye carpan (CAD -> m) -> ag(m) * (1/olcek) = CAD."""
    b = kayit.get('birim') if isinstance(kayit, dict) else None
    if isinstance(b, dict) and b.get('olcek'):
        return 1.0 / float(b['olcek'])
    return None


def otomatik_olcek(X, cad):
    """Ag kutusu / CAD kutusu oraninin en yakin 10 kuvveti (mm <-> m <-> inc karisikligini yakalar)."""
    e_ag = float(np.linalg.norm(X.max(0) - X.min(0)))
    r = cad.diag / max(e_ag, 1e-300)
    return 10.0 ** round(np.log10(max(r, 1e-300))) if r > 0 else 1.0


def duvar_poligonlari(yol, yamalar):
    pts, fo, fn, patches = oku_polymesh(yol)
    yamalar = [y for y in yamalar.split(',') if y]
    eksik = [y for y in yamalar if y not in patches]
    if eksik:
        raise KeyError('yama yok: %s (var: %s)' % (','.join(eksik), ','.join(patches)))
    sel = np.concatenate([np.arange(patches[n][0], patches[n][0] + patches[n][1]) for n in yamalar])
    cnt = fo[sel + 1] - fo[sel]
    off = np.concatenate([[0], np.cumsum(cnt)]).astype(np.int64)
    # parcali kopya (bellek): her poligon icin nokta dizisi
    pos = np.repeat(fo[sel] - off[:-1], cnt) + np.arange(off[-1])
    idx = fn[pos]
    # yalniz kullanilan noktalar
    kul, inv = np.unique(idx, return_inverse=True)
    return pts[kul], off, inv.astype(np.int64), sel


def _satir_ozet(ad, r):
    s = r['sayac']
    return '%-18s toplam=%d keskin=%d yumusak=%d teget=%d igne=%d olcum_belirsiz=%d komsu_degil=%d' % (
        ad, sum(s.values()), s['keskin'], s['yumusak'], s['teget'], s['igne'], s['olcum_belirsiz'], s['komsu_degil'])


def calistir(cad, X, off, idx, gid, etiket, ay, ign, a, log=print):
    r = denetle(cad, X, off, idx, ay, igne_noktalari=ign, log=log)
    for o in r['ihlal']:
        o['face'] = int(gid[o['face']])
    for o in r['bagimsiz'].get('cizgi_icinden_poligon', []):
        o['face'] = int(gid[o['face']])
    for o in r['bagimsiz'].get('bukulme_poligon', []):
        o['face'] = int(gid[o['face']])
    return r


def yazdir(r, etiket, a, cad, log=print):
    s = r['sayac']
    log('[FEAT] %s=%d aday=%d (egri yakininda) yon_cevrildi=%s sure=%.1fs' % (etiket, r['n_poligon'], r['n_aday'],
                                                                      r['yon_cevrildi'], r['sure']))
    log('IHLAL toplam=%d keskin=%d yumusak=%d teget=%d | igne=%d olcum_belirsiz=%d komsu_degil=%d (derinlik > %.2f*h; tum_asan=%d)' % (
        sum(s[k] for k in KAPI_SINIFLARI), s['keskin'], s['yumusak'], s['teget'], s['igne'], s['olcum_belirsiz'],
        s['komsu_degil'], a.esik, r['tum_asan']))
    d = r['dar']
    log('  bunlardan dar_yuz (<2h genislikte CAD yuzune dokunan): toplam=%d keskin=%d yumusak=%d teget=%d' % (
        sum(d.values()), d['keskin'], d['yumusak'], d['teget']))
    b = r['bagimsiz']
    ci = b['cizgi_icinden']
    log('BAGIMSIZ (CAD yuz atamasi yok): cizgi_icinden=%d (keskin=%d yumusak=%d teget=%d; igne=%d belirsiz=%d) bukulme=%d/%d (yakin: %d/%d)  '
        'duzlemsellik p99=%.3f max=%.3f' % (ci['toplam'], ci['keskin'], ci['yumusak'], ci['teget'], ci.get('igne', 0), ci.get('olcum_belirsiz', 0), b['bukulme'],
                                           b['bukulme_aday'], b['bukulme_yakin'], b['bukulme_yakin_aday'],
                                           b['duzlemsellik']['p99'], b['duzlemsellik']['max']))
    pc = collections.defaultdict(list)
    for o in r['ihlal']:
        pc[(tuple(o['cad']), o['sinif'])].append(o)
    rows = sorted(pc.items(), key=lambda kv: -len(kv[1]))
    if rows:
        log('  CAD_cifti   aci  sinif            egri_boyu  ihlal  rel_max  ornek_merkez')
    for (pair, sn), L in rows[:a.liste]:
        rr = max(L, key=lambda o: o['rel'])
        ang = cad.cift_aci.get(tuple(pair))
        ln = cad.cift_boy.get(tuple(pair), 0.0)
        log('  %4d-%-4d %6s %-15s %8.1f %6d %8.3f  %s' % (pair[0], pair[1], '%.1f' % ang if ang is not None else '-', sn, ln,
                                                      len(L), rr['rel'], np.round(rr['merkez'], 1).tolist()))


def yaz_vtk(yol, r, X, off, idx, gid):
    ids = {o['face'] for o in r['ihlal']}
    pos = {int(g): i for i, g in enumerate(gid)}
    sec = sorted(pos[f] for f in ids if f in pos)
    if not sec:
        return 0
    polys = [idx[off[i]:off[i + 1]] for i in sec]
    used = np.unique(np.concatenate(polys))
    mp = {int(v): i for i, v in enumerate(used)}
    bil = {int(o['face']): o for o in r['ihlal']}
    with open(yol, 'w') as f:
        f.write('# vtk DataFile Version 3.0\nfeat ihlal\nASCII\nDATASET POLYDATA\nPOINTS %d double\n' % len(used))
        for v in used:
            f.write('%.9g %.9g %.9g\n' % tuple(X[v]))
        f.write('POLYGONS %d %d\n' % (len(polys), sum(len(p) + 1 for p in polys)))
        for p in polys:
            f.write('%d %s\n' % (len(p), ' '.join(str(mp[int(v)]) for v in p)))
        f.write('CELL_DATA %d\n' % len(polys))
        f.write('SCALARS sinif int 1\nLOOKUP_TABLE default\n')
        for i in sec:
            f.write('%d\n' % SINIFLAR.index(bil[int(gid[i])]['sinif']))
        f.write('SCALARS rel_derinlik double 1\nLOOKUP_TABLE default\n')
        for i in sec:
            f.write('%.6g\n' % bil[int(gid[i])]['rel'])
        f.write('SCALARS cad_aci double 1\nLOOKUP_TABLE default\n')
        for i in sec:
            a_ = bil[int(gid[i])]['aci']
            f.write('%.6g\n' % (-1.0 if a_ is None else a_))
    return len(polys)


def egri_nokta_dagilimi(cad, X, off, idx, tol_goreli):
    """Egriye <= tol_goreli*h olan duvar noktalarinin egriye uzaklik dagilimi (uzaklik / h)."""
    pg = Poligonlar(X, off, idx)
    uv, inv = np.unique(idx, return_inverse=True)
    hsum = np.zeros(len(uv))
    np.add.at(hsum, inv, pg.h[pg.pid])
    hc = np.zeros(len(uv))
    np.add.at(hc, inv, 1.0)
    hl = hsum / np.maximum(hc, 1)
    d, _ = cad.egri_uzakligi(X[uv], ust=tol_goreli * hl)
    m = np.isfinite(d)
    rel = d[m] / hl[m]
    if not len(rel):
        return dict(n=0)
    q = np.percentile(rel, [50, 90, 99, 100])
    return dict(n=int(m.sum()), toplam_nokta=int(len(uv)), p50=float(q[0]), p90=float(q[1]), p99=float(q[2]),
                p100=float(q[3]), mutlak_max=float(d[m].max()), tol_goreli=tol_goreli)


def cad_yukle(yol, haric, fa, log=print):
    P, T, sk = oku_vtk(yol)
    F = sk.get('face')
    if F is None:
        raise ValueError('cad.vtk icinde CELL_DATA "face" skaleri yok')
    return CadIndex(P, T, F.astype(np.int64), haric=haric, feature_angle=fa)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--mesh', help='OpenFOAM vaka dizini ya da constant/polyMesh')
    ap.add_argument('--yuzey', help='ucgen yuzey VTK (polyMesher surface.vtk; ag birimi = CAD birimi varsayilir)')
    ap.add_argument('--cad', required=True, help='cad.vtk (polyMesher --tessellate)')
    ap.add_argument('--olcek', type=float, default=None, help='ag * olcek = CAD birimi (varsayilan: kayit birimi / otomatik)')
    ap.add_argument('--patch', default='walls', help='virgullu duvar yamalari (varsayilan walls)')
    ap.add_argument('--haric-yuz', default='', help='CAD yuz kimlikleri (virgul), denetim disi (ornegin farfield kutusu)')
    ap.add_argument('--feature-angle', type=float, default=40.0)
    ap.add_argument('--tol-rel', type=float, default=0.05)
    ap.add_argument('--esik', type=float, default=0.10)
    ap.add_argument('--belirsiz-oran', type=float, default=0.25, help='olcum_belirsiz: sapma < oran*theta (theta >= featureAngle); 0 = suzgec kapali')
    ap.add_argument('--esik-bagimsiz', type=float, default=0.15, help='cizgi_icinden esigi (x h)')
    ap.add_argument('--kayit', help='polyMesher_kayit.json (birim.olcek ve cad_ozellik.igne_noktalari)')
    ap.add_argument('--json')
    ap.add_argument('--vtk')
    ap.add_argument('--liste', type=int, default=15)
    ap.add_argument('--kapi', action='store_true', help='keskin+yumusak+teget > 0 ise cikis kodu 1')
    ap.add_argument('--asama', help='PM_STAGE_DUMP dizini: her asamada ihlal tablosu')
    ap.add_argument('--egri-nokta', action='store_true', help='egriye yakin duvar noktalarinin uzaklik dagilimi')
    ap.add_argument('--tol-nokta', type=float, default=0.25, help='--egri-nokta icin yakinlik (x yerel h)')
    ap.add_argument('--hmax', type=float, default=None, help='CAD ucgen parcalama yaricapi (CAD birimi; yalniz hiz/bellek: sonuc ayni). Varsayilan: 3 x ortanca poligon h')
    a = ap.parse_args(argv)
    if not a.mesh and not a.yuzey and not a.asama:
        ap.error('--mesh, --yuzey ya da --asama gerekli')
    t0 = time.time()
    haric = [int(x) for x in a.haric_yuz.split(',') if x.strip()]
    try:
        cad = cad_yukle(a.cad, haric, a.feature_angle)
    except Exception as e:
        print('CAD okunamadi: %s' % e, file=sys.stderr)
        return 2
    kayit_yolu = a.kayit
    if not kayit_yolu and a.mesh:
        k = os.path.join(a.mesh if not a.mesh.rstrip('/').endswith('polyMesh') else os.path.dirname(os.path.dirname(a.mesh.rstrip('/'))),
                         'polyMesher_kayit.json')
        kayit_yolu = k if os.path.isfile(k) else None
    kayit = _kayit_oku(kayit_yolu)
    ign = igne_noktalari(kayit)
    ay = Ayar(tol_rel=a.tol_rel, esik=a.esik, esik_bag=a.esik_bagimsiz, r_cap=a.hmax, belirsiz_oran=a.belirsiz_oran)
    print('[CAD] ucgen=%d yuz=%d egri_parcasi=%d cift=%d komsusuz_kenar=%d kutu_kosegen=%.4g (%.1fs) arkaplan=%s' % (
        len(cad.T), len(np.unique(cad.F)), len(cad.seg_L), len(cad.cift_aci), cad.n_kenar_komsusuz, cad.diag, time.time() - t0,
        'scipy' if HAVE_SCIPY else 'numpy'))
    cikis = 0
    try:
        if a.asama:
            return _asamalar(a, cad, ay, ign, kayit)
        if a.mesh:
            Xm, off, idx, gid = duvar_poligonlari(a.mesh, a.patch)
            olcek = a.olcek or (kayit_olcek(kayit) if kayit else None) or otomatik_olcek(Xm, cad)
            X = Xm * olcek
            etiket = 'poly %s yuzu' % a.patch
        else:
            P, T, sk = oku_vtk(a.yuzey)
            TF = sk.get('face')
            if TF is not None and haric:
                T = T[~np.isin(TF, haric)]
            olcek = a.olcek or 1.0
            X = P * olcek
            idx = T.ravel().astype(np.int64)
            off = np.arange(0, 3 * len(T) + 1, 3)
            gid = np.arange(len(T))
            etiket = 'yuzey ucgeni'
    except (OSError, KeyError, ValueError) as e:
        print('ag okunamadi: %s' % e, file=sys.stderr)
        return 2
    print('[AG] %s olcek=%g (ag * olcek = CAD) igne_noktasi=%s' % (etiket, olcek, 0 if ign is None else len(ign)))
    r = calistir(cad, X, off, idx, gid, etiket, ay, ign, a)
    yazdir(r, etiket, a, cad)
    egri = egri_nokta_dagilimi(cad, X, off, idx, a.tol_nokta) if a.egri_nokta else None
    if egri:
        print('EGRI_NOKTA n=%s p50=%.3g p90=%.3g p99=%.3g p100=%.3g (uzaklik/h; <= %.2f h olan noktalar) mutlak_max=%.4g' % (
            egri.get('n'), egri.get('p50', 0), egri.get('p90', 0), egri.get('p99', 0), egri.get('p100', 0), a.tol_nokta,
            egri.get('mutlak_max', 0)))
    bel = _tepe_bellek_mb()
    print('[ZAMAN] toplam=%.1fs tepe_bellek=%.0f MB' % (time.time() - t0, bel))
    if a.json:
        s = r['sayac']
        json.dump(dict(etiket=etiket, n=r['n_poligon'], olcek=olcek, esik=a.esik, tol_rel=a.tol_rel,
                       ozet=dict(toplam=sum(s[k] for k in KAPI_SINIFLARI), dar=sum(r['dar'].values()), **s),
                       bagimsiz=r['bagimsiz'], egri_nokta=egri, tum_asan=r['tum_asan'],
                       sure=dict(toplam=time.time() - t0, tepe_bellek_mb=bel), ihlal=r['ihlal'],
                       cift_aci={'%d-%d' % k: v for k, v in cad.cift_aci.items()}),
                  open(a.json, 'w'), indent=0)
    if a.vtk:
        n = yaz_vtk(a.vtk, r, X, off, idx, gid)
        print('[VTK] %s (%d poligon)' % (a.vtk, n))
    s = r['sayac']
    if a.kapi and sum(s[k] for k in KAPI_SINIFLARI) > 0:
        return 1
    return cikis


def _asamalar(a, cad, ay, ign, kayit):
    d = a.asama
    ad = [x for x in os.listdir(d) if os.path.isdir(os.path.join(d, x))]
    sirali = [x for x in ASAMA_SIRASI if x in ad] + sorted(x for x in ad if x not in ASAMA_SIRASI)
    kapi_ihlal = 0
    print('ASAMA              toplam keskin yumusak teget  igne olcum_belirsiz')
    for st in sirali:
        yol = os.path.join(d, st)
        try:
            Xm, off, idx, gid = duvar_poligonlari(yol, a.patch)
        except (OSError, KeyError, ValueError, FileNotFoundError):
            continue
        olcek = a.olcek or (kayit_olcek(kayit) if kayit else None) or otomatik_olcek(Xm, cad)
        r = denetle(cad, Xm * olcek, off, idx, ay, igne_noktalari=ign)
        s = r['sayac']
        t = sum(s[k] for k in KAPI_SINIFLARI)
        kapi_ihlal += t
        print('%-18s %6d %6d %7d %5d %5d %14d' % (st, t, s['keskin'], s['yumusak'], s['teget'], s['igne'], s['olcum_belirsiz']))
    return 1 if (a.kapi and kapi_ihlal > 0) else 0


if __name__ == '__main__':
    sys.exit(main())
