"""tools/feat_ihlal.py: sentetik CAD + duvar poligonu fikstürleri (backend / gerçek ağ gerekmez).

Fikstür: kesit profili (y, z) bir kırık çizgi; her kenar bir CAD yüzü (x boyunca uzatılmış, düzgün ızgaralı, her yüzün noktaları
ayrı - OCC tessellation'ı gibi).  Duvar poligonları yüzey üzerinde yay uzunluğu s boyunca dörtgenler: s0 kırık noktasına
hizalıysa (tam sayı) ihlalsiz, yarım hücre kaydırılırsa kırığı aşan bükülmüş dörtgenler.
"""
import json
import math
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import feat_ihlal as fi  # noqa: E402

LX = 10.0          # x boyu
NX_POLY = 6        # poligon sutunu (x'te 2..8)


# ----------------------------------------------------------------------------- fikstür kurucuları
def profil_noktalari(acilar, uzunluklar):
    """Kesit kırık çizgisi: ilk parça y ekseninde -L'den 0'a (z=0); sonra her parça 'acilar[i]' derece döner."""
    yz = [(-uzunluklar[0], 0.0), (0.0, 0.0)]
    ang = 0.0
    for a, L in zip(acilar, uzunluklar[1:]):
        ang += math.radians(a)
        y, z = yz[-1]
        yz.append((y + L * math.cos(ang), z + L * math.sin(ang)))
    return yz


def cad_profil(acilar, uzunluklar, n=6, kaydir=0.0):
    """Her profil parçası bir CAD yüzü (1..k); ızgara n x n; noktalar yüz başına ayrı."""
    yz = profil_noktalari(acilar, uzunluklar)
    P, T, F = [], [], []
    off = 0
    for fid in range(1, len(yz)):
        (y0, z0), (y1, z1) = yz[fid - 1], yz[fid]
        for i in range(n + 1):
            for j in range(n + 1):
                x = LX * i / n
                t = j / n
                P.append((x, y0 + (y1 - y0) * t, z0 + (z1 - z0) * t))
        for i in range(n):
            for j in range(n):
                a = off + i * (n + 1) + j
                b = a + 1
                c = a + (n + 1)
                d = c + 1
                T += [(a, c, b), (b, c, d)]          # normal +z (x, y sağ-el): (c-a)x(b-a)
                F += [fid, fid]
        off += (n + 1) ** 2
    P = np.array(P, float)
    P[:, 2] += kaydir
    return P, np.array(T), np.array(F)


def profil_yuzu(yz, s):
    """Yay uzunluğu s'deki profil noktası (y,z)."""
    L = [math.hypot(yz[i + 1][0] - yz[i][0], yz[i + 1][1] - yz[i][1]) for i in range(len(yz) - 1)]
    cs = np.concatenate([[0], np.cumsum(L)]) - L[0]       # s=0 ilk kırık noktasında
    i = int(np.clip(np.searchsorted(cs, s, side='right') - 1, 0, len(L) - 1))
    t = (s - cs[i]) / L[i]
    return yz[i][0] + (yz[i + 1][0] - yz[i][0]) * t, yz[i][1] + (yz[i + 1][1] - yz[i][1]) * t


def duvar_dortgenleri(acilar, uzunluklar, s0, d=1.0, ns=8, duz=False):
    """Yüzey üzerinde altıgenler (x: 2..8, s: s0 + j d; uzun kenarların orta noktaları da köşe: kırık orada bükülür).
    duz=True: köşeleri z=0 düzlemine (düz poligon) iter."""
    yz = profil_noktalari(acilar, uzunluklar)
    pts, quads = [], []
    m = 2 * ns + 1
    for i in range(NX_POLY + 1):
        for j in range(m):
            y, z = profil_yuzu(yz, s0 + j * d / 2.0)
            pts.append((2.0 + i * d, y, 0.0 if duz else z))
    for i in range(NX_POLY):
        for j in range(ns):
            a = i * m + 2 * j
            b = a + m
            quads.append((a, b, b + 1, b + 2, a + 2, a + 1))
    return np.array(pts, float), quads


def poly_dizileri(pts, quads):
    off = np.concatenate([[0], np.cumsum([len(q) for q in quads])]).astype(np.int64)
    idx = np.array([v for q in quads for v in q], np.int64)
    return pts, off, idx


