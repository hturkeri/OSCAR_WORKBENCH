"""N bölge ağını tek OpenFOAM polyMesh'e birleştirir (numpy, vektörel) ve hücre eşlemesini yazar.

Kurallar docs/bolgeli_ag_sozlesmesi.md bölüm 4–5 ile aynıdır:
  * hücre = bölge ofseti + yerel hücre (bölgeler verilen sırayla);
  * arayüz noktaları koordinatın BİT BİT aynı olmasıyla eşlenir (snap / tolerans yok), temsilci düşük sıralı bölgenin noktası;
  * arayüz yüzü iç yüz olur: sahip = düşük sıralı bölgenin hücresi, nokta sırası o tarafınki;
  * iç yüzler (sahip, komşu) üst üçgen sırasında; sınır yamaları ADA göre birleşir (ilk görülme sırası, tip aynı olmalı),
    `type / nFaces / startFace` dışındaki girdiler (cyclic: neighbourPatch, transform, rotationAxis ...) korunur.
Cyclic yamalar: i. yüz eşleşmesi her bölgenin kendi içinde sağlanmıştır; yamalar bölge sırasıyla art arda eklendiğinden
birleşik yamada da korunur. Bunun için bir çiftin iki yarısı aynı bölgelerde bulunmalıdır (denetlenir).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .polymesh import PolyMesh, Yama, satir_sec


class BirlestirmeHatasi(RuntimeError):
    pass


@dataclass
class Arayuz:
    ad: str   # iki bölgede de aynı yama adı
    a: int    # bölge sırası (yazan)
    b: int    # bölge sırası (okuyan)


def _tekil(a: np.ndarray) -> np.ndarray:
    """Sıralı tekil değerler (np.unique büyük dizilerde belirgin yavaş: sırala + komşu karşılaştır)."""
    s = np.sort(a)
    return s[np.concatenate([[True], s[1:] != s[:-1]])] if len(s) else s


def _nokta_anahtari(p: np.ndarray) -> np.ndarray:
    q = np.ascontiguousarray(p + 0.0, dtype="<f8")  # -0.0 -> +0.0
    return q.view(np.dtype((np.void, 24))).ravel()


def _yuz_anahtari(bas, duz, genislik):
    """Her yüzün sıralı nokta kümesi, -1 dolgulu (n, genislik) int64."""
    n = len(bas) - 1
    uz = np.diff(bas)
    out = np.full((n, genislik), -1, np.int64)
    sat = np.repeat(np.arange(n), uz)
    sut = np.arange(len(duz)) - np.repeat(bas[:-1], uz)
    out[sat, sut] = duz
    out.sort(axis=1)
    return out


def birlestir(bolgeler: list, arayuzler: list, *, bicim: str | None = None):
    """bolgeler: PolyMesh listesi (global sıra); arayuzler: Arayuz listesi. Dönüş: (PolyMesh, bilgi)."""
    R = len(bolgeler)
    if R == 0:
        raise BirlestirmeHatasi("bölge yok")
    nP = np.array([m.n_nokta for m in bolgeler], np.int64)
    nC = np.array([m.n_hucre for m in bolgeler], np.int64)
    nFr = np.array([m.n_yuz for m in bolgeler], np.int64)
    pof = np.concatenate([[0], np.cumsum(nP)])
    cof = np.concatenate([[0], np.cumsum(nC)])
    fof = np.concatenate([[0], np.cumsum(nFr)])
    etiket = np.arange(int(pof[-1]), dtype=np.int64)
    arayuz_yamasi = set()
    ciftler = []
    bilgi_ar = []
    for ar in arayuzler:
        a, b = (ar.a, ar.b) if ar.a < ar.b else (ar.b, ar.a)
        if a == b or not (0 <= a < R and 0 <= b < R):
            raise BirlestirmeHatasi(f"arayüz {ar.ad}: bölge sıraları geçersiz ({ar.a}, {ar.b})")
        A, B = bolgeler[a], bolgeler[b]
        try:
            ya, yb = A.yama(ar.ad), B.yama(ar.ad)
        except KeyError:
            raise BirlestirmeHatasi(f"arayüz yaması '{ar.ad}' iki bölgede de bulunmalı") from None
        if ya.n != yb.n:
            raise BirlestirmeHatasi(f"arayüz {ar.ad}: yüz sayıları farklı ({ya.n} / {yb.n})")
        if (a, ar.ad) in arayuz_yamasi or (b, ar.ad) in arayuz_yamasi:
            raise BirlestirmeHatasi(f"arayüz yaması '{ar.ad}' bir bölgede iki kez kullanılıyor")
        arayuz_yamasi.update({(a, ar.ad), (b, ar.ad)})
        ua = _tekil(A.yuz_nokta[A.yuz_bas[ya.bas]:A.yuz_bas[ya.bas + ya.n]])
        ub = _tekil(B.yuz_nokta[B.yuz_bas[yb.bas]:B.yuz_bas[yb.bas + yb.n]])
        ka, kb = _nokta_anahtari(A.noktalar[ua]), _nokta_anahtari(B.noktalar[ub])
        sira = np.argsort(ka, kind="stable")
        ks = ka[sira]
        if len(ks) > 1 and np.any(ks[1:] == ks[:-1]):
            raise BirlestirmeHatasi(f"arayüz {ar.ad}: yazan bölgede aynı koordinatlı iki arayüz noktası")
        yer = np.searchsorted(ks, kb)
        yer_k = np.minimum(yer, len(ks) - 1)
        esit = (ks[yer_k] == kb) if len(ks) else np.zeros(len(kb), bool)
        if len(ua) != len(ub) or not np.all(esit):
            raise BirlestirmeHatasi(
                f"arayüz {ar.ad}: noktalar bit-aynı değil (yazan {len(ua)}, okuyan {len(ub)}, eşleşmeyen {int((~esit).sum())})")
        ga = pof[a] + ua[sira[yer_k]]
        gb = pof[b] + ub
        ciftler.append((ga, gb))
        bilgi_ar.append({"ad": ar.ad, "a": a, "b": b, "yuz": int(ya.n), "ortak_nokta": int(len(ub))})
    # birleşim: temsilci en küçük global numara
    if ciftler:
        ga = np.concatenate([c[0] for c in ciftler])
        gb = np.concatenate([c[1] for c in ciftler])
        while True:
            m = np.minimum(etiket[ga], etiket[gb])
            degisti = np.any(etiket[ga] != m) or np.any(etiket[gb] != m)
            np.minimum.at(etiket, ga, m)
            np.minimum.at(etiket, gb, m)
            etiket = etiket[etiket]
            if not degisti:
                break
    tut = etiket == np.arange(len(etiket))
    yeni = np.cumsum(tut) - 1
    pmap = yeni[etiket]
    noktalar = np.concatenate([m.noktalar for m in bolgeler])[tut]
    # tüm yüzler tek CSR'de (global nokta numaralarıyla)
    g_duz = np.concatenate([pmap[pof[r] + m.yuz_nokta] for r, m in enumerate(bolgeler)])
    nok_of = np.concatenate([[0], np.cumsum([len(m.yuz_nokta) for m in bolgeler])])
    g_bas = np.concatenate([m.yuz_bas[:-1] + nok_of[r] for r, m in enumerate(bolgeler)] + [[nok_of[-1]]]).astype(np.int64)
    # iç yüzler
    ic_g = [fof[r] + np.arange(m.n_ic, dtype=np.int64) for r, m in enumerate(bolgeler)]
    ic_o = [cof[r] + m.sahip[:m.n_ic] for r, m in enumerate(bolgeler)]
    ic_n = [cof[r] + m.komsu for r, m in enumerate(bolgeler)]
    ar_h = []
    for ar, bi in zip(arayuzler, bilgi_ar):
        a, b = bi["a"], bi["b"]
        A, B = bolgeler[a], bolgeler[b]
        ya, yb = A.yama(ar.ad), B.yama(ar.ad)
        fa = fof[a] + np.arange(ya.bas, ya.bas + ya.n, dtype=np.int64)
        fb = fof[b] + np.arange(yb.bas, yb.bas + yb.n, dtype=np.int64)
        ba, da = satir_sec(g_bas, g_duz, fa)
        bb, db = satir_sec(g_bas, g_duz, fb)
        gen = int(max(np.diff(ba).max(initial=0), np.diff(bb).max(initial=0)))
        Ka, Kb = _yuz_anahtari(ba, da, gen), _yuz_anahtari(bb, db, gen)
        if np.array_equal(Ka, Kb):
            es = np.arange(ya.n, dtype=np.int64)
            bi["sirali"] = True
        else:  # i. yüz = i. yüz kuralı tutmuyor: nokta kümesinden eşle
            sa = np.lexsort(Ka.T[::-1])
            sb = np.lexsort(Kb.T[::-1])
            if not np.array_equal(Ka[sa], Kb[sb]):
                fark = int((Ka[sa] != Kb[sb]).any(axis=1).sum())
                raise BirlestirmeHatasi(f"arayüz {ar.ad}: yüzler uyumlu değil ({fark} yüz iki tarafta farklı nokta kümesinde)")
            es = np.empty(ya.n, np.int64)
            es[sa] = sb
            bi["sirali"] = False
        ic_g.append(fa)
        ic_o.append(cof[a] + A.sahip[ya.bas:ya.bas + ya.n])
        ic_n.append(cof[b] + B.sahip[yb.bas:yb.bas + yb.n][es])
        ar_h += [ic_o[-1], ic_n[-1]]
    ic_g, ic_o, ic_n = np.concatenate(ic_g), np.concatenate(ic_o), np.concatenate(ic_n)
    sira = np.lexsort((ic_n, ic_o))  # kararlı: eşit anahtarda bölge yüzü önce, sonra arayüz yüzleri
    ic_g, ic_o, ic_n = ic_g[sira], ic_o[sira], ic_n[sira]
    # sınır yamaları: ada göre, ilk görülme sırası
    adlar, kayit = [], {}
    for r, m in enumerate(bolgeler):
        for y in m.yamalar:
            if (r, y.ad) in arayuz_yamasi:
                continue
            if y.ad not in kayit:
                adlar.append(y.ad)
                kayit[y.ad] = {"tip": y.tip, "ek": dict(y.ek), "parca": []}
            k = kayit[y.ad]
            if k["tip"] != y.tip:
                raise BirlestirmeHatasi(f"yama {y.ad}: tip bölgeler arasında farklı ({k['tip']} / {y.tip})")
            if k["ek"] != y.ek:
                raise BirlestirmeHatasi(f"yama {y.ad}: sınır girdileri bölgeler arasında farklı ({k['ek']} / {y.ek})")
            k["parca"].append((r, y.bas, y.n))
    for ad in adlar:
        k = kayit[ad]
        if k["tip"] == "cyclic":
            ka = k["ek"].get("neighbourPatch")
            if ka not in kayit:
                raise BirlestirmeHatasi(f"cyclic {ad}: karşı yama '{ka}' birleşik ağda yok")
            if [(r, n) for r, _, n in k["parca"]] != [(r, n) for r, _, n in kayit[ka]["parca"]]:
                raise BirlestirmeHatasi(f"cyclic {ad}/{ka}: iki yarı aynı bölgelerde eşit yüz sayısıyla bulunmuyor (i. yüz eşleşmesi korunamaz)")
    s_g, s_o, yamalar = [], [], []
    bas = len(ic_g)
    for ad in adlar:
        k = kayit[ad]
        n = 0
        for r, b0, nn in k["parca"]:
            s_g.append(fof[r] + np.arange(b0, b0 + nn, dtype=np.int64))
            s_o.append(cof[r] + bolgeler[r].sahip[b0:b0 + nn])
            n += nn
        yamalar.append(Yama(ad, k["tip"], bas, n, k["ek"]))
        bas += n
    hepsi = np.concatenate([ic_g] + s_g) if s_g else ic_g
    sahip = np.concatenate([ic_o] + s_o) if s_o else ic_o
    yb_, yd_ = satir_sec(g_bas, g_duz, hepsi)
    M = PolyMesh(noktalar, yb_, yd_, sahip.astype(np.int64), ic_n.astype(np.int64), yamalar, int(cof[-1]),
                 bicim or bolgeler[0].bicim)
    bilgi = {"hucre_ofsetleri": [int(x) for x in cof[:-1]], "hucre_sayilari": [int(x) for x in nC], "arayuzler": bilgi_ar,
             "atilan_nokta": int((~tut).sum())}
    # arayüze komşu hücreler (denetim.denetle(kenar_hucreleri=...) için); bilgi sözlüğünde dizi olarak
    bilgi["arayuz_hucreleri"] = _tekil(np.concatenate(ar_h)) if ar_h else np.zeros(0, np.int64)
    return M, bilgi
