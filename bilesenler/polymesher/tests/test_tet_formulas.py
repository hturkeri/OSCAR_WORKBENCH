"""Tet / yüz formülleri için bağımsız numpy denetimleri (backend kodu içe aktarılmaz).

Her formül, kapalı biçim ile bağımsız bir yol (doğrusal çözüm, tanım, simetri) karşılaştırılarak sınanır.
Rastgele testlerde tohum sabittir; en büyük bağıl farklar `python3 -m pytest -s tests/test_tet_formulas.py`
ile yazdırılır.
"""
import math
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, ROOT)

RNG = np.random.default_rng(20261120)


# ================================================================================================ yardımcılar
def circumcentre_closed(p0, p1, p2, p3):
    """o = p0 + [|a|^2 (b x c) + |b|^2 (c x a) + |c|^2 (a x b)] / (2 a.(b x c)),  a,b,c = p1-p0, p2-p0, p3-p0."""
    a, b, c = p1 - p0, p2 - p0, p3 - p0
    num = (np.sum(a * a, -1)[..., None] * np.cross(b, c) + np.sum(b * b, -1)[..., None] * np.cross(c, a)
           + np.sum(c * c, -1)[..., None] * np.cross(a, b))
    den = 2.0 * np.sum(a * np.cross(b, c), -1)
    return p0 + num / den[..., None]


def circumcentre_solve(p0, p1, p2, p3, relative=True):
    """Doğrusal çözüm.  relative: 2 (p_i - p0).x = |p_i - p0|^2, o = p0 + x;  aksi halde mutlak koordinatlarda
    2 (p_i - p0).o = |p_i|^2 - |p0|^2 (ötelemede yuvarlama kaybı)."""
    M = 2.0 * np.stack([p1 - p0, p2 - p0, p3 - p0], -2)
    if relative:
        rhs = np.stack([np.sum((p - p0) ** 2, -1) for p in (p1, p2, p3)], -1)
        return p0 + np.linalg.solve(M, rhs[..., None])[..., 0]
    rhs = np.stack([np.sum(p * p, -1) - np.sum(p0 * p0, -1) for p in (p1, p2, p3)], -1)
    return np.linalg.solve(M, rhs[..., None])[..., 0]


def tet_volume(p0, p1, p2, p3):
    return np.sum((p1 - p0) * np.cross(p2 - p0, p3 - p0), -1) / 6.0


def edge_lengths_sq(p0, p1, p2, p3):
    P = [p0, p1, p2, p3]
    return np.stack([np.sum((P[i] - P[j]) ** 2, -1) for i in range(4) for j in range(i + 1, 4)], -1)


def q_circum(p0, p1, p2, p3):
    """1 - V / ((8/(9 sqrt3)) R^3): düzgün tette 0."""
    R = np.linalg.norm(circumcentre_closed(p0, p1, p2, p3) - p0, axis=-1)
    return 1.0 - tet_volume(p0, p1, p2, p3) / ((8.0 / (9.0 * math.sqrt(3.0))) * R ** 3)


def q_edge(p0, p1, p2, p3):
    """1 - 6 sqrt2 V / m6^(3/2), m6 = kenar uzunluğu karelerinin ortalaması: düzgün tette 0."""
    m6 = edge_lengths_sq(p0, p1, p2, p3).mean(-1)
    return 1.0 - 6.0 * math.sqrt(2.0) * tet_volume(p0, p1, p2, p3) / m6 ** 1.5


def random_good_tets(n, qmin=0.3):
    out = []
    while sum(len(x[0]) for x in out) < n:
        P = RNG.normal(size=(4 * n, 4, 3)) * RNG.uniform(1e-3, 1e3, size=(4 * n, 1, 1)) \
            + RNG.uniform(-1e3, 1e3, size=(4 * n, 1, 3))
        p = [P[:, k] for k in range(4)]
        V = tet_volume(*p)
        sw = V < 0
        p[1][sw], p[2][sw] = p[2][sw].copy(), p[1][sw].copy()
        good = (1.0 - q_edge(*p)) > qmin           # iyi koşullu: normalize hacim > qmin
        out.append([x[good] for x in p])
    return [np.concatenate([o[k] for o in out])[:n] for k in range(4)]


