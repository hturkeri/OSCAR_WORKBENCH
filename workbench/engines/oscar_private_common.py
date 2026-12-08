"""OSCAR Private (özgün C++ çözücü) motorları için ortak yardımcılar (Qt'siz).

Dosya sözleşmesi: bilesenler/oscar_private/docs/SOZLESME.md (vaka `oscar-private-case/1`, sonuç `oscar-private-result/1`).
Hücre tipleri OpenFOAM motorlarıyla aynıdır (Kurulum/Çözüm/Sonuçlar); ayrım yalnız engine_id ile yapılır
(`oscar_private_setup|solution|results`). Karışmayı `accepts_private` / `exclude_private` engeller.
"""
from __future__ import annotations

import copy
import math
import os
import re
import shutil
import struct
from pathlib import Path

from workbench.core.registry import CellType, is_private_engine

from .base import TOOL_DEFAULTS, EngineError, exe_path, tool_setting

# WorkbenchSettings alanı oscar_private_dir için ek ad/varsayılan (base.py'ye dokunmadan kaydedilir)
TOOL_DEFAULTS.setdefault("oscar_private_dir", ((), ""))

SOLVER_NAME = "oscar_private"
CASE_SCHEMA = "oscar-private-case/1"
RESULT_SCHEMA = "oscar-private-result/1"
CASE_FILE = "case.json"
STOP_FILE = "oscar_private.stop"
RESULTS_SUBDIR = "results"
STOP_WAIT_S = 4.0     # zarif durdurma bekleme süresi; + öldürme ≈ toplam ≤ 5 s


# --------------------------------------------------------------------------------------------- çözücü ikilisi
def solver_dir(settings) -> Path:
    return Path(tool_setting(settings, "oscar_private_dir"))


def solver_exe(settings) -> str:
    """Çözücü ikilisi: settings.extra['oscar_private_exe'] > MTAGWB_OSCAR_PRIVATE_EXE > <oscar_private_dir>/bin/oscar_private(.exe)
    (Linux'ta ek olarak <dir>/oscar_private). Yoksa beklenen yol döner (validate 'bulunamadı' der)."""
    extra = getattr(settings, "extra", None)
    if extra is None and isinstance(settings, dict):
        extra = settings.get("extra")
    cand = extra.get("oscar_private_exe") if isinstance(extra, dict) else None
    cand = cand or os.environ.get("MTAGWB_OSCAR_PRIVATE_EXE")
    if cand:
        return str(cand)
    d = solver_dir(settings)
    for p in (d / "bin" / SOLVER_NAME, d / SOLVER_NAME):
        e = exe_path(p)
        if os.path.isfile(e):
            return e
    return exe_path(d / "bin" / SOLVER_NAME)


def solver_missing_message(exe: str) -> str:
    return (f"OSCAR Private çözücüsü bulunamadı: {exe} (bilesenler/oscar_private/bin; Seçenekler > OSCAR Private klasörü "
            f"ya da MTAGWB_OSCAR_PRIVATE_EXE)")


# --------------------------------------------------------------------------------------------- bağlantı kuralları
def is_private_cell(cell) -> bool:
    return is_private_engine(getattr(cell, "engine_id", ""))


def accepts_private(engine_cell_type: CellType, src) -> bool:
    """Private motorun üst hücre kuralı. Kurulum: Ağ / (foam_case'li) Dış Veri / Private Kurulum; Çözüm: Private Kurulum;
    Sonuçlar: Private Çözüm / Private Sonuçlar."""
    t = src.type
    if engine_cell_type == CellType.SETUP:
        if t == CellType.MESH:
            return True
        if t == CellType.EXTERNAL_DATA:
            o = getattr(src, "outputs", None) or {}
            return (not o) or "foam_case" in o
        return t == CellType.SETUP and is_private_cell(src)
    if engine_cell_type == CellType.SOLUTION:
        return t == CellType.SETUP and is_private_cell(src)
    if engine_cell_type == CellType.RESULTS:
        return t in (CellType.SOLUTION, CellType.RESULTS) and is_private_cell(src)
    return False


