"""FoamStudio vaka modeli (foamstudio.json / CaseModel) -> OSCAR Private vaka sözlüğü (`oscar-private-case/1`).

Saf Python (Qt yok, FoamStudio paketi içe aktarılmaz). Workbench'teki OSCAR Private sistemleri kurulumu FoamStudio
GUI'siyle yapar; bu modül kaydedilen modeli çözücünün vaka JSON'una çevirir ve FoamStudio'nun beklediği kalıntı geçmişini
(`foamstudio_residuals.json`) OSCAR Private'ın `residuals.csv` dosyasından üretir.

Anlam referansı: OSCAR Private'ın kullandığı FoamStudio kopyası `bilesenler/oscar_private/GUI/foamstudio`
(`core/model.py` şema/varsayılanlar, `core/casewriter.py` değerlerin OpenFOAM'a nasıl çevrildiği, `core/logparse.py`,
`ui/mainwindow.py`; `bilesenler/oscar/GUI` ile birebir aynı), OSCAR Private `docs/SOZLESME.md`, `src/case.cpp`,
`src/turbulence.cpp`, `src/solver.cpp`.

Kural: çözümü sessizce değiştirecek fark -> "error"; etkisiz ya da yakın eşdeğer fark -> "warning"; bilgi -> "info".
Sorunlar: [(seviye, FoamStudio alan yolu, Türkçe ileti)].

Kaynaktan kesinleştirilen eşlemeler (özet; ayrıntı ilgili satırlarda):
* Eksik anahtarlar FoamStudio dataclass varsayılanlarıyla doldurulur (`DEFAULTS`, model.py ile birebir).
* Ağda olup modelde koşulu olmayan yama: FoamStudio `boundary_field` gibi adyabatik kaymaz duvar (ağda empty ise empty);
  ağ tipi empty/symmetry(Plane) olan yamada model tipi yok sayılır (FoamStudio kısıt tipini ağdan alır).
* Hız girişi `magnitude-normal`: FoamStudio `surfaceNormalFixedValue refValue -|vel_mag|` -> `velocity_magnitude=|vel_mag|`.
* Isı akısı: FoamStudio `externalWallHeatFluxTemperature mode flux q` (akışkana giren +) = OSCAR `heat_flux` (akışkana +).
* Kütle debisi: `flowRateInletVelocity` (içeri +) = OSCAR `mass_flow` (solver.cpp: Ub = -(mdot/(rho A)) n, içeri +).
* k-omega konveksiyonu OSCAR'da her zaman birinci mertebe upwind (turbulence.cpp solveTurbScalar);
  `numerics.convection` yalnız U ve T'ye uygulanır (solver.cpp).
* OSCAR gradyanı ağırlıklı en küçük kareler; sınırlayıcı yalnız linearUpwind yeniden kurulum gradyanına uygulanır
  (Barth-Jespersen, `cellLimited 1` benzeri).
* Giriş türbülansı: k = 1.5 (U I)^2, omega = sqrt(k)/(Cmu^0.25 L), L = 0.07 Dh -> FoamStudio ile aynı formüller.
  Basınç sınırında geri akış k'si OSCAR'da sqrt(kRef/1.5)/turbulence.intensity hızından türetildiği için
  `turbulence.intensity/length_scale` referans girişin (FoamStudio: ilk velocity-inlet) değerleriyle yazılır.
"""
from __future__ import annotations

import copy
import csv
import json
import math
import os
import re
import tempfile
from pathlib import Path

CASE_SCHEMA = "oscar-private-case/1"
RES_FILE = "foamstudio_residuals.json"
CONTINUITY_TOLERANCE = 1e3          # control.tolerance.continuity (hücre ayarı `continuity_tolerance` ezer)
MAX_HISTORY = 200000                # FoamStudio mainwindow._save_residual_history ile aynı kırpma

# --------------------------------------------------------------------------------------------- FoamStudio varsayılanları
# bilesenler/oscar_private/GUI/foamstudio/core/model.py dataclass varsayılanları (yalnız çeviride kullanılan alanlar). Eşzamanlılık testle denetlenir.
_BC_DEFAULTS = {
    "zone_type": "wall", "mesh_type": "patch", "vel_spec": "magnitude-normal", "vel_mag": 1.0,
    "vel_vec": [1.0, 0.0, 0.0], "velocity_ramp_time": 0.0, "velocity_ramp_start": [0.0, 0.0, 0.0],
    "gauge_pressure": 0.0, "mass_flow": 1.0, "wall_motion": "stationary", "wall_velocity": [0.0, 0.0, 0.0],
    "shear": "no-slip", "turb_spec": "intensity-viscosity-ratio", "turb_intensity": 5.0, "turb_viscosity_ratio": 10.0,
    "turb_length_scale": 0.01, "hydraulic_diameter": 0.1, "k_value": 1.0, "eps_value": 1.0, "omega_value": 1.0,
    "nutilda_value": 1e-4, "temperature": 300.0, "thermal_condition": "heat-flux", "heat_flux": 0.0,
    "wall_temperature": 300.0, "htc": 10.0, "free_stream_temperature": 300.0, "wall_thickness": 0.0,
    "wall_conductivity": 16.27,
}
_MATERIAL_DEFAULTS = {
    "name": "air", "kind": "fluid", "density_method": "constant", "density": 1.225, "cp": 1006.43, "k": 0.0242,
    "viscosity_method": "constant", "mu": 1.7894e-05, "molweight": 28.966, "beta": 0.00343,
    "sutherland_as": 1.458e-06, "sutherland_ts": 110.4,
}
_ZONE_DEFAULTS = {"name": "fluid", "material": "air", "energy_source": 0.0, "source_enabled": False}
_REPORT_DEFAULTS = {"kind": "surface", "operation": "area-weighted-average", "quantity": "T", "surfaces": [],
                    "direction": [1.0, 0.0, 0.0], "plot": True, "print_console": True}