def olc(cad_yaps, pts, quads, **kw):
    """cad_yaps: (P,T,F); döner: denetle sonucu."""
    cad = fi.CadIndex(*cad_yaps, feature_angle=kw.pop('fa', 40.0))
    X, off, idx = poly_dizileri(pts, quads)
    return cad, fi.denetle(cad, X, off, idx, fi.Ayar(**kw), igne_noktalari=kw.get('igne'))


def sayac(r):
    return {k: v for k, v in r['sayac'].items() if v}


# ----------------------------------------------------------------------------- senaryolar
def test_ihlalsiz_kirik_hizali():
    # kırık noktasına hizalı poligonlar (s0 tam sayı): hiçbiri kırığı aşmaz
    cad_y = cad_profil([20.0], [4.0, 4.0])
    pts, quads = duvar_dortgenleri([20.0], [4.0, 4.0], s0=-4.0)
    cad, r = olc(cad_y, pts, quads)
    assert sayac(r) == {}
    assert r['bagimsiz']['cizgi_icinden']['toplam'] == 0
    assert r['n_poligon'] == NX_POLY * 8


@pytest.mark.parametrize("aci,sinif", [(20.0, 'yumusak'), (2.0, 'teget'), (60.0, 'keskin')])
def test_kirigi_asan_poligonlar(aci, sinif):
    cad_y = cad_profil([aci], [4.0, 4.0])
    pts, quads = duvar_dortgenleri([aci], [4.0, 4.0], s0=-3.5)       # s=0'da kırığı yarıdan aşan satır
    cad, r = olc(cad_y, pts, quads)
    assert sayac(r) == {sinif: NX_POLY}
    ih = r['ihlal']
    assert all(o['rel'] > 0.3 for o in ih)
    assert all(abs(o['aci'] - aci) < 0.5 for o in ih)
    # bağımsız ölçüt (CAD yüz ataması yok) aynı poligonları bulur
    ci = r['bagimsiz']['cizgi_icinden']
    assert ci['toplam'] == NX_POLY and ci[sinif] == NX_POLY
    if aci >= 5.0:      # bükülme: poligon kırık üzerinde gerçekten bükülmüş
        assert r['bagimsiz']['bukulme'] == NX_POLY


def test_teget_dikis_aci_sifir():
    # eş düzlemli iki yüz: açı None değil 0.0; sınıf teğet
    cad_y = cad_profil([0.0], [4.0, 4.0])
    pts, quads = duvar_dortgenleri([0.0], [4.0, 4.0], s0=-3.5)
    cad, r = olc(cad_y, pts, quads)
    assert sayac(r) == {'teget': NX_POLY}
    assert all(o['aci'] == pytest.approx(0.0, abs=1e-9) for o in r['ihlal'])
    # kırık yokken bükülme ölçütü teğeti yakalamaz (θ < 5) ama çizgi_icinden yakalar
    assert r['bagimsiz']['bukulme'] == 0 and r['bagimsiz']['cizgi_icinden']['teget'] == NX_POLY


def test_dar_serit_bayragi():
    # 0.2 genişliğinde şerit (yüz 2), iki yanı 20° / -20° kırık; h = 1 olan poligonlar şeridi tamamen örter
    acilar, uz = [20.0, -20.0], [4.0, 0.2, 4.0]
    cad_y = cad_profil(acilar, uz)
    pts, quads = duvar_dortgenleri(acilar, uz, s0=-3.5)
    cad, r = olc(cad_y, pts, quads)
    assert sum(r['sayac'][k] for k in fi.KAPI_SINIFLARI) == NX_POLY
    assert all(o['dar'] for o in r['ihlal'])
    assert min(o['dar_genislik'] for o in r['ihlal']) == pytest.approx(0.2, rel=0.3)


def test_planar_poligon_olcum_belirsiz():
    # 60° kırığı DÜZ (planar) bir dörtgen 'aşıyor': geometrik olarak imkansız -> ölçüm artefaktı, ihlal sayılmaz
    cad_y = cad_profil([60.0], [4.0, 4.0])
    pts, quads = duvar_dortgenleri([60.0], [4.0, 4.0], s0=-0.5 - 3.0, duz=True)
    cad, r = olc(cad_y, pts, quads)
    s = r['sayac']
    assert s['keskin'] == 0
    assert s['olcum_belirsiz'] >= 1


