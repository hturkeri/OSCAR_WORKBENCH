"""Dış akış (serbest akım) desteği: hücum açısıyla döndürülen serbest akım hızı ve forceCoeffs (Cl, Cd, Cm).

Kurulum hücresi ayarları (ikisi de isteğe bağlı; yoksa davranış değişmez):

    "freestream": {"speed": 15.0, "aoa_deg": 0.0, "patches": ["inlet", "far", "outlet"],
                   "bc": "freestream"}           # "freestream" (freestreamVelocity/-Pressure) | "velocity-inlet"
    "force_coeffs": {"patches": ["walls"], "Aref": 0.2, "lRef": 0.3, "CofR": [0.6, 0, 0],
                     "pitchAxis": [0, 1, 0], "name": "forceCoeffs"}

Eksen kuralı: akış +x, açıklık y, yukarı z; hücum açısı α x–z düzleminde:
    U = U∞ (cos α, 0, sin α),  dragDir = (cos α, 0, sin α),  liftDir = (−sin α, 0, cos α).
Parametre anahtarları: ``freestream.speed`` [m/s], ``freestream.aoa_deg`` [°] (Kurulum hücresinde açığa çıkarılır).

forceCoeffs fonksiyon objesi FoamStudio modelinde karşılığı olmadığından ``system/workbenchFunctions`` dosyasına yazılır
ve ``controlDict`` içindeki ``functions`` sözlüğüne ``#include`` ile bağlanır. Çözüm hücresi controlDict'i yeniden
yazdığında bağ ``inject_functions`` ile yeniden kurulur. Sonuçlar hücresi katsayıları
``{"key": "Cl", "fo": "forceCoeffs", "file": "coefficient.dat", "name": "Cl"}`` çıkarımıyla okur.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

FUNCS_FILE = "workbenchFunctions"
PARAM_PREFIX = "freestream."
INCLUDE_LINE = f'    #include "{FUNCS_FILE}"'


def _vec(v) -> str:
    return "(" + " ".join(f"{float(x):.10g}" for x in v) + ")"


def spec_from_settings(settings: dict, params: dict | None = None) -> dict | None:
    """Ayarlardaki serbest akım tanımı + ``freestream.*`` parametreleri. Tanım yoksa None."""
    base = (settings or {}).get("freestream")
    if not base:
        return None
    spec = {"speed": 1.0, "aoa_deg": 0.0, "patches": [], "bc": "freestream", **dict(base)}
    for k, v in (params or {}).items():
        if k.startswith(PARAM_PREFIX):
            spec[k[len(PARAM_PREFIX):]] = float(v)
    return spec


def is_own_param(key: str) -> bool:
    return key.startswith(PARAM_PREFIX)


def directions(aoa_deg: float) -> dict:
    a = math.radians(float(aoa_deg))
    drag = [math.cos(a), 0.0, math.sin(a)]
    lift = [-math.sin(a), 0.0, math.cos(a)]
    return {"drag": [_clean(x) for x in drag], "lift": [_clean(x) for x in lift]}


def _clean(x: float) -> float:
    return 0.0 if abs(x) < 1e-15 else x


def velocity(spec: dict) -> list[float]:
    u = float(spec.get("speed", 1.0))
    return [_clean(u * c) for c in directions(spec.get("aoa_deg", 0.0))["drag"]]


def apply_to_model(model, spec: dict, log=lambda s: None) -> None:
    """Serbest akım yamalarını bileşenli hız girişine çevirir; başlangıç hızını serbest akım yapar."""
    U = velocity(spec)
    names = list(spec.get("patches") or [])
    for n in names:
        bc = model.boundary(n)
        if bc is None:
            log(f"UYARI: serbest akım yaması ağda yok: {n}")
            continue
        bc.zone_type = "velocity-inlet"
        bc.vel_spec = "components"
        bc.vel_vec = list(U)
        bc.vel_mag = float(spec.get("speed", 1.0))
    model.init.velocity = list(U)
    log(f"Serbest akım: U = {_vec(U)} m/s (α = {float(spec.get('aoa_deg', 0.0)):g}°), yamalar: {', '.join(names)}")


def writer_class(base_cls, spec: dict | None):
    """``bc == "freestream"`` ise serbest akım yamalarına freestreamVelocity/freestreamPressure yazan CaseWriter alt sınıfı."""
    if not spec or spec.get("bc", "freestream") != "freestream":
        return base_cls
    names = set(spec.get("patches") or [])
    U = velocity(spec)

    class FreestreamCaseWriter(base_cls):          # noqa: D401 - dinamik alt sınıf
        def patch_entry(self, f, bc, pt):
            if bc.name not in names or pt.type != "patch":
                return super().patch_entry(f, bc, pt)
            if f == "U":
                return {"type": "freestreamVelocity", "freestreamValue": f"uniform {_vec(U)}",
                        "value": f"uniform {_vec(U)}"}
            if f == "p":
                v = self.p_value(0.0)
                return {"type": "freestreamPressure", "freestreamValue": f"uniform {v:g}", "value": f"uniform {v:g}"}
            if f in ("k", "epsilon", "omega", "nuTilda"):
                tv = self.turbulence_values(bc)
                return {"type": "inletOutlet", "inletValue": f"uniform {tv[f]:.10g}", "value": f"uniform {tv[f]:.10g}"}
            return super().patch_entry(f, bc, pt)

    return FreestreamCaseWriter


def force_coeffs_entry(fc: dict, spec: dict | None, rho: float) -> str:
    """forceCoeffs fonksiyon objesi (OpenFOAM v2106) — workbenchFunctions içine girer (FoamFile başlığı yok)."""
    aoa = float((spec or {}).get("aoa_deg", fc.get("aoa_deg", 0.0)))
    d = directions(aoa)
    lift = fc.get("liftDir") or d["lift"]
    drag = fc.get("dragDir") or d["drag"]
    mag = float((spec or {}).get("speed", fc.get("magUInf", 1.0)))
    name = re.sub(r"\W", "_", str(fc.get("name", "forceCoeffs")))
    lines = [
        f"{name}",
        "{",
        "    type            forceCoeffs;",
        "    libs            (forces);",
        "    writeControl    timeStep;",
        "    writeInterval   1;",
        "    log             true;",
        f"    patches         ({' '.join(fc.get('patches') or ['walls'])});",
        "    rho             rhoInf;",
        f"    rhoInf          {float(fc.get('rhoInf', rho)):.10g};",
        f"    CofR            {_vec(fc.get('CofR') or [0, 0, 0])};",
        f"    liftDir         {_vec(lift)};",
        f"    dragDir         {_vec(drag)};",
        f"    pitchAxis       {_vec(fc.get('pitchAxis') or [0, 1, 0])};",
        f"    magUInf         {mag:.10g};",
        f"    lRef            {float(fc.get('lRef', 1.0)):.10g};",
        f"    Aref            {float(fc.get('Aref', 1.0)):.10g};",
        "}",
    ]
    return "\n".join(lines) + "\n"


def write_functions(case: Path, entries: list[str]) -> Path | None:
    """system/workbenchFunctions yazar ve controlDict'e bağlar. Girdi yoksa var olan dosyayı boşaltır."""
    p = Path(case) / "system" / FUNCS_FILE
    if not entries:
        if p.is_file():
            p.write_text("// MiHAD Workbench: ek fonksiyon objesi yok\n", encoding="utf-8", newline="\n")
        return None
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("// MiHAD Workbench tarafından yazıldı (Kurulum hücresi); elle düzenlemeyin.\n\n" + "\n".join(entries),
                 encoding="utf-8", newline="\n")
    inject_functions(case)
    return p