DEFAULTS = {
    "general": {"solver_type": "pressure-based", "time": "steady", "velocity_formulation": "absolute",
                "gravity": False, "g": [0.0, -9.81, 0.0], "operating_pressure": 101325.0,
                "operating_temperature": 288.16, "fgm_solver": "auto"},
    "models": {"energy": False, "radiation": "off", "multiphase": "off", "species": "off",
               "viscous": {"model": "k-omega", "ke_variant": "realizable", "kw_variant": "sst", "les_model": "wale",
                           "near_wall": "standard", "prt": 0.85},
               "dpm": {"enabled": False}, "ignition": {"enabled": False}},
    "methods": {"p_v_coupling": "SIMPLE", "gradient": "green-gauss-cell", "gradient_limiter": "none",
                "pressure": "linear", "momentum": "second-order-upwind", "turbulence": "first-order-upwind",
                "energy": "second-order-upwind", "transient_formulation": "first-order-implicit",
                "non_orthogonal": "corrected", "n_non_orth_correctors": 0, "flux_scheme": "Kurganov"},
    "controls": {"urf_pressure": 0.3, "urf_momentum": 0.7, "urf_density": 1.0, "urf_turbulence": 0.8,
                 "urf_energy": 0.9, "urf_species": 0.9, "p_solver": "GAMG", "p_tolerance": 1e-6, "p_rel_tol": 0.05,
                 "other_tolerance": 1e-7, "other_rel_tol": 0.1, "n_correctors": 2, "momentum_predictor": True,
                 "p_merge_levels": 2},
    "residuals": {"print_console": True, "plot": True, "check_convergence": True, "average_iterations": 0,
                  "criteria": {"continuity": 1e-3, "x-velocity": 1e-3, "y-velocity": 1e-3, "z-velocity": 1e-3,
                               "energy": 1e-6, "k": 1e-3, "epsilon": 1e-3, "omega": 1e-3, "nut": 1e-3}},
    "init": {"method": "standard", "compute_from": "all-zones", "gauge_pressure": 0.0, "velocity": [0.0, 0.0, 0.0],
             "k": 1.0, "epsilon": 1.0, "omega": 1.0, "nutilda": 1e-4, "temperature": 300.0, "patches": []},
    "run": {"iterations": 200, "cores": 1, "reporting_interval": 1, "write_format": "ascii"},
}

# FoamStudio rapor işlemleri (casewriter.function_objects / surface_operation, results_dialogs SURF/VOL_DEF_OPS)
SURFACE_OPERATIONS = ("area-weighted-average", "mass-weighted-average", "mass-flow-rate", "volume-flow-rate",
                      "integral", "max", "min", "sum", "facet-average", "uniformity-index", "area")
VOLUME_OPERATIONS = ("volume-average", "volume-integral", "mass-weighted-average", "max", "min")
# OSCAR Private'ın ürettiği alanlar (SOZLESME (d)); FoamStudio DEF_FIELDS'ten karşılığı olanlar
_REPORT_FIELDS = {"p": "p", "p_rgh": "p", "U": "U", "T": "T", "k": "k", "omega": "omega", "nut": "nut"}

# OSCAR Private residuals.csv sütunu -> FoamStudio kalıntı etiketi (foamstudio/core/logparse.RESIDUAL_LABELS)
RESIDUAL_LABELS = {"p": "continuity", "Ux": "x-velocity", "Uy": "y-velocity", "Uz": "z-velocity", "T": "energy",
                   "k": "k", "omega": "omega"}
_SKIP_COLUMNS = ("iteration", "cont", "pIt")


# --------------------------------------------------------------------------------------------- yardımcılar
def _merged(defaults: dict, given) -> dict:
    out = copy.deepcopy(defaults)
    if isinstance(given, dict):
        for k, v in given.items():
            if isinstance(v, dict) and isinstance(out.get(k), dict):
                out[k] = _merged(out[k], v)
            else:
                out[k] = copy.deepcopy(v)
    return out


def _f(v, default: float = 0.0) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return x if math.isfinite(x) else default


def _vec(v, default=(0.0, 0.0, 0.0)) -> list:
    try:
        out = [float(x) for x in v]
    except (TypeError, ValueError):
        return list(default)
    return out[:3] if len(out) >= 3 else list(default)


def _safe(name: str) -> str:
    return re.sub(r"\W", "_", str(name))


def fo_names(rep: dict) -> list[tuple[str, str | None]]:
    """casewriter.CaseWriter.fo_names / results_oscar.fo_names ile aynı: [(ad, yüzey)]."""
    safe = _safe(rep["name"])
    surfaces = rep.get("surfaces") or []
    kind = rep.get("kind", "surface")
    if kind in ("force", "volume") or len(surfaces) <= 1:
        return [(safe, surfaces[0] if kind == "surface" and surfaces else None)]
    return [(f"{safe}__{s}", s) for s in surfaces]


