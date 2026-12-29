"""hava_dagilimi.py: geometriden bağımsız hava dağılımı, açıklık kaynaklı karışım ve swirl sayısı.

    <ANSYS .venv python> llm/hava_dagilimi.py --vaka <case> | --kayit "Tur 13 ortalama"
        [--pz_son X_mm] [--d_sogutma 1.2] [--hedef_pz_hava 30] [--hedef_swirl 0.8] [--cikti klasör]

1. Açıklıklar: delik duvarı (wall_jets*) ve swirler duvarı (wall_swirler*) yamalarına değen hücreler tohumdur; tohum
   kümesi giriş ile çıkış ayrılana dek katman katman büyütülür. Kalan ağda çıkışa bağlı bölge alev tüpü, girişe bağlı
   bölge anülüs/plenumdur; büyütülmüş kümenin her bağlı parçası bir açıklıktır (swirler, delik, küçük çaplı ise
   soğutma). Delikler x ve taraf (iç/dış) ile sıralara toplanır. Sabit koordinat yok; periyodik yüzeyler bağdır.
2. Debi: her açıklıktan alev tüpüne giren net debi (g/s ve %).
3. Kaynak taşınımı: her grup (swirler, her sıra, soğutma) için alev tüpünde difüzyonsuz taşınım
   c_P Σṁ_giren = Σ ṁ_giren c_komşu (açıklıkta c = 1); hücre başına "bu gazın yüzde kaçı o gruptan" verir.
4. Birincil bölge (PZ): alev tüpü başından ilk (soğutma dışı) delik sırasına kadar (ya da --pz_son). PZ'deki gazın
   kaynak yüzdeleri; her sıranın PZ'ye geri dönen payı (PZ sınırından -x yönünde geçen debi / sıra debisi);
   bölgelerin (PZ, sıralar arası, son) kaynak yüzdeleri; PZ φ (Zmean'den).
5. Swirl sayısı: swirler ekseni (swirler duvarlarının merkezi, motor eksenine paralel), çıkış düzlemi ve yarıçapı
   duvarlardan; S = ∫ρ u_x u_θ r dA / (R ∫ρ u_x² dA), çıkıştan sonra birkaç kesitte.
6. Tasarım: hedef verilirse birinci sıra alanı için doğrusal ilk tahmin (alan oranı, çap oranı).
Dosyaları yalnız okur.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from scipy import sparse
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import LinearOperator, gmres, spilu

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cfd_kesit as ck  # noqa: E402

AFR = 14.92


def komsuluk(v, Y):
    a, b = [v.own[:v.ni]], [v.nei]
    for k, d in Y.items():
        if d["tip"] == "cyclic" and d.get("komsu") in Y and k < d["komsu"] and Y[d["komsu"]]["n"] == d["n"]:
            a.append(v.own[ck.sl(d)])
            b.append(v.own[ck.sl(Y[d["komsu"]])])
    return np.concatenate(a), np.concatenate(b)


def _kumeler(v, yuzler):
    """Ortak ağ düğümü paylaşan yüzler aynı kümedir."""
    O, nd = v.yuz_bas, v.yuz_nokta
    i = np.concatenate([np.full(O[f + 1] - O[f], k) for k, f in enumerate(yuzler)])
    p = np.concatenate([nd[O[f]:O[f + 1]] for f in yuzler])
    u, p = np.unique(p, return_inverse=True)
    Bm = sparse.coo_matrix((np.ones(len(i)), (i, p)), (len(yuzler), len(u))).tocsr()
    return connected_components(Bm @ Bm.T, directed=False)[1]


def _silindir(P, N):
    """Delik duvarı yüzlerinden eksen (normallere dik), merkez ve yarıçap (Kasa daire uydurma), eksenel uzunluk."""
    N = N / np.maximum(np.linalg.norm(N, axis=1), 1e-30)[:, None]
    ax_ = np.linalg.eigh(N.T @ N)[1][:, 0]
    u = np.cross(ax_, [1, 0, 0] if abs(ax_[0]) < .9 else [0, 1, 0])
    u /= np.linalg.norm(u)
    w = np.cross(ax_, u)
    X, Yy = P @ u, P @ w
    M = np.c_[X, Yy, np.ones(len(X))]
    c = np.linalg.lstsq(M, X ** 2 + Yy ** 2, rcond=None)[0]
    cx, cy = c[0] / 2, c[1] / 2
    rho = float(np.sqrt(max(c[2] + cx ** 2 + cy ** 2, 1e-12)))
    t = P @ ax_
    mrk = cx * u + cy * w + t.mean() * ax_
    return ax_, mrk, rho, float(t.min() - t.mean()), float(t.max() - t.mean())


def ayir(v, Y, A, B):
    """Delik ve swirler geçitlerini duvar yamalarından silindir olarak bulur; geçit hücreleri çıkarılınca kalan ağ
    giriş (anülüs) ve çıkış (alev tüpü) tarafına ayrılır."""
    from scipy.spatial import cKDTree
    n = v.nc
    jet = [k for k, d in Y.items() if d["tip"] == "wall" and "jet" in k.lower()]
    sw = [k for k, d in Y.items() if d["tip"] == "wall" and "swirl" in k.lower()]
    if not jet and not sw:
        raise SystemExit("delik (wall_jets*) ya da swirler (wall_swirler*) duvar yaması yok: açıklıklar ayrılamıyor")
    h = np.cbrt(np.abs(v.V))
    agac = cKDTree(v.cc)
    gecit = []                                           # (tip, eksen, merkez, rho, t0, t1)
    if jet:
        jf = np.concatenate([np.arange(Y[k]["bas"], Y[k]["bas"] + Y[k]["n"]) for k in jet])
        et = _kumeler(v, jf)
        for e in range(et.max() + 1):
            f = jf[et == e]
            if len(f) < 6:
                continue
            gecit.append(("delik",) + _silindir(v.fc[f], v.Sf[f]) + (f,))
    if sw:
        bl = [k for k in sw if "blade" in k.lower()] or sw
        sf = np.concatenate([np.arange(Y[k]["bas"], Y[k]["bas"] + Y[k]["n"]) for k in bl])
        ex = ck.eksen(v, Y)[0]
        P = v.fc[sf]
        t = P @ ex
        mrk0 = P.mean(0)
        d = (P - mrk0) - ((P - mrk0) @ ex)[:, None] * ex
        # merkez: kanat dış uçlarına daire
        u = np.cross(ex, [0, 0, 1] if abs(ex[2]) < .9 else [0, 1, 0])
        u /= np.linalg.norm(u)
        w = np.cross(ex, u)
        X, Yy = d @ u, d @ w
        c = np.linalg.lstsq(np.c_[X, Yy, np.ones(len(X))], X ** 2 + Yy ** 2, rcond=None)[0]
        mrk = mrk0 + c[0] / 2 * u + c[1] / 2 * w
        rr = np.linalg.norm((P - mrk) - ((P - mrk) @ ex)[:, None] * ex, axis=1)
        mrk = mrk - ((mrk @ ex) - t.mean()) * ex
        gecit.append(("swirler", ex, mrk, float(np.percentile(rr, 99.5)), float(t.min() - t.mean()),
                      float(t.max() - t.mean()), sf))
    gi, ci = v.own[ck.sl(Y["inlet"])], v.own[ck.sl(Y["outlet"])]

    def gecit_hucre(tol):
        acik = -np.ones(n, int)
        for i, (tip, ax_, mrk, rho, t0, t1, _) in enumerate(gecit):
            L = max(abs(t0), abs(t1))
            aday = np.array(agac.query_ball_point(mrk, np.hypot(rho, L) + 2.0 + tol * 2), int)
            if not len(aday):
                continue
            q = v.cc[aday] - mrk
            ta = q @ ax_
            rd = np.linalg.norm(q - ta[:, None] * ax_, axis=1)
            m = (rd <= rho + 0.25 * h[aday]) & (ta >= t0 - tol * h[aday]) & (ta <= t1 + tol * h[aday])
            acik[aday[m]] = i
        return acik

    def ayrik(R):
        k = ~R[A] & ~R[B]
        et = connected_components(sparse.coo_matrix((np.ones(k.sum()), (A[k], B[k])), (n, n)), directed=False)[1]
        eg, ec = set(et[gi[~R[gi]]]), set(et[ci[~R[ci]]])
        return not eg & ec, et, eg, ec

    for tol in (0.5, 1.0, 1.5, 2.0):
        acik = gecit_hucre(tol)
        ok, et, eg, ec = ayrik(acik >= 0)
        if ok:
            break
    else:
        # duvar yaması tanınmayan geçit (film yarığı, halka boşluk): giriş ile çıkış arasındaki en küçük alanlı kesit
        # (maksimum akış / minimum kesim, yüz alanı ağırlıklı); kesimin çıkış tarafındaki hücreler yarık açıklığıdır
        from scipy.sparse.csgraph import breadth_first_order, maximum_flow
        tol = 1.0
        acik = gecit_hucre(tol)
        R = acik >= 0
        k = ~R[A] & ~R[B]
        ar = np.r_[np.linalg.norm(v.Sf[:v.ni], axis=1)] if len(A) == v.ni else np.r_[
            np.linalg.norm(v.Sf[:v.ni], axis=1), np.concatenate([np.linalg.norm(v.Sf[ck.sl(d)], axis=1) for kk, d in
                                                                 Y.items() if d["tip"] == "cyclic" and d.get("komsu") in Y
                                                                 and kk < d["komsu"] and Y[d["komsu"]]["n"] == d["n"]])]
        cap = np.maximum((ar[k] * 100).astype(np.int32), 1)
        S_, T_ = n, n + 1
        gu, cu = np.unique(gi), np.unique(ci)
        buyuk = np.int32(10 ** 8)
        G2 = sparse.csr_matrix((np.r_[cap, cap, np.full(len(gu), buyuk), np.full(len(cu), buyuk)].astype(np.int32),
                                (np.r_[A[k], B[k], np.full(len(gu), S_), cu], np.r_[B[k], A[k], gu, np.full(len(cu), T_)])),
                               (n + 2, n + 2))
        G2.sum_duplicates()
        fr = maximum_flow(G2, S_, T_, method="dinic")
        Rz = G2 - fr.flow
        Rz.data[Rz.data < 0] = 0
        Rz.eliminate_zeros()
        ula = np.zeros(n + 2, bool)
        ula[breadth_first_order(Rz, S_, directed=True, return_predecessors=False)] = True
        kes = k & (ula[A] != ula[B])
        yan = np.unique(np.where(ula[A[kes]], B[kes], A[kes]))
        dar = np.zeros(n, bool)
        dar[yan] = True
        ok, et, eg, ec = ayrik(R | dar)
        if not ok:
            global SON_ACIK, SON_GECIT
            SON_ACIK, SON_GECIT = acik, gecit
            raise SystemExit("giriş ve çıkış ayrılamadı: duvarı tanınmayan bir geçit var")
        kk_ = dar[A] & dar[B]
        ek = connected_components(sparse.coo_matrix((np.ones(kk_.sum()), (A[kk_], B[kk_])), (n, n)), directed=False)[1]
        for e in np.unique(ek[dar]):
            m = dar & (ek == e)
            gecit.append(("yarık", None, v.cc[m].mean(0), 0.0, 0.0, 0.0, None))
            acik[m] = len(gecit) - 1
        tol = f"yarık: en küçük kesim {fr.flow_value / 100:.1f} mm2"
    R = acik >= 0
    tup = np.isin(et, list(ec)) & ~R
    dis = np.isin(et, list(eg)) & ~R
    return tup, dis, acik, gecit, tol, jet


def tasarim_hesap(gruplar_o, toplam, swirl, hedef_pz_hava=None, hedef_swirl=None):
    """Hedeflerden ilk tasarım düzeltmesi (doğrusal): PZ hava payı için birinci sıra alanı, swirl için kanat açısı."""
    t = {}
    if hedef_pz_hava is not None:
        pz_hava = sum(g["debi_g_s"] * (g.get("PZye_geri_donen_%") or 0) / 100 for g in gruplar_o if g["tip"] != "swirler") \
            + sum(g["debi_g_s"] for g in gruplar_o if g["tip"] == "swirler")
        t["pz_hava"] = {"hedef_%": hedef_pz_hava, "PZye_giren_hava_g_s": round(pz_hava, 3),
                        "PZye_giren_hava_%": round(100 * pz_hava / toplam, 2)}
        birinci = [g for g in gruplar_o if g["tip"] == "delik" and g.get("PZye_geri_donen_%")]
        if birinci:
            x1 = min(g["x_mm"] for g in birinci)
            sira = [g for g in birinci if abs(g["x_mm"] - x1) < 2]
            etki = sum(g["debi_g_s"] * g["PZye_geri_donen_%"] / 100 for g in sira)
            ka = 1 + (hedef_pz_hava / 100 * toplam - pz_hava) / max(etki, 1e-9)
            t["pz_hava"].update({"ayarlanan_siralar": [g["grup"] for g in sira], "alan_orani": round(ka, 3),
                                 "cap_orani": round(float(np.sqrt(max(ka, 0))), 3) if ka > 0 else None,
                                 "not": "doğrusal ilk tahmin: aynı ΔP ve Cd, geri dönüş payı sabit; alan oranı 0.5-2 "
                                        "dışındaysa tek sırayla ulaşılamaz (swirler ya da ikinci sıra da değişmeli); "
                                        "CFD ile doğrulayın"})
    if hedef_swirl is not None and swirl and swirl.get("kesitler"):
        S0 = max(k["S"] for k in swirl["kesitler"][:3] if k["S"] is not None)
        t["swirl"] = {"hedef": hedef_swirl, "olculen_cikis_maks": S0,
                      "tan_kanat_acisi_orani": round(hedef_swirl / S0, 3) if S0 else None,
                      "not": "S ≈ (2/3)·tanα·(1-(Rg/R)³)/(1-(Rg/R)²): aynı göbek oranında tanα, hedef/ölçülen oranında değişir"}
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vaka")
    ap.add_argument("--kayit")
    ap.add_argument("--zaman", default="son")
    ap.add_argument("--ortalama", action="store_true")
    ap.add_argument("--pz_son", type=float)
    ap.add_argument("--d_sogutma", type=float, default=1.2)
    ap.add_argument("--hedef_pz_hava", type=float)
    ap.add_argument("--hedef_swirl", type=float)
    ap.add_argument("--cikti")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if a.kayit:
        tj = json.loads((ck.KOK / "aerojet/hesap/turlar.json").read_text("utf-8"))[a.kayit]
        case, zaman, ort, ad = ck.KOK / tj["vaka"], str(tj["zaman"]), bool(tj.get("ortalama")), a.kayit.replace(" ", "_")
    else:
        case, ort = Path(a.vaka), a.ortalama
        zaman = ck.son_zaman(case) if a.zaman == "son" else a.zaman
        ad = case.parent.parent.name if case.name == "case" else case.name
    cikti = Path(a.cikti or Path(__file__).resolve().parent / "cikti" / "hava_dagilimi" / ad)
    cikti.mkdir(parents=True, exist_ok=True)
    Y = ck.yamalar(case)
    v = ck.vaka_ac(case, zaman, ort)
    v._debi()
    ex, c0, e1, e2, _ = ck.eksen(v, Y)
    xa, r, th, _, _ = ck.silindirik(v.cc, ex, c0, e1, e2)
    A, B = komsuluk(v, Y)
    tup, dis, acik, gecit, kat, jet = ayir(v, Y, A, B)
    # bağ debileri (A->B yönünde +)
    F = np.concatenate([v.phi[:v.ni]] + [v.phi[ck.sl(d)] for k, d in Y.items() if d["tip"] == "cyclic" and
                                         d.get("komsu") in Y and k < d["komsu"] and Y[d["komsu"]]["n"] == d["n"]])
    # açıklıktan tüpe giren debi
    g1 = (acik[A] >= 0) & tup[B]
    g2 = (acik[B] >= 0) & tup[A]
    ac_id = np.r_[acik[A[g1]], acik[B[g2]]]
    hedef = np.r_[B[g1], A[g2]]
    q = np.r_[F[g1], -F[g2]]                             # + = tüpe giren
    toplam = float(q.sum())
    # açıklık bilgileri
    L = []
    for i in np.unique(ac_id):
        m = ac_id == i
        Q = float(q[m].sum())
        if Q < 1e-3 * toplam:
            continue
        tip, ax_, mrk, rho, t0, t1, _ = gecit[i]
        cx = (v.cc[hedef[m]] * np.abs(q[m])[:, None]).sum(0) / np.abs(q[m]).sum()
        px, pr, pth, _, _ = ck.silindirik(cx[None], ex, c0, e1, e2)
        L.append({"id": int(i), "tip": tip if tip in ("swirler", "yarık") else ("soğutma" if 2 * rho < a.d_sogutma
                                                                                 else "delik"),
                  "x_mm": float(px[0]), "r_mm": float(pr[0]), "aci": float(pth[0]),
                  "d_mm": None if tip == "yarık" else 2 * rho, "q": Q})
    # taraf: alev tüpünün o x'teki ortalama yarıçapına göre
    for d in L:
        m = tup & (np.abs(xa - d["x_mm"]) < 2)
        d["taraf"] = "dış" if d["r_mm"] > np.median(r[m]) else "iç"
    # sıralar
    siralar = []
    for d in sorted([d for d in L if d["tip"] != "swirler"], key=lambda d: (d["tip"], d["taraf"], d["x_mm"])):
        s = siralar[-1] if siralar else None
        if s and s["tip"] == d["tip"] and s["taraf"] == d["taraf"] and abs(d["x_mm"] - s["d"][-1]["x_mm"]) < 1.5:
            s["d"].append(d)
        else:
            siralar.append({"tip": d["tip"], "taraf": d["taraf"], "d": [d]})
    for s in siralar:
        s["x_mm"] = float(np.mean([d["x_mm"] for d in s["d"]]))
    sy = {"dış": 0, "iç": 0}
    for s in sorted(siralar, key=lambda s: s["x_mm"]):
        if s["tip"] == "delik":
            sy[s["taraf"]] += 1
            s["ad"] = ("D" if s["taraf"] == "dış" else "I") + str(sy[s["taraf"]])
        else:
            s["ad"] = ("Y-" if s["tip"] == "yarık" else "S-") + s["taraf"] + f"-x{s['x_mm']:.0f}"
    gruplar = [{"ad": "swirler", "d": [d for d in L if d["tip"] == "swirler"]}] + [{"ad": s["ad"], "d": s["d"]} for s in
                                                                                  siralar]
    gruplar = [g for g in gruplar if g["d"]]
    # PZ sınırı
    x_tup = float(np.percentile(xa[tup], 0.2))
    dl = [s for s in siralar if s["tip"] == "delik"]
    pz_son = a.pz_son if a.pz_son is not None else (min(s["x_mm"] for s in dl) if dl else float(np.percentile(xa[tup], 30)))
    sinirlar = [x_tup, pz_son] + sorted({round(s["x_mm"], 1) for s in dl if s["x_mm"] > pz_son + 1}) + [float(xa[tup].max())]
    # taşınım (alev tüpü)
    I = np.nonzero(tup)[0]
    n = len(I)
    gi = -np.ones(v.nc, int)
    gi[I] = np.arange(n)
    k = tup[A] & tup[B]
    U_, D_, FF = np.where(F[k] >= 0, A[k], B[k]), np.where(F[k] >= 0, B[k], A[k]), np.abs(F[k])
    gir = q > 0
    hh = gi[hedef[gir]]
    qg = q[gir]
    Din = np.bincount(gi[D_], FF, n) + np.bincount(hh, qg, n)
    Din[Din == 0] = 1
    M = sparse.eye(n, format="csr") - sparse.csr_matrix((FF / Din[gi[D_]], (gi[D_], gi[U_])), (n, n))
    il = spilu(M.tocsc(), drop_tol=1e-4, fill_factor=10)
    P = LinearOperator(M.shape, il.solve)
    w = (v.al("rho") * v.V)[I] if v.al("rho") is not None else v.V[I]
    x_i = xa[I]
    hedef_g = np.r_[hedef]
    C = {}
    for g in gruplar:
        ids = {d["id"] for d in g["d"]}
        mm = gir & np.isin(ac_id, list(ids))
        b = np.bincount(gi[hedef_g[mm]], q[mm], n) / Din
        c, inf = gmres(M, b, rtol=1e-7, restart=80, maxiter=40, M=P)
        C[g["ad"]] = np.clip(c, 0, 1)
    Ctop = sum(C.values())
    # bölgeler
    bolge = []
    for j in range(len(sinirlar) - 1):
        m = (x_i >= sinirlar[j]) & (x_i < sinirlar[j + 1])
        if not m.any():
            continue
        e = {"bolge": "PZ" if j == 0 else ("son" if j == len(sinirlar) - 2 else f"{j}"), "x_mm": [round(sinirlar[j], 1),
                                                                                                  round(sinirlar[j + 1], 1)]}
        e["kaynak_%"] = {ad_: round(100 * float(np.average(c[m], weights=w[m])), 2) for ad_, c in C.items()}
        e["kapanis_%"] = round(100 * float(np.average(Ctop[m], weights=w[m])), 2)
        Z = v.al("Zmean")
        if Z is not None:
            zz = float(np.average(Z[I][m], weights=w[m]))
            e["fi"] = round(zz / max(1 - zz, 1e-9) * AFR, 3)
        bolge.append(e)
    # PZ'ye geri dönen pay: PZ sınırından -x yönünde geçen grup debisi / grup debisi
    kk = tup[A] & tup[B] & ((xa[A] < pz_son) != (xa[B] < pz_son))
    Ak, Bk, Fk = A[kk], B[kk], F[kk]
    yukari = np.where(Fk >= 0, Ak, Bk)
    asagi = np.where(Fk >= 0, Bk, Ak)
    ters = xa[asagi] < xa[yukari]
    gruplar_o = []
    for g in gruplar:
        Q = sum(d["q"] for d in g["d"])
        geri = float((C[g["ad"]][gi[yukari[ters]]] * np.abs(Fk[ters])).sum())
        o = {"grup": g["ad"], "tip": g["d"][0]["tip"], "taraf": g["d"][0].get("taraf"), "adet": len(g["d"]),
             "x_mm": round(float(np.mean([d["x_mm"] for d in g["d"]])), 2), "debi_g_s": round(Q, 3),
             "pay_%": round(100 * Q / toplam, 2)}
        dm = [d["d_mm"] for d in g["d"] if d["d_mm"]]
        if dm:
            o["d_esdeger_mm"] = round(float(np.mean(dm)), 2)
        if g["d"][0]["tip"] != "swirler":
            o["PZye_geri_donen_%"] = round(100 * geri / Q, 1) if o["x_mm"] >= pz_son - 1 else None
        gruplar_o.append(o)
    # swirl sayısı
    swirl = None
    sg = [g_ for g_ in gecit if g_[0] == "swirler"]
    if sg:
        _, _, mrk, Rr, t0, t1, _ = sg[0]
        xe = float((mrk - c0) @ ex + t1)                 # kanat çıkışı
        U = v.al("U", 3)
        rho = v.al("rho") if v.al("rho") is not None else np.ones(v.nc)
        h = np.cbrt(np.abs(v.V))
        swirl = {"eksen_merkezi_mm": [round(float(t), 2) for t in mrk], "cikis_x_mm": round(xe, 2),
                 "R_mm": round(Rr, 2), "kesitler": []}
        for dx in (0.0, 1.0, 3.0, 6.0, 10.0):
            x0 = xe + dx
            s = ck.kesen_hucreler(v, ex, x0 + c0 @ ex)
            dv = v.cc - mrk
            dv = dv - (dv @ ex)[:, None] * ex
            rr_ = np.linalg.norm(dv, axis=1)
            s &= rr_ <= Rr
            if s.sum() < 10:
                continue
            er = dv[s] / np.maximum(rr_[s], 1e-9)[:, None]
            et = np.cross(ex, er)
            ux = U[s] @ ex
            ut = np.einsum("ij,ij->i", U[s], et)
            dA = v.V[s] / h[s]
            Gt = float((rho[s] * ux * ut * rr_[s] * 1e-3 * dA).sum())
            Gx = float((rho[s] * ux * ux * dA).sum()) * Rr * 1e-3
            swirl["kesitler"].append({"x_mm": round(x0, 2), "S": round(abs(Gt / Gx), 4) if Gx else None,
                                      "yon": "+" if Gt > 0 else "-", "geri_akis_%": round(100 * float(
                                          (dA * (ux < 0)).sum() / dA.sum()), 1)})
    tasarim = tasarim_hesap(gruplar_o, toplam, swirl, a.hedef_pz_hava, a.hedef_swirl)
    rapor = {"vaka": str(case), "zaman": zaman, "ayrim_toleransi_h": kat, "gecit_sayisi": len(gecit), "tup_hucre": int(tup.sum()),
             "toplam_tupe_giren_g_s": round(toplam, 3), "cikis_g_s": round(float(v.phi[ck.sl(Y["outlet"])].sum()), 3),
             "pz_son_x_mm": round(pz_son, 2), "gruplar": gruplar_o, "bolgeler": bolge, "swirl": swirl, "tasarim": tasarim,
             "resimler": []}
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(1, 2, figsize=(15, 4.5))
    ax[0].scatter(xa[tup][::7], r[tup][::7], s=0.3, c="0.85")
    for g in gruplar:
        for d in g["d"]:
            ax[0].scatter(d["x_mm"], d["r_mm"], s=20 + 400 * d["q"] / toplam)
            ax[0].annotate(g["ad"], (d["x_mm"], d["r_mm"]), fontsize=7)
    ax[0].axvline(pz_son, color="k", ls="--")
    ax[0].set_xlabel("x [mm]")
    ax[0].set_ylabel("r [mm]")
    ax[0].set_title("Açıklıklar (nokta boyu ∝ debi), kesikli çizgi PZ sonu")
    ad_l = list(C)
    alt = np.zeros(len(bolge))
    for ad_ in ad_l:
        y = np.array([e["kaynak_%"][ad_] for e in bolge])
        ax[1].bar(range(len(bolge)), y, bottom=alt, label=ad_)
        alt += y
    ax[1].set_xticks(range(len(bolge)), [f"{e['bolge']}\n{e['x_mm'][0]:.0f}-{e['x_mm'][1]:.0f}" for e in bolge], fontsize=7)
    ax[1].set_ylabel("kütle %")
    ax[1].set_title("Bölgelerdeki gazın kaynağı")
    ax[1].legend(fontsize=6, ncol=2)
    fig.tight_layout()
    p = cikti / "hava_dagilimi.png"
    fig.savefig(p, dpi=110)
    plt.close(fig)
    rapor["resimler"].append(str(p))
    (cikti / "hava_dagilimi.json").write_text(json.dumps(rapor, ensure_ascii=False, indent=1), "utf-8")
    print(json.dumps({k: rapor[k] for k in ("ayrim_toleransi_h", "toplam_tupe_giren_g_s", "cikis_g_s", "pz_son_x_mm",
                                             "gruplar", "swirl", "tasarim")}, ensure_ascii=False))
    print(json.dumps(bolge[:2], ensure_ascii=False))


if __name__ == "__main__":
    main()
