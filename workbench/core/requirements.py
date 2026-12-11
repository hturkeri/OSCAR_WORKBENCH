"""İsterler sistemi — çekirdek (Qt'siz). Sözleşme: docs/ISTERLER.md.

İsterler hücresi (``CellType.REQUIREMENTS``) tasarım araçlarına (şimdilik Swirler Tasarımı) ister sınırlarını verir.
Bağlantı türü ``transfer`` (İsterler → araç; şemada kesik turuncu çizgi): böylece İsterler her güncellemede aracın
üst hücresidir ve değişince araç "güncelleme gerekiyor" olur.

Hücre ayarları
--------------
``requirements``: ister kayıtları listesi (§2)::

    {"id": "IST-001", "tanim": "En büyük dış çap", "nicelik": "D_max", "tur": "max|min|aralik",
     "sinir": 50.0, "alt": None, "ust": None, "birim": "mm", "etkin": True,
     "kaynak": "...", "gerekce": "...", "not": ""}

``catalog``: ``{tüketici cid: [katalog girdisi]}`` — bağlı araçların describe bilgisinden (araç motorunun
``requirement_catalog``). Katalog girdisi::

    {"nicelik": "D_max", "label": "En büyük dış çap", "unit": "mm", "kind": "max|min|aralik",
     "rkey": "req_max_od", "format": "single|bounds|tolerance", "limit_keys": ["req_max_od"],
     "enable_key": "req_max_od_on", "margin_key": "req_max_od_margin", "ok_key": "req_max_od_ok"}

Parametreler (§3): her etkin isterin sınırı İsterler hücresine ait girdi parametresi (anahtar ``IST-001:sinir`` /
``IST-001:alt`` / ``IST-001:ust``, ``role="requirement"``), ayrıca çıktılar ``n_ok`` ("İsterler sağlanan"),
``n_viol`` ("İsterler ihlal"). Kayıttaki sınır DP0 değerinin aynasıdır; DP'ye özgü değerler parametre tablosundadır.
"""
from __future__ import annotations

import copy
import csv
import datetime
import html
import io
import json
import math
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable

from .registry import REQUIREMENT_CONSUMERS, CellType
from .states import CellState

if TYPE_CHECKING:  # pragma: no cover
    from .project import Cell, Project

ROLE = "requirement"
KINDS = ("max", "min", "aralik")
KIND_TEXT = {"max": "≤ (en çok)", "min": "≥ (en az)", "aralik": "aralık"}
KIND_SYMBOL = {"max": "≤", "min": "≥", "aralik": "∈"}
FIELDS = ("id", "tanim", "nicelik", "tur", "sinir", "alt", "ust", "birim", "etkin", "kaynak", "gerekce", "not")
FIELD_TITLES = {"id": "Kimlik", "tanim": "Tanım", "nicelik": "Nicelik", "tur": "Tür", "sinir": "Sınır",
                "alt": "Alt", "ust": "Üst", "birim": "Birim", "etkin": "Etkin", "kaynak": "Kaynak",
                "gerekce": "Gerekçe", "not": "Not"}
OUT_KEYS = {"n_ok": "İsterler sağlanan", "n_viol": "İsterler ihlal"}
LOCK_FILE = "wb_requirements.json"
_KIND_ALIASES = {"max": "max", "en çok": "max", "<=": "max", "≤": "max", "≤ (en çok)": "max", "maks": "max",
                 "min": "min", "en az": "min", ">=": "min", "≥": "min", "≥ (en az)": "min",
                 "aralik": "aralik", "aralık": "aralik", "range": "aralik", "∈": "aralik", "bounds": "aralik"}


# --------------------------------------------------------------------------------------------- kayıtlar
def _num(v: Any) -> float | None:
    if v is None or v == "" or isinstance(v, bool):
        return None
    try:
        x = float(str(v).replace(",", ".")) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _bool(v: Any, default: bool = True) -> bool:
    if isinstance(v, bool):
        return v
    if v is None or v == "":
        return default
    s = str(v).strip().lower()
    if s in ("1", "true", "evet", "e", "yes", "y", "on", "✓", "x", "1.0"):
        return True
    if s in ("0", "false", "hayır", "hayir", "h", "no", "n", "off", "0.0", "-"):
        return False
    return default


def norm_kind(v: Any) -> str:
    s = str(v or "").strip().lower()
    return _KIND_ALIASES.get(s, s if s in KINDS else "max")


def normalize(rec: dict) -> dict:
    """Kaydı tam alanlı ve tür-uyumlu hale getir (bilinmeyen alanlar korunur)."""
    r = dict(rec or {})
    out = {k: r.pop(k, None) for k in FIELDS}
    out["id"] = str(out["id"] or "").strip()
    for k in ("tanim", "nicelik", "birim", "kaynak", "gerekce", "not"):
        out[k] = "" if out[k] is None else str(out[k])
    out["nicelik"] = out["nicelik"].strip()
    out["tur"] = norm_kind(out["tur"])
    for k in ("sinir", "alt", "ust"):
        out[k] = _num(out[k])
    out["etkin"] = _bool(out["etkin"], True)
    if out["tur"] == "aralik":
        out["sinir"] = None
    else:
        out["alt"] = out["ust"] = None
    out.update(r)
    return out