REGULAR = [np.array([1.0, 1, 1]), np.array([1.0, -1, -1]), np.array([-1.0, -1, 1]), np.array([-1.0, 1, -1])]  # V > 0


# ================================================================================================ çevrel merkez
def test_circumcentre_closed_form_vs_solve():
    p = random_good_tets(1000)
    o1 = circumcentre_closed(*p)
    o2 = circumcentre_solve(*p)
    R = np.linalg.norm(o2 - p[0], axis=1)
    rel = np.linalg.norm(o1 - o2, axis=1) / R
    print(f"\n[çevrel merkez] 1000 tet: kapalı biçim - doğrusal çözüm (p0'a göre), en büyük |fark|/R = "
          f"{rel.max():.3e}")
    assert rel.max() < 1e-12
    o3 = circumcentre_solve(*p, relative=False)
    rel3 = np.linalg.norm(o1 - o3, axis=1) / R
    print(f"[çevrel merkez] mutlak koordinatlı çözümle fark max {rel3.max():.3e} (öteleme/boyut <= 1e6: yuvarlama)")
    assert rel3.max() < 1e-6
    # dört köşeye eşit uzaklık
    d = np.stack([np.linalg.norm(o1 - pk, axis=1) for pk in p], 1)
    spread = (d.max(1) - d.min(1)) / d.mean(1)
    print(f"[çevrel merkez] dört köşe uzaklığı bağıl yayılımı en büyük = {spread.max():.3e}")
    assert spread.max() < 1e-9


def test_circumcentre_regular_and_translation():
    o = circumcentre_closed(*[x[None] for x in REGULAR])[0]
    np.testing.assert_allclose(o, 0.0, atol=1e-15)
    s = np.array([1e3, -2e3, 5e2])
    o2 = circumcentre_closed(*[(x + s)[None] for x in REGULAR])[0]
    np.testing.assert_allclose(o2, s, rtol=1e-12)


# ================================================================================================ şekil ölçüleri
def test_regular_tet_shape_measures_zero():
    for scale in (1e-3, 1.0, 1e3):
        p = [x[None] * scale for x in REGULAR]
        assert q_circum(*p)[0] == pytest.approx(0.0, abs=1e-14)
        assert q_edge(*p)[0] == pytest.approx(0.0, abs=1e-14)
    # kapalı biçimler: R = a sqrt6/4, V = a^3/(6 sqrt2)
    a = math.sqrt(8.0)
    R = np.linalg.norm(circumcentre_closed(*[x[None] for x in REGULAR])[0] - REGULAR[0])
    assert R == pytest.approx(a * math.sqrt(6) / 4, rel=1e-15)
    assert tet_volume(*REGULAR) == pytest.approx(a ** 3 / (6 * math.sqrt(2)), rel=1e-15)


def test_shape_measures_range_on_random_tets():
    p = random_good_tets(500, qmin=0.05)
    for q in (q_circum(*p), q_edge(*p)):
        assert np.all(q > -1e-12) and np.all(q < 1.0)


# ================================================================================================ ağırlık merkezi alt-tetleri
def test_centroid_subtets():
    p = random_good_tets(200, qmin=0.05)
    V = tet_volume(*p)
    P = np.stack(p, 1)                        # (n, 4, 3)
    c = P.mean(1)
    faces = [(1, 2, 3), (0, 3, 2), (0, 1, 3), (0, 2, 1)]  # yüz k: köşe k'nin karşısı
    total = np.zeros(len(V))
    per_vertex = np.zeros((len(V), 4))
    count = 0
    for v in range(4):
        for w in range(4):
            if w == v:
                continue
            m = 0.5 * (P[:, v] + P[:, w])
            for f in faces:
                if v in f and w in f:
                    fc = P[:, list(f)].mean(1)
                    sub = np.abs(tet_volume(P[:, v], m, fc, c))
                    np.testing.assert_allclose(sub, V / 24.0, rtol=1e-9)
                    total += sub
                    per_vertex[:, v] += sub
                    count += 1
    assert count == 24
    np.testing.assert_allclose(total, V, rtol=1e-12)
    np.testing.assert_allclose(per_vertex, np.repeat(V[:, None] / 4.0, 4, 1), rtol=1e-12)