def _norm_patches(patches) -> list[tuple[str, str]]:
    """Yama listesi -> [(ad, polyMesh tipi)]. Kabul: {ad: tip}, [(ad, tip)], [ad], [{name, foam_type|type}]."""
    out: list[tuple[str, str]] = []
    if isinstance(patches, dict):
        return [(str(k), str(v or "patch")) for k, v in patches.items()]
    for p in patches or []:
        if isinstance(p, str):
            out.append((p, "patch"))
        elif isinstance(p, dict):
            out.append((str(p["name"]), str(p.get("foam_type") or p.get("type") or "patch")))
        else:
            out.append((str(p[0]), str(p[1] if len(p) > 1 and p[1] else "patch")))
    return out


_CONVECTION = {"first-order-upwind": "upwind", "second-order-upwind": "linearUpwind"}
_SYMMETRY_MESH = ("symmetry", "symmetryPlane")
_UNSUPPORTED_MESH = ("cyclic", "cyclicAMI", "cyclicACMI", "cyclicSlip", "wedge", "processor", "processorCyclic")


class _Issues(list):
    def error(self, path, msg):
        self.append(("error", path, msg))

    def warning(self, path, msg):
        self.append(("warning", path, msg))

    def info(self, path, msg):
        self.append(("info", path, msg))


def _get(settings, key, default=None):
    if settings is None:
        return default
    if isinstance(settings, dict):
        return settings.get(key, default)
    return getattr(settings, key, default)


