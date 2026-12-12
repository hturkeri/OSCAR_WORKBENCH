# KULLANIM DIŞI: OSCAR Private artık FoamStudio kopyasını (bilesenler/oscar_private/GUI) kullanır; bu modül yalnız geriye dönük uyumluluk/testler için durur.
"""OSCAR Private Kurulum düzenleyicisinin Qt'siz model katmanı (İP-6).

`workbench/ui/oscar_private_setup.py` (PySide6 penceresi) yalnız bu modeli görüntüler; tüm kurallar (yama tipi tahmini,
alan tanımları, doğrulama, kaydet/aç) burada olup Qt'siz test edilebilir.

Veri sözleşmesi: `settings["case"]` (bilesenler/oscar_private/docs/SOZLESME.md): physics, fluid, turbulence, initial,
numerics, control, mesh.scale, output.vtu, boundaries.<yama>.{...}. Küresel bölümler `to_case()` ile tam (varsayılanlar
açık) yazılır; `boundaries` seyrektir (yalnız kullanıcının/dosyanın verdiği anahtarlar; eksik = sözleşme varsayılanı).
Kayıpsızlık: `SetupModel(p, m.to_case()).to_case() == m.to_case()`; bilinmeyen anahtarlar da korunur.
"""
from __future__ import annotations

import copy
import math
import re
from dataclasses import dataclass, field
from typing import Any

from .oscar_private_common import (ZONE_TO_TYPE, _inlet_value_problem, canon_bc_type, guess_zone, is_inlet_type)

SAVE_FORMAT = "oscar-private-setup/1"


# --------------------------------------------------------------------------------------------- alan tanımları
@dataclass(frozen=True)
class Field:
    key: str                    # sözleşme anahtarı (küresel: "fluid.rho"; sınır: "velocity_magnitude")
    label: str                  # Türkçe etiket
    unit: str = ""
    kind: str = "float"         # float | int | bool | choice | vec3
    default: Any = None         # sözleşme varsayılanı (boş bırakılınca geçerli olan); None = zorunlu / yok
    choices: tuple = ()         # ((değer, etiket), ...)
    tip: str = ""
    needs_energy: bool = False  # enerji kapalıyken anlamsız


F = Field
# çözücüde kayıtlı türbülans modelleri (bilesenler/oscar_private/src/turbulence/)
TURBULENCE_MODELS = ("laminar", "k-omega-sst", "k-epsilon", "realizable-k-epsilon")
PHYSICS_FIELDS = [
    F("physics.flow", "Akış (momentum + basınç)", "", "bool", True, tip="Kapalıysa yalnız ısı iletimi (katı) çözülür."),
    F("physics.energy", "Enerji denklemi", "", "bool", False, tip="Sıcaklık alanını çözer."),
    F("physics.turbulence", "Türbülans modeli", "", "choice", "laminar",
      (("laminar", "Laminer"), ("k-omega-sst", "k-ω SST"), ("k-epsilon", "Standart k-ε"),
       ("realizable-k-epsilon", "Realizable k-ε"))),
    F("physics.heat_source", "Hacimsel ısı kaynağı", "W/m³", "float", 0.0, tip="Enerji denklemi açıkken etkilidir.",
      needs_energy=True),
]
FLUID_FIELDS = [
    F("fluid.rho", "Yoğunluk ρ", "kg/m³", "float", 1.225), F("fluid.mu", "Dinamik viskozite μ", "Pa·s", "float", 1.7894e-5),
    F("fluid.cp", "Özgül ısı cp", "J/kg/K", "float", 1006.43), F("fluid.k", "Isıl iletkenlik k", "W/m/K", "float", 0.0242),
]
TURB_FIELDS = [
    F("turbulence.intensity", "Türbülans şiddeti (varsayılan)", "-", "float", 0.05, tip="Oran (0.05 = %5)."),
    F("turbulence.length_scale", "Türbülans uzunluk ölçeği (varsayılan)", "m", "float", 0.01),
    F("turbulence.prt", "Türbülans Prandtl sayısı Prt", "-", "float", 0.85, needs_energy=True),
    F("turbulence.wall_treatment", "Duvar işlemi (k-ε)", "", "choice", "standard-wall-functions",
      (("standard-wall-functions", "Standart duvar fonksiyonları"), ("enhanced-wall-treatment", "Enhanced wall treatment")),
      tip="Yalnız k-ε modellerinde: standart duvar fonksiyonları (duvar hücresi y+ 30-300) ya da enhanced "
          "(iki katmanlı, y+ ~ 1 ağlarda duvara kadar çözümlü, kaba ağlarda duvar fonksiyonu gibi)."),
]
INITIAL_FIELDS = [
    F("initial.velocity", "Başlangıç hızı [x y z]", "m/s", "vec3", [0.0, 0.0, 0.0]),
    F("initial.pressure", "Başlangıç basıncı (gauge)", "Pa", "float", 0.0),
    F("initial.temperature", "Başlangıç sıcaklığı", "K", "float", 300.0, needs_energy=True),
    F("initial.k", "Başlangıç k (boş = girişten)", "m²/s²", "float", None),
    F("initial.omega", "Başlangıç ω (boş = girişten)", "1/s", "float", None),
]
NUMERICS_FIELDS = [
    F("numerics.convection", "Konveksiyon şeması", "", "choice", "linearUpwind",
      (("upwind", "upwind (1. derece)"), ("linearUpwind", "linearUpwind (2. derece)"))),
    F("numerics.limit_gradients", "Gradyan sınırlayıcı", "", "bool", True),
    F("numerics.relax.U", "Gevşetme: hız U", "-", "float", 0.7), F("numerics.relax.p", "Gevşetme: basınç p", "-", "float", 0.3),
    F("numerics.relax.T", "Gevşetme: sıcaklık T", "-", "float", 0.9, needs_energy=True),
    F("numerics.relax.turbulence", "Gevşetme: k-ω", "-", "float", 0.8),
    F("numerics.non_orth_correctors", "Non-ortogonal düzeltici sayısı", "", "int", 1),
    F("numerics.pressure_solver", "Basınç çözücüsü", "", "choice", "GAMG",
      (("GAMG", "GAMG (çok ağlı)"), ("PCG", "PCG"))),
    F("numerics.p_rel_tol", "Basınç doğrusal çözücü bağıl tol.", "-", "float", 0.05),
]
CONTROL_FIELDS = [
    F("control.iterations", "Azami iterasyon", "", "int", 500),
    F("control.tolerance.U", "Ölçüt: hız U", "-", "float", 1e-5), F("control.tolerance.p", "Ölçüt: basınç p", "-", "float", 1e-4),
    F("control.tolerance.T", "Ölçüt: sıcaklık T", "-", "float", 1e-6, needs_energy=True),
    F("control.tolerance.continuity", "Ölçüt: süreklilik (bağıl)", "-", "float", 1e-6),
    F("control.tolerance.turbulence", "Ölçüt: k-ω", "-", "float", 1e-4),
    F("control.log_interval", "Günlük aralığı", "iter.", "int", 1),
    F("mesh.scale", "Ağ ölçek çarpanı", "-", "float", 1.0, tip="Nokta koordinatları bu değerle çarpılır (mm ağ için 0.001)."),
    F("output.vtu", "VTU/VTP sonuç dosyaları yaz", "", "bool", True),
]
GLOBAL_FIELDS = {f.key: f for f in (PHYSICS_FIELDS + FLUID_FIELDS + TURB_FIELDS + INITIAL_FIELDS + NUMERICS_FIELDS
                                    + CONTROL_FIELDS)}
