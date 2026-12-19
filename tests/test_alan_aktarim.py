"""workbench.engines.alan_aktarim testleri: eski ağdaki alanları yeni ağa aktarma (OpenFOAM gerekmez).

Küçük yapısal altı yüzlü ağlar testin içinde gerçek polyMesh dosyaları olarak yazılır (ASCII ve ikili)."""
from __future__ import annotations

import gzip
import json
import re
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from workbench.engines import alan_aktarim as aa  # noqa: E402
from workbench.engines.alan_aktarim import AktarimHatasi, aktar  # noqa: E402


# ---------------------------------------------------------------------------------------------------------------
# Yardımcılar: ağ ve alan dosyası yazıcıları
# ---------------------------------------------------------------------------------------------------------------

def hex_ag(xs, ys, zs, perm=None):
    """Yapısal altı yüzlü ağ.  perm[c] = doğal sıradaki c hücresinin dosyadaki numarası.
    -> dict(points, faces (nF,4), owner, neighbour, patches [(ad, tür, başlangıç, n)], merkez ve hacim (dosya
    sırasıyla), n)."""
    xs, ys, zs = (np.asarray(v, float) for v in (xs, ys, zs))
    nx, ny, nz = len(xs) - 1, len(ys) - 1, len(zs) - 1
    n = nx * ny * nz
    perm = np.arange(n) if perm is None else np.asarray(perm)
    X, Y, Z = np.meshgrid(xs, ys, zs, indexing="ij")
    points = np.stack([X.ravel(order="F"), Y.ravel(order="F"), Z.ravel(order="F")], axis=1)

    def pid(i, j, k):
        return i + (nx + 1) * (j + (ny + 1) * k)

    def cid(i, j, k):
        return perm[i + nx * (j + ny * k)]

    def izgara(a, b, c):
        g = np.meshgrid(np.arange(a), np.arange(b), np.arange(c), indexing="ij")
        return [v.ravel() for v in g]

    ic_q, ic_o, ic_n = [], [], []
    sinir = {"inlet": ([], []), "outlet": ([], []), "walls": ([], [])}

    def ekle(quad, sol, sag, alt_ad, ust_ad, eksen_ind, n_eksen):
        ic = (eksen_ind > 0) & (eksen_ind < n_eksen)
        o, m = sol[ic], sag[ic]
        q = quad[ic].copy()
        cevir = o > m
        q[cevir] = q[cevir][:, ::-1]
        ic_q.append(q)
        ic_o.append(np.where(cevir, m, o))
        ic_n.append(np.where(cevir, o, m))
        alt = eksen_ind == 0
        sinir[alt_ad][0].append(quad[alt][:, ::-1])
        sinir[alt_ad][1].append(sag[alt])
        ust = eksen_ind == n_eksen
        sinir[ust_ad][0].append(quad[ust])
        sinir[ust_ad][1].append(sol[ust])

    i, j, k = izgara(nx + 1, ny, nz)
    quad = np.stack([pid(i, j, k), pid(i, j + 1, k), pid(i, j + 1, k + 1), pid(i, j, k + 1)], axis=1)
    ekle(quad, cid(np.maximum(i - 1, 0), j, k), cid(np.minimum(i, nx - 1), j, k), "inlet", "outlet", i, nx)
    i, j, k = izgara(nx, ny + 1, nz)
    quad = np.stack([pid(i, j, k), pid(i, j, k + 1), pid(i + 1, j, k + 1), pid(i + 1, j, k)], axis=1)
    ekle(quad, cid(i, np.maximum(j - 1, 0), k), cid(i, np.minimum(j, ny - 1), k), "walls", "walls", j, ny)
    i, j, k = izgara(nx, ny, nz + 1)
    quad = np.stack([pid(i, j, k), pid(i + 1, j, k), pid(i + 1, j + 1, k), pid(i, j + 1, k)], axis=1)
    ekle(quad, cid(i, j, np.maximum(k - 1, 0)), cid(i, j, np.minimum(k, nz - 1)), "walls", "walls", k, nz)

    q, o, m = np.concatenate(ic_q), np.concatenate(ic_o), np.concatenate(ic_n)
    sira = np.lexsort((m, o))
    faces, owner, neighbour = [q[sira]], [o[sira]], m[sira]
    patches = []
    bas = len(neighbour)
    for ad in ("inlet", "outlet", "walls"):
        fq, fo = np.concatenate(sinir[ad][0]), np.concatenate(sinir[ad][1])
        faces.append(fq)
        owner.append(fo)
        patches.append((ad, "wall" if ad == "walls" else "patch", bas, len(fo)))
        bas += len(fo)
    xc, yc, zc = (0.5 * (v[1:] + v[:-1]) for v in (xs, ys, zs))
    CX, CY, CZ = np.meshgrid(xc, yc, zc, indexing="ij")
    merkez = np.empty((n, 3))
    merkez[perm] = np.stack([CX.ravel(order="F"), CY.ravel(order="F"), CZ.ravel(order="F")], axis=1)
    DX, DY, DZ = np.meshgrid(np.diff(xs), np.diff(ys), np.diff(zs), indexing="ij")
    hacim = np.empty(n)
    hacim[perm] = (DX * DY * DZ).ravel(order="F")
    return {"points": points, "faces": np.concatenate(faces), "owner": np.concatenate(owner),
            "neighbour": neighbour, "patches": patches, "merkez": merkez, "hacim": hacim, "n": n}


def _baslik(sinif, nesne, ikili=False, arch="LSB;label=32;scalar=64", not_=""):
    s = ("/*--------------------------------*- C++ -*----------------------------------*\\\n"
         "| =========                 |                                                 |\n"
         "\\*---------------------------------------------------------------------------*/\n"
         "FoamFile\n{\n    version     2.0;\n"
         f"    format      {'binary' if ikili else 'ascii'};\n")
    if ikili:
        s += f'    arch        "{arch}";\n'
    if not_:
        s += f'    note        "{not_}";\n'
    s += (f"    class       {sinif};\n    location    \"constant/polyMesh\";\n    object      {nesne};\n}}\n"
          "// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //\n\n")
    return s.encode()


_SON = b"\n\n// ************************************************************************* //\n"


def _satirlar(a, bicim):
    a = np.asarray(a)
    return ((bicim * len(a)) % tuple(a.ravel().tolist())).encode()


def ag_yaz(case, ag, *, ikili=False, sikisik=True, etiket=32, sirala="<", gz=False):
    d = Path(case) / "constant" / "polyMesh"
    d.mkdir(parents=True, exist_ok=True)
    arch = f"{'LSB' if sirala == '<' else 'MSB'};label={etiket};scalar=64"
    ldt = np.dtype(f"{sirala}i{etiket // 8}")
    sdt = np.dtype(f"{sirala}f8")
    nF, nI = len(ag["owner"]), len(ag["neighbour"])
    degisken = not isinstance(ag["faces"], np.ndarray)          # yüz başına farklı nokta sayısı (liste listesi)
    not_ = f"nPoints:{len(ag['points'])}  nCells:{ag['n']}  nFaces:{nF}  nInternalFaces:{nI}"

    def ikili_liste(a, dt):
        a = np.asarray(a)
        if len(a) == 0:
            return b"0"
        return b"\n%d\n(" % len(a) + a.astype(dt).tobytes() + b")\n"

    def yaz(ad, veri):
        if gz:
            with gzip.open(d / (ad + ".gz"), "wb") as fh:
                fh.write(veri)
        else:
            (d / ad).write_bytes(veri)

    if ikili:
        yaz("points", _baslik("vectorField", "points", True, arch) + ikili_liste(ag["points"], sdt) + _SON)
        if sikisik:
            ofset = np.concatenate([[0], np.cumsum([len(f) for f in ag["faces"]])]) if degisken \
                else np.arange(0, 4 * nF + 1, 4)
            yaz("faces", _baslik("faceCompactList", "faces", True, arch) + ikili_liste(ofset, ldt)
                + ikili_liste(np.concatenate(ag["faces"]) if degisken else ag["faces"].ravel(), ldt) + _SON)
        else:
            govde = b"\n%d\n(" % nF + b"".join(b"\n%d\n(" % len(f) + np.asarray(f).astype(ldt).tobytes() + b")"
                                               for f in ag["faces"])
            yaz("faces", _baslik("faceList", "faces", True, arch) + govde + b"\n)\n" + _SON)
        yaz("owner", _baslik("labelList", "owner", True, arch, not_) + ikili_liste(ag["owner"], ldt) + _SON)
        yaz("neighbour", _baslik("labelList", "neighbour", True, arch, not_) + ikili_liste(ag["neighbour"], ldt)
            + _SON)
    else:
        yaz("points", _baslik("vectorField", "points") + b"%d\n(\n" % len(ag["points"])
            + _satirlar(ag["points"], "(%.17g %.17g %.17g)\n") + b")\n" + _SON)
        yuzler = "".join(f"{len(f)}({' '.join(map(str, f))})\n" for f in ag["faces"]).encode() if degisken \
            else _satirlar(ag["faces"], "4(%d %d %d %d)\n")
        yaz("faces", _baslik("faceList", "faces") + b"%d\n(\n" % nF + yuzler + b")\n" + _SON)
        yaz("owner", _baslik("labelList", "owner", not_=not_) + b"%d\n(\n" % nF + _satirlar(ag["owner"], "%d\n")
            + b")\n" + _SON)
        yaz("neighbour", _baslik("labelList", "neighbour", not_=not_) + b"%d\n(\n" % nI
            + _satirlar(ag["neighbour"], "%d\n") + b")\n" + _SON)
    b = f"{len(ag['patches'])}\n(\n"
    for ad, tur, bas, n in ag["patches"]:
        b += (f"    {ad}\n    {{\n        type            {tur};\n" + ("        inGroups        1(wall);\n"
              if tur == "wall" else "") + f"        nFaces          {n};\n        startFace       {bas};\n    }}\n")
    yaz("boundary", _baslik("polyBoundaryMesh", "boundary", ikili, arch) + b.encode() + b")\n" + _SON)


