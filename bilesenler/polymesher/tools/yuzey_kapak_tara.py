#!/usr/bin/env python3
"""Yüzey ağında 'kapak' üçgeni, mikro kenar (iğne) ve duvara dik üçgen tarayıcısı (salt okuma, yalnız numpy).

Kapak üçgeni (v33 gen5_full hatası): bir CAD mikro kenarına (<< minSize) oturan iğne üçgenin çevrel çember merkezi,
komşu uzun eğri segmentinin ortasına çok yakın düşer; Gmsh oraya bir düğüm koyar ve segmentin iki yanında
~178° açılı, neredeyse düz bir üçgen doğar.  Dual (poligonal) ağda bu üçgen sıfır kalınlıklı / 2 yüzlü hücre üretir
(docs: gen5 yeniden_uretim.md, MIMAR_PLANI.md §1).  Tarayıcı bu üçgenleri doğrudan yüzey ağında bulur.

Girdi (uzantıdan ya da içerikten anlaşılır):
    *.vtk       polyMesher 'surfaceOnly' çıktısı (legacy ASCII POLYDATA; CELL_DATA 'face' varsa yüz kimlikleri okunur)
    *.pmsurf    polyMesher 'surfaceSave' kaydı (PMYUZEY başlığı + Gmsh MSH 4.1 ikili; yüz = 2B varlık etiketi)
    *.msh       Gmsh MSH 4.1 (ikili ya da ASCII)
    <klasör>    içinde surface.vtk (yoksa surface.pmsurf) aranır

Tanımlar (mm / model birimi; üçgen numaraları dosyadaki sıraya göre 0'dan başlar):
    mikro kenar   uzunluğu < mikro_oran x minSize olan kenar (varsayılan 1e-2 x 1.0)
    iğne          mikro kenarı olan üçgen
    kapak         iğne OLMAYAN, en büyük açısı >= aci (170) olan üçgen: uzun kenarı ab, tepe c kirişten h <= 0.05 |ab|
                  ve ab üzerindeki izdüşümü u in [0.05, 0.95] (kenarın ortalarında).  Ek bilgi: ab bir yüz sınırı
                  (eğri) kenarı mı, tepe düğümü kaç yüze değiyor, komşu dihedraller.
    duvara dik    üç (ya da iki) kenar komşusuyla normal sapması da >= dik_aci (60) olan üçgen: yüzeyin içinde değil
                  'ayakta duran' çok ince üçgen.  Çıktıda kapakla kesişimi ayrıca sayılır.

Çıkış kodu: 0 temiz (kapak = 0 ve, --dik-hata ile, duvara dik = 0); 1 kapak/dik bulundu;
            --beklenen-kapak N verilirse sayı N'ye eşit değilse 1; 2 girdi okunamadı.

Kullanım:
    python3 tools/yuzey_kapak_tara.py surface.vtk [--min-size 1.0] [--aci 170] [--json out.json] [--hepsi]
    python3 tools/yuzey_kapak_tara.py run/accept/_sonuc/mikro_kose/surface.vtk --beklenen-kapak 1
"""
from __future__ import annotations

import argparse
import json
import os
import re
import struct
import sys

import numpy as np


# ------------------------------------------------------------------------------------------ okuyucular
class Ag:
    """Üçgen yüzey ağı: P (n,3) float, T (m,3) int (0 tabanlı düğüm), F (m,) yüz kimliği ya da None."""

    def __init__(self, P, T, F=None, kaynak=""):
        self.P = np.asarray(P, float).reshape(-1, 3)
        self.T = np.asarray(T, np.int64).reshape(-1, 3)
        self.F = None if F is None else np.asarray(F, np.int64)
        self.kaynak = kaynak


def vtk_oku(yol):
    with open(yol, "r", errors="replace") as f:
        tok = f.read().split()
    try:
        i = tok.index("POINTS")
        n = int(tok[i + 1])
        P = np.array(tok[i + 3:i + 3 + 3 * n], float).reshape(n, 3)
        j = tok.index("POLYGONS")
        m = int(tok[j + 1])
        veri = np.array(tok[j + 3:j + 3 + int(tok[j + 2])], np.int64)
    except (ValueError, IndexError) as e:
        raise ValueError(f"{yol}: legacy ASCII POLYDATA (POINTS/POLYGONS) okunamadı: {e}")
    # her çokgen: sayaç + düğümler; yalnız üçgen beklenir
    if len(veri) != 4 * m or np.any(veri[0::4] != 3):
        raise ValueError(f"{yol}: yalnız üçgenlerden oluşan POLYGONS beklenir")
    T = veri.reshape(m, 4)[:, 1:]
    F = None
    for k, t in enumerate(tok):
        if t == "SCALARS" and k > j and tok[k + 1] == "face":
            # SCALARS face int 1 / LOOKUP_TABLE default / m değer
            s = tok.index("LOOKUP_TABLE", k) + 2
            F = np.array(tok[s:s + m], float).astype(np.int64)
            break
    return Ag(P, T, F, yol)