def test_igne_noktasi_sinifi():
    cad_y = cad_profil([20.0], [4.0, 4.0])
    pts, quads = duvar_dortgenleri([20.0], [4.0, 4.0], s0=-3.5)
    # satır merkezinin yakınındaki bir nokta: o satırın tüm poligonları <= 2h içinde değil, yalnız yakın olanlar
    ign = np.array([[5.0, 0.0, 0.0]])
    cad, r = olc(cad_y, pts, quads, igne=ign)
    s = r['sayac']
    assert s['igne'] >= 1 and s['igne'] + s['yumusak'] == NX_POLY


# ----------------------------------------------------------------------------- ölçek / inceltme / sıra bağımsızlığı
@pytest.mark.parametrize("carpan", [1e-3, 1e-2, 1.0, 100.0])
def test_olcek_degismezligi(carpan):
    acilar, uz = [20.0], [4.0, 4.0]
    P, T, F = cad_profil(acilar, uz)
    pts, quads = duvar_dortgenleri(acilar, uz, s0=-3.5)
    cad, r = olc((P * carpan, T, F), pts * carpan, quads)
    assert sayac(r) == {'yumusak': NX_POLY}
    assert r['bagimsiz']['cizgi_icinden']['toplam'] == NX_POLY


def test_cad_inceltme_degismezligi():
    """CAD üçgenlerini orta noktadan bölmek (aynı geometri) sonucu değiştirmemeli."""
    acilar, uz = [20.0, -20.0], [4.0, 0.3, 4.0]
    P, T, F = cad_profil(acilar, uz, n=3)
    pts, quads = duvar_dortgenleri(acilar, uz, s0=-3.3)
    _, r0 = olc((P, T, F), pts, quads)
    for _ in range(2):
        a, b, c = T[:, 0], T[:, 1], T[:, 2]
        nP = len(P)
        m01, m12, m20 = (P[a] + P[b]) / 2, (P[b] + P[c]) / 2, (P[c] + P[a]) / 2
        n = len(T)
        P = np.vstack([P, m01, m12, m20])
        i01, i12, i20 = nP + np.arange(n), nP + n + np.arange(n), nP + 2 * n + np.arange(n)
        T = np.vstack([np.stack([a, i01, i20], 1), np.stack([i01, b, i12], 1), np.stack([i20, i12, c], 1),
                       np.stack([i01, i12, i20], 1)])
        F = np.tile(F, 4)
        _, r1 = olc((P, T, F), pts, quads)
        assert r1['sayac'] == r0['sayac']
        assert [o['face'] for o in r1['ihlal']] == [o['face'] for o in r0['ihlal']]


@pytest.mark.parametrize("r_cap", [0.2, 1.0, 50.0])
def test_r_cap_sonucu_degistirmez(r_cap):
    acilar, uz = [20.0], [4.0, 4.0]
    cad_y = cad_profil(acilar, uz)
    pts, quads = duvar_dortgenleri(acilar, uz, s0=-3.5)
    _, r = olc(cad_y, pts, quads, r_cap=r_cap)
    assert sayac(r) == {'yumusak': NX_POLY}


def test_poligon_sirasi_ve_yonu_bagimsiz():
    acilar, uz = [20.0], [4.0, 4.0]
    cad_y = cad_profil(acilar, uz)
    pts, quads = duvar_dortgenleri(acilar, uz, s0=-3.5)
    _, r0 = olc(cad_y, pts, quads)
    rng = np.random.default_rng(0)
    q2 = [tuple(reversed(q)) if i % 2 else q for i, q in enumerate(quads)]    # yarısı ters sarım
    q2 = [q2[i] for i in rng.permutation(len(q2))]
    _, r1 = olc(cad_y, pts, q2)
    assert r1['sayac'] == r0['sayac']


# ----------------------------------------------------------------------------- kesin en yakın ucgen / ızgara
def _rastgele_ucgenler(rng, n):
    boy = 10 ** rng.uniform(-2, 2, n)                       # 4 dekat farklı boyut
    c = rng.uniform(-50, 50, (n, 3))
    A = c + rng.normal(size=(n, 3)) * boy[:, None]
    B = c + rng.normal(size=(n, 3)) * boy[:, None]
    C = c + rng.normal(size=(n, 3)) * boy[:, None]
    return A, B, C