# ================================================================================================ üçgen çevrel merkezi
def test_triangle_circumcentre():
    u, v, w = (RNG.normal(size=(1000, 3)) * 10 for _ in range(3))
    a, b = v - u, w - u
    n = np.cross(a, b)
    o = u + (np.sum(a * a, 1)[:, None] * np.cross(b, n) + np.sum(b * b, 1)[:, None] * np.cross(n, a)) \
        / (2.0 * np.sum(n * n, 1)[:, None])
    d = np.stack([np.linalg.norm(o - x, axis=1) for x in (u, v, w)], 1)
    keep = np.linalg.norm(n, axis=1) > 1e-3 * np.sum(a * a, 1)      # yozlaşmış üçgenleri dışla
    spread = ((d.max(1) - d.min(1)) / d.mean(1))[keep]
    plane = (np.abs(np.sum((o - u) * n, 1)) / (np.linalg.norm(n, axis=1) * d[:, 0]))[keep]
    print(f"\n[üçgen çevrel merkez] yayılım max {spread.max():.3e}, düzlem dışı max {plane.max():.3e}")
    assert spread.max() < 1e-9 and plane.max() < 1e-12
    # doğrusal çözümle (düzlem içi 2x2): o = u + s a + t b
    G = np.stack([np.stack([np.sum(a * a, 1), np.sum(a * b, 1)], 1), np.stack([np.sum(a * b, 1), np.sum(b * b, 1)], 1)], 1)
    rhs = 0.5 * np.stack([np.sum(a * a, 1), np.sum(b * b, 1)], 1)
    st = np.linalg.solve(G[keep], rhs[keep][..., None])[..., 0]
    o2 = u[keep] + st[:, :1] * a[keep] + st[:, 1:] * b[keep]
    assert (np.linalg.norm(o2 - o[keep], axis=1) / d[keep, 0]).max() < 1e-9


# ================================================================================================ çokgen alan vektörü / merkez
def area_vector(P):
    """0.5 sum p_i x p_(i+1)."""
    return 0.5 * np.cross(P, np.roll(P, -1, 0)).sum(0)


def signed_centre(P):
    """c_f = sum(alpha_i t_i)/sum(alpha_i): yelpaze köşe ortalaması etrafında, alpha_i = işaretli üçgen alanı."""
    c0 = P.mean(0)
    A = area_vector(P)
    n = A / np.linalg.norm(A)
    R = P - c0
    tri = 0.5 * np.cross(R, np.roll(R, -1, 0))
    alpha = tri @ n
    g = c0 + (R + np.roll(R, -1, 0)) / 3.0
    return (alpha[:, None] * g).sum(0) / alpha.sum()


def shoelace_centroid(xy):
    x, y = xy[:, 0], xy[:, 1]
    xn, yn = np.roll(x, -1), np.roll(y, -1)
    cr = x * yn - xn * y
    A = cr.sum() / 2
    return A, np.array([((x + xn) * cr).sum() / (6 * A), ((y + yn) * cr).sum() / (6 * A)])