_ELT_DUGUM = {1: 2, 2: 3, 3: 4, 4: 4, 5: 8, 6: 6, 7: 5, 8: 3, 9: 6, 15: 1}


def _msh41_ikili(b):
    """MSH 4.1 ikili bayt dizisi -> (düğüm etiketi dizisi, koordinat (n,3), üçgenler (düğüm etiketi), yüz etiketleri)."""
    p = b.find(b"$Nodes\n")
    if p < 0:
        raise ValueError("MSH: $Nodes yok")
    p += 7
    nb, nn, _mn, _mx = struct.unpack_from("<4Q", b, p)
    p += 32
    etiket = np.empty(nn, np.int64)
    xyz = np.empty((nn, 3))
    k = 0
    for _ in range(nb):
        dim, tag, par, cnt = struct.unpack_from("<iiiQ", b, p)
        p += 20
        et = np.frombuffer(b, "<u8", cnt, p).astype(np.int64)
        p += 8 * cnt
        kx = 3 + (dim if par else 0)
        xx = np.frombuffer(b, "<f8", cnt * kx, p).reshape(cnt, kx)
        p += 8 * cnt * kx
        etiket[k:k + cnt] = et
        xyz[k:k + cnt] = xx[:, :3]
        k += cnt
    q = b.find(b"$Elements\n", p)
    if q < 0:
        raise ValueError("MSH: $Elements yok")
    q += 10
    eb, _ne, _mn, _mx = struct.unpack_from("<4Q", b, q)
    q += 32
    tri = []
    yuz = []
    for _ in range(eb):
        dim, tag, tip, cnt = struct.unpack_from("<iiiQ", b, q)
        q += 20
        nd = _ELT_DUGUM[tip]
        a = np.frombuffer(b, "<u8", cnt * (nd + 1), q).reshape(cnt, nd + 1)
        q += 8 * cnt * (nd + 1)
        if tip == 2:
            tri.append(a[:, 1:].astype(np.int64))
            yuz.append(np.full(cnt, tag, np.int64))
    if not tri:
        raise ValueError("MSH: üçgen eleman yok")
    return etiket, xyz, np.concatenate(tri), np.concatenate(yuz)


def _msh41_ascii(txt):
    ln = txt.split("\n")
    i = ln.index("$Nodes") + 1
    nb, nn = (int(x) for x in ln[i].split()[:2])
    i += 1
    etiket, xyz = [], []
    for _ in range(nb):
        dim, tag, par, cnt = (int(x) for x in ln[i].split())
        i += 1
        et = [int(ln[i + k]) for k in range(cnt)]
        i += cnt
        for k in range(cnt):
            etiket.append(et[k])
            xyz.append([float(x) for x in ln[i + k].split()[:3]])
        i += cnt
    i = ln.index("$Elements") + 1
    eb = int(ln[i].split()[0])
    i += 1
    tri, yuz = [], []
    for _ in range(eb):
        dim, tag, tip, cnt = (int(x) for x in ln[i].split())
        i += 1
        for k in range(cnt):
            if tip == 2:
                v = [int(x) for x in ln[i + k].split()]
                tri.append(v[1:4])
                yuz.append(tag)
        i += cnt
    return np.array(etiket, np.int64), np.array(xyz), np.array(tri, np.int64), np.array(yuz, np.int64)


def msh_ag(b, kaynak):
    ilk = b.find(b"$MeshFormat\n")
    if ilk < 0:
        raise ValueError(f"{kaynak}: MSH başlığı yok")
    sur, ikili = b[ilk + 12:ilk + 40].split(b"\n")[0].split()[:2]
    if not sur.startswith(b"4"):
        raise ValueError(f"{kaynak}: yalnız MSH 4.x desteklenir ({sur!r})")
    if ikili == b"1":
        et, xyz, tri, yuz = _msh41_ikili(b[ilk:])
    else:
        et, xyz, tri, yuz = _msh41_ascii(b[ilk:].decode("ascii", "replace"))
    srt = np.argsort(et)
    idx = srt[np.searchsorted(et[srt], tri.ravel())].reshape(-1, 3)
    return Ag(xyz, idx, yuz, kaynak)