# --------------------------------------------------------------------------------------------- çeviri
def translate(model_dict: dict, patches, settings=None) -> tuple[dict, list[tuple[str, str, str]]]:
    """FoamStudio modeli (foamstudio.json sözlüğü) -> (OSCAR Private vaka sözlüğü, sorunlar).

    patches: polyMesh yama adları ve tipleri. settings: Workbench hücre ayarları (isteğe bağlı; `continuity_tolerance`,
    `mesh_scale`, `freestream`, `force_coeffs`, `init_from_previous`)."""
    md = model_dict if isinstance(model_dict, dict) else {}
    iss = _Issues()
    g = _merged(DEFAULTS["general"], md.get("general"))
    mo = _merged(DEFAULTS["models"], md.get("models"))
    visc = mo["viscous"]
    me = _merged(DEFAULTS["methods"], md.get("methods"))
    co = _merged(DEFAULTS["controls"], md.get("controls"))
    rs = _merged(DEFAULTS["residuals"], md.get("residuals"))
    ini = _merged(DEFAULTS["init"], md.get("init"))
    run = _merged(DEFAULTS["run"], md.get("run"))
    materials = [_merged(_MATERIAL_DEFAULTS, m) for m in (md.get("materials") or [])] or [dict(_MATERIAL_DEFAULTS)]
    zones = [_merged(_ZONE_DEFAULTS, z) for z in (md.get("cell_zones") or [])] or [dict(_ZONE_DEFAULTS)]
    bcs = [_merged(_BC_DEFAULTS, b) for b in (md.get("boundaries") or []) if isinstance(b, dict) and b.get("name")]

    energy = bool(mo.get("energy"))
    model_name = str(visc.get("model"))
    turbulent = model_name != "laminar"

    # ------------------------------------------------------------------ genel
    if g["solver_type"] != "pressure-based":
        iss.error("general.solver_type", f"'{g['solver_type']}' çözücü desteklenmiyor; OSCAR Private basınç tabanlıdır.")
    if g["time"] != "steady":
        iss.error("general.time", f"'{g['time']}' (zamana bağlı) desteklenmiyor; OSCAR Private yalnız sürekli rejim çözer.")
    if g.get("velocity_formulation", "absolute") != "absolute":
        iss.warning("general.velocity_formulation", "Göreli hız formülasyonu yok sayıldı (mutlak hız kullanılır).")
    if g.get("gravity"):
        if energy:
            iss.error("general.gravity", "Yerçekimi (kaldırma) enerji açıkken sonucu değiştirir; OSCAR Private'ta yok.")
        else:
            iss.info("general.gravity", "Enerji kapalıyken yerçekiminin etkisi yok (MiHAD CFD da hidrostatik basıncı "
                                        "p'ye katar); yok sayıldı.")
    op_pressure = _f(g.get("operating_pressure"), 101325.0)

    # ------------------------------------------------------------------ modeller
    if model_name == "k-omega":
        if visc.get("kw_variant") != "sst":
            iss.error("models.viscous.kw_variant", "Standart k-omega desteklenmiyor; yalnız SST k-omega.")
    elif model_name == "k-epsilon":
        if visc.get("ke_variant") not in ("standard", "realizable"):
            iss.error("models.viscous.ke_variant",
                      f"k-epsilon ({visc.get('ke_variant')}) desteklenmiyor; standart ya da realizable k-epsilon seçin.")
    elif model_name == "spalart-allmaras":
        iss.error("models.viscous.model", "Spalart-Allmaras desteklenmiyor; laminer ya da SST k-omega seçin.")
    elif model_name == "les":
        iss.error("models.viscous.model", "LES desteklenmiyor (OSCAR Private sürekli RANS çözer).")
    elif model_name != "laminar":
        iss.error("models.viscous.model", f"Bilinmeyen viskoz model '{model_name}'.")
    near_wall = str(visc.get("near_wall", "standard"))
    turb_block: dict = {}
    k_eps = model_name == "k-epsilon"
    if turbulent and k_eps:
        # k-epsilon ailesi: duvar işlemi standart duvar fonksiyonları (standard | spalding u+) ya da enhanced
        turb_block["prt"] = _f(visc.get("prt"), 0.85)
        if near_wall in ("standard", "spalding"):
            turb_block.update(wall_treatment="standard-wall-functions", wall_function=near_wall)
        elif near_wall == "enhanced":
            turb_block["wall_treatment"] = "enhanced-wall-treatment"
        elif near_wall == "low-re":
            iss.error("models.viscous.near_wall", "k-epsilon ile düşük Re duvar yaklaşımı yok; Enhanced Wall Treatment "
                                                  "seçin (y+ ~ 1 ağlarda duvara kadar çözümlü).")
        else:
            iss.error("models.viscous.near_wall", f"Bilinmeyen duvar yaklaşımı '{near_wall}'.")
    elif turbulent:
        turb_block["prt"] = _f(visc.get("prt"), 0.85)
        if near_wall == "standard":
            turb_block.update(wall_function="standard", omega_wall="wall-function")
        elif near_wall == "spalding":
            turb_block.update(wall_function="spalding", omega_wall="wall-function")
        elif near_wall == "low-re":
            turb_block["omega_wall"] = "menter"
            iss.info("models.viscous.near_wall", "Düşük Re: omega duvar değeri Menter 60ν/(β1 y²); MiHAD CFD'deki "
                                                 "k=1e-10 duvar koşulu yerine MiHAD CFD'de k duvarda sıfır gradyandır.")
        elif near_wall == "enhanced":
            iss.error("models.viscous.near_wall", "Enhanced Wall Treatment yalnız k-epsilon (standart / realizable) ile.")
        else:
            iss.error("models.viscous.near_wall", f"Bilinmeyen duvar yaklaşımı '{near_wall}'.")
    if mo.get("radiation", "off") != "off":
        iss.warning("models.radiation", "Işınım modeli yok sayıldı (MiHAD CFD da bu sürümde yazmıyor).")
    if mo.get("multiphase", "off") != "off":
        iss.warning("models.multiphase", "Çok fazlı model yok sayıldı (MiHAD CFD da bu sürümde yazmıyor).")
    if mo.get("species", "off") != "off":
        iss.error("models.species", f"Tür modeli '{mo.get('species')}' (FGM yanma) desteklenmiyor.")
    if (mo.get("dpm") or {}).get("enabled"):
        iss.error("models.dpm.enabled", "Ayrık faz (sprey/DPM) desteklenmiyor.")
    if (mo.get("ignition") or {}).get("enabled"):
        iss.error("models.ignition.enabled", "Ateşleme modeli desteklenmiyor.")

    # ------------------------------------------------------------------ malzeme / bölgeler
    used = []
    for z in zones:
        if z.get("material") not in used:
            used.append(z.get("material"))
    if len(used) > 1:
        iss.error("cell_zones", "Birden çok malzemeli bölge desteklenmiyor (OSCAR Private tek akışkan): "
                                + ", ".join(str(u) for u in used))
    want = zones[0].get("material") if zones else None
    mat = next((m for m in materials if m.get("name") == want), materials[0])   # CaseModel.material()
    mi = materials.index(mat)
    if mat.get("density_method", "constant") != "constant":
        iss.error(f"materials[{mi}].density_method",
                  f"Yoğunluk yöntemi '{mat['density_method']}' desteklenmiyor; yalnız sabit yoğunluk.")
    if mat.get("viscosity_method", "constant") != "constant":
        if energy:
            iss.error(f"materials[{mi}].viscosity_method", "Sutherland viskozitesi desteklenmiyor; yalnız sabit viskozite.")
        else:
            iss.info(f"materials[{mi}].viscosity_method", "Enerji kapalıyken MiHAD CFD da sabit ν=μ/ρ kullanır; "
                                                          "Sutherland yok sayıldı.")
    fluid = {"rho": _f(mat.get("density"), 1.225), "mu": _f(mat.get("mu"), 1.7894e-5),
             "cp": _f(mat.get("cp"), 1006.43), "k": _f(mat.get("k"), 0.0242)}
    for key, v in fluid.items():
        if not v > 0:
            iss.error(f"materials[{mi}]", f"Malzeme özelliği {key} pozitif olmalı (verilen {v:g}).")

    heat_source = 0.0
    src = [(i, z) for i, z in enumerate(zones) if z.get("source_enabled") and _f(z.get("energy_source")) != 0.0]
    if src and not energy:
        iss.info("cell_zones", "Enerji kapalı: hacimsel ısı kaynağı yok sayıldı (MiHAD CFD da yazmaz).")
    elif len(src) > 1:
        iss.error("cell_zones", "Birden çok bölgede ısı kaynağı desteklenmiyor (OSCAR Private tek, tüm alana kaynak).")
    elif src:
        i, z = src[0]
        if len(zones) > 1:
            iss.error(f"cell_zones[{i}].energy_source", "Isı kaynağı tek bölgeye ait; OSCAR Private kaynağı tüm alana uygular.")
        heat_source = _f(z.get("energy_source"))

    # ------------------------------------------------------------------ sınırlar
    plist = _norm_patches(patches)
    pnames = [n for n, _t in plist]
    by_name = {b["name"]: (i, b) for i, b in enumerate(bcs)}
    for i, b in enumerate(bcs):
        if b["name"] not in pnames:
            iss.warning(f"boundaries[{i}]", f"Sınır '{b['name']}' ağda yok; atlandı.")
    first_inlet = next((b for b in bcs if b.get("zone_type") == "velocity-inlet" and b["name"] in pnames), None)
    any_inlet = next((b for b in bcs if b.get("zone_type") in ("velocity-inlet", "mass-flow-inlet")
                      and b["name"] in pnames), None)
    out_b: dict = {}
    for name, mtype in plist:
        hit = by_name.get(name)
        path = f"boundaries[{hit[0]}]" if hit else f"boundaries.{name}"
        b = hit[1] if hit else None
        if mtype in _UNSUPPORTED_MESH:
            iss.error(path, f"Yama '{name}': ağ tipi '{mtype}' desteklenmiyor.")
            continue
        if mtype == "empty":
            out_b[name] = {"type": "empty"}
            continue
        if mtype in _SYMMETRY_MESH:
            out_b[name] = {"type": "symmetry"}
            continue
        if b is None:
            iss.info(path, f"Yama '{name}' için MiHAD CFD koşulu yok; adyabatik kaymaz duvar yazıldı (MiHAD CFD ile aynı).")
            out_b[name] = {"type": "wall", "thermal": "adiabatic"}
            continue
        e = _boundary(b, path, iss, energy, turbulent)
        if e is not None:
            out_b[name] = e

    if energy and turbulent and near_wall != "low-re":
        hot = [n for n, e in out_b.items() if e.get("type") == "wall" and e.get("thermal", "adiabatic") != "adiabatic"]
        if hot:
            iss.info("boundaries", "OSCAR Private ısıl duvar fonksiyonu Jayatilleke (P-fonksiyonlu); FoamStudio/OpenFOAM "
                                   "alphatWallFunction kullanır — ısı geçişi sonuçları farklı olabilir (" + ", ".join(hot) + ").")

    # ------------------------------------------------------------------ türbülans referansı
    if turbulent:
        ref = first_inlet or any_inlet
        if ref is not None:
            I, L = _intensity_length(ref)
            turb_block["intensity"] = I
            if L is not None:
                turb_block["length_scale"] = L

    # ------------------------------------------------------------------ yöntemler
    mom = str(me.get("momentum"))
    conv = _CONVECTION.get(mom)
    if conv is None:
        iss.warning("methods.momentum", f"Momentum şeması '{mom}' yok; linearUpwind (ikinci mertebe upwind) kullanılır.")
        conv = "linearUpwind"
    if turbulent and me.get("turbulence") != "first-order-upwind":
        iss.warning("methods.turbulence", f"Türbülans şeması '{me.get('turbulence')}' yerine OSCAR Private k ve omega'yı "
                                          "her zaman birinci mertebe upwind ile çözer.")
    if energy and _CONVECTION.get(str(me.get("energy")), "linearUpwind") != conv:
        iss.warning("methods.energy", f"Enerji şeması '{me.get('energy')}' momentumdan farklı; OSCAR Private T için de "
                                      f"momentum şemasını ({conv}) kullanır.")
    lim = str(me.get("gradient_limiter", "none"))
    limit = lim != "none"
    if lim == "cell-md-limited":
        iss.warning("methods.gradient_limiter", "Çok boyutlu sınırlayıcı yok; hücre sınırlayıcısı (Barth-Jespersen) kullanılır.")
    elif lim not in ("none", "cell-limited"):
        iss.warning("methods.gradient_limiter", f"Bilinmeyen sınırlayıcı '{lim}'; hücre sınırlayıcısı kullanılır.")
    if me.get("gradient") != "least-squares":
        iss.info("methods.gradient", f"Gradyan '{me.get('gradient')}' yerine OSCAR Private ağırlıklı en küçük kareler kullanır.")
    if me.get("non_orthogonal", "corrected") != "corrected":
        iss.info("methods.non_orthogonal", f"'{me.get('non_orthogonal')}' laplasyen sınırlaması yok; tam düzeltme kullanılır.")
    pv = str(me.get("p_v_coupling", "SIMPLE"))
    simplec = pv.upper() == "SIMPLEC"
    if pv != "SIMPLE" and not simplec:
        iss.warning("methods.p_v_coupling", f"'{pv}' yerine SIMPLE kullanılır.")
    if not co.get("momentum_predictor", True):
        iss.warning("controls.momentum_predictor", "Momentum öngörücüsü kapatılamaz (SIMPLE her iterasyonda çözer).")
    noc = int(round(_f(me.get("n_non_orth_correctors"), 0.0)))
    if not 0 <= noc <= 50:
        iss.warning("methods.n_non_orth_correctors", f"{noc} değeri 0..50 aralığına kıstırıldı.")
        noc = min(max(noc, 0), 50)
    p_solver = str(co.get("p_solver", "GAMG"))
    if p_solver not in ("GAMG", "PCG"):
        iss.info("controls.p_solver", f"'{p_solver}' tanınmadı; OSCAR Private GAMG dışındaki her değerde PCG kullanır.")
    numerics = {"convection": conv, "limit_gradients": limit,
                "relax": {"p": _f(co.get("urf_pressure"), 1.0 if simplec else 0.3),
                          "U": _f(co.get("urf_momentum"), 0.9 if simplec else 0.7),
                          "turbulence": _f(co.get("urf_turbulence"), 0.9 if simplec else 0.8), "T": _f(co.get("urf_energy"), 0.9)},
                "non_orth_correctors": noc, "pressure_solver": p_solver, "p_rel_tol": _f(co.get("p_rel_tol"), 0.05)}
    if simplec:   # SIMPLEC: gevşetme varsayılanları U 0.9, p 1.0, türbülans 0.9 (FoamStudio'da açıkça verilen değer geçerli)
        numerics["algorithm"] = "SIMPLEC"

    # ------------------------------------------------------------------ yakınsama / koşu
    crit = _merged(DEFAULTS["residuals"]["criteria"], rs.get("criteria"))
    u_comp = [_f(crit.get(c), 1e-3) for c in ("x-velocity", "y-velocity", "z-velocity")]
    # FoamStudio residual_control ile aynı değer: U = bileşen ölçütlerinin en büyüğü; OSCAR'ın tek turbulence ölçütüne
    # FoamStudio'nun k ve omega için yazdığı değerlerin en büyüğü
    k_w = [_f(crit.get("k"), 1e-3), _f(crit.get("omega"), 1e-3)]
    tol = {"p": _f(crit.get("continuity"), 1e-3), "U": max(u_comp), "T": _f(crit.get("energy"), 1e-6),
           "turbulence": max(k_w)}
    if len(set(u_comp)) > 1:
        iss.info("residuals.criteria", "Hız bileşen ölçütleri farklı; OSCAR Private tek U ölçütü olarak en büyüğünü "
                                       "kullanır (MiHAD CFD residualControl ile aynı).")
    if turbulent and k_w[0] != k_w[1]:
        iss.info("residuals.criteria", "k ve omega ölçütleri farklı; OSCAR Private tek türbülans ölçütü olarak en "
                                       "büyüğünü kullanır.")
    if not rs.get("check_convergence", True):
        tol.update(p=0.0, U=0.0, T=0.0, turbulence=0.0)
    ct = _get(settings, "continuity_tolerance")
    tol["continuity"] = _f(ct, CONTINUITY_TOLERANCE) if ct is not None else CONTINUITY_TOLERANCE
    if int(_f(rs.get("average_iterations"), 0)) > 0:
        iss.warning("residuals.average_iterations", "Yakınsama sonrası ortalama desteklenmiyor; çözüm yakınsayınca durur.")
    iters = int(round(_f(run.get("iterations"), 200)))
    if iters < 1:
        iss.error("run.iterations", f"İterasyon sayısı en az 1 olmalı (verilen {iters}).")
    if int(_f(run.get("cores"), 1)) > 1:
        iss.warning("run.cores", f"{run.get('cores')} çekirdek istendi; OSCAR Private bu akışta seri çalışır.")
    control = {"iterations": max(1, iters), "tolerance": tol,
               "log_interval": max(1, int(round(_f(run.get("reporting_interval"), 1))))}

    # ------------------------------------------------------------------ başlangıç
    if ini.get("method", "standard") == "hybrid":
        iss.warning("init.method", "Hibrit başlatma (potentialFoam) yok; standart başlangıç değerleri kullanılır.")
    elif ini.get("method", "standard") != "standard":
        iss.warning("init.method", f"Başlatma yöntemi '{ini.get('method')}' yerine standart kullanılır.")
    if ini.get("patches"):
        iss.error("init.patches", "Bölgesel başlatma (patch / setFields) desteklenmiyor.")
    if _get(settings, "init_from_previous"):
        iss.warning("settings.init_from_previous", "Önceki çözümden başlatma yok; çözüm başlangıç değerlerinden başlar.")
    initial = {"velocity": _vec(ini.get("velocity")), "pressure": _f(ini.get("gauge_pressure"))}
    if energy:
        initial["temperature"] = _f(ini.get("temperature"), 300.0)
    if turbulent:   # casewriter.internal_value: max(., 1e-12)
        initial["k"] = max(_f(ini.get("k"), 1.0), 1e-12)
        initial["omega"] = max(_f(ini.get("omega"), 1.0), 1e-12)

    # ------------------------------------------------------------------ Workbench ayarları
    if _get(settings, "freestream"):
        iss.error("settings.freestream", "Workbench serbest akım ayarı OSCAR Private'ta desteklenmiyor.")
    if _get(settings, "force_coeffs"):
        iss.error("settings.force_coeffs", "Workbench kuvvet katsayısı (forceCoeffs) ayarı OSCAR Private'ta desteklenmiyor.")

    # ------------------------------------------------------------------ raporlar / çıktı
    reports = _reports(md.get("reports") or [], set(pnames), iss, energy, turbulent)
    output = {"dir": "results", "vtu": True,
              "foam": {"enabled": True, "pressure": "absolute" if energy else "kinematic",
                       "format": str(run.get("write_format") or "ascii")}}
    if energy:      # çalışma basıncı yalnız mutlak basınç kipinde anlamlı (çözücü aksi halde uyarır)
        output["foam"]["operating_pressure"] = op_pressure
    if reports:
        output["reports"] = reports

    case = {"schema": CASE_SCHEMA,
            "mesh": {"type": "polyMesh", "path": "constant/polyMesh", "scale": _f(_get(settings, "mesh_scale"), 1.0) or 1.0},
            "physics": {"flow": True, "energy": energy, "turbulence": _turbulence_model(model_name, visc)},
            "fluid": fluid, "initial": initial, "boundaries": out_b, "numerics": numerics, "control": control,
            "output": output}
    if energy and heat_source:
        case["physics"]["heat_source"] = heat_source
    if turbulent:
        case["turbulence"] = turb_block
    return case, list(iss)


