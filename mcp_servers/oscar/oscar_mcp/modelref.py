"""Model başvurusu ve yol tabanlı kurulum düzenleme.

Başvuru foamstudio/core/model.py dataclass'larından ÜRETİLİR (alan, tür, varsayılan); seçenekler kaynak koddaki
satır sonu yorumlarından ("# a | b | c") okunur. Böylece arayüze eklenen her yeni model/alan MCP'de kendiliğinden
görünür.

Yol sözdizimi (edit_setup):
  general.time                         models.viscous.model            models.fgm.mechanism
  boundaries[inlet].vel_mag            materials[air].density          models.dpm.injections[inj1].mass_flow
  residuals.criteria.continuity        reports[mfr].surfaces           run.debug_level
"""
from __future__ import annotations

import ast
import dataclasses
import inspect
import re
from typing import Any

SECTIONS = {
    # yol -> (sınıf adı, liste mi)
    "general": ("General", False),
    "models": ("Models", False),
    "models.viscous": ("Viscous", False),
    "models.fgm": ("FGMModel", False),
    "models.dpm": ("DPMModel", False),
    "models.dpm.injections[]": ("Injection", True),
    "models.ignition": ("IgnitionModel", False),
    "materials[]": ("Material", True),
    "cell_zones[]": ("CellZone", True),
    "boundaries[]": ("BoundaryCondition", True),
    "methods": ("Methods", False),
    "controls": ("Controls", False),
    "residuals": ("ResidualMonitor", False),
    "reports[]": ("ReportDefinition", True),
    "init": ("Initialization", False),
    "run": ("RunSettings", False),
    "surfaces[]": ("Surface", True),
}
SECTION_TR = {
    "general": "Genel (çözücü türü, kararlı/geçici, yerçekimi, çalışma basıncı, FGM çözücü seçimi)",
    "models": "Modeller (enerji, radyasyon, çok fazlı, türler=FGM)",
    "models.viscous": "Viskoz model (laminar, k-epsilon, k-omega, SA, LES, duvar yaklaşımı)",
    "models.fgm": "FGM (Cantera flamelet + PDF tablo) kimya, flamelet ve tablo ayarları",
    "models.dpm": "Ayrık faz (DPM) sprey modeli",
    "models.dpm.injections[]": "Enjeksiyonlar (koni, boyut dağılımı, debi)",
    "models.ignition": "Kıvılcım ateşleme",
    "materials[]": "Malzemeler",
    "cell_zones[]": "Hücre bölgeleri",
    "boundaries[]": "Sınır koşulları",
    "methods": "Çözüm yöntemleri (eşleme, şemalar, non-ortogonal düzeltme)",
    "controls": "Çözüm kontrolleri (gevşetme, doğrusal çözücüler)",
    "residuals": "Artık izleyicileri ve yakınsama ölçütleri",
    "reports[]": "Rapor tanımları (yüzey/hacim/kuvvet)",
    "init": "Başlatma",
    "run": "Hesaplama (iterasyon, zaman adımı, çekirdek, ayrıştırma, debug kipi)",
    "surfaces[]": "Sonuç yüzeyleri (düzlem/çizgi/nokta)",
}
_CHOICE_RE = re.compile(r"#\s*(.+)$")
_SEG_RE = re.compile(r"^([A-Za-z_]\w*)(?:\[([^\]]*)\])?$")