_TIP = {1: ("volScalarField", "scalar"), 3: ("volVectorField", "vector"), 6: ("volSymmTensorField", "symmTensor"),
        9: ("volTensorField", "tensor")}
_BOYUTSUZ = "[0 0 0 0 0 0 0]"


def _varsayilan_sinir(nc):
    sifir = "0" if nc == 1 else "(" + " ".join(["0"] * nc) + ")"
    return ("    inlet\n    {\n        type            fixedValue;\n        value           uniform " + sifir + ";\n"
            "    }\n    outlet\n    {\n        type            zeroGradient;\n    }\n"
            "    walls\n    {\n        type            zeroGradient;\n    }\n")


def alan_yaz(dizin, ad, deger, *, sinir=None, ikili=False, sinif=None, bicim="%.9g"):
    """deger: (n,) / (n,nc) dizi -> nonuniform; tek sayı / kısa demet -> uniform."""
    dizin = Path(dizin)
    dizin.mkdir(parents=True, exist_ok=True)
    a = np.asarray(deger, float)
    tekduze = a.ndim == 0 or (a.ndim == 1 and a.size in (3, 6, 9) and sinif is not None)
    if tekduze:
        nc = max(a.size, 1)
        ic = b"uniform " + (b"%g" % a if nc == 1 else b"(" + b" ".join(b"%g" % v for v in a) + b")")
    else:
        a = a.reshape(len(a), -1)
        nc = a.shape[1]
        tip = _TIP[nc][1]
        if ikili:
            ic = b"nonuniform List<%s> \n%d\n(" % (tip.encode(), len(a)) + a.astype("<f8").tobytes() + b")\n"
        else:
            satir = bicim + "\n" if nc == 1 else "(" + " ".join([bicim] * nc) + ")\n"
            ic = b"nonuniform List<%s> \n%d\n(\n" % (tip.encode(), len(a)) + _satirlar(a, satir) + b")\n"
    sinif = sinif or _TIP[nc][0]
    veri = (_baslik(sinif, ad, ikili).replace(b'"constant/polyMesh"', b'"0"')
            + f"dimensions      {_BOYUTSUZ};\n\n".encode() + b"internalField   " + ic + b";\n\n"
            + b"boundaryField\n{\n" + (sinir if sinir is not None else _varsayilan_sinir(nc)).encode()
            + b"}\n" + _SON)
    (dizin / ad).write_bytes(veri)
    return veri


def ic_oku(yol):
    """Yazılmış ASCII alan dosyasından internalField (bağımsız, basit okuyucu)."""
    metin = Path(yol).read_text(encoding="latin-1")
    m = re.search(r"internalField\s+nonuniform\s+List<(\w+)>\s*(\d+)\s*\(", metin)
    assert m, "internalField nonuniform değil"
    n = int(m.group(2))
    son = metin.index("\n)\n;", m.end())
    a = np.array(metin[m.end():son].replace("(", " ").replace(")", " ").split(), float)
    return a.reshape(n, -1)


def yama_metni(yol, ad):
    metin = Path(yol).read_text(encoding="latin-1")
    sinir = metin[metin.index("boundaryField"):]
    m = re.search(r"\n    " + re.escape(ad) + r"\n    \{\n(.*?)\n    \}\n", sinir, re.S)
    assert m, ad
    return m.group(1)


def yama_degeri(yol, ad):
    m = re.search(r"value\s+nonuniform\s+List<(\w+)>\s*(\d+)\s*\((.*)\)\s*;", yama_metni(yol, ad), re.S)
    assert m, f"{ad}: value nonuniform değil"
    a = np.array(m.group(3).replace("(", " ").replace(")", " ").split(), float)
    return a.reshape(int(m.group(2)), -1)


def dogrusal(n, a, b):
    return np.linspace(a, b, n + 1)


def cift(tmp_path, eski_ag, yeni_ag, **kw):
    src, dst = tmp_path / "eski", tmp_path / "yeni"
    ag_yaz(src, eski_ag, **kw)
    ag_yaz(dst, yeni_ag)
    return src, dst


# ---------------------------------------------------------------------------------------------------------------
# Ağ okuma
# ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("kw", [
    {}, {"gz": True}, {"ikili": True}, {"ikili": True, "sikisik": False, "etiket": 64},
    {"ikili": True, "sirala": ">"}, {"ikili": True, "gz": True, "etiket": 64},
], ids=["ascii", "ascii-gz", "ikili", "ikili-faceList-label64", "ikili-MSB", "ikili-gz-label64"])
def test_ag_okuma_bicimleri(tmp_path, kw):
    rng = np.random.default_rng(1)
    xs = np.array([0.0, 0.1, 0.25, 0.5, 1.0])
    ag = hex_ag(xs, dogrusal(3, 0, 0.6), dogrusal(2, -0.1, 0.1), perm=rng.permutation(24))
    ag_yaz(tmp_path, ag, **kw)
    okunan = aa.ag_oku(tmp_path)
    assert okunan.n_hucre == 24 and okunan.n_yuz == len(ag["owner"]) and okunan.n_ic_yuz == len(ag["neighbour"])
    np.testing.assert_allclose(okunan.merkez, ag["merkez"], atol=1e-13)
    np.testing.assert_allclose(okunan.hacim, ag["hacim"], rtol=1e-12)
    np.testing.assert_allclose(okunan.boyut, np.cbrt(ag["hacim"]), rtol=1e-12)
    assert [y["ad"] for y in okunan.yamalar] == ["inlet", "outlet", "walls"]
    giris = okunan.yamalar[0]
    assert giris["n_yuz"] == 6 and len(giris["sahip"]) == 6
    np.testing.assert_allclose(giris["yuz_merkez"][:, 0], 0.0, atol=1e-14)
    np.testing.assert_allclose(okunan.merkez[giris["sahip"], 0], 0.05, atol=1e-13)
    # dışa bakan sınır yüzleri: hacim artı
    assert okunan.hacim.min() > 0


@pytest.mark.parametrize("kw", [{}, {"ikili": True}, {"ikili": True, "sikisik": False}],
                         ids=["ascii", "ikili-sikisik", "ikili-faceList"])
def test_karisik_yuzlu_cok_yuzlu_ag(tmp_path, kw):
    """Birim küp, köşegen düzlemle iki üçgen prizmaya bölünmüş; yüzler üçgen / dörtgen / beşgen (kenar ortasında
    fazladan nokta).  Düzlemsel yüzlü çok yüzlüde merkez ve hacim kestirimi tamdır."""
    ag = {"points": np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1],
                              [0, 1, 1], [0.5, 0, 0]], float),
          "faces": [[0, 4, 6, 2], [0, 2, 1, 8], [4, 5, 6], [0, 8, 1, 5, 4], [1, 2, 6, 5],
                    [0, 3, 2], [4, 6, 7], [2, 3, 7, 6], [0, 4, 7, 3]],
          "owner": np.array([0, 0, 0, 0, 0, 1, 1, 1, 1]), "neighbour": np.array([1]),
          "patches": [("walls", "wall", 1, 8)], "n": 2}
    ag_yaz(tmp_path, ag, **kw)
    okunan = aa.ag_oku(tmp_path)
    assert (okunan.n_hucre, okunan.n_yuz, okunan.n_ic_yuz) == (2, 9, 1)
    np.testing.assert_allclose(okunan.hacim, [0.5, 0.5], rtol=1e-13)
    np.testing.assert_allclose(okunan.merkez, [[2 / 3, 1 / 3, 0.5], [1 / 3, 2 / 3, 0.5]], rtol=1e-13)
    np.testing.assert_allclose(okunan.yamalar[0]["yuz_merkez"][2], [0.5, 0, 0.5], atol=1e-14)   # beşgen yüz
    assert list(okunan.yamalar[0]["sahip"]) == [0, 0, 0, 0, 1, 1, 1, 1]


def test_ascii_sikisik_yuz_listesi(tmp_path):
    ag = hex_ag(dogrusal(2, 0, 1), dogrusal(2, 0, 1), dogrusal(1, 0, 1))
    ag_yaz(tmp_path, ag)
    nF = len(ag["owner"])
    govde = (b"%d\n(\n" % (nF + 1) + _satirlar(np.arange(0, 4 * nF + 1, 4), "%d\n") + b")\n"
             + b"%d\n(\n" % (4 * nF) + _satirlar(ag["faces"].ravel(), "%d\n") + b")\n")
    (tmp_path / "constant/polyMesh/faces").write_bytes(_baslik("faceCompactList", "faces") + govde + _SON)
    okunan = aa.ag_oku(tmp_path)
    np.testing.assert_allclose(okunan.merkez, ag["merkez"], atol=1e-13)


