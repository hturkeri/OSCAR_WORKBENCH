"""Birleşik ağın bağımsız denetimi (numpy): topoloji, kapalı hücreler, sıra kuralları, yamalar, cyclic çiftler, kalite.

polyMesher'ın kendi CHECK aşamasından bağımsızdır; birleştirmeden sonra `calistir` her koşuda çağırır. `gecerli` yalnız
`hatalar` boşsa True olur; kalite sayıları (non-orthogonality, skewness) bilgi amaçlıdır, sınır verilirse denetlenir.
"""
from __future__ import annotations

import numpy as np

from .polymesh import PolyMesh


def yuz_geometrisi(M: PolyMesh):
    """Yüz alan vektörü ve merkezi (köşe ortalaması çevresinde üçgen yelpazesi; OpenFOAM tanımı)."""
    fo, fn = M.yuz_bas, M.yuz_nokta
    sz = np.diff(fo)
    nF = len(sz)
    if nF == 0:
        return np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0)
    if sz.min() < 1:
        raise ValueError("köşesiz yüz")
    bas = fo[:-1]
    topla = lambda a: np.add.reduceat(a, bas, axis=0)   # yüzler CSR'de ardışık: yüz başına toplam
    fid = np.repeat(np.arange(nF), sz)
    p = M.noktalar[fn]
    c0 = topla(p) / sz[:, None]
    nxt = np.arange(1, len(fn) + 1)
    nxt[fo[1:] - 1] = bas
    q = p[nxt]
    c = c0[fid]
    s = 0.5 * np.cross(p - c, q - c)
    S = topla(s)
    A = np.linalg.norm(S, axis=1)
    n = S / np.maximum(A, 1e-300)[:, None]
    w = np.einsum("ij,ij->i", s, n[fid])
    ws = topla(w)
    Cf = topla(w[:, None] * (p + q + c)) / 3.0
    iyi = np.abs(ws) > 1e-300
    Cf[iyi] /= ws[iyi][:, None]
    Cf[~iyi] = c0[~iyi]
    return S, Cf, A


def hucre_geometrisi(M: PolyMesh, S=None, Cf=None):
    """Hücre hacmi ve merkezi (yüz piramitleri; OpenFOAM tanımı)."""
    if S is None:
        S, Cf, _ = yuz_geometrisi(M)
    nC, nI = M.n_hucre, M.n_ic
    own, nb = M.sahip, M.komsu
    say = np.bincount(own, minlength=nC) + np.bincount(nb, minlength=nC)
    cE = np.zeros((nC, 3))
    for k in range(3):
        cE[:, k] = np.bincount(own, Cf[:, k], nC) + np.bincount(nb, Cf[:nI, k], nC)
    cE /= np.maximum(say, 1)[:, None]
    V = np.zeros(nC)
    C = np.zeros((nC, 3))
    for cells, isr, sl in ((own, 1.0, slice(None)), (nb, -1.0, slice(0, nI))):
        pv = isr * np.einsum("ij,ij->i", S[sl], Cf[sl] - cE[cells]) / 3.0
        pc = 0.75 * Cf[sl] + 0.25 * cE[cells]
        V += np.bincount(cells, pv, nC)
        for k in range(3):
            C[:, k] += np.bincount(cells, pv * pc[:, k], nC)
    iyi = np.abs(V) > 1e-300
    C[iyi] /= V[iyi][:, None]
    C[~iyi] = cE[~iyi]
    return V, C


def _donel_degismezler(Cf, eksen, merkez):
    e = np.asarray(eksen, float)
    e = e / np.linalg.norm(e)
    d = Cf - np.asarray(merkez, float)
    ax = d @ e
    r = np.linalg.norm(d - np.outer(ax, e), axis=1)
    return ax, r


def _vektor(s: str):
    return [float(x) for x in s.replace("(", " ").replace(")", " ").split()]