def _turbulence_model(model_name: str, visc: dict) -> str:
    """FoamStudio viskoz modeli -> OSCAR Private physics.turbulence (kayıtlı model adı)."""
    if model_name == "laminar":
        return "laminar"
    if model_name == "k-epsilon":
        return "realizable-k-epsilon" if visc.get("ke_variant") == "realizable" else "k-epsilon"
    return "k-omega-sst"


def _intensity_length(b: dict) -> tuple[float, float | None]:
    """Giriş ya da geri akış türbülansı: (şiddet [-], uzunluk ölçeği [m] | None) — casewriter.turbulence_values."""
    I = _f(b.get("turb_intensity"), 5.0) / 100.0
    spec = b.get("turb_spec")
    if spec == "intensity-length-scale":
        return I, _f(b.get("turb_length_scale"), 0.01)
    if spec == "intensity-hydraulic-diameter":
        return I, 0.07 * _f(b.get("hydraulic_diameter"), 0.1)
    return I, None


def _turbulence_keys(b: dict, path: str, iss: _Issues) -> dict:
    spec = b.get("turb_spec")
    e = {"turb_intensity": _f(b.get("turb_intensity"), 5.0)}
    if spec == "intensity-length-scale":
        e["length_scale"] = _f(b.get("turb_length_scale"), 0.01)
    elif spec == "intensity-hydraulic-diameter":
        e["hydraulic_diameter"] = _f(b.get("hydraulic_diameter"), 0.1)
    elif spec == "intensity-viscosity-ratio":
        e["viscosity_ratio"] = _f(b.get("turb_viscosity_ratio"), 10.0)
    elif spec == "values":
        e = {"k_value": _f(b.get("k_value"), 1.0), "omega_value": _f(b.get("omega_value"), 1.0)}
    else:
        iss.error(f"{path}.turb_spec", f"Bilinmeyen türbülans tanımı '{spec}'.")
    return e


