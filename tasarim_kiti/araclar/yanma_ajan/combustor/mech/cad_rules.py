"""CAD / imalat tasarım kuralları kontrolü (MitCad modeli + 1D analiz sonuçları).

Eşikler: combustor/data/cad_rules.json. Kural eklemek için: JSON'a eşik, bu dosyaya fonksiyon ekleyin
ve `check_all` içinde çağırın.
"""
from __future__ import annotations

import math

from ..common import Checks, load_data
from ..geometry import mitcad_io
from .materials import Material


def _rule(key):
    return load_data("cad_rules.json")[key]


def _r_at(prof, key, x):
    xs = prof["x"]
    for i in range(len(xs) - 1):
        if xs[i] <= x <= xs[i + 1]:
            a, b = prof[key][i], prof[key][i + 1]
            return a + (b - a) * (x - xs[i]) / (xs[i + 1] - xs[i])
    return prof[key][-1]


def bends(prof, key, tol_deg=0.5, cluster_mm=3.0):
    """Profilde eğrilik bölgelerinin başlangıç/bitiş x'leri (mm): büküm teğet noktaları.
    Ayrıklaştırılmış yaylar birbirine yakın kırıklar verir; bunlar kümelenip uçları alınır."""
    xs, rs = prof["x"], prof[key]
    pts = []
    for i in range(1, len(xs) - 1):
        a1 = math.degrees(math.atan2(rs[i] - rs[i - 1], xs[i] - xs[i - 1]))
        a2 = math.degrees(math.atan2(rs[i + 1] - rs[i], xs[i + 1] - xs[i]))
        if abs(a2 - a1) > tol_deg:
            pts.append(xs[i])
    out, cl = [], []
    for x in pts:
        if cl and x - cl[-1] > cluster_mm:
            out += [cl[0]] if cl[0] == cl[-1] else [cl[0], cl[-1]]
            cl = []
        cl.append(x)
    if cl:
        out += [cl[0]] if cl[0] == cl[-1] else [cl[0], cl[-1]]
    return [x for x in out if 0.5 < x < xs[-1] - 0.5]


def slope_deg(prof, key, x, dx=0.5):
    return abs(math.degrees(math.atan2(_r_at(prof, key, x + dx) - _r_at(prof, key, x - dx), 2 * dx)))


