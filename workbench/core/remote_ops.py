"""MCP uzaktan işlem katmanı (Qt'siz): başvuru çözümleme, betimleme, doğrulama, yerleşim, eylem yürütme.

Ayrıntılı sözleşme: ``mcp_servers/workbench/docs/MIMARI_PLAN.md`` §3. Bu modül hem dosya kipinde (MCP sunucusu,
projeyi yükleyip kaydeder) hem canlı kipte (GUI köprüsü ``workbench/ui/mcp_bridge.py``) aynı kodla kullanılır.

Kurallar
--------
* Başvurular (§3.2) çözülür ve çekirdeğe KALICI kimlikle (``sid``/``cid``) geçirilir.
* Çekirdek hataları ``RemoteOpError``'a çevrilir: ``KeyError`` → ``not_found``, ``ValueError``/``ExpressionError``
  → ``rule``, ``OSError`` → ``io_error``, diğerleri → ``internal``.
* Meşguliyet denetimi YAPILMAZ (çağıranın sorumluluğu).
"""
from __future__ import annotations

import copy
import json
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import fsutil
from .params import ExpressionError, safe_eval
from .project import PARAMS, Cell, Link, Project, System
from .registry import (CELL_INFO, CELL_TITLES, CONNECTION_RULES, LEGACY_TEMPLATES, RETIRED_SOLVER_TEMPLATES,
                       TEMPLATES, TOOLBOX, CellType, get_template)
from .states import STATE_SYMBOLS, STATE_TITLES, CellState

__all__ = [
    "API_VERSION", "ERROR_CODES", "RemoteOpError", "OpContext", "ActionSpec", "ACTIONS", "LAYOUT", "MAX_OPERATIONS",
    "action_schema", "resolve_system", "resolve_cell", "describe_project", "describe_cell", "list_templates",
    "connection_rules", "connection_options", "auto_kind_order", "validate", "system_height", "next_free_pos",
    "auto_layout", "execute", "apply_operations", "normalize_update_request", "plan_update", "run_update",
]

API_VERSION = 1
ERROR_CODES = ("invalid", "not_found", "rule", "conflict", "unsupported", "io_error", "internal")
MAX_OPERATIONS = 200

#: ui/schematic.py değerlerinin kopyası (BLOCK_W, HEADER_H, ROW_H, auto_layout aralıkları, ParamSetItem.H)
LAYOUT = {"block_w": 196.0, "header_h": 24.0, "row_h": 22.0, "col_gap": 110.0, "row_gap": 56.0,
          "x0": 40.0, "y0": 40.0, "param_bar_h": 26.0}

_SHARE_FIRST = {CellType.GEOMETRY, CellType.MESH, CellType.SETUP}
_ALIAS_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_\-]{0,63}$")


# =========================================================================== hata türü

class RemoteOpError(Exception):
    """Uzaktan işlem hatası: Türkçe ileti + kapalı kümeden kod (+ ayrıntı sözlüğü)."""

    def __init__(self, message_tr: str, code: str = "invalid", details: dict | None = None):
        super().__init__(message_tr)
        self.message_tr = str(message_tr)
        self.code = str(code)
        self.details = dict(details or {})

    def to_dict(self) -> dict:
        return {"code": self.code, "message_tr": self.message_tr, "details": _jsonable(self.details)}

    @classmethod
    def from_dict(cls, d: dict) -> "RemoteOpError":
        d = d or {}
        return cls(str(d.get("message_tr", "")), str(d.get("code", "internal")), dict(d.get("details") or {}))

    def __str__(self) -> str:
        return self.message_tr


def _translate(exc: BaseException) -> RemoteOpError:
    """Çekirdek istisnasını §3.1 koduna çevir."""
    if isinstance(exc, RemoteOpError):
        return exc
    if isinstance(exc, KeyError):
        msg = exc.args[0] if exc.args else "Bulunamadı"
        return RemoteOpError(str(msg), "not_found")
    if isinstance(exc, (ExpressionError, ValueError)):
        return RemoteOpError(str(exc), "rule")
    if isinstance(exc, (OSError, fsutil.FileLockedError)):
        return RemoteOpError(f"Dosya sistemi hatası: {exc}", "io_error")
    return RemoteOpError(f"Beklenmeyen hata: {type(exc).__name__}", "internal", {"error": str(exc)})


def _jsonable(obj: Any) -> Any:
    """JSON'a serileşebilir derin kopya (bilinmeyen türler str)."""
    return json.loads(json.dumps(obj, ensure_ascii=False, default=str))


# =========================================================================== bağlam ve eylem tanımı

@dataclass
class OpContext:
    """Yürütme bağlamı."""

    engines: Any = None            # EngineRegistry; None ise project.engines
    settings: Any = None           # WorkbenchSettings (deep doğrulama / available_parameters için)
    aliases: dict[str, str] = field(default_factory=dict)    # takma ad -> sid


@dataclass(frozen=True)
class ActionSpec:
    """Eylem tanımı (``action_schema`` ile istemcilere sunulur)."""

    name: str
    summary_tr: str
    mutating: bool                 # proje modelini değiştirir (geri al adımı gerekir)
    file_io: bool = False          # diske proje dışı yazar ya da geri alınamaz dosya etkisi var
    batchable: bool = True         # apply_operations içinde kullanılabilir
    args: dict = field(default_factory=dict)


def _p(typ: Any, desc: str, **kw: Any) -> dict:
    d = {"type": typ, "description": desc}
    d.update(kw)
    return d


_REF_SYS = "sistem başvurusu: harf ('A'), sid ya da '$takma'"
_REF_CELL = "hücre başvurusu: uid ('A2'), cid, '<sistem>:<tip>' ya da '<sistem>#<n>'"
_POS = _p("array", "konum [x, y]", items={"type": "number"})
_VALUE = _p(["number", "string"], "değer")


def _args(props: dict, required: tuple[str, ...] = ()) -> dict:
    return {"properties": props, "required": list(required)}


_UPDATE_ARGS = _args({
    "scope": _p("string", "project | system | cell | design_points", enum=["project", "system", "cell",
                                                                          "design_points"]),
    "target": _p("string", "system/cell kapsamında hedef başvurusu"),
    "design_points": _p("array", "tasarım noktası adları (boş = tümü)", items={"type": "string"}),
    "include_dx": _p("boolean", "yalnız scope=project: DX hücreleri de"),
})