def test_en_yakin_ucgen_kaba_kuvvetle_ayni():
    rng = np.random.default_rng(1)
    A, B, C = _rastgele_ucgenler(rng, 600)
    cen = (A + B + C) / 3
    r = np.max([np.linalg.norm(A - cen, axis=1), np.linalg.norm(B - cen, axis=1), np.linalg.norm(C - cen, axis=1)], axis=0)
    ara = fi.KesinEnYakin(cen, r, lambda p, qi, Q, ek: fi.nokta_ucgen_uzaklik2(Q[qi], A[p], B[p], C[p]))
    Q = rng.uniform(-60, 60, (150, 3))
    d, t = ara.sorgu(Q)
    for i in range(len(Q)):
        dd = np.sqrt(fi.nokta_ucgen_uzaklik2(np.repeat(Q[i:i + 1], len(A), 0), A, B, C))
        assert d[i] == pytest.approx(dd.min(), rel=1e-12, abs=1e-12)
        assert dd[t[i]] == pytest.approx(dd.min(), rel=1e-12, abs=1e-12)


def test_numpy_izgara_arkaplani_ayni(monkeypatch):
    rng = np.random.default_rng(2)
    A, B, C = _rastgele_ucgenler(rng, 300)
    cen = (A + B + C) / 3
    r = np.max([np.linalg.norm(A - cen, axis=1), np.linalg.norm(B - cen, axis=1), np.linalg.norm(C - cen, axis=1)], axis=0)
    mes = lambda p, qi, Q, ek: fi.nokta_ucgen_uzaklik2(Q[qi], A[p], B[p], C[p])  # noqa: E731
    Q = rng.uniform(-60, 60, (60, 3))
    d0, _ = fi.KesinEnYakin(cen, r, mes).sorgu(Q)
    monkeypatch.setattr(fi, 'HAVE_SCIPY', False)
    d1, _ = fi.KesinEnYakin(cen, r, mes).sorgu(Q)
    assert np.allclose(d0, d1, rtol=1e-12, atol=1e-12)
    # tüm hat numpy ızgarasıyla da aynı sayıyı verir
    cad_y = cad_profil([20.0], [4.0, 4.0])
    pts, quads = duvar_dortgenleri([20.0], [4.0, 4.0], s0=-3.5)
    _, rr = olc(cad_y, pts, quads)
    assert sayac(rr) == {'yumusak': NX_POLY}


def test_nokta_ucgen_bolgeleri():
    a, b, c = np.array([[0.0, 0, 0]]), np.array([[1.0, 0, 0]]), np.array([[0.0, 1, 0]])
    f = lambda p: float(np.sqrt(fi.nokta_ucgen_uzaklik2(np.array([p], float), a, b, c)[0]))  # noqa: E731
    assert f((0.2, 0.2, 1.0)) == pytest.approx(1.0)                 # yüz içi
    assert f((-1.0, -1.0, 0.0)) == pytest.approx(math.sqrt(2))      # köşe a
    assert f((2.0, 0.0, 0.0)) == pytest.approx(1.0)                 # köşe b
    assert f((0.5, -1.0, 0.0)) == pytest.approx(1.0)                # kenar ab
    assert f((1.0, 1.0, 0.0)) == pytest.approx(math.sqrt(2) / 2)    # kenar bc


# ----------------------------------------------------------------------------- G/Ç ve CLI
def _vtk_yaz(yol, P, T, F):
    with open(yol, 'w') as f:
        f.write('# vtk DataFile Version 3.0\ncad\nASCII\nDATASET POLYDATA\nPOINTS %d double\n' % len(P))
        for p in P:
            f.write('%.12g %.12g %.12g\n' % tuple(p))
        f.write('POLYGONS %d %d\n' % (len(T), 4 * len(T)))
        for t in T:
            f.write('3 %d %d %d\n' % tuple(t))
        f.write('CELL_DATA %d\nSCALARS face int 1\nLOOKUP_TABLE default\n' % len(T))
        f.write('\n'.join(str(int(x)) for x in F) + '\n')
        f.write('SCALARS patch int 1\nLOOKUP_TABLE default\n')
        f.write('\n'.join('0' for _ in F) + '\n')
        f.write('POINT_DATA %d\n' % len(P))