def _boundary(b: dict, path: str, iss: _Issues, energy: bool, turbulent: bool) -> dict | None:
    z = b.get("zone_type", "wall")
    name = b["name"]
    if z == "velocity-inlet":
        if b.get("vel_spec", "magnitude-normal") == "magnitude-normal":
            e = {"type": "velocity-inlet", "velocity_magnitude": abs(_f(b.get("vel_mag"), 1.0))}
        else:
            e = {"type": "velocity-inlet", "velocity": _vec(b.get("vel_vec"), (1.0, 0.0, 0.0))}
            if _f(b.get("velocity_ramp_time")) > 0:
                iss.warning(f"{path}.velocity_ramp_time", "Hız rampası yok sayıldı (sürekli rejimde son değer kullanılır).")
    elif z == "mass-flow-inlet":
        e = {"type": "mass-flow-inlet", "mass_flow": _f(b.get("mass_flow"), 1.0)}
    elif z == "pressure-outlet":
        e = {"type": "pressure-outlet", "pressure": _f(b.get("gauge_pressure"))}
    elif z == "pressure-inlet":
        iss.error(f"{path}.zone_type", f"Sınır '{name}': basınç girişi (toplam basınç) desteklenmiyor; OSCAR Private "
                                       "basınç sınırında statik basınç uygular.")
        return None
    elif z == "symmetry":
        return {"type": "symmetry"}
    elif z == "empty":
        return {"type": "empty"}
    elif z in ("cyclic", "wedge", "constraint"):
        iss.error(f"{path}.zone_type", f"Sınır '{name}': '{z}' tipi desteklenmiyor.")
        return None
    elif z == "wall":
        return _wall(b, path, iss, energy)
    else:
        iss.error(f"{path}.zone_type", f"Sınır '{name}': bilinmeyen tip '{z}'.")
        return None
    if energy:
        e["temperature"] = _f(b.get("temperature"), 300.0)   # giriş: sabit; çıkış: geri akış sıcaklığı
    if turbulent:
        e.update(_turbulence_keys(b, path, iss))
    return e