_SPECS: list[ActionSpec] = [
    # ----------------------------------------------------------------- yapı
    ActionSpec("add_system", "Sistem ekle (bağımsız, paylaşımla, veri aktarımıyla ya da hücreye veri vererek)", True,
               args=_args({"template_id": _p("string", "şablon kimliği (list_templates)"),
                           "title": _p("string", "sistem başlığı"), "pos": _POS,
                           "share_from": _p("string", "paylaşılacak hücre; " + _REF_CELL),
                           "transfer_from": _p("string", "veri alınacak hücre; " + _REF_CELL),
                           "feed_to": _p("string", "yeni sistemin veri vereceği hücre; " + _REF_CELL),
                           "as": _p("string", "takma ad (sonraki işlemlerde '$ad')")}, ("template_id",))),
    ActionSpec("connect", "İki hücreyi bağla (auto: denetleyicinin tür sırası)", True,
               args=_args({"src": _p("string", "kaynak hücre ya da 'PARAMS'"),
                           "dst": _p("string", "hedef hücre"),
                           "kind": _p("string", "auto | transfer | share | dx",
                                      enum=["auto", "transfer", "share", "dx"])}, ("src", "dst"))),
    ActionSpec("disconnect", "Bağlantıyı sil (link kimliği ya da src+dst)", True,
               args=_args({"link": _p("string", "bağlantı kimliği ('L3')"),
                           "src": _p("string", "kaynak hücre ya da 'PARAMS'"),
                           "dst": _p("string", "hedef hücre, share bağında sistem, param bağında 'PARAMS'"),
                           "kind": _p("string", "transfer | share | dx | param",
                                      enum=["transfer", "share", "dx", "param"])})),
    ActionSpec("delete_system", "Sistemi sil (harfler yeniden hesaplanır)", True,
               args=_args({"system": _p("string", _REF_SYS)}, ("system",))),
    ActionSpec("duplicate_system", "Sistemi çoğalt", True,
               args=_args({"system": _p("string", _REF_SYS), "pos": _POS, "title": _p("string", "yeni başlık"),
                           "as": _p("string", "takma ad")}, ("system",))),
    ActionSpec("modify_system", "Sistem başlığını ve/veya konumunu değiştir", True,
               args=_args({"system": _p("string", _REF_SYS), "title": _p("string", "yeni başlık"), "pos": _POS},
                          ("system",))),
    ActionSpec("replace_cell_source", "Değiştir: hücrenin üst kaynağını yeni (Dış Veri) sistemiyle değiştir", True,
               args=_args({"cell": _p("string", _REF_CELL),
                           "template_id": _p("string", "kaynak şablonu (varsayılan external_data)"),
                           "settings": _p("object", "yeni sistemin besleyen hücresine ayarlar (ör. {'file': yol})"),
                           "as": _p("string", "takma ad")}, ("cell",))),
    ActionSpec("auto_layout", "Otomatik yerleşim (GUI 'Otomatik Yerleşim' ile aynı algoritma)", True,
               args=_args({"systems": _p("array", "yalnız bu sistemleri taşı", items={"type": "string"})})),
    # ----------------------------------------------------------------- hücre / parametre / DP / ister
    ActionSpec("set_cell_settings", "Hücre ayarlarını birleştir (replace=True: tamamen değiştir)", True,
               args=_args({"cell": _p("string", _REF_CELL), "settings": _p("object", "ayarlar"),
                           "replace": _p("boolean", "tamamen değiştir")}, ("cell", "settings"))),
    ActionSpec("set_local_update",
               "Yerel Güncelleme kipi: açıkken geometri değişince Ağ (polyMesher) yalnız değişen bölgeyi yeniden ağlar, "
               "Çözüm (MiHAD CFD) önceki sonuçtan başlar; kapalıyken tam ağ ve varsayılan başlangıç. cells verilmezse "
               "tüm uygun hücreler ve sonradan eklenecek sistemler", True,
               args=_args({"on": _p("boolean", "true = aç, false = kapat"),
                           "cells": _p("array", "yalnız bu hücreler (polyMesher Ağ / MiHAD CFD Çözüm); " + _REF_CELL,
                                       items={"type": "string"})}, ("on",))),
    ActionSpec("reset_cell", "Hücreyi sıfırla (ayarlar, çıktılar ve dp0 dizini silinir)", True, file_io=True,
               batchable=False, args=_args({"cell": _p("string", _REF_CELL)}, ("cell",))),
    ActionSpec("expose_parameter", "Hücre parametresini Parametre Kümesi'ne aç", True,
               args=_args({"cell": _p("string", _REF_CELL), "key": _p("string", "motor parametre anahtarı"),
                           "name": _p("string", "görünen ad (varsayılan key)"), "value": _VALUE,
                           "unit": _p("string", "birim"),
                           "direction": _p("string", "input | output", enum=["input", "output"])},
                          ("cell", "key"))),
    ActionSpec("unexpose_parameter", "Parametreyi kaldır", True,
               args=_args({"parameter": _p("string", "P-id ya da ad")}, ("parameter",))),
    ActionSpec("set_parameter", "Giriş parametresinin geçerli (DP0) değerini değiştir", True,
               args=_args({"parameter": _p("string", "P-id ya da ad"), "value": _VALUE}, ("parameter", "value"))),
    ActionSpec("add_derived_parameter", "Türetilmiş parametre ekle (ifade: P-id, sayı, math)", True,
               args=_args({"name": _p("string", "ad"), "expression": _p("string", "ifade ('P1*2')"),
                           "unit": _p("string", "birim")}, ("name", "expression"))),
    ActionSpec("set_parameter_expression", "Türetilmiş parametrenin ifadesini değiştir", True,
               args=_args({"parameter": _p("string", "P-id ya da ad"), "expression": _p("string", "ifade")},
                          ("parameter", "expression"))),
    ActionSpec("rename_parameter", "Parametreyi yeniden adlandır", True,
               args=_args({"parameter": _p("string", "P-id ya da ad"), "name": _p("string", "yeni ad")},
                          ("parameter", "name"))),
    ActionSpec("add_design_point", "Tasarım noktası ekle", True,
               args=_args({"values": _p("object", "{P-id|ad: değer}"), "name": _p("string", "ad (varsayılan DPn)"),
                           "retain": _p("boolean", "dosyaları sakla")})),
    ActionSpec("remove_design_point", "Tasarım noktasını sil", True,
               args=_args({"name": _p("string", "DP adı")}, ("name",))),
    ActionSpec("duplicate_design_point", "Tasarım noktasını çoğalt", True,
               args=_args({"name": _p("string", "DP adı")}, ("name",))),
    ActionSpec("set_design_point_value", "Tasarım noktasında giriş değeri", True,
               args=_args({"name": _p("string", "DP adı"), "parameter": _p("string", "P-id ya da ad"),
                           "value": _VALUE}, ("name", "parameter", "value"))),
    ActionSpec("set_design_point_retain", "Tasarım noktası dosyalarını sakla bayrağı", True,
               args=_args({"name": _p("string", "DP adı"), "retain": _p("boolean", "sakla")}, ("name", "retain"))),
    ActionSpec("set_current_design_point", "Tasarım noktasını geçerli yap (girişleri DP0'a kopyala)", True,
               args=_args({"name": _p("string", "DP adı")}, ("name",))),
    ActionSpec("set_requirement", "İsteri ekle/değiştir", True,
               args=_args({"cell": _p("string", "İsterler hücresi"), "id": _p("string", "ister kimliği"),
                           "fields": _p("object", "requirements.FIELDS alt kümesi")}, ("cell", "id", "fields"))),
    ActionSpec("add_requirement", "Yeni ister (kimlik verilmezse sıradaki IST-nnn)", True,
               args=_args({"cell": _p("string", "İsterler hücresi"), "fields": _p("object", "alanlar (id isteğe bağlı)")},
                          ("cell", "fields"))),
    ActionSpec("remove_requirement", "İsteri sil", True,
               args=_args({"cell": _p("string", "İsterler hücresi"), "id": _p("string", "ister kimliği")},
                          ("cell", "id"))),
    ActionSpec("set_requirements", "Tüm ister listesini değiştir", True,
               args=_args({"cell": _p("string", "İsterler hücresi"),
                           "records": _p("array", "ister kayıtları", items={"type": "object"})},
                          ("cell", "records"))),
    # ----------------------------------------------------------------- salt okunur
    ActionSpec("describe", "Proje betimlemesi", False,
               args=_args({"detail": _p("string", "brief | normal | full", enum=["brief", "normal", "full"])})),
    ActionSpec("describe_cell", "Hücre ayrıntısı", False,
               args=_args({"cell": _p("string", _REF_CELL),
                           "include": _p("array", "settings, outputs, parameters, links, upstream, "
                                                  "available_parameters, validation", items={"type": "string"})},
                          ("cell",))),
    ActionSpec("list_templates", "Şablonlar ve hücre tipleri", False, args=_args({})),
    ActionSpec("connection_options", "Bir hücre ya da şablon için olası bağlantılar", False,
               args=_args({"cell": _p("string", _REF_CELL), "template_id": _p("string", "şablon kimliği"),
                           "include_blocked": _p("boolean", "engellenen bağlantıları gerekçesiyle listele")})),
    ActionSpec("validate", "Proje doğrulama", False,
               args=_args({"deep": _p("boolean", "motor validate(ctx) de çağrılsın")})),
    ActionSpec("list_parameters", "Parametreler", False, args=_args({})),
    ActionSpec("available_parameters", "Hücre motorunun açılabilir parametreleri", False,
               args=_args({"cell": _p("string", _REF_CELL)}, ("cell",))),
    ActionSpec("list_design_points", "Tasarım noktaları (değerlerle)", False, args=_args({})),
    ActionSpec("list_requirements", "İsterler hücresinin kayıtları", False,
               args=_args({"cell": _p("string", "İsterler hücresi")}, ("cell",))),
    ActionSpec("journal", "Komut günlüğü satırları", False,
               args=_args({"tail": _p("integer", "son n satır (0 = tümü; varsayılan 50)")})),
    ActionSpec("plan_update", "Güncelleme planı (hangi hücreler koşacak)", False, args=_UPDATE_ARGS),
    # ----------------------------------------------------------------- dosya
    ActionSpec("save", "Projeyi kaydet (path: farklı kaydet)", False, file_io=True, batchable=False,
               args=_args({"path": _p("string", ".wbpj yolu")})),
    ActionSpec("archive", "Kaydet ve .wbpz arşivi oluştur", False, file_io=True, batchable=False,
               args=_args({"path": _p("string", ".wbpz yolu")}, ("path",))),
    ActionSpec("export_journal", "Günlüğü Python betiği olarak dışa aktar", False, file_io=True, batchable=False,
               args=_args({"path": _p("string", ".py yolu")}, ("path",))),
    ActionSpec("requirements_report", "İsterler uygunluk raporu (HTML + CSV)", False, file_io=True,
               batchable=False, args=_args({"cell": _p("string", "İsterler hücresi"),
                                            "out_dir": _p("string", "çıktı klasörü")}, ("cell",))),
]

ACTIONS: dict[str, ActionSpec] = {s.name: s for s in _SPECS}


def action_schema() -> dict:
    """``{"api_version":1,"actions":{ad:{"summary_tr","mutating","file_io","batchable","args"}}}``."""
    return {"api_version": API_VERSION,
            "actions": {n: {"summary_tr": s.summary_tr, "mutating": s.mutating, "file_io": s.file_io,
                            "batchable": s.batchable, "args": copy.deepcopy(s.args)} for n, s in ACTIONS.items()}}


# =========================================================================== argüman doğrulama

_PY_TYPES: dict[str, Callable[[Any], bool]] = {
    "string": lambda v: isinstance(v, str),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, (list, tuple)),
}


def _check_args(spec: ActionSpec, args: dict | None) -> dict:
    """Katı doğrulama: bilinmeyen anahtar, eksik zorunlu, yanlış tip → invalid. None değerler yok sayılır."""
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise RemoteOpError(f"{spec.name}: argümanlar sözlük olmalı", "invalid")
    props = spec.args.get("properties", {})
    out = {k: v for k, v in args.items() if v is not None}
    unknown = sorted(set(out) - set(props))
    if unknown:
        raise RemoteOpError(f"{spec.name}: bilinmeyen argüman(lar): {', '.join(unknown)} "
                            f"(geçerli: {', '.join(sorted(props)) or '-'})", "invalid", {"unknown": unknown})
    missing = [k for k in spec.args.get("required", []) if k not in out]
    if missing:
        raise RemoteOpError(f"{spec.name}: zorunlu argüman eksik: {', '.join(missing)}", "invalid",
                            {"missing": missing})
    for k, v in out.items():
        typ = props[k].get("type")
        types = typ if isinstance(typ, list) else [typ]
        if typ and not any(_PY_TYPES[t](v) for t in types):
            raise RemoteOpError(f"{spec.name}: '{k}' türü {' | '.join(types)} olmalı", "invalid",
                                {"argument": k})
        enum = props[k].get("enum")
        if enum and v not in enum:
            raise RemoteOpError(f"{spec.name}: '{k}' şunlardan biri olmalı: {', '.join(enum)}", "invalid",
                                {"argument": k})
    if "pos" in out:
        out["pos"] = _pos(out["pos"])
    return out


def _pos(v: Any) -> tuple[float, float]:
    if not isinstance(v, (list, tuple)) or len(v) != 2 or not all(_PY_TYPES["number"](x) for x in v):
        raise RemoteOpError("pos [x, y] biçiminde iki sayı olmalı", "invalid", {"argument": "pos"})
    return float(v[0]), float(v[1])


# =========================================================================== başvuru çözümleme

def _is_params(ref: Any) -> bool:
    return isinstance(ref, str) and ref.strip().upper() == PARAMS