def records(cell: "Cell") -> list[dict]:
    return [normalize(r) for r in ((cell.settings or {}).get("requirements") or [])]


def next_id(recs: Iterable[dict], prefix: str = "IST-") -> str:
    used = {str(r.get("id", "")) for r in recs}
    n = 1
    for r in used:
        if r.startswith(prefix) and r[len(prefix):].isdigit():
            n = max(n, int(r[len(prefix):]) + 1)
    while f"{prefix}{n:03d}" in used:
        n += 1
    return f"{prefix}{n:03d}"


def slots(rec: dict) -> list[str]:
    return ["alt", "ust"] if rec.get("tur") == "aralik" else ["sinir"]


def has_limits(rec: dict) -> bool:
    return all(rec.get(s) is not None for s in slots(rec))


def param_key(rid: str, slot: str) -> str:
    return f"{rid}:{slot}"


def parse_param_key(key: str) -> tuple[str, str] | None:
    if ":" not in str(key):
        return None
    rid, slot = str(key).rsplit(":", 1)
    return (rid, slot) if slot in ("sinir", "alt", "ust") else None


def param_name(rec: dict, slot: str) -> str:
    base = f"{rec['id']} {rec.get('tanim') or rec.get('nicelik') or ''}".strip()
    if slot == "alt":
        return base + " alt"
    if slot == "ust":
        return base + " üst"
    return base + (" ≥" if rec.get("tur") == "min" else " ≤")


def limit_text(rec: dict) -> str:
    u = f" {rec['birim']}" if rec.get("birim") else ""
    if rec.get("tur") == "aralik":
        return f"[{_fmt(rec.get('alt'))}, {_fmt(rec.get('ust'))}]{u}"
    return f"{KIND_SYMBOL.get(rec.get('tur'), '')} {_fmt(rec.get('sinir'))}{u}".strip()


def _fmt(v: Any) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.6g}"
    return str(v)


# --------------------------------------------------------------------------------------------- yapı
def is_requirements(cell: "Cell | None") -> bool:
    return cell is not None and CellType(cell.type) == CellType.REQUIREMENTS


def is_consumer(cell: "Cell | None") -> bool:
    return cell is not None and CellType(cell.type) in REQUIREMENT_CONSUMERS


def source_of(project: "Project", consumer: "Cell") -> "Cell | None":
    """Tüketici (tasarım aracı) hücresini besleyen İsterler hücresi (yoksa None)."""
    for c in project.inputs(consumer):
        if is_requirements(c):
            return c
    return None


def consumers(project: "Project", req: "Cell") -> list["Cell"]:
    """İsterler hücresinin doğrudan beslediği tasarım aracı hücreleri (bağlantı sırasıyla)."""
    out = []
    for l in project.links.values():
        if l.kind == "transfer" and l.src_ref == req.cid:
            c = project._cells.get(l.dst_ref)
            if c is not None and c not in out:
                out.append(c)
    return out


def requirement_cells(project: "Project") -> list["Cell"]:
    return [c for c in project._cells.values() if is_requirements(c)]


def catalog(req: "Cell", consumer_cid: str | None = None) -> dict[str, dict]:
    """nicelik → katalog girdisi (bağlı tüm araçların birleşimi; ilk gelen öncelikli). Girdide ``consumers``."""
    raw = (req.settings or {}).get("catalog") or {}
    out: dict[str, dict] = {}
    for cid, entries in raw.items():
        if consumer_cid is not None and cid != consumer_cid:
            continue
        for e in entries or []:
            q = e.get("nicelik")
            if not q:
                continue
            if q not in out:
                out[q] = {**e, "consumers": [cid]}
            elif cid not in out[q]["consumers"]:
                out[q]["consumers"].append(cid)
    return out


def supports(entry: dict | None, kind: str) -> bool:
    return entry is not None and entry.get("kind") == kind


def entry_from_describe(r: dict) -> dict | None:
    """Araç describe ``requirements`` listesinin bir öğesi (docs/ISTERLER.md §6) → katalog girdisi."""
    vk = r.get("value_key")
    if not vk:
        return None
    kind = str(r.get("kind") or "max").lower()
    kind = "aralik" if kind in ("range", "aralik", "aralık") else ("min" if kind == "min" else "max")
    lk = [str(k) for k in (r.get("limit_keys") or []) if k]
    fmt = str(r.get("format") or "").lower()
    if not fmt:
        fmt = "single" if len(lk) <= 1 else ("tolerance" if lk[-1].endswith("_tol") else "bounds")
    rkey = r.get("key") or (lk[0] if lk else vk)
    return {"nicelik": str(vk), "label": str(r.get("label") or vk), "unit": str(r.get("unit") or ""),
            "kind": kind, "rkey": str(rkey), "format": fmt, "limit_keys": lk,
            "enable_key": str(r.get("enable_key") or ""), "margin_key": str(r.get("margin_key") or f"{rkey}_margin"),
            "ok_key": str(r.get("ok_key") or f"{rkey}_ok")}