def test_polygon_area_vectors():
    tri = np.array([[0, 0, 0], [2, 0, 0], [0, 3, 0]], float)
    np.testing.assert_allclose(area_vector(tri), [0, 0, 3.0])
    np.testing.assert_allclose(area_vector(tri), 0.5 * np.cross(tri[1] - tri[0], tri[2] - tri[0]))
    # dörtgen (bükülmüş dahil): 0.5 (p2 - p0) x (p3 - p1)
    for _ in range(100):
        q = RNG.normal(size=(4, 3))
        np.testing.assert_allclose(area_vector(q), 0.5 * np.cross(q[2] - q[0], q[3] - q[1]), atol=1e-14)
    # içbükey U çokgeni: alan 7
    U = np.array([(0, 0), (3, 0), (3, 3), (2, 3), (2, 1), (1, 1), (1, 3), (0, 3)], float)
    P = np.c_[U, np.zeros(len(U))]
    np.testing.assert_allclose(area_vector(P), [0, 0, 7.0])
    # öteleme bağımsızlığı ve ölçekleme s^2.  Köşe ortalamasına göre (p_i - c0) yazılan biçim kesin; orijine
    # göre ham biçim 0.5 sum p_i x p_(i+1) uzak ötelemede yuvarlama kaybı verir (~ (öteleme/boyut)^2 eps):
    # poly_denetim bu yüzden merkezlenmiş biçimi kullanır.
    for s in (1e-3, 7.0, 1e4):
        Q = P * s + 5.0
        # (giriş koordinatlarının kendi yuvarlaması ~ eps * 5 / boyut kadar bağıl hata getirir)
        np.testing.assert_allclose(area_vector(Q - Q.mean(0)), [0, 0, 7.0 * s * s],
                                   rtol=20 * (5.0 / s + 1) * np.finfo(float).eps)
        raw = area_vector(Q)[2] / (7.0 * s * s) - 1
        assert abs(raw) < 50 * (5.0 / s + 1) ** 2 * np.finfo(float).eps
        if s == 1e-3:
            print(f"\n[alan vektörü] öteleme 5, boyut 3e-3: ham biçim bağıl hata {raw:.2e}, merkezlenmiş kesin")
    # poly_denetim ile çapraz denetim
    import poly_denetim as pd
    from pmgui.meshio_poly import PolyMesh, Patch
    m = PolyMesh(P, np.array([0, 8]), np.arange(8), np.array([0]), np.zeros(0, np.int64), [Patch("p", "wall", 0, 1)], 1)
    yg = pd.YuzGeometrisi(m)
    np.testing.assert_allclose(yg.A[0], [0, 0, 7.0], atol=1e-14)
    np.testing.assert_allclose(yg.cf[0][:2], shoelace_centroid(U)[1], atol=1e-14)


def test_signed_weight_centre_concave():
    U = np.array([(0, 0), (3, 0), (3, 3), (2, 3), (2, 1), (1, 1), (1, 3), (0, 3)], float)
    A, c = shoelace_centroid(U)
    assert A == 7.0
    np.testing.assert_allclose(c, [1.5, 9.5 / 7], rtol=1e-15)
    cs = signed_centre(np.c_[U, np.zeros(len(U))])
    np.testing.assert_allclose(cs[:2], c, atol=1e-14)
    # işaretsiz ağırlık (|alpha|) yanlış sonuç verir: işaretli ağırlığın gerekliliği
    P = np.c_[U, np.zeros(len(U))]
    c0 = P.mean(0)
    R = P - c0
    tri = 0.5 * np.cross(R, np.roll(R, -1, 0))
    w = np.linalg.norm(tri, axis=1)
    g = c0 + (R + np.roll(R, -1, 0)) / 3.0
    cu = (w[:, None] * g).sum(0) / w.sum()
    assert np.linalg.norm(cu[:2] - c) > 1e-3
    # rastgele yıldız-olmayan çokgenler (rastgele düzlemde): işaretli merkez = kesin merkez
    for _ in range(50):
        k = RNG.integers(5, 12)
        th = np.sort(RNG.uniform(0, 2 * np.pi, k))
        r = RNG.uniform(0.2, 1.0, k)
        xy = np.c_[r * np.cos(th), r * np.sin(th)]
        A2, c2 = shoelace_centroid(xy)
        Q, _ = np.linalg.qr(RNG.normal(size=(3, 3)))
        P3 = np.c_[xy, np.zeros(k)] @ Q.T + RNG.normal(size=3)
        np.testing.assert_allclose(signed_centre(P3), np.r_[c2, 0] @ Q.T + (P3[0] - np.r_[xy[0], 0] @ Q.T),
                                   atol=1e-12)


# ================================================================================================ kenar oranı kuralı
def short_edge(l1_sq, l2_sq, R):
    """R^2 l1^2 < l2^2  <=>  R l1 < l2 (karekök almadan); eşitlikte False."""
    return R * R * l1_sq < l2_sq


def test_edge_ratio_rule():
    assert short_edge(1.0, 4.0, 2.0) is np.False_ or short_edge(1.0, 4.0, 2.0) is False   # R l1 == l2: tetiklemez
    assert short_edge(1.0, np.nextafter(4.0, 5.0), 2.0)
    assert not short_edge(1.0, np.nextafter(4.0, 0.0), 2.0)
    l1, l2, R = RNG.uniform(0.1, 10, 10000), RNG.uniform(0.1, 10, 10000), RNG.uniform(1, 5, 10000)
    a = short_edge(l1 ** 2, l2 ** 2, R)
    b = R * l1 < l2
    near = np.abs(R * l1 - l2) / l2 < 1e-12
    assert np.array_equal(a[~near], b[~near])


