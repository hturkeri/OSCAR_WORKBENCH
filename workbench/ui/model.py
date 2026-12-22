"""Çekirdek kayıt defteri/proje için arayüz yardımcıları (salt okunur sorgular).

Arayüzün geri kalanı şablon/hücre bilgisine yalnız buradan erişir; böylece çekirdek API'sindeki küçük
farklılıklar tek yerde emilir.
"""
from __future__ import annotations

import string
from typing import Any, Iterable

from .icons import cell_title, norm_type

DX_TEMPLATES = {"doe", "direct_opt"}
GROUP_ORDER = ["Analiz Sistemleri", "Bileşen Sistemleri", "Tasarım Araçları", "Tasarım Keşfi"]
TOOLS_GROUP = "Tasarım Araçları"


def _registry():
    from workbench.core import registry  # noqa: WPS433
    return registry


# --------------------------------------------------------------------------- şablonlar
def _tmpl_id(t) -> str:
    return getattr(t, "id", None) or getattr(t, "template_id", None) or str(t)


def all_templates() -> list:
    reg = _registry()
    for name in ("TEMPLATES", "SYSTEM_TEMPLATES", "templates"):
        obj = getattr(reg, name, None)
        if isinstance(obj, dict) and obj:
            return list(obj.values())
        if isinstance(obj, (list, tuple)) and obj:
            return list(obj)
    out = []
    for _g, items in toolbox_groups():
        out.extend(items)
    return out


def get_template(tid: str):
    reg = _registry()
    fn = getattr(reg, "get_template", None)
    if callable(fn):
        try:
            return fn(tid)
        except Exception:  # noqa: BLE001
            pass
    for t in all_templates():
        if _tmpl_id(t) == tid:
            return t
    return None


def toolbox_groups() -> list[tuple[str, list]]:
    """[(grup başlığı, [SystemTemplate...]), ...] — registry.TOOLBOX'tan."""
    reg = _registry()
    tb = getattr(reg, "TOOLBOX", None)
    groups: list[tuple[str, list]] = []

    def resolve(items: Iterable) -> list:
        res = []
        for it in items:
            if isinstance(it, str):
                t = None
                for name in ("TEMPLATES", "SYSTEM_TEMPLATES"):
                    d = getattr(reg, name, None)
                    if isinstance(d, dict) and it in d:
                        t = d[it]
                res.append(t if t is not None else it)
            else:
                res.append(it)
        return res

    if isinstance(tb, dict):
        for g, items in tb.items():
            groups.append((str(g), resolve(items)))
    elif isinstance(tb, (list, tuple)):
        if tb and all(hasattr(t, "group") for t in tb):
            seen: dict[str, list] = {}
            for t in tb:
                seen.setdefault(t.group, []).append(t)
            groups = list(seen.items())
        else:
            for entry in tb:
                if isinstance(entry, (list, tuple)) and len(entry) == 2:
                    groups.append((str(entry[0]), resolve(entry[1])))
    groups.sort(key=lambda gi: GROUP_ORDER.index(gi[0]) if gi[0] in GROUP_ORDER else 99)
    return groups


def template_title(tid: str) -> str:
    t = get_template(tid)
    return getattr(t, "title", None) or tid


def is_retired_template(tid: str) -> bool:
    """Emekli çözücü şablonu mu (MiHAD CFD / OSCAR, OSCAR Private): yalnız eski projelerde bulunur."""
    return bool(getattr(get_template(tid), "retired", False))


def system_header(tid: str) -> str:
    """Şemadaki sistem başlığı; emekli çözücü sistemlerinin önüne "Emekli" yazılır."""
    return ("Emekli · " if is_retired_template(tid) else "") + template_title(tid)


def template_group(tid: str) -> str:
    t = get_template(tid)
    return getattr(t, "group", "") or ""


def template_cells(tid: str) -> list:
    t = get_template(tid)
    return list(getattr(t, "cells", []) or [])


def is_tool_template(tid: str) -> bool:
    """Tasarım Araçları şablonu (ör. Swirler Designer): hücreye bırakılınca ona veri veren üst sistem olur."""
    return template_group(tid) == TOOLS_GROUP or bool(getattr(get_template(tid), "feeds_on_drop", False))