def resolve_system(project: Project, ref: str, aliases: dict[str, str] | None = None) -> System:
    """Harf (büyük/küçük duyarsız) | sid | '$takma' → System."""
    if not isinstance(ref, str) or not ref.strip():
        raise RemoteOpError("Sistem başvurusu boş ya da metin değil", "invalid")
    r = ref.strip()
    if r.startswith("$"):
        name = r[1:]
        sid = (aliases or {}).get(name)
        if sid is None:
            raise RemoteOpError(f"Tanımsız takma ad: {r}", "not_found", {"ref": r})
        s = project._sys.get(sid)
        if s is None:
            raise RemoteOpError(f"Takma ad {r} silinmiş bir sistemi gösteriyor", "not_found", {"ref": r})
        return s
    s = project.systems.get(r.upper()) or project._sys.get(r) or project._sys.get(r.lower())
    if s is None:
        raise RemoteOpError(f"Sistem bulunamadı: {r!r}", "not_found", {"ref": r})
    return s


def resolve_cell(project: Project, ref: str, aliases: dict[str, str] | None = None) -> Cell:
    """uid | cid | '<sistem>:<tip>' | '<sistem>#<n>' → Cell (§3.2)."""
    if not isinstance(ref, str) or not ref.strip():
        raise RemoteOpError("Hücre başvurusu boş ya da metin değil", "invalid")
    r = ref.strip()
    if _is_params(r):
        raise RemoteOpError("'PARAMS' burada hücre başvurusu olarak kullanılamaz", "invalid", {"ref": r})
    c = project._cells.get(r) or project._cells.get(r.lower()) or project.cells.get(r.upper())
    if c is not None:
        return c
    if "#" in r:
        sref, _, n = r.rpartition("#")
        if not n.isdigit() or int(n) < 1:
            raise RemoteOpError(f"Geçersiz hücre sırası: {r!r} ('<sistem>#<n>', n ≥ 1)", "invalid", {"ref": r})
        s = resolve_system(project, sref, aliases)
        cells = project.system_cells(s)
        if int(n) > len(cells):
            raise RemoteOpError(f"{s.id} sisteminde {n}. hücre yok ({len(cells)} hücre)", "not_found", {"ref": r})
        return cells[int(n) - 1]
    if ":" in r:
        sref, _, typ = r.rpartition(":")
        if re.fullmatch(r"\d+(\.\d+)?", typ):
            raise RemoteOpError(f"Hücre bulunamadı: {r!r}", "not_found", {"ref": r})
        try:
            ctype = CellType(typ.strip().lower())
        except ValueError:
            raise RemoteOpError(f"Bilinmeyen hücre tipi: {typ!r} (geçerli: "
                                f"{', '.join(t.value for t in CellType)})", "invalid", {"ref": r}) from None
        s = resolve_system(project, sref, aliases)
        match = [c for c in project.system_cells(s) if c.type == ctype]
        if not match:
            raise RemoteOpError(f"{s.id} sisteminde {ctype.value} hücresi yok", "not_found", {"ref": r})
        if len(match) > 1:
            raise RemoteOpError(f"{s.id} sisteminde birden çok {ctype.value} hücresi var: "
                                f"{', '.join(c.uid for c in match)}; uid ya da '#n' kullanın", "conflict",
                                {"ref": r, "candidates": [c.uid for c in match]})
        return match[0]
    raise RemoteOpError(f"Hücre bulunamadı: {r!r}", "not_found", {"ref": r})


# =========================================================================== betimleme

def _cell_brief(project: Project, c: Cell, system: System | None = None, brief: bool = False) -> dict:
    owned = system is None or c.system_sid == system.sid
    if brief:
        return {"uid": c.uid, "cid": c.cid, "type": c.type.value, "state": c.state.value, "owned": owned}
    st = CellState(c.state)
    return {"uid": c.uid, "cid": c.cid, "type": c.type.value, "title": c.title or CELL_TITLES.get(c.type, ""),
            "engine_id": c.engine_id, "state": st.value, "state_symbol": STATE_SYMBOLS.get(st, ""),
            "state_title": STATE_TITLES.get(st, ""), "message": c.message, "owned": owned,
            "owner": project._sys[c.system_sid].id if c.system_sid in project._sys else c.system,
            "shared_by": list(c.shared_by), "inputs": [project._cells[x].uid for x in project._input_cids(c)],
            "n_params": sum(1 for p in project.parameters.values() if p.owner_cid == c.cid)}


def _system_info(project: Project, s: System, brief: bool = False) -> dict:
    return {"letter": s.id, "sid": s.sid, "template_id": s.template_id, "title": s.title,
            "group": TEMPLATES[s.template_id].group if s.template_id in TEMPLATES else "",
            "retired": s.template_id in RETIRED_SOLVER_TEMPLATES,
            "pos": [float(s.pos[0]), float(s.pos[1])],
            "cells": [_cell_brief(project, c, s, brief) for c in project.system_cells(s)]}


def _link_info(l: Link) -> dict:
    return {"id": l.id, "kind": l.kind, "src": l.src, "dst": l.dst, "src_ref": l.src_ref, "dst_ref": l.dst_ref}


def _param_info(p: Any) -> dict:
    return {"id": p.id, "name": p.name, "value": p.value, "unit": p.unit, "direction": p.direction,
            "owner": p.owner, "owner_cid": p.owner_cid, "key": p.key, "expression": p.expression, "role": p.role}


def _dp_info(dp: Any, values: bool = False) -> dict:
    d = {"name": dp.name, "state": dp.state, "retain": bool(dp.retain), "message": dp.message}
    if values:
        d["values"] = dict(dp.values)
    return d


def _state_summary(project: Project) -> dict:
    out: dict[str, int] = {}
    for c in project._cells.values():
        out[c.state.value] = out.get(c.state.value, 0) + 1
    return out


def describe_project(project: Project, detail: str = "normal") -> dict:
    """Proje betimlemesi (§3.3). detail: brief | normal | full."""
    if detail not in ("brief", "normal", "full"):
        raise RemoteOpError("detail 'brief', 'normal' ya da 'full' olmalı", "invalid")
    brief = detail == "brief"
    with project.lock:
        d: dict[str, Any] = {
            "api_version": API_VERSION, "name": project.name,
            "path": str(project.path) if project.path else None, "files_dir": str(project.dir),
            "counts": {"systems": len(project._sys), "cells": len(project._cells), "links": len(project.links),
                       "parameters": len(project.parameters), "design_points": len(project.design_points)},
            "systems": [_system_info(project, s, brief) for s in project._sys.values()],
            "links": [_link_info(l) for l in project.links.values()],
            "state_summary": _state_summary(project),
            "local_update": project.local_update_state(),
            "text": project.summary(),
        }
        if not brief:
            d["parameters"] = [_param_info(p) for p in project.parameters.values()]
            d["design_points"] = [_dp_info(dp, values=detail == "full") for dp in project.design_points]
        if detail == "full":
            d["cells_detail"] = {c.uid: {"settings": c.settings, "outputs": c.outputs,
                                         "last_out_params": c.last_out_params, "dirname": c.dirname}
                                 for c in project._cells.values()}
            d["journal_tail"] = list(project.journal.lines[-30:])
        return _jsonable(d)


def _make_updater(project: Project, engines: Any, settings: Any = None):
    from .update import Updater
    return Updater(project, engines, log=lambda lvl, text: None,
                   settings=settings if settings is not None else getattr(project, "settings", None))


def _engine_of(engines: Any, cell: Cell) -> Any:
    if engines is None:
        return None
    try:
        return engines.get(cell.engine_id)
    except Exception:  # noqa: BLE001
        return None


def _available_parameters(project: Project, cell: Cell, engines: Any, settings: Any = None) -> list[dict]:
    eng = _engine_of(engines, cell)
    fn = getattr(eng, "available_parameters", None) if eng is not None else None
    if not callable(fn):
        return []
    ctx = _make_updater(project, engines, settings).make_context(cell)
    out = []
    for e in list(fn(ctx) or []):
        if isinstance(e, dict):
            out.append({k: e.get(k) for k in ("key", "name", "value", "unit", "direction")})
    return out


def describe_cell(project: Project, ref: str, *, engines: Any = None,
                  include: tuple[str, ...] = ("settings", "outputs", "parameters", "links", "upstream"),
                  _settings: Any = None, _aliases: dict | None = None) -> dict:
    """Hücre ayrıntısı (§3.3)."""
    inc = set(include or ())
    known = {"settings", "outputs", "parameters", "links", "upstream", "available_parameters", "validation"}
    bad = inc - known
    if bad:
        raise RemoteOpError(f"Bilinmeyen include öğesi: {', '.join(sorted(bad))} (geçerli: "
                            f"{', '.join(sorted(known))})", "invalid")
    with project.lock:
        c = resolve_cell(project, ref, _aliases)
        o = project._sys[c.system_sid]
        d: dict[str, Any] = {"cell": _cell_brief(project, c, o),
                             "system": {"letter": o.id, "sid": o.sid, "title": o.title, "template_id": o.template_id},
                             "dir": str(project.dir / "dp0" / Path(*c.dirname.split("/"))) if c.dirname else ""}
        if "settings" in inc:
            d["settings"] = c.settings
        if "outputs" in inc:
            d["outputs"] = c.outputs
        if "parameters" in inc:
            d["parameters"] = [_param_info(p) for p in project.parameters.values() if p.owner_cid == c.cid]
        if "links" in inc:
            d["links"] = [_link_info(l) for l in project.links.values() if c.cid in (l.src_ref, l.dst_ref)]
        if "upstream" in inc:
            d["upstream"] = [x.uid for x in project.upstream(c)]
            d["downstream"] = [x.uid for x in project.downstream(c)]
        if c.type == CellType.REQUIREMENTS:
            try:
                d["requirements"] = project.requirements(c.cid)
            except Exception as exc:  # noqa: BLE001
                d["requirements"] = []
                d["requirements_error"] = str(exc)
        if engines is not None and "available_parameters" in inc:
            try:
                d["available_parameters"] = _available_parameters(project, c, engines, _settings)
            except Exception as exc:  # noqa: BLE001
                d["available_parameters"] = []
                d["available_parameters_error"] = f"{type(exc).__name__}: {exc}"
        if engines is not None and "validation" in inc:
            eng = _engine_of(engines, c)
            try:
                d["validation"] = [str(x) for x in (eng.validate(_make_updater(project, engines, _settings)
                                                                  .make_context(c)) or [])] if eng else []
            except Exception as exc:  # noqa: BLE001
                d["validation"] = [f"validate hatası: {exc}"]
        return _jsonable(d)