def exclude_private(engine):
    """OpenFOAM (ya da sahte OpenFOAM) motorunun accepts()'ini Private hücreleri reddedecek biçimde sarar
    (motor dosyalarına dokunmadan; örnek sınıfı alt sınıfla değiştirir)."""
    cls = type(engine)
    if getattr(cls, "_excludes_private", False):
        return engine
    base_accepts = cls.accepts

    def accepts(self, src, _b=base_accepts):
        if src.type in (CellType.SETUP, CellType.SOLUTION, CellType.RESULTS) and is_private_cell(src):
            return False
        return _b(self, src)
    engine.__class__ = type(cls.__name__, (cls,), {"accepts": accepts, "_excludes_private": True,
                                                   "__module__": cls.__module__})
    return engine


# --------------------------------------------------------------------------------------------- yama / sınır koşulu çıkarımı
_HINT_ZONE = {"inlet": "inlet", "velocity-inlet": "inlet", "mass-flow-inlet": "inlet", "outlet": "outlet",
              "pressure-outlet": "outlet", "pressure-inlet": "outlet", "wall": "wall", "symmetry": "symmetry",
              "symmetryplane": "symmetry", "empty": "empty"}
_IN_RE = re.compile(r"inlet|inflow|giris|(^|[_\-.\s])in($|[_\-.\s\d])", re.I)
_OUT_RE = re.compile(r"outlet|outflow|cikis|exit|(^|[_\-.\s])out($|[_\-.\s\d])", re.I)
_WALL_RE = re.compile(r"wall|duvar|hub|shroud|casing|liner|blade", re.I)
_SYM_RE = re.compile(r"symm|simetri|(^|[_\-.\s])sym($|[_\-.\s\d])", re.I)


def guess_zone(name: str, hint: str = "", foam_type: str = "") -> str | None:
    """Yama -> 'inlet|outlet|wall|symmetry|empty'; belirlenemezse None (kullanıcı tanımlamalı).
    Öncelik: foam yapısal tipi (empty/symmetry) > mesher anlamsal ipucu > foam wall > ad."""
    ft = (foam_type or "").strip()
    if ft == "empty":
        return "empty"
    if ft in ("symmetry", "symmetryPlane"):
        return "symmetry"
    h = _HINT_ZONE.get((hint or "").strip().lower())
    if h:
        return h
    if ft == "wall":
        return "wall"
    n = name or ""
    if _SYM_RE.search(n):
        return "symmetry"
    if _OUT_RE.search(n):
        return "outlet"
    if _IN_RE.search(n):
        return "inlet"
    if _WALL_RE.search(n):
        return "wall"
    return None


ZONE_TO_TYPE = {"inlet": "velocity-inlet", "outlet": "pressure-outlet", "wall": "wall", "symmetry": "symmetry",
                "empty": "empty"}
_TYPE_ALIAS = {"inlet": "velocity-inlet", "velocity-inlet": "velocity-inlet", "mass-flow-inlet": "mass-flow-inlet",
               "pressure-outlet": "pressure-outlet", "outlet": "pressure-outlet", "pressure-inlet": "pressure-outlet",
               "pressure": "pressure-outlet", "opening": "pressure-outlet", "wall": "wall",
               "symmetry": "symmetry", "symmetryplane": "symmetry", "empty": "empty"}


def canon_bc_type(t: str) -> str | None:
    return _TYPE_ALIAS.get(str(t or "").strip().lower())


def is_inlet_type(t: str) -> bool:
    return t in ("velocity-inlet", "mass-flow-inlet")


def default_case_sections() -> dict:
    return {"schema": CASE_SCHEMA,
            "physics": {"flow": True, "energy": False, "turbulence": "laminar"},
            "fluid": {"rho": 1.225, "mu": 1.7894e-5, "cp": 1006.43, "k": 0.0242},
            "control": {"iterations": 500}}


def _deep_merge(dst: dict, src: dict) -> dict:
    for k, v in (src or {}).items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _deep_merge(dst[k], v)
        else:
            dst[k] = copy.deepcopy(v)
    return dst


