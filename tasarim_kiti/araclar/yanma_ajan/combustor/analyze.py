"""Mevcut bir yanma odası modelinin (MitCad) isterlere göre değerlendirilmesi ve iyileştirilmesi.

  analyze(req, mitcad)  -> aero-termal + mekanik değerlendirme (tasarım ve tasarım dışı noktalar)
  tune(req, mitcad)     -> delik çaplarını hedeflere (ΔP_L/P3, φ_pz) göre ölçekler, yeni .mitcad yazar

Genel sentez boru hattı (pipeline.py) sıfırdan boyutlandırma yapar; bu modül ise kullanıcının
gerçek geometrisini (yayınlanmış MitCad parametreleri) arayüz olarak kullanır.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from . import requirements as rq
from . import thermo
from .aero import cooling, network, performance, sizing
from .common import Checks, corr, r
from .geometry import mitcad_io
from .mech import structural


def _req_for_mech(req, ana):
    req = copy.deepcopy(req)
    req["design_options"]["liner_thickness_m"] = ana["geo"]["liner_t"]
    req["design_options"].setdefault("liner_stiffener_pitch_m", None)
    req["design_options"]["cooling_type"] = req["design_options"].get("cooling_type") or "none"
    return req


def analyze(req: dict, mitcad_path) -> dict:
    req = rq.with_defaults(req)
    # mevcut geometride ayrı film yarığı yok: soğutma delikleri jet sırası olarak modellenir
    req["design_options"]["cooling_type"] = req.get("geometry_source", {}).get("cooling_type", "none")
    errs = [e for e in rq.validate(req) if "envelope" not in e]
    if errs:
        raise ValueError("İster dosyası hatalı:\n- " + "\n- ".join(errs))
    md = mitcad_io.read(mitcad_path)
    fuel = thermo.Fuel.from_dict(req["fuel"])
    op = sizing.operating_point(fuel, req["design_point"])
    ana = network.analyze(req, fuel, op, md)
    geo, split, holes = ana["geo"], ana["split"], ana["holes"]
    tg = req["targets"]
    checks = Checks()
    notes = []
    for row in ana["rows"]:
        if row["desen_bastirilmis"]:
            notes.append(f"{row['ad']}: MitCad'de dairesel desen BASTIRILMIŞ (modelde {row['N_modelde']} delik, "
                         f"parametre {row['N']}). Hesap {'model' if row['N_hesap'] == row['N_modelde'] else 'parametre'} "
                         f"adediyle yapıldı; CAD/CFD öncesi düzeltin.")
            checks.add(f"{row['ad']} delik deseni modelde etkin", row["N_modelde"], row["N"], False, "adet",
                       category="geometri", severity="uyari")
    # PF, theta
    A_pf = corr("pattern_factor")["A"]["annular"]
    geo["pattern_factor"] = sizing.pattern_factor(geo["L_liner"] / geo["H_liner"], geo["dPL_qref"], A_pf)
    geo["theta"] = sizing.theta_param(op["P3"], geo["A_ref"], geo["D_ref"], op["T3"], op["m_air"],
                                      max(0.4, min(split["phi_pz"], 1.6)))
    geo["theta_min"] = tg.get("theta_min") or corr("theta_efficiency")["theta_min_99pct"]
    # duvar sıcaklığı ve mekanik
    reqm = _req_for_mech(req, ana)
    wall = cooling.wall_temperatures(reqm, fuel, op, split, geo, holes)
    reqm["design_options"]["auto_liner_thickness"] = False
    mech = {"liner": structural.liner_checks(reqm, op, geo, holes, wall, checks)}
    mech["kasa"] = structural.casing_checks(reqm, op, geo, checks)
    mech["titresim"] = structural.vibration_checks(reqm, op, geo, wall, checks)
    # hedef kontrolleri
    dpl_t = req["design_point"].get("dP_liner_over_P3_target")
    if dpl_t:
        checks.add("Liner ΔP_L/P3 hedefe yakın (±%15)", geo["dPL_P3"], dpl_t, abs(geo["dPL_P3"] / dpl_t - 1) <= 0.15, "-",
                   category="aero")
    dp34_max = req["design_point"].get("dP34_over_P3")
    checks.add("Toplam basınç kaybı ΔP3-4/P3 ≤ ister", geo["dP34_P3"], dp34_max, geo["dP34_P3"] <= dp34_max * 1.0001, "-",
               category="aero")
    phi_lo, phi_hi = req["design_options"].get("phi_primary_range", [0.8, 1.6])
    checks.add(f"Birincil bölge φ_pz ({phi_lo}-{phi_hi})", split["phi_pz"], phi_hi, phi_lo <= split["phi_pz"] <= phi_hi, "-",
               category="aero", severity="uyari")
    checks.add("Pattern factor ≤ hedef", geo["pattern_factor"], tg["pattern_factor_max"],
               geo["pattern_factor"] <= tg["pattern_factor_max"], "-", category="aero")
    checks.add("Theta ≥ min (tasarım noktası)", geo["theta"], geo["theta_min"], geo["theta"] >= geo["theta_min"], "-",
               category="aero")
    for row in ana["rows"]:
        if row["rol"] in ("birincil", "seyreltme"):
            y = row.get("Y_max_over_halfH")
            lo, hi = (0.6, 1.6) if row["rol"] == "birincil" else (0.5, 1.3)
            checks.add(f"{row['ad']} ({row['rol']}) jet nüfuzu Y/(H/2)", y, hi, lo <= y <= hi, "-",
                       note=f"{lo}-{hi} aralığı", category="aero", severity="uyari")
    # performans
    pts = [dict(req["design_point"])] + [dict(p) for p in req.get("off_design_points", [])]
    pts[0]["FAR"] = op["FAR"]
    perf = [performance.evaluate_point(reqm, fuel, p, op, split, geo) for p in pts]
    for p in perf:
        p["phi_pz"] = p["FAR"] / (split["f_pz"] * fuel.far_stoich)
        checks.add(f"LBO payı ({p['ad']})", p["LBO_payi"], tg["lbo_margin_min"], p["LBO_payi"] >= tg["lbo_margin_min"],
                   "-", note="" if p["LBO_kalibre"] else "LBO korelasyonu kalibre edilmedi", category="stabilite",
                   severity="uyari" if not p["LBO_kalibre"] else "hata")
        if tg.get("EI_CO_max_g_kg"):
            checks.add(f"EI_CO ({p['ad']})", p["EI_CO"], tg["EI_CO_max_g_kg"], p["EI_CO"] <= tg["EI_CO_max_g_kg"],
                       "g/kg", category="emisyon")
    out = {
        "proje": req.get("project", Path(mitcad_path).stem), "mod": "analiz", "mitcad": str(mitcad_path),
        "ister": req, "yakit": {"ad": fuel.name, "FAR_st": fuel.far_stoich}, "tasarim_noktasi": op,
        "hava_dagilimi": split, "boyutlar": geo, "siralar": ana["rows"], "swirler": holes["swirler"],
        "duvar": wall, "mekanik": mech, "performans": perf, "kontroller": checks.to_list(), "notlar": notes,
        "ozet": {"kontrol_sayisi": len(checks.items),
                 "basarisiz": [c["ad"] for c in checks.failed if c["onem"] == "hata"],
                 "uyarilar": [c["ad"] for c in checks.failed if c["onem"] != "hata"]},
        "profil": ana["profil"], "varsayimlar": req.get("_varsayimlar", []),
    }
    # CAD / imalat kuralları
    from .mech import cad_rules
    out["cad"] = cad_rules.check_all(md, out, checks, req)
    out["kontroller"] = checks.to_list()
    out["ozet"] = {"kontrol_sayisi": len(checks.items),
                   "basarisiz": [c["ad"] for c in checks.failed if c["onem"] == "hata"],
                   "uyarilar": [c["ad"] for c in checks.failed if c["onem"] != "hata"]}
    return out


def tune(req: dict, mitcad_path, out_path, d_step_mm: float = 0.1) -> dict:
    """Delik çaplarını iki hedefe göre ölçekler:
      1) φ_pz = design_options.phi_primary  (birincil sıra çapları ölçeklenir)
      2) ΔP_L/P3 = design_point.dP_liner_over_P3_target  (soğutma dışı tüm sıralar ölçeklenir)
    Swirler, delik adetleri ve x konumları değişmez. Çaplar d_step_mm'ye yuvarlanır."""
    req = rq.with_defaults(req)
    md = mitcad_io.read(mitcad_path)
    fuel = thermo.Fuel.from_dict(req["fuel"])
    op = sizing.operating_point(fuel, req["design_point"])
    target_phi = req["design_options"].get("phi_primary")
    target_dpl = req["design_point"].get("dP_liner_over_P3_target")
    base = network.analyze(req, fuel, op, md)
    d0 = {r["ad"]: r["d_mm"] for r in base["rows"]}
    role = {r["ad"]: r["rol"] for r in base["rows"]}
    s_pz, s_all = 1.0, 1.0

    def run(spz, sall, rounded=False):
        mdx = copy.deepcopy(md)
        for k, d in d0.items():
            if role[k] == "sogutma":
                continue
            v = d * sall * (spz if role[k] == "birincil" else 1.0)
            if rounded:
                v = max(d_step_mm, round(v / d_step_mm) * d_step_mm)
            mdx["published"][f"{k}_d"] = v
        return network.analyze(req, fuel, op, mdx), mdx

    for _ in range(30):
        a, _m = run(s_pz, s_all)
        if target_phi:
            s_pz *= (a["split"]["phi_pz"] / target_phi) ** 0.5
        if target_dpl:
            s_all *= (a["geo"]["dPL_P3"] / target_dpl) ** 0.25
    a, mdx = run(s_pz, s_all, rounded=True)
    updates = {f"{k}_d": round(mdx["published"][f"{k}_d"], 4) for k in d0 if role[k] != "sogutma"
               and abs(mdx["published"][f"{k}_d"] - d0[k]) > 1e-9}
    changed = mitcad_io.write(md, updates, out_path,
                              note=f"combustor.tune: phi_pz->{target_phi}, dPL/P3->{target_dpl}") if updates else {}
    return {"degisiklikler": changed, "olcek_birincil": s_pz, "olcek_genel": s_all,
            "once": {"phi_pz": base["split"]["phi_pz"], "dPL_P3": base["geo"]["dPL_P3"]},
            "sonra": {"phi_pz": a["split"]["phi_pz"], "dPL_P3": a["geo"]["dPL_P3"]}, "cikti": str(out_path)}


def write_outputs(d: dict, out_dir) -> dict:
    from .report_analysis import markdown, svg
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files = {}
    for name, txt in (("analiz.json", json.dumps(r(d, 6), ensure_ascii=False, indent=1)),
                      ("analiz_rapor.md", markdown(d)), ("kesit.svg", svg(d))):
        (out / name).write_text(txt, encoding="utf-8")
        files[name] = str(out / name)
    return files