# --------------------------------------------------------------------------------------------- araç değerleri
def tool_to_record(entry: dict, tool: dict) -> dict | None:
    """Aracın ister anahtarlarındaki değerlerden (ör. req_mdot + req_mdot_tol) Workbench kaydının sınırları."""
    lk = entry.get("limit_keys") or []
    vals = [_num(tool.get(k)) for k in lk]
    if not lk or any(v is None for v in vals):
        return None
    on = _bool(tool.get(entry.get("enable_key")), True) if entry.get("enable_key") else True
    rec = {"nicelik": entry["nicelik"], "tanim": entry.get("label") or entry["nicelik"], "tur": entry["kind"],
           "birim": entry.get("unit") or "", "etkin": on}
    if entry["kind"] == "aralik":
        if entry.get("format") == "tolerance" and len(vals) >= 2:
            nom, tol = vals[0], abs(vals[1])
            rec["alt"], rec["ust"] = _round(nom * (1 - tol / 100.0)), _round(nom * (1 + tol / 100.0))
        else:
            rec["alt"], rec["ust"] = vals[0], vals[1] if len(vals) > 1 else vals[0]
    else:
        rec["sinir"] = vals[0]
    return rec


def _round(x: float) -> float:
    return float(f"{x:.10g}")


def record_to_tool(entry: dict, recs: list[dict]) -> dict:
    """Aynı niceliğe ait etkin isterlerden (en kısıtlayıcı) araç anahtar değerleri."""
    out: dict[str, Any] = {}
    lk = entry.get("limit_keys") or []
    if entry["kind"] == "max":
        out[lk[0]] = min(r["sinir"] for r in recs)
    elif entry["kind"] == "min":
        out[lk[0]] = max(r["sinir"] for r in recs)
    else:
        lo, hi = max(r["alt"] for r in recs), min(r["ust"] for r in recs)
        if entry.get("format") == "tolerance" and len(lk) >= 2:
            nom = (lo + hi) / 2.0
            out[lk[0]] = _round(nom)
            out[lk[1]] = _round(100.0 * (hi - lo) / 2.0 / abs(nom)) if nom else 0.0
        else:
            out[lk[0]] = lo
            if len(lk) > 1:
                out[lk[1]] = hi
    return out


def effective_records(project: "Project", req: "Cell", values: dict | None = None) -> list[dict]:
    """Kayıtlar + verilen DP değerleri (P-id → değer; None = DP0) ile sınırlar."""
    recs = records(req)
    if values is None:
        values = project.dp0().values
    by_key = {p.key: p for p in project.parameters.values()
              if p.owner_cid == req.cid and p.direction == "input" and p.role == ROLE}
    for r in recs:
        for s in slots(r):
            p = by_key.get(param_key(r["id"], s))
            if p is not None:
                v = _num(values.get(p.id, p.value))
                if v is not None:
                    r[s] = v
    return recs


def tool_values(project: "Project", req: "Cell", consumer: "Cell", values: dict | None = None) -> dict:
    """Tüketiciye verilecek sınırlar: ``{"source", "values": {anahtar: değer}, "ids": {anahtar: "IST-001"},
    "unsupported": [kimlik]}``. Katalogdaki her isterin etkinlik anahtarı True/False olarak verilir."""
    recs = [r for r in effective_records(project, req, values) if r["etkin"] and has_limits(r)]
    cat = catalog(req, consumer.cid)
    out: dict[str, Any] = {}
    ids: dict[str, str] = {}
    used: set[str] = set()
    for q, e in cat.items():
        match = [r for r in recs if r["nicelik"] == q and supports(e, r["tur"])]
        if not match:
            if e.get("enable_key"):
                out[e["enable_key"]] = False
            continue
        vals = record_to_tool(e, match)
        out.update(vals)
        rid = ", ".join(r["id"] for r in match)
        used.update(r["id"] for r in match)
        for k in [*vals, e.get("enable_key")]:
            if k:
                ids[k] = rid
        if e.get("enable_key"):
            out[e["enable_key"]] = True
    unsupported = [r["id"] for r in recs if r["id"] not in used]
    return {"source": f"İsterler ({req.uid})", "values": out, "ids": ids, "unsupported": unsupported}


# --------------------------------------------------------------------------------------------- değerlendirme
def margin_of(rec: dict, value: float) -> float:
    if rec["tur"] == "max":
        return rec["sinir"] - value
    if rec["tur"] == "min":
        return value - rec["sinir"]
    return min(value - rec["alt"], rec["ust"] - value)


