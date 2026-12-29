"""Annular yanma odası meridyen geometrisi, zarf kontrolleri ve dışa aktarım (JSON, CSV, SVG).

Koordinatlar: x eksenel (m), x=0 liner kubbe yüzü; r yarıçap (m). Akış +x yönünde.
"""
from __future__ import annotations

import math

from ..common import Checks


def build(req, geo, holes, checks: Checks) -> dict:
    env = req.get("envelope", {})
    opts = req["design_options"]
    H = geo["H_liner"]
    L = geo["L_liner"]
    L_dome = opts["dome_depth_over_H"] * H
    ce = env.get("compressor_exit")
    ti = env.get("turbine_inlet")
    h_ce = (ce["r_tip_m"] - ce["r_hub_m"]) if ce else 0.3 * H
    L_diff = env.get("prediffuser_length_m") or 2.5 * h_ce
    x_ce = -(L_dome + L_diff)
    r_out_exit = ti["r_tip_m"] if ti else geo["r_liner_outer"]
    r_in_exit = ti["r_hub_m"] if ti else geo["r_liner_inner"]
    x_tr = 0.7 * L
    liner_outer = [(-L_dome * 0.3, geo["r_liner_outer"]), (x_tr, geo["r_liner_outer"]), (L, r_out_exit)]
    liner_inner = [(-L_dome * 0.3, geo["r_liner_inner"]), (x_tr, geo["r_liner_inner"]), (L, r_in_exit)]
    dome = [(0.0, geo["r_liner_inner"]), (0.0, geo["r_liner_outer"])]
    cowl_outer = [(-L_dome, geo["r_mean"] + 0.55 * H), (-L_dome * 0.3, geo["r_liner_outer"])]
    cowl_inner = [(-L_dome, geo["r_mean"] - 0.55 * H), (-L_dome * 0.3, geo["r_liner_inner"])]
    casing_outer = [(x_ce, ce["r_tip_m"] if ce else geo["r_casing_outer"]), (x_ce + L_diff, geo["r_casing_outer"]),
                    (L, geo["r_casing_outer"])]
    casing_inner = [(x_ce, ce["r_hub_m"] if ce else geo["r_casing_inner"]), (x_ce + L_diff, geo["r_casing_inner"]),
                    (L, geo["r_casing_inner"])]
    pre_diff = None
    if ce:
        AR = env.get("prediffuser_area_ratio", 1.6)
        h_exit = h_ce * AR * (ce["r_hub_m"] + ce["r_tip_m"]) / (2 * geo["r_mean"])
        pre_diff = {"giris": [x_ce, ce["r_hub_m"], ce["r_tip_m"]],
                    "cikis": [x_ce + 0.6 * L_diff, geo["r_mean"] - h_exit / 2, geo["r_mean"] + h_exit / 2],
                    "alan_orani": AR}

    def r_at(poly, x):
        for (x0, r0), (x1, r1) in zip(poly, poly[1:]):
            if x0 <= x <= x1:
                return r0 + (r1 - r0) * (x - x0) / (x1 - x0)
        return poly[-1][1]

    hole_list = []
    for row in holes["sira"]:
        for s, poly in (("dis", liner_outer), ("ic", liner_inner)):
            w = row["duvarlar"][s]
            hole_list.append({"sira": row["ad"], "duvar": s, "x": row["x"], "r": r_at(poly, row["x"]),
                              "d": w["d"], "n": w["n"], "faz_deg": 0.0 if row["ad"] != "seyreltme" else 180.0 / w["n"]})
    slots = []
    for s, poly in (("dis", liner_outer), ("ic", liner_inner)):
        for x in holes["yariklar"][s]["x"]:
            slots.append({"duvar": s, "x": x, "r": r_at(poly, x), "s": holes["yariklar"][s]["s"]})
    n_inj = holes["n_enjektor"]
    sw = holes["swirler"]
    g = {
        "birim": "m", "eksen": "x eksenel, r radyal; x=0 kubbe yüzü",
        "r_ortalama": geo["r_mean"], "H_liner": H, "L_liner": L, "L_kubbe": L_dome, "L_difuzor": L_diff,
        "x_kompresor_cikis": x_ce, "toplam_eksenel_uzunluk": L - x_ce,
        "liner_dis": liner_outer, "liner_ic": liner_inner, "kubbe": dome,
        "kaporta_dis": cowl_outer, "kaporta_ic": cowl_inner,
        "kasa_dis": casing_outer, "kasa_ic": casing_inner, "on_difuzor": pre_diff,
        "delikler": hole_list, "yariklar": slots,
        "enjektorler": {"n": n_inj, "x": 0.0, "r": geo["r_mean"], "swirler_D_dis": sw["D_dis"],
                        "swirler_D_gobek": sw["D_gobek"], "kanat_acisi_deg": sw["kanat_acisi_deg"]},
        "sektor_acisi_deg": 360.0 / n_inj,
        "liner_kalinligi": req["design_options"]["liner_thickness_m"],
    }
    # Zarf kontrolleri
    if env.get("r_casing_outer_max_m"):
        checks.add("Dış kasa yarıçapı ≤ zarf", geo["r_casing_outer"], env["r_casing_outer_max_m"],
                   geo["r_casing_outer"] <= env["r_casing_outer_max_m"], "m", category="zarf")
    if env.get("r_casing_inner_min_m"):
        checks.add("İç kasa yarıçapı ≥ zarf", geo["r_casing_inner"], env["r_casing_inner_min_m"],
                   geo["r_casing_inner"] >= env["r_casing_inner_min_m"], "m", category="zarf")
    if env.get("length_max_m"):
        checks.add("Toplam eksenel uzunluk ≤ zarf", g["toplam_eksenel_uzunluk"], env["length_max_m"],
                   g["toplam_eksenel_uzunluk"] <= env["length_max_m"], "m", category="zarf")
    checks.add("Swirler dış çapı / liner yüksekliği ≤ 0.8", sw["D_dis"] / H, 0.8, sw["D_dis"] / H <= 0.8, "-",
               category="geometri")
    checks.add("Swirler çevresel sığma (aralık/D ≥ 1.15)", 2 * math.pi * geo["r_mean"] / n_inj / sw["D_dis"], 1.15,
               2 * math.pi * geo["r_mean"] / n_inj / sw["D_dis"] >= 1.15, "-", category="geometri")
    # delikler sığıyor mu: çevresel doluluk
    for h in hole_list:
        fill = h["n"] * h["d"] / (2 * math.pi * h["r"])
        if fill > 0.6:
            checks.add(f"{h['sira']} ({h['duvar']}) delik çevresel doluluk ≤ 0.6", fill, 0.6, False, "-",
                       category="geometri")
    return g