# parametre anahtarı sonekleri -> sınır nesnesi alanı
_BC_PARAM = {"velocity": "velocity_magnitude", "vel_mag": "velocity_magnitude", "speed": "velocity_magnitude",
             "velocity_magnitude": "velocity_magnitude", "mass_flow": "mass_flow", "mdot": "mass_flow",
             "temperature": "temperature", "pressure": "pressure", "gauge_pressure": "pressure",
             "wall_temperature": "wall_temperature", "heat_flux": "heat_flux", "htc": "htc",
             "t_inf": "free_stream_temperature", "turb_intensity": "turb_intensity"}
_FLUID_KEYS = ("rho", "mu", "cp", "k")


def _nz(v, default):
    """None/sayı değil -> varsayılan; 0.0 korunur."""
    f = _fnum(v)
    return default if f is None else f


def _fnum(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _inlet_value_problem(name: str, what: str, v, key: str, has_alt: bool = False) -> str | None:
    """Giriş değeri denetimi: None/eksik = tanımlı değil; 0.0 geçerli (sıfır hız/debi); sayı olmayan, NaN/sonsuz ve negatif ayrı hata."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None if has_alt else f"giriş '{name}': {what} tanımlı değil ({key})"
    f = _fnum(v)
    if f is None:
        return f"giriş '{name}': {what} sayı değil: {v!r} ({key})"
    if math.isnan(f) or math.isinf(f):
        return f"giriş '{name}': {what} geçersiz (NaN/sonsuz) ({key})"
    if f < 0:
        return f"giriş '{name}': {what} negatif olamaz: {f:g} ({key})"
    return None


def build_case(settings_case: dict | None, params: dict | None, patches: list[dict], base: dict | None = None,
               log=lambda s: None) -> tuple[dict, list[str], list[dict]]:
    """Vaka sözlüğü kurar. patches: [{name,type(ipucu),foam_type}]. Döner: (case, eksik_iletiler, sınır_özeti[{name,zone,type}]).

    Öncelik (düşükten yükseğe): çözücü varsayılanı < base (üst Kurulum) < hücre ayarı `settings['case']` < ad/tip ipucu
    (ayarda tip yoksa) < `params`."""
    case = default_case_sections()
    if base:
        _deep_merge(case, {k: v for k, v in base.items() if k not in ("schema", "mesh", "output")})
    sc = copy.deepcopy(settings_case or {})
    if "boundaries" in sc and not isinstance(sc["boundaries"], dict):
        sc.pop("boundaries")
    _deep_merge(case, {k: v for k, v in sc.items() if k not in ("schema", "mesh", "output")})
    case["schema"] = CASE_SCHEMA
    case["mesh"] = {"type": "polyMesh", "path": "constant/polyMesh",
                    "scale": float(((sc.get("mesh") or {}).get("scale")) or 1.0)}
    case["output"] = {"dir": RESULTS_SUBDIR, "vtu": bool((sc.get("output") or {}).get("vtu", True))}
    bcs = case.setdefault("boundaries", {})
    missing: list[str] = []
    summary: list[dict] = []
    names = [p["name"] for p in patches]
    for p in patches:
        n = p["name"]
        b = bcs.get(n)
        explicit = canon_bc_type(b.get("type")) if isinstance(b, dict) and b.get("type") else None
        zone = guess_zone(n, p.get("type", ""), p.get("foam_type", ""))
        if p.get("foam_type") == "empty":
            t = "empty"
        elif p.get("foam_type") in ("symmetry", "symmetryPlane") and not explicit:
            t = "symmetry"
        elif explicit:
            t = explicit
        elif zone:
            t = ZONE_TO_TYPE[zone]
        elif p.get("foam_type") in ("cyclic", "cyclicAMI", "wedge", "processor"):
            missing.append(f"yama '{n}': {p['foam_type']} tipi OSCAR Private'ta desteklenmiyor")
            continue
        else:
            missing.append(f"yama '{n}': sınır tipi belirlenemedi (giriş/çıkış/duvar/simetri olarak tanımlayın)")
            continue
        if not isinstance(b, dict):
            b = {}
        b["type"] = t
        bcs[n] = b
        summary.append({"name": n, "zone": ("inlet" if is_inlet_type(t) else "outlet" if t == "pressure-outlet" else t),
                        "type": t})
    for k in list(bcs):
        if k != "default" and k not in names:
            log(f"NOT: ayardaki sınır '{k}' ağda yok; atlandı")
            bcs.pop(k)
    # parametreler (hücre ayarının da, ipucunun da üstünde)
    for key, val in (params or {}).items():
        if key in ("iterations", "run.iterations", "control.iterations"):
            f = _fnum(val)
            if f is not None:
                case.setdefault("control", {})["iterations"] = max(1, int(round(f)))
            continue
        if key == "physics.turbulence" and isinstance(val, str):
            case.setdefault("physics", {})["turbulence"] = val
            continue
        if key in ("physics.energy", "energy"):
            case.setdefault("physics", {})["energy"] = (val.lower() in ("1", "true", "evet", "yes", "on")
                                                        if isinstance(val, str) else bool(val))
            continue
        parts = key.split(".")
        if parts[0] == "fluid" and len(parts) == 2 and parts[1] in _FLUID_KEYS:
            f = _fnum(val)
            if f is not None:
                case.setdefault("fluid", {})[parts[1]] = f
            continue
        if parts[0] in ("boundaries", "bc", "boundary") and len(parts) >= 3:
            n, fld = ".".join(parts[1:-1]), parts[-1]
            f = _fnum(val)
            b = bcs.get(n)
            if b is None or f is None:
                if b is None:
                    log(f"UYARI: parametre '{key}': sınır '{n}' yok")
                continue
            tgt = _BC_PARAM.get(fld)
            if not tgt:
                log(f"UYARI: parametre '{key}' tanınmadı")
                continue
            t = b.get("type")
            if tgt == "velocity_magnitude" and t != "velocity-inlet":
                log(f"UYARI: '{key}' yoksayıldı ('{n}' hız girişi değil)")
                continue
            if tgt == "mass_flow" and t != "mass-flow-inlet":
                log(f"UYARI: '{key}' yoksayıldı ('{n}' kütle debili giriş değil)")
                continue
            b[tgt] = f
            if tgt == "wall_temperature" and t == "wall" and b.get("thermal", "adiabatic") == "adiabatic":
                b["thermal"] = "temperature"
            if tgt == "heat_flux" and t == "wall" and b.get("thermal", "adiabatic") == "adiabatic":
                b["thermal"] = "heat-flux"
            continue
        log(f"UYARI: parametre '{key}' uygulanamadı")
    # eksik değer denetimi
    for s in summary:
        b = bcs[s["name"]]
        if s["type"] == "velocity-inlet":
            m = _inlet_value_problem(s["name"], "hız", b.get("velocity_magnitude"), f"boundaries.{s['name']}.velocity",
                                     has_alt=bool(b.get("velocity")))
            if m:
                missing.append(m)
        if s["type"] == "mass-flow-inlet":
            m = _inlet_value_problem(s["name"], "kütle debisi", b.get("mass_flow"), f"boundaries.{s['name']}.mass_flow")
            if m:
                missing.append(m)
    return case, missing, summary


def case_parameter_records(case: dict, summary: list[dict]) -> list[dict]:
    """Kurulum giriş parametreleri (Workbench kaydı)."""
    out: list[dict] = []
    bcs = case.get("boundaries") or {}
    for s in summary:
        n, t = s["name"], s["type"]
        b = bcs.get(n, {})
        pre = f"boundaries.{n}."
        if t == "velocity-inlet":
            out.append({"key": pre + "velocity", "name": f"{n}: hız", "value": _nz(b.get("velocity_magnitude"), 0.0),
                        "unit": "m/s", "direction": "input"})
        elif t == "mass-flow-inlet":
            out.append({"key": pre + "mass_flow", "name": f"{n}: kütle debisi", "value": _nz(b.get("mass_flow"), 0.0),
                        "unit": "kg/s", "direction": "input"})
        if is_inlet_type(t):
            out.append({"key": pre + "temperature", "name": f"{n}: sıcaklık", "value": _nz(b.get("temperature"), 300.0),
                        "unit": "K", "direction": "input"})
        elif t == "pressure-outlet":
            out.append({"key": pre + "pressure", "name": f"{n}: basınç (gauge)", "value": _nz(b.get("pressure"), 0.0),
                        "unit": "Pa", "direction": "input"})
        elif t == "wall" and b.get("thermal") in ("temperature", "fixed-temperature"):
            out.append({"key": pre + "wall_temperature", "name": f"{n}: duvar sıcaklığı",
                        "value": _nz(b.get("wall_temperature"), 300.0), "unit": "K", "direction": "input"})
        elif t == "wall" and b.get("thermal") == "heat-flux":
            out.append({"key": pre + "heat_flux", "name": f"{n}: ısı akısı", "value": _nz(b.get("heat_flux"), 0.0),
                        "unit": "W/m2", "direction": "input"})
    fl = case.get("fluid") or {}
    d = default_case_sections()["fluid"]
    for k, nm, u in (("rho", "Yoğunluk ρ", "kg/m3"), ("mu", "Dinamik viskozite μ", "Pa.s"),
                     ("cp", "Özgül ısı cp", "J/kg/K"), ("k", "Isıl iletkenlik k", "W/m/K")):
        out.append({"key": "fluid." + k, "name": nm, "value": _fnum(fl.get(k, d[k])), "unit": u, "direction": "input"})
    out.append({"key": "run.iterations", "name": "İterasyon sayısı",
                "value": (case.get("control") or {}).get("iterations", 500), "unit": "", "direction": "input"})
    return out


# --------------------------------------------------------------------------------------------- stdout / özet
ITER_RE = re.compile(r"^Iter\s+(\d+)\s+(.*?)\s+t\s+([\d.]+)s$")
_PAIR_RE = re.compile(r"([A-Za-z_]+)\s+([-+0-9.eE]+|nan|inf|-inf)")


def parse_iter_line(line: str):
    """'Iter N  Ux a ... t 1.2s' -> (iterasyon, {etiket: değer}, süre) ya da None."""
    m = ITER_RE.match(line.strip())
    if not m:
        return None
    vals = {}
    for k, v in _PAIR_RE.findall(m.group(2)):
        try:
            vals[k] = float(v)
        except ValueError:
            pass
    return int(m.group(1)), vals, float(m.group(3))


def last_error_line(lines: list[str]) -> str:
    for ln in reversed(lines):
        if ln.startswith("HATA:"):
            return ln[5:].strip()
    return ""


def _key(name: str) -> str:
    return name if re.fullmatch(r"[\w\-]+", name or "") else (re.sub(r"[^\w\-]+", "_", str(name)).strip("_") or "x")


def metrics_from_summary(s: dict) -> dict:
    """summary.json -> Workbench metrikleri (düz sözlük, sayısal)."""
    m: dict = {}
    m["iterations_done"] = float(s.get("iterations", 0))
    m["converged"] = 1.0 if s.get("converged") else 0.0
    if "elapsed_s" in s:
        m["elapsed_s"] = float(s["elapsed_s"])
    for k, v in (s.get("residuals") or {}).items():
        m["res_" + k] = float(v)
    g = s.get("global") or {}
    for src, dst in (("inlet_mass_flow", "inlet_mass_flow"), ("pressure_drop", "pressure_drop"),
                     ("p_inlet_avg", "p_inlet"), ("p_outlet_avg", "p_outlet"), ("mass_imbalance_rel", "mass_imbalance_rel"),
                     ("heat_imbalance", "heat_imbalance"), ("heat_source_total", "heat_source_total")):
        if src in g and isinstance(g[src], (int, float)):
            m[dst] = float(g[src])
    mesh = s.get("mesh") or {}
    if "cells" in mesh:
        m["cells"] = float(mesh["cells"])
    for p in s.get("patches") or []:
        if p.get("type") == "empty":
            continue
        n = _key(p.get("name", ""))
        for src, dst in (("mass_flow", "mass_flow"), ("p_avg", "p_avg"), ("T_avg_mass", "T_avg"), ("heat_rate", "heat_rate")):
            if src in p and isinstance(p[src], (int, float)):
                m[f"{n}.{dst}"] = float(p[src])
    return m


# --------------------------------------------------------------------------------------------- dosyalar
def stop_files(case_dir) -> list[Path]:
    c = Path(case_dir)
    return [c / STOP_FILE, c / RESULTS_SUBDIR / STOP_FILE]


def remove_stop_files(case_dir) -> None:
    for f in stop_files(case_dir):
        try:
            f.unlink()
        except OSError:
            pass


def write_stop_file(case_dir) -> None:
    try:
        Path(case_dir, STOP_FILE).write_text("stop\n", encoding="utf-8")
    except OSError:
        pass


def copy_case(src: Path, dst: Path) -> None:
    """Kurulum vaka dizinini kopyalar; sonuç dizini, durdurma dosyası ve günlükler atlanır."""
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(RESULTS_SUBDIR, STOP_FILE, "log.*", "__pycache__"))


_CELLS_RE = re.compile(r"\((\d+)\s+hücre")


def cells_from_check_output(lines) -> int | None:
    """`oscar_private --check` çıktısındaki 'KONTROL TAMAM: ... (N hücre, ...)' -> N (yoksa None)."""
    for ln in lines or []:
        if "KONTROL TAMAM" in ln:
            m = _CELLS_RE.search(ln)
            if m:
                return int(m.group(1))
    return None


def count_cells_from_mesh(case_dir) -> int | None:
    """owner/neighbour dosyalarından hücre sayısı = max(owner, neighbour) + 1 (ascii ve ikili; header `note`'a bağlı değil).
    Okunamazsa None."""
    d = Path(case_dir) / "constant" / "polyMesh"
    top = -1
    got = False
    for name in ("owner", "neighbour"):
        try:
            raw = (d / name).read_bytes()
        except OSError:
            continue
        m = re.search(rb"FoamFile\s*\{.*?\}", raw, re.S)
        hdr_end = m.end() if m else 0
        hdr = raw[:hdr_end].decode("latin-1")
        binary = re.search(r"format\s+binary", hdr) is not None
        lab = re.search(r"label=(\d+)", hdr)
        lsz = (int(lab.group(1)) // 8) if lab else 4
        mm = re.compile(rb"\n\s*(\d+)\s*\n?\s*\(").search(raw, hdr_end)
        if not mm:
            continue
        n = int(mm.group(1))
        pos = mm.end()
        try:
            if binary:
                fmt = {4: "<i", 8: "<q"}.get(lsz)
                if fmt is None or n == 0:
                    continue
                vals = struct.unpack_from(f"<{n}{fmt[1]}", raw, pos)
                mx = max(vals)
            else:
                end = raw.index(b")", pos)
                nums = raw[pos:end].split()
                if not nums:
                    continue
                mx = max(int(x) for x in nums)
        except (ValueError, struct.error, IndexError):
            continue
        top = max(top, mx)
        got = True
    return top + 1 if got and top >= 0 else None


def find_paraview(settings) -> str | None:
    p = tool_setting(settings, "paraview_exe")
    if p and os.path.isfile(p):
        return p
    w = shutil.which("paraview")
    if w:
        return w
    import glob
    hits = glob.glob(r"C:\Program Files\ParaView*\bin\paraview.exe") + glob.glob(
        r"C:\Program Files (x86)\ParaView*\bin\paraview.exe")
    return sorted(hits)[-1] if hits else None


# --------------------------------------------------------------------------------------------- FoamStudio (OSCAR Private kopyası) — İP-F4
# OSCAR Private sistemleri OSCAR'ın GUI'si FoamStudio'nun OSCAR Private'a ait kopyasını (bilesenler/oscar_private/GUI) kullanır.
# Modüller ve komut bu kopyadan yüklenir (OSCAR'ın gui_dir'i değil); Python yorumlayıcısı OSCAR'ın FoamStudio ortamıdır
# (oscar_common.foamstudio_command ile aynı öncelik; ayrı venv gerekmez). OpenFOAM kurulumu GEREKMEZ.
FOAMSTUDIO_SCRIPT = "run_foamstudio.py"


def private_gui_dir(settings) -> Path:
    """OSCAR Private FoamStudio kopyası: <oscar_private_dir>/GUI."""
    return solver_dir(settings) / "GUI"


def load_private_foamstudio(settings):
    """foamstudio.core modüllerini OSCAR Private kopyasından yükler (oscar_common.load_foamstudio, solver_dir yerine
    oscar_private_dir ile). EngineError: kopya yoksa."""
    from .oscar_common import load_foamstudio
    gui = private_gui_dir(settings)
    if not (gui / "foamstudio" / "core" / "model.py").is_file():
        raise EngineError(f"OSCAR Private MiHAD CFD kopyası bulunamadı: {gui} (Seçenekler > OSCAR Private klasörü).")
    return load_foamstudio({"solver_dir": str(solver_dir(settings))})


def private_foamstudio_command(settings, case_dir) -> list[str]:
    """OSCAR Private FoamStudio kopyasını vaka ile açan komut. Python: Çözücü Python ayarı > OSCAR (bilesenler/oscar) ortamı
    > Workbench ortamı (PySide6+vtk+pyvista) > OSCAR_v2106 / OSCAR Setup kurulumları; betik daima OSCAR Private kopyasının
    run_foamstudio.py'si. Yoksa kopyanın dondurulmuş FoamStudio.exe'si."""
    import sys
    from .base import gui_python_exe
    from . import oscar_common as oc
    gui = private_gui_dir(settings)
    script = gui / FOAMSTUDIO_SCRIPT
    tail = [str(case_dir), "--no-launcher"]
    if script.is_file():
        for c in oc._local_candidates(settings):
            if c.is_file():
                return [gui_python_exe(c), str(script), *tail]
        if oc.workbench_env_has_foamstudio():
            return [gui_python_exe(sys.executable), str(script), *tail]
        for c in oc._external_candidates():
            if c.is_file():
                return [gui_python_exe(c), str(script), *tail]
    frozen = gui / "dist" / "FoamStudio" / "FoamStudio.exe"
    if frozen.is_file():
        return [str(frozen), *tail]
    if not script.is_file():
        raise EngineError(f"OSCAR Private MiHAD CFD kopyası bulunamadı: {script} (Seçenekler > OSCAR Private klasörü).")
    raise EngineError("MiHAD CFD için Python ortamı bulunamadı. install_windows.bat'ı yeniden çalıştırıp MiHAD CFD "
                      "bağımlılıklarını kurun (E) ya da Seçenekler > Çözücü Python'a MiHAD CFD'nin python(w).exe yolunu yazın.")


def private_foamstudio_env(settings) -> dict:
    """FoamStudio kopyasının ortamı: QT_API + çözücü yolu (kopyanın private_backend'i MTAGWB_OSCAR_PRIVATE_EXE'yi okur).
    FOAMSTUDIO_FOAM_ROOT verilmez (OpenFOAM gerekmez)."""
    env = dict(os.environ)
    env.setdefault("QT_API", "pyside6")
    exe = solver_exe(settings)
    if os.path.isfile(exe):
        env["MTAGWB_OSCAR_PRIVATE_EXE"] = str(exe)
    return env


def patches_from_polymesh(case_dir) -> list[tuple[str, str]]:
    """constant/polyMesh/boundary -> [(ad, polyMesh tipi)] (translate() yama listesi; FoamStudio gerekmez)."""
    from .foamtools import read_boundary
    return [(p["name"], p.get("foam_type") or "patch") for p in read_boundary(case_dir)]


def boundary_summary(case: dict) -> list[dict]:
    """Vaka sınırları -> [{name, type (vaka tipi), zone (inlet|outlet|wall|symmetry|empty)}] (eski çıktı biçimi)."""
    out = []
    for n, b in (case.get("boundaries") or {}).items():
        t = (b or {}).get("type", "wall")
        out.append({"name": n, "type": t, "zone": "inlet" if is_inlet_type(t) else "outlet" if t == "pressure-outlet" else t})
    return out