# ================================================================================================ uzaklık oranını koruyan ara değer
def test_distance_ratio_interpolation():
    u, v = RNG.normal(size=(1000, 3)), RNG.normal(size=(1000, 3))
    du, dv = RNG.uniform(0.01, 5, 1000), RNG.uniform(0.01, 5, 1000)
    x = (dv[:, None] * u + du[:, None] * v) / (du + dv)[:, None]
    L = np.linalg.norm(v - u, axis=1)
    np.testing.assert_allclose(np.linalg.norm(x - u, axis=1) / np.linalg.norm(x - v, axis=1), du / dv, rtol=1e-10)
    np.testing.assert_allclose(np.linalg.norm(x - u, axis=1) + np.linalg.norm(x - v, axis=1), L, rtol=1e-12)
    # uç durumlar
    np.testing.assert_allclose((1.0 * u[0] + 0.0 * v[0]) / 1.0, u[0])        # d_u = 0 -> x' = u
    np.testing.assert_allclose((2.0 * u[0] + 2.0 * v[0]) / 4.0, 0.5 * (u[0] + v[0]))


# ================================================================================================ izdüşüm
def test_projection_residual():
    b = RNG.normal(size=(1000, 3)) * 100
    n = RNG.normal(size=(1000, 3))
    n /= np.linalg.norm(n, axis=1)[:, None]
    x = b + RNG.normal(size=(1000, 3)) * 10
    s = np.sum((x - b) * n, 1)
    # x' = b + [(x-b).n] n : x'in b'den geçen n doğrultulu doğruya izdüşümü; artık (x - x') n'e dik
    xl = b + s[:, None] * n
    res_line = np.abs(np.sum((x - xl) * n, 1)) / np.linalg.norm(x - b, axis=1)
    # düzleme izdüşüm x'' = x - [(x-b).n] n : artık (x'' - b).n = 0
    xp = x - s[:, None] * n
    res_plane = np.abs(np.sum((xp - b) * n, 1)) / np.linalg.norm(x - b, axis=1)
    print(f"\n[izdüşüm] doğru artığı max {res_line.max():.3e}, düzlem artığı max {res_plane.max():.3e}")
    assert res_line.max() < 1e-13 and res_plane.max() < 1e-13
    np.testing.assert_allclose(xl + (xp - b), x, atol=1e-10)   # iki bileşen x - b'yi tamamlar


# ================================================================================================ sınırlı düzleştirme adımı
def flatten_step(P, limit_frac=0.5):
    """Her düğümü ortalama düzleme doğru taşı; adım, düğümün en yakın komşu düğüm uzaklığının limit_frac katı ile
    sınırlı.  Döndürür (yeni noktalar, eski uzaklıklar, yeni uzaklıklar)."""
    c = P.mean(0)
    A = 0.5 * np.cross(P - c, np.roll(P - c, -1, 0)).sum(0)
    n = A / np.linalg.norm(A)
    d = (P - c) @ n
    D = np.linalg.norm(P[:, None] - P[None], axis=2)
    np.fill_diagonal(D, np.inf)
    lim = limit_frac * D.min(1)
    step = np.clip(d, -lim, lim)
    Q = P - step[:, None] * n
    return Q, d, (Q - c) @ n


def test_flattening_step_limited():
    sq = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], float)
    # küçük sapma: tamamen düzleşir
    P = sq.copy()
    P[:, 2] = [1e-3, -1e-3, 1e-3, -1e-3]
    Q, d0, d1 = flatten_step(P)
    np.testing.assert_allclose(d1, 0.0, atol=1e-15)
    # büyük sapma (0.8, en yakın düğüm ~1 -> sınır ~0.5): yalnız azalır
    P[:, 2] = [0.8, -0.8, 0.8, -0.8]
    Q, d0, d1 = flatten_step(P)
    D = np.linalg.norm(P[:, None] - P[None], axis=2)
    np.fill_diagonal(D, np.inf)
    np.testing.assert_allclose(np.abs(d1), np.abs(d0) - 0.5 * D.min(1), rtol=1e-12)
    assert np.all(np.abs(d1) > 0) and np.all(np.abs(d1) < np.abs(d0))
