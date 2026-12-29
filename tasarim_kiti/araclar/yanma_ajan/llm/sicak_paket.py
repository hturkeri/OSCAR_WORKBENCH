"""sicak_paket.py: OTDF'yi büyüten sıcak gaz paketlerinin flame tube içindeki kök nedenini bulur (geometriden bağımsız).

    <ANSYS .venv python> llm/sicak_paket.py --vaka <case> [--zaman son] [--ortalama] [--cikti klasör]
    ya da --kayit "Tur 13 ortalama"

Yöntem (yalnız yüz debileri phi, T, Zmean ve isteğe bağlı cNorm kullanılır; sabit koordinat, delik listesi yok):
 1. Sıcak paket: çıkış yamasında T >= T4 + 0.5 (T_maks - T4) olan yüzler.
 2. Ters (eşlenik) taşınım: her hücre için h = "bu hücreden geçen gazın sıcak pakete çıkma olasılığı".
    h_P = Σ_çıkan (F_f / O_P) h_aşağı + (sıcak çıkış debisi)/O_P ; periyodik (cyclic) yüzler de bağdır. GMRES + ILU.
 3. Hava girişleri: akışın Z < Zc hücresinden Z >= Zc hücresine geçtiği yüzler (yakıt taşıyan bölgeye hava girişi;
    delik jetleri, swirler havası ve film havası kendiliğinden bulunur). Her giriş F·h ile sıcak pakete katkı verir.
 4. Paket izi: eksen boyunca dilimlerde h·debi ağırlıklı Z, T, cNorm, bağıl yarıçap r* (yakıt bölgesinin iç-dış
    sınırına göre 0-1) ve açı; aynı dilimde bütün yakıt bölgesinin ortalamasıyla karşılaştırılır.
 5. Kök neden göstergeleri (sayılar; kararı ajan verir):
    zengin_paket          paketin çıkıştaki Z'si / çıkış ortalama Z (>1.1: paket az hava almış)
    hava_payi_dilimler    her dilimde giren havanın sıcak pakete giden payı / paketin çıkış debi payı
                           (<<1: o dilimin havası paketi ıskalıyor; dilimin açısı ve tarafı verilir)
    nufuz                 seyreltme dilimlerinde paketin r* değeri (0.3-0.7: jetler merkeze ulaşmıyor)
    jet_arasi             paketin açısındaki hava girişi yoğunluğu / dilim ortalaması (<0.5: jetler arası boşluk)
    duvar                 çıkışta paketin r* değeri (<0.15 ya da >0.85: duvar boyunca sıcak gaz)
    gec_yanma             paketin çıkıştaki cNorm'u (<0.95: yanma çıkışa kadar sürüyor)
    kaynak_aci            paketin yakıtın ilk göründüğü dilimdeki açısı, yakıt merkezine göre (sprey/swirler asimetrisi)
Dosyaları yalnız okur.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from scipy import sparse
from scipy.sparse.linalg import LinearOperator, gmres, spilu

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cfd_kesit as ck  # noqa: E402

Z_C = 0.005  # yakıt taşıyan bölge eşiği (φ ≈ 0.075)


def aci_ort(t, w, per):
    """Sektör periyoduna göre dairesel ortalama: periyodik sınırı aşan paket tek paket sayılır."""
    z = np.average(np.exp(2j * np.pi * t / per), weights=w)
    return float(np.angle(z) * per / (2 * np.pi))


def baglar(v, Y):
    a, b, F = [v.own[:v.ni]], [v.nei], [v.phi[:v.ni]]
    goruldu = set()
    for k, d in Y.items():
        if d["tip"] == "cyclic" and "komsu" in d and k not in goruldu and d["komsu"] in Y:
            d2 = Y[d["komsu"]]
            goruldu |= {k, d["komsu"]}
            if d2["n"] == d["n"]:
                a.append(v.own[ck.sl(d)])
                b.append(v.own[ck.sl(d2)])
                F.append(v.phi[ck.sl(d)])
    a, b, F = np.concatenate(a), np.concatenate(b), np.concatenate(F)
    return np.where(F >= 0, a, b), np.where(F >= 0, b, a), np.abs(F)   # yukarı, aşağı, debi


def eslenik(v, Y, U, D, F, sicak):
    n = v.nc
    so = ck.sl(Y["outlet"])
    fo = np.maximum(v.phi[so], 0)
    oc = v.own[so]
    O = np.bincount(U, F, n) + np.bincount(oc, fo, n)
    O[O <= 0] = 1e-30
    b = np.bincount(oc, fo * sicak, n) / O
    M = sparse.eye(n, format="csr") - sparse.csr_matrix((F / O[U], (U, D)), (n, n))
    il = spilu(M.tocsc(), drop_tol=1e-4, fill_factor=10)
    h, inf = gmres(M, b, rtol=1e-7, restart=80, maxiter=40, M=LinearOperator(M.shape, il.solve))
    return np.clip(h, 0, 1), O, inf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vaka")
    ap.add_argument("--kayit")
    ap.add_argument("--zaman", default="son")
    ap.add_argument("--ortalama", action="store_true")
    ap.add_argument("--dilim", type=int, default=12)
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
    cikti = Path(a.cikti or Path(__file__).resolve().parent / "cikti" / "sicak_paket" / ad)
    cikti.mkdir(parents=True, exist_ok=True)
    Y = ck.yamalar(case)
    v = ck.vaka_ac(case, zaman, ort)
    v._debi()
    T, Z = v.al("T"), v.al("Zmean")
    if T is None or Z is None:
        raise SystemExit("T ya da Zmean alanı yok (yanmasız koşu?)")
    cN = v.al("cNorm")
    ex, c0, e1, e2, _ = ck.eksen(v, Y)
    xa, r, th, _, _ = ck.silindirik(v.cc, ex, c0, e1, e2)
    so, si = ck.sl(Y["outlet"]), ck.sl(Y["inlet"])
    fo = np.maximum(v.phi[so], 0)
    To = T[v.own[so]]
    Zo = Z[v.own[so]]
    T3 = float(np.average(T[v.own[si]], weights=np.maximum(-v.phi[si], 1e-30)))
    T4 = float(np.average(To, weights=fo))
    Tm = float(To.max())
    if T4 - T3 < 50:
        raise SystemExit("yanmasız koşu: sıcak paket analizi anlamsız")
    sicak = (To >= T4 + 0.5 * (Tm - T4)).astype(float)
    pay = float((fo * sicak).sum() / fo.sum())
    U_, D_, F_ = baglar(v, Y)
    h, O, inf = eslenik(v, Y, U_, D_, F_, sicak)
    akis = O * h                                  # sıcak pakete giden debi, hücre başına [g/s]
    fx, fr, fth, _, _ = ck.silindirik(v.fc, ex, c0, e1, e2)
    xo = float(np.average(fx[so], weights=fo))
    xi = float(np.average(fx[si], weights=np.maximum(-v.phi[si], 1e-30)))
    yak = Z >= Z_C
    x0 = float(np.percentile(xa[yak], 0.5))
    kenar = np.linspace(x0, xo, a.dilim + 1)
    # hava girişleri
    g = (Z[U_] < Z_C) & (Z[D_] >= Z_C)
    gF, gh = F_[g], h[D_[g]]
    gp = 0.5 * (v.cc[U_[g]] + v.cc[D_[g]])
    gx, gr, gth, _, _ = ck.silindirik(gp, ex, c0, e1, e2)
    sek_gen = float(th.max() - th.min())
    per = 360.0 / max(1, round(360.0 / sek_gen)) if sek_gen < 300 else 360.0   # sektör periyodu
    dil = []
    for i in range(a.dilim):
        m = yak & (xa >= kenar[i]) & (xa < kenar[i + 1])
        if m.sum() < 20:
            continue
        w = O[m]
        wp = akis[m]
        r5, r95 = np.percentile(r[m], [5, 95])
        rs = (r[m] - r5) / max(r95 - r5, 1e-9)
        d = {"x_mm": round(float(0.5 * (kenar[i] + kenar[i + 1])), 1)}
        if wp.sum() > 1e-9:
            d.update({"paket_Z": round(float(np.average(Z[m], weights=wp)), 4),
                      "bolge_Z": round(float(np.average(Z[m], weights=w)), 4),
                      "paket_T_K": round(float(np.average(T[m], weights=wp)), 1),
                      "bolge_T_K": round(float(np.average(T[m], weights=w)), 1),
                      "paket_r_yildiz": round(float(np.average(rs, weights=wp)), 3),
                      "paket_aci_derece": round(aci_ort(th[m], wp, per), 1),
                      "paket_debi_payi": round(float(wp.sum() / w.sum()), 4)})
            if cN is not None:
                d["paket_cNorm"] = round(float(np.average(cN[m], weights=wp)), 3)
        k = (gx >= kenar[i]) & (gx < kenar[i + 1])
        if gF[k].sum() > 1e-6:
            rg = (gr[k] - r5) / max(r95 - r5, 1e-9)
            d["hava_g_s"] = round(float(gF[k].sum()), 3)
            d["hava_pakete_payi_orani"] = round(float((gF[k] * gh[k]).sum() / gF[k].sum() / max(pay, 1e-9)), 3)
            d["hava_taraf"] = {"iç": round(float(gF[k][rg < 0.35].sum() / gF[k].sum()), 2),
                               "orta": round(float(gF[k][(rg >= 0.35) & (rg <= 0.65)].sum() / gF[k].sum()), 2),
                               "dış": round(float(gF[k][rg > 0.65].sum() / gF[k].sum()), 2)}
            if "paket_aci_derece" in d:
                pa = d["paket_aci_derece"]
                ac = np.abs((gth[k] - pa + per / 2) % per - per / 2) < per / 16
                d["jet_yogunluk_oran"] = round(float(gF[k][ac].sum() / gF[k].sum() / (1 / 8)), 2)
        dil.append(d)
    # göstergeler
    paket_dil = [d for d in dil if "paket_Z" in d]
    son = paket_dil[-1] if paket_dil else {}
    sey = [d for d in paket_dil if d["x_mm"] >= x0 + 0.55 * (xo - x0)]
    gost = {"zengin_paket": round(float(np.average(Zo, weights=fo * sicak) / np.average(Zo, weights=fo)), 3),
            "nufuz_r_yildiz_seyreltme": round(float(np.mean([d["paket_r_yildiz"] for d in sey])), 3) if sey else None,
            "jet_arasi_min": min((d["jet_yogunluk_oran"] for d in sey if "jet_yogunluk_oran" in d), default=None),
            "duvar_r_yildiz_cikis": son.get("paket_r_yildiz"),
            "gec_yanma_cNorm_cikis": son.get("paket_cNorm"),
            "kaynak_aci_derece": paket_dil[0]["paket_aci_derece"] if paket_dil else None,
            "iskalayan_hava_dilimleri": [{"x_mm": d["x_mm"], "oran": d["hava_pakete_payi_orani"], "hava_g_s": d["hava_g_s"],
                                          "taraf": max(d["hava_taraf"], key=d["hava_taraf"].get)}
                                         for d in dil if d.get("hava_pakete_payi_orani", 9) < 0.75 and d["hava_g_s"] > 0.02 *
                                         gF.sum()]}
    neden = []
    if gost["zengin_paket"] > 1.1:
        neden.append("karışım eksikliği: sıcak paket çıkışa ortalamadan %{:.0f} fazla yakıt kesriyle (az hava almış) "
                     "ulaşıyor".format(100 * (gost["zengin_paket"] - 1)))
    if gost["nufuz_r_yildiz_seyreltme"] is not None and 0.35 <= gost["nufuz_r_yildiz_seyreltme"] <= 0.65:
        neden.append("seyreltme jetleri merkeze ulaşmıyor: paket seyreltme bölgesinde kanal ortasından geçiyor")
    if gost["jet_arasi_min"] is not None and gost["jet_arasi_min"] < 0.5:
        neden.append("jetler arası açısal boşluk: paketin geçtiği açıda hava girişi dilim ortalamasının yarısından az")
    if gost["duvar_r_yildiz_cikis"] is not None and not 0.15 <= gost["duvar_r_yildiz_cikis"] <= 0.85:
        neden.append("sıcak gaz duvar boyunca: paket çıkışta {} duvara yakın".format(
            "iç" if gost["duvar_r_yildiz_cikis"] < 0.15 else "dış"))
    if gost["gec_yanma_cNorm_cikis"] is not None and gost["gec_yanma_cNorm_cikis"] < 0.95:
        neden.append("geç yanma: paket çıkışta tam yanmamış (cNorm {})".format(gost["gec_yanma_cNorm_cikis"]))
    if gost["iskalayan_hava_dilimleri"]:
        neden.append("bazı dilimlerin havası paketi ıskalıyor: " + ", ".join(
            "x={x_mm} mm ({taraf}, oran {oran})".format(**k) for k in gost["iskalayan_hava_dilimleri"]))
    otdf = (Tm - T4) / (T4 - T3)
    if otdf <= 0.25:
        neden.insert(0, "OTDF 0.25 hedefinin altında; aşağıdakiler yalnız bilgi amaçlı")
    rapor = {"vaka": str(case), "zaman": zaman, "T3_K": round(T3, 1), "T4_K": round(T4, 1), "T_maks_K": round(Tm, 1),
             "OTDF": round((Tm - T4) / (T4 - T3), 4), "sicak_paket_debi_payi": round(pay, 4),
             "esik_K": round(T4 + 0.5 * (Tm - T4), 1), "eslenik_cozum": "yakınsadı" if inf == 0 else f"yakınsamadı ({inf})",
             "x_giris_mm": round(xi, 1), "x_cikis_mm": round(xo, 1), "x_yakit_basi_mm": round(x0, 1),
             "toplam_hava_girisi_g_s": round(float(gF.sum()), 3), "gostergeler": gost, "olasi_nedenler": neden,
             "dilimler": dil, "resimler": []}
    # resimler
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(1, 3, figsize=(17, 4.8))
    ofx, ofr, ofth, oa, ob = ck.silindirik(v.fc[so], ex, c0, e1, e2)
    hf = np.sqrt(np.linalg.norm(v.Sf[so], axis=1))
    im = ck.ciz_panel(ax[0], ob, oa, To, hf, T3, Tm, "inferno")
    if im is not None:
        fig.colorbar(im, ax=ax[0], label="T [K]")
    ax[0].tricontour(ob, oa, sicak, levels=[0.5], colors="c", linewidths=1.2)
    ax[0].set_title(f"Çıkış T, sıcak paket (camgöbeği), OTDF {rapor['OTDF']:.3f}")
    s = (akis > 0.02 * akis.max())
    ax[1].scatter(xa[s], r[s], c=h[s], s=1, cmap="viridis", vmin=0, vmax=1)
    kk = gF * gh > 0.002 * (gF * gh).max()
    ax[1].scatter(gx[kk], gr[kk], c="r", s=2, label="pakete giren hava")
    ax[1].set_xlabel("x [mm]")
    ax[1].set_ylabel("r [mm]")
    ax[1].set_title("Paketin akış tüpü (h) ve beslediği hava girişleri")
    ax[1].legend(loc="upper left", markerscale=4)
    ax[2].scatter(xa[s], th[s], c=h[s], s=1, cmap="viridis", vmin=0, vmax=1)
    k2 = gF > 0.002 * gF.max()
    ax[2].scatter(gx[k2], gth[k2], c="0.6", s=1, label="bütün hava girişleri")
    ax[2].scatter(gx[kk], gth[kk], c="r", s=2, label="pakete giren")
    ax[2].set_xlabel("x [mm]")
    ax[2].set_ylabel("θ [°]")
    ax[2].set_title("Açısal iz: paket ve hava girişleri")
    ax[2].legend(loc="upper left", markerscale=4)
    fig.tight_layout()
    p = cikti / "sicak_paket.png"
    fig.savefig(p, dpi=110)
    plt.close(fig)
    rapor["resimler"].append(str(p))
    fig, ax = plt.subplots(1, 2, figsize=(12, 4))
    X = [d["x_mm"] for d in paket_dil]
    ax[0].plot(X, [d["paket_T_K"] for d in paket_dil], "r-o", label="paket")
    ax[0].plot(X, [d["bolge_T_K"] for d in paket_dil], "k--", label="yakıt bölgesi ort.")
    ax[0].set_ylabel("T [K]")
    a2 = ax[0].twinx()
    a2.plot(X, [d["paket_Z"] for d in paket_dil], "m-s", ms=3, label="paket Z")
    a2.plot(X, [d["bolge_Z"] for d in paket_dil], "m:", label="bölge Z")
    a2.set_ylabel("Z")
    ax[0].legend(loc="upper left")
    ax[0].set_xlabel("x [mm]")
    ax[0].set_title("Paket geçmişi")
    Xh = [d["x_mm"] for d in dil if "hava_pakete_payi_orani" in d]
    ax[1].bar(Xh, [d["hava_pakete_payi_orani"] for d in dil if "hava_pakete_payi_orani" in d],
              width=0.7 * (kenar[1] - kenar[0]))
    ax[1].axhline(1, color="k", ls="--")
    ax[1].set_xlabel("x [mm]")
    ax[1].set_ylabel("havanın pakete payı / paket debi payı")
    ax[1].set_title("<1: o dilimin havası paketi ıskalıyor")
    fig.tight_layout()
    p = cikti / "sicak_paket_gecmis.png"
    fig.savefig(p, dpi=110)
    plt.close(fig)
    rapor["resimler"].append(str(p))
    (cikti / "sicak_paket.json").write_text(json.dumps(rapor, ensure_ascii=False, indent=1), "utf-8")
    print(json.dumps({k: rapor[k] for k in ("OTDF", "sicak_paket_debi_payi", "eslenik_cozum", "gostergeler",
                                             "olasi_nedenler")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