GLOBAL_GROUPS = [("physics", "Fizik", PHYSICS_FIELDS), ("fluid", "Akışkan", FLUID_FIELDS), ("turbulence", "Türbülans", TURB_FIELDS),
                 ("initial", "Başlangıç değerleri", INITIAL_FIELDS), ("numerics", "Sayısal ayarlar", NUMERICS_FIELDS),
                 ("control", "Yakınsama ve çıktı", CONTROL_FIELDS)]

FLUID_PRESETS = {
    "air20": ("Hava 20 °C (1 atm)", {"rho": 1.204, "mu": 1.825e-5, "cp": 1006.43, "k": 0.0257}),
    "air15": ("Hava 15 °C (ISA, çözücü varsayılanı)", {"rho": 1.225, "mu": 1.7894e-5, "cp": 1006.43, "k": 0.0242}),
}

PATCH_TYPES = (("velocity-inlet", "Hız girişi"), ("mass-flow-inlet", "Kütle debisi girişi"), ("pressure-outlet", "Basınç çıkışı"),
               ("wall", "Duvar"), ("symmetry", "Simetri"), ("empty", "Boş (2B)"))
PATCH_TYPE_LABEL = dict(PATCH_TYPES)
THERMAL_CHOICES = (("adiabatic", "Adyabatik"), ("temperature", "Sabit sıcaklık"), ("heat-flux", "Isı akısı"),
                   ("convection", "Taşınım (h, T∞)"))
_TURB_BC = [F("turbulent_intensity", "Türbülans şiddeti", "-", "float", None, tip="Oran; boş = genel değer."),
            F("length_scale", "Türbülans uzunluk ölçeği", "m", "float", None, tip="Boş = genel değer / 0.07·Dh."),
            F("hydraulic_diameter", "Hidrolik çap Dh", "m", "float", None)]
