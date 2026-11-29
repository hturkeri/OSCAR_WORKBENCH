"""tools/poly_denetim.py için sentetik fikstürler ve birim testleri (fikstürler kodda kurulur; backend kullanılmaz)."""
import json
import math
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from pmgui.meshio_poly import PolyMesh, Patch, build_polymesh, write_openfoam_polymesh  # noqa: E402
import poly_denetim as pd  # noqa: E402

# birim küp: düğümler ve dışa bakan yüzler
CUBE_P = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
                   [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]], float)
BOTTOM, TOP, FRONT, BACK, LEFT, RIGHT = (0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (3, 7, 6, 2), (0, 4, 7, 3), (1, 2, 6, 5)
CUBE_F = [BOTTOM, TOP, FRONT, BACK, LEFT, RIGHT]


def run(mesh, **kw):
    kw.setdefault("en_kotu", 50)
    return pd.denetle(mesh, **kw)


def olcu(rap, ad, grup="tum"):
    return rap["olculer"][ad]["gruplar"][grup]


def fails(rap):
    return sorted(rap["sonuc"]["basarisiz"])


def cube(points=None):
    return build_polymesh(CUBE_P if points is None else points, [CUBE_F])


def warped_cube(h):
    P = CUBE_P.copy()
    P[6, 2] += h          # (1,1,1) -> (1,1,1+h): x=1 ve y=1 yüzleri düzlemde kalır, yalnız üst yüz bükülür
    return build_polymesh(P, [CUBE_F])


def hex_block(nx, ny, nz, patch=None, transform=None):
    """nx*ny*nz birim hex blok; patch(cell, verts, points) -> yama adı."""
    idx = lambda i, j, k: (k * (ny + 1) + j) * (nx + 1) + i  # noqa: E731
    P = np.array([[i, j, k] for k in range(nz + 1) for j in range(ny + 1) for i in range(nx + 1)], float)
    cells = []
    for k in range(nz):
        for j in range(ny):
            for i in range(nx):
                loc = [idx(i, j, k), idx(i + 1, j, k), idx(i + 1, j + 1, k), idx(i, j + 1, k),
                       idx(i, j, k + 1), idx(i + 1, j, k + 1), idx(i + 1, j + 1, k + 1), idx(i, j + 1, k + 1)]
                cells.append([[loc[a] for a in f] for f in CUBE_F])
    if transform is not None:
        P = transform(P)
    bp = (lambda c, v: patch(c, v, P)) if patch else None
    return P, cells, bp


# ================================================================================================ 1 hex
def test_unit_cube():
    r = run(cube())
    assert r["sonuc"]["gecti"] and fails(r) == []
    assert r["hacim"]["toplam_diverjans"] == pytest.approx(1.0, abs=1e-15)
    assert r["hacim"]["toplam_yelpaze"] == pytest.approx(1.0, abs=1e-15)
    assert olcu(r, "duzlem_a")["min"] == 1.0
    for ad in ("duzlem_b", "duzlem_c_derece", "duzlem_d_derece", "duzlem_d_max_derece"):
        assert olcu(r, ad)["max"] == 0.0, ad
    assert olcu(r, "kenar_orani")["min"] == 1.0
    assert olcu(r, "yuz_alan_orani_hucre")["min"] == pytest.approx(1 / 6, rel=1e-15)
    assert olcu(r, "yuz_alan_orani_enbuyuk")["min"] == 1.0
    assert olcu(r, "kapalilik")["max"] == 0.0
    assert olcu(r, "ortogonal_kalite")["min"] == pytest.approx(1.0, abs=1e-12)
    assert olcu(r, "ic_aci_max_derece")["max"] == pytest.approx(90.0, abs=1e-12)
    assert r["yuz_sayimlari"]["tum"]["icbukey"] == 0
    assert r["bilgi"]["coklu_yuz"]["hucre_cifti"] == 0


# ================================================================================================ bükülmüş dörtgen
@pytest.mark.parametrize("h", [0.01, 0.2])
def test_warped_quad_closed_form(h):
    m = warped_cube(h)
    r = run(m)
    assert r["sonuc"]["gecti"], fails(r)       # bükülme yumuşak ölçü: sert karar değişmez
    yg = pd.YuzGeometrisi(m)
    top = [f for f in range(m.n_faces) if sorted(m.face_nodes[m.face_offsets[f]:m.face_offsets[f + 1]]) ==
           [4, 5, 6, 7]][0]
    # alan vektörü (-h/2, -h/2, 1)
    np.testing.assert_allclose(yg.A[top], [-h / 2, -h / 2, 1.0], rtol=0, atol=1e-15)
    assert yg.alan[top] == pytest.approx(math.sqrt(1 + h * h / 2), rel=1e-14)
    # (d) iki köşegen: acos(1/(1+h^2)) ve acos(1/sqrt(1+2h^2))
    d02 = math.degrees(math.acos(1 / (1 + h * h)))
    d13 = math.degrees(math.acos(1 / math.sqrt(1 + 2 * h * h)))
    assert yg.duzlem_d[top] == pytest.approx(min(d02, d13), rel=1e-9)
    assert yg.duzlem_d_max[top] == pytest.approx(max(d02, d13), rel=1e-9)
    # diğer yüzler düz
    others = [f for f in range(m.n_faces) if f != top]
    assert np.all(yg.duzlem_b[others] < 1e-15)
    assert yg.duzlem_a[top] < 1.0 and yg.duzlem_b[top] > 0 and yg.duzlem_c[top] > 0
    # hacim: iki yöntem aynı; çift doğrusal yüzün altındaki hacim 1 + h/4'e O(h^2) yakın
    assert r["hacim"]["toplam_diverjans"] == pytest.approx(r["hacim"]["toplam_yelpaze"], rel=1e-14)
    assert r["hacim"]["toplam_diverjans"] == pytest.approx(1 + h / 4, abs=h * h)
    # zorunlu eşik: düz kabul (b = 0) -> bükülmüş yüz başarısız kılar
    r2 = run(m, zorunlu={"duzlem_b": [0.0]})
    assert fails(r2) == ["duzlem_b=0.0"]


# ================================================================================================ prizma sütunu
H1 = 2.0 ** -6
ZS = [0.0, H1, H1 + H1 * 1.25, H1 + H1 * 1.25 + H1 * 1.25 ** 2]   # ikinin kuvvetleri: kesin


def prism_column():
    base = [(0, 0), (1, 0), (0, 1)]
    P = np.array([[x, y, z] for z in ZS for (x, y) in base], float)
    cells = []
    for l in range(3):
        b, t = 3 * l, 3 * (l + 1)
        cells.append([(b + 0, b + 2, b + 1), (t + 0, t + 1, t + 2),
                      (b + 0, b + 1, t + 1, t + 0), (b + 1, b + 2, t + 2, t + 1), (b + 2, b + 0, t + 0, t + 2)])

    def patch(c, v):
        z = P[list(v), 2]
        if np.all(z == 0):
            return "duvar"
        if np.all(z == ZS[-1]):
            return "ust"
        return "yan"
    return build_polymesh(P, cells, patch, {"duvar": "wall", "ust": "patch", "yan": "patch"})


def test_prism_column():
    m = prism_column()
    r = run(m)
    assert r["sonuc"]["gecti"], fails(r)
    hl = np.diff(ZS)
    V = pd.HucreOlculeri(m, pd.YuzGeometrisi(m)).hacim
    np.testing.assert_allclose(np.sort(V), np.sort(0.5 * hl), rtol=1e-14)
    # BL tanıma: 3 katman, 9 yan yüz (hepsi 'yan' yamasında), 2 iç kapak
    assert r["bl"]["bl_hucre"] == 3 and r["bl"]["bl_yan_yuz"] == 9 and r["bl"]["bl_kapak_yuz_ic"] == 2
    assert r["bl"]["derinlik_histogrami"]["3"] == 1
    assert olcu(r, "duzlem_b", "bl_yan")["max"] < 1e-15
    # kenar oranı: ilk katmanın eksen yüzü tam H1, köşegen yüzü H1/sqrt2
    assert olcu(r, "kenar_orani")["min"] == pytest.approx(H1 / math.sqrt(2), rel=1e-15)
    # yüz alanı oranı (ilk katman): H1 / (1 + H1 (2 + sqrt2))
    assert olcu(r, "yuz_alan_orani_hucre")["min"] == pytest.approx(H1 / (1 + H1 * (2 + math.sqrt(2))), rel=1e-13)
    assert olcu(r, "yuz_alan_orani_enbuyuk")["min"] == pytest.approx(H1 / 0.5, rel=1e-13)


def test_threshold_equality_small_is_bad():
    """kenar_orani küçük kötü: değer < eşik tetikler; eşit değer tetiklemez."""
    m = prism_column()
    r = run(m, esikler={"kenar_orani": [H1, float(np.nextafter(H1, 1.0))]})
    eu = olcu(r, "kenar_orani")["esik_ustu"]
    # < H1: 1. katman köşegen yüzü (H1/sqrt2) ve 2. katman köşegen yüzü (1.25 H1/sqrt2); 1. katmanın iki eksen
    # yüzü TAM H1 -> sayılmaz
    assert eu[repr(H1)] == 2
    assert eu[repr(float(np.nextafter(H1, 1.0)))] == 4  # bir ulp yukarısı: iki eksen yüzü de sayılır
    assert pd.esik_sayisi(np.array([H1, H1]), pd.K, H1) == 0
    assert pd.esik_sayisi(np.array([H1, H1]), pd.K, np.nextafter(H1, 1.0)) == 2
    # zorunlu: tam eşitlik geçer
    assert run(m, zorunlu={"kenar_orani": [H1 / math.sqrt(2)]})["sonuc"]["gecti"]
    assert not run(m, zorunlu={"kenar_orani": [float(np.nextafter(H1 / math.sqrt(2), 1.0))]})["sonuc"]["gecti"]


def test_threshold_equality_big_is_bad():
    """duzlem_b büyük kötü: değer > eşik tetikler; düz yüzde 0 değeri eşik 0'ı tetiklemez."""
    r = run(cube(), esikler={"duzlem_b": [0.0, -1e-300]}, zorunlu={"duzlem_b": [0.0]})
    eu = olcu(r, "duzlem_b")["esik_ustu"]
    assert eu["0.0"] == 0 and eu["-1e-300"] == 6
    assert r["sonuc"]["gecti"]
    r = run(cube(), esikler={"kenar_orani": [1.0]})
    assert olcu(r, "kenar_orani")["esik_ustu"]["1.0"] == 0


# ================================================================================================ içbükey çokgen
U = [(0, 0), (3, 0), (3, 3), (2, 3), (2, 1), (1, 1), (1, 3), (0, 3)]  # alan 7, merkez (1.5, 9.5/7): çokgenin DIŞINDA


def extrude(poly, z0=0.0, z1=1.0):
    n = len(poly)
    P = np.array([[x, y, z0] for x, y in poly] + [[x, y, z1] for x, y in poly], float)
    faces = [tuple(range(n))[::-1], tuple(range(n, 2 * n))]
    faces += [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    return P, faces


def test_concave_polygon_face():
    P, faces = extrude(U)
    m = build_polymesh(P, [faces])
    r = run(m)
    assert r["sonuc"]["gecti"], fails(r)
    assert r["hacim"]["toplam_diverjans"] == pytest.approx(7.0, rel=1e-14)
    assert r["hacim"]["toplam_yelpaze"] == pytest.approx(7.0, rel=1e-14)
    yg = pd.YuzGeometrisi(m)
    caps = [f for f in range(m.n_faces) if yg.sz[f] == 8]
    assert len(caps) == 2
    for f in caps:
        assert yg.alan[f] == pytest.approx(7.0, rel=1e-15)
        np.testing.assert_allclose(yg.cf[f][:2], [1.5, 9.5 / 7], rtol=0, atol=1e-14)  # işaretli ağırlık: kesin
        assert yg.icbukey[f] and yg.ters_yelpaze[f]
        assert yg.ic_aci_max[f] == pytest.approx(270.0, abs=1e-12)
        assert yg.icbukey_aci[f] == pytest.approx(90.0, abs=1e-6)
        assert yg.duzlem_b[f] == 0.0 and yg.duzlem_c[f] == 0.0      # düz: (b), (c) sıfır
        assert 0 < yg.duzlem_a[f] < 1.0                            # (a) düz içbükey yüzde < 1 (belgelenmiş)
    assert r["yuz_sayimlari"]["tum"]["icbukey"] == 2
    assert r["yuz_sayimlari"]["tum"]["ters_yelpaze_ucgenli"] == 2
    # (a) bağımsız hesap: |A| / sum |0.5 (p_i - c) x (p_i+1 - c)|
    c = np.array([1.5, 9.5 / 7])
    Q = np.array(U, float) - c
    s = 0.5 * np.abs(Q[:, 0] * np.roll(Q, -1, 0)[:, 1] - Q[:, 1] * np.roll(Q, -1, 0)[:, 0]).sum()
    assert yg.duzlem_a[caps[0]] == pytest.approx(7.0 / s, rel=1e-13)


def test_concave_quad_diagonals():
    dart = [(0, 0), (2, 1), (0, 2), (0.7, 1)]
    P, faces = extrude(dart)
    m = build_polymesh(P, [faces])
    yg = pd.YuzGeometrisi(m)
    caps = [f for f in range(m.n_faces) if set(m.face_nodes[m.face_offsets[f]:m.face_offsets[f + 1]]) <= {0, 1, 2, 3}]
    f = caps[0]
    assert yg.duzlem_d[f] == pytest.approx(0.0, abs=1e-12)        # iç köşegen: düz
    assert yg.duzlem_d_max[f] == pytest.approx(180.0, abs=1e-9)   # dış köşegen: ters üçgen
    assert yg.icbukey[f]
    assert run(m)["sonuc"]["gecti"]


# ================================================================================================ eyer altıgen
def saddle_prism(h):
    th = np.arange(6) * math.pi / 3
    P = np.array([[math.cos(t), math.sin(t), 0.0] for t in th] +
                 [[math.cos(t), math.sin(t), 1.0 + h * (-1) ** k] for k, t in enumerate(th)])
    faces = [tuple(range(6))[::-1], tuple(range(6, 12))] + [(i, (i + 1) % 6, 6 + (i + 1) % 6, 6 + i) for i in range(6)]
    return build_polymesh(P, [faces])


@pytest.mark.parametrize("h", [0.05, 0.3])
def test_saddle_hexagon_closed_form(h):
    m = saddle_prism(h)
    r = run(m)
    assert r["sonuc"]["gecti"], fails(r)
    yg = pd.YuzGeometrisi(m)
    top = [f for f in range(m.n_faces) if min(m.face_nodes[m.face_offsets[f]:m.face_offsets[f + 1]]) == 6][0]
    area = 3 * math.sqrt(3) / 2
    assert yg.alan[top] == pytest.approx(area, rel=1e-14)
    np.testing.assert_allclose(yg.cf[top], [0, 0, 1], atol=1e-15)
    assert yg.duzlem_a[top] == pytest.approx(1 / math.sqrt(4 * h * h + 1), rel=1e-13)
    assert yg.duzlem_b[top] == pytest.approx(h / math.sqrt(area), rel=1e-13)
    assert yg.duzlem_c[top] == pytest.approx(math.degrees(math.atan(2 * h)), rel=1e-12)
    assert np.isnan(yg.duzlem_d[top])
    assert r["hacim"]["toplam_diverjans"] == pytest.approx(area, rel=1e-14)


# ================================================================================================ formül uyumu / sıralama
def test_planarity_formulas_agree_and_rank():
    def vals(m, f):
        yg = pd.YuzGeometrisi(m)
        return (1 - yg.duzlem_a[f], yg.duzlem_b[f], yg.duzlem_c[f], yg.duzlem_d[f])
    # düz girdi: hepsi sıfır (dörtgen ve çokgen)
    for m in (cube(), prism_column(), build_polymesh(*[extrude([(0, 0), (2, 0), (3, 1), (2, 2), (0, 2)])[0]],
                                                      [extrude([(0, 0), (2, 0), (3, 1), (2, 2), (0, 2)])[1]])):
        yg = pd.YuzGeometrisi(m)
        assert np.all(np.abs(1 - yg.duzlem_a) < 1e-14) and np.all(yg.duzlem_b < 1e-14)
        assert np.all(yg.duzlem_c < 1e-10) and np.all(np.nan_to_num(yg.duzlem_d) < 1e-10)

    def top_of(m, nodes):
        return [f for f in range(m.n_faces)
                if set(m.face_nodes[m.face_offsets[f]:m.face_offsets[f + 1]]) == set(nodes)][0]
    hafif, guclu = warped_cube(0.01), warped_cube(0.2)
    a, b = vals(hafif, top_of(hafif, TOP)), vals(guclu, top_of(guclu, TOP))
    assert all(0 < x < y for x, y in zip(a, b)), (a, b)
    hs, gs = saddle_prism(0.01), saddle_prism(0.2)
    a, b = vals(hs, top_of(hs, range(6, 12)))[:3], vals(gs, top_of(gs, range(6, 12)))[:3]
    assert all(0 < x < y for x, y in zip(a, b)), (a, b)


# ================================================================================================ bölünmüş eş-düzlemli yüz
def split_pair():
    P = np.vstack([CUBE_P, [[2, 0, 0], [2, 1, 0], [2, 1, 1], [2, 0, 1]]])
    A = [BOTTOM, TOP, FRONT, BACK, LEFT, (1, 2, 6), (1, 6, 5)]
    Bc = [(6, 2, 1), (5, 6, 1), (8, 9, 10, 11), (1, 2, 9, 8), (5, 11, 10, 6), (1, 8, 11, 5), (2, 6, 10, 9)]
    return build_polymesh(P, [A, Bc])


def test_split_coplanar_face():
    m = split_pair()
    r = run(m)
    assert r["sonuc"]["gecti"], fails(r)
    assert r["bilgi"]["coklu_yuz"]["hucre_cifti"] == 1 and r["bilgi"]["coklu_yuz"]["yuz"] == 2
    e = r["esduzlem"]["ayni_hucre_cifti"]
    assert e["grup"] == 1 and e["esduzlemli_grup"] == 1 and e["esduzlemli_olmayan_grup"] == 0
    assert r["hacim"]["toplam_diverjans"] == pytest.approx(2.0, rel=1e-15)
    assert olcu(r, "ortogonal_olmama_derece", "ic")["max"] == pytest.approx(0.0, abs=1e-6)


def test_split_boundary_face_same_cell():
    """Aynı hücrenin aynı yamadaki iki eş-düzlemli parçası (sınırda bölünmüş yüz) tanınır."""
    m = build_polymesh(CUBE_P, [[BOTTOM, (4, 5, 6), (4, 6, 7), FRONT, BACK, LEFT, RIGHT]])
    r = run(m)
    assert r["sonuc"]["gecti"]
    e = r["esduzlem"]["sinir_ayni_hucre_yama"]
    # tek yama: aynı hücrenin bütün sınır yüzleri komşu, ama yalnız üstteki iki üçgen ikili eş-düzlemli
    assert e["grup"] == 1 and e["yuz"] == 2 and e["esduzlemli_grup"] == 1
    assert r["esduzlem"]["sinir_komsu_ayni_hucre_yama_kenar"] == 13   # 12 küp kenarı + üstteki köşegen
    assert run(cube())["esduzlem"]["sinir_ayni_hucre_yama"]["grup"] == 0


# ================================================================================================ periyodik
def periodic_block(split=None):
    """2 hücre (y yönünde); x=0 -> per1, x=1 -> per2 (translational).  split: None, 'one' (per2'nin bir yüzü
    iki üçgene), 'diff' (per1 ve per2'de aynı yüz farklı köşegenle bölünmüş)."""
    def patch(c, v, P):
        x = P[list(v), 0]
        if np.all(x == 0):
            return "per1"
        if np.all(x == 1):
            return "per2"
        return "duvar"
    P, cells, bp = hex_block(1, 2, 1, patch)
    if split in ("one", "diff"):
        c = cells[0]
        r = [f for f in c if np.all(P[f, 0] == 1)][0]   # per2 yüzü (a, b, c, d)
        c.remove(r)
        c += [(r[0], r[1], r[2]), (r[0], r[2], r[3])]
    if split == "diff":
        c = cells[0]
        l_ = [f for f in c if len(f) == 4 and np.all(P[list(f), 0] == 0)][0]
        c.remove(l_)
        c += [(l_[0], l_[1], l_[3]), (l_[1], l_[2], l_[3])]   # diğer köşegen
    m = build_polymesh(P, cells, bp, {"per1": "cyclic", "per2": "cyclic"})
    for p in m.patches:
        if p.name in ("per1", "per2"):
            p.extra = {"neighbourPatch": "per2" if p.name == "per1" else "per1", "transform": "translational",
                       "separationVector": "(1 0 0)" if p.name == "per1" else "(-1 0 0)"}
    return m


def test_periodic_correct():
    r = run(periodic_block())
    assert r["sonuc"]["gecti"], fails(r)
    c = list(r["sert"]["periyodik"]["ciftler"].values())[0]
    assert c["gecti"] and c["yuz_a"] == 2 and c["geometrik_uyumsuz"] == 0 and c["sira_hatasi"] == 0
    assert c["en_buyuk_uzaklik_kenar_orani"] == 0.0
    assert c["donusum"]["tur"] == "translational"
    np.testing.assert_allclose(c["donusum"]["kayma"], [-1, 0, 0])   # per2 -> per1
    # periyodik yüzlerde ortogonal olmama 0
    assert olcu(r, "ortogonal_olmama_derece", "sinir:per1")["max"] == pytest.approx(0.0, abs=1e-6)


def test_periodic_order_error_detected():
    m = periodic_block()
    k = m.patches[[p.name for p in m.patches].index("per2")]
    f = k.start
    a, b = m.face_offsets[f], m.face_offsets[f + 1]
    m.face_nodes[a:b] = np.roll(m.face_nodes[a:b], 1)            # aynı yüz, farklı başlangıç düğümü
    r = run(m)
    c = list(r["sert"]["periyodik"]["ciftler"].values())[0]
    assert c["sira_hatasi"] == 1 and c["geometrik_uyumsuz"] == 0 and not c["gecti"]
    assert fails(r) == ["periyodik"]


def test_periodic_one_side_split():
    r = run(periodic_block("one"))
    c = list(r["sert"]["periyodik"]["ciftler"].values())[0]
    assert not c["gecti"] and "yüz sayıları farklı" in c["hata"]
    assert fails(r) == ["periyodik"]


def test_periodic_split_differently():
    r = run(periodic_block("diff"))
    c = list(r["sert"]["periyodik"]["ciftler"].values())[0]
    assert c["yuz_a"] == c["yuz_b"] == 3
    assert not c["gecti"] and c["geometrik_uyumsuz"] == 2
    assert fails(r) == ["periyodik"]


# ================================================================================================ geçersiz fikstürler
def test_zero_area_face():
    P = np.vstack([CUBE_P, [[0.5, 0, 0]]])
    faces = [(0, 3, 2, 1, 8), TOP, FRONT, BACK, LEFT, RIGHT, (0, 8, 1)]
    m = build_polymesh(P, [faces])
    r = run(m)
    assert fails(r) == ["sifir_alan"]
    assert r["sert"]["sifir_alan"]["sayi"] == 1
    assert r["hacim"]["toplam_diverjans"] == pytest.approx(1.0, rel=1e-15)
    assert r["yuz_sayimlari"]["tum"]["dogrusal_koseli"] == 1      # alt yüzdeki ara düğüm (ve dejenere yüz NaN)


def test_inverted_cell():
    m = build_polymesh(CUBE_P, [[f[::-1] for f in CUBE_F]])
    r = run(m)
    assert fails(r) == ["hacim_pozitif"]
    assert r["sert"]["hacim_pozitif"]["diverjans_pozitif_olmayan"] == 1
    assert r["sert"]["hacim_pozitif"]["yelpaze_pozitif_olmayan"] == 1
    assert r["hacim"]["toplam_diverjans"] == pytest.approx(-1.0, rel=1e-15)
    assert r["sert"]["kenar_yon"]["gecti"] and r["sert"]["alan_kapali"]["gecti"]


def test_duplicated_vertex_face():
    m = build_polymesh(CUBE_P, [[BOTTOM, (4, 5, 6, 6, 7), FRONT, BACK, LEFT, RIGHT]])
    r = run(m)
    # tekrarlı indis -> dejenere kenar (6,6): kenar denetimi de hücreyi açık sayar
    assert fails(r) == ["kenar_kapali", "tekrarli_dugum"]
    assert r["sert"]["tekrarli_dugum"]["sayi"] == 1


def test_owner_greater_than_neighbour():
    m = split_pair()
    nb = m.neighbour.copy()
    own = m.owner.copy()
    own[:m.n_internal], nb[:] = nb, own[:m.n_internal].copy()
    # yönleri de çevir ki geometri tutarlı kalsın: yalnız owner<neighbour kuralı bozulsun
    fo, fn = m.face_offsets, m.face_nodes.copy()
    for f in range(m.n_internal):
        fn[fo[f]:fo[f + 1]] = fn[fo[f]:fo[f + 1]][::-1]
    m2 = PolyMesh(m.points, fo, fn, own, nb, m.patches, m.n_cells)
    r = run(m2)
    assert fails(r) == ["sahip_komsu"] and r["sert"]["sahip_komsu"]["sahip_buyuk"] == 2


def test_open_cell():
    m = build_polymesh(CUBE_P, [CUBE_F[:-1]])
    r = run(m)
    assert "kenar_kapali" in fails(r) and "alan_kapali" in fails(r)


def test_wrong_face_direction():
    m = build_polymesh(CUBE_P, [[BOTTOM, TOP[::-1], FRONT, BACK, LEFT, RIGHT]])
    r = run(m)
    assert "kenar_yon" in fails(r) and "alan_kapali" in fails(r)


# ================================================================================================ ölçek
def _dimless(r):
    out = {}
    for ad, e in r["olculer"].items():
        if e["birim"] in ("-", "derece"):
            for g, d in e["gruplar"].items():
                for k in ("min", "p50", "max"):
                    if k in d:
                        out[(ad, g, k)] = d[k]
    return out


@pytest.mark.parametrize("make", [lambda: warped_cube(0.2), lambda: saddle_prism(0.3), prism_column,
                                  lambda: build_polymesh(*extrude(U)[:1], [extrude(U)[1]]), periodic_block])
def test_scale_invariance(make):
    m = make()
    r0 = run(m)
    for s, exact in ((1000.0, False), (1 / 1024, True), (1e-3, False)):
        m2 = make()
        m2.points = m2.points * s
        r1 = run(m2)
        assert r1["sonuc"] == r0["sonuc"]
        assert {k: v["gecti"] for k, v in r1["sert"].items()} == {k: v["gecti"] for k, v in r0["sert"].items()}
        a, b = _dimless(r0), _dimless(r1)
        assert a.keys() == b.keys()
        for k in a:
            if exact:
                assert a[k] == b[k], k
            else:
                assert b[k] == pytest.approx(a[k], rel=1e-9, abs=1e-12), k
        # eşik sayımları aynı
        for ad, e in r0["olculer"].items():
            if e["birim"] in ("-", "derece") and e["yon"] != "-":
                for g in e["gruplar"]:
                    assert e["gruplar"][g].get("esik_ustu") == r1["olculer"][ad]["gruplar"][g].get("esik_ustu")
        assert r1["hacim"]["toplam_diverjans"] == pytest.approx(r0["hacim"]["toplam_diverjans"] * s ** 3, rel=1e-12)


# ================================================================================================ CLI
def test_cli_roundtrip(tmp_path):
    case = tmp_path / "vaka"
    write_openfoam_polymesh(warped_cube(0.1), str(case / "constant" / "polyMesh"))
    js, md = tmp_path / "r.json", tmp_path / "r.md"
    assert pd.main([str(case), "--json", str(js), "--md", str(md), "--sessiz", "--esik", "duzlem_a=0.999"]) == 0
    d = json.loads(js.read_text())
    assert d["sonuc"]["gecti"] and "0.999" in d["olculer"]["duzlem_a"]["esikler"].__repr__()
    assert "Sert denetimler" in md.read_text()
    assert pd.main([str(case), "--sessiz", "--zorunlu", "duzlem_c_derece=0"]) == 1
    assert pd.main([str(case), "--sessiz", "--cad-hacim", "1.025"]) == 0
    write_openfoam_polymesh(build_polymesh(CUBE_P, [[f[::-1] for f in CUBE_F]]),
                            str(tmp_path / "ters" / "constant" / "polyMesh"))
    assert pd.main([str(tmp_path / "ters"), "--sessiz"]) == 1
    assert pd.main([str(tmp_path / "yok"), "--sessiz"]) == 2


def test_cad_volume_from_record(tmp_path):
    case = tmp_path / "vaka"
    write_openfoam_polymesh(cube(CUBE_P * 0.001), str(case / "constant" / "polyMesh"))
    (case / "polyMesher_kayit.json").write_text(json.dumps({"birim": {"cad": "mm", "olcek": 0.001},
                                                            "cad_hacim": 1.01}))
    js = tmp_path / "r.json"
    pd.main([str(case), "--json", str(js), "--sessiz"])
    h = json.loads(js.read_text())["hacim"]
    assert h["cad_hacmi"] == pytest.approx(1.01e-9, rel=1e-12)
    assert h["mesh_cad_bagil_fark"] == pytest.approx(1 / 1.01 - 1, rel=1e-9)


# ================================================================================================ hacim geçişi (komşu hacim oranı)
EPS = 1e-12


@pytest.mark.parametrize("vi,vj,r", [(1.0, 1.0, 1.0), (1.0, 1.728, 1.728), (1.728, 1.0, 1.728), (2.0, 10.0, 5.0),
                                     (10.0, 2.0, 5.0)])
def test_volume_ratio_closed_form(vi, vj, r):
    assert pd.hacim_orani(vi, vj) == pytest.approx(r, rel=1e-15)
    assert pd.hacim_orani(vi, vj, EPS) == pytest.approx(r, rel=1e-15)


@pytest.mark.parametrize("vi,vj", [(-1.0, 1.0), (0.0, 1.0), (1.0, -1.0), (1.0, 0.0)])
def test_volume_ratio_guard_only(vi, vj):
    assert pd.hacim_orani(vi, vj, EPS) == pytest.approx(1e12, rel=1e-12)   # korumalı ölçü
    assert np.isnan(pd.hacim_orani(vi, vj))                                # fiziksel ölçü: tanımsız
    assert pd.hacim_orani(-1.0, -2.0, EPS) == 1.0                          # iki taraf da eps'e kırpılır
    assert pd.hacim_orani(1.0, 1e300, 1e-12) == pd.DBL_MAX or pd.hacim_orani(1e-300, 1.0, 1e-12) > 0


def test_volume_ratio_guard_dblmax():
    # q = V_i*/V_j* < eps -> DBL_MAX  (V_i* = eps'e kırpılmış, V_j büyük)
    assert pd.hacim_orani(1e-30, 1e20, EPS) == pd.DBL_MAX


def test_volume_ratio_symmetry():
    rng = np.random.default_rng(3)
    a, b = rng.uniform(1e-6, 1e6, 1000), rng.uniform(1e-6, 1e6, 1000)
    assert np.array_equal(pd.hacim_orani(a, b), pd.hacim_orani(b, a))
    # korumalı biçim (q < 1 -> 1/q) tanım gereği 1/(a/b) hesaplar: b/a ile en çok ~1 ulp fark (bit düzeyinde değil)
    np.testing.assert_allclose(pd.hacim_orani(a, b, EPS), pd.hacim_orani(b, a, EPS), rtol=4.5e-16, atol=0)
    assert np.all(pd.hacim_orani(a, b) >= 1.0)


def test_boundary_only_cell_flagged():
    r = run(cube(), sc_eps=EPS)
    g = r["hacim_gecisi"]
    assert g["komsu_yok"] == 1 and g["yalniz_sinir"] == 1
    hg = pd.hacim_gecisi(np.zeros(0, int), np.zeros(0, int), np.array([1.0]), 1, EPS)
    assert hg["SC"][0] == 0.0 and hg["SC_korumali"][0] == 0.0 and hg["komsu_yok"][0]
    # dağılıma girmez (0 "mükemmel geçiş" sayılmaz)
    assert olcu(r, "hacim_gecis_SC")["n_tanimsiz"] == 1 and "max" not in olcu(r, "hacim_gecis_SC")


def test_nonpositive_neighbour_physical_vs_guard():
    hg = pd.hacim_gecisi(np.array([0]), np.array([1]), np.array([-1.0, 1.0]), 2, EPS)
    assert np.isnan(hg["R"][0]) and hg["R_korumali"][0] == pytest.approx(1e12)
    assert hg["komsu_yok"].all() and hg["gecersiz_komsu"].all() and not hg["yalniz_sinir"].any()
    assert np.all(hg["SC_korumali"] == pytest.approx(1e12))


def regular_tet(h):
    P = np.array([[0, 0, 0], [1, 0, 0], [0.5, math.sqrt(3) / 2, 0],
                  [0.5, math.sqrt(3) / 6, math.sqrt(2.0 / 3.0)]]) * h
    return build_polymesh(P, [[(0, 2, 1), (0, 1, 3), (1, 2, 3), (2, 0, 3)]])


def test_regular_tet_volume_ratio():
    v = []
    for h in (1.0, 1.2):
        m = regular_tet(h)
        V = pd.HucreOlculeri(m, pd.YuzGeometrisi(m)).hacim_yelpaze[0]
        assert V == pytest.approx(h ** 3 / (6 * math.sqrt(2)), rel=1e-14)
        assert pd.esdeger_tet_kenari(V) == pytest.approx(h, rel=1e-14)     # düzgün tette h_eq = h
        v.append(V)
    assert pd.hacim_orani(v[0], v[1]) == pytest.approx(1.728, rel=1e-13)


def prism_pair(t, k=1.2):
    zs = [0.0, t, t + k * t]
    base = [(0, 0), (1, 0), (0, 1)]
    P = np.array([[x, y, z] for z in zs for (x, y) in base], float)
    cells = []
    for l in range(2):
        b, u = 3 * l, 3 * (l + 1)
        cells.append([(b + 0, b + 2, b + 1), (u + 0, u + 1, u + 2),
                      (b + 0, b + 1, u + 1, u + 0), (b + 1, b + 2, u + 2, u + 1), (b + 2, b + 0, u + 0, u + 2)])
    return build_polymesh(P, cells, lambda c, v: "duvar" if np.all(P[list(v), 2] == 0) else "diger",
                          {"duvar": "wall", "diger": "patch"})


def test_prism_thickness_ratio():
    r = run(prism_pair(0.01), sc_eps=EPS)
    g = r["hacim_gecisi"]
    assert g["SC"]["tum"]["max"] == pytest.approx(1.2, rel=1e-12)
    assert g["SC"]["tum"]["min"] == pytest.approx(1.2, rel=1e-12)
    assert g["R"]["bl-bl"]["n"] == 1 and g["R"]["bl-bl"]["max"] == pytest.approx(1.2, rel=1e-12)
    assert g["komsu_yok"] == 0


def test_equal_volume_different_shape():
    """Eşit hacimli iki hücre (küp + kaydırılmış paralelyüz): SC = 1, h_eq aynı, ama biçim ölçüsü (yüz kenar
    oranı, gerçek en uzun kenar) farklı -> h_eq gerçek kenar değildir."""
    P = np.vstack([CUBE_P, [[2, 0.5, 0], [2, 1.5, 0], [2, 1.5, 1], [2, 0.5, 1]]])
    A = CUBE_F
    Bc = [(6, 2, 1, 5)[::-1][::-1] if False else (5, 6, 2, 1), (8, 9, 10, 11), (1, 2, 9, 8), (5, 11, 10, 6),
          (1, 8, 11, 5), (2, 6, 10, 9)]
    m = build_polymesh(P, [A, Bc])
    r = run(m, sc_eps=EPS)
    assert r["sonuc"]["gecti"], fails(r)
    hm = pd.HucreOlculeri(m, pd.YuzGeometrisi(m))
    np.testing.assert_allclose(hm.hacim_yelpaze, [1.0, 1.0], rtol=1e-14)
    assert r["hacim_gecisi"]["SC"]["tum"]["max"] == pytest.approx(1.0, rel=1e-14)
    heq = pd.esdeger_tet_kenari(hm.hacim_yelpaze)
    assert heq[0] == heq[1]
    yg = pd.YuzGeometrisi(m)
    kor = lambda c: min(yg.kenar_orani[f] for f in range(m.n_faces)  # noqa: E731
                        if m.owner[f] == c or (f < m.n_internal and m.neighbour[f] == c))
    assert kor(0) == 1.0 and kor(1) == pytest.approx(1 / math.sqrt(1.25), rel=1e-14)


def row_of_cells(xs):
    P = np.array([[x, y, z] for z in (0, 1) for y in (0, 1) for x in xs], float)
    nx = len(xs)
    idx = lambda i, j, k: (k * 2 + j) * nx + i  # noqa: E731
    cells = []
    for i in range(nx - 1):
        loc = [idx(i, 0, 0), idx(i + 1, 0, 0), idx(i + 1, 1, 0), idx(i, 1, 0),
               idx(i, 0, 1), idx(i + 1, 0, 1), idx(i + 1, 1, 1), idx(i, 1, 1)]
        cells.append([[loc[a] for a in f] for f in CUBE_F])
    return build_polymesh(P, cells)


def test_several_neighbours_largest_ratio():
    m = row_of_cells([0.0, 1.0, 2.5, 7.0])       # genişlikler 1, 1.5, 4.5 -> oranlar 1.5 ve 3
    V = pd.HucreOlculeri(m, pd.YuzGeometrisi(m)).hacim_yelpaze
    hg = pd.hacim_gecisi(m.owner[:m.n_internal], m.neighbour, V, m.n_cells, EPS)
    np.testing.assert_allclose(hg["SC"], [1.5, 3.0, 3.0], rtol=1e-14)
    np.testing.assert_allclose(np.sort(hg["R"]), [1.5, 3.0], rtol=1e-14)


def test_volume_ratio_threshold_equality():
    """Eşik kuralı: R > eşik sayılır (katı); R == eşik sayılmaz ('sınır içinde' = R <= eşik).  R >= 1 tanımdır.
    Kesin değer için hacimler doğrudan verilir (mesh'ten hesaplanan hacimde yuvarlama ~1e-15 olur)."""
    hg = pd.hacim_gecisi(np.array([0]), np.array([1]), np.array([1.0, 1.25]), 2, EPS)
    assert hg["R"][0] == 1.25
    assert pd.esik_sayisi(hg["R"], pd.B, 1.25) == 0
    assert pd.esik_sayisi(hg["R"], pd.B, float(np.nextafter(1.25, 0))) == 1
    assert pd.esik_sayisi(hg["SC"], pd.B, 1.25) == 0
    # uçtan uca: mesh'ten hesaplanan R tam eşikte / bir ulp altında
    m = row_of_cells([0.0, 1.0, 2.25])
    r = run(m, sc_eps=EPS)
    R = r["hacim_gecisi"]["R"]["tum"]["max"]
    assert R == pytest.approx(1.25, rel=1e-14)
    assert run(m, zorunlu={"hacim_gecis_SC": [R]})["sonuc"]["gecti"]
    assert not run(m, zorunlu={"hacim_gecis_SC": [float(np.nextafter(R, 0))]})["sonuc"]["gecti"]
    r = run(m, esikler={"hacim_orani_R": [R]})
    assert olcu(r, "hacim_orani_R", "ic")["esik_ustu"][repr(R)] == 0


@pytest.mark.parametrize("s", [3.0, 1e-3, 1000.0])
def test_volume_transition_scaling(s):
    xs = [0.0, 1.0, 2.7, 7.0]                  # oranlar 1.7 ve 2.53: varsayılan eşiklerden uzak
    m0 = row_of_cells(xs)
    m1 = row_of_cells(xs)
    m1.points = m1.points * s
    r0, r1 = run(m0), run(m1)
    y0, y1 = pd.YuzGeometrisi(m0), pd.YuzGeometrisi(m1)
    np.testing.assert_allclose(y1.kenar, y0.kenar * s, rtol=1e-14)
    np.testing.assert_allclose(y1.alan, y0.alan * s * s, rtol=1e-14)
    np.testing.assert_allclose(pd.HucreOlculeri(m1, y1).hacim_yelpaze, pd.HucreOlculeri(m0, y0).hacim_yelpaze * s ** 3,
                               rtol=1e-13)
    g0, g1 = r0["hacim_gecisi"], r1["hacim_gecisi"]
    assert g1["SC"]["tum"]["max"] == pytest.approx(g0["SC"]["tum"]["max"], rel=1e-13)
    assert g1["SC_korumali"]["tum"]["max"] == pytest.approx(g0["SC_korumali"]["tum"]["max"], rel=1e-13)
    assert g1["h_esdeger"]["tum"]["max"] == pytest.approx(g0["h_esdeger"]["tum"]["max"] * s, rel=1e-13)
    assert g1["eps"] == pytest.approx(g0["eps"] * s ** 3, rel=1e-12)       # varsayılan eps ölçekle ölçeklenir
    assert g1["R"]["tum"]["esik_ustu"] == g0["R"]["tum"]["esik_ustu"]


def test_volume_definitions_warped_vs_planar():
    """İki yüz merkezi tanımıyla hacim: düz yüzlerde aynı, bükülmüş yüzlerde farklı (rapor edilir)."""
    hm = pd.HucreOlculeri(cube(), pd.YuzGeometrisi(cube()))
    assert hm.hacim_tanim_farki[0] < 1e-15
    m = saddle_prism(0.3)
    hm = pd.HucreOlculeri(m, pd.YuzGeometrisi(m))
    assert hm.hacim_tanim_farki[0] < 1e-14         # simetrik eyer: c0 = c_f, fark yok
    m = warped_cube(0.2)
    yg = pd.YuzGeometrisi(m)
    hm = pd.HucreOlculeri(m, yg)
    r = run(m)
    assert hm.hacim_tanim_farki[0] == pytest.approx(r["hacim"]["tanim_farki"]["max_bukuk_yuzlu_hucre"])
    # bağımsız: V_c0 - V_cf = 1/3 (c0 - c_f).A (yalnız bükülmüş üst yüz katkı verir)
    top = [f for f in range(m.n_faces) if set(m.face_nodes[m.face_offsets[f]:m.face_offsets[f + 1]]) == set(TOP)][0]
    diff = abs(np.dot(yg.c0[top] - yg.cf[top], yg.A[top]) / 3.0)
    assert hm.hacim_tanim_farki[0] == pytest.approx(diff / abs(hm.hacim_yelpaze[0]), rel=1e-9)


# ================================================================================================ poly_karsilastir
def test_karsilastir_boundary_and_tables(tmp_path):
    import poly_karsilastir as pk
    a, b = tmp_path / "once", tmp_path / "sonra"
    write_openfoam_polymesh(row_of_cells([0.0, 1.0, 2.0]), str(a / "constant" / "polyMesh"))
    m = row_of_cells([0.0, 1.0, 2.0])
    m.points = m.points.copy()
    corner = int(np.flatnonzero(np.all(m.points == [2, 1, 1], axis=1))[0])
    m.points[corner] = [2.0, 1.0, 1.3]                  # sınır noktası 0.3 dışarı
    write_openfoam_polymesh(m, str(b / "constant" / "polyMesh"))
    k = pk.karsilastir(str(a), str(b), oq=False)
    y = k["sinir"]["yamalar"]["boundary"]
    assert y["yuz_once"] == y["yuz_sonra"] == 10
    assert y["max_uzaklik_ayni_yama"] == pytest.approx(0.3, rel=1e-12)
    assert y["en_uzak_nokta"] == corner
    k0 = pk.karsilastir(str(a), str(a), oq=False)
    assert k0["sinir"]["yamalar"]["boundary"]["max_uzaklik_ayni_yama"] == 0.0
    md = pk.markdown(k)
    for h in ("## Sayılar", "## Sert denetimler", "## Ölçü dağılımları", "## Hacim geçişi", "## Sınır korunumu"):
        assert h in md
    assert pk.main([str(a), str(b), "--md", str(tmp_path / "k.md"), "--oq-yok"]) == 0


def test_point_triangle_distance():
    import poly_karsilastir as pk
    A, B, C = np.array([[0, 0, 0.]]), np.array([[1, 0, 0.]]), np.array([[0, 1, 0.]])
    cases = {(0.2, 0.2, 0.5): 0.5, (-1, -1, 0): math.sqrt(2), (2, 0, 0): 1.0, (0.5, -1, 0): 1.0,
             (1, 1, 0): math.sqrt(0.5), (0.5, 0.5, 0): 0.0}
    for p, d in cases.items():
        assert pk.nokta_ucgen(np.array([p], float), A, B, C)[0] == pytest.approx(d, abs=1e-15)


# ================================================================================================ BL -> çekirdek arayüzü
def bl_core_column(sh=0.0, zs=(0.0, 0.1, 0.22, 0.72)):
    """İki ince hex BL katmanı (duvar z=0) + üstte çekirdek hücresi (üst yüzü iki üçgene bölünmüş -> 7 yüz,
    sıkı prizma değil); çekirdeğin üst düğümleri x yönünde sh kadar kaydırılmış (hacim korunur)."""
    sq = [(0, 0), (1, 0), (1, 1), (0, 1)]
    P = np.array([[x + (sh if l == 3 else 0.0), y, z] for l, z in enumerate(zs) for (x, y) in sq], float)
    L = lambda l, i: 4 * l + i  # noqa: E731
    cells = []
    for l in range(3):
        a = [L(l, i) for i in range(4)]
        b = [L(l + 1, i) for i in range(4)]
        side = [(a[0], a[1], b[1], b[0]), (a[1], a[2], b[2], b[1]), (a[2], a[3], b[3], b[2]), (a[3], a[0], b[0], b[3])]
        top = [(b[0], b[1], b[2], b[3])] if l < 2 else [(b[0], b[1], b[2]), (b[0], b[2], b[3])]
        cells.append([(a[0], a[3], a[2], a[1])] + top + side)
    return build_polymesh(P, cells, lambda c, v: "duvar" if np.all(P[list(v), 2] == 0) else "diger",
                          {"duvar": "wall", "diger": "patch"})


@pytest.mark.parametrize("sh", [0.0, 0.3])
def test_bl_interface_closed_form(sh):
    m = bl_core_column(sh)
    r = run(m)
    assert r["sonuc"]["gecti"], fails(r)
    a = r["bl_arayuz"]
    s = a["sayilar"]
    assert s["bl_hucre"] == 2 and s["son_katman_prizma"] == 1 and s["arayuz_yuz"] == 1 and s["yan_temas_yuz"] == 0
    assert s["halka_hucre"] == {"bl": 1, "bl_son": 1, "h1": 1, "h2": 0, "h3": 0, "cekirdek_derin": 0}
    e = a["arayuz"]["tum"]["yama:duvar"]
    assert e["yuz"] == 1
    v = lambda k: e[k]["max"]  # noqa: E731
    assert v("t_N") == pytest.approx(0.12, rel=1e-12)
    assert v("h_cap_sqrtA") == pytest.approx(1.0, rel=1e-14) and v("h_cap_kenar") == pytest.approx(1.0, rel=1e-14)
    assert v("R") == pytest.approx(0.5 / 0.12, rel=1e-12)
    assert v("dn_tN") == pytest.approx(0.31 / 0.12, rel=1e-12)
    assert v("dt_hcap_sqrtA") == pytest.approx(sh / 2, abs=1e-12)
    assert v("prizma_en_boy_sqrtA") == pytest.approx(1 / 0.12, rel=1e-12)
    assert v("cekirdek_heq_hcap_sqrtA") == pytest.approx((6 * math.sqrt(2) * 0.5) ** (1 / 3), rel=1e-12)
    assert e["dn_isaretli_tN"]["max"] > 0               # n_cap çekirdeğe bakar
    h = a["halkalar"]["tum"]
    assert h["R"]["bl_son-h1"]["max"] == pytest.approx(0.5 / 0.12, rel=1e-12)
    assert h["R"]["bl-bl_son"]["max"] == pytest.approx(1.2, rel=1e-12)
    assert h["SC"]["h1"]["max"] == pytest.approx(0.5 / 0.12, rel=1e-12)


def test_region_filter():
    m = bl_core_column()
    r = run(m, bolge="kutu:-1,-1,0.2,2,2,1")
    assert r["bolge"]["hucre"] == 1 and r["bolge"]["metin"] == "kutu:-1,-1,0.2,2,2,1"
    assert r["bl_arayuz"]["arayuz"]["bolge"]["tum_yamalar"]["yuz"] == 1
    assert olcu(r, "hacim", "bolge")["n"] == 1
    r = run(m, bolge="kutu:-1,-1,0.0,2,2,0.15")
    assert r["bl_arayuz"]["arayuz"]["bolge"]["tum_yamalar"]["yuz"] == 0
    # silindir: x ekseni, yarıçap 0..1, s 0..1 -> hücre merkezleri (x=0.5) içeride
    import bl_arayuz as ba
    b = ba.bolge_coz("silindir:0,0,1,0.5,0.5,0,0,0.1,0,0.2")
    np.testing.assert_array_equal(ba.bolge_icinde(b, np.array([[0.5, 0.5, 0.1], [0.5, 0.5, 0.3], [0.7, 0.5, 0.1]])),
                                  [True, False, False])
    with pytest.raises(ValueError):
        ba.bolge_coz("kure:1,2,3")


def test_section_export(tmp_path):
    import poly_kesit as pk
    m = bl_core_column(0.3)
    case = tmp_path / "v"
    write_openfoam_polymesh(m, str(case / "constant" / "polyMesh"))
    r = pk.disa_aktar(str(case), (0, 0, 0.05), (0, 0, 1), str(tmp_path / "k"))
    assert r["kesilen_hucre"] == 1 and r["gercek_yuz"] == 6 and r["kesit_cokgeni"] == 1
    # kesit çokgeni: birim kare, alan 1
    m2, _ = pd.vaka_oku(str(case))
    cells, s, _ = pk.kesilen_hucreler(m2, (0, 0, 0.5), (0, 0, 1))
    (c, X), = pk.kesit_cokgenleri(m2, cells, s)
    A = 0.5 * np.linalg.norm(np.cross(X - X.mean(0), np.roll(X - X.mean(0), -1, 0)).sum(0))
    assert A == pytest.approx(1.0, rel=1e-12) and np.allclose(X[:, 2], 0.5)
    # düğüm tam düzlemde (z = 0.1): '+' tarafta sayılır -> yalnız alt hücre kesilir
    cells, s, _ = pk.kesilen_hucreler(m2, (0, 0, 0.1), (0, 0, 1))
    assert len(cells) == 1
    txt = (tmp_path / "k_kesit.vtk").read_text()
    assert txt.startswith("# vtk DataFile Version 3.0") and "FIELD FieldData 4" in txt and "nokta=(0, 0, 0.05)" in txt