def pmsurf_oku(yol):
    with open(yol, "rb") as f:
        b = f.read()
    if not b.startswith(b"PMYUZEY"):
        return msh_ag(b, yol)
    # başlık: 'son\n' satırına kadar; ardından msh_bayt uzunlukta MSH verisi
    m = re.search(rb"msh_bayt (\d+)\n", b[:4096])
    s = b.find(b"\nson\n")
    if not m or s < 0:
        raise ValueError(f"{yol}: PMYUZEY başlığı çözülemedi")
    bas = s + 5
    return msh_ag(b[bas:bas + int(m.group(1))], yol)


def oku(yol):
    if os.path.isdir(yol):
        for ad in ("surface.vtk", "surface.pmsurf"):
            if os.path.isfile(os.path.join(yol, ad)):
                yol = os.path.join(yol, ad)
                break
        else:
            raise ValueError(f"{yol}: klasörde surface.vtk / surface.pmsurf yok")
    if not os.path.isfile(yol):
        raise ValueError(f"{yol}: dosya yok")
    with open(yol, "rb") as f:
        bas = f.read(16)
    if bas.startswith(b"PMYUZEY") or yol.endswith((".pmsurf", ".msh")):
        return pmsurf_oku(yol)
    return vtk_oku(yol)


# ------------------------------------------------------------------------------------------ ölçümler
def _aci(u, v):
    c = (u * v).sum(1) / np.maximum(np.linalg.norm(u, axis=1) * np.linalg.norm(v, axis=1), 1e-300)
    return np.degrees(np.arccos(np.clip(c, -1, 1)))


def komsular(T):
    """nb[t, k] = t üçgeninin (T[t,k], T[t,k+1]) kenarının karşısındaki üçgen; -1 sınır, -2 manifold olmayan."""
    m = len(T)
    a = T.ravel()
    b = np.roll(T, -1, axis=1).ravel()
    anahtar = np.minimum(a, b) * (T.max() + 1) + np.maximum(a, b)
    o = np.argsort(anahtar, kind="stable")
    ks = anahtar[o]
    bas = np.r_[True, ks[1:] != ks[:-1]]
    grp = np.cumsum(bas) - 1
    say = np.bincount(grp)
    nb = np.full(3 * m, -1, np.int64)
    ilk = np.flatnonzero(bas)
    # çift olanlar: ardışık iki eleman
    i0 = ilk[say == 2]
    nb[o[i0]] = o[i0 + 1] // 3
    nb[o[i0 + 1]] = o[i0] // 3
    nb[o[np.isin(grp, np.flatnonzero(say > 2))]] = -2
    return nb.reshape(m, 3)