def _template_info(t: Any) -> dict:
    return {"id": t.id, "title": t.title, "group": t.group, "description": t.description,
            "cells": [c.value for c in t.cells], "engine_ids": {c.value: e for c, e in t.engine_ids.items()},
            "is_dx": t.is_dx, "feeds_on_drop": bool(getattr(t, "feeds_on_drop", False)),
            "retired": t.retired, "replaced_by": RETIRED_SOLVER_TEMPLATES.get(t.id, "")}


def _new_template(tid: str) -> str:
    """Yeni sistemde kullanılabilecek şablon kimliği; bilinmeyen ya da emekli çözücü şablonunda RemoteOpError."""
    if tid not in TEMPLATES:
        raise RemoteOpError(f"Bilinmeyen sistem şablonu: {tid!r}", "not_found")
    if tid in RETIRED_SOLVER_TEMPLATES:
        yeni = RETIRED_SOLVER_TEMPLATES[tid]
        raise RemoteOpError(f"{TEMPLATES[tid].title} emekli bir çözücüdür; yeni sistem eklenemez. Etkin CFD çözücüsü "
                            f"MiHAD Corrected: template_id={yeni!r} kullanın", "rule", {"replaced_by": yeni})
    return tid


def list_templates() -> dict:
    """Araç kutusu grupları ve hücre tipleri."""
    groups = [{"group": g, "templates": [_template_info(TEMPLATES[t]) for t in ids if t in TEMPLATES]}
              for g, ids in TOOLBOX]
    listed = {t for _, ids in TOOLBOX for t in ids}
    extra = [_template_info(t) for tid, t in TEMPLATES.items() if tid not in listed and tid not in LEGACY_TEMPLATES]
    if extra:
        groups.append({"group": "Diğer", "templates": extra})
    retired = [_template_info(TEMPLATES[t]) for t in LEGACY_TEMPLATES if t in RETIRED_SOLVER_TEMPLATES]
    if retired:     # yalnız eski projelerde görülür; add_system reddeder
        groups.append({"group": "Emekli çözücüler (yeni sistem eklenemez)", "templates": retired})
    legacy = [_template_info(TEMPLATES[t]) for t in LEGACY_TEMPLATES if t not in RETIRED_SOLVER_TEMPLATES]
    if legacy:      # araç kutusundan kaldırıldı: eski projelerde görülür, yeni sistem için önerilmez
        groups.append({"group": "Eski (araç kutusunda yok)", "templates": legacy})
    cell_types = {ct.value: {"title": CELL_TITLES.get(ct, ct.value), "multi_input": info.multi_input,
                             "root_capable": info.root_capable, "root_keys": list(info.root_keys), "dx": info.dx,
                             "self_contained": info.self_contained} for ct, info in CELL_INFO.items()}
    return {"groups": groups, "cell_types": cell_types}


def connection_rules() -> dict:
    """Bağlantı kuralları ve bağ türleri."""
    return {"rules": {s.value: sorted(d.value for d in ds) for s, ds in CONNECTION_RULES.items()},
            "multi_input": [ct.value for ct, i in CELL_INFO.items() if i.multi_input],
            "link_kinds": {"transfer": "Veri aktarımı: kaynak hücrenin çıktısı hedef hücreye girdi olur",
                           "share": "Paylaşım: aynı tipteki hücre (ve üstündekiler) iki sistemde ortak kullanılır",
                           "dx": "Parametre Kümesi → DOE/Optimizasyon hücresi",
                           "param": "Hücre → Parametre Kümesi (parametre açınca kendiliğinden oluşur)"},
            "auto_kind_tr": "Aynı tip Geometri/Ağ/Kurulum: önce paylaşım; diğerleri: önce veri aktarımı"}


def auto_kind_order(project: Project, src: str, dst: str) -> list[str]:
    """``ProjectController._kind_order``'ın çekirdek eşi."""
    if _is_params(src):
        return ["dx"]
    a = src if isinstance(src, Cell) else resolve_cell(project, src)
    b = dst if isinstance(dst, Cell) else resolve_cell(project, dst)
    if a.type == b.type:
        return ["share", "transfer"] if a.type in _SHARE_FIRST else ["transfer", "share"]
    return ["transfer"]


def _options_between(project: Project, a: Cell, b: Cell) -> tuple[list[str], str]:
    """a → b için geçerli türler (auto sırasıyla) ve ilk ret gerekçesi."""
    kinds, why = [], ""
    for k in auto_kind_order(project, a, b):
        ok, msg = project.can_connect(a.cid, b.cid, k)
        if ok:
            kinds.append(k)
        elif not why:
            why = msg
    return kinds, why


def connection_options(project: Project, cell: str | None = None, template_id: str | None = None,
                       include_blocked: bool = False, *, _aliases: dict | None = None) -> dict:
    """Hücre ve/veya şablon için olası bağlantılar (§3.3)."""
    if cell is None and template_id is None:
        raise RemoteOpError("connection_options: 'cell' ya da 'template_id' verin", "invalid")
    out: dict[str, Any] = {}
    with project.lock:
        if cell is not None:
            c = resolve_cell(project, cell, _aliases)
            as_src, as_dst, blocked = [], [], []
            for d in project.cells.values():
                if d.cid == c.cid:
                    continue
                kinds, why = _options_between(project, c, d)
                if kinds:
                    as_src.append({"cell": d.uid, "kinds": kinds, "auto": kinds[0]})
                elif include_blocked:
                    blocked.append({"other": d.uid, "direction": "to",
                                    "kind": auto_kind_order(project, c, d)[0], "reason_tr": why})
                kinds, why = _options_between(project, d, c)
                if kinds:
                    as_dst.append({"cell": d.uid, "kinds": kinds, "auto": kinds[0]})
                elif include_blocked:
                    blocked.append({"other": d.uid, "direction": "from",
                                    "kind": auto_kind_order(project, d, c)[0], "reason_tr": why})
            if CELL_INFO[c.type].dx:
                ok, why = project.can_connect(PARAMS, c.cid, "dx")
                if ok:
                    as_dst.append({"cell": PARAMS, "kinds": ["dx"], "auto": "dx"})
                elif include_blocked:
                    blocked.append({"other": PARAMS, "direction": "from", "kind": "dx", "reason_tr": why})
            out.update({"cell": _cell_brief(project, c, project._sys[c.system_sid]),
                        "as_source": as_src, "as_target": as_dst,
                        "new_downstream_templates": project.transfer_to_new_templates(c.cid),
                        "new_upstream_templates": project.transfer_from_new_templates(c.cid),
                        "existing_links": [_link_info(l) for l in project.links.values()
                                           if c.cid in (l.src_ref, l.dst_ref)]})
            if include_blocked:
                out["blocked"] = blocked
        if template_id is not None:
            t = get_template(template_id) if template_id in TEMPLATES else None
            if t is None:
                raise RemoteOpError(f"Bilinmeyen sistem şablonu: {template_id!r}", "not_found")
            dt = project.valid_drop_targets(template_id)
            out["template"] = _template_info(t)
            out["drop_targets"] = {"share": list(dt.get("share", [])), "transfer": list(dt.get("transfer", [])),
                                   "feed": list(dt.get("feed", []))}
    return _jsonable(out)


# =========================================================================== doğrulama