def _polymesh_yaz(dizin, pts, quads, ikili=False, yama='walls'):
    pm = os.path.join(dizin, 'constant', 'polyMesh')
    os.makedirs(pm)
    hdr = lambda cls, obj, fmt: ('FoamFile\n{\n    version 2.0;\n    format %s;\n    arch "LSB;label=32;scalar=64";\n'  # noqa: E731
                                 '    class %s;\n    object %s;\n}\n' % (fmt, cls, obj))
    nf = len(quads)
    fmt = 'binary' if ikili else 'ascii'
    with open(os.path.join(pm, 'points'), 'wb') as f:
        f.write(hdr('vectorField', 'points', fmt).encode())
        if ikili:
            f.write(('%d\n(' % len(pts)).encode() + np.asarray(pts, '<f8').tobytes() + b')\n')
        else:
            f.write(('%d\n(\n' % len(pts)).encode() + ''.join('(%.12g %.12g %.12g)\n' % tuple(p) for p in pts).encode() + b')\n')
    with open(os.path.join(pm, 'faces'), 'wb') as f:
        if ikili:
            off = np.concatenate([[0], np.cumsum([len(q) for q in quads])]).astype('<i4')
            lab = np.array([v for q in quads for v in q], '<i4')
            f.write(hdr('faceCompactList', 'faces', fmt).encode())
            f.write(('%d\n(' % len(off)).encode() + off.tobytes() + b')\n' + ('%d\n(' % len(lab)).encode() + lab.tobytes() + b')\n')
        else:
            f.write(hdr('faceList', 'faces', fmt).encode())
            f.write(('%d\n(\n' % nf).encode() + ''.join('%d(%s)\n' % (len(q), ' '.join(map(str, q))) for q in quads).encode() + b')\n')
    for ad in ('owner', 'neighbour'):
        open(os.path.join(pm, ad), 'w').write(hdr('labelList', ad, 'ascii') + '0\n(\n)\n')
    open(os.path.join(pm, 'boundary'), 'w').write(
        hdr('polyBoundaryMesh', 'boundary', 'ascii') + '1\n(\n    %s\n    {\n        type wall;\n        nFaces %d;\n'
        '        startFace 0;\n    }\n)\n' % (yama, nf))
    return dizin


def _vaka(tmp_path, acilar, uz, s0, ikili=False, olcek_m=1e-3):
    """CAD mm (cad.vtk), ağ metre (olcek_m)."""
    P, T, F = cad_profil(acilar, uz)
    cad = str(tmp_path / 'cad.vtk')
    _vtk_yaz(cad, P, T, F)
    pts, quads = duvar_dortgenleri(acilar, uz, s0=s0)
    vaka = _polymesh_yaz(str(tmp_path / 'vaka'), pts * olcek_m, quads, ikili=ikili)
    return cad, vaka


@pytest.mark.parametrize("ikili", [False, True])
def test_cli_ihlal_ve_kapi(tmp_path, ikili, capsys):
    cad, vaka = _vaka(tmp_path, [20.0], [4.0, 4.0], -3.5, ikili=ikili)
    js, vt = str(tmp_path / 'o.json'), str(tmp_path / 'o.vtk')
    rc = fi.main(['--mesh', vaka, '--cad', cad, '--json', js, '--vtk', vt, '--kapi'])      # olcek otomatik = 1000
    out = capsys.readouterr().out
    assert rc == 1
    assert 'olcek=1000' in out and 'yumusak=%d' % NX_POLY in out
    d = json.load(open(js))
    assert d['ozet']['yumusak'] == NX_POLY and d['ozet']['toplam'] == NX_POLY
    assert len(d['ihlal']) == NX_POLY and d['bagimsiz']['cizgi_icinden']['toplam'] == NX_POLY
    txt = open(vt).read()
    assert 'POLYGONS %d' % NX_POLY in txt and 'SCALARS sinif' in txt


def test_cli_temiz_vaka_ve_haric_yuz(tmp_path, capsys):
    cad, vaka = _vaka(tmp_path, [20.0], [4.0, 4.0], -4.0)
    assert fi.main(['--mesh', vaka, '--cad', cad, '--kapi', '--olcek', '1000']) == 0
    # ihlalli vakada yüz 2 denetim dışı bırakılırsa kırık (curve) kalmaz
    (tmp_path / 'b').mkdir()
    cad2, vaka2 = _vaka(tmp_path / 'b', [20.0], [4.0, 4.0], -3.5)
    assert fi.main(['--mesh', vaka2, '--cad', cad2, '--kapi', '--haric-yuz', '2']) == 0