def tara(ag, min_size=1.0, mikro_oran=1e-2, aci=170.0, h_oran=0.05, u_aralik=(0.05, 0.95), dik_aci=60.0):
    """Ağı tarar; sözlük döndürür (sayılar + ayrıntı listeleri; üçgen numaraları 0 tabanlı)."""
    P, T, F = ag.P, ag.T, ag.F
    m = len(T)
    a, b, c = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    L = np.stack([np.linalg.norm(b - a, axis=1), np.linalg.norm(c - b, axis=1), np.linalg.norm(a - c, axis=1)], 1)
    ang = np.stack([_aci(b - a, c - a), _aci(a - b, c - b), _aci(a - c, b - c)], 1)  # köşe 0,1,2'deki açı
    mx = ang.max(1)
    N = np.cross(b - a, c - a)
    alan2 = np.linalg.norm(N, axis=1)
    N = N / np.maximum(alan2, 1e-300)[:, None]
    nb = komsular(T)
    mikro = mikro_oran * min_size

    # düğüm başına yüz sayısı (yüz kimliği varsa)
    if F is not None:
        d = np.unique(np.stack([T.ravel(), np.repeat(F, 3)], 1), axis=0)
        yuz_say = np.bincount(d[:, 0], minlength=len(P))
    else:
        yuz_say = None

    # dihedral (normal sapması) her kenar için
    dih = np.full((m, 3), np.nan)
    for k in range(3):
        v = nb[:, k] >= 0
        dih[v, k] = np.degrees(np.arccos(np.clip((N[v] * N[nb[v, k]]).sum(1), -1, 1)))

    # mikro kenarlar (benzersiz) ve iğneler
    kenar_mikro = L < mikro
    ignemi = kenar_mikro.any(1)
    # benzersiz mikro kenar: (min,max) düğüm çifti
    ea = T[:, [0, 1, 2]][kenar_mikro]
    eb = np.roll(T, -1, axis=1)[kenar_mikro]
    mk = np.unique(np.stack([np.minimum(ea, eb), np.maximum(ea, eb)], 1), axis=0) if len(ea) else np.zeros((0, 2), np.int64)
    mikro_liste = []
    for (p, q) in mk:
        mikro_liste.append({"dugumler": [int(p), int(q)], "uzunluk": float(np.linalg.norm(P[p] - P[q])),
                            "nokta": np.round((P[p] + P[q]) / 2, 5).tolist()})

    # kapak adayları: iğne değil, en büyük açı >= aci
    kapaklar = []
    for t in np.flatnonzero((mx >= aci) & ~ignemi):
        kt = int(np.argmax(L[t]))                      # en uzun kenar (T[t,kt] -> T[t,kt+1])
        ia, ib, ic = T[t, kt], T[t, (kt + 1) % 3], T[t, (kt + 2) % 3]
        ab = P[ib] - P[ia]
        u = float((P[ic] - P[ia]) @ ab / (ab @ ab))
        h = float(np.linalg.norm(P[ic] - P[ia] - u * ab))
        Lab = float(L[t, kt])
        if not (u_aralik[0] <= u <= u_aralik[1]) or h > h_oran * Lab:
            continue
        nbk = nb[t, kt]
        egri = None
        if F is not None:
            egri = bool(nbk >= 0 and F[nbk] != F[t])
        d = [float(x) for x in dih[t] if not np.isnan(x)]
        kapaklar.append({"ucgen": int(t), "yuz": None if F is None else int(F[t]), "dugumler": [int(ia), int(ib), int(ic)],
                         "max_aci": float(mx[t]), "kenarlar": [float(x) for x in L[t]], "uzun_kenar": Lab,
                         "h_oran": h / Lab, "u": u, "egri_kenari": egri,
                         "tepe_yuz_sayisi": None if yuz_say is None else int(yuz_say[ic]),
                         "min_dihedral": min(d) if d else None,
                         "nokta": np.round(P[ic], 4).tolist()})

    # duvara dik: tüm kenar komşularıyla dihedral >= dik_aci (en az 2 komşu, alan > 0)
    nkom = (~np.isnan(dih)).sum(1)
    with np.errstate(invalid="ignore"):
        mn = np.nanmin(np.where(np.isnan(dih), np.inf, dih), axis=1)
    dikmi = (nkom >= 2) & (mn >= dik_aci) & (alan2 > 0)
    dik_liste = [{"ucgen": int(t), "yuz": None if F is None else int(F[t]), "max_aci": float(mx[t]),
                  "min_dihedral": float(mn[t]), "kenarlar": [float(x) for x in L[t]],
                  "nokta": np.round((a[t] + b[t] + c[t]) / 3, 4).tolist(), "kapak": False} for t in np.flatnonzero(dikmi)]
    kset = {k["ucgen"] for k in kapaklar}
    for d in dik_liste:
        d["kapak"] = d["ucgen"] in kset
    # kapak olmayan, iğne olmayan diğer geniş açılılar (bilgi)
    diger = int(np.sum((mx >= 150) & ~ignemi)) - len(kapaklar)

    return {"kaynak": ag.kaynak, "ucgen": int(m), "dugum": int(len(P)), "yuz_bilgisi": F is not None,
            "min_size": min_size, "mikro_esik": mikro, "aci": aci,
            "mikro_kenar": len(mikro_liste), "igne": int(ignemi.sum()), "kapak": len(kapaklar),
            "duvara_dik": len(dik_liste), "duvara_dik_kapak": int(sum(d["kapak"] for d in dik_liste)),
            "diger_genis_aci": max(diger, 0),
            "mikro_kenarlar": mikro_liste, "kapaklar": kapaklar, "duvara_dik_ucgenler": dik_liste}