_T_IN = F("temperature", "Giriş sıcaklığı", "K", "float", 300.0, needs_energy=True)
_BC_FIELDS = {
    "velocity-inlet": [F("velocity_magnitude", "Hız büyüklüğü (yüze dik, içeri)", "m/s", "float", None, tip="0 geçerlidir."), _T_IN, *_TURB_BC],
    "mass-flow-inlet": [F("mass_flow", "Kütle debisi", "kg/s", "float", None, tip="0 geçerlidir."), _T_IN, *_TURB_BC],
    "pressure-outlet": [F("pressure", "Basınç (gauge)", "Pa", "float", 0.0),
                        F("temperature", "Geri akış sıcaklığı", "K", "float", 300.0, needs_energy=True), *_TURB_BC],
    "wall": [F("thermal", "Isıl koşul", "", "choice", "adiabatic", THERMAL_CHOICES, needs_energy=True),
             F("wall_velocity", "Duvar hızı [x y z]", "m/s", "vec3", [0.0, 0.0, 0.0])],
    "symmetry": [], "empty": [],
}
_VEC_IN = F("velocity", "Hız vektörü [x y z]", "m/s", "vec3", None)
_THERMAL_FIELDS = {"temperature": [F("wall_temperature", "Duvar sıcaklığı", "K", "float", None, needs_energy=True)],
                   "heat-flux": [F("heat_flux", "Isı akısı (akışkana +)", "W/m²", "float", None, needs_energy=True)],
                   "convection": [F("htc", "Taşınım katsayısı h", "W/m²/K", "float", 10.0, needs_energy=True),
                                  F("free_stream_temperature", "Dış sıcaklık T∞", "K", "float", 300.0, needs_energy=True)]}
_ALL_BC_KEYS = {"velocity_magnitude", "velocity", "mass_flow", "pressure", "temperature", "thermal", "wall_temperature", "heat_flux",
                "htc", "free_stream_temperature", "wall_velocity", "turbulent_intensity", "length_scale", "hydraulic_diameter"}
_BC_ALIAS = {"vel_mag": "velocity_magnitude", "gauge_pressure": "pressure", "t_inf": "free_stream_temperature",
             "turb_intensity_frac": "turbulent_intensity"}


def _canon_bc(b: dict) -> dict:
    """Takma adlı sınır anahtarlarını sözleşme adlarına çevirir (anlam değişmez)."""
    out = {}
    for k, v in b.items():
        out[_BC_ALIAS.get(k, k)] = v
    pct = out.pop("turb_intensity", None)               # yüzde olarak verilmişse oran anahtarına (sözleşme: /100)
    if pct is not None:
        x = _f(pct)
        out["turbulent_intensity"] = x / 100.0 if x is not None else pct
    return out


def _strip(msg: str) -> str:
    """_inlet_value_problem iletisinden "giriş 'x': " önekini ve "(anahtar)" sonekini atar."""
    msg = msg.split(": ", 1)[1] if ": " in msg else msg
    return re.sub(r"\s*\([\w.\-]+\)$", "", msg)


def _relevant_bc_keys(t: str, bc: dict) -> set:
    return {f.key for f in bc_field_specs(t, bc)}


def bc_field_specs(t: str, bc: dict | None = None, vmode: str | None = None) -> list[Field]:
    """Sınır tipine (ve hız kipi / ısıl koşula) göre gösterilecek alanlar."""
    bc = bc or {}
    fl = list(_BC_FIELDS.get(t, []))
    if t == "velocity-inlet" and (vmode or velocity_mode(bc)) == "vector":
        fl = [_VEC_IN if f.key == "velocity_magnitude" else f for f in fl]
    if t == "wall":
        th = str(bc.get("thermal") or "adiabatic").lower()
        th = {"fixed-temperature": "temperature"}.get(th, th)
        fl += _THERMAL_FIELDS.get(th, [])
    return fl


def velocity_mode(bc: dict) -> str:
    """'magnitude' (varsayılan) | 'vector' (yalnız `velocity` verilmiş ve `velocity_magnitude` yok)."""
    return "vector" if bc.get("velocity") is not None and bc.get("velocity_magnitude") is None else "magnitude"


# --------------------------------------------------------------------------------------------- değer ayrıştırma
def parse_number(text) -> tuple[Any, bool]:
    """Metin -> (sayı | None | ham metin, geçerli mi). Boş = (None, True); ondalık virgül kabul; çözülemezse (ham, False)."""
    if text is None:
        return None, True
    if isinstance(text, bool):
        return text, True
    if isinstance(text, (int, float)):
        return text, True
    s = str(text).strip()
    if not s:
        return None, True
    try:
        return float(s.replace(",", ".")), True
    except ValueError:
        return s, False


def parse_int(text) -> tuple[Any, bool]:
    v, ok = parse_number(text)
    if not ok or v is None:
        return v, ok
    if not math.isfinite(v) or v != int(v):
        return (text if isinstance(text, str) else v), False
    return int(v), True


def parse_vec3(text) -> tuple[Any, bool]:
    if text is None:
        return None, True
    if isinstance(text, (list, tuple)):
        return list(text), True
    s = str(text).strip().strip("[]()")
    if not s:
        return None, True
    parts = re.split(r"[;\s]+", s) if re.search(r"[;\s]", s) else s.split(",")
    try:
        v = [float(p.replace(",", ".")) for p in parts if p.strip()]
    except ValueError:
        return str(text), False
    return (v, True) if len(v) == 3 else (str(text), False)


