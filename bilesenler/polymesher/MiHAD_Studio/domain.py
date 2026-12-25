"""Studio API. Values in the case are SI. No solver execution here."""
import ast
import json
import math
import operator
import os
import re
import tempfile
from pathlib import Path
from datetime import datetime, timezone
from dataclasses import asdict, dataclass

UNITS = {"Pa": {"Pa":1, "kPa":1e3, "MPa":1e6, "bar":1e5, "mbar":100},
         "K": {"K":1, "°C":1, "C":1}, "m/s":{"m/s":1, "km/h":1/3.6},
         "kg/s":{"kg/s":1, "g/s":1e-3, "kg/h":1/3600, "g/h":1/3600000}}
FIELDS = {"temperature": ("Akış sıcaklığı", "K"), "wall_temperature": ("Duvar sıcaklığı", "K"),
          "vel_mag": ("Normal hız", "m/s"), "mass_flow": ("Kütlesel debi", "kg/s"),
          "gauge_pressure": ("Manometrik basınç", "Pa")}
OPS = {ast.Add:operator.add, ast.Sub:operator.sub, ast.Mult:operator.mul, ast.Div:operator.truediv}


def quantity(text, unit):
    text = text.strip().replace(",", ".")
    match = re.fullmatch(r"([0-9.+eE*/()\s-]+?)\s*([a-zA-Z°/]+)?", text)
    if not match or len(text) > 96:
        raise ValueError("Örnek girişler  2*15 g/s   ·   320 K   ·   1,5 bar")
    expr, symbol = match.groups()
    symbol = symbol or unit
    if symbol not in UNITS[unit]:
        raise ValueError("Kabul edilen birimler  " + ", ".join(UNITS[unit]))

    def calc(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return float(n.value)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            return calc(n.operand) * (-1 if isinstance(n.op, ast.USub) else 1)
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            return OPS[type(n.op)](calc(n.left), calc(n.right))
        raise ValueError("Yalnızca +, −, *, / ve parantez kullanın.")
    try:
        value = calc(ast.parse(expr.strip(), mode="eval").body) * UNITS[unit][symbol]
    except (ArithmeticError, SyntaxError) as e:
        raise ValueError("Sayısal ifadeyi kontrol edin.") from e
    if symbol in ("°C", "C"):
        value += 273.15
    if not math.isfinite(value) or (unit == "K" and value <= 0) or (unit in ("m/s","kg/s") and value < 0):
        raise ValueError("Fiziksel aralığın dışında.")
    return value


def fields_for(b):
    fields = {"mass-flow-inlet":["mass_flow","temperature"],
              "velocity-inlet":(["vel_mag"] if b.vel_spec == "magnitude-normal" else []) + ["temperature"],
              "pressure-inlet":["gauge_pressure","temperature"],
              "pressure-outlet":["gauge_pressure","temperature"],
              "wall":["wall_temperature"] if b.thermal_condition == "temperature" else []}
    return fields.get(b.zone_type, [])


class Changes:
    """Only touch selected BC attributes. Refuse to apply stale changes."""
    def __init__(self, model):
        self.model = model
        self.undo, self.redo = [], []

    def apply(self, names, key, text):
        values = [b for b in self.model.boundaries if b.name in names]
        if not names or len(values) != len(set(names)) or len({b.name for b in values}) != len(values):
            raise ValueError("Geçerli ve benzersiz sınırlar seçin.")
        if len({b.zone_type for b in values}) != 1 or any(key not in fields_for(b) for b in values):
            raise ValueError("Aynı tipte ve bu alanı kullanan sınırları seçin.")
        v = quantity(text, FIELDS[key][1])
        if key == "gauge_pressure" and self.model.general.operating_pressure + v <= 0:
            raise ValueError("Mutlak basınç pozitif olmalı.")
        delta = [(b,key,getattr(b,key),v) for b in values if getattr(b,key) != v]
        if not delta:
            return 0
        self._set(delta)
        self.undo = (self.undo + [delta])[-50:]
        self.redo.clear()
        return len(delta)

    def _set(self, delta):
        active = {id(b) for b in self.model.boundaries}
        for b,key,old,new in delta:
            if id(b) not in active or key not in fields_for(b) or getattr(b,key) != old:
                raise ValueError("Sınır değişmiş. İşlem uygulanmadı.")
        for b,key,old,new in delta:
            setattr(b,key,new)

    def step(self, forward=False):
        src,dst = (self.redo,self.undo) if forward else (self.undo,self.redo)
        if not src:
            raise ValueError("Bu yönde kayıt yok.")
        delta = src[-1]
        self._set(delta if forward else [(b,k,v,u) for b,k,u,v in delta])
        dst.append(src.pop())
        return len(delta)


@dataclass(frozen=True)
class Issue:
    level: str
    page: str
    message: str


def extra_checks(model, solver, cpu=None):
    m, g = model.models, model.general
    issues = []
    def add(page, msg, level="error"):
        issues.append(Issue(level,page,msg))
    cores = model.run.cores
    cpu = cpu or os.cpu_count() or 1
    if cores < 1:
        add("run-calculation","İşlemci sayısı en az 1 olmalı.")
    if cores > cpu:
        add("run-calculation",f"{cores} süreç istendi. Yerel makinede {cpu} mantıksal işlemci var.","warning")
    if m.fgm_on:
        if model.methods.p_v_coupling == "SIMPLEC" and g.time == "steady":
            add("methods",f"{solver} için SIMPLE seçin. SIMPLEC dosyaya SIMPLE olarak yazılıyor.")
        if m.fgm.max_cpu > cpu:
            add("models",f"Flamelet CPU sınırı ({m.fgm.max_cpu}) yerel kapasiteyi aşıyor.","warning")
        if m.fgm.max_cpu < 1:
            add("models","Flamelet CPU sayısı pozitif olmalı.")
    if m.multiphase != "off" or m.radiation != "off":
        add("models","Bu vaka yazıcısı radyasyon ve çok fazlı model seçimlerini aktarmıyor. Seçimi kapatın.")
    if m.dpm.enabled:
        for j in m.dpm.injections:
            d = j.d_mean if j.diameter_dist == "rosin-rammler" else j.diameter
            if not math.isfinite(d) or d <= 0 or not math.isfinite(j.mass_flow) or j.mass_flow < 0:
                add("models",f"{j.name} için çap veya kütlesel debi geçersiz.")
    if not math.isfinite(g.operating_pressure) or (m.fgm_on and g.operating_pressure <= 0):
        add("cellzones","İşletme basıncını kontrol edin.")
    for b in model.boundaries:
        for key in fields_for(b):
            v = getattr(b,key)
            if not math.isfinite(v) or ("temperature" in key and v <= 0):
                add("boundaries",f"{b.name} için {FIELDS[key][0]} geçersiz.")
    return issues


def diagnose(window):
    try:
        w = window.writer()
        issues = extra_checks(window.model,w.solver)
        for level, msg in w.check():
            page = next((p for token,p in [("mesh","general"),("boundary","boundaries"),
                        ("material","materials"),("initializ","initialization"),("simple","methods"),
                        ("pressure-based","general"),("time =","general")] if token in msg.lower()),"models")
            issues.append(Issue(level,page,msg))
        return issues
    except Exception as e:
        return [Issue("error","general",f"Denetim tamamlanamadı • {e}")]


def regions(case):
    if not case or not (Path(case)/"constant").is_dir():
        return []
    return sorted(p.name for p in (Path(case)/"constant").iterdir()
                  if p.is_dir() and (p/"polyMesh/boundary").is_file())


def audit_table(path, pressure, mechanism):
    from foamstudio.core.fgmtable import FGMTable, pressures_match, AXES
    import numpy as np
    t = FGMTable(path)
    for name, axis in zip(AXES,t.axes):
        if axis.ndim != 1 or not axis.size or not np.isfinite(axis).all() or (np.diff(axis)<=0).any():
            raise ValueError(f"{name} ekseni sonlu ve artan olmalı.")
    if len(t.names) != len(set(t.names)):
        raise ValueError("Aynı isimli birden fazla sütun var.")
    if any(not np.isfinite(block).all() for block in t.values):
        raise ValueError("Tabloda NaN veya sonsuz değer var.")
    s = t.summary()
    if s.t_min <= 0:
        raise ValueError("Tabloda pozitif olmayan sıcaklık var.")
    findings = []
    if not s.pressure:
        findings.append("Tablo basıncı doğrulanamadı.")
    elif not pressures_match(s.pressure, pressure):
        findings.append(f"Basınç uyuşmuyor. Vaka {pressure:g} Pa.")
    if s.mechanism == "?":
        findings.append("Mekanizma bilgisi bulunamadı.")
    elif Path(s.mechanism).name.casefold() != Path(mechanism).name.casefold():
        findings.append(f"Mekanizma adı farklı. Vaka {mechanism}.")
    return dict(path=str(path), shape=dict(zip(AXES,s.shape)), columns=s.columns,
                temperature_K=[s.t_min,s.t_max], pressure_Pa=s.pressure, mechanism=s.mechanism,
                fuel=s.fuel, progress=s.progress, warnings=findings)


def atomic_json(path, obj):
    path = Path(path)
    payload = json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf8") as f:
        tmp = Path(f.name)
        try:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        except Exception:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)


def report(window):
    issues = diagnose(window)
    return {"schema":"mihad-studio/1","utc":datetime.now(timezone.utc).isoformat(),
            "solver":window.writer().solver, "local_logical_cpu":os.cpu_count(),
            "regions":regions(window.case_dir), "issues":[asdict(i) for i in issues],
            "model":json.loads(window.model.to_json())}