def evaluate(project: "Project", req: "Cell", values: dict | None = None, dp: str = "DP0") -> dict:
    """Sağlanma durumu: ``{"rows": [...], "n_ok", "n_viol", "n_unmeasured", "n_total", "dp", "at"}``.

    Ölçülen değer: güncel (UP_TO_DATE) tüketicilerin ``last_out_params[nicelik]``'i. ✓ pay ≥ 0, ✗ pay < 0,
    — ölçülmedi (tüketici güncel değil ya da nicelik bu araçta yok)."""
    recs = effective_records(project, req, values)
    cons = consumers(project, req)
    cat = catalog(req)
    at = datetime.datetime.now().isoformat(timespec="seconds")
    rows = []
    n_ok = n_viol = n_unm = n_tot = 0
    for r in recs:
        row = {**r, "value": None, "margin": None, "ok": None, "cell": "", "dp": dp, "tarih": at,
               "olculuyor": r["nicelik"] in cat, "arac_destekli": supports(cat.get(r["nicelik"]), r["tur"])}
        if not r["etkin"]:
            row["durum"] = "devre dışı"
            rows.append(row)
            continue
        n_tot += 1
        for c in cons:
            if c.state != CellState.UP_TO_DATE:
                continue
            v = _num((c.last_out_params or {}).get(r["nicelik"]))
            if v is not None:
                row["value"], row["cell"] = v, c.uid
                break
        if row["value"] is None or not has_limits(r):
            row["durum"] = "—"
            n_unm += 1
        else:
            m = margin_of(r, row["value"])
            tol = 1e-9 * max(1.0, abs(row["value"]))
            row["margin"] = m
            row["ok"] = m >= -tol
            row["durum"] = "✓" if row["ok"] else "✗"
            if row["ok"]:
                n_ok += 1
            else:
                n_viol += 1
        rows.append(row)
    return {"rows": rows, "n_ok": n_ok, "n_viol": n_viol, "n_unmeasured": n_unm, "n_total": n_tot, "dp": dp,
            "at": at}


def status_message(st: dict) -> str:
    n, k, u = st.get("n_total", 0), st.get("n_viol", 0), st.get("n_unmeasured", 0)
    if not n:
        return "Etkin ister yok"
    if k:
        msg = f"UYARI: {k}/{n} ister sağlanmadı"
        bad = [r["id"] for r in st.get("rows", []) if r.get("ok") is False]
        if bad:
            msg += " (" + ", ".join(bad[:4]) + ("…" if len(bad) > 4 else "") + ")"
    elif u == n:
        msg = f"{n} ister — henüz ölçülmedi (bağlı aracı güncelleyin)"
    else:
        msg = f"{n - u}/{n} isterin tümü sağlanıyor"
    if u and u != n:
        msg += f"; {u} ölçülmedi"
    return msg


def after_run(project: "Project", order: Iterable[str], values: dict, dp: str, is_dp0: bool) -> dict:
    """Updater._run sonunda: güncel İsterler hücrelerinin durumunu topla, çıktı parametrelerini yaz.

    Döndürür: {cid: durum} (run_design_point DP'ye özgü durumu saklamak için). İhlal hücreyi FAILED yapmaz."""
    out = {}
    with project.lock:
        for cid in order:
            c = project._cells.get(cid)
            if not is_requirements(c) or c.state != CellState.UP_TO_DATE:
                continue
            st = evaluate(project, c, values, dp)
            out[cid] = st
            c.outputs = {**(c.outputs or {}), "status": st}
            lop = {"n_ok": float(st["n_ok"]), "n_viol": float(st["n_viol"])}
            c.last_out_params = {**(c.last_out_params or {}), **lop}
            for p in project.parameters.values():
                if p.owner_cid == c.cid and p.direction == "output" and p.key in lop:
                    values[p.id] = lop[p.key]
                    if is_dp0:
                        p.value = lop[p.key]
                        project.dp0().values[p.id] = lop[p.key]
            project._set_state(c, CellState.UP_TO_DATE, status_message(st))
            if is_dp0:
                try:
                    write_status_file(project, c, st)
                except OSError:
                    pass
    return out