def denetle(M: PolyMesh, *, kenar_denetimi: bool = True, kenar_hucreleri=None, max_non_ortho: float | None = None,
            max_carpiklik: float | None = None) -> dict:
    """Sonuç: {gecerli, hatalar[], uyarilar[], sayilar{...}}.

    kenar_denetimi: her hücrede her kenarın tam iki yüzde olması (topolojik kapalılık; en pahalı denetim).
    kenar_hucreleri: verilirse kenar denetimi yalnız bu hücrelerde yapılır (birleştirmede: arayüze komşu hücreler; bölge
    ağlarının kendisi polyMesher'ın CHECK aşamasından geçmiştir). Diğer denetimler her zaman bütün ağda yapılır."""
    hata, uyari, say = [], [], {}
    nF, nI, nC, nP = M.n_yuz, M.n_ic, M.n_hucre, M.n_nokta
    own, nb = M.sahip, M.komsu
    say.update(nokta=nP, yuz=nF, ic_yuz=nI, hucre=nC)
    if len(M.yuz_bas) != nF + 1 or M.yuz_bas[0] != 0 or M.yuz_bas[-1] != len(M.yuz_nokta):
        return {"gecerli": False, "hatalar": ["yüz dizileri tutarsız"], "uyarilar": [], "sayilar": say}
    sz = np.diff(M.yuz_bas)
    if nF and sz.min() < 3:
        return {"gecerli": False, "hatalar": [f"3'ten az köşeli yüz: {int((sz < 3).sum())}"], "uyarilar": [], "sayilar": say}
    if len(M.yuz_nokta) and (M.yuz_nokta.min() < 0 or M.yuz_nokta.max() >= nP):
        return {"gecerli": False, "hatalar": ["yüz nokta indisi aralık dışında"], "uyarilar": [], "sayilar": say}
    if nF and (own.min() < 0 or own.max() >= nC or (nI and (nb.min() < 0 or nb.max() >= nC))):
        return {"gecerli": False, "hatalar": ["owner / neighbour aralık dışında"], "uyarilar": [], "sayilar": say}
    kull = np.zeros(nP, bool)
    kull[M.yuz_nokta] = True
    say["kullanilmayan_nokta"] = int((~kull).sum())
    if say["kullanilmayan_nokta"]:
        hata.append(f"kullanılmayan nokta: {say['kullanilmayan_nokta']}")
    # yüz içinde yinelenen köşe
    fid = np.repeat(np.arange(nF), sz)
    anahtar = np.sort(fid * np.int64(nP) + M.yuz_nokta)   # (np.unique bu boyutta çok yavaş: sırala + komşu karşılaştır)
    say["yinelenen_koseli_yuz"] = int((anahtar[1:] == anahtar[:-1]).sum())
    if say["yinelenen_koseli_yuz"]:
        hata.append(f"bir yüzde aynı nokta iki kez: {say['yinelenen_koseli_yuz']}")
    # sıra kuralları
    if nI:
        if not np.all(own[:nI] < nb):
            hata.append(f"owner < neighbour değil: {int((own[:nI] >= nb).sum())} iç yüz")
        d_o = np.diff(own[:nI])
        if np.any(d_o < 0):
            hata.append("iç yüzler owner'a göre sıralı değil (üst üçgen sıra)")
        elif np.any((d_o == 0) & (np.diff(nb) < 0)):
            hata.append("aynı owner'ın iç yüzleri neighbour'a göre sıralı değil (üst üçgen sıra)")
        cift = np.sort(own[:nI] * np.int64(nC) + nb)
        say["ayni_hucre_cifti_arasinda_birden_cok_yuz"] = int((cift[1:] == cift[:-1]).sum())
    # yamalar
    bek = nI
    for y in M.yamalar:
        if y.bas != bek:
            hata.append(f"yama {y.ad}: startFace {y.bas}, beklenen {bek}")
        bek = y.bas + y.n
    if bek != nF:
        hata.append(f"yamalar sınır yüzlerini örtmüyor: son {bek}, yüz sayısı {nF}")
    adlar = [y.ad for y in M.yamalar]
    if len(set(adlar)) != len(adlar):
        hata.append("aynı adlı iki yama")
    # geometri
    S, Cf, A = yuz_geometrisi(M)
    V, C = hucre_geometrisi(M, S, Cf)
    say["hacim_toplam"] = float(V.sum())
    say["hacim_min"] = float(V.min()) if nC else 0.0
    if nC and V.min() <= 0:
        hata.append(f"hacmi pozitif olmayan hücre: {int((V <= 0).sum())}")
    kap = np.zeros((nC, 3))
    alan = np.bincount(own, A, nC) + np.bincount(nb, A[:nI], nC)
    for k in range(3):
        kap[:, k] = np.bincount(own, S[:, k], nC) - np.bincount(nb, S[:nI, k], nC)
    acik = np.linalg.norm(kap, axis=1) / np.maximum(alan, 1e-300)
    say["kapalilik_max"] = float(acik.max()) if nC else 0.0
    if nC and acik.max() > 1e-8:
        hata.append(f"kapalı olmayan hücre (alan vektörleri toplamı): {int((acik > 1e-8).sum())}, en kötü {acik.max():.3g}")
    yuz_say = np.bincount(own, minlength=nC) + np.bincount(nb, minlength=nC)
    if nC and yuz_say.min() < 4:
        hata.append(f"4'ten az yüzlü hücre: {int((yuz_say < 4).sum())}")
    if kenar_denetimi and nF:
        # her hücrede her kenar tam iki yüzde olmalı (topolojik kapalılık)
        fo = M.yuz_bas
        nxt = np.arange(1, len(M.yuz_nokta) + 1)
        nxt[fo[1:] - 1] = fo[:-1]
        a = M.yuz_nokta
        b = M.yuz_nokta[nxt]
        lo, hi = np.minimum(a, b), np.maximum(a, b)
        ic = fid < nI
        hc = np.concatenate([own[fid], nb[fid[ic]]])
        lo2 = np.concatenate([lo, lo[ic]])
        hi2 = np.concatenate([hi, hi[ic]])
        if kenar_hucreleri is not None:
            sec = np.zeros(nC, bool)
            sec[np.asarray(kenar_hucreleri, np.int64)] = True
            m = sec[hc]
            hc, lo2, hi2 = hc[m], lo2[m], hi2[m]
            say["kenar_denetimi_hucre"] = int(sec.sum())
        else:
            say["kenar_denetimi_hucre"] = nC
        sira = np.lexsort((hi2, lo2, hc))
        hc, lo2, hi2 = hc[sira], lo2[sira], hi2[sira]
        yeni = np.ones(len(hc), bool)
        yeni[1:] = (hc[1:] != hc[:-1]) | (lo2[1:] != lo2[:-1]) | (hi2[1:] != hi2[:-1])
        adet = np.diff(np.append(np.flatnonzero(yeni), len(hc))) if len(hc) else np.zeros(0, np.int64)
        say["iki_yuzde_olmayan_kenar"] = int((adet != 2).sum())
        if say["iki_yuzde_olmayan_kenar"]:
            hata.append(f"hücre kenarı tam iki yüzde değil: {say['iki_yuzde_olmayan_kenar']} (hücre, kenar) çifti")
    # kalite (OpenFOAM tanımları)
    if nI:
        d = C[nb] - C[own[:nI]]
        dn = np.linalg.norm(d, axis=1)
        cs = np.einsum("ij,ij->i", d, S[:nI]) / np.maximum(dn * A[:nI], 1e-300)
        no = np.degrees(np.arccos(np.clip(cs, -1, 1)))
        say["non_ortho_max"] = float(no.max())
        say["non_ortho_ort"] = float(no.mean())
        dS = np.einsum("ij,ij->i", d, S[:nI])
        t = np.einsum("ij,ij->i", Cf[:nI] - C[own[:nI]], S[:nI]) / np.where(np.abs(dS) > 1e-300, dS, 1e-300)
        Xi = C[own[:nI]] + t[:, None] * d
        sk = np.linalg.norm(Cf[:nI] - Xi, axis=1) / np.maximum(dn, 1e-300)
        say["carpiklik_max"] = float(sk.max())
        if max_non_ortho is not None and no.max() > max_non_ortho:
            uyari.append(f"non-orthogonality {no.max():.2f} > {max_non_ortho} ({int((no > max_non_ortho).sum())} yüz)")
        if max_carpiklik is not None and sk.max() > max_carpiklik:
            uyari.append(f"skewness {sk.max():.3f} > {max_carpiklik} ({int((sk > max_carpiklik).sum())} yüz)")
    # cyclic çiftler
    ymap = {y.ad: y for y in M.yamalar}
    for y in M.yamalar:
        if y.tip != "cyclic":
            continue
        ka = y.ek.get("neighbourPatch")
        if ka not in ymap:
            hata.append(f"cyclic {y.ad}: neighbourPatch '{ka}' yok")
            continue
        z = ymap[ka]
        if z.ek.get("neighbourPatch") != y.ad or z.tip != "cyclic":
            hata.append(f"cyclic {y.ad}/{ka}: karşılıklı değil")
        if z.n != y.n:
            hata.append(f"cyclic {y.ad}/{ka}: yüz sayıları farklı ({y.n} / {z.n})")
            continue
        if y.ad > ka or y.n == 0:
            continue
        sa, sb = slice(y.bas, y.bas + y.n), slice(z.bas, z.bas + z.n)
        boy = np.sqrt(np.maximum(A[sa], 1e-300))
        if not np.all(sz[sa] == sz[sb]):
            hata.append(f"cyclic {y.ad}/{ka}: karşılıklı yüzlerin köşe sayıları farklı ({int((sz[sa] != sz[sb]).sum())} yüz)")
        sap_alan = float(np.max(np.abs(A[sa] - A[sb]) / np.maximum(A[sa], 1e-300)))
        tol = float(y.ek.get("matchTolerance", "1e-4"))
        if y.ek.get("transform") == "rotational" and "rotationAxis" in y.ek:
            ax1, r1 = _donel_degismezler(Cf[sa], _vektor(y.ek["rotationAxis"]), _vektor(y.ek.get("rotationCentre", "(0 0 0)")))
            ax2, r2 = _donel_degismezler(Cf[sb], _vektor(y.ek["rotationAxis"]), _vektor(y.ek.get("rotationCentre", "(0 0 0)")))
            sap = float(np.max(np.maximum(np.abs(ax1 - ax2), np.abs(r1 - r2)) / boy))
        elif y.ek.get("transform") == "translational" and "separationVector" in y.ek:
            v = np.asarray(_vektor(y.ek["separationVector"]))
            s1 = float(np.max(np.linalg.norm(Cf[sb] - Cf[sa] - v, axis=1) / boy))
            s2 = float(np.max(np.linalg.norm(Cf[sb] - Cf[sa] + v, axis=1) / boy))
            sap = min(s1, s2)
        else:
            sap = 0.0
        say[f"cyclic_{y.ad}_{ka}_sapma"] = sap
        if sap > tol or sap_alan > max(tol, 1e-6):
            hata.append(f"cyclic {y.ad}/{ka}: i. yüzler eşleşmiyor (merkez sapması {sap:.3g} x yüz boyu, alan farkı {sap_alan:.3g})")
    return {"gecerli": not hata, "hatalar": hata, "uyarilar": uyari, "sayilar": say}