def is_dx_template(tid: str) -> bool:
    return tid in DX_TEMPLATES or template_group(tid) == "Tasarım Keşfi"


def rules() -> dict[str, set[str]]:
    reg = _registry()
    raw = getattr(reg, "CONNECTION_RULES", {}) or {}
    return {norm_type(k): {norm_type(v) for v in vs} for k, vs in raw.items()}


# --------------------------------------------------------------------------- proje sorguları
def cell_label(cell) -> str:
    reg = _registry()
    titles = getattr(reg, "CELL_TITLES", None)
    if isinstance(titles, dict):
        t = titles.get(cell.type) or titles.get(getattr(cell.type, "value", None))
        if t:
            return t
    return cell_title(cell.type)


def system_cells(project, system) -> list:
    return [project.cells[u] for u in system.cells if u in project.cells]


def cell_owner_system(project, uid: str):
    c = project.cells.get(uid)
    if c is None:
        return None
    return project.systems.get(c.system)


def system_has_params(project, system) -> tuple[bool, bool]:
    """(girdi var mı, çıktı var mı) — sistemin hücrelerine ait açığa çıkmış parametreler."""
    own = set(system.cells)
    has_in = has_out = False
    for p in project.parameters.values():
        if p.owner and p.owner in own:
            if p.direction == "output":
                has_out = True
            else:
                has_in = True
    return has_in, has_out


def next_letter(project) -> str:
    used = set(project.systems.keys())
    for ch in string.ascii_uppercase:
        if ch not in used:
            return ch
    for a in string.ascii_uppercase:
        for b in string.ascii_uppercase:
            if a + b not in used:
                return a + b
    return "?"


def ordered_systems(project) -> list:
    def key(s):
        sid = s.id
        return (len(sid), sid)
    return sorted(project.systems.values(), key=key)


# --------------------------------------------------------------------------- Türkçe ekler
_ACC = {"0": "ı", "1": "i", "2": "yi", "3": "ü", "4": "ü", "5": "i", "6": "yı", "7": "yi", "8": "i", "9": "u"}
_ABL = {"0": "dan", "1": "den", "2": "den", "3": "ten", "4": "ten", "5": "ten", "6": "dan", "7": "den",
        "8": "den", "9": "dan"}
_DAT = {"0": "a", "1": "e", "2": "ye", "3": "e", "4": "e", "5": "e", "6": "ya", "7": "ye", "8": "e", "9": "a"}
_TENS_ACC = {"1": "u", "2": "yi", "3": "u", "4": "ı", "5": "yi", "6": "ı", "7": "i", "8": "i", "9": "ı"}
_TENS_ABL = {"1": "dan", "2": "den", "3": "dan", "4": "tan", "5": "den", "6": "tan", "7": "den", "8": "den",
             "9": "dan"}
_TENS_DAT = {"1": "a", "2": "ye", "3": "a", "4": "a", "5": "ye", "6": "a", "7": "e", "8": "e", "9": "a"}


def tr(uid: str, case: str) -> str:
    """A2 -> A2'yi (case='acc'), A3'ten ('abl'), B3'e ('dat')."""
    digits = "".join(ch for ch in uid if ch.isdigit())
    if not digits:
        return uid
    last = digits[-1]
    if last == "0" and len(digits) >= 2:
        tens = digits[-2]
        suffix = {"acc": _TENS_ACC, "abl": _TENS_ABL, "dat": _TENS_DAT}[case].get(tens, "")
    else:
        suffix = {"acc": _ACC, "abl": _ABL, "dat": _DAT}[case][last]
    return f"{uid}'{suffix}"


def fmt_value(v: Any) -> str:
    if isinstance(v, float):
        return f"{v:.6g}"
    return "" if v is None else str(v)


def parse_value(text: str):
    t = text.strip()
    try:
        if t.lower() in ("true", "false"):
            return t.lower() == "true"
        if any(ch in t for ch in ".eE") or t.lower() in ("nan", "inf", "-inf"):
            return float(t)
        return int(t)
    except ValueError:
        try:
            return float(t.replace(",", "."))
        except ValueError:
            return t