def to_csv(g: dict) -> str:
    lines = ["parca,x_m,r_m"]
    for key in ("kasa_dis", "kasa_ic", "kaporta_dis", "kaporta_ic", "liner_dis", "liner_ic", "kubbe"):
        for x, rr in g[key]:
            lines.append(f"{key},{x:.6f},{rr:.6f}")
    return "\n".join(lines) + "\n"


def to_svg(g: dict, title: str = "") -> str:
    pts = [p for k in ("kasa_dis", "kasa_ic", "liner_dis", "liner_ic", "kaporta_dis", "kaporta_ic") for p in g[k]]
    xmin = min(p[0] for p in pts) - 0.01
    xmax = max(p[0] for p in pts) + 0.01
    rmin = min(p[1] for p in pts) - 0.01
    rmax = max(p[1] for p in pts) + 0.01
    W = 900
    sc = W / (xmax - xmin)
    Hh = (rmax - rmin) * sc + 60

    def P(x, rr):
        return f"{(x - xmin) * sc:.1f},{(rmax - rr) * sc + 30:.1f}"

    def poly(key, color, w=2):
        return f'<polyline fill="none" stroke="{color}" stroke-width="{w}" points="{" ".join(P(*p) for p in g[key])}"/>'
    el = [poly("kasa_dis", "#555"), poly("kasa_ic", "#555"), poly("liner_dis", "#c0392b", 2.5),
          poly("liner_ic", "#c0392b", 2.5), poly("kubbe", "#c0392b", 2.5), poly("kaporta_dis", "#888", 1.5),
          poly("kaporta_ic", "#888", 1.5)]
    for h in g["delikler"]:
        x, rr, d = h["x"], h["r"], h["d"]
        el.append(f'<line x1="{P(x - d / 2, rr).split(",")[0]}" y1="{P(x, rr).split(",")[1]}" '
                  f'x2="{P(x + d / 2, rr).split(",")[0]}" y2="{P(x, rr).split(",")[1]}" stroke="#2471a3" stroke-width="6"/>')
    for s in g["yariklar"]:
        cx, cy = P(s["x"], s["r"]).split(",")
        el.append(f'<circle cx="{cx}" cy="{cy}" r="2.5" fill="#27ae60"/>')
    inj = g["enjektorler"]
    cx, cy = P(0.0, inj["r"]).split(",")
    el.append(f'<rect x="{float(cx) - 6}" y="{float(cy) - inj["swirler_D_dis"] * sc / 2}" width="6" '
              f'height="{inj["swirler_D_dis"] * sc}" fill="#f39c12"/>')
    el.append(f'<text x="10" y="18" font-family="sans-serif" font-size="14">{title} — meridyen kesit '
              f'(kırmızı: liner, mavi: delikler, yeşil: film yarıkları, turuncu: swirler)</text>')
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{Hh:.0f}" viewBox="0 0 {W} {Hh:.0f}">' \
           f'<rect width="100%" height="100%" fill="white"/>{"".join(el)}</svg>'
