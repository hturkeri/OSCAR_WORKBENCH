"""pmyerel: polyMesh okuma / yazma, N bölge birleştirme, denetim (sentetik ağlar; polyMesher gerekmez)."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pmyerel import birlestir as B, denetim as D, polymesh as P  # noqa: E402
from yerel_yardimci import ag_bol, kutu_agi  # noqa: E402


def x_bolgesi(M, sinirlar):
    _, C = D.hucre_geometrisi(M)
    return np.searchsorted(np.asarray(sinirlar, float), C[:, 0]).astype(np.int64)


def kanonik_yuzler(M):
    """Numaralamadan bağımsız karşılaştırma: her yüzün köşe koordinat kümesi + sahip / komşu hücre merkezleri."""
    _, C = D.hucre_geometrisi(M)
    S, Cf, A = D.yuz_geometrisi(M)
    ic = np.round(np.hstack([Cf[:M.n_ic], np.sort(np.stack([C[M.sahip[:M.n_ic]], C[M.komsu]], 1), axis=1).reshape(-1, 6)]), 9)
    return {tuple(r) for r in ic.tolist()}


@pytest.mark.parametrize("bicim", ["binary", "ascii"])
def test_yaz_oku_gidis_donus(tmp_path, bicim):
    M = kutu_agi(5, 4, 3)
    P.yaz(tmp_path, M, bicim=bicim)
    N = P.oku(tmp_path)
    assert N.bicim == bicim
    assert np.array_equal(N.noktalar, M.noktalar)          # bit aynı (ASCII: repr ile kayıpsız)
    assert np.array_equal(N.yuz_bas, M.yuz_bas) and np.array_equal(N.yuz_nokta, M.yuz_nokta)
    assert np.array_equal(N.sahip, M.sahip) and np.array_equal(N.komsu, M.komsu)
    assert [(y.ad, y.tip, y.bas, y.n, y.ek) for y in N.yamalar] == [(y.ad, y.tip, y.bas, y.n, y.ek) for y in M.yamalar]
    assert N.n_hucre == M.n_hucre == 60


def test_sentetik_ag_gecerli():
    r = D.denetle(kutu_agi(4, 3, 2))
    assert r["gecerli"], r["hatalar"]
    assert abs(r["sayilar"]["hacim_toplam"] - 24.0) < 1e-12
    assert r["sayilar"]["cyclic_per1_per2_sapma"] < 1e-12


@pytest.mark.parametrize("sinirlar", [[2.0], [2.0, 4.0], [1.0, 3.0, 5.0]])
def test_bol_birlestir_ayni_ag(sinirlar):
    M = kutu_agi(6, 3, 2, boy=(6.0, 3.0, 2.0))
    bolgeler = ag_bol(M, x_bolgesi(M, sinirlar))
    assert len(bolgeler) == len(sinirlar) + 1
    for b in bolgeler:
        assert D.denetle(b)["gecerli"]
    ar = [B.Arayuz(f"arayuz_{i + 1}", i, i + 1) for i in range(len(sinirlar))]
    N, bilgi = B.birlestir(bolgeler, ar)
    r = D.denetle(N)
    assert r["gecerli"], r["hatalar"]
    assert (N.n_hucre, N.n_yuz, N.n_ic, N.n_nokta) == (M.n_hucre, M.n_yuz, M.n_ic, M.n_nokta)
    assert kanonik_yuzler(N) == kanonik_yuzler(M)
    # yama sırası ilk görülme sırasıdır (sözleşme bölüm 4); içerik aynı olmalı
    assert sorted((y.ad, y.tip, y.n, sorted(y.ek.items())) for y in N.yamalar) == sorted((y.ad, y.tip, y.n, sorted(y.ek.items())) for y in M.yamalar)
    assert all(a["sirali"] for a in bilgi["arayuzler"])
    assert bilgi["hucre_ofsetleri"][0] == 0 and sum(bilgi["hucre_sayilari"]) == M.n_hucre
    assert abs(r["sayilar"]["hacim_toplam"] - 36.0) < 1e-12


def test_birlestirme_sirasi_serbest():
    """Tasarım bölgesi sona alınabilir: sıra [b1, b3, b2]; arayüz sahipliği düşük sıralı bölgede."""
    M = kutu_agi(6, 3, 2, boy=(6.0, 3.0, 2.0))
    b1, b2, b3 = ag_bol(M, x_bolgesi(M, [2.0, 4.0]))
    N, bilgi = B.birlestir([b1, b3, b2], [B.Arayuz("arayuz_1", 0, 2), B.Arayuz("arayuz_2", 2, 1)])
    r = D.denetle(N)
    assert r["gecerli"], r["hatalar"]
    assert kanonik_yuzler(N) == kanonik_yuzler(M)
    assert bilgi["hucre_ofsetleri"] == [0, b1.n_hucre, b1.n_hucre + b3.n_hucre]
    # korunan bölgelerin hücre merkezleri bölge ağındakiyle aynı
    _, CN = D.hucre_geometrisi(N)
    _, C3 = D.hucre_geometrisi(b3)
    assert np.allclose(CN[b1.n_hucre:b1.n_hucre + b3.n_hucre], C3, atol=1e-13)


def test_arayuz_yuz_sirasi_karisik():
    """i. yüz = i. yüz kuralı tutmasa da nokta kümesinden eşlenir."""
    M = kutu_agi(4, 3, 2)
    b1, b2 = ag_bol(M, x_bolgesi(M, [2.0]))
    y = b2.yama("arayuz_1")
    perm = np.arange(b2.n_yuz)
    perm[y.bas:y.bas + y.n] = y.bas + np.arange(y.n)[::-1]
    b2.yuz_bas, b2.yuz_nokta = P.satir_sec(b2.yuz_bas, b2.yuz_nokta, perm)
    b2.sahip = b2.sahip[perm]
    N, bilgi = B.birlestir([b1, b2], [B.Arayuz("arayuz_1", 0, 1)])
    assert bilgi["arayuzler"][0]["sirali"] is False
    assert D.denetle(N)["gecerli"]
    assert kanonik_yuzler(N) == kanonik_yuzler(M)


def test_bit_ayni_olmayan_arayuz_reddedilir():
    M = kutu_agi(4, 3, 2)
    b1, b2 = ag_bol(M, x_bolgesi(M, [2.0]))
    y = b2.yama("arayuz_1")
    v = b2.yuz_nokta[b2.yuz_bas[y.bas]]
    b2.noktalar[v, 1] = np.nextafter(b2.noktalar[v, 1], 1e9)   # tek bit
    with pytest.raises(B.BirlestirmeHatasi, match="bit-aynı"):
        B.birlestir([b1, b2], [B.Arayuz("arayuz_1", 0, 1)])


def test_uyumsuz_arayuz_yuzleri_reddedilir():
    M = kutu_agi(4, 3, 2)
    b1, b2 = ag_bol(M, x_bolgesi(M, [2.0]))
    y = b2.yama("arayuz_1")
    a, b = b2.yuz_bas[y.bas], b2.yuz_bas[y.bas + 1]
    c = b2.yuz_bas[y.bas + 2]
    b2.yuz_nokta[a], b2.yuz_nokta[b + (c - b) - 1] = b2.yuz_nokta[b + (c - b) - 1], b2.yuz_nokta[a]   # iki yüz arasında köşe değiş tokuşu
    with pytest.raises(B.BirlestirmeHatasi):
        B.birlestir([b1, b2], [B.Arayuz("arayuz_1", 0, 1)])


def test_cyclic_yarilari_ayri_bolgelerde_reddedilir():
    M = kutu_agi(4, 4, 2, boy=(4.0, 4.0, 2.0))
    _, C = D.hucre_geometrisi(M)
    bolgeler = ag_bol(M, (C[:, 1] > 2.0).astype(np.int64))   # y'ye dik kesim: per1 bir bölgede, per2 diğerinde
    with pytest.raises(B.BirlestirmeHatasi, match="cyclic"):
        B.birlestir(bolgeler, [B.Arayuz("arayuz_1", 0, 1)])


def test_cyclic_korunur_ve_denetlenir():
    M = kutu_agi(6, 3, 2, boy=(6.0, 3.0, 2.0))
    bolgeler = ag_bol(M, x_bolgesi(M, [3.0]))
    N, _ = B.birlestir(bolgeler, [B.Arayuz("arayuz_1", 0, 1)])
    p1, p2 = N.yama("per1"), N.yama("per2")
    assert p1.tip == p2.tip == "cyclic" and p1.ek["neighbourPatch"] == "per2" and p1.ek["transform"] == "translational"
    assert p1.n == p2.n == 12
    r = D.denetle(N)
    assert r["gecerli"] and r["sayilar"]["cyclic_per1_per2_sapma"] < 1e-12
    # per2 yüz sırasını boz: i. yüz eşleşmesi kaybolur -> denetim yakalar
    perm = np.arange(N.n_yuz)
    perm[p2.bas:p2.bas + p2.n] = p2.bas + np.roll(np.arange(p2.n), 1)
    N.yuz_bas, N.yuz_nokta = P.satir_sec(N.yuz_bas, N.yuz_nokta, perm)
    N.sahip = N.sahip[perm]
    r = D.denetle(N)
    assert not r["gecerli"] and any("cyclic" in h for h in r["hatalar"])


def test_denetim_hatalari_yakalar():
    M = kutu_agi(3, 3, 2)
    N = P.PolyMesh(M.noktalar, M.yuz_bas, M.yuz_nokta.copy(), M.sahip.copy(), M.komsu.copy(), M.yamalar, M.n_hucre)
    N.sahip[0], N.komsu[0] = N.komsu[0], N.sahip[0]
    r = D.denetle(N)
    assert not r["gecerli"] and any("owner < neighbour" in h for h in r["hatalar"])
    N = P.PolyMesh(M.noktalar, M.yuz_bas[:-1].copy(), M.yuz_nokta[:-4].copy(), M.sahip[:-1].copy(), M.komsu, M.yamalar, M.n_hucre)
    r = D.denetle(N)   # bir sınır yüzü eksik: açık hücre + yama aralığı
    assert not r["gecerli"]
    assert any("kapalı olmayan" in h or "kenarı" in h for h in r["hatalar"]) and any("yama" in h for h in r["hatalar"])


def test_hucre_eslesme_ve_bolge_dosyalari(tmp_path):
    M = kutu_agi(3, 2, 2)
    P.yaz(tmp_path, M)
    pm = tmp_path / "constant" / "polyMesh"
    e = np.array([0, 1, 2, -1, -1, 5, 6, 7, 8, 9, 10, 11], np.int64)
    for ikili in (True, False):
        P.etiket_listesi_yaz(pm / "hucreEslesme", e, nesne="hucreEslesme", ikili=ikili)
        assert np.array_equal(P.etiket_listesi_oku(pm / "hucreEslesme"), e)
    P.hucre_bolgesi_yaz(pm / "cellZones", {"yenidenAglanan": np.flatnonzero(e < 0)})
    t = (pm / "cellZones").read_text()
    assert "yenidenAglanan" in t and "type cellZone;" in t and "\n2\n(\n3\n4\n)" in t