def inject_functions(case: Path) -> bool:
    """``system/workbenchFunctions`` varsa controlDict'in functions sözlüğüne #include ekler (yinelemez)."""
    case = Path(case)
    funcs = case / "system" / FUNCS_FILE
    cd = case / "system" / "controlDict"
    if not funcs.is_file() or not cd.is_file():
        return False
    txt = cd.read_text(encoding="utf-8", errors="replace")
    if f'#include "{FUNCS_FILE}"' in txt:
        return True
    m = re.search(r"(?m)^functions\s*\{", txt) or re.search(r"(?m)^functions\s*\n\s*\{", txt)
    if m:
        txt = txt[:m.end()] + "\n" + INCLUDE_LINE + "\n" + txt[m.end():]
    else:
        txt = txt.rstrip() + "\n\nfunctions\n{\n" + INCLUDE_LINE + "\n}\n"
    cd.write_text(txt, encoding="utf-8", newline="\n")
    return True


def coefficient_extract(name: str = "forceCoeffs") -> list[dict]:
    """Sonuçlar hücresi için forceCoeffs çıkarımları (sütunlar başlık adından bulunur)."""
    return [{"key": k, "fo": name, "file": "coefficient.dat", "name": col}
            for k, col in (("Cd", "Cd"), ("Cl", "Cl"), ("Cm", "CmPitch"), ("Cs", "Cs"))]
