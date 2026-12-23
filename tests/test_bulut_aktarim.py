"""Önceki sonuçtan başlatma: sprey bulutu (lagrangian damlacık paketleri) aktarımı (`workbench/engines/bulut_aktarim.py`)."""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_alan_aktarim import (_jet_cifti, _jet_kos, _satirlar, ag_yaz, alan_yaz, dogrusal,  # noqa: E402
                               hex_ag)

from workbench.engines import bulut_aktarim as ba  # noqa: E402
from workbench.engines.alan_aktarim import ag_oku, aktar  # noqa: E402

BULUT = "sprayCloud"
_SINIF = "Cloud<basicSprayParcel>"


def _bas(sinif, nesne, konum, ikili=False):
    return (f"FoamFile\n{{\n    version     2.0;\n    format      {'binary' if ikili else 'ascii'};\n"
            + ('    arch        "LSB;label=32;scalar=64";\n' if ikili else "")
            + f"    class       {sinif};\n    location    \"{konum}\";\n    object      {nesne};\n}}\n"
            + "// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //\n\n").encode()


def bulut_yaz(zaman, p, hucre, alanlar, *, ikili=False, koordinat=True, konum_yaz=True, ozellik=True):
    """Çözücünün yazdığı biçimde bulut: positions (v1706), coordinates (barisentrik; içerik önemsiz), alanlar,
    uniform/lagrangian/<bulut>/cloudProperties ve enjeksiyon geçmişi."""
    d = Path(zaman) / "lagrangian" / BULUT
    d.mkdir(parents=True, exist_ok=True)
    n = len(p)
    konum = f"{Path(zaman).name}/lagrangian/{BULUT}"
    if konum_yaz:
        if ikili == "bitisik":                           # kayıtlar arasında ayraç yok
            kayit = np.zeros(n, dtype=[("p", "<f8", (3,)), ("c", "<i4")])
            kayit["p"], kayit["c"] = p, hucre
            govde = b"%d\n(" % n + kayit.tobytes() + b")\n"
        elif ikili:                                      # v2106 sprayFoam: her kayıt "(" ... ")\n"
            kayit = np.zeros(n, dtype=[("ac", "S1"), ("p", "<f8", (3,)), ("c", "<i4"), ("ka", "S1"), ("sl", "S1")])
            kayit["ac"], kayit["p"], kayit["c"], kayit["ka"], kayit["sl"] = b"(", p, hucre, b")", b"\n"
            govde = b"%d\n(\n" % n + kayit.tobytes() + b")\n"
        else:
            govde = b"%d\n(\n" % n + b"".join(b"(%.17g %.17g %.17g) %d\n" % (*a, c) for a, c in zip(p, hucre)) \
                + b")\n"
        (d / "positions").write_bytes(_bas(_SINIF, "positions", konum, ikili) + govde)
    if koordinat:
        (d / "coordinates").write_bytes(_bas(_SINIF, "coordinates", konum) + b"%d\n(\n" % n
                                        + b"(0.25 0.25 0.25 0.25) 0 0 0\n" * n + b")\n")
    for ad, (sinif, a) in alanlar.items():
        a = np.asarray(a)
        label = sinif == "labelField"
        if n == 0:                                       # OpenFOAM boş bulutu "0()" yazar
            (d / ad).write_bytes(_bas(sinif, ad, konum, ikili) + b"0()\n")
            continue
        a2 = a.reshape(n, -1)
        if ikili:
            govde = b"%d\n(" % n + a2.astype("<i4" if label else "<f8").tobytes() + b")\n"
        else:
            s = "%d" if label else "%.17g"
            satir = (s + "\n") if a2.shape[1] == 1 else "(" + " ".join([s] * a2.shape[1]) + ")\n"
            govde = b"%d\n(\n" % n + _satirlar(a2, satir) + b")\n"
        (d / ad).write_bytes(_bas(sinif, ad, konum, ikili) + govde)
    if ozellik:
        u = Path(zaman) / "uniform" / "lagrangian" / BULUT
        u.mkdir(parents=True, exist_ok=True)
        (u / "cloudProperties").write_bytes(_bas("dictionary", "cloudProperties", "x")
                                            + b"geometry coordinates;\nprocessor0\n{\n    particleCount 4711;\n}\n")
        (u / f"{BULUT}OutputProperties").write_bytes(
            _bas("dictionary", "sprayCloudOutputProperties", "x")
            + b"injectionModels { inj { massInjected 1.5; nInjections 100; parcelsAddedTotal 4711; "
              b"timeStep0 0.25; } }\n")


