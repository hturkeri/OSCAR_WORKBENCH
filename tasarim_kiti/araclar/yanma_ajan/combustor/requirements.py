"""İster (requirements) dosyası: okuma, varsayılanlar, doğrulama.

İster dosyası JSON'dur (örnek: requirements/ornek_annular_turbofan.json). Tüm birimler SI.
Zorunlu alanlar eksikse `validate` hata listesi döndürür; isteğe bağlı alanlar DEFAULTS'tan dolar.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

DEFAULTS = {
    "combustor_type": "annular",
    "fuel": {"name": "Jet-A", "hc_molar_ratio": 1.92, "LHV_J_kg": 43.2e6, "T_fuel_K": 300.0},
    "design_point": {
        "name": "tasarim",
        "dP34_over_P3": 0.05,          # toplam basınç kaybı (difüzör + liner)
        "dP_diffuser_over_P3": 0.015,  # difüzör kaybı (bilinmiyorsa)
        "combustion_efficiency": 0.999,
    },
    "off_design_points": [],
    "envelope": {},
    "targets": {
        "pattern_factor_max": 0.25,
        "liner_metal_T_max_K": 1150.0,
        "creep_life_h": 10000.0,
        "lcf_cycles": 10000.0,
        "buckling_safety_factor_min": 3.0,
        "EI_NOx_max_g_kg": None,
        "EI_CO_max_g_kg": None,
        "lbo_margin_min": 1.5,
        "theta_min": None,
        "frequency_margin_min": 0.10,
    },
    "materials": {"liner": "HastelloyX", "casing": "IN718", "tbc": None},
    "design_options": {
        "phi_primary": 1.02,
        "phi_secondary": 0.8,
        "dome_air_fraction_of_primary": 0.55,
        "k_liner_area_ratio": 0.68,
        "U_ref_max_m_s": 15.0,
        "cooling_type": "film_slot",      # film_slot | effusion
        "cooling_fraction_initial": 0.22,
        "cooling_fraction_max": 0.40,
        "slot_pitch_m": None,           # None -> 0.5 * liner yüksekliği
        "slot_height_m": 0.0015,
        "slot_lip_thickness_m": 0.0008,
        "liner_thickness_m": 0.0012,
        "auto_liner_thickness": True,
        "liner_thickness_max_m": 0.0025,
        "tbc_thickness_m": 0.0,
        "casing_material_thickness_m": None,
        "n_injectors": None,
        "injector_spacing_over_H": 1.1,
        "swirler_vane_angle_deg": 45.0,
        "swirler_hub_ratio": 0.55,
        "primary_hole_rows_position_over_Lpz": 0.85,
        "dilution_rows": 1,
        "hole_type": "plain",
        "dome_depth_over_H": 0.35,
        "fuel_SMD_m": 50e-6,
        "max_iterations": 25,
    },
    "calibration": {},
}

REQUIRED = [
    ("design_point", "m_air_kg_s"),
    ("design_point", "P3_Pa"),
    ("design_point", "T3_K"),
]


def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def load(path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return with_defaults(data)


def with_defaults(data: dict) -> dict:
    return deep_merge(DEFAULTS, data)


def validate(req: dict) -> list[str]:
    errs = []
    for sec, key in REQUIRED:
        if req.get(sec, {}).get(key) in (None, ""):
            errs.append(f"{sec}.{key} eksik")
    dp = req.get("design_point", {})
    if dp.get("T4_K") is None and dp.get("FAR") is None:
        errs.append("design_point.T4_K veya design_point.FAR verilmeli")
    for k in ("m_air_kg_s", "P3_Pa", "T3_K"):
        v = dp.get(k)
        if v is not None and (not isinstance(v, (int, float)) or v <= 0):
            errs.append(f"design_point.{k} pozitif sayı olmalı")
    env = req.get("envelope", {})
    if req.get("combustor_type") == "annular":
        if env.get("mean_radius_m") is None and not (env.get("compressor_exit") or env.get("turbine_inlet")):
            errs.append("envelope.mean_radius_m ya da envelope.compressor_exit / turbine_inlet yarıçapları verilmeli")
    if req.get("combustor_type") not in ("annular",):
        errs.append("Şimdilik yalnız combustor_type='annular' destekleniyor (can/tubo-annular: genişletme noktası)")
    for i, p in enumerate(req.get("off_design_points", [])):
        for k in ("name", "m_air_kg_s", "P3_Pa", "T3_K"):
            if p.get(k) is None:
                errs.append(f"off_design_points[{i}].{k} eksik")
        if p.get("FAR") is None and p.get("T4_K") is None:
            errs.append(f"off_design_points[{i}]: FAR veya T4_K verilmeli")
    dpl = dp.get("dP34_over_P3", 0.05)
    if dp.get("dP_diffuser_over_P3", 0.015) >= dpl:
        errs.append("Difüzör kaybı toplam basınç kaybından küçük olmalı")
    return errs