def _comment_choices(cls) -> dict:
    """Alan -> (seçenekler, yorum). Yorum 'a | b | c' biçimindeyse seçenek listesi çıkarılır."""
    try:
        src = inspect.getsource(cls)
    except (OSError, TypeError):
        return {}
    out = {}
    lines = src.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^\s+([a-z_]\w*)\s*:\s*[^=]+=.*?(#.*)?$", line)
        if not m:
            continue
        name, com = m.group(1), (m.group(2) or "").lstrip("#").strip()
        # yorum bir sonraki satıra taşmışsa (yalnız '# ...' satırı) ekle
        j = i + 1
        while j < len(lines) and re.match(r"^\s+#\s", lines[j]):
            nxt = lines[j].strip().lstrip("#").strip()
            com += (" | " if "|" in nxt and "|" in com else " ") + nxt
            j += 1
        choices = None
        if "|" in com:
            parts = [p.strip() for p in com.split("|")]
            toks = []
            for p in parts:
                t = re.match(r"^([A-Za-z0-9][\w.+-]*)", p)
                if t:
                    toks.append(t.group(1))
            if len(toks) >= 2:
                choices = toks
        out[name] = (choices, com)
    return out


def _type_name(f) -> str:
    t = f.type if isinstance(f.type, str) else getattr(f.type, "__name__", str(f.type))
    return str(t).replace("typing.", "")


def _default(f):
    if f.default is not dataclasses.MISSING:
        return f.default
    if f.default_factory is not dataclasses.MISSING:  # type: ignore[misc]
        v = f.default_factory()  # type: ignore[misc]
        if dataclasses.is_dataclass(v):
            return "<alt bölüm>"
        return v
    return None


# Seçenekleri yorumdan çıkarılamayan ama sabit olan alanlar
EXTRA_CHOICES = {
    ("Models", "radiation"): ["off"],
    ("Models", "multiphase"): ["off"],
    ("Models", "species"): ["off", "fgm"],
    ("General", "fgm_solver"): None,     # FGM_SOLVERS ile doldurulur
    ("Methods", "momentum"): ["first-order-upwind", "second-order-upwind", "power-law", "quick", "central"],
    ("Methods", "turbulence"): ["first-order-upwind", "second-order-upwind"],
    ("Methods", "energy"): ["first-order-upwind", "second-order-upwind"],
    ("Methods", "pressure"): ["linear"],
    ("Controls", "p_solver"): ["GAMG", "PCG"],
    ("ReportDefinition", "operation"): ["area-weighted-average", "mass-weighted-average", "mass-flow-rate",
                                        "integral", "max", "min", "volume-average", "volume-integral",
                                        "facet-average", "sum"],
}


def reference(model_mod, section: str | None = None, materials_db: dict | None = None) -> dict:
    out = {}
    for path, (cname, is_list) in SECTIONS.items():
        if section and not (path == section or path.rstrip("[]") == section.rstrip("[]")
                            or path.startswith(section.rstrip("[]") + ".")):
            continue
        cls = getattr(model_mod, cname)
        com = _comment_choices(cls)
        fields = {}
        for f in dataclasses.fields(cls):
            d = _default(f)
            if d == "<alt bölüm>":
                continue
            ch, c = com.get(f.name, (None, ""))
            if (cname, f.name) in EXTRA_CHOICES:
                ch = EXTRA_CHOICES[(cname, f.name)] or ch
            if cname == "General" and f.name == "fgm_solver":
                ch = ["auto", *model_mod.FGM_SOLVERS]
            e = {"tur": _type_name(f), "varsayilan": d}
            if ch:
                e["secenekler"] = ch
            if c:
                e["aciklama"] = c
            fields[f.name] = e
        out[path] = {"sinif": cname, "liste": is_list, "aciklama": SECTION_TR.get(path, ""), "alanlar": fields}
    res = {"bolumler": out,
           "fgm_cozuculer": {k: {"zaman": v[0], "sprey": v[1], "cht": v[2], "aciklama": v[3]}
                             for k, v in model_mod.FGM_SOLVER_INFO.items()},
           "cozucu_secimi_tr": (
               "Çözücü kurulumdan türetilir (CaseWriter.solver): species=fgm ise FGM çözücüsü (general.fgm_solver "
               "auto -> zaman/DPM/çok bölgeye göre), değilse sıkıştırılamaz kararlı simpleFoam / geçici pimpleFoam, "
               "enerji açıksa buoyant*/rho* (yoğunluk yöntemine ve yerçekimine göre), density-based ise rhoCentralFoam."),
           "yol_sozdizimi_tr": (
               "edit_setup yolları: 'general.time', 'models.viscous.model', 'boundaries[inlet].vel_mag', "
               "'models.dpm.injections[inj1].mass_flow', 'residuals.criteria.continuity'. Liste ögeleri ada göre "
               "seçilir; [0] gibi sıra numarası da olur.")}
    if materials_db is not None:
        res["malzeme_veritabani"] = sorted(materials_db)
    return res


# =============================================================================================== düzenleme
class EditError(ValueError):
    pass


def _split(path: str) -> list[tuple[str, str | None]]:
    segs = []
    for raw in path.strip().split("."):
        m = _SEG_RE.match(raw.strip())
        if not m:
            raise EditError(f"Geçersiz yol parçası: '{raw}' ({path})")
        segs.append((m.group(1), m.group(2)))
    return segs


def _pick(lst: list, key: str, path: str):
    k = key.strip().strip("'\"")
    if re.fullmatch(r"-?\d+", k):
        i = int(k)
        if -len(lst) <= i < len(lst):
            return lst[i]
        raise EditError(f"{path}: sıra {i} yok (uzunluk {len(lst)})")
    for x in lst:
        if getattr(x, "name", None) == k:
            return x
    names = [getattr(x, "name", "?") for x in lst]
    raise EditError(f"{path}: '{k}' bulunamadı. Mevcut: {names}")


def resolve(model, path: str):
    """(sahip nesne, son alan adı) döndür; ara liste/sözlük adımlarını çözer."""
    segs = _split(path)
    obj = model
    for i, (name, key) in enumerate(segs):
        last = i == len(segs) - 1
        if isinstance(obj, dict):
            if last and key is None:
                return obj, name
            if name not in obj:
                raise EditError(f"{path}: '{name}' anahtarı yok. Mevcut: {sorted(obj)}")
            obj = obj[name]
            continue
        if not hasattr(obj, name):
            opts = [f.name for f in dataclasses.fields(obj)] if dataclasses.is_dataclass(obj) else []
            raise EditError(f"{path}: '{name}' alanı yok. Geçerli alanlar: {opts}")
        if last and key is None:
            return obj, name
        val = getattr(obj, name)
        if key is not None:
            if not isinstance(val, list):
                raise EditError(f"{path}: '{name}' bir liste değil")
            val = _pick(val, key, path)
            if last:
                raise EditError(f"{path}: liste ögesinin tamamı 'set' ile değiştirilemez; alan adı verin "
                                f"(ör. {name}[{key}].alan) ya da 'add'/'remove' kullanın")
        obj = val
    raise EditError(f"Geçersiz yol: {path}")


def _coerce(cur, value, path: str):
    if isinstance(cur, bool) or (cur is None and isinstance(value, bool)):
        if isinstance(value, bool):
            return value
        s = str(value).strip().lower()
        if s in ("true", "1", "yes", "on", "evet"):
            return True
        if s in ("false", "0", "no", "off", "hayir", "hayır"):
            return False
        raise EditError(f"{path}: mantıksal değer bekleniyordu, '{value}' verildi")
    if isinstance(cur, int) and not isinstance(cur, bool):
        try:
            f = float(value)
        except (TypeError, ValueError) as exc:
            raise EditError(f"{path}: tamsayı bekleniyordu, '{value}' verildi") from exc
        if f != int(f):
            raise EditError(f"{path}: tamsayı bekleniyordu, '{value}' verildi")
        return int(f)
    if isinstance(cur, float):
        try:
            return float(value)
        except (TypeError, ValueError) as exc:
            raise EditError(f"{path}: sayı bekleniyordu, '{value}' verildi") from exc
    if isinstance(cur, list):
        if isinstance(value, str):
            try:
                value = ast.literal_eval(value)
            except (ValueError, SyntaxError):
                value = [v.strip() for v in value.split(",") if v.strip()]
        if not isinstance(value, (list, tuple)):
            raise EditError(f"{path}: liste bekleniyordu")
        value = list(value)
        if cur and all(isinstance(x, (int, float)) for x in cur):
            try:
                value = [float(x) for x in value]
            except (TypeError, ValueError) as exc:
                raise EditError(f"{path}: sayı listesi bekleniyordu") from exc
            if len(cur) == 3 and len(value) != 3:
                raise EditError(f"{path}: 3 bileşenli vektör bekleniyordu")
        return value
    if isinstance(cur, dict):
        if not isinstance(value, dict):
            raise EditError(f"{path}: sözlük bekleniyordu")
        return dict(value)
    if isinstance(cur, str):
        if not isinstance(value, (str, int, float)):
            raise EditError(f"{path}: metin bekleniyordu")
        return str(value)
    return value


def _choices_for(model_mod, owner, field: str):
    if not dataclasses.is_dataclass(owner):
        return None
    cname = type(owner).__name__
    if (cname, field) in EXTRA_CHOICES:
        return EXTRA_CHOICES[(cname, field)] or (["auto", *model_mod.FGM_SOLVERS]
                                                 if (cname, field) == ("General", "fgm_solver") else None)
    ch, _ = _comment_choices(type(owner)).get(field, (None, ""))
    return ch


def set_value(model_mod, model, path: str, value, force: bool = False) -> tuple[Any, Any]:
    owner, field = resolve(model, path)
    if isinstance(owner, dict):
        old = owner.get(field)
        owner[field] = _coerce(old, value, path) if old is not None else value
        return old, owner[field]
    old = getattr(owner, field)
    if dataclasses.is_dataclass(old):
        raise EditError(f"{path}: bu bir alt bölüm; alanlarını tek tek verin (ör. {path}.alan)")
    new = _coerce(old, value, path)
    ch = _choices_for(model_mod, owner, field)
    if ch and isinstance(new, str) and new not in ch and not force:
        raise EditError(f"{path}: '{new}' geçerli değil. Seçenekler: {ch} (bilerek başka değer için force=true)")
    if field == "name" and isinstance(owner, model_mod.BoundaryCondition):
        raise EditError(f"{path}: sınır adı ağdan gelir; değiştirilemez")
    setattr(owner, field, new)
    return old, new


def add_item(model_mod, model, path: str, value: dict):
    owner, field = resolve(model, path)
    lst = getattr(owner, field) if not isinstance(owner, dict) else owner.get(field)
    if not isinstance(lst, list):
        raise EditError(f"{path}: liste değil")
    cls_by_path = {"models.dpm.injections": "Injection", "materials": "Material", "cell_zones": "CellZone",
                   "reports": "ReportDefinition", "surfaces": "Surface", "boundaries": "BoundaryCondition"}
    cname = cls_by_path.get(path.strip())
    if cname is None:
        raise EditError(f"{path}: bu listeye öge eklenemez. Eklenebilir: {sorted(cls_by_path)}")
    if cname == "BoundaryCondition":
        raise EditError("Sınırlar ağdan gelir; yeni sınır eklenemez (ağı içe aktarın)")
    if not isinstance(value, dict) or not value.get("name"):
        raise EditError(f"{path}: 'name' içeren bir sözlük gerekli")
    if any(getattr(x, "name", None) == value["name"] for x in lst):
        raise EditError(f"{path}: '{value['name']}' zaten var")
    cls = getattr(model_mod, cname)
    if cname == "Material" and set(value) == {"name"} and value["name"] in getattr(model_mod, "FLUIDS", {}):
        item = cls.from_db(value["name"])
    else:
        item = cls(name=value["name"])
    for k, v in value.items():
        if k == "name":
            continue
        set_value(model_mod, item, k, v)
    lst.append(item)
    return dataclasses.asdict(item)


def remove_item(model, path: str, name: str):
    owner, field = resolve(model, path)
    lst = getattr(owner, field)
    if not isinstance(lst, list):
        raise EditError(f"{path}: liste değil")
    if path.strip() == "boundaries":
        raise EditError("Sınırlar ağdan gelir; silinemez")
    item = _pick(lst, name, path)
    lst.remove(item)
    return getattr(item, "name", name)


def get_section(model, section: str | None):
    import dataclasses as dc
    d = dc.asdict(model)
    if not section:
        return d
    cur: Any = model
    for name, key in _split(section):
        if isinstance(cur, dict):
            cur = cur[name]
            continue
        cur = getattr(cur, name)
        if key is not None:
            cur = _pick(cur, key, section)
    if dc.is_dataclass(cur):
        return dc.asdict(cur)
    if isinstance(cur, list):
        return [dc.asdict(x) if dc.is_dataclass(x) else x for x in cur]
    return cur