# ------------------------------------------------------------------------------------------ komut satırı
def rapor(r, hepsi=False, dosya=sys.stdout):
    p = lambda *a: print(*a, file=dosya)  # noqa: E731
    p(f"{r['kaynak']}: {r['ucgen']} üçgen, {r['dugum']} düğüm, yüz kimliği {'var' if r['yuz_bilgisi'] else 'yok'}")
    p(f"  mikro kenar (< {r['mikro_esik']:g}): {r['mikro_kenar']}; iğne üçgen: {r['igne']}")
    p(f"  kapak (açı >= {r['aci']:g}, iğne değil): {r['kapak']}; duvara dik: {r['duvara_dik']} "
      f"(kapakla kesişen {r['duvara_dik_kapak']}); diğer >= 150° üçgen: {r['diger_genis_aci']}")
    for k in r["kapaklar"]:
        p(f"  KAPAK üçgen {k['ucgen']} yüz {k['yuz']} açı {k['max_aci']:.2f} kenarlar "
          f"{[round(x, 4) for x in k['kenarlar']]} h/L {k['h_oran']:.4f} u {k['u']:.3f} eğri_kenarı {k['egri_kenari']} "
          f"tepe_yüz_sayısı {k['tepe_yuz_sayisi']} min_dihedral "
          f"{'-' if k['min_dihedral'] is None else format(k['min_dihedral'], '.1f')} tepe {k['nokta']}")
    for k in (r["mikro_kenarlar"] if hepsi else r["mikro_kenarlar"][:5]):
        p(f"  mikro kenar {k['dugumler']} uzunluk {k['uzunluk']:.3g} orta {k['nokta']}")
    if not hepsi and len(r["mikro_kenarlar"]) > 5:
        p(f"  ... {len(r['mikro_kenarlar']) - 5} mikro kenar daha (--hepsi)")
    for k in (r["duvara_dik_ucgenler"] if hepsi else r["duvara_dik_ucgenler"][:10]):
        p(f"  DİK üçgen {k['ucgen']} yüz {k['yuz']} max açı {k['max_aci']:.1f} min dihedral {k['min_dihedral']:.1f} "
          f"kapak {k['kapak']} orta {k['nokta']}")
    if not hepsi and len(r["duvara_dik_ucgenler"]) > 10:
        p(f"  ... {len(r['duvara_dik_ucgenler']) - 10} dik üçgen daha (--hepsi)")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("girdi", help="surface.vtk | *.pmsurf | *.msh | klasör")
    ap.add_argument("--min-size", type=float, default=1.0, help="cfg minSize (model birimi); mikro eşik = oran x minSize")
    ap.add_argument("--mikro-oran", type=float, default=1e-2)
    ap.add_argument("--aci", type=float, default=170.0, help="kapak için en büyük açı eşiği [derece]")
    ap.add_argument("--h-oran", type=float, default=0.05, help="kapak: tepenin kirişe uzaklığı / kiriş")
    ap.add_argument("--dik-aci", type=float, default=60.0, help="duvara dik: komşu normal sapması [derece]")
    ap.add_argument("--beklenen-kapak", type=int, help="kapak sayısı bu değere eşit olmalı (aksi hâlde çıkış 1)")
    ap.add_argument("--dik-hata", action="store_true", help="duvara dik üçgen varsa da çıkış 1")
    ap.add_argument("--json", help="sonucu JSON olarak yaz")
    ap.add_argument("--hepsi", action="store_true", help="bütün mikro kenarları / dik üçgenleri listele")
    a = ap.parse_args(argv)
    try:
        ag = oku(a.girdi)
        r = tara(ag, a.min_size, a.mikro_oran, a.aci, a.h_oran, dik_aci=a.dik_aci)
    except (ValueError, OSError, struct.error) as e:
        print(f"HATA: {e}", file=sys.stderr)
        return 2
    rapor(r, a.hepsi)
    if a.json:
        with open(a.json, "w", encoding="utf-8", newline="\n") as f:
            json.dump(r, f, indent=1, ensure_ascii=False)
    if a.beklenen_kapak is not None:
        ok = r["kapak"] == a.beklenen_kapak
        print(f"{'GEÇTİ' if ok else 'KALDI'}: kapak {r['kapak']} (beklenen {a.beklenen_kapak})")
        return 0 if ok else 1
    return 1 if (r["kapak"] or (a.dik_hata and r["duvara_dik"])) else 0


if __name__ == "__main__":
    sys.exit(main())