def write_status_file(project: "Project", req: "Cell", st: dict, dp: str = "dp0") -> Path:
    d = project.cell_dir(req.cid, dp)
    p = d / "durum.json"
    p.write_text(json.dumps(st, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return p


def remember_dp(project: "Project", statuses: dict, dp_name: str) -> None:
    """DP0 dışı tasarım noktasının ister durumunu (DP0 çıktıları geri yüklendikten sonra) hücrede sakla."""
    names = {d.name for d in project.design_points}
    if dp_name not in names:
        return
    for cid, st in statuses.items():
        c = project._cells.get(cid)
        if c is None:
            continue
        by = dict((c.outputs or {}).get("by_dp") or {})
        by[dp_name] = st
        c.outputs = {**(c.outputs or {}), "by_dp": by}


# --------------------------------------------------------------------------------------------- parametreler
def sync_parameters(project: "Project", req: "Cell") -> None:
    """Etkin isterlerin sınır parametrelerini (role=requirement) ve durum çıktılarını kur / kaldır / adlandır."""
    recs = records(req)
    want: dict[str, tuple[dict, str]] = {}
    for r in recs:
        if r["etkin"] and r["id"]:
            for s in slots(r):
                want[param_key(r["id"], s)] = (r, s)
    have = {p.key: p for p in project.parameters.values() if p.owner_cid == req.cid and p.direction == "input"}
    changed = False
    for k, p in have.items():
        if k not in want and (p.role == ROLE or parse_param_key(k)):
            project._remove_parameter(p.id)
            changed = True
    for k, (r, s) in want.items():
        p = have.get(k)
        desc = f"İster {r['id']}: {r.get('tanim') or r['nicelik']} ({KIND_TEXT.get(r['tur'], r['tur'])})"
        if r.get("kaynak"):
            desc += f" — kaynak: {r['kaynak']}"
        if p is None:
            v = r.get(s)
            p = project.expose_parameter(req.cid, k, param_name(r, s), 0.0 if v is None else v,
                                         unit=r.get("birim") or "", direction="input")
            changed = True
        p.role = ROLE
        p.name, p.unit, p.description = param_name(r, s), r.get("birim") or "", desc
    outs = {p.key for p in project.parameters.values() if p.owner_cid == req.cid and p.direction == "output"}
    for k, name in OUT_KEYS.items():
        if k not in outs:
            p = project.expose_parameter(req.cid, k, name, (req.last_out_params or {}).get(k), direction="output")
            p.description = "İsterler hücresi: " + ("sağlanan ister sayısı" if k == "n_ok" else "ihlal edilen ister sayısı")
            changed = True
    if changed:
        project._rebuild_derived_links()
    project.emit("parameters")


def set_record_limits_from_dp0(project: "Project", req: "Cell", rid: str, fields: dict) -> None:
    """Kayıtta değişen sınırları DP0 parametresine yaz (DP0 = kayıt)."""
    for p in project.parameters.values():
        if p.owner_cid != req.cid or p.direction != "input":
            continue
        pk = parse_param_key(p.key)
        if pk and pk[0] == rid and pk[1] in fields and fields[pk[1]] is not None:
            v = float(fields[pk[1]])
            p.value = v
            project.dp0().values[p.id] = v


def mirror_parameter(project: "Project", req: "Cell", par) -> None:
    """Parametre Kümesi'nden değişen DP0 sınırını kayda yansıt (kayıt = DP0 aynası)."""
    pk = parse_param_key(par.key)
    if not pk:
        return
    lst = list((req.settings or {}).get("requirements") or [])
    for i, r in enumerate(lst):
        if str(r.get("id")) == pk[0]:
            r = dict(r)
            r[pk[1]] = _num(par.value)
            lst[i] = r
    req.settings["requirements"] = lst


# --------------------------------------------------------------------------------------------- bağlantı eşitleme
MARK = "requirements_source"


def sync_links(project: "Project") -> None:
    """Yapısal değişiklikten sonra: yeni bağlanan araçlar İsterler'e katılır, bağı kopanlar geri döner."""
    for c in list(project._cells.values()):
        if not is_consumer(c):
            continue
        src = source_of(project, c)
        mark = (c.settings or {}).get(MARK)
        if src is not None and mark != src.cid:
            attach(project, src, c)
        elif src is None and mark:
            detach(project, c, mark)
    for r in requirement_cells(project):     # bağı kopan tüketicilerin katalogları temizlenir
        cat = dict((r.settings or {}).get("catalog") or {})
        live = {c.cid for c in consumers(project, r)}
        if set(cat) - live:
            r.settings["catalog"] = {k: v for k, v in cat.items() if k in live}


def attach(project: "Project", req: "Cell", consumer: "Cell") -> None:
    """Tüketici İsterler'e bağlandı: katalog, (boşsa) aracın mevcut değerleriyle ilk doldurma, parametreler,
    tüketicinin kendi ister girdilerinin kaldırılması."""
    eng = project._engine(consumer.engine_id)
    entries: list[dict] = []
    tool_now: dict = {}
    per_dp: dict[str, dict] = {}
    fn = getattr(eng, "requirement_catalog", None) if eng is not None else None
    if callable(fn):
        try:
            entries = list(fn(project, consumer) or [])
        except Exception as exc:  # noqa: BLE001
            project.message(f"{consumer.uid}: ister kataloğu alınamadı: {exc}", level="warning")
    fv = getattr(eng, "requirement_values", None) if eng is not None else None
    if callable(fv):
        try:
            tool_now = dict(fv(project, consumer) or {})
        except Exception:  # noqa: BLE001
            tool_now = {}
    keys = {k for e in entries for k in [*(e.get("limit_keys") or []), e.get("enable_key")] if k}
    own = [p for p in project.parameters.values()
           if p.owner_cid == consumer.cid and p.direction == "input" and p.key in keys]
    for dp in project.design_points:          # tüketicinin yayınlanmış ister değerleri DP'ye özgü olabilir
        per_dp[dp.name] = {**tool_now, **{p.key: dp.values.get(p.id, p.value) for p in own}}
    cat = dict((req.settings or {}).get("catalog") or {})
    cat[consumer.cid] = entries
    req.settings["catalog"] = cat
    recs = list((req.settings or {}).get("requirements") or [])
    filled = False
    if not recs and entries:
        base = per_dp.get(project.dp0().name, tool_now)
        for e in entries:
            r = tool_to_record(e, base)
            if r is None:
                continue
            r["id"] = next_id(recs)
            r["kaynak"] = f"{consumer.uid} {consumer.title or ''} varsayılanı".strip()
            recs.append(normalize(r))
        req.settings["requirements"] = recs
        filled = True
    for p in own:
        project._remove_parameter(p.id)
    sync_parameters(project, req)
    if filled:                                  # DP'ye özgü değerler (tüketicide farklıysa)
        by_q = {e["nicelik"]: e for e in entries}
        for r in records(req):
            e = by_q.get(r["nicelik"])
            if e is None:
                continue
            for dp in project.design_points[1:]:
                tr = tool_to_record(e, per_dp.get(dp.name, {}))
                if tr is None:
                    continue
                for s in slots(r):
                    for p in project.parameters.values():
                        if p.owner_cid == req.cid and p.key == param_key(r["id"], s) and tr.get(s) is not None:
                            dp.values[p.id] = tr[s]
    consumer.settings[MARK] = req.cid
    project._rebuild_derived_links()
    project._mark_changed(consumer)
    project.emit("parameters")
    project.emit("cell_changed", cell=req.uid, cid=req.cid)
    n = len(records(req))
    project.message(f"{consumer.uid} isterleri {req.uid} İsterler hücresinden alınıyor"
                    + (f" ({n} ister aracın mevcut değerleriyle dolduruldu)" if filled else f" ({n} ister)"))


def detach(project: "Project", consumer: "Cell", old_src: str = "") -> None:
    """İsterler bağı silindi: araç kendi ister girdilerini yeniden yayınlar (bugünkü davranış)."""
    consumer.settings.pop(MARK, None)
    eng = project._engine(consumer.engine_id)
    fn = getattr(eng, "requirements_detached", None) if eng is not None else None
    if callable(fn):
        try:
            fn(project, consumer)
        except Exception as exc:  # noqa: BLE001
            project.message(f"{consumer.uid}: ister parametreleri geri yayınlanamadı: {exc}", level="warning")
    project._mark_changed(consumer)
    project.message(f"{consumer.uid}: İsterler bağı kaldırıldı — isterler yeniden aracın kendi girdileri")


# --------------------------------------------------------------------------------------------- optimizasyon
def auto_constraints(project: "Project") -> list[dict]:
    """Her etkin ve ölçülen ister için kısıt: araç destekliyorsa ``<ister>_margin ≥ 0`` (tüketici çıktısı), değilse
    ölçülen değer ≤/≥ sınır. Eksik çıktı parametreleri yayınlanır. ``[{pid, op, value, req_id, name}]``."""
    out: dict[tuple[str, str], dict] = {}
    for req in requirement_cells(project):
        cons = consumers(project, req)
        if not cons:
            continue
        recs = [r for r in effective_records(project, req) if r["etkin"] and has_limits(r)]
        for c in cons:
            cat = catalog(req, c.cid)
            for r in recs:
                e = cat.get(r["nicelik"])
                if e is None:
                    continue
                if supports(e, r["tur"]) and e.get("margin_key"):
                    p = _ensure_output(project, c, e["margin_key"], f"İster payı — {e.get('label') or r['nicelik']}",
                                       e.get("unit") or r.get("birim") or "")
                    _add_con(out, p.id, ">=", 0.0, r["id"], p.name)
                else:
                    p = _ensure_output(project, c, r["nicelik"], e.get("label") or r["nicelik"],
                                       e.get("unit") or r.get("birim") or "")
                    if r["tur"] == "max":
                        _add_con(out, p.id, "<=", r["sinir"], r["id"], p.name)
                    elif r["tur"] == "min":
                        _add_con(out, p.id, ">=", r["sinir"], r["id"], p.name)
                    else:
                        _add_con(out, p.id, ">=", r["alt"], r["id"], p.name)
                        _add_con(out, p.id, "<=", r["ust"], r["id"], p.name)
    return list(out.values())


def _add_con(out: dict, pid: str, op: str, value: float, rid: str, name: str) -> None:
    k = (pid, op)
    if k in out:
        ids = out[k]["req_id"].split(", ")
        if rid not in ids:
            out[k]["req_id"] = ", ".join(ids + [rid])
        out[k]["value"] = min(out[k]["value"], value) if op == "<=" else max(out[k]["value"], value)
        return
    out[k] = {"pid": pid, "op": op, "value": float(value), "req_id": rid, "name": name}


def _ensure_output(project: "Project", cell: "Cell", key: str, name: str, unit: str):
    for p in project.parameters.values():
        if p.owner_cid == cell.cid and p.direction == "output" and p.key == key:
            return p
    with project.journal.suspended():
        p = project.expose_parameter(cell.cid, key, name, (cell.last_out_params or {}).get(key), unit=unit,
                                     direction="output")
    p.description = "İster kısıtı için yayınlandı"
    return p


def merge_constraints(user: list[dict], auto: list[dict]) -> list[dict]:
    """Kullanıcı kısıtları korunur; aynı (pid, işleç) otomatik kısıt kullanıcınınkine kimlik olarak eklenir."""
    out = [dict(c) for c in user]
    idx = {(c.get("pid"), c.get("op", "<=")): c for c in out}
    for a in auto:
        k = (a["pid"], a["op"])
        if k in idx:
            u = idx[k]
            if a.get("req_id"):
                ids = [x for x in str(u.get("req_id") or "").split(", ") if x]
                for x in a["req_id"].split(", "):
                    if x not in ids:
                        ids.append(x)
                u["req_id"] = ", ".join(ids)
            continue
        out.append(dict(a))
        idx[k] = out[-1]
    return out


# --------------------------------------------------------------------------------------------- dışa/içe aktarım
TABLE_FIELDS = ("id", "tanim", "nicelik", "tur", "sinir", "alt", "ust", "birim", "etkin", "kaynak", "gerekce", "not")


def export_csv(recs: list[dict], path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow([FIELD_TITLES[k] for k in TABLE_FIELDS])
        for r in recs:
            r = normalize(r)
            w.writerow([_cell_out(r.get(k), k) for k in TABLE_FIELDS])
    return p


def _cell_out(v: Any, k: str) -> str:
    if k == "etkin":
        return "evet" if v else "hayır"
    if v is None:
        return ""
    if isinstance(v, float):
        return repr(v) if not v.is_integer() else str(int(v)) if abs(v) < 1e15 else repr(v)
    return str(v)


def _header_map(header: list[str]) -> dict[int, str]:
    inv = {t.lower(): k for k, t in FIELD_TITLES.items()}
    inv.update({k: k for k in FIELD_TITLES})
    inv.update({"sınır": "sinir", "üst": "ust", "tanım": "tanim", "gerekçe": "gerekce", "tür": "tur"})
    out = {}
    for i, h in enumerate(header):
        k = inv.get(str(h or "").strip().lower())
        if k:
            out[i] = k
    return out


def _rows_to_records(rows: list[list[Any]]) -> list[dict]:
    if not rows:
        return []
    hm = _header_map([str(x) if x is not None else "" for x in rows[0]])
    if "nicelik" not in hm.values() and "id" not in hm.values():
        raise ValueError("Başlık satırı tanınmadı (Kimlik, Tanım, Nicelik, Tür, Sınır, Alt, Üst, ...)")
    out: list[dict] = []
    for row in rows[1:]:
        if not any(str(x).strip() for x in row if x is not None):
            continue
        rec = {hm[i]: v for i, v in enumerate(row) if i in hm}
        rec = normalize(rec)
        if not rec["id"]:
            rec["id"] = next_id(out)
        out.append(rec)
    return out


def import_csv(path: str | Path) -> list[dict]:
    text = Path(path).read_text(encoding="utf-8-sig")
    try:
        dialect = csv.Sniffer().sniff(text.splitlines()[0] if text else ";", delimiters=";,\t")
        delim = dialect.delimiter
    except csv.Error:
        delim = ";"
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    return _rows_to_records(rows)


def has_openpyxl() -> bool:
    try:
        import openpyxl  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def export_xlsx(recs: list[dict], path: str | Path) -> Path:
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "İsterler"
    ws.append([FIELD_TITLES[k] for k in TABLE_FIELDS])
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="FBE9D6")
    for r in recs:
        r = normalize(r)
        ws.append([("evet" if r["etkin"] else "hayır") if k == "etkin" else r.get(k) for k in TABLE_FIELDS])
    for col, w in zip("ABCDEFGHIJKL", (10, 30, 12, 8, 10, 10, 10, 8, 7, 34, 30, 20)):
        ws.column_dimensions[col].width = w
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    wb.save(p)
    return p


def import_xlsx(path: str | Path) -> list[dict]:
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb["İsterler"] if "İsterler" in wb.sheetnames else wb.active
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    wb.close()
    return _rows_to_records(rows)


# --------------------------------------------------------------------------------------------- uygunluk raporu
REPORT_COLS = (("id", "Kimlik"), ("tanim", "Tanım"), ("kaynak", "Kaynak"), ("gerekce", "Gerekçe"),
               ("sinir_txt", "Sınır"), ("value", "Değer"), ("margin", "Pay"), ("durum", "Durum"),
               ("cell", "Araç / hücre"), ("dp", "DP"), ("tarih", "Tarih"))


def report_rows(project: "Project", req: "Cell") -> list[dict]:
    """Uygunluk tablosu satırları: geçerli durum (DP0) + saklanan DP'lerin durumları."""
    outs = req.outputs or {}
    blocks: list[dict] = []
    if outs.get("status"):
        blocks.append(outs["status"])
    for name, st in (outs.get("by_dp") or {}).items():
        if any(d.name == name for d in project.design_points) and name != project.dp0().name:
            blocks.append(st)
    if not blocks:                      # hiç güncellenmemiş: kayıtlar ölçümsüz
        blocks.append(evaluate(project, req))
    rows = []
    for st in blocks:
        for r in st.get("rows", []):
            rr = dict(r)
            rr["sinir_txt"] = limit_text(r)
            rows.append(rr)
    return rows


def write_report(project: "Project", req: "Cell", out_dir: str | Path | None = None) -> tuple[Path, Path]:
    """İster–sonuç uygunluk tablosu: ``uygunluk.html`` ve ``uygunluk.csv`` (hücre dizininde ya da out_dir'de)."""
    d = Path(out_dir) if out_dir else project.cell_dir(req.cid, "dp0")
    d.mkdir(parents=True, exist_ok=True)
    rows = report_rows(project, req)
    cp = d / "uygunluk.csv"
    with open(cp, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow([t for _k, t in REPORT_COLS] + ["Nicelik", "Birim", "Tür"])
        for r in rows:
            w.writerow([_csv_val(r.get(k)) for k, _t in REPORT_COLS] + [r.get("nicelik", ""), r.get("birim", ""),
                                                                         r.get("tur", "")])
    hp = d / "uygunluk.html"
    e = html.escape
    st = (req.outputs or {}).get("status") or {}
    parts = ["<!DOCTYPE html><html lang='tr'><head><meta charset='utf-8'>",
             f"<title>Uygunluk raporu — {e(req.uid)} İsterler</title><style>",
             "body{font-family:Segoe UI,sans-serif;margin:24px;color:#222}table{border-collapse:collapse;font-size:12px}"
             "td,th{border:1px solid #ccc;padding:3px 6px;text-align:left;vertical-align:top}th{background:#fbe9d6}"
             "td.n{text-align:right}tr.ok td.d{background:#e6f4ea;color:#1e7b34;font-weight:600}"
             "tr.bad td.d{background:#fde7e1;color:#b3261e;font-weight:600}tr.na td.d{background:#f1f1f1;color:#777}"
             "h1{font-size:20px}</style></head><body>",
             f"<h1>İster–sonuç uygunluk raporu — {e(req.uid)} {e(req.title or 'İsterler')}</h1>",
             f"<p>Proje: <b>{e(project.name)}</b> · Oluşturma: "
             f"{e(datetime.datetime.now().isoformat(timespec='seconds'))} · Durum (DP0): "
             f"<b>{e(status_message(st) if st else 'güncellenmedi')}</b></p>",
             "<table><tr>" + "".join(f"<th>{e(t)}</th>" for _k, t in REPORT_COLS) + "</tr>"]
    for r in rows:
        cls = "ok" if r.get("ok") is True else ("bad" if r.get("ok") is False else "na")
        tds = []
        for k, _t in REPORT_COLS:
            v = r.get(k)
            txt = _fmt(v) if k in ("value", "margin") else ("" if v is None else str(v))
            if k == "value" and v is not None and r.get("birim"):
                txt += f" {r['birim']}"
            c = " class='n'" if k in ("value", "margin") else (" class='d'" if k == "durum" else "")
            tds.append(f"<td{c}>{e(txt)}</td>")
        parts.append(f"<tr class='{cls}'>" + "".join(tds) + "</tr>")
    parts.append("</table><p style='color:#666;font-size:11px'>✓ sağlanıyor (pay ≥ 0) · ✗ sağlanmıyor · — ölçülmedi"
                 " · Pay sınırla aynı birimde. MiHAD Workbench İsterler sistemi (docs/ISTERLER.md).</p></body></html>")
    hp.write_text("".join(parts), encoding="utf-8")
    return hp, cp


def _csv_val(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, float):
        return f"{v:.10g}"
    return str(v)


# --------------------------------------------------------------------------------------------- GUI kilit dosyası
def lock_payload(project: "Project", consumer: "Cell") -> dict | None:
    """Tasarım aracı arayüzüne (Swirler Designer ``--wb-requirements``) verilecek salt okunur isterler (§6)."""
    req = source_of(project, consumer)
    if req is None:
        return None
    tv = tool_values(project, req, consumer)
    return {"source": tv["source"], "values": tv["values"], "ids": tv["ids"], "cell": req.uid,
            "written_at": datetime.datetime.now().isoformat(timespec="seconds")}


def copy_records(recs: list[dict]) -> list[dict]:
    return copy.deepcopy([normalize(r) for r in recs])