def validate(project: Project, *, engines: Any = None, settings: Any = None, deep: bool = False) -> dict:
    """Yapısal (ve deep=True ile motor) doğrulama (§3.3)."""
    issues: list[dict] = []

    def add(sev: str, code: str, msg: str, hint: str = "", cell: Cell | None = None, system: str | None = None):
        issues.append({"severity": sev, "code": code, "cell": cell.uid if cell else None,
                       "system": cell.system if cell else system, "message_tr": msg, "hint_tr": hint})

    with project.lock:
        if not project._sys:
            add("info", "empty_project", "Projede sistem yok",
                "list_templates ile şablonları görün, add_system ile sistem ekleyin")
        dx_targets = {l.dst_ref for l in project.links.values() if l.kind == "dx"}
        n_inputs = sum(1 for p in project.parameters.values() if p.direction == "input" and p.role != "requirement")
        for c in project.topological_cells():
            info = CELL_INFO[c.type]
            st = c.state
            if info.dx:
                if c.cid not in dx_targets:
                    add("error", "dx_unlinked", f"{c.uid}: DX hücresi Parametre Kümesi'ne bağlı değil",
                        f"connect(src='PARAMS', dst='{c.uid}', kind='dx')", c)
                elif n_inputs == 0:
                    add("warning", "dx_no_inputs", f"{c.uid}: Tasarım keşfi için giriş parametresi yok",
                        "expose_parameter ile bir hücre parametresini giriş olarak açın", c)
                continue
            if st == CellState.UNFULFILLED:
                ins = project.inputs(c)
                bad_in = [i.uid for i in ins if i.state == CellState.UNFULFILLED]
                if bad_in:
                    hint = f"Üst hücre(ler) karşılanmamış: {', '.join(bad_in)}"
                elif not ins and info.root_capable:
                    hint = (f"Kök hücre: set_cell_settings ile {', '.join(info.root_keys)} anahtarlarından birini "
                            f"verin ya da connection_options(cell='{c.uid}') ile kaynak bağlayın")
                else:
                    hint = f"connection_options(cell='{c.uid}') ile uygun bir kaynak bağlayın"
                add("error", "unfulfilled", f"{c.uid}: giriş verisi yok", hint, c)
            elif st == CellState.FAILED:
                add("error", "failed", f"{c.uid}: güncelleme başarısız: {c.message or '-'}",
                    "get_cell ile ayrıntıya ve günlüğe bakın; düzeltip yeniden güncelleyin", c)
            elif st == CellState.ATTENTION:
                add("warning", "attention", f"{c.uid}: dikkat gerekiyor: {c.message or '-'}",
                    "Hücre ayarlarını tamamlayın (set_cell_settings)", c)
            elif st == CellState.INTERRUPTED:
                add("warning", "interrupted", f"{c.uid}: güncelleme kesildi", "Yeniden güncelleyin", c)
            elif st == CellState.UPDATE_REQUIRED:
                add("info", "needs_update", f"{c.uid}: güncelleme gerekli", "update", c)
            elif st == CellState.REFRESH_REQUIRED:
                add("info", "needs_refresh", f"{c.uid}: yenileme gerekli (üst veri değişti)", "update", c)
        try:
            vals = project.dp_values("DP0")
            order_ok = True
            project.parameter_set.derived_order()
        except Exception as exc:  # noqa: BLE001
            vals, order_ok = {}, False
            add("error", "derived_error", f"Türetilmiş parametreler değerlendirilemiyor: {exc}",
                "set_parameter_expression ile ifadeleri düzeltin")
        if order_ok:
            for p in project.parameters.values():
                if p.direction != "derived":
                    continue
                try:
                    safe_eval(p.expression, vals)
                except Exception as exc:  # noqa: BLE001
                    add("error", "derived_error", f"{p.id} ({p.name}) ifadesi değerlendirilemiyor: {exc}",
                        "set_parameter_expression ile ifadeyi düzeltin")
        syss = list(project._sys.values())
        for i, a in enumerate(syss):
            for b in syss[i + 1:]:
                if abs(a.pos[0] - b.pos[0]) < 1.0 and abs(a.pos[1] - b.pos[1]) < 1.0:
                    add("info", "overlap", f"{a.id} ve {b.id} sistemleri aynı konumda", "auto_layout",
                        system=a.id)
        if project.parameters:
            for dp in project.design_points:
                if dp.state != "uptodate":
                    add("info", "dp_stale", f"{dp.name} tasarım noktası güncel değil ({dp.state})",
                        "update(scope='design_points')")
        states = {c.uid: c.state.value for c in project._cells.values()}
        if deep:
            engines = engines if engines is not None else project.engines
            if engines is not None:
                upd = _make_updater(project, engines, settings)
                for c in project.topological_cells():
                    if CELL_INFO[c.type].dx or c.state == CellState.UNFULFILLED:
                        continue
                    eng = _engine_of(engines, c)
                    if eng is None:
                        add("warning", "engine_error", f"{c.uid}: motor bulunamadı: {c.engine_id}", "", c)
                        continue
                    try:
                        probs = list(eng.validate(upd.make_context(c)) or [])
                    except Exception as exc:  # noqa: BLE001
                        add("warning", "engine_error", f"{c.uid}: motor doğrulaması çalışmadı: {exc}", "", c)
                        continue
                    for pr in probs:
                        add("warning", "engine_validate", f"{c.uid}: {pr}", "Hücre ayarlarını tamamlayın", c)
            else:
                add("info", "engine_error", "Motor kaydı yok; derin doğrulama yapılmadı")
    counts = {k: sum(1 for i in issues if i["severity"] == k) for k in ("error", "warning", "info")}
    return _jsonable({"ok": counts["error"] == 0, "counts": counts, "issues": issues, "states": states})


# =========================================================================== yerleşim

def _system_has_params(project: Project, s: System) -> bool:
    own = set(s.cells)
    return any(p.owner and p.owner in own for p in project.parameters.values())


def system_height(project: Project, system: Any) -> float:
    """Şema bloğu yüksekliği (SystemItem.block_height eşi)."""
    s = system if isinstance(system, System) else resolve_system(project, system)
    rows = len(s.cell_ids) + (1 if _system_has_params(project, s) else 0)
    return LAYOUT["header_h"] + rows * LAYOUT["row_h"]


def next_free_pos(project: Project, near: tuple[float, float] | None = None) -> tuple[float, float]:
    """Çakışmayan konum: near yoksa en sağdaki sistemin 300 px sağı, en üst y; çakışmada aşağı kaydırır."""
    syss = list(project._sys.values())
    if near is not None:
        x, y = float(near[0]), float(near[1])
    elif not syss:
        return LAYOUT["x0"], LAYOUT["y0"]
    else:
        x = max(s.pos[0] for s in syss) + 300.0
        y = min(s.pos[1] for s in syss)
    w = LAYOUT["block_w"]
    h = LAYOUT["header_h"] + 5 * LAYOUT["row_h"]
    rects = [(s.pos[0], s.pos[1], s.pos[0] + w, s.pos[1] + system_height(project, s)) for s in syss]
    for _ in range(len(rects) + 2):
        hit = [r for r in rects if x < r[2] and r[0] < x + w and y < r[3] and r[1] < y + h]
        if not hit:
            break
        y = max(r[3] for r in hit) + LAYOUT["row_gap"]
    return float(x), float(y)


def _is_dx_template(tid: str) -> bool:
    t = TEMPLATES.get(tid)
    return bool(t and (t.is_dx or t.group == "Tasarım Keşfi"))


def _layout_positions(project: Project) -> dict[str, tuple[float, float]]:
    """``SchematicScene.auto_layout`` ile aynı algoritma (sütun = bağlantı derinliği; DX alt satırda)."""
    p = project
    systems = sorted(p.systems.values(), key=lambda s: (len(s.id), s.id))
    normal = [s for s in systems if not _is_dx_template(s.template_id)]
    dx = [s for s in systems if _is_dx_template(s.template_id)]
    deps: dict[str, set[str]] = {s.id: set() for s in normal}
    for l in p.links.values():
        if l.kind not in ("share", "transfer"):
            continue
        sc = p.cells.get(l.src)
        if sc is None:
            continue
        if l.dst in p.systems:
            dsys = l.dst
        elif l.dst in p.cells:
            dsys = p.cells[l.dst].system
        else:
            continue
        if sc.system != dsys and dsys in deps and sc.system in deps:
            deps[dsys].add(sc.system)
    for s in normal:
        for uid in s.cells:
            c = p.cells.get(uid)
            if c is not None and c.system != s.id and c.system in deps:
                deps[s.id].add(c.system)
    depth: dict[str, int] = {}

    def d(sid: str, stack: tuple = ()) -> int:
        if sid in depth:
            return depth[sid]
        if sid in stack:
            return 0
        v = 0 if not deps[sid] else 1 + max(d(x, stack + (sid,)) for x in deps[sid])
        depth[sid] = v
        return v

    for s in normal:
        d(s.id)
    cols: dict[int, list] = {}
    for s in normal:
        cols.setdefault(depth[s.id], []).append(s)
    positions: dict[str, tuple[float, float]] = {}
    x0, y0 = LAYOUT["x0"], LAYOUT["y0"]
    dxs, gap = LAYOUT["block_w"] + LAYOUT["col_gap"], LAYOUT["row_gap"]
    bottom = y0
    for c in sorted(cols):
        y = y0
        for s in cols[c]:
            positions[s.id] = (x0 + c * dxs, y)
            h = LAYOUT["header_h"] + (len(s.cells) + (1 if _system_has_params(p, s) else 0)) * LAYOUT["row_h"]
            y += h + gap
            bottom = max(bottom, y)
    ydx = bottom + 40 + LAYOUT["param_bar_h"] + 30
    for i, s in enumerate(dx):
        positions[s.id] = (x0 + 30 + i * dxs, ydx)
    return positions


def auto_layout(project: Project, systems: list[str] | None = None, apply: bool = True,
                *, _aliases: dict | None = None) -> dict:
    """Otomatik yerleşim. systems verilirse yalnız onlar taşınır. ``{"positions":{harf:[x,y]},"moved":n}``."""
    with project.lock:
        pos = _layout_positions(project)
        if systems is not None:
            want = {resolve_system(project, r, _aliases).id for r in systems}
            pos = {k: v for k, v in pos.items() if k in want}
        moved = 0
        for letter, xy in pos.items():
            s = project.systems[letter]
            if abs(s.pos[0] - xy[0]) > 1e-6 or abs(s.pos[1] - xy[1]) > 1e-6:
                moved += 1
                if apply:
                    project.move_system(s.sid, xy)
        return {"positions": {k: [float(v[0]), float(v[1])] for k, v in pos.items()}, "moved": moved}


# =========================================================================== execute

class _Run:
    """Tek eylem yürütmesinin durumu (uyarılar)."""

    def __init__(self, project: Project, ctx: OpContext):
        self.project = project
        self.ctx = ctx
        self.warnings: list[str] = []

    @property
    def engines(self) -> Any:
        return self.ctx.engines if self.ctx.engines is not None else self.project.engines

    def cell(self, ref: str) -> Cell:
        return resolve_cell(self.project, ref, self.ctx.aliases)

    def system(self, ref: str) -> System:
        return resolve_system(self.project, ref, self.ctx.aliases)

    def set_alias(self, name: str | None, sid: str) -> None:
        if name is None:
            return
        if not _ALIAS_RE.match(name):
            raise RemoteOpError(f"Geçersiz takma ad: {name!r} (harf/rakam/_/-, harfle başlar)", "invalid")
        old = self.ctx.aliases.get(name)
        if old is not None and old != sid and old in self.project._sys:
            raise RemoteOpError(f"Takma ad zaten tanımlı: ${name}", "conflict")
        self.ctx.aliases[name] = sid


def _ident_maps(project: Project) -> tuple[dict[str, str], dict[str, str]]:
    return ({cid: c.uid for cid, c in project._cells.items()}, {sid: s.id for sid, s in project._sys.items()})


def _relettered(project: Project, before: tuple[dict, dict]) -> dict:
    cells0, sys0 = before
    cells1, sys1 = _ident_maps(project)
    return {"systems": {sys0[k]: v for k, v in sys1.items() if k in sys0 and sys0[k] != v},
            "cells": {cells0[k]: v for k, v in cells1.items() if k in cells0 and cells0[k] != v}}


def _compose_relettered(acc: dict, step: dict) -> dict:
    """Ardışık yeniden harfleme eşlemelerini birleştir (eski → en son)."""
    out = {}
    for part in ("systems", "cells"):
        a, m = dict(acc.get(part, {})), step.get(part, {})
        merged = {k: m.get(v, v) for k, v in a.items()}
        for k, v in m.items():
            if k not in a.values():
                merged.setdefault(k, v)
        out[part] = {k: v for k, v in merged.items() if k != v}
    return out