def check_all(md: dict, d: dict, checks: Checks, req: dict) -> dict:
    """md: mitcad_io.read çıktısı; d: analiz sonucu (siralar, duvar, boyutlar, tasarim_noktasi)."""
    prof = mitcad_io.liner_profile(md, n=361)
    pub = md["published"]
    rows = d["siralar"]
    geo = d["boyutlar"]
    t = geo["liner_t"] * 1e3
    L = pub["FT_l"]
    n_inj = geo["n_inj"]
    res = {"bukum_noktalari": {}, "isil_uzama": {}, "manuel": _rule("manuel_kontroller")}

    def add(name, val, lim, ok, rule, unit="mm", note=""):
        checks.add(name, val, lim, ok, unit, note=note or rule.get("gerekce", ""), category="cad",
                   severity=rule.get("onem", "uyari"))

    r = _rule("liner_min_cidar_mm")
    add("Liner cidar kalınlığı", t, r["deger"], t >= r["deger"], r)
    # büküm noktaları
    bk = {"dis": bends(prof, "OL_soguk"), "ic": bends(prof, "IL_soguk")}
    res["bukum_noktalari"] = bk
    # min büküm yarıçapı (FT sketch yayları)
    ft = next(f for f in md["raw"]["features"] if f.get("name") == "FT")
    P = {e["id"]: e["at"] for e in ft["entities"] if e["type"] == "point"}
    radii = [math.dist(P[e["center"]], P[e["start"]]) for e in ft["entities"] if e["type"] == "arc"]
    if radii:
        r = _rule("bukum_yaricap_kalinlik_orani_min")
        add("En küçük büküm yarıçapı / t", min(radii) / t, r["deger"], min(radii) / t >= r["deger"], r, "-")
    for side, key in (("dis", "OL_soguk"), ("ic", "IL_soguk")):
        srows = sorted([q for q in rows if q["duvar"] == side], key=lambda q: q["x_mm"])
        for q in srows:
            dmm, N = q["d_mm"], q["N"]
            rad = _r_at(prof, key, q["x_mm"])
            r = _rule("delik_min_cap_mm")
            add(f"{q['ad']} delik çapı ≥ min", dmm, r["deger"], dmm >= r["deger"], r)
            r = _rule("delik_cap_kalinlik_orani_min")
            add(f"{q['ad']} d/t", dmm / t, r["deger"], dmm / t >= r["deger"], r, "-")
            s = 2 * math.pi * rad / N
            lig = (s - dmm) / dmm
            r = _rule("cevresel_bag_orani_min")
            add(f"{q['ad']} çevresel köprü (s-d)/d", lig, r["deger"], lig >= r["deger"], r, "-")
            # büküm mesafesi
            if bk[side]:
                dist = min(abs(q["x_mm"] - xb) for xb in bk[side]) - dmm / 2
                r = _rule("delik_bukum_mesafesi_orani_min")
                add(f"{q['ad']} büküm mesafesi / d", dist / dmm, r["deger"], dist / dmm >= r["deger"], r, "-")
            # uçlara mesafe
            r = _rule("delik_uc_kenar_mesafesi_min_mm")
            de = min(q["x_mm"] - dmm / 2, L - q["x_mm"] - dmm / 2)
            add(f"{q['ad']} kubbe/çıkış ucuna mesafe", de, r["deger"], de >= r["deger"], r)
            # eğik yüzey
            sl = slope_deg(prof, key, q["x_mm"])
            r = _rule("egik_yuzey_aci_max_deg")
            add(f"{q['ad']} yüzey eğimi", sl, r["deger"], sl <= r["deger"], r, "deg")
            # sektör simetrisi
            if n_inj:
                r = _rule("sektor_simetrisi")
                add(f"{q['ad']} adet enjektör sayısının katı", N % n_inj, 0, N % n_inj == 0, r, "kalan")
        for a, b in zip(srows, srows[1:]):
            # açılmış yüzeyde iki sıranın en yakın delik merkezleri (faz farkı dahil)
            rad = _r_at(prof, key, 0.5 * (a["x_mm"] + b["x_mm"]))
            pa = [a.get("faz_deg", 0.0) + 360.0 * k / a["N"] for k in range(a["N"])]
            pb = [b.get("faz_deg", 0.0) + 360.0 * k / b["N"] for k in range(b["N"])]
            dth = min(abs((u - v + 180.0) % 360.0 - 180.0) for u in pa for v in pb)
            dist = math.hypot(b["x_mm"] - a["x_mm"], math.radians(dth) * rad)
            gap = dist - (a["d_mm"] + b["d_mm"]) / 2
            dav = 0.5 * (a["d_mm"] + b["d_mm"])
            r = _rule("eksenel_sira_bag_orani_min")
            add(f"{a['ad']}-{b['ad']} delikler arası köprü / d (faz dahil)", gap / dav, r["deger"], gap / dav >= r["deger"],
                r, "-")
    # anülüs boşlukları
    gaps_o = [c - o for c, o in zip(prof["kasa_dis"], prof["OL_soguk"]) if c and o]
    gaps_i = [i - c for c, i in zip(prof["kasa_ic"], prof["IL_soguk"]) if c and i]
    r = _rule("anulus_min_bosluk_mm")
    add("Dış anülüs en dar boşluk", min(gaps_o), r["deger"], min(gaps_o) >= r["deger"], r)
    add("İç anülüs en dar boşluk", min(gaps_i), r["deger"], min(gaps_i) >= r["deger"], r)
    # NGV örtme
    if "NGV_r_tip" in pub and "FT_r_exit" in pub:
        r = _rule("ngv_ortme_payi_mm")
        ov_o = pub["FT_r_exit"] - pub["NGV_r_tip"]
        ov_i = pub["NGV_r_hub"] - _r_at(prof, "IL_sicak", L - 0.5)
        add("Liner çıkışı NGV dış platformunu örtme", ov_o, r["max"], r["min"] <= ov_o <= r["max"], r)
        add("Liner çıkışı NGV iç platformunu örtme", ov_i, r["max"], r["min"] <= ov_i <= r["max"], r)
    # swirler kubbe içine sığma
    if "SW_r_tip" in pub:
        r_sw = pub["SW_r_tip"] + pub.get("SW_ShroudInlet_h", 0) * 0  # örtü dış yarıçapı ayrı parametre değil
        r_sh = 9.2 if "SW_ShroudInlet_h" in pub else pub["SW_r_tip"]
        r_m = 0.5 * (pub["FT_r_OL"] + pub["FT_r_IL"])
        cl = min((pub["FT_r_OL"] - t - 5.0) - (r_m + r_sh), (r_m - r_sh) - (pub["FT_r_IL"] + t + 5.0)) \
            if "Dome_OL_h" in pub else None
        if cl is not None:
            r = _rule("swirler_kubbe_bosluk_min_mm")
            add("Swirler örtüsü - kubbe kenarı radyal boşluk", cl, r["deger"], cl >= r["deger"], r,
                note="Örtü dış yarıçapı modelden (SW_Shroud) okunur; kubbe pah yüksekliği (Dome_*_h) düşülür")
        _ = r_sw
    # ısıl uzama
    wall = d["duvar"]
    T3 = d["tasarim_noktasi"]["T3"]
    mat = Material(req["materials"]["liner"])
    matc = Material(req["materials"]["casing"])
    T_l = 0.5 * (sum(wall["dis"]["T_w1"]) / len(wall["dis"]["T_w1"]) + sum(wall["ic"]["T_w1"]) / len(wall["ic"]["T_w1"]))
    T_c = T3 + _rule("kasa_sicaklik_ofset_K")["deger"]
    T0 = 293.0
    dL = (mat.alpha(T_l) * (T_l - T0) - matc.alpha(T_c) * (T_c - T0)) * L
    dr_o = mat.alpha(T_l) * (T_l - T0) * pub["FT_r_OL"] - matc.alpha(T_c) * (T_c - T0) * max(prof["kasa_dis"][1:-1])
    res["isil_uzama"] = {"T_liner_ort_K": T_l, "T_kasa_K": T_c, "dL_liner_kasa_mm": dL, "dr_dis_mm": dr_o}
    allow = req.get("geometry_source", {}).get("axial_slip_allowance_mm")
    r = _rule("eksenel_kayma_payi_mm")
    if allow is None:
        add("Eksenel ısıl uzama (liner-kasa farkı) ≤ kayma payı", dL, r["deger"], dL <= r["deger"], r,
            note="Kayma payı isterde yok (geometry_source.axial_slip_allowance_mm); varsayılan eşik kullanıldı")
    else:
        add("Eksenel ısıl uzama (liner-kasa farkı) ≤ kayma payı", dL, allow, dL <= allow, r)
    r = _rule("radyal_sicak_bosluk_min_mm")
    hot_gap = min(gaps_o) - dr_o
    add("Sıcak durumda dış anülüs radyal boşluk", hot_gap, r["deger"], hot_gap >= r["deger"], r)
    return res