def _wall(b: dict, path: str, iss: _Issues, energy: bool) -> dict:
    e: dict = {"type": "wall"}
    if b.get("shear", "no-slip") == "zero-shear":
        iss.error(f"{path}.shear", f"Duvar '{b['name']}': kaymalı (zero-shear) duvar desteklenmiyor.")
    if b.get("wall_motion") == "moving":
        e["wall_velocity"] = _vec(b.get("wall_velocity"))
    if not energy:
        e["thermal"] = "adiabatic"
        return e
    cond = b.get("thermal_condition", "heat-flux")
    if cond == "temperature":
        e.update(thermal="temperature", wall_temperature=_f(b.get("wall_temperature"), 300.0))
    elif cond == "convection":
        e.update(thermal="convection", htc=_f(b.get("htc"), 10.0),
                 free_stream_temperature=_f(b.get("free_stream_temperature"), 300.0))
    elif cond == "heat-flux":
        q = _f(b.get("heat_flux"))
        e.update(thermal="heat-flux", heat_flux=q) if q != 0.0 else e.update(thermal="adiabatic")
    else:
        iss.error(f"{path}.thermal_condition", f"Duvar '{b['name']}': bilinmeyen ısıl koşul '{cond}'.")
    if cond != "temperature" and _f(b.get("wall_thickness")) > 0 and _f(b.get("wall_conductivity")) > 0 and \
            not (cond == "heat-flux" and e.get("thermal") == "adiabatic"):
        iss.warning(f"{path}.wall_thickness", f"Duvar '{b['name']}': ince duvar ısıl direnci yok sayıldı.")
    return e