def _new_links(project: Project, before: set[str]) -> list[dict]:
    return [_link_info(l) for lid, l in project.links.items() if lid not in before]


# ----------------------------------------------------------------- yapı eylemleri

def _a_add_system(r: _Run, a: dict) -> dict:
    p = r.project
    tid = _new_template(a["template_id"])
    srcs = [k for k in ("share_from", "transfer_from", "feed_to") if k in a]
    if len(srcs) > 1:
        raise RemoteOpError(f"En çok biri verilebilir: {', '.join(srcs)}", "invalid")
    links0 = set(p.links)
    pos = a.get("pos")
    if "feed_to" in a:
        d = r.cell(a["feed_to"])
        if pos is None:
            o = p._sys[d.system_sid]
            pos = next_free_pos(p, (o.pos[0] - 260.0, o.pos[1]))
        s = p.transfer_from_new(d.cid, tid, pos)
        if "title" in a:
            p.rename_system(s.sid, a["title"])
    else:
        src = r.cell(a[srcs[0]]) if srcs else None
        if pos is None:
            if src is not None:
                o = p._sys[src.system_sid]
                pos = next_free_pos(p, (o.pos[0] + 260.0, o.pos[1]))
            else:
                pos = next_free_pos(p)
        kw = {}
        if src is not None:
            kw[srcs[0]] = src.cid
        s = p.add_system(tid, pos, title=a.get("title"), **kw)
    r.set_alias(a.get("as"), s.sid)
    return {"system": _system_info(p, s), "links_added": _new_links(p, links0)}


def _a_connect(r: _Run, a: dict) -> dict:
    p = r.project
    kind = a.get("kind", "auto")
    if _is_params(a["src"]):
        if kind not in ("auto", "dx"):
            raise RemoteOpError("PARAMS kaynağı yalnız 'dx' bağıyla bağlanır", "invalid")
        d = r.cell(a["dst"])
        return {"link": _link_info(p.connect(PARAMS, d.cid, "dx")), "kind": "dx"}
    s, d = r.cell(a["src"]), r.cell(a["dst"])
    kinds = auto_kind_order(p, s, d) if kind == "auto" else [kind]
    last: Exception | None = None
    for k in kinds:
        try:
            return {"link": _link_info(p.connect(s.cid, d.cid, k)), "kind": k}
        except ValueError as exc:
            last = exc
    raise RemoteOpError(f"{s.uid} → {d.uid} bağlanamadı: {last}", "rule", {"tried": kinds})


def _a_disconnect(r: _Run, a: dict) -> dict:
    p = r.project
    if "link" in a:
        if any(k in a for k in ("src", "dst", "kind")):
            raise RemoteOpError("'link' ile birlikte src/dst/kind verilmez", "invalid")
        l = p.links.get(a["link"].strip().upper())
        if l is None:
            raise RemoteOpError(f"Bağlantı bulunamadı: {a['link']!r}", "not_found")
        cands = [l]
    else:
        if "src" not in a or "dst" not in a:
            raise RemoteOpError("disconnect: 'link' ya da 'src' + 'dst' verin", "invalid")
        cands = []
        src_params, dst_params = _is_params(a["src"]), _is_params(a["dst"])
        if src_params and dst_params:
            raise RemoteOpError("src ve dst ikisi birden PARAMS olamaz", "invalid")
        if src_params:
            d = r.cell(a["dst"])
            cands = [l for l in p.links.values() if l.kind == "dx" and l.dst_ref == d.cid]
        elif dst_params:
            s = r.cell(a["src"])
            cands = [l for l in p.links.values() if l.kind == "param" and l.src_ref == s.cid]
        else:
            s = r.cell(a["src"])
            found = False
            try:
                d = r.cell(a["dst"])
                found = True
                cands += [l for l in p.links.values() if l.kind == "transfer" and l.src_ref == s.cid
                          and l.dst_ref == d.cid]
                # share: hedef hücre başka sistemin hücresiyse ve o sistem s'nin sahibini paylaşıyorsa
                for host in p.systems_showing(d):
                    cands += [l for l in p.links.values() if l.kind == "share" and l.dst_ref == "sys:" + host.sid
                              and p._cells[l.src_ref].system_sid == s.system_sid and l not in cands]
            except RemoteOpError as exc:
                if exc.code != "not_found":
                    raise
            try:
                host = r.system(a["dst"])
                found = True
                cands += [l for l in p.links.values() if l.kind == "share" and l.dst_ref == "sys:" + host.sid
                          and p._cells[l.src_ref].system_sid == s.system_sid and l not in cands]
            except RemoteOpError as exc:
                if exc.code != "not_found":
                    raise
            if not found:
                raise RemoteOpError(f"Hedef bulunamadı: {a['dst']!r}", "not_found")
        if "kind" in a:
            cands = [l for l in cands if l.kind == a["kind"]]
        if not cands:
            raise RemoteOpError(f"{a['src']} → {a['dst']} arasında bağlantı yok", "not_found")
        if len(cands) > 1:
            raise RemoteOpError("Birden çok bağlantı eşleşti: " + ", ".join(f"{l.id} ({l.kind})" for l in cands)
                                + "; 'link' ya da 'kind' verin", "conflict",
                                {"candidates": [_link_info(l) for l in cands]})
    removed = [_link_info(l) for l in cands]
    p.delete_link(cands[0].id)
    return {"removed": removed}


def _a_delete_system(r: _Run, a: dict) -> dict:
    s = r.system(a["system"])
    info = {"sid": s.sid, "letter": s.id, "title": s.title}
    r.project.delete_system(s.sid)
    return {"deleted": info}


def _a_duplicate_system(r: _Run, a: dict) -> dict:
    p = r.project
    s = r.system(a["system"])
    pos = a.get("pos") or next_free_pos(p, (s.pos[0], s.pos[1] + 220.0))
    n = p.duplicate_system(s.sid, pos)
    if "title" in a:
        p.rename_system(n.sid, a["title"])
    r.set_alias(a.get("as"), n.sid)
    return {"system": _system_info(p, n)}


def _a_modify_system(r: _Run, a: dict) -> dict:
    if "title" not in a and "pos" not in a:
        raise RemoteOpError("modify_system: 'title' ya da 'pos' verin", "invalid")
    s = r.system(a["system"])
    if "title" in a:
        r.project.rename_system(s.sid, a["title"])
    if "pos" in a:
        r.project.move_system(s.sid, a["pos"])
    return {"system": _system_info(r.project, s)}


def _a_replace_cell_source(r: _Run, a: dict) -> dict:
    p = r.project
    x = r.cell(a["cell"])
    tid = _new_template(a.get("template_id", "external_data"))
    links0 = set(p.links)
    s = p.replace_cell_source(x.cid, tid)
    if a.get("settings"):
        feeder = next((l.src_ref for l in p.links.values() if l.kind == "transfer" and l.dst_ref == x.cid
                       and l.src_ref in s.cell_ids), None)
        if feeder is None:
            raise RemoteOpError("Yeni kaynak hücresi bulunamadı", "internal")
        p.set_cell_settings(feeder, a["settings"])
    r.set_alias(a.get("as"), s.sid)
    return {"system": _system_info(p, s), "links_added": _new_links(p, links0)}


def _a_auto_layout(r: _Run, a: dict) -> dict:
    return auto_layout(r.project, a.get("systems"), True, _aliases=r.ctx.aliases)


# ----------------------------------------------------------------- hücre / parametre / DP / ister

def _a_set_cell_settings(r: _Run, a: dict) -> dict:
    c = r.cell(a["cell"])
    r.project.set_cell_settings(c.cid, a["settings"], replace=bool(a.get("replace", False)))
    return {"cell": _cell_brief(r.project, c), "settings": c.settings}


def _a_set_local_update(r: _Run, a: dict) -> dict:
    from . import yerel_guncelleme as yg
    cells = None if a.get("cells") is None else [r.cell(x).cid for x in a["cells"]]
    changed = r.project.set_local_update(bool(a["on"]), cells)
    return {"changed_cells": changed,
            **yg.describe(r.project._cells.values(), bool(r.project.options.get(yg.PROJECT_KEY)))}


def _a_reset_cell(r: _Run, a: dict) -> dict:
    c = r.cell(a["cell"])
    r.project.reset_cell(c.cid)
    return {"cell": _cell_brief(r.project, c)}


def _a_expose_parameter(r: _Run, a: dict) -> dict:
    p = r.project
    c = r.cell(a["cell"])
    key = a["key"]
    value, unit = a.get("value"), a.get("unit")
    if value is None:
        entry = None
        if r.engines is not None:
            try:
                entry = next((e for e in _available_parameters(p, c, r.engines, r.ctx.settings)
                              if e.get("key") == key), None)
            except Exception as exc:  # noqa: BLE001
                r.warnings.append(f"Motor parametreleri alınamadı: {exc}")
        if entry is None or entry.get("value") is None:
            raise RemoteOpError(f"{c.uid}: '{key}' için 'value' verin (motor bu anahtar için değer sunmuyor)",
                                "invalid")
        value = entry["value"]
        if unit is None:
            unit = entry.get("unit") or ""
    par = p.expose_parameter(c.cid, key, a.get("name", key), value, unit or "", a.get("direction", "input"))
    return {"parameter": _param_info(par)}


def _param(r: _Run, ref: str) -> Any:
    return r.project.find_parameter(ref)


def _a_unexpose_parameter(r: _Run, a: dict) -> dict:
    par = _param(r, a["parameter"])
    r.project.unexpose_parameter(par.id)
    return {"removed": par.id}


def _a_set_parameter(r: _Run, a: dict) -> dict:
    par = _param(r, a["parameter"])
    r.project.set_parameter(par.id, a["value"])
    return {"parameter": _param_info(par)}


def _a_add_derived_parameter(r: _Run, a: dict) -> dict:
    par = r.project.add_derived_parameter(a["name"], a["expression"], a.get("unit", ""))
    return {"parameter": _param_info(par)}


def _a_set_parameter_expression(r: _Run, a: dict) -> dict:
    par = _param(r, a["parameter"])
    r.project.set_parameter_expression(par.id, a["expression"])
    return {"parameter": _param_info(par)}


