"""Uçtan uca 1D tasarım boru hattı: isterler -> aero-termal -> mekanik -> geometri -> araç planları -> rapor.

İç döngü: soğutma havası oranı, en yüksek liner metal sıcaklığı hedefe (limit - pay) inene kadar
ikiye bölme (bisection) ile ayarlanır. Diğer tasarım değişkenleri design_options'tan gelir;
dış döngü/optimizasyon için `sweep` (cli) ya da ajan iterasyonu kullanılır.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import requirements as rq
from . import thermo
from .aero import cooling, holes as holes_mod, performance, sizing
from .common import Checks, r
from .geometry import annular
from .mech import structural
from .tools import adapters


def _evaluate(req, fuel, op, f_cool):
    split = sizing.air_split(fuel, op, req["design_options"], f_cool)
    geo = sizing.size_annular(req, op, split, fuel)
    hl = holes_mod.layout(req, fuel, op, split, geo)
    wall = cooling.wall_temperatures(req, fuel, op, split, geo, hl)
    return split, geo, hl, wall


def design(req: dict) -> dict:
    """Tasarım + (isteğe bağlı) liner kalınlığı dış döngüsü: sürünme/burkulma/LCF sağlanana kadar
    kalınlık 0.1 mm adımlarla artırılır (design_options.auto_liner_thickness, üst sınır liner_thickness_max_m)."""
    req = rq.with_defaults(req)
    opts = req["design_options"]
    d = _design_once(req)
    if not opts.get("auto_liner_thickness", True):
        return d
    t_max = opts.get("liner_thickness_max_m", 0.0025)
    mech_keys = ("sürünme", "burkulma", "LCF")
    def bad(dd):
        return [c for c in dd["kontroller"] if not c["gecti"] and c["kategori"] == "mekanik"
                and any(k in c["ad"] for k in mech_keys)]
    t0 = opts["liner_thickness_m"]
    while bad(d) and opts["liner_thickness_m"] < t_max - 1e-9:
        opts["liner_thickness_m"] = round(opts["liner_thickness_m"] + 0.0001, 6)
        d = _design_once(req)
    if opts["liner_thickness_m"] != t0:
        d["gunluk"].insert(0, f"Liner kalınlığı {t0*1e3:.2f} mm -> {opts['liner_thickness_m']*1e3:.2f} mm "
                              f"(mekanik kontroller için otomatik artırıldı)")
    return d


def _design_once(req: dict) -> dict:
    errs = rq.validate(req)
    if errs:
        raise ValueError("İster dosyası hatalı:\n- " + "\n- ".join(errs))
    fuel = thermo.Fuel.from_dict(req["fuel"])
    op = sizing.operating_point(fuel, req["design_point"])
    opts = req["design_options"]
    tg = req["targets"]
    log = []

    # ---- soğutma havası iç döngüsü
    target_T = tg["liner_metal_T_max_K"] - opts.get("wall_T_margin_K", 15.0)
    f_lo, f_hi = opts.get("cooling_fraction_min", 0.08), opts["cooling_fraction_max"]
    if opts.get("cooling_fraction_fixed") is not None:
        f = opts["cooling_fraction_fixed"]
        res = _evaluate(req, fuel, op, f)
        log.append(f"Soğutma oranı sabit: {f:.3f}")
    else:
        res_lo = _evaluate(req, fuel, op, f_lo)
        if res_lo[3]["T_metal_max"] <= target_T:
            f, res = f_lo, res_lo
            log.append(f"En düşük soğutma oranı ({f_lo}) yeterli")
        else:
            res_hi = _evaluate(req, fuel, op, f_hi)
            if res_hi[3]["T_metal_max"] > target_T:
                f, res = f_hi, res_hi
                log.append(f"UYARI: en yüksek soğutma oranında ({f_hi}) bile metal sıcaklığı hedefin üstünde")
            else:
                a, b = f_lo, f_hi
                res = res_hi
                for it in range(opts["max_iterations"]):
                    mid = 0.5 * (a + b)
                    rm = _evaluate(req, fuel, op, mid)
                    log.append(f"iter {it}: f_cool={mid:.4f} T_metal_max={rm[3]['T_metal_max']:.1f} K")
                    if rm[3]["T_metal_max"] > target_T:
                        a = mid
                    else:
                        b, res = mid, rm
                    if b - a < 0.002:
                        break
                f = b
    split, geo, hl, wall = res

    checks = Checks()
    # ---- aero kontroller
    checks.add("Pattern factor ≤ hedef", geo["pattern_factor"], tg["pattern_factor_max"],
               geo["pattern_factor"] <= tg["pattern_factor_max"] + 1e-9, "-", category="aero")
    checks.add("Theta yükleme parametresi ≥ min", geo["theta"], geo["theta_min"], geo["theta"] >= geo["theta_min"] * 0.999,
               "-", category="aero")
    checks.add("Liner basınç düşümü ΔP_L/P3 ≥ 0.02 (jet nüfuzu için)", geo["dPL_P3"], 0.02, geo["dPL_P3"] >= 0.02, "-",
               category="aero", severity="uyari")
    checks.add("Seyreltme hava oranı ≥ 0.05", split["f_dz"], 0.05, split["f_dz"] >= 0.05, "-", category="aero")
    checks.add("Referans hız 10-35 m/s", geo["U_ref"], 35.0, 10 <= geo["U_ref"] <= 35, "m/s", category="aero",
               severity="uyari")
    for row in hl["sira"]:
        if row["ad"] == "birincil":
            for s_, w in row["duvarlar"].items():
                checks.add(f"Birincil jet nüfuzu Y/(H/2) ({s_})", w["Y_max_over_halfH"], 1.0,
                           0.6 <= w["Y_max_over_halfH"] <= 1.6, "-", note="0.6-1.6 aralığı hedeflenir",
                           category="aero", severity="uyari")
        if row["ad"].startswith("seyreltme"):
            for s, w in row["duvarlar"].items():
                ok = 0.5 <= w["Y_max_over_halfH"] <= 1.3
                checks.add(f"Seyreltme jet nüfuzu Y/(H/2) ({s})", w["Y_max_over_halfH"], 1.0, ok, "-",
                           note="0.5-1.3 aralığı hedeflenir", category="aero", severity="uyari")
    bmin, bmax = wall["blowing_aralik"]
    if opts.get("cooling_type") != "effusion" and (bmax > 4 or bmin < 0.5):
        checks.add("Film üfleme oranı korelasyon aralığında (0.5-4)", bmax if bmax > 4 else bmin, 4.0 if bmax > 4 else 0.5,
                   False, "-", note="Korelasyon dışı: slot_height_m veya slot_pitch_m değiştirin", category="termal",
                   severity="uyari")

    # ---- mekanik
    mech = {"liner": structural.liner_checks(req, op, geo, hl, wall, checks)}
    mech["kasa"] = structural.casing_checks(req, op, geo, checks)
    mech["titresim"] = structural.vibration_checks(req, op, geo, wall, checks)
    mech["kutle"] = structural.mass_estimate(req, geo, mech["kasa"])

    # ---- geometri
    g = annular.build(req, geo, hl, checks)

    # ---- performans (tasarım + tasarım dışı noktalar)
    pts = [dict(req["design_point"])] + [dict(p) for p in req.get("off_design_points", [])]
    if pts[0].get("FAR") is None:
        pts[0]["FAR"] = op["FAR"]
    perf = [performance.evaluate_point(req, fuel, p, op, split, geo) for p in pts]
    for p in perf:
        if tg.get("EI_NOx_max_g_kg"):
            checks.add(f"EI_NOx P3-T3 ({p['ad']})", p["EI_NOx_P3T3"], tg["EI_NOx_max_g_kg"],
                       p["EI_NOx_P3T3"] <= tg["EI_NOx_max_g_kg"], "g/kg", category="emisyon")
        if tg.get("EI_CO_max_g_kg"):
            checks.add(f"EI_CO ({p['ad']})", p["EI_CO"], tg["EI_CO_max_g_kg"], p["EI_CO"] <= tg["EI_CO_max_g_kg"],
                       "g/kg", category="emisyon")
        checks.add(f"LBO payı FAR/FAR_LBO ({p['ad']})", p["LBO_payi"], tg["lbo_margin_min"],
                   p["LBO_payi"] >= tg["lbo_margin_min"], "-",
                   note="" if p["LBO_kalibre"] else "LBO korelasyonu kalibre edilmedi", category="stabilite",
                   severity="uyari" if not p["LBO_kalibre"] else "hata")
    lto = performance.lto_dp_over_foo(perf)

    name = req.get("project", "yanma_odasi")
    out = {
        "proje": name,
        "ister": req,
        "yakit": {"ad": fuel.name, "FAR_st": fuel.far_stoich, "H_kutle_pct": fuel.H_pct, "LHV": fuel.lhv},
        "tasarim_noktasi": op,
        "hava_dagilimi": split,
        "boyutlar": geo,
        "delikler": hl,
        "duvar": wall,
        "mekanik": mech,
        "geometri": g,
        "performans": perf,
        "LTO": lto,
        "kontroller": checks.to_list(),
        "ozet": {
            "kontrol_sayisi": len(checks.items),
            "basarisiz": [c["ad"] for c in checks.failed if c["onem"] == "hata"],
            "uyarilar": [c["ad"] for c in checks.failed if c["onem"] != "hata"],
        },
        "gunluk": log + split["uyarilar"],
        "arac_planlari": {
            "mitcad": adapters.mitcad_plan(g, name),
            "polymesher": adapters.polymesher_plan(g, hl, name),
            "oscar": adapters.oscar_plan(req, op, geo, hl, split, g, name),
        },
    }
    return out


def write_outputs(d: dict, out_dir) -> dict:
    from . import report
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files = {}

    def w(name, text):
        p = out / name
        p.write_text(text, encoding="utf-8")
        files[name] = str(p)
    w("tasarim.json", json.dumps(r(d, 6), ensure_ascii=False, indent=1))
    w("geometri.json", json.dumps(r(d["geometri"], 6), ensure_ascii=False, indent=1))
    w("geometri_profil.csv", annular.to_csv(d["geometri"]))
    w("kesit.svg", annular.to_svg(d["geometri"], d["proje"]))
    w("mitcad_plan.json", json.dumps(r(d["arac_planlari"]["mitcad"], 6), ensure_ascii=False, indent=1))
    w("polymesher_plan.json", json.dumps(r(d["arac_planlari"]["polymesher"], 6), ensure_ascii=False, indent=1))
    w("oscar_plan.json", json.dumps(r(d["arac_planlari"]["oscar"], 6), ensure_ascii=False, indent=1))
    w("rapor.md", report.markdown(d))
    return files