def test_ag_yok_ve_bozuk_ag(tmp_path):
    ag = hex_ag(dogrusal(2, 0, 1), dogrusal(2, 0, 1), dogrusal(2, 0, 1))
    src, dst = cift(tmp_path, ag, ag)
    alan_yaz(src / "100", "T", np.arange(8.0))
    alan_yaz(dst / "0", "T", 300.0)
    (dst / "constant/polyMesh/faces").unlink()
    with pytest.raises(AktarimHatasi, match="faces"):
        aktar(src, "100", dst)
    ag_yaz(dst, ag)
    veri = (src / "constant/polyMesh/owner").read_bytes()
    (src / "constant/polyMesh/owner").write_bytes(veri[:len(veri) // 2])
    with pytest.raises(AktarimHatasi, match="Ağ okunamadı"):
        aktar(src, "100", dst)
    with pytest.raises(AktarimHatasi, match="zaman klasörü"):
        aktar(src, "999", dst)
    with pytest.raises(AktarimHatasi, match="Hedef zaman"):
        aktar(src, "100", dst, dst_time="5")


# ---------------------------------------------------------------------------------------------------------------
# (1) Aynı ağ, farklı numaralama
# ---------------------------------------------------------------------------------------------------------------

def test_ayni_ag_farkli_numaralama_dogrudan_kopya(tmp_path):
    rng = np.random.default_rng(7)
    xs, ys, zs = dogrusal(6, 0, 0.3) ** 1.3, dogrusal(5, 0, 0.1), dogrusal(4, -0.02, 0.02)
    n = 120
    pa, pb = rng.permutation(n), rng.permutation(n)
    eski, yeni = hex_ag(xs, ys, zs, pa), hex_ag(xs, ys, zs, pb)
    src, dst = cift(tmp_path, eski, yeni)
    T = np.round(300 + 1500 * rng.random(n), 3)
    U = np.round(rng.normal(size=(n, 3)) * 20, 4)
    R = np.round(rng.normal(size=(n, 6)), 5)
    alan_yaz(src / "250", "T", T)
    alan_yaz(src / "250", "U", U)
    alan_yaz(src / "250", "R", R)
    for ad, v, s in (("T", 300.0, None), ("U", (0, 0, 0), "volVectorField"), ("R", (0,) * 6, "volSymmTensorField")):
        alan_yaz(dst / "0", ad, v, sinif=s)
    mesajlar = []
    r = aktar(src, "250", dst, log=mesajlar.append)
    assert r["eslesme"] == "geometrik"
    assert (r["n_hucre_eski"], r["n_hucre_yeni"], r["n_kopya"], r["n_enterpolasyon"], r["n_disarida"]) == \
        (n, n, n, 0, 0)
    assert r["atlanan"] == [] and [a["ad"] for a in r["alanlar"]] == ["R", "T", "U"]
    ters_a = np.empty(n, int)
    ters_a[pa] = np.arange(n)          # eski dosya numarası -> doğal hücre
    for ad, f in (("T", T[:, None]), ("U", U), ("R", R)):
        g = ic_oku(dst / "0" / ad)
        beklenen = np.empty_like(f)
        beklenen[pb[ters_a]] = f       # eski dosya hücresi e -> doğal c -> yeni dosya numarası pb[c]
        assert np.array_equal(g, beklenen), ad
    t = next(a for a in r["alanlar"] if a["ad"] == "T")
    assert t["sinif"] == "volScalarField" and t["kirpilan"] == 0
    assert t["eski_min"] == T.min() and t["yeni_max"] == T.max()
    assert t["eski_ort"] == pytest.approx(t["yeni_ort"], rel=1e-12)
    u = next(a for a in r["alanlar"] if a["ad"] == "U")
    assert len(u["eski_ort"]) == 3 and u["yeni_max"] == pytest.approx(np.linalg.norm(U, axis=1).max())
    assert json.loads((dst / "alan_aktarim.json").read_text(encoding="utf-8")) == r
    assert r["kaynak"] == str(src) and r["kaynak_zaman"] == "250" and r["sure_s"] >= 0
    assert any("doğrudan kopya" in m for m in mesajlar)
    assert not list(dst.rglob("*.aktarim_tmp"))


# ---------------------------------------------------------------------------------------------------------------
# (2) hucreEslesme dosyası
# ---------------------------------------------------------------------------------------------------------------

def _esleme_yaz(dst, harita, ikili=False):
    yol = Path(dst) / "constant/polyMesh/hucreEslesme"
    h = np.asarray(harita)
    if ikili:
        yol.write_bytes(_baslik("labelList", "hucreEslesme", True) + b"\n%d\n(" % len(h)
                        + h.astype("<i4").tobytes() + b")\n" + _SON)
    else:
        yol.write_bytes(_baslik("labelList", "hucreEslesme") + b"%d\n(\n" % len(h) + _satirlar(h, "%d\n")
                        + b")\n" + _SON)


@pytest.mark.parametrize("ikili", [False, True], ids=["ascii", "ikili"])
def test_hucre_esleme_dosyasi(tmp_path, ikili):
    rng = np.random.default_rng(3)
    xs, ys, zs = dogrusal(5, 0, 1), dogrusal(4, 0, 1), dogrusal(3, 0, 1)
    n = 60
    eski, yeni = hex_ag(xs, ys, zs, rng.permutation(n)), hex_ag(xs, ys, zs)
    src, dst = cift(tmp_path, eski, yeni)
    T = np.round(rng.random(n) * 100, 4)
    alan_yaz(src / "10", "T", T)
    alan_yaz(dst / "0", "T", 0.0)
    # Bilerek geometriyle uyuşmayan eşleme: dosyanın gerçekten kullanıldığı görülsün.
    harita = rng.integers(0, n, n)
    yeni_hucreler = np.array([0, 7, 33, 59])
    harita[yeni_hucreler] = -1
    _esleme_yaz(dst, harita, ikili)
    r = aktar(src, "10", dst)
    assert r["eslesme"] == "hucreEslesme" and r["uyarilar"] == []
    assert r["n_kopya"] == n - 4 and r["n_enterpolasyon"] + r["n_disarida"] == 4
    g = ic_oku(dst / "0/T")[:, 0]
    kopya = harita >= 0
    assert np.array_equal(g[kopya], T[harita[kopya]])
    # -1 hücreleri: eski ağda aynı merkezde hücre var -> ağırlığın tamamı ona gider
    agac_ind = np.array([np.argmin(np.linalg.norm(eski["merkez"] - yeni["merkez"][c], axis=1))
                         for c in yeni_hucreler])
    np.testing.assert_allclose(g[yeni_hucreler], T[agac_ind], rtol=1e-9)


@pytest.mark.parametrize("bozuk", ["uzunluk", "aralik", "cop"])
def test_gecersiz_hucre_esleme_geometrige_duser(tmp_path, bozuk):
    xs = dogrusal(3, 0, 1)
    ag = hex_ag(xs, xs, xs)
    src, dst = cift(tmp_path, ag, ag)
    T = np.arange(27.0)
    alan_yaz(src / "1", "T", T)
    alan_yaz(dst / "0", "T", 0.0)
    if bozuk == "uzunluk":
        _esleme_yaz(dst, np.zeros(26, int))
    elif bozuk == "aralik":
        _esleme_yaz(dst, np.full(27, 27))
    else:
        (dst / "constant/polyMesh/hucreEslesme").write_bytes(b"bu bir liste degil")
    r = aktar(src, "1", dst)
    assert r["eslesme"] == "geometrik" and r["n_kopya"] == 27
    assert len(r["uyarilar"]) == 1 and "hucreEslesme" in r["uyarilar"][0]
    assert np.array_equal(ic_oku(dst / "0/T")[:, 0], T)


# ---------------------------------------------------------------------------------------------------------------
# (3) İnceltilmiş / kaydırılmış ağ, (5) vektör alanı, fiziksel tutarlılık
# ---------------------------------------------------------------------------------------------------------------

def test_inceltilmis_ag_enterpolasyon_sinirli_ve_tutarli(tmp_path):
    rng = np.random.default_rng(11)
    eski = hex_ag(dogrusal(12, 0, 1.2), dogrusal(10, 0, 1), dogrusal(8, 0, 0.8), rng.permutation(960))
    yeni = hex_ag(dogrusal(17, 0, 1.2), dogrusal(15, 0, 1), dogrusal(11, 0, 0.8))
    src, dst = cift(tmp_path, eski, yeni)
    ce, cy = eski["merkez"], yeni["merkez"]

    def t_alani(c):
        return 300 + 100 * c[:, 0] + 50 * c[:, 1] - 20 * c[:, 2]

    def u_alani(c):
        return np.stack([10 + 5 * c[:, 0], -3 * c[:, 1] + c[:, 2], 2 * c[:, 0] - 4 * c[:, 2]], axis=1)

    Z = np.clip(ce[:, 0] / 1.2, 0, 1)
    Zvar = np.full(len(ce), 0.2)                    # x uçlarında Z(1-Z) sınırını aşar
    alan_yaz(src / "500", "T", t_alani(ce))
    alan_yaz(src / "500", "U", u_alani(ce))
    alan_yaz(src / "500", "Z", Z)
    alan_yaz(src / "500", "Zvar", Zvar)
    alan_yaz(src / "500", "varZ", Zvar)
    for ad in ("T", "Z", "Zvar", "varZ"):
        alan_yaz(dst / "0", ad, 0.0)
    alan_yaz(dst / "0", "U", (0, 0, 0), sinif="volVectorField")
    r = aktar(src, "500", dst)
    assert r["eslesme"] == "geometrik" and r["n_kopya"] == 0 and r["n_disarida"] == 0
    assert r["n_enterpolasyon"] == yeni["n"] == r["n_hucre_yeni"]
    assert [a["ad"] for a in r["alanlar"]][0] == "Z"    # Z, Zvar'dan önce
    T = ic_oku(dst / "0/T")[:, 0]
    hata = np.abs(T - t_alani(cy))
    aralik = np.ptp(t_alani(ce))
    assert hata.max() < 0.06 * aralik and hata.mean() < 0.01 * aralik
    assert T.min() >= t_alani(ce).min() and T.max() <= t_alani(ce).max()
    U = ic_oku(dst / "0/U")
    assert U.shape == (yeni["n"], 3)
    assert np.abs(U - u_alani(cy)).max() < 0.06 * np.ptp(u_alani(ce), axis=0).max()
    for d in range(3):
        assert U[:, d].min() >= u_alani(ce)[:, d].min() - 1e-9 and U[:, d].max() <= u_alani(ce)[:, d].max() + 1e-9
    Zy = ic_oku(dst / "0/Z")[:, 0]
    assert Zy.min() >= Z.min() and Zy.max() <= Z.max()
    for ad in ("Zvar", "varZ"):
        V = ic_oku(dst / "0" / ad)[:, 0]
        assert V.min() >= 0 and np.all(V <= Zy * (1 - Zy) + 1e-9)
        kayit = next(a for a in r["alanlar"] if a["ad"] == ad)
        assert kayit["kirpilan"] > 0 and kayit["kirpilan"] == int(np.count_nonzero(0.2 > Zy * (1 - Zy) + 1e-9))
    t = next(a for a in r["alanlar"] if a["ad"] == "T")
    assert t["kirpilan"] == 0
    assert t["yeni_ort"] == pytest.approx(t["eski_ort"], rel=2e-3)      # doğrusal alan: hacim ortalaması korunur
    u = next(a for a in r["alanlar"] if a["ad"] == "U")
    assert u["yeni_ort"] == pytest.approx(u["eski_ort"], rel=5e-3, abs=5e-3)


def test_kismi_yenilenen_ag_karisik(tmp_path):
    """x < 0.5 bölgesi aynı kalır (kopya), x > 0.5 bölgesi inceltilir (enterpolasyon)."""
    rng = np.random.default_rng(5)
    ys, zs = dogrusal(4, 0, 1), dogrusal(4, 0, 1)
    eski = hex_ag(np.concatenate([dogrusal(5, 0, 0.5), dogrusal(5, 0.5, 1)[1:]]), ys, zs, rng.permutation(160))
    yeni = hex_ag(np.concatenate([dogrusal(5, 0, 0.5), dogrusal(9, 0.5, 1)[1:]]), ys, zs, rng.permutation(224))
    src, dst = cift(tmp_path, eski, yeni)
    T = np.round(eski["merkez"][:, 0] * 100 + rng.random(160), 4)
    alan_yaz(src / "3", "T", T)
    alan_yaz(dst / "0", "T", 0.0)
    r = aktar(src, "3", dst)
    assert r["n_kopya"] == 80 and r["n_enterpolasyon"] == 144 and r["n_disarida"] == 0
    g = ic_oku(dst / "0/T")[:, 0]
    for c in np.flatnonzero(yeni["merkez"][:, 0] < 0.5):
        e = np.argmin(np.linalg.norm(eski["merkez"] - yeni["merkez"][c], axis=1))
        assert g[c] == T[e]
    assert g.min() >= T.min() and g.max() <= T.max()


# ---------------------------------------------------------------------------------------------------------------
# (4) Yeni ağ eski alanın dışına taşıyor
# ---------------------------------------------------------------------------------------------------------------

def test_eski_alanin_disi_en_yakin_deger(tmp_path):
    rng = np.random.default_rng(2)
    ys = dogrusal(4, 0, 0.4)
    eski = hex_ag(dogrusal(10, 0, 1), ys, ys, rng.permutation(160))
    yeni = hex_ag(np.concatenate([dogrusal(10, 0, 1), 1 + 0.125 * np.arange(1, 9)]), ys, ys)
    src, dst = cift(tmp_path, eski, yeni)
    T = np.round(rng.random(160) * 50 + 20, 4)
    alan_yaz(src / "7", "T", T)
    alan_yaz(dst / "0", "T", 0.0)
    r = aktar(src, "7", dst)
    assert r["n_kopya"] == 160
    # x > 1 hücreleri: ilk sıra (x = 1.0625) eski hücre boyutunun (0.1) 2 katından yakın -> enterpolasyon;
    # sonrakiler (x >= 1.1875: en yakın eski merkez 0.2375 uzakta) dışarıda
    assert r["n_disarida"] == int(np.count_nonzero(yeni["merkez"][:, 0] > 1.1)) == 112
    assert r["n_enterpolasyon"] == 16 and r["n_kopya"] + r["n_enterpolasyon"] + r["n_disarida"] == 288
    g = ic_oku(dst / "0/T")[:, 0]
    for c in np.flatnonzero(yeni["merkez"][:, 0] > 1.1):
        e = np.argmin(np.linalg.norm(eski["merkez"] - yeni["merkez"][c], axis=1))
        assert g[c] == T[e]


# ---------------------------------------------------------------------------------------------------------------
# (6) Sınır koşulları
# ---------------------------------------------------------------------------------------------------------------

_U_SINIR = """    inlet
    {
        type            fixedValue;
        value           uniform (12.5 0 0);
    }
    outlet
    {
        type            inletOutlet;
        inletValue      uniform (0 0 0);
        value           uniform (0 0 0);
    }
    walls
    {
        type            noSlip;
    }
"""

_K_SINIR = """    #include "ortak/girisKosullari"
    inlet
    {
        type            codedFixedValue;
        value           uniform 0.1;
        name            profil;
        code
        #{
            // "}" ve ; içeren kod: tarayıcıyı şaşırtmamalı
            operator==(scalarField(patch().size(), 0.1));
        #};
    }
    outlet
    {
        type            calculated;
        value           uniform 0;
    }
    walls
    {
        type            kqRWallFunction;
        value           uniform 1e-10;
    }
    "(walls|duvar.*)"
    {
        type            kqRWallFunction;
        value           uniform 7;
    }
"""

_P_SINIR = """    inlet
    {
        type            zeroGradient;
        value           uniform 5;
    }
    outlet
    {
        type            totalPressure;
        p0              uniform 101325;
        value           uniform 101325;
    }
    walls
    {
        type            uniformFixedValue;
        uniformValue
        {
            type            table;
            values          ((0 1) (1 2));
        }
        value           uniform 1;
    }
"""

_ALPHAT_SINIR = """    inlet
    {
        type            calculated;
        value           uniform 0;
    }
    outlet
    {
        type            bilinmeyenOzelTur;
        value           uniform 3;
    }
    walls
    {
        type            compressible::alphatWallFunction;
        Prt             0.85;
        value           uniform 0;
    }
"""


def test_sinir_kosullari(tmp_path):
    rng = np.random.default_rng(9)
    eski = hex_ag(dogrusal(6, 0, 1), dogrusal(4, 0, 1), dogrusal(3, 0, 1), rng.permutation(72))
    yeni = hex_ag(dogrusal(9, 0, 1), dogrusal(5, 0, 1), dogrusal(4, 0, 1), rng.permutation(180))
    src, dst = cift(tmp_path, eski, yeni)
    ce = eski["merkez"]
    alan_yaz(src / "40", "U", np.stack([1 + ce[:, 0], ce[:, 1], -ce[:, 2]], axis=1))
    for ad in ("k", "p", "alphat"):
        alan_yaz(src / "40", ad, np.round(1 + ce[:, 0] + 2 * ce[:, 1] + rng.random(72), 5))
    alan_yaz(dst / "0", "U", (0, 0, 0), sinif="volVectorField", sinir=_U_SINIR)
    alan_yaz(dst / "0", "k", 0.0, sinir=_K_SINIR)
    alan_yaz(dst / "0", "p", 0.0, sinir=_P_SINIR)
    alan_yaz(dst / "0", "alphat", 0.0, sinir=_ALPHAT_SINIR)
    once = {ad: (dst / "0" / ad).read_text(encoding="latin-1") for ad in ("U", "k", "p", "alphat")}
    r = aktar(src, "40", dst)
    assert r["atlanan"] == []
    yamalar = {ad: (bas, n) for ad, _t, bas, n in yeni["patches"]}

    def sahip_degerleri(ad, yama):
        bas, n = yamalar[yama]
        return ic_oku(dst / "0" / ad)[yeni["owner"][bas:bas + n]]

    # U: fixedValue ve noSlip aynen; inletOutlet -> inletValue aynen, value güncel
    assert "type            fixedValue;\n        value           uniform (12.5 0 0);" in yama_metni(dst / "0/U", "inlet")
    assert yama_metni(dst / "0/U", "walls").strip() == "type            noSlip;"
    cikis = yama_metni(dst / "0/U", "outlet")
    assert "type            inletOutlet;" in cikis and "inletValue      uniform (0 0 0);" in cikis
    v = yama_degeri(dst / "0/U", "outlet")
    assert v.shape == (yamalar["outlet"][1], 3) and np.array_equal(v, sahip_degerleri("U", "outlet"))
    assert next(a for a in r["alanlar"] if a["ad"] == "U")["sinir_guncellenen"] == ["outlet"]
    # k: #include, kod bloğu ve düzenli ifadeli yama aynen; calculated ve duvar işlevi güncel
    k = (dst / "0/k").read_text(encoding="latin-1")
    for parca in ('#include "ortak/girisKosullari"', "operator==(scalarField(patch().size(), 0.1));\n        #};",
                  "type            codedFixedValue;\n        value           uniform 0.1;",
                  '"(walls|duvar.*)"\n    {\n        type            kqRWallFunction;\n        value           uniform 7;'):
        assert parca in k and parca in once["k"]
    for yama in ("outlet", "walls"):
        v = yama_degeri(dst / "0/k", yama)
        assert v.shape == (yamalar[yama][1], 1) and np.array_equal(v, sahip_degerleri("k", yama))
    # p: değeri olan zeroGradient güncel; totalPressure ve uniformFixedValue (iç içe sözlük) aynen
    assert np.array_equal(yama_degeri(dst / "0/p", "inlet"), sahip_degerleri("p", "inlet"))
    p = (dst / "0/p").read_text(encoding="latin-1")
    for parca in ("p0              uniform 101325;\n        value           uniform 101325;",
                  "values          ((0 1) (1 2));\n        }\n        value           uniform 1;"):
        assert parca in p
    # alphat: bilinmeyen tür aynen; compressible::alphatWallFunction güncel, Prt korunur
    a = (dst / "0/alphat").read_text(encoding="latin-1")
    assert "type            bilinmeyenOzelTur;\n        value           uniform 3;" in a
    assert "Prt             0.85;" in yama_metni(dst / "0/alphat", "walls")
    assert np.array_equal(yama_degeri(dst / "0/alphat", "walls"), sahip_degerleri("alphat", "walls"))
    assert next(x for x in r["alanlar"] if x["ad"] == "alphat")["sinir_guncellenen"] == ["inlet", "walls"]
    # başlık ve dimensions korunur
    for ad in once:
        yeni_metin = (dst / "0" / ad).read_text(encoding="latin-1")
        bas = once[ad][:once[ad].index("internalField")]
        assert yeni_metin.startswith(bas) and yeni_metin.rstrip().endswith("//")


# ---------------------------------------------------------------------------------------------------------------
# (7) Şablonu olmayan / aktarılmayan alanlar
# ---------------------------------------------------------------------------------------------------------------

def test_sablonsuz_ve_alan_olmayan_dosyalar_atlanir(tmp_path):
    xs = dogrusal(3, 0, 1)
    ag = hex_ag(xs, xs, xs)
    src, dst = cift(tmp_path, ag, ag)
    T = np.arange(27.0)
    z = src / "20"
    alan_yaz(z, "T", T)
    alan_yaz(z, "rho", T + 1)                                       # hedefte şablon yok
    alan_yaz(z, "UMean", np.zeros((27, 3)))
    alan_yaz(z, "TPrime2Mean", T)
    alan_yaz(z, "phi", np.zeros(54), sinif="surfaceScalarField")
    alan_yaz(z, "kisa", np.arange(20.0))                            # uzunluk != hücre sayısı
    alan_yaz(z, "sabit", 4.5)                                       # uniform kaynak
    (z / "notlar.txt").write_text("alan değil")
    (z / "uniform").mkdir()
    (z / "uniform" / "time").write_text("FoamFile { class dictionary; }")
    (z / "lagrangian" / "bulut").mkdir(parents=True)
    alan_yaz(z / "lagrangian" / "bulut", "d", T)
    for ad in ("T", "kisa", "sabit", "nut", "UMean", "TPrime2Mean"):
        alan_yaz(dst / "0", ad, (0, 0, 0) if ad == "UMean" else 0.0, sinif="volVectorField" if ad == "UMean" else None)
    r = aktar(src, "20", dst)
    assert sorted(a["ad"] for a in r["alanlar"]) == ["T", "sabit"]
    neden = {a["ad"]: a["neden"] for a in r["atlanan"]}
    assert neden["rho"] == "hedefte şablon yok"
    assert "surfaceScalarField" in neden["phi"]
    assert "ortalama" in neden["UMean"] and "ortalama" in neden["TPrime2Mean"]
    assert "uzunluk" in neden["kisa"]
    assert "notlar.txt" in neden and "d" not in neden and "time" not in neden
    assert not (dst / "0/rho").exists() and not (dst / "0/phi").exists()
    assert "uniform 0" in (dst / "0/kisa").read_text() and "uniform (0 0 0)" in (dst / "0/UMean").read_text()
    assert np.array_equal(ic_oku(dst / "0/sabit")[:, 0], np.full(27, 4.5))
    assert "nut" in r["aktarilmayan_hedef"] and "T" not in r["aktarilmayan_hedef"]


def test_alan_yoksa_hata(tmp_path):
    xs = dogrusal(2, 0, 1)
    ag = hex_ag(xs, xs, xs)
    src, dst = cift(tmp_path, ag, ag)
    alan_yaz(src / "5", "phi", np.zeros(12), sinif="surfaceScalarField")
    alan_yaz(dst / "0", "T", 0.0)
    with pytest.raises(AktarimHatasi, match="hacim alanı yok"):
        aktar(src, "5", dst)


# ---------------------------------------------------------------------------------------------------------------
# (8) İkili kaynak
# ---------------------------------------------------------------------------------------------------------------

def test_ikili_kaynak_ag_ve_alan(tmp_path):
    rng = np.random.default_rng(4)
    xs, ys, zs = dogrusal(5, 0, 1), dogrusal(4, 0, 1), dogrusal(3, 0, 1)
    pa, pb = rng.permutation(60), rng.permutation(60)
    eski, yeni = hex_ag(xs, ys, zs, pa), hex_ag(xs, ys, zs, pb)
    src, dst = cift(tmp_path, eski, yeni, ikili=True)
    T = rng.random(60) * 1000
    U = rng.normal(size=(60, 3))
    # ikili veri içinde ';', '}', ')' baytları bulunabilir: tarayıcı boyutla atlamalı
    T[:4] = np.frombuffer(b";};){(;}" * 4, "<f8")
    alan_yaz(src / "0.5", "T", T, ikili=True)
    ikili_sinir = (b"    inlet\n    {\n        type            calculated;\n        value           nonuniform "
                   b"List<vector> \n12\n(" + np.arange(36, dtype="<f8").tobytes() + b");\n    }\n")
    veri = alan_yaz(src / "0.5", "U", U, ikili=True)
    (src / "0.5/U").write_bytes(veri.replace(b"boundaryField\n{\n", b"boundaryField\n{\n" + ikili_sinir, 1))
    alan_yaz(dst / "0", "T", 0.0)
    alan_yaz(dst / "0", "U", (0, 0, 0), sinif="volVectorField")
    r = aktar(src, "0.5", dst)
    assert r["atlanan"] == [] and r["n_kopya"] == 60
    ters_a = np.empty(60, int)
    ters_a[pa] = np.arange(60)
    for ad, f in (("T", T[:, None]), ("U", U)):
        beklenen = np.empty_like(f)
        beklenen[pb[ters_a]] = f
        np.testing.assert_allclose(ic_oku(dst / "0" / ad), beklenen, rtol=1e-9, atol=0)
    sinif, okunan = aa.alan_oku(src / "0.5/U")
    assert sinif == "volVectorField" and np.array_equal(okunan, U)


def test_ikili_sablon_asciiye_cevrilir(tmp_path):
    xs = dogrusal(2, 0, 1)
    ag = hex_ag(xs, xs, xs)
    src, dst = cift(tmp_path, ag, ag)
    T = np.arange(8.0) + 0.25
    alan_yaz(src / "1", "T", T)
    sinir = (b"    inlet\n    {\n        type            fixedValue;\n        value           nonuniform "
             b"List<scalar> \n4\n(" + np.array([1.5, 2.5, 3.5, 4.5], "<f8").tobytes()
             + b");\n    }\n    outlet\n    {\n        type            zeroGradient;\n    }\n"
               b"    walls\n    {\n        type            zeroGradient;\n    }\n")
    veri = alan_yaz(dst / "0", "T", np.zeros(8), ikili=True, sinir="")
    (dst / "0/T").write_bytes(veri.replace(b"boundaryField\n{\n", b"boundaryField\n{\n" + sinir, 1))
    r = aktar(src, "1", dst)
    assert r["atlanan"] == []
    metin = (dst / "0/T").read_text(encoding="ascii")          # artık saf ASCII
    assert re.search(r"format\s+ascii;", metin) and "binary" not in metin
    assert np.array_equal(ic_oku(dst / "0/T")[:, 0], T)
    assert np.array_equal(yama_degeri(dst / "0/T", "inlet")[:, 0], [1.5, 2.5, 3.5, 4.5])
    assert aa.alan_oku(dst / "0/T")[0] == "volScalarField"


# ---------------------------------------------------------------------------------------------------------------
# (9) Bozuk alan dosyası, iptal
# ---------------------------------------------------------------------------------------------------------------

def test_bozuk_alan_atlanir_sablon_korunur(tmp_path):
    xs = dogrusal(3, 0, 1)
    ag = hex_ag(xs, xs, xs)
    src, dst = cift(tmp_path, ag, ag)
    T = np.arange(27.0)
    veri = alan_yaz(src / "9", "kesik", T)
    (src / "9/kesik").write_bytes(veri[:veri.index(b"\n13\n")])                  # liste ortasında kesik
    alan_yaz(src / "9", "cop", T)
    (src / "9/cop").write_bytes((src / "9/cop").read_bytes().replace(b"\n13\n", b"\nabc\n"))
    veri = alan_yaz(src / "9", "ikili_kesik", T, ikili=True)
    (src / "9/ikili_kesik").write_bytes(veri[:veri.index(b"(") + 50] + veri[-200:])
    alan_yaz(src / "9", "sinif_farkli", T)
    alan_yaz(src / "9", "sablon_bozuk", T)
    alan_yaz(src / "9", "T", T)
    adlar = ("kesik", "cop", "ikili_kesik", "sablon_bozuk", "T")
    for ad in adlar:
        alan_yaz(dst / "0", ad, 300.0)
    alan_yaz(dst / "0", "sinif_farkli", (0, 0, 0), sinif="volVectorField")
    bozuk = (dst / "0/sablon_bozuk").read_bytes().replace(b"    walls\n    {", b"    walls\n    ", 1)
    (dst / "0/sablon_bozuk").write_bytes(bozuk)
    once = {p.name: p.read_bytes() for p in (dst / "0").iterdir()}
    uyarilar = []
    r = aktar(src, "9", dst, log=uyarilar.append)
    assert [a["ad"] for a in r["alanlar"]] == ["T"]
    assert sorted(a["ad"] for a in r["atlanan"]) == sorted(set(adlar) - {"T"} | {"sinif_farkli"})
    assert all(a["neden"] for a in r["atlanan"])
    for ad in once:
        if ad != "T":
            assert (dst / "0" / ad).read_bytes() == once[ad], ad
    assert np.array_equal(ic_oku(dst / "0/T")[:, 0], T)
    assert sorted(p.name for p in (dst / "0").iterdir()) == sorted(once)       # geçici dosya kalmadı
    assert sum(m.startswith("UYARI") for m in uyarilar) == 5 == len(r["uyarilar"])


def test_iptal(tmp_path):
    xs = dogrusal(3, 0, 1)
    ag = hex_ag(xs, xs, xs)
    src, dst = cift(tmp_path, ag, ag)
    for ad in ("A", "B", "C"):
        alan_yaz(src / "1", ad, np.arange(27.0))
        alan_yaz(dst / "0", ad, 0.0)
    olay = threading.Event()
    olay.set()
    with pytest.raises(AktarimHatasi, match="^iptal$"):
        aktar(src, "1", dst, cancel=olay)
    assert "uniform 0" in (dst / "0/A").read_text()
    olay.clear()

    def log(m):                         # ilk alan yazılınca iptal iste
        if m.strip().startswith("A:"):
            olay.set()

    with pytest.raises(AktarimHatasi, match="^iptal$"):
        aktar(src, "1", dst, cancel=olay, log=log)
    assert "nonuniform" in (dst / "0/A").read_text() and "uniform 0" in (dst / "0/B").read_text()
    assert not (dst / "alan_aktarim.json").exists()


def test_k_parametresi_ve_son_zaman(tmp_path):
    eski = hex_ag(dogrusal(4, 0, 1), dogrusal(2, 0, 1), dogrusal(1, 0, 1))
    yeni = hex_ag(dogrusal(7, 0, 1), dogrusal(2, 0, 1), dogrusal(1, 0, 1))
    src, dst = cift(tmp_path, eski, yeni)
    T = eski["merkez"][:, 0] * 10
    alan_yaz(src / "0", "T", 0.0)
    alan_yaz(src / "30", "T", T)
    alan_yaz(src / "200", "T", T + 1)
    alan_yaz(dst / "0", "T", 0.0)
    r = aktar(src, None, dst, k=1)                       # k=1: en yakın hücre değeri; None: en son zaman
    assert r["kaynak_zaman"] == "200" and r["k"] == 1
    g = ic_oku(dst / "0/T")[:, 0]
    assert set(np.round(g, 9)) <= set(np.round(T + 1, 9))
    r = aktar(src, "30", dst, k=500)                     # k eski hücre sayısıyla sınırlanır
    assert r["k"] == 8 and r["n_enterpolasyon"] == 14
    g = ic_oku(dst / "0/T")[:, 0]
    assert g.min() >= T.min() and g.max() <= T.max()


# ---------------------------------------------------------------------------------------------------------------
# (10) Başarım
# ---------------------------------------------------------------------------------------------------------------

def test_basarim_200bin_hucre(tmp_path):
    rng = np.random.default_rng(0)
    ys, zs = dogrusal(50, 0, 0.5), dogrusal(40, 0, 0.4)
    eski = hex_ag(dogrusal(100, 0, 1), ys, zs, rng.permutation(200_000))
    # x < 0.5 aynı (kopya), x > 0.5 yeniden bölünmüş (enterpolasyon)
    yeni = hex_ag(np.concatenate([dogrusal(50, 0, 0.5), dogrusal(55, 0.5, 1)[1:]]), ys, zs,
                  rng.permutation(210_000))
    src, dst = cift(tmp_path, eski, yeni, ikili=True)
    ce = eski["merkez"]
    T = 300 + 100 * ce[:, 0] + 50 * ce[:, 1]
    alan_yaz(src / "1000", "T", T)
    alan_yaz(src / "1000", "U", np.stack([ce[:, 0], ce[:, 1], ce[:, 2]], axis=1), ikili=True)
    alan_yaz(dst / "0", "T", 300.0)
    alan_yaz(dst / "0", "U", (0, 0, 0), sinif="volVectorField", sinir=_U_SINIR)
    t0 = time.perf_counter()
    r = aktar(src, "1000", dst)
    sure = time.perf_counter() - t0
    assert r["n_kopya"] == 100_000 and r["n_enterpolasyon"] == 110_000 and r["n_disarida"] == 0
    assert len(r["alanlar"]) == 2 and r["atlanan"] == []
    assert sure < 20.0, f"aktarım {sure:.1f} s sürdü"
    g = ic_oku(dst / "0/T")[:, 0]
    cy = yeni["merkez"]
    assert np.abs(g - (300 + 100 * cy[:, 0] + 50 * cy[:, 1])).max() < 1.0


# ---------------------------------------------------------------------------------------------------------------
# (11) Gerçek OpenFOAM (v1912 simpleFoam) ile doğrulamada bulunan hatalar
# ---------------------------------------------------------------------------------------------------------------

_MAKRO_SINIR = ("    inlet\n    {\n        type            fixedValue;\n        value           $internalField;\n    }\n"
                "    outlet\n    {\n        type            inletOutlet;\n        inletValue      ${internalField};\n"
                "        value           $internalField;\n    }\n"
                "    walls\n    {\n        type            kqRWallFunction;\n        value           $:internalField;\n"
                "    }\n")


def test_sablondaki_internalField_makrosu_acilir(tmp_path):
    """Şablonda `$internalField` kalırsa internalField hücre listesine dönüşünce makro yamaya hücre sayısı
    uzunluğunda liste taşır; simpleFoam dosyayı okurken durur.  Makro şablonun özgün değeriyle açılmalı."""
    eski = hex_ag(dogrusal(4, 0, 1), dogrusal(2, 0, 1), dogrusal(2, 0, 1))
    yeni = hex_ag(dogrusal(6, 0, 1), dogrusal(2, 0, 1), dogrusal(2, 0, 1))
    src, dst = cift(tmp_path, eski, yeni)
    alan_yaz(src / "50", "k", 1 + eski["merkez"][:, 0])
    alan_yaz(dst / "0", "k", 0.375, sinir=_MAKRO_SINIR)
    r = aktar(src, "50", dst)
    assert r["atlanan"] == [] and r["alanlar"][0]["sinir_guncellenen"] == ["outlet", "walls"]
    metin = (dst / "0/k").read_text(encoding="latin-1")
    assert "$" not in metin
    assert re.search(r"type\s+fixedValue;\s+value\s+uniform 0\.375;", yama_metni(dst / "0/k", "inlet"))
    assert re.search(r"inletValue\s+uniform 0\.375;", yama_metni(dst / "0/k", "outlet"))
    bas, n = {ad: (b, m) for ad, _t, b, m in yeni["patches"]}["outlet"]
    np.testing.assert_allclose(yama_degeri(dst / "0/k", "outlet"), ic_oku(dst / "0/k")[yeni["owner"][bas:bas + n]])
    assert len(yama_degeri(dst / "0/k", "walls")) == {ad: m for ad, _t, _b, m in yeni["patches"]}["walls"]
    # başka makrolar ve benzer adlar olduğu gibi kalır
    alan_yaz(dst / "0", "k", 0.375, sinir=_MAKRO_SINIR.replace("${internalField}", "$internalFieldX")
             .replace("fixedValue;\n        value           $internalField;",
                      "fixedValue;\n        value           $kGiris;"))
    aktar(src, "50", dst)
    metin = (dst / "0/k").read_text(encoding="latin-1")
    assert "$internalFieldX;" in metin and "$kGiris;" in metin and metin.count("$") == 2


def test_birlestirilmemis_paralel_sonuc_uyarisi(tmp_path):
    """Kök dizinde yalnız 0/, sonuç processor*/ altında: "son" seçimi başlangıç alanını aktarır; uyarı verilmeli."""
    eski = hex_ag(dogrusal(4, 0, 1), dogrusal(2, 0, 1), dogrusal(1, 0, 1))
    yeni = hex_ag(dogrusal(5, 0, 1), dogrusal(2, 0, 1), dogrusal(1, 0, 1))
    src, dst = cift(tmp_path, eski, yeni)
    alan_yaz(src / "0", "T", 0.0)
    alan_yaz(dst / "0", "T", 0.0)
    for i in range(2):
        (src / f"processor{i}" / "0").mkdir(parents=True)
        (src / f"processor{i}" / "constant").mkdir()
    r = aktar(src, None, dst)
    assert r["kaynak_zaman"] == "0" and r["uyarilar"] == []        # işlemci klasörlerinde yeni zaman yok
    (src / "processor0" / "120").mkdir()
    (src / "processor1" / "309").mkdir()
    r = aktar(src, None, dst)
    assert r["kaynak_zaman"] == "0" and len(r["uyarilar"]) == 1
    assert "processor" in r["uyarilar"][0] and "309" in r["uyarilar"][0]
    alan_yaz(src / "309", "T", 1.0)                                # birleştirilmiş sonuç: uyarı yok
    r = aktar(src, None, dst)
    assert r["kaynak_zaman"] == "309" and r["uyarilar"] == []


# ---------------------------------------------------------------------------------------------------------------
# Geometri takibi: kaynak noktası taşınan geometriyle (delik, duvar) birlikte ötelenir
# ---------------------------------------------------------------------------------------------------------------

def yama_ayir(ag, ad, tur, secici):
    """`walls` yamasının `secici(yüz merkezleri)` ile seçilen yüzlerini sona, yeni bir yamaya taşır."""
    ag = dict(ag)
    (w_ad, w_tur, bas, n), = [p for p in ag["patches"] if p[0] == "walls"]
    assert ag["patches"][-1][0] == "walls"
    yuz = ag["faces"][bas:bas + n]
    sec = secici(ag["points"][yuz].mean(axis=1))
    sira = np.concatenate([np.flatnonzero(~sec), np.flatnonzero(sec)])
    ag["faces"] = np.concatenate([ag["faces"][:bas], yuz[sira]])
    ag["owner"] = np.concatenate([ag["owner"][:bas], ag["owner"][bas:bas + n][sira]])
    k = int(sec.sum())
    assert 0 < k < n
    ag["patches"] = ag["patches"][:-1] + [(w_ad, w_tur, bas, n - k), (ad, tur, bas + n - k, k)]
    return ag


_JET_SINIR = ("    jet\n    {\n        type            zeroGradient;\n    }\n")


def _jet_plaka(xc, ny, jet=True):
    """4 x 1 x 1 kutu; y = 0 duvarında merkezi (xc, 0.5) olan 0.6 x 0.6 kare `jet` yaması (delik)."""
    ag = hex_ag(dogrusal(40, 0, 4), dogrusal(ny, 0, 1), dogrusal(10, 0, 1))
    if jet:
        ag = yama_ayir(ag, "jet", "patch", lambda c: (c[:, 1] < 1e-9) & (np.abs(c[:, 0] - xc) < 0.3)
                       & (np.abs(c[:, 2] - 0.5) < 0.3))
    return ag


def _jet_alani(c, xc):
    """Deliğe göre konumun işlevi olan alan (delikten çıkan iz)."""
    return np.exp(-((c[:, 0] - xc) ** 2 + (c[:, 2] - 0.5) ** 2) / 0.3 ** 2) * np.exp(-c[:, 1] / 0.5)


def _jet_cifti(tmp_path, jet=True):
    eski, yeni = _jet_plaka(1.0, 10, jet), _jet_plaka(1.6, 13, jet)
    src, dst = cift(tmp_path, eski, yeni)
    ek = _varsayilan_sinir(1) + (_JET_SINIR if jet else "")
    alan_yaz(src / "100", "T", _jet_alani(eski["merkez"], 1.0), sinir=ek)
    alan_yaz(src / "100", "U", np.stack([_jet_alani(eski["merkez"], 1.0)] * 3, axis=1),
             sinir=_varsayilan_sinir(3) + (_JET_SINIR if jet else ""))
    return src, dst, yeni, ek


def _jet_kos(src, dst, ek, jet=True, **kw):
    alan_yaz(dst / "0", "T", 0.0, sinir=ek)
    alan_yaz(dst / "0", "U", (0, 0, 0), sinif="volVectorField",
             sinir=_varsayilan_sinir(3) + (_JET_SINIR if jet else ""))
    r = aktar(src, "100", dst, **kw)
    return r, ic_oku(dst / "0/T")[:, 0], ic_oku(dst / "0/U")


def test_geometri_takip_tasinan_delik(tmp_path):
    """Delik (jet yaması) 0.6 ötelendi: deliğe bağlı alan delikle birlikte taşınır."""
    src, dst, yeni, ek = _jet_cifti(tmp_path)
    cy = yeni["merkez"]
    beklenen = _jet_alani(cy, 1.6)
    r0, T0, _U0 = _jet_kos(src, dst, ek, geometri_takip=False)
    gunluk = []
    r1, T1, U1 = _jet_kos(src, dst, ek, log=gunluk.append)                # varsayılan: "auto"
    assert r0["geometri_takip"] is False and r0["tasinan"] == [] and r0["n_tasinan_hucre"] == 0
    assert r1["geometri_takip"] is True and len(r1["tasinan"]) == 1
    t = r1["tasinan"][0]
    assert t["oteleme"] == pytest.approx([0.6, 0, 0], abs=1e-9) and t["n_yuz"] == 36
    assert t["yeni_merkez"] == pytest.approx([1.6, 0, 0.5], abs=1e-9)
    assert t["eski_merkez"] == pytest.approx([1.0, 0, 0.5], abs=1e-9)
    assert t["alan"] == pytest.approx(0.36) and t["etki_yaricapi"] > 0.6
    assert r1["n_tasinan_hucre"] > 0 and r1["n_kopya"] == 0
    assert any("geometri takibi: taşınan bölge" in s for s in gunluk)
    h0 = np.sqrt(np.mean((T0 - beklenen) ** 2))
    h1 = np.sqrt(np.mean((T1 - beklenen) ** 2))
    assert h1 < 0.15 * h0
    yakin = (np.abs(cy[:, 0] - 1.6) < 0.5) & (np.abs(cy[:, 2] - 0.5) < 0.5)
    assert np.abs(T1 - beklenen)[yakin].max() < 0.08 < 0.5 < np.abs(T0 - beklenen)[yakin].max()
    # değerler kaynak aralığının dışına çıkmaz; vektör alanı ötelenir (bileşenler aynı ağırlıklarla), döndürülmez
    assert T1.min() >= 0.0 and T1.max() <= 1.0
    assert np.allclose(U1, np.stack([T1] * 3, axis=1), atol=1e-8)
    # etki yarıçapının dışındaki hücreler takip kapalıyken aldıkları değeri alır
    r2, T2, _U2 = _jet_kos(src, dst, ek, etki=0.5)
    R = r2["tasinan"][0]["etki_yaricapi"]
    assert R < t["etki_yaricapi"]
    uzak = np.hypot(cy[:, 0] - 1.6, cy[:, 2] - 0.5) > R + 0.5
    assert uzak.any() and np.array_equal(T2[uzak], T0[uzak]) and not np.array_equal(T2[~uzak], T0[~uzak])


def test_geometri_takip_normali_boyunca_kayan_duvar(tmp_path):
    """Alt duvar 0.1 yukarı taşındı: yalnız duvar uzaklığına bağlı alan duvar yakınında yeniden üretilir."""
    eski = hex_ag(dogrusal(10, 0, 1), dogrusal(20, 0, 1), dogrusal(10, 0, 1))
    yeni = hex_ag(dogrusal(10, 0, 1), dogrusal(21, 0.1, 1), dogrusal(10, 0, 1))
    src, dst = cift(tmp_path, eski, yeni)

    def profil(eta):
        return np.tanh(eta / 0.1)

    alan_yaz(src / "5", "T", profil(eski["merkez"][:, 1]))
    beklenen = profil(yeni["merkez"][:, 1] - 0.1)
    sonuc = {}
    for takip in (False, "auto"):
        alan_yaz(dst / "0", "T", 0.0)
        r = aktar(src, "5", dst, geometri_takip=takip)
        sonuc[takip] = (r, ic_oku(dst / "0/T")[:, 0])
    r0, T0 = sonuc[False]
    r1, T1 = sonuc["auto"]
    assert r1["geometri_takip"] is True and r1["tasinan"] == [] and r1["n_tasinan_hucre"] == 0
    assert r1["n_duvar_duzeltme"] > 0 and r0["n_duvar_duzeltme"] == 0
    assert np.abs(T1 - beklenen).max() < 0.05
    assert np.abs(T0 - beklenen).max() > 0.4
    # üst duvar yerinde: oradaki hücreler etkilenmez
    ust = yeni["merkez"][:, 1] > 0.85
    assert np.array_equal(T1[ust], T0[ust])


def _halka_sektor(n_teta, n_r, n_z):
    """60 derecelik halka sektör (iç yarıçap 1, dış 1.5): eğri duvarlar kirişlerle üçgenlenir."""
    ag = hex_ag(dogrusal(n_teta, 0, np.pi / 3), dogrusal(n_r, 1.0, 1.5), dogrusal(n_z, 0, 0.5))
    teta, rr = ag["points"][:, 0].copy(), ag["points"][:, 1].copy()
    ag["points"] = np.stack([rr * np.cos(teta), rr * np.sin(teta), ag["points"][:, 2]], axis=1)
    ag["faces"] = ag["faces"][:, ::-1].copy()        # (teta, r, z) sol el üçlüsü: yüz yönelimi çevrilir
    return ag


def test_geometri_takip_ayni_egri_geometri_farkli_ag(tmp_path):
    """Geometri aynı, ağ baştan (farklı çözünürlükte) üretildi: hiçbir şey saptanmaz, sonuç takipsizle aynı."""
    src, dst = cift(tmp_path, _halka_sektor(12, 6, 3), _halka_sektor(17, 8, 4))
    ce = aa.ag_oku(src).merkez
    assert aa.ag_oku(src).hacim.min() > 0
    alan_yaz(src / "9", "T", np.hypot(ce[:, 0], ce[:, 1]) * 10 + ce[:, 2])
    alan_yaz(src / "9", "U", np.stack([ce[:, 1], -ce[:, 0], ce[:, 2]], axis=1))
    cikti = {}
    for takip in (False, "auto", True):
        alan_yaz(dst / "0", "T", 0.0)
        alan_yaz(dst / "0", "U", (0, 0, 0), sinif="volVectorField")
        r = aktar(src, "9", dst, geometri_takip=takip)
        assert r["geometri_takip"] is False and r["tasinan"] == []
        assert r["n_tasinan_hucre"] == 0 and r["n_duvar_duzeltme"] == 0 and r["n_kopya"] == 0
        cikti[takip] = ((dst / "0/T").read_bytes(), (dst / "0/U").read_bytes())
    assert cikti[False] == cikti["auto"] == cikti[True]


def test_geometri_takip_verilen_tasima(tmp_path):
    """Sınırdan saptanamayan öteleme (yama yok) `tasima` ile verilir."""
    src, dst, yeni, ek = _jet_cifti(tmp_path, jet=False)
    cy = yeni["merkez"]
    beklenen = _jet_alani(cy, 1.6)
    r0, T0, _u = _jet_kos(src, dst, ek, jet=False)
    assert r0["geometri_takip"] is False and r0["tasinan"] == []         # otomatik: saptanacak bir şey yok
    tasima = [{"eski_merkez": (1.0, 0, 0.5), "yeni_merkez": (1.6, 0, 0.5), "yaricap": 0.45}]
    r1, T1, _u = _jet_kos(src, dst, ek, jet=False, tasima=tasima)
    assert r1["geometri_takip"] is True and r1["n_tasinan_hucre"] > 0
    t = r1["tasinan"][0]
    assert t["kaynak"] == "verilen" and t["oteleme"] == pytest.approx([0.6, 0, 0])
    assert t["etki_yaricapi"] == pytest.approx(0.45 + 2.0 * 0.9)          # yarıçap + etki x max(2 x yarıçap, |t|)
    assert np.sqrt(np.mean((T1 - beklenen) ** 2)) < 0.25 * np.sqrt(np.mean((T0 - beklenen) ** 2))
    r2, T2, _u = _jet_kos(src, dst, ek, jet=False, tasima=tasima, etki=4.0)
    assert r2["tasinan"][0]["etki_yaricapi"] == pytest.approx(0.45 + 4.0 * 0.9)
    assert (r2["n_tasinan_hucre"] + r2["n_takip_geri_donen"]
            > r1["n_tasinan_hucre"] + r1["n_takip_geri_donen"])
    # takip kapalıyken verilen öteleme kullanılmaz
    r3, T3, _u = _jet_kos(src, dst, ek, jet=False, tasima=tasima, geometri_takip="off")
    assert r3["geometri_takip"] is False and np.array_equal(T3, T0)
    for bozuk in ([{"eski_merkez": (0, 0, 0)}], [{"eski_merkez": (0, 0, 0), "yeni_merkez": (1, 0, 0), "yaricap": 0}]):
        with pytest.raises(AktarimHatasi, match="tasima"):
            _jet_kos(src, dst, ek, jet=False, tasima=bozuk)
    with pytest.raises(AktarimHatasi, match="geometri_takip"):
        _jet_kos(src, dst, ek, jet=False, geometri_takip="belki")
    with pytest.raises(AktarimHatasi, match="etki"):
        _jet_kos(src, dst, ek, jet=False, etki=0)


def test_geometri_takip_kaynak_disarida_kendi_konumuna_doner(tmp_path):
    """Ötelenmiş kaynak noktası eski alanın dışına düşen hücre kendi konumunda örneklenir (eski davranış)."""
    src, dst, yeni, ek = _jet_cifti(tmp_path, jet=False)
    cy = yeni["merkez"]
    r0, T0, _u = _jet_kos(src, dst, ek, jet=False, geometri_takip=False)
    # girişin (x = 0) hemen yanındaki bölge +x yönünde 1.0 "taşınmış": kaynak x - 1.0 < 0 eski alanın dışı
    tasima = [{"eski_merkez": (-0.8, 0.5, 0.5), "yeni_merkez": (0.2, 0.5, 0.5), "yaricap": 0.3}]
    r1, T1, _u = _jet_kos(src, dst, ek, jet=False, tasima=tasima)
    assert r1["n_takip_geri_donen"] > 0 and r1["n_disarida"] == 0
    geri = np.linalg.norm(cy - np.array([0.2, 0.5, 0.5]), axis=1) < 0.3      # w = 1: kaynak x - 1.0 < 0
    assert geri.any() and np.array_equal(T1[geri], T0[geri])
    assert r1["n_tasinan_hucre"] + r1["n_takip_geri_donen"] <= r1["n_enterpolasyon"]
    assert T1.min() >= 0.0 and T1.max() <= 1.0


def test_geometri_takip_rapor_ve_kopya_hucreler(tmp_path):
    """Rapor anahtarları; yerel yeniden ağlamada kopyalanan hücreler takip açıkken de bire bir kopyadır."""
    rng = np.random.default_rng(3)
    eski = _jet_plaka(1.0, 10)
    # x > 2.5 bölgesi aynı ağ (kopya), x < 2.5 bölgesi yeniden ağlandı ve delik 0.6 ötelendi
    yeni = hex_ag(np.concatenate([dogrusal(20, 0, 2.5), dogrusal(15, 2.5, 4)[1:]]), dogrusal(10, 0, 1),
                  dogrusal(10, 0, 1))
    yeni = yama_ayir(yeni, "jet", "patch", lambda c: (c[:, 1] < 1e-9) & (np.abs(c[:, 0] - 1.625) < 0.26)
                     & (np.abs(c[:, 2] - 0.5) < 0.3))
    src, dst = cift(tmp_path, eski, yeni)
    T = np.round(_jet_alani(eski["merkez"], 1.0) + 0.01 * rng.random(eski["n"]), 6)
    ek = _varsayilan_sinir(1) + _JET_SINIR
    alan_yaz(src / "100", "T", T, sinir=ek)
    alan_yaz(dst / "0", "T", 0.0, sinir=ek)
    r = aktar(src, "100", dst)
    for anahtar in ("geometri_takip", "tasinan", "n_tasinan_hucre", "n_duvar_duzeltme", "n_takip_geri_donen"):
        assert anahtar in r
    assert r["geometri_takip"] is True and r["n_kopya"] == 1500 and len(r["tasinan"]) == 1
    assert set(r["tasinan"][0]) >= {"eski_merkez", "yeni_merkez", "oteleme", "n_yuz", "alan", "etki_yaricapi"}
    assert r["tasinan"][0]["oteleme"] == pytest.approx([0.625, 0, 0], abs=1e-9)
    assert r["n_tasinan_hucre"] <= r["n_enterpolasyon"]
    kayit = json.loads((dst / "alan_aktarim.json").read_text(encoding="utf-8"))
    assert kayit["tasinan"] == r["tasinan"] and kayit["geometri_takip"] is True
    g = ic_oku(dst / "0/T")[:, 0]
    for c in np.flatnonzero(yeni["merkez"][:, 0] > 2.5)[::7]:
        e = np.argmin(np.linalg.norm(eski["merkez"] - yeni["merkez"][c], axis=1))
        assert g[c] == T[e]


def _yarik_halka(n_teta, n_r, n_z):
    """Neredeyse tam halka (0 .. 359 derece): iki ucu 1 derecelik ince bir duvar ayırır (uçlar `wall` türünde)."""
    ag = hex_ag(dogrusal(n_teta, 0, np.radians(359)), dogrusal(n_r, 1.0, 1.5), dogrusal(n_z, 0, 0.5))
    teta, rr = ag["points"][:, 0].copy(), ag["points"][:, 1].copy()
    ag["points"] = np.stack([rr * np.cos(teta), rr * np.sin(teta), ag["points"][:, 2]], axis=1)
    ag["faces"] = ag["faces"][:, ::-1].copy()
    ag["patches"] = [(ad, "wall", bas, n) for ad, _tur, bas, n in ag["patches"]]
    return ag


def test_ince_duvarin_ote_yanindan_deger_alinmaz(tmp_path):
    """Hücre boyu duvar kalınlığından büyük: en yakın merkezler duvarın öte yanına uzanır.  duvar_ayir (varsayılan)
    açıkken öte yandaki hücreler enterpolasyona girmez."""
    src, dst = cift(tmp_path, _yarik_halka(20, 3, 2), _yarik_halka(27, 4, 2))
    ce, cy = aa.ag_oku(src).merkez, aa.ag_oku(dst).merkez

    def aci(c):
        return np.degrees(np.arctan2(c[:, 1], c[:, 0])) % 360.0

    alan_yaz(src / "1", "T", aci(ce))                     # duvarın bir yanında ~0, öte yanında ~359
    sonuc = {}
    for ayir in (False, True):
        alan_yaz(dst / "0", "T", 0.0)
        r = aktar(src, "1", dst, duvar_ayir=ayir)
        sonuc[ayir] = (r, ic_oku(dst / "0/T")[:, 0])
    (r0, T0), (r1, T1) = sonuc[False], sonuc[True]
    assert r0["n_duvar_ayrilan"] == 0 and r1["n_duvar_ayrilan"] > 0
    assert r1["geometri_takip"] is False                 # geometri değişmedi
    uc = (aci(cy) < 20) | (aci(cy) > 330)
    assert np.abs(T0 - aci(cy))[uc].max() > 15           # öte yandan sızan değer (ölçülen: 19.6 derece)
    assert np.abs(T1 - aci(cy))[uc].max() < 4            # yalnız kendi yanından (ölçülen: 2.6 derece)
    assert np.abs(T1 - aci(cy)).max() < 4
    assert np.array_equal(T1[~uc & (np.abs(aci(cy) - 180) < 100)], T0[~uc & (np.abs(aci(cy) - 180) < 100)])
    assert T1.min() >= aci(ce).min() and T1.max() <= aci(ce).max()