def _a_rename_parameter(r: _Run, a: dict) -> dict:
    par = _param(r, a["parameter"])
    r.project.rename_parameter(par.id, a["name"])
    return {"parameter": _param_info(par)}


def _a_add_design_point(r: _Run, a: dict) -> dict:
    p = r.project
    vals = {}
    for k, v in (a.get("values") or {}).items():
        if not (isinstance(v, (int, float, str)) and not isinstance(v, bool)):
            raise RemoteOpError(f"values[{k!r}] sayı ya da metin olmalı", "invalid")
        vals[p.find_parameter(k).id] = v
    dp = p.add_design_point(vals or None, name=a.get("name"), retain=bool(a.get("retain", False)))
    return {"design_point": _dp_info(dp, values=True)}


def _a_remove_design_point(r: _Run, a: dict) -> dict:
    dp = r.project.get_design_point(a["name"])
    r.project.remove_design_point(dp.name)
    return {"removed": dp.name}


def _a_duplicate_design_point(r: _Run, a: dict) -> dict:
    dp = r.project.duplicate_design_point(r.project.get_design_point(a["name"]).name)
    return {"design_point": _dp_info(dp, values=True)}


def _a_set_design_point_value(r: _Run, a: dict) -> dict:
    p = r.project
    dp = p.get_design_point(a["name"])
    par = p.find_parameter(a["parameter"])
    p.set_dp_value(dp.name, par.id, a["value"])
    return {"design_point": _dp_info(dp, values=True)}


def _a_set_design_point_retain(r: _Run, a: dict) -> dict:
    dp = r.project.get_design_point(a["name"])
    r.project.set_dp_retain(dp.name, a["retain"])
    return {"design_point": _dp_info(dp, values=True)}


def _a_set_current_design_point(r: _Run, a: dict) -> dict:
    dp = r.project.get_design_point(a["name"])
    r.project.set_current_design_point(dp.name)
    return {"design_point": _dp_info(dp, values=True)}


def _req_fields(fields: dict, allow_id: bool) -> dict:
    from .requirements import FIELDS
    allowed = set(FIELDS) - ({"id"} if not allow_id else set())
    bad = sorted(set(fields) - allowed)
    if bad:
        raise RemoteOpError(f"Bilinmeyen ister alanı: {', '.join(bad)} (geçerli: {', '.join(sorted(allowed))})",
                            "invalid")
    return dict(fields)


def _a_set_requirement(r: _Run, a: dict) -> dict:
    c = r.cell(a["cell"])
    rec = r.project.set_requirement(c.cid, a["id"], **_req_fields(a["fields"], False))
    return {"requirement": rec}


def _a_add_requirement(r: _Run, a: dict) -> dict:
    c = r.cell(a["cell"])
    rec = r.project.add_requirement(c.cid, **_req_fields(a["fields"], True))
    return {"requirement": rec}


def _a_remove_requirement(r: _Run, a: dict) -> dict:
    c = r.cell(a["cell"])
    if not any(x.get("id") == a["id"] for x in r.project.requirements(c.cid)):
        raise RemoteOpError(f"{c.uid}: ister bulunamadı: {a['id']!r}", "not_found")
    r.project.remove_requirement(c.cid, a["id"])
    return {"removed": a["id"]}


def _a_set_requirements(r: _Run, a: dict) -> dict:
    c = r.cell(a["cell"])
    recs = a["records"]
    if not all(isinstance(x, dict) for x in recs):
        raise RemoteOpError("records sözlük listesi olmalı", "invalid")
    for x in recs:
        _req_fields(x, True)
    r.project.set_requirements(c.cid, list(recs))
    return {"requirements": r.project.requirements(c.cid)}


# ----------------------------------------------------------------- salt okunur

def _a_describe(r: _Run, a: dict) -> dict:
    return describe_project(r.project, a.get("detail", "normal"))


def _a_describe_cell(r: _Run, a: dict) -> dict:
    inc = tuple(a["include"]) if "include" in a else ("settings", "outputs", "parameters", "links", "upstream")
    return describe_cell(r.project, a["cell"], engines=r.engines, include=inc, _settings=r.ctx.settings,
                         _aliases=r.ctx.aliases)


def _a_list_templates(r: _Run, a: dict) -> dict:
    return list_templates()


def _a_connection_options(r: _Run, a: dict) -> dict:
    return connection_options(r.project, a.get("cell"), a.get("template_id"), bool(a.get("include_blocked", False)),
                              _aliases=r.ctx.aliases)


def _a_validate(r: _Run, a: dict) -> dict:
    return validate(r.project, engines=r.engines, settings=r.ctx.settings, deep=bool(a.get("deep", False)))


def _a_list_parameters(r: _Run, a: dict) -> dict:
    return {"parameters": [_param_info(p) for p in r.project.parameters.values()]}


def _a_available_parameters(r: _Run, a: dict) -> dict:
    c = r.cell(a["cell"])
    if r.engines is None or _engine_of(r.engines, c) is None:
        r.warnings.append(f"{c.uid}: motor yok; açılabilir parametre listesi alınamadı")
        return {"parameters": []}
    try:
        return {"parameters": _available_parameters(r.project, c, r.engines, r.ctx.settings)}
    except Exception as exc:  # noqa: BLE001
        r.warnings.append(f"{c.uid}: motor parametreleri alınamadı: {exc}")
        return {"parameters": []}


def _a_list_design_points(r: _Run, a: dict) -> dict:
    return {"design_points": [_dp_info(dp, values=True) for dp in r.project.design_points]}


def _a_list_requirements(r: _Run, a: dict) -> dict:
    return {"requirements": r.project.requirements(r.cell(a["cell"]).cid)}


def _a_journal(r: _Run, a: dict) -> dict:
    tail = a.get("tail", 50)
    if tail < 0:
        raise RemoteOpError("tail ≥ 0 olmalı", "invalid")
    lines = list(r.project.journal.lines)
    return {"lines": lines[-tail:] if tail else lines, "n_lines": len(lines)}


def _a_plan_update(r: _Run, a: dict) -> dict:
    return plan_update(r.project, a, _aliases=r.ctx.aliases)


# ----------------------------------------------------------------- dosya

def _a_save(r: _Run, a: dict) -> dict:
    if "path" not in a and r.project.path is None:
        raise RemoteOpError("Adsız proje: kaydetmek için 'path' verin", "invalid")
    return {"path": str(r.project.save(a.get("path")))}


def _a_archive(r: _Run, a: dict) -> dict:
    if r.project.path is None:
        raise RemoteOpError("Arşivlemeden önce proje kaydedilmeli", "invalid")
    return {"path": str(r.project.archive(a["path"]))}


def _a_export_journal(r: _Run, a: dict) -> dict:
    path = r.project.journal.save(a["path"])
    return {"path": str(path), "n_lines": len(r.project.journal.lines)}


def _a_requirements_report(r: _Run, a: dict) -> dict:
    c = r.cell(a["cell"])
    html, csv = r.project.requirements_report(c.cid, a.get("out_dir"))
    return {"html": str(html), "csv": str(csv)}


_HANDLERS: dict[str, Callable[[_Run, dict], dict]] = {
    n: globals()["_a_" + n] for n in ACTIONS
}


def execute(project: Project, action: str, args: dict | None = None, *, ctx: OpContext | None = None) -> dict:
    """Tek eylem yürüt (§3.5). Dönüş: ``{"action","changed","result","relettered","warnings_tr"}``."""
    spec = ACTIONS.get(action) if isinstance(action, str) else None
    if spec is None:
        raise RemoteOpError(f"Bilinmeyen eylem: {action!r}", "invalid", {"actions": sorted(ACTIONS)})
    a = _check_args(spec, args)
    run = _Run(project, ctx if ctx is not None else OpContext())
    events: list[str] = []

    def listener(event: str, data: dict) -> None:
        events.append(event)
        if event == "message" and data.get("level") in ("warning", "error"):
            run.warnings.append(str(data.get("text", "")))

    with project.lock:
        before = _ident_maps(project)
        n_journal = len(project.journal.lines)
        project.listeners.append(listener)
        try:
            result = _HANDLERS[action](run, a)
        except Exception as exc:  # noqa: BLE001
            raise _translate(exc) from exc
        finally:
            try:
                project.listeners.remove(listener)
            except ValueError:
                pass
        changed = spec.mutating and (len(project.journal.lines) > n_journal or
                                     any(e != "message" for e in events))
        if action == "auto_layout":
            changed = bool(result.get("moved"))
        return {"action": action, "changed": bool(changed), "result": _jsonable(result),
                "relettered": _relettered(project, before), "warnings_tr": list(run.warnings)}


# =========================================================================== apply_operations

def _rollback(project: Project, snap: dict, n_journal: int, dirs0: set[str], emit: bool) -> None:
    """Modeli, günlüğü ve işlem sırasında eklenen dizinleri başlangıca döndür (tek yer)."""
    with project.lock:
        new_dirs = set(project._used_dirnames) - set(dirs0)
        project._load_dict(snap)
        del project.journal.lines[n_journal:]
        for name in sorted(new_dirs):
            try:
                fsutil.rmtree(project.dir / "dp0" / name, attempts=2)
            except Exception:  # noqa: BLE001 - kalıntı dizin geri sarmayı bozmasın
                pass
    if emit:
        project.emit("project_loaded", path=str(project.path or ""), undo=True, remote=True)