def format_value(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "evet" if v else "hayır"
    if isinstance(v, (list, tuple)):
        return " ".join(format_value(x) for x in v)
    if isinstance(v, float):
        return f"{v:.10g}"
    return str(v)


def _f(v):
    """Sonlu/sonsuz dahil sayı ya da None (bool sayılmaz)."""
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------------------------- yama / sorun
@dataclass
class Patch:
    name: str
    hint: str = ""           # mesher anlamsal tür ipucu (inlet/outlet/wall...)
    foam_type: str = "patch"
    n_faces: int = 0

    @property
    def unsupported(self) -> bool:
        return self.foam_type in ("cyclic", "cyclicAMI", "wedge", "processor")


def load_patches(data) -> list[Patch]:
    """--patches dosyası: [{name,type,foam_type,nFaces}] ya da {"patches": [...]}."""
    if isinstance(data, dict):
        data = data.get("patches", [])
    out = []
    for p in data or []:
        if isinstance(p, Patch):
            out.append(p)
        elif isinstance(p, str):
            out.append(Patch(p))
        elif isinstance(p, dict) and p.get("name"):
            out.append(Patch(str(p["name"]), str(p.get("type") or p.get("hint") or ""),
                             str(p.get("foam_type") or "patch"), int(_f(p.get("nFaces", p.get("n_faces", 0))) or 0)))
    return out


def guess_patch_type(p: Patch) -> str | None:
    """Ağ yamasından sınır tipi tahmini (build_case ile aynı öncelik); belirlenemez/desteklenmezse None."""
    if p.foam_type == "empty":
        return "empty"
    if p.foam_type in ("symmetry", "symmetryPlane"):
        return "symmetry"
    if p.unsupported:
        return None
    z = guess_zone(p.name, p.hint, p.foam_type)
    return ZONE_TO_TYPE.get(z) if z else None


@dataclass(frozen=True)
class Issue:
    level: str       # error | warning | info
    scope: str       # "global" | yama adı
    key: str         # ilgili alan anahtarı (UI'de odaklanmak için)
    message: str

    @property
    def text(self) -> str:
        return self.message if self.scope == "global" else f"[{self.scope}] {self.message}"


# --------------------------------------------------------------------------------------------- model
def default_globals() -> dict:
    d: dict = {}
    for k, f in GLOBAL_FIELDS.items():
        if f.default is None:
            continue
        _set_path(d, k, copy.deepcopy(f.default))
    return d


def _set_path(d: dict, path: str, v) -> None:
    parts = path.split(".")
    for p in parts[:-1]:
        if not isinstance(d.get(p), dict):
            d[p] = {}
        d = d[p]
    d[parts[-1]] = v


def _get_path(d: dict, path: str, default=None):
    for p in path.split("."):
        if not isinstance(d, dict) or p not in d:
            return default
        d = d[p]
    return d


def _del_path(d: dict, path: str) -> None:
    parts = path.split(".")
    for p in parts[:-1]:
        d = d.get(p) if isinstance(d, dict) else None
        if d is None:
            return
    if isinstance(d, dict):
        d.pop(parts[-1], None)


def _merge(dst: dict, src: dict) -> dict:
    for k, v in (src or {}).items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _merge(dst[k], v)
        else:
            dst[k] = copy.deepcopy(v)
    return dst


class SetupModel:
    """Kurulum düzenleyicisi modeli. `SetupModel(patches, case)`; `to_case()` -> settings["case"]."""

    def __init__(self, patches, case: dict | None = None):
        self.patches: list[Patch] = [p for p in (patches or []) if isinstance(p, Patch)] or load_patches(patches)   # Patch ya da {name,type,foam_type,nFaces}
        case = copy.deepcopy(case or {})
        if "case" in case and isinstance(case["case"], dict) and "physics" not in case:
            case = case["case"]                                  # {"format":..,"case":{..}} sarmalı
        bcs = case.pop("boundaries", None)
        self._extra_top = {k: v for k, v in case.items() if k not in ("schema", "mesh", "output", "physics", "fluid", "turbulence",
                                                                     "initial", "numerics", "control")}
        self.g: dict = default_globals()
        _merge(self.g, {k: v for k, v in case.items() if k in ("physics", "fluid", "turbulence", "initial", "numerics", "control")})
        scale = (case.get("mesh") or {}).get("scale")
        if scale is not None:
            _set_path(self.g, "mesh.scale", scale)
        vtu = (case.get("output") or {}).get("vtu")
        if vtu is not None:
            _set_path(self.g, "output.vtu", vtu)
        self.bcs: dict[str, dict] = {}
        self.orphans: dict[str, Any] = {}            # ağda olmayan (ya da "default") sınır girdileri, olduğu gibi korunur
        self._stash: dict[str, dict] = {}
        self._vmode: dict[str, str] = {}              # kullanıcının seçtiği hız kipi (değer boşken de korunur)
        names = {p.name for p in self.patches}
        for n, b in (bcs if isinstance(bcs, dict) else {}).items():
            if n in names and isinstance(b, dict):
                self.bcs[n] = _canon_bc(copy.deepcopy(b))
            else:
                self.orphans[n] = copy.deepcopy(b)
        for p in self.patches:                         # tip: dosyadaki > ağ yapısı/ad tahmini
            b = self.bcs.get(p.name)
            explicit = None
            if b is not None and b.get("type") is not None:
                explicit = canon_bc_type(b.get("type")) or str(b.get("type"))
            if p.foam_type == "empty":
                t = "empty"
            elif p.foam_type in ("symmetry", "symmetryPlane") and not explicit:
                t = "symmetry"
            elif explicit:
                t = explicit
            else:
                t = guess_patch_type(p)
            if t is not None:
                self.bcs.setdefault(p.name, {})["type"] = t
        self._initial_snapshot = self.to_case()

    # ------------------------------------------------------------------ küresel alanlar
    def get(self, path: str):
        """Değer (kayıtlı ya da sözleşme varsayılanı)."""
        v = _get_path(self.g, path, None)
        if v is None and path in GLOBAL_FIELDS:
            return GLOBAL_FIELDS[path].default
        return v

    def set(self, path: str, value) -> None:
        if value is None:
            f = GLOBAL_FIELDS.get(path)
            if f is not None and f.default is not None:
                _set_path(self.g, path, copy.deepcopy(f.default))   # boş = sözleşme varsayılanı AÇIKÇA yazılır (to_case "varsayılanlar açık")
            else:
                _del_path(self.g, path)                  # varsayılanı olmayan alan: boş = "otomatik" (anahtar yok)
        else:
            _set_path(self.g, path, value)

    def set_text(self, path: str, text) -> None:
        """UI metninden: alan türüne göre ayrıştırır; geçersizse ham metni saklar (doğrulama bildirir)."""
        f = GLOBAL_FIELDS.get(path)
        kind = f.kind if f else "float"
        v = {"int": parse_int, "vec3": parse_vec3}.get(kind, parse_number)(text)[0]
        self.set(path, v)

    def apply_fluid_preset(self, key: str) -> None:
        for k, v in FLUID_PRESETS[key][1].items():
            self.set("fluid." + k, v)

    def fluid_preset(self) -> str | None:
        cur = {k: _f(self.get("fluid." + k)) for k in ("rho", "mu", "cp", "k")}
        for key, (_t, vals) in FLUID_PRESETS.items():
            if all(cur[k] is not None and math.isclose(cur[k], v, rel_tol=1e-9) for k, v in vals.items()):
                return key
        return None

    # ------------------------------------------------------------------ yamalar / sınırlar
    def patch(self, name: str) -> Patch:
        return next(p for p in self.patches if p.name == name)

    def bc_type(self, name: str) -> str | None:
        return (self.bcs.get(name) or {}).get("type")

    def bc(self, name: str) -> dict:
        return self.bcs.get(name) or {}

    def bc_fields(self, name: str) -> list[Field]:
        return bc_field_specs(self.bc_type(name) or "", self.bc(name), self._vmode.get(name))

    def vel_mode(self, name: str) -> str:
        return self._vmode.get(name) or velocity_mode(self.bc(name))

    def bc_value(self, name: str, key: str):
        """Kayıtlı değer; yoksa sözleşme varsayılanı (alan tanımından)."""
        b = self.bc(name)
        if b.get(key) is not None:
            return b[key]
        for f in self.bc_fields(name):
            if f.key == key:
                return f.default
        return None

    def set_bc_type(self, name: str, t: str | None) -> None:
        """Tipi değiştirir; yeni tipte anlamsız anahtarlar yedeğe alınır (tipi geri alırsanız değerler döner)."""
        p = self.patch(name)
        if p.foam_type == "empty":
            t = "empty"
        b = self.bcs.setdefault(name, {})
        old = b.get("type")
        if t == old:
            return
        st = self._stash.setdefault(name, {})
        b["type"] = t
        keep = _relevant_bc_keys(t or "", {**b, "type": t}) | {"type"}
        # her iki hız kipi de geçerli sayılır
        if t == "velocity-inlet":
            keep |= {"velocity", "velocity_magnitude"}
        if t == "wall":
            keep |= {"wall_temperature", "heat_flux", "htc", "free_stream_temperature"}
        for k in list(b):
            if k not in keep and k in _ALL_BC_KEYS:
                st[k] = b.pop(k)
        for k in list(st):
            if k in keep and k not in b:
                b[k] = st.pop(k)
        if t is None:
            b.pop("type", None)

    def set_bc(self, name: str, key: str, value) -> None:
        b = self.bcs.setdefault(name, {})
        if value is None:
            b.pop(key, None)
        else:
            b[key] = value

    def set_bc_text(self, name: str, key: str, text) -> None:
        kind = next((f.kind for f in self.bc_fields(name) if f.key == key), "float")
        v = {"vec3": parse_vec3, "int": parse_int}.get(kind, parse_number)(text)[0]
        self.set_bc(name, key, v)

    def set_velocity_mode(self, name: str, mode: str) -> None:
        self._vmode[name] = mode
        b = self.bcs.setdefault(name, {})
        st = self._stash.setdefault(name, {})
        if mode == "vector":
            if "velocity_magnitude" in b:
                st["velocity_magnitude"] = b.pop("velocity_magnitude")
            if b.get("velocity") is None:
                b["velocity"] = st.pop("velocity", None)
                if b["velocity"] is None:
                    b.pop("velocity")
        else:
            if "velocity" in b:
                st["velocity"] = b.pop("velocity")
            if "velocity_magnitude" not in b and st.get("velocity_magnitude") is not None:
                b["velocity_magnitude"] = st.pop("velocity_magnitude")

    def summary(self, name: str) -> str:
        """Tablo özeti (Türkçe)."""
        t = self.bc_type(name)
        if t is None:
            return "— tanımsız —"
        b = self.bc(name)
        if t == "velocity-inlet":
            if self.vel_mode(name) == "vector":
                return "V = " + (format_value(b.get("velocity")) or "?") + " m/s"
            v = b.get("velocity_magnitude")
            return "V = " + (format_value(v) if v is not None else "?") + " m/s"
        if t == "mass-flow-inlet":
            v = b.get("mass_flow")
            return "ṁ = " + (format_value(v) if v is not None else "?") + " kg/s"
        if t == "pressure-outlet":
            return "p = " + format_value(self.bc_value(name, "pressure")) + " Pa"
        if t == "wall":
            th = str(b.get("thermal") or "adiabatic")
            if self.get("physics.energy") and th != "adiabatic":
                return "Duvar, " + dict(THERMAL_CHOICES).get(th, th)
            return "Duvar"
        return PATCH_TYPE_LABEL.get(t, str(t))

    # ------------------------------------------------------------------ çıktı
    def to_case(self) -> dict:
        case: dict = {}
        for k in ("physics", "fluid", "turbulence", "initial", "numerics", "control"):
            if k in self.g:
                case[k] = copy.deepcopy(self.g[k])
        case["mesh"] = {"scale": copy.deepcopy(self.get("mesh.scale"))}
        case["output"] = {"vtu": copy.deepcopy(self.get("output.vtu"))}
        bcs = {}
        for p in self.patches:
            b = self.bcs.get(p.name)
            if b and b.get("type") is not None:
                bcs[p.name] = copy.deepcopy(b)
        for n, b in self.orphans.items():
            bcs[n] = copy.deepcopy(b)
        case["boundaries"] = bcs
        for k, v in self._extra_top.items():
            case[k] = copy.deepcopy(v)
        return case

    @property
    def dirty(self) -> bool:
        return self.to_case() != self._initial_snapshot

    def mark_saved(self) -> None:
        self._initial_snapshot = self.to_case()

    # ------------------------------------------------------------------ doğrulama
    def validate(self) -> list[Issue]:
        out: list[Issue] = []

        def add(level, scope, key, msg):
            out.append(Issue(level, scope, key, msg))

        def num(scope, key, label, v=None, *, pos=False, nonneg=False, lo=None, hi=None, unit=""):
            """Sayı denetimi; geçerliyse float döner."""
            v = self.get(key) if v is None and scope == "global" else v
            if v is None:
                return None
            x = _f(v)
            if x is None:
                add("error", scope, key, f"{label}: sayı değil ({v!r})")
                return None
            if math.isnan(x) or math.isinf(x):
                add("error", scope, key, f"{label}: geçersiz (NaN/sonsuz)")
                return None
            if pos and x <= 0:
                add("error", scope, key, f"{label}: sıfırdan büyük olmalı ({x:g}{(' ' + unit) if unit else ''})")
            elif nonneg and x < 0:
                add("error", scope, key, f"{label}: negatif olamaz ({x:g})")
            elif (lo is not None and x < lo) or (hi is not None and x > hi):
                add("error", scope, key, f"{label}: {lo if lo is not None else '-∞'} ile {hi if hi is not None else '∞'} arasında olmalı ({x:g})")
            return x

        flow = bool(self.get("physics.flow"))
        energy = bool(self.get("physics.energy"))
        turb = str(self.get("physics.turbulence") or "laminar")
        if turb in ("kOmegaSST", "sst", "k-omega"):
            turb = "k-omega-sst"
        if not flow and not energy:
            add("error", "global", "physics.flow", "Akış ve enerji birlikte kapalı: en az biri açık olmalı")
        if turb not in TURBULENCE_MODELS:
            add("error", "global", "physics.turbulence", f"Türbülans modeli tanınmadı: {turb!r}")
        if turb != "laminar" and not flow:
            add("warning", "global", "physics.turbulence", "Akış kapalıyken türbülans modeli etkisizdir")
        hs = num("global", "physics.heat_source", "Isı kaynağı")
        if hs not in (None, 0.0) and not energy:
            add("warning", "global", "physics.heat_source", "Hacimsel ısı kaynağı verilmiş ama enerji denklemi kapalı: kaynak yok sayılır")
        for k in ("rho", "mu", "cp", "k"):
            num("global", "fluid." + k, GLOBAL_FIELDS["fluid." + k].label, pos=True)
        if turb != "laminar":
            ti = num("global", "turbulence.intensity", "Türbülans şiddeti", pos=True, hi=1.0)
            if ti is not None and 0.3 < ti <= 1.0:
                add("warning", "global", "turbulence.intensity", f"Türbülans şiddeti {ti:g} çok yüksek (oran girilir: %5 = 0.05)")
            num("global", "turbulence.length_scale", "Türbülans uzunluk ölçeği", pos=True)
            num("global", "turbulence.prt", "Prt", pos=True)
        for k in ("initial.pressure", "initial.k", "initial.omega"):
            num("global", k, GLOBAL_FIELDS[k].label)
        num("global", "initial.temperature", "Başlangıç sıcaklığı", pos=True)
        for k in ("initial.velocity",):
            v = self.get(k)
            if not (isinstance(v, (list, tuple)) and len(v) == 3 and all(_f(x) is not None and math.isfinite(_f(x)) for x in v)):
                add("error", "global", k, "Başlangıç hızı 3 sayı olmalı: [x y z]")
        if self.get("numerics.convection") not in ("upwind", "linearUpwind"):
            add("error", "global", "numerics.convection", "Konveksiyon şeması upwind | linearUpwind olmalı")
        for k in ("U", "p", "T", "turbulence"):
            num("global", "numerics.relax." + k, GLOBAL_FIELDS["numerics.relax." + k].label, pos=True, hi=1.0)
        x = num("global", "numerics.non_orth_correctors", "Non-ortogonal düzeltici sayısı", nonneg=True)
        if x is not None and x != int(x):
            add("error", "global", "numerics.non_orth_correctors", "Non-ortogonal düzeltici sayısı tamsayı olmalı")
        num("global", "numerics.p_rel_tol", "Basınç bağıl toleransı", pos=True, hi=1.0)
        if not str(self.get("numerics.pressure_solver") or "").strip():
            add("error", "global", "numerics.pressure_solver", "Basınç çözücüsü seçilmeli")
        it = num("global", "control.iterations", "Azami iterasyon", lo=1)
        if it is not None and it != int(it):
            add("error", "global", "control.iterations", "Azami iterasyon tamsayı olmalı")
        for k in ("U", "p", "T", "continuity", "turbulence"):
            num("global", "control.tolerance." + k, GLOBAL_FIELDS["control.tolerance." + k].label, pos=True)
        li = num("global", "control.log_interval", "Günlük aralığı", lo=1)
        if li is not None and li != int(li):
            add("error", "global", "control.log_interval", "Günlük aralığı tamsayı olmalı")
        num("global", "mesh.scale", "Ağ ölçek çarpanı", pos=True)

        # --- sınırlar
        names = [p.name for p in self.patches]
        types: dict[str, str | None] = {n: self.bc_type(n) for n in names}
        for p in self.patches:
            n, t, b = p.name, types[p.name], self.bc(p.name)
            if p.unsupported:
                add("error", n, "type", f"{p.foam_type} yama tipi OSCAR Private'ta desteklenmiyor")
                continue
            if t is None:
                add("error", n, "type", "sınır tipi belirlenemedi: giriş/çıkış/duvar/simetri olarak tanımlayın")
                continue
            if t not in PATCH_TYPE_LABEL:
                add("error", n, "type", f"bilinmeyen sınır tipi {t!r}")
                continue
            if p.foam_type == "empty" and t != "empty":
                add("warning", n, "type", "ağda 'empty' yama: sınır tipi 'empty' olarak alınır")
            if p.foam_type in ("symmetry", "symmetryPlane") and t != "symmetry":
                add("warning", n, "type", "ağda simetri yaması: koşul simetri ile çelişiyor")
            if t == "velocity-inlet" and flow:
                has_vec = b.get("velocity") is not None
                if self.vel_mode(n) == "vector" or (has_vec and b.get("velocity_magnitude") is None):
                    v = b.get("velocity")
                    if not (isinstance(v, (list, tuple)) and len(v) == 3 and all(_f(x) is not None and math.isfinite(_f(x)) for x in v)):
                        add("error", n, "velocity", "giriş hız vektörü 3 sayı olmalı: [x y z]" if v is not None
                            else "giriş hız vektörü tanımlı değil")
                else:
                    m = _inlet_value_problem(n, "hız", b.get("velocity_magnitude"), "velocity_magnitude", has_alt=has_vec)
                    if m:
                        add("error", n, "velocity_magnitude", _strip(m))
                if has_vec and b.get("velocity_magnitude") is not None:
                    add("info", n, "velocity", "hız büyüklüğü ve vektör birlikte verilmiş: büyüklük kullanılır, vektör yok sayılır")
            if t == "mass-flow-inlet" and flow:
                m = _inlet_value_problem(n, "kütle debisi", b.get("mass_flow"), "mass_flow")
                if m:
                    add("error", n, "mass_flow", _strip(m))
            if t in ("velocity-inlet", "mass-flow-inlet", "pressure-outlet"):
                num(n, "temperature", "sıcaklık", b.get("temperature"), pos=True)
                ti = num(n, "turbulent_intensity", "türbülans şiddeti", b.get("turbulent_intensity"), hi=1.0)
                if ti is not None and 0.3 < ti <= 1.0:
                    add("warning", n, "turbulent_intensity", f"türbülans şiddeti {ti:g} çok yüksek (oran girilir)")
                num(n, "length_scale", "türbülans uzunluk ölçeği", b.get("length_scale"), pos=True)
                num(n, "hydraulic_diameter", "hidrolik çap", b.get("hydraulic_diameter"), pos=True)
            if t == "pressure-outlet":
                num(n, "pressure", "basınç", b.get("pressure"))
            if t == "wall":
                th = str(b.get("thermal") or "adiabatic").lower()
                th = {"fixed-temperature": "temperature"}.get(th, th)
                if th not in dict(THERMAL_CHOICES):
                    add("error", n, "thermal", f"bilinmeyen ısıl koşul {th!r}")
                elif th != "adiabatic" and not energy:
                    add("warning", n, "thermal", "ısıl koşul verilmiş ama enerji denklemi kapalı: yok sayılır")
                if th == "temperature":
                    if b.get("wall_temperature") is None:
                        add("error", n, "wall_temperature", "duvar sıcaklığı tanımlı değil")
                    else:
                        num(n, "wall_temperature", "duvar sıcaklığı", b.get("wall_temperature"), pos=True)
                elif th == "heat-flux":
                    if b.get("heat_flux") is None:
                        add("error", n, "heat_flux", "ısı akısı tanımlı değil")
                    else:
                        num(n, "heat_flux", "ısı akısı", b.get("heat_flux"))
                elif th == "convection":
                    num(n, "htc", "taşınım katsayısı", b.get("htc"), pos=True)
                    num(n, "free_stream_temperature", "dış sıcaklık", b.get("free_stream_temperature"), pos=True)
                wv = b.get("wall_velocity")
                if wv is not None and not (isinstance(wv, (list, tuple)) and len(wv) == 3
                                           and all(_f(x) is not None and math.isfinite(_f(x)) for x in wv)):
                    add("error", n, "wall_velocity", "duvar hızı 3 sayı olmalı: [x y z]")
        for n in self.orphans:
            if n != "default":
                add("info", "global", "boundaries", f"ayardaki sınır '{n}' ağda yok: çözücüde yok sayılır")

        ok = [n for n in names if types[n] in PATCH_TYPE_LABEL]
        inlets = [n for n in ok if is_inlet_type(types[n])]
        outlets = [n for n in ok if types[n] == "pressure-outlet"]
        if flow and self.patches:
            if inlets and not outlets:
                add("error", "global", "boundaries", "Giriş var ama hiç çıkış/basınç sınırı yok: akış çıkamaz, basınç referansı tanımsız")
            elif not inlets and not outlets:
                add("warning", "global", "boundaries", "Hiç giriş ve hiç basınç sınırı yok: kapalı hacim; basınç seviyesi referanssız kalır")
            elif outlets and not inlets:
                add("warning", "global", "boundaries", "Çıkış var ama hiç giriş yok: akış yalnız hareketli duvar/başlangıç değerleriyle sürülür")
            if inlets and all(_f(self.bc(n).get("velocity_magnitude")) == 0.0 for n in inlets if types[n] == "velocity-inlet") \
                    and all(types[n] == "velocity-inlet" for n in inlets) \
                    and not any(any(_f(c) for c in (self.bc(n).get("wall_velocity") or [])) for n in ok if types[n] == "wall"):
                add("info", "global", "boundaries", "Tüm girişlerde hız sıfır (geçerli): akış oluşmaz, yalnız hidrostatik/ısıl çözüm")
        if energy and self.patches:
            anchors = [n for n in ok if is_inlet_type(types[n])] or \
                [n for n in ok if types[n] == "wall" and str(self.bc(n).get("thermal") or "adiabatic") in ("temperature", "fixed-temperature", "convection")]
            if not anchors:
                add("warning", "global", "physics.energy", "Enerji açık ama sıcaklığı sabitleyen sınır yok (giriş, sabit sıcaklıklı ya da taşınımlı duvar)")
        if not self.patches:
            add("warning", "global", "boundaries", "Ağda yama bulunamadı")
        return out

    def errors(self) -> list[Issue]:
        return [i for i in self.validate() if i.level == "error"]

    def issues_by_patch(self) -> dict[str, str]:
        """{yama: en ağır düzey} (tablo renklendirmesi için)."""
        rank = {"error": 3, "warning": 2, "info": 1}
        res: dict[str, str] = {}
        for i in self.validate():
            if i.scope != "global" and rank[i.level] > rank.get(res.get(i.scope, ""), 0):
                res[i.scope] = i.level
        return res


# --------------------------------------------------------------------------------------------- dosya G/Ç (edit/collect_edit sözleşmesi)
def read_json_file(path):
    """JSON (BOM'lu olabilir) oku; yok/bozuksa None."""
    import json
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def case_from_file(path) -> dict:
    """--case dosyası: düz vaka sözlüğü ya da kayıt sarmalı {"format":..,"case":{..}}; yoksa {}."""
    d = read_json_file(path) if path else None
    if isinstance(d, dict) and isinstance(d.get("case"), dict) and "physics" not in d:
        d = d["case"]
    return d if isinstance(d, dict) else {}


def save_payload(case: dict) -> dict:
    import datetime
    return {"format": SAVE_FORMAT, "case": case, "saved": datetime.datetime.now().isoformat(timespec="seconds")}


def write_save_file(path, case: dict) -> None:
    """Kayıt dosyasını atomik yazar (collect_edit okuyana kısmi içerik görünmesin)."""
    import json
    import os
    from pathlib import Path
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(save_payload(case), indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)