def test_cli_kayit_igne_ve_birim(tmp_path, capsys):
    cad, vaka = _vaka(tmp_path, [20.0], [4.0, 4.0], -3.5)
    kayit = tmp_path / 'polyMesher_kayit.json'
    kayit.write_text(json.dumps({'birim': {'olcek': 0.001}, 'cad_ozellik': {'igne_noktalari': [5.0, 0.0, 0.0, 5.0, 0.0, 0.0]}}))
    rc = fi.main(['--mesh', vaka, '--cad', cad, '--kayit', str(kayit), '--kapi', '--json', str(tmp_path / 'k.json')])
    d = json.load(open(tmp_path / 'k.json'))
    # tüm satır h=1'in <=2 katı içinde değil; ama en az bir poligon igne, kalanlar yumuşak: kapı yalnız yumuşakları sayar
    assert d['olcek'] == pytest.approx(1000.0)
    assert d['ozet']['igne'] >= 1 and d['ozet']['igne'] + d['ozet']['yumusak'] == NX_POLY
    assert rc == (1 if d['ozet']['yumusak'] else 0)


def test_cli_yuzey_modu_ve_okunamayan_girdi(tmp_path, capsys):
    # üçgen yüzey ağı: kırığı aşan üçgen
    cad = str(tmp_path / 'cad.vtk')
    P, T, F = cad_profil([20.0], [4.0, 4.0])
    _vtk_yaz(cad, P, T, F)
    pts = np.array([[3.0, -0.5, 0.0], [5.0, -0.5, 0.0], [4.0, 0.5 * math.cos(math.radians(20)), 0.5 * math.sin(math.radians(20))]])
    yz = str(tmp_path / 'yuzey.vtk')
    _vtk_yaz(yz, pts, [(0, 1, 2)], [7])
    assert fi.main(['--yuzey', yz, '--cad', cad, '--kapi']) == 1
    assert fi.main(['--mesh', str(tmp_path / 'yok'), '--cad', cad]) == 2
    assert fi.main(['--mesh', str(tmp_path), '--cad', str(tmp_path / 'yok.vtk')]) == 2


def test_cli_asama_tablosu(tmp_path, capsys):
    cad, vaka = _vaka(tmp_path, [20.0], [4.0, 4.0], -3.5)
    dump = tmp_path / 'dump'
    os.makedirs(dump)
    import shutil
    shutil.copytree(vaka, dump / 'BLJOIN')
    shutil.copytree(vaka, dump / 'PLANAR')
    rc = fi.main(['--asama', str(dump), '--cad', cad, '--olcek', '1000', '--kapi'])
    out = capsys.readouterr().out
    assert rc == 1
    sat = [s for s in out.splitlines() if s.startswith(('BLJOIN', 'PLANAR'))]
    assert len(sat) == 2 and sat[0].startswith('BLJOIN') and ' %d ' % NX_POLY in sat[0]


def test_cli_egri_nokta(tmp_path, capsys):
    cad, vaka = _vaka(tmp_path, [20.0], [4.0, 4.0], -4.0)
    assert fi.main(['--mesh', vaka, '--cad', cad, '--olcek', '1000', '--egri-nokta']) == 0
    out = capsys.readouterr().out
    assert 'EGRI_NOKTA n=' in out and 'p100=' in out


def test_vtk_okuyucu_karisik_poligon(tmp_path):
    yol = tmp_path / 'k.vtk'
    yol.write_text('# vtk DataFile Version 3.0\nx\nASCII\nDATASET POLYDATA\nPOINTS 4 double\n0 0 0\n1 0 0\n1 1 0\n0 1 0\n'
                   'POLYGONS 2 9\n4 0 1 2 3\n3 0 1 2\nCELL_DATA 2\nSCALARS face int 1\nLOOKUP_TABLE default\n5\n6\n')
    P, T, sk = fi.oku_vtk(str(yol))
    assert len(T) == 3                       # dörtgen -> 2 üçgen, + 1 üçgen
    assert list(sk['face']) == [5, 5, 6]