def apply_operations(project: Project, operations: list[dict], *, atomic: bool = True, dry_run: bool = False,
                     ctx: OpContext | None = None) -> dict:
    """Atomik toplu işlem (§3.7)."""
    if not isinstance(operations, (list, tuple)):
        raise RemoteOpError("operations liste olmalı", "invalid")
    if not operations:
        raise RemoteOpError("operations boş", "invalid")
    if len(operations) > MAX_OPERATIONS:
        raise RemoteOpError(f"En çok {MAX_OPERATIONS} işlem verilebilir ({len(operations)})", "invalid")
    ops: list[tuple[str, dict]] = []
    for i, op in enumerate(operations):
        if not isinstance(op, dict) or not isinstance(op.get("action"), str):
            raise RemoteOpError(f"İşlem {i}: {{'action': ad, 'args': {{...}}}} biçiminde olmalı", "invalid",
                                {"index": i})
        extra = set(op) - {"action", "args"}
        if extra:
            raise RemoteOpError(f"İşlem {i}: bilinmeyen anahtar(lar): {', '.join(sorted(extra))}", "invalid",
                                {"index": i})
        spec = ACTIONS.get(op["action"])
        if spec is None:
            raise RemoteOpError(f"İşlem {i}: bilinmeyen eylem {op['action']!r}", "invalid", {"index": i})
        if not spec.batchable:
            raise RemoteOpError(f"İşlem {i}: '{spec.name}' toplu işlemde kullanılamaz", "unsupported",
                                {"index": i, "action": spec.name})
        args = op.get("args")
        if args is not None and not isinstance(args, dict):
            raise RemoteOpError(f"İşlem {i}: args sözlük olmalı", "invalid", {"index": i})
        ops.append((spec.name, dict(args or {})))
    base = ctx if ctx is not None else OpContext()
    local = OpContext(engines=base.engines, settings=base.settings, aliases=dict(base.aliases))
    results: list[dict] = []
    warnings: list[str] = []
    with project.lock:
        snap = json.loads(json.dumps(project.to_dict(), ensure_ascii=False, default=str))
        n_journal = len(project.journal.lines)
        dirs0 = set(project._used_dirnames)
        relet: dict = {"systems": {}, "cells": {}}
        aliases0 = dict(local.aliases)
        if dry_run:
            project._quiet += 1
        try:
            failed = None
            for i, (name, args) in enumerate(ops):
                try:
                    res = execute(project, name, args, ctx=local)
                except Exception as exc:  # noqa: BLE001
                    err = _translate(exc)
                    if atomic:
                        _rollback(project, snap, n_journal, dirs0, emit=not dry_run)
                        raise RemoteOpError(f"İşlem {i} ({name}) başarısız, tüm işlemler geri alındı: "
                                            f"{err.message_tr}", err.code,
                                            {**err.details, "index": i, "action": name, "results": results,
                                             "rolled_back": True}) from exc
                    results.append({"index": i, "action": name, "ok": False, "error": err.to_dict()})
                    failed = err
                    break
                results.append({"index": i, "action": name, "ok": True, "result": res["result"]})
                warnings.extend(res["warnings_tr"])
                relet = _compose_relettered(relet, res["relettered"])
            aliases = {k: {"sid": v, "letter": project._sys[v].id if v in project._sys else None}
                       for k, v in local.aliases.items() if aliases0.get(k) != v}
            out: dict[str, Any] = {"ok": failed is None, "atomic": bool(atomic), "dry_run": bool(dry_run),
                                   "applied": sum(1 for x in results if x["ok"]), "results": results,
                                   "aliases": aliases, "relettered": relet,
                                   "warnings_tr": warnings, "rolled_back": False}
            if dry_run:
                out["preview"] = describe_project(project, "brief")
                _rollback(project, snap, n_journal, dirs0, emit=False)
                out["rolled_back"] = True
            elif ctx is not None:
                ctx.aliases.update(local.aliases)
            return out
        finally:
            if dry_run:
                project._quiet -= 1


# =========================================================================== güncelleme

_SCOPES = ("project", "system", "cell", "design_points")


def normalize_update_request(project: Project, req: dict, *, _aliases: dict | None = None) -> dict:
    """UpdateRequest'i doğrula; target'ı sid/cid'e çevir; "label_tr" ekle. İdempotent."""
    if req is None:
        req = {}
    if not isinstance(req, dict):
        raise RemoteOpError("Güncelleme isteği sözlük olmalı", "invalid")
    req = {k: v for k, v in req.items() if v is not None}
    unknown = sorted(set(req) - {"scope", "target", "design_points", "include_dx", "label_tr"})
    if unknown:
        raise RemoteOpError(f"Güncelleme isteğinde bilinmeyen alan(lar): {', '.join(unknown)}", "invalid")
    scope = req.get("scope", "project")
    if scope not in _SCOPES:
        raise RemoteOpError(f"scope şunlardan biri olmalı: {', '.join(_SCOPES)}", "invalid")
    inc_dx = req.get("include_dx", False)
    if not isinstance(inc_dx, bool):
        raise RemoteOpError("include_dx mantıksal olmalı", "invalid")
    if inc_dx and scope != "project":
        raise RemoteOpError("include_dx yalnız scope='project' ile kullanılır", "invalid")
    out: dict[str, Any] = {"scope": scope, "target": None, "design_points": None, "include_dx": inc_dx}
    with project.lock:
        if scope in ("system", "cell"):
            t = req.get("target")
            if not isinstance(t, str) or not t:
                raise RemoteOpError(f"scope='{scope}' için 'target' zorunlu", "invalid")
            if scope == "system":
                s = resolve_system(project, t, _aliases)
                out["target"] = s.sid
                label = f"{s.id} sistemi güncelleniyor"
            else:
                c = resolve_cell(project, t, _aliases)
                out["target"] = c.cid
                label = f"{c.uid} hücresi güncelleniyor"
        else:
            if req.get("target") is not None:
                raise RemoteOpError(f"scope='{scope}' için 'target' verilmez", "invalid")
            label = "Proje güncelleniyor" + (" (DX dahil)" if inc_dx else "")
        if scope == "design_points":
            names = req.get("design_points")
            if names:
                if not isinstance(names, (list, tuple)) or not all(isinstance(n, str) for n in names):
                    raise RemoteOpError("design_points ad listesi olmalı", "invalid")
                try:
                    out["design_points"] = [project.get_design_point(n).name for n in names]
                except KeyError as exc:
                    raise _translate(exc) from None
            label = "Tasarım noktaları güncelleniyor (" + (
                ", ".join(out["design_points"]) if out["design_points"] else "tümü") + ")"
        elif req.get("design_points"):
            raise RemoteOpError("design_points yalnız scope='design_points' ile kullanılır", "invalid")
    out["label_tr"] = label
    return out


def plan_update(project: Project, req: dict, *, _aliases: dict | None = None) -> dict:
    """Hangi hücreler koşacak (Updater._run mantığının kuru taklidi)."""
    n = normalize_update_request(project, req, _aliases=_aliases)
    p = project
    with p.lock:
        force = False
        dx_ok = True
        if n["scope"] == "project":
            targets = [c.cid for c in p._cells.values()
                       if c.state != CellState.UNFULFILLED and (n["include_dx"] or not CELL_INFO[c.type].dx)]
        elif n["scope"] == "system":
            targets = list(p._sys[n["target"]].cell_ids)
        elif n["scope"] == "cell":
            targets = [n["target"]]
        else:
            force, dx_ok = True, False
            targets = [c.cid for c in p._cells.values()
                       if c.state != CellState.UNFULFILLED and not CELL_INFO[c.type].dx]
        need: set[str] = set()
        for cid in targets:
            need.add(cid)
            need |= p._ancestors(cid)
        order = p._topo(need)
        will, skipped, bad = [], [], set()
        for cid in order:
            c = p._cells[cid]
            if CELL_INFO[c.type].dx:
                if cid in targets and dx_ok:
                    will.append(c.uid)
                else:
                    skipped.append({"cell": c.uid, "reason_tr": "Tasarım keşfi hücresi bu kapsamda koşmaz"})
                continue
            ins = p._input_cids(c)
            if c.state == CellState.UNFULFILLED:
                bad.add(cid)
                skipped.append({"cell": c.uid, "reason_tr": "Giriş verisi yok"})
            elif any(i in bad for i in ins if not CELL_INFO[p._cells[i].type].dx):
                bad.add(cid)
                skipped.append({"cell": c.uid, "reason_tr": "Üst hücre güncellenemeyecek"})
            elif not force and c.state == CellState.UP_TO_DATE:
                skipped.append({"cell": c.uid, "reason_tr": "Güncel"})
            else:
                will.append(c.uid)
        if n["scope"] in ("project", "design_points"):
            # kapsam dışı kalan girdisiz hücreler de gerekçesiyle görünsün (ajan neden koşmadığını anlasın)
            for cid, c in p._cells.items():
                if cid not in need and c.state == CellState.UNFULFILLED and not CELL_INFO[c.type].dx:
                    skipped.append({"cell": c.uid, "reason_tr": "Giriş verisi yok"})
        return {"order": [p._cells[x].uid for x in order], "will_run": will, "skipped": skipped,
                "label_tr": n["label_tr"], "request": n}


def run_update(project: Project, updater: Any, req: dict, cancel: threading.Event | None = None) -> dict:
    """Eşzamanlı, Qt'siz güncelleme (Updater çağrıları). İstisna fırlatmaz (normalize hatası dışında)."""
    n = normalize_update_request(project, req)
    cancel = cancel if cancel is not None else threading.Event()
    t0 = time.time()
    dps: dict | None = None
    error = None
    ok = False
    try:
        if n["scope"] == "project":
            ok = bool(updater.update_project(cancel=cancel, include_dx=n["include_dx"]))
        elif n["scope"] == "system":
            ok = bool(updater.update_system(project._sys[n["target"]].id, cancel=cancel))
        elif n["scope"] == "cell":
            ok = bool(updater.update_cell(project._cells[n["target"]].uid, cancel=cancel))
        else:
            res = updater.update_design_points(n["design_points"], cancel=cancel)
            dps = {k: bool(v) for k, v in (res or {}).items()}
            expected = n["design_points"] or [d.name for d in project.design_points]
            ok = bool(dps) and all(dps.values()) and len(dps) == len(expected)
    except Exception as exc:  # noqa: BLE001
        ok = False
        error = f"{type(exc).__name__}: {exc}"
    with project.lock:
        cells = {c.uid: c.state.value for c in project._cells.values()}
        failed = [{"cell": c.uid, "state": c.state.value, "message": c.message} for c in project._cells.values()
                  if c.state in (CellState.FAILED, CellState.ATTENTION, CellState.INTERRUPTED)]
    cancelled = cancel.is_set()
    return {"ok": bool(ok and not cancelled), "cancelled": cancelled, "scope": n["scope"], "label_tr": n["label_tr"],
            "cells": cells, "failed": failed, "design_points": dps, "elapsed_s": round(time.time() - t0, 3),
            "error": error}