def eslesme_dogrula(yeni_vaka, eski_vaka, *, tolerans: float = 1e-10) -> dict:
    """`hucreEslesme` denetimi: korunan her hücrenin merkezi ve hacmi eski birleşik ağdaki karşılığıyla aynı olmalı.

    yeni_vaka: birleşik ağ (constant/polyMesh/hucreEslesme içerir); eski_vaka: önceki ağ (ör. constant/polyMesh.onceki).
    tolerans: model köşegenine (merkez) / hücre hacmine (hacim) bağıl. Dönüş: {gecerli, korunan, yeni, merkez_sapmasi,
    hacim_sapmasi, hatalar}."""
    from . import polymesh as _pm
    Y, E = _pm.oku(yeni_vaka), _pm.oku(eski_vaka)
    es = _pm.etiket_listesi_oku(_pm.polymesh_dizini(yeni_vaka) / "hucreEslesme")
    hata = []
    if len(es) != Y.n_hucre:
        return {"gecerli": False, "hatalar": [f"hucreEslesme uzunluğu {len(es)}, hücre sayısı {Y.n_hucre}"]}
    kor = np.flatnonzero(es >= 0)
    if len(kor) and es[kor].max() >= E.n_hucre:
        return {"gecerli": False, "hatalar": ["hucreEslesme eski ağın hücre sayısını aşıyor"]}
    sirali = np.sort(es[kor])
    if np.any(sirali[1:] == sirali[:-1]):
        hata.append("bir eski hücre birden çok yeni hücreye eşlenmiş")
    VY, CY = hucre_geometrisi(Y)
    VE, CE = hucre_geometrisi(E)
    L = float(np.linalg.norm(Y.noktalar.max(axis=0) - Y.noktalar.min(axis=0)))
    dm = float(np.linalg.norm(CY[kor] - CE[es[kor]], axis=1).max() / L) if len(kor) else 0.0
    dv = float((np.abs(VY[kor] - VE[es[kor]]) / np.abs(VE[es[kor]])).max()) if len(kor) else 0.0
    if dm > tolerans:
        hata.append(f"korunan hücre merkezleri farklı (en büyük {dm:.3g} x köşegen)")
    if dv > tolerans:
        hata.append(f"korunan hücre hacimleri farklı (en büyük bağıl {dv:.3g})")
    # yeniden ağlanan hücreler cellZones'taki bölgeyle aynı olmalı
    return {"gecerli": not hata, "hatalar": hata, "korunan": int(len(kor)), "yeni": int(Y.n_hucre - len(kor)), "merkez_sapmasi": dm,
            "hacim_sapmasi": dv, "hacim_korunan": float(VY[kor].sum()), "hacim_toplam": float(VY.sum())}