def konum_oku(yol):
    metin = Path(yol).read_text()
    m = re.search(r"\n(\d+)\n\(\n(.*)\n\)\n", metin, re.S)
    if not m:
        assert re.search(r"\n0\(\)\n", metin)
        return np.zeros((0, 3)), np.zeros(0, int)
    satirlar = m.group(2).split("\n")
    assert len(satirlar) == int(m.group(1))
    p = np.array([[float(v) for v in s[s.index("(") + 1:s.index(")")].split()] for s in satirlar])
    c = np.array([int(s[s.index(")") + 1:]) for s in satirlar])
    return p, c


def liste_oku(yol, gen=1):
    metin = Path(yol).read_text()
    m = re.search(r"\n(\d+)\n\(\n(.*)\n\)\n", metin, re.S)
    if not m:
        return np.zeros((0, gen))
    a = np.array(m.group(2).replace("(", " ").replace(")", " ").split(), float)
    return a.reshape(int(m.group(1)), gen)


def kutu_hucresi(p, xs, ys, zs):
    """Yapısal kutu ağında (hex_ag, doğal sıra) noktanın hücresi."""
    i = np.searchsorted(xs, p[:, 0]) - 1
    j = np.searchsorted(ys, p[:, 1]) - 1
    k = np.searchsorted(zs, p[:, 2]) - 1
    return i + (len(xs) - 1) * (j + (len(ys) - 1) * k)


def _vaka(tmp_path, eski_x=2.0, yeni_x=1.5, n_eski=(20, 5, 5), n_yeni=(13, 7, 6), npk=400, ikili=False, seed=3):
    rng = np.random.default_rng(seed)
    xe, ye, ze = dogrusal(n_eski[0], 0, eski_x), dogrusal(n_eski[1], 0, 1), dogrusal(n_eski[2], 0, 1)
    xy, yy, zy = dogrusal(n_yeni[0], 0, yeni_x), dogrusal(n_yeni[1], 0, 1), dogrusal(n_yeni[2], 0, 1)
    eski, yeni = hex_ag(xe, ye, ze), hex_ag(xy, yy, zy)
    src, dst = tmp_path / "eski", tmp_path / "yeni"
    ag_yaz(src, eski)
    ag_yaz(dst, yeni)
    alan_yaz(src / "50", "T", eski["merkez"][:, 0] + 300.0)
    alan_yaz(dst / "0", "T", 300.0)
    p = rng.uniform([0.01, 0.01, 0.01], [eski_x - 0.01, 0.99, 0.99], size=(npk, 3))
    hucre = kutu_hucresi(p, xe, ye, ze)
    alanlar = {"d": ("scalarField", rng.uniform(1e-6, 5e-5, npk)), "U": ("vectorField", rng.normal(size=(npk, 3))),
               "origId": ("labelField", np.arange(npk)), "origProcId": ("labelField", np.zeros(npk, int)),
               "nParticle": ("scalarField", rng.uniform(1e3, 1e6, npk))}
    bulut_yaz(src / "50", p, hucre, alanlar, ikili=ikili)
    return src, dst, p, alanlar, (xy, yy, zy)


@pytest.mark.parametrize("ikili", [False, True, "bitisik"], ids=["ascii", "ikili", "ikili-bitisik"])
def test_bulut_yeni_aga_yerlesir_alanlar_bire_bir(tmp_path, ikili):
    src, dst, p, alanlar, (xy, yy, zy) = _vaka(tmp_path, ikili=ikili)
    r = aktar(src, "50", dst)
    assert [a["ad"] for a in r["alanlar"]] == ["T"]
    (b,) = r["bulutlar"]
    icte = p[:, 0] < 1.5
    assert b["ad"] == BULUT and b["n_eski"] == len(p) and b["n_yeni"] == int(icte.sum())
    assert b["n_disarida"] == int((~icte).sum()) > 0
    d = dst / "0" / "lagrangian" / BULUT
    q, c = konum_oku(d / "positions")
    np.testing.assert_array_equal(q, p[icte])                          # konum bire bir (17 basamak)
    np.testing.assert_array_equal(c, kutu_hucresi(q, xy, yy, zy))      # yeni ağdaki gerçek hücre
    for ad, (sinif, a) in alanlar.items():
        a2 = np.asarray(a).reshape(len(p), -1)
        np.testing.assert_array_equal(liste_oku(d / ad, a2.shape[1]), a2[icte])
        assert f"class       {sinif};" in (d / ad).read_text()
    assert not (d / "coordinates").exists()                            # eski ağa bağlı barisentrik konum yazılmaz
    assert "class       Cloud<basicSprayParcel>;" in (d / "positions").read_text()
    u = dst / "0" / "uniform" / "lagrangian" / BULUT
    ozl = (u / "cloudProperties").read_text()
    assert re.search(r"geometry\s+positions;", ozl) and re.search(r"particleCount\s+4711;", ozl)
    assert not (u / f"{BULUT}OutputProperties").exists()              # enjeksiyon yeni analizde t=0'dan
    rapor = json.loads((dst / "alan_aktarim.json").read_text())
    assert rapor["bulutlar"][0]["n_yeni"] == b["n_yeni"]