def _reports(reps: list, pnames: set, iss: _Issues, energy: bool, turbulent: bool) -> list[dict]:
    out: list[dict] = []
    for i, r0 in enumerate(reps):
        if not isinstance(r0, dict) or not r0.get("name"):
            continue
        r = _merged(_REPORT_DEFAULTS, r0)
        path = f"reports[{i}]"
        kind, op = r.get("kind", "surface"), r.get("operation")
        surfaces = list(r.get("surfaces") or [])
        if kind == "force":
            pts = [s for s in surfaces if s in pnames]
            if len(pts) != len(surfaces):
                iss.warning(f"{path}.surfaces", f"Rapor '{r['name']}': ağda olmayan yüzeyler atlandı.")
            if not pts:
                iss.info(path, f"Rapor '{r['name']}': kuvvet raporunda yüzey yok; yazılmadı (MiHAD CFD da yazmaz).")
                continue
            out.append({"name": _safe(r["name"]), "kind": "force", "operation": "force", "patches": pts})
            continue
        known = VOLUME_OPERATIONS if kind == "volume" else SURFACE_OPERATIONS if kind == "surface" else ()
        if not known:
            iss.warning(f"{path}.kind", f"Rapor '{r['name']}': bilinmeyen tür '{kind}'; atlandı.")
            continue
        if op not in known:
            iss.warning(f"{path}.operation", f"Rapor '{r['name']}': işlem '{op}' tanınmadı; atlandı.")
            continue
        if op in ("mass-flow-rate", "volume-flow-rate"):
            field = "phi"
        elif op == "area":
            field = None
        else:
            q = r.get("quantity")
            field = _REPORT_FIELDS.get(q)
            why = None
            if field is None:
                why = f"alan '{q}' OSCAR Private'ta yok"
            elif field == "T" and not energy:
                why = "enerji kapalı (T yok)"
            elif field in ("k", "omega", "nut") and not turbulent:
                why = "laminer akış (türbülans alanı yok)"
            if why:
                iss.warning(f"{path}.quantity", f"Rapor '{r['name']}': {why}; atlandı.")
                continue
            if q == "p_rgh":
                iss.info(f"{path}.quantity", f"Rapor '{r['name']}': p_rgh yerine p (yerçekimi yok).")
        base = {"kind": kind, "operation": op}
        if field:
            base["field"] = field
        if kind == "volume":
            out.append({"name": _safe(r["name"]), **base})
            continue
        if not surfaces:
            iss.info(path, f"Rapor '{r['name']}': yüzey seçilmemiş; yazılmadı (MiHAD CFD da yazmaz).")
            continue
        for fo, surf in fo_names(r):
            if surf not in pnames:
                iss.warning(f"{path}.surfaces", f"Rapor '{r['name']}': yüzey '{surf}' ağda yok; atlandı.")
                continue
            out.append({"name": fo, **base, "patch": surf})
    return out


# --------------------------------------------------------------------------------------------- kalıntı geçmişi
def residuals_to_foamstudio(residuals_csv_path, out_json_path) -> int:
    """OSCAR Private `residuals.csv` -> FoamStudio `foamstudio_residuals.json`.

    Biçim (foamstudio/ui/mainwindow.py `_handle_event` / `_save_residual_history` / `_load_residual_history`):
    JSON listesi, kayıt `{"i": iterasyon, "t": zaman, "r": {etiket: değer}}`; sürekli rejimde FoamStudio'nun zamanı
    OpenFOAM `Time = N` değeri, yani iterasyondur (`t = i`). Etiketler logparse.RESIDUAL_LABELS ile aynı; `cont` ve `pIt`
    sütunları atlanır; sonlu olmayan değerler yazılmaz. Döner: kayıt sayısı."""
    recs: list[dict] = []
    with open(residuals_csv_path, newline="", encoding="utf-8-sig") as fh:
        rd = csv.reader(fh)
        header = None
        for row in rd:
            row = [c.strip() for c in row]
            if not row or not any(row):
                continue
            if header is None:
                header = row
                continue
            try:
                it = int(float(row[0]))
            except (ValueError, IndexError):
                continue
            r: dict = {}
            for col, val in zip(header[1:], row[1:]):
                lab = RESIDUAL_LABELS.get(col)
                if lab is None or col in _SKIP_COLUMNS:
                    continue
                try:
                    v = float(val)
                except ValueError:
                    continue
                if math.isfinite(v):
                    r[lab] = v
            recs.append({"i": it, "t": float(it), "r": r})
    recs = recs[-MAX_HISTORY:]
    out = Path(out_json_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=out.name + ".", suffix=".tmp", dir=str(out.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(recs))
        os.replace(tmp, out)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return len(recs)