def test_yerlestirme_karisik_yuzlu_ag_ve_sinir(tmp_path):
    xs, ys, zs = dogrusal(6, 0, 1), dogrusal(4, 0, 1), dogrusal(3, 0, 1)
    ag_yaz(tmp_path / "a", hex_ag(xs, ys, zs, perm=np.random.default_rng(1).permutation(72)))
    ag = ag_oku(tmp_path / "a", yuzler=True)
    rng = np.random.default_rng(7)
    p = rng.uniform(0.001, 0.999, size=(2000, 3))
    hucre, dis = ba.yerlestir(ag, p)
    assert np.all(dis <= 1e-12)
    # her nokta kendi hücresinin kutusunun içinde
    m = ag.merkez[hucre]
    assert np.all(np.abs(p - m) <= np.array([1 / 12, 1 / 8, 1 / 6]) + 1e-12)
    disari = np.array([[1.3, 0.5, 0.5], [-0.2, 0.5, 0.5]])
    _h, dd = ba.yerlestir(ag, disari)
    assert np.all(dd > ba.IC_TOLERANS)


def test_bozuk_bulut_atlanir_alanlar_aktarilir(tmp_path):
    src, dst, p, alanlar, _ = _vaka(tmp_path)
    d = src / "50" / "lagrangian" / BULUT
    (d / "d").write_bytes(_bas("scalarField", "d", "50") + b"3\n(\n1\n2\n3\n)\n")   # paket sayısı tutmuyor
    r = aktar(src, "50", dst)
    assert [a["ad"] for a in r["alanlar"]] == ["T"] and r["bulutlar"] == []
    assert any(a["ad"] == f"lagrangian/{BULUT}" and "d:" in a["neden"] for a in r["atlanan"])
    assert not (dst / "0" / "lagrangian" / BULUT).exists() or not any((dst / "0" / "lagrangian" / BULUT).iterdir())


def test_positions_yoksa_atlanir(tmp_path):
    src, dst, p, alanlar, _ = _vaka(tmp_path)
    (src / "50" / "lagrangian" / BULUT / "positions").unlink()
    r = aktar(src, "50", dst)
    assert r["bulutlar"] == [] and any("positions" in a["neden"] for a in r["atlanan"])


def test_bulut_kapali_ve_bulutsuz_kaynak(tmp_path):
    src, dst, p, alanlar, _ = _vaka(tmp_path)
    r = aktar(src, "50", dst, bulut=False)
    assert r["bulutlar"] == [] and not (dst / "0" / "lagrangian").exists()
    import shutil
    shutil.rmtree(src / "50" / "lagrangian")
    r = aktar(src, "50", dst)
    assert r["bulutlar"] == []


def test_bos_bulut(tmp_path):
    src, dst, p, alanlar, _ = _vaka(tmp_path, npk=0)
    r = aktar(src, "50", dst)
    assert r["bulutlar"][0]["n_yeni"] == 0
    q, c = konum_oku(dst / "0" / "lagrangian" / BULUT / "positions")
    assert len(q) == 0


def test_tasinan_delikle_damlaciklar_da_tasinir(tmp_path):
    """Jet deliği x=1.0'dan 1.6'ya taşındı: deliğin ağzındaki damlacıklar alanlarla aynı ötelemeyle taşınır."""
    src, dst, yeni, ek = _jet_cifti(tmp_path)
    p = np.array([[1.0, 0.05, 0.5], [1.05, 0.1, 0.45], [3.5, 0.9, 0.5]])     # ikisi deliğin ağzında, biri uzakta
    bulut_yaz(src / "100", p, np.zeros(3, int), {"d": ("scalarField", [1e-5, 2e-5, 3e-5])})
    r, _T, _U = _jet_kos(src, dst, ek)
    assert r["geometri_takip"]
    (b,) = r["bulutlar"]
    assert b["n_yeni"] == 3 and b["n_otelenen"] >= 2
    q, c = konum_oku(dst / "0" / "lagrangian" / BULUT / "positions")
    np.testing.assert_allclose(q[0], [1.6, 0.05, 0.5], atol=0.05)
    np.testing.assert_allclose(q[1], [1.65, 0.1, 0.45], atol=0.05)
    # uzaktaki damlacık deliğin ötelemesinin ancak küçük bir kısmıyla (yumuşak sönüm) kayar
    assert np.linalg.norm(q[2] - p[2]) < 0.1 * np.linalg.norm(q[0] - p[0])
    ag = ag_oku(dst, yuzler=True)
    h, dis = ba.yerlestir(ag, q)
    np.testing.assert_array_equal(c, h)
