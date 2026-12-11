"""Swirler Tasarımı hücresi (Tasarım Araçları ▸ Swirler Designer) — sözleşme: docs/SWIRLER_ENTEGRASYON.md §5.

Bileşen: radyal–radyal swirler tasarım aracı (`bilesenler/swirler/`, PyQt5 + OCP). Workbench onunla yalnız komut
satırı köprüsü `tools/wb_bridge.py` üzerinden konuşur (JSON; çıkış 0 = tamam, 2 = tasarım hatası, 1 = beklenmeyen):

    python wb_bridge.py describe --out spec.json
    python wb_bridge.py build --params in.json [--set k=v ...] --out-dir DIR [--no-cad]
    python wb_bridge.py init --preset N --out params.json

Hücre belgesi projeye aittir: dp0 hücre dizinindeki `swirler.json` (araçın `save_json` biçimi). Ayarlardaki
`design` aynı parametrelerin kopyasıdır (yetkili kaynak; dosya yoksa ya da farklıysa ondan yazılır — böylece
Sistemi Çoğalt, geri al ve arşivden açma belgeyi kaybetmez). Yayınlanan parametreler (describe `publish:true`)
hücre eklenirken Parametre Kümesi'ne açılır; isterler "İster: " önekiyle. Güncelleme her tasarım noktasında kendi
dizininde `build` çalıştırır (`<dpN>/SWRL/swirler_design/build/`), DP değerleri `--set` ile verilir.

Geometri hücresi bu hücrenin `cfd_step` çıktısını olduğu gibi alır (`geometry_from_swirler`).
"""
from __future__ import annotations

import datetime
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from workbench.core.registry import CellType

from .base import (CellEngine, EngineContext, EngineError, EngineResult, check_cancel, fmt_num, guarded,
                   gui_python_exe, launch_gui, num, read_json_atomic, reset_dir, run_process, tool_setting,
                   write_json_atomic)

SCHEMA = "swirler-wb/1"
PARAMS_FORMAT = "radial-radial-swirler/1"
PARAMS_NAME = "swirler.json"                   # hücre belgesi (dp0 hücre dizini)
WB_STAMP = "swirler.wb_stamp.json"             # GUI "Workbench'e Kaydet" damgası (araç yazar)
EDIT_STAMP = ".swirler_edit_stamp.json"        # Workbench'in düzenleme başlangıcı kaydı
BUILD_DIR = "build"
REQ_PREFIX = "İster: "
MISSING_HINT = ("Swirler Designer bileşeni eksik ya da çalışmıyor. Workbench klasöründeki install_windows.bat "
                "dosyasını çalıştırın (requirements-swirler.txt: cadquery-ocp, PyQt5, vtk, matplotlib, numpy) ya da "
                "Seçenekler > Swirler Designer dizini / Python alanlarını düzeltin.")

_SPEC_CACHE: dict[tuple, dict] = {}
_SPEC_LOCK = threading.Lock()


def _now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="milliseconds")


def file_stamp(path) -> list | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return [int(st.st_mtime_ns), int(st.st_size)]


def read_design(path: str | os.PathLike) -> dict:
    """swirler.json ({"format","units","params"} ya da düz sözlük) -> parametre sözlüğü."""
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if isinstance(data, dict) and isinstance(data.get("params"), dict):
        return dict(data["params"])
    if isinstance(data, dict):
        return {k: v for k, v in data.items() if k not in ("format", "units", "meta")}
    raise ValueError(f"Swirler parametre dosyası değil: {path}")


def write_design(path: str | os.PathLike, params: dict, meta: dict | None = None) -> Path:
    data = {"format": PARAMS_FORMAT, "units": {"length": "mm", "angle": "deg"}, "params": dict(params)}
    if meta:
        data["meta"] = meta
    return write_json_atomic(path, data)


_FACE_RE = re.compile(r"ADVANCED_FACE\s*\(\s*'((?:[^']|'')*)'", re.S)


def step_face_names(path_or_text: str | os.PathLike) -> list[str]:
    """STEP'teki adlı yüzlerin (ADVANCED_FACE('ad', ...)) tekil adları, ilk görülme sırasıyla."""
    s = str(path_or_text)
    if "ISO-10303" not in s[:200] and os.path.isfile(s):
        s = Path(s).read_text(encoding="utf-8", errors="replace")
    out: list[str] = []
    for m in _FACE_RE.finditer(s):
        n = m.group(1).replace("''", "'").strip()
        if n and n not in out:
            out.append(n)
    return out


def venv_has_ocp(venv: Path) -> bool:
    """Sanal ortamda OCP (cadquery-ocp) paketi var mı (yorumlayıcıyı çalıştırmadan)?"""
    if (venv / "Lib" / "site-packages" / "OCP").is_dir():
        return True
    return any(venv.glob("lib/python*/site-packages/OCP"))


def has_ocp() -> bool:
    try:
        return importlib.util.find_spec("OCP") is not None
    except (ImportError, ValueError):
        return False


def _short(lines: list[str], n: int = 3) -> str:
    return " | ".join([l for l in lines if l.strip() and not l.startswith(">")][-n:])


# --------------------------------------------------------------------------------------------- motor
GUI_START_CHECK_S = 3.0   # arayüz bu sürede hata koduyla kapanırsa nedeni gösterilir


class SwirlerDesignEngine(CellEngine):
    engine_id = "swirler_design"
    cell_type = CellType.SWIRLER_DESIGN
    title = "Swirler Designer"
    input_types = ()
    #: düzenleme kaydedilince hücre "güncelleme gerekiyor" olur (otomatik build yapılmaz; Proje Güncelle)
    auto_update_after_edit = False
    #: araç açıkken her "Workbench'e Kaydet" de alınır (controller damgayı yoklar)
    live_collect = True
    #: collect_edit sonucundaki yalnız parametre eşitlemesi için olan anahtarlar (hücre ayarına yazılmaz)
    settings_exclude = ("param_values",)

    def __init__(self, settings=None):
        self.settings = settings

    # ------------------------------------------------------------------ yollar / yorumlayıcı
    def swirler_dir(self, settings) -> Path:
        return Path(tool_setting(settings, "swirler_dir"))

    def bridge(self, settings) -> Path:
        return self.swirler_dir(settings) / "tools" / "wb_bridge.py"

    def app_script(self, settings) -> Path:
        return self.swirler_dir(settings) / "app.py"

    def python_candidates(self, settings) -> list[tuple[str, bool]]:
        """(yorumlayıcı, OCP var mı) adayları, öncelik sırasıyla."""
        out: list[tuple[str, bool]] = []
        exe = sys.executable or "python"
        out.append((_console_python(exe), has_ocp()))
        venvs = [self.swirler_dir(settings) / ".venv"]
        try:
            from workbench.core.settings import _LEGACY_DEFAULT
            src = Path(_LEGACY_DEFAULT["swirler_dir"])
            venvs += [src / ".venv", src.parent.parent.parent / "CADDesign" / ".venv"]
        except Exception:  # noqa: BLE001
            pass
        venvs.append(Path.home() / "Downloads" / "designLoop" / "components" / "cad" / ".venv")
        seen = set()
        for d in venvs:
            for cand in (d / "Scripts" / "python.exe", d / "bin" / "python"):
                k = str(cand).casefold()
                if k in seen or not cand.is_file():
                    continue
                seen.add(k)
                out.append((str(cand), venv_has_ocp(d)))
        return out

    def python(self, settings) -> str:
        """cadquery-ocp içeren Python: Seçenekler (swirler_python) > Workbench ortamı (OCP varsa) >
        <swirler_dir>/.venv > designLoop\\components\\cad\\.venv (OCP varsa) > Workbench ortamı (OCP'siz;
        köprü 'bileşen eksik' hatasını kendisi verir)."""
        p = tool_setting(settings, "swirler_python")
        if p and p not in ("python", "pythonw"):
            return p
        cands = self.python_candidates(settings)
        for exe, ok in cands:
            if ok:
                return exe
        d = self.swirler_dir(settings) / ".venv"
        for cand in (d / "Scripts" / "python.exe", d / "bin" / "python"):
            if cand.is_file():
                return str(cand)
        return cands[0][0]

    def python_ok(self, settings) -> bool:
        p = tool_setting(settings, "swirler_python")
        if p and p not in ("python", "pythonw"):
            return True
        return any(ok for _, ok in self.python_candidates(settings))

    def gui_python(self, settings) -> str:
        return gui_python_exe(self.python(settings))

    def _env(self, settings) -> dict:
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        env.pop("QT_API", None)
        return env

    # ------------------------------------------------------------------ köprü (FakeSwirlerDesign bunları ezer)
    def backend_describe(self, settings, log=None) -> dict:
        br = self.bridge(settings)
        if not br.is_file():
            raise EngineError(f"Swirler köprüsü bulunamadı: {br}. {MISSING_HINT}")
        with tempfile.TemporaryDirectory(prefix="mtagwb_swr_") as td:
            out = Path(td) / "spec.json"
            lines: list[str] = []
            rc = run_process([self.python(settings), br, "describe", "--out", out], cwd=br.parent.parent,
                             env=self._env(settings), log=(log or (lambda s: None)), capture=lines, timeout=120,
                             echo=False)
            data = read_json_atomic(out, retries=1)
        if rc != 0 or not isinstance(data, dict):
            raise EngineError(f"Swirler Designer parametre listesi alınamadı (describe, kod {rc}): "
                              f"{_short(lines) or 'çıktı yok'}. {MISSING_HINT}")
        return data

    def backend_init(self, settings, preset: int, out: Path, log=None) -> None:
        br = self.bridge(settings)
        if not br.is_file():
            raise EngineError(f"Swirler köprüsü bulunamadı: {br}. {MISSING_HINT}")
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        lines: list[str] = []
        rc = run_process([self.python(settings), br, "init", "--preset", str(int(preset)), "--out", out],
                         cwd=br.parent.parent, env=self._env(settings), log=(log or (lambda s: None)), capture=lines,
                         timeout=120, echo=False)
        if rc != 0 or not out.is_file():
            raise EngineError(f"Swirler ön ayarı yazılamadı (init, kod {rc}): {_short(lines) or 'çıktı yok'}. "
                              f"{MISSING_HINT}")

    def backend_build(self, ctx: EngineContext, params_file: Path, sets: dict, out_dir: Path,
                      no_cad: bool = False) -> tuple[int, dict | None]:
        st = ctx.settings
        br = self.bridge(st)
        if not br.is_file():
            raise EngineError(f"Swirler köprüsü bulunamadı: {br}. {MISSING_HINT}")
        cmd = [self.python(st), br, "build", "--params", params_file]
        for k, v in sets.items():
            cmd += ["--set", f"{k}={fmt_num(v)}"]
        cmd += ["--out-dir", out_dir]
        if no_cad:
            cmd.append("--no-cad")
        lines: list[str] = []
        timeout = num((ctx.cell.settings or {}).get("timeout"), 900.0)
        rc = run_process(cmd, cwd=br.parent.parent, env=self._env(st), log=ctx.log, cancel=ctx.cancel,
                         capture=lines, timeout=timeout, log_file=out_dir / "wb_bridge.log")
        check_cancel(ctx)
        res = read_json_atomic(out_dir / "results.json", retries=2)
        if not isinstance(res, dict):
            if rc not in (0, 2):
                raise EngineError(f"Swirler köprüsü başarısız (kod {rc}): {_short(lines) or 'çıktı yok'}. "
                                  f"Günlük: {out_dir / 'wb_bridge.log'}")
            res = None
        return rc, res

    # ------------------------------------------------------------------ describe (önbellekli)
    def _settings(self, ctx_or_settings=None):
        s = getattr(ctx_or_settings, "settings", ctx_or_settings)
        if s is None:
            s = self.settings
        if s is None:
            from workbench.core.settings import WorkbenchSettings
            s = WorkbenchSettings.load()
        return s

    def _cache_key(self, settings) -> tuple:
        br = self.bridge(settings)
        stamps = tuple(file_stamp(p) and tuple(file_stamp(p)) for p in
                       (br, self.swirler_dir(settings) / "swirler" / "params.py"))
        return (type(self).__name__, str(br), self.python(settings), stamps)

    def spec(self, settings=None, log=None) -> dict:
        """describe sonucu (bellekte ve diskte önbellekli; köprü/params.py değişince yenilenir)."""
        settings = self._settings(settings)
        key = self._cache_key(settings)
        with _SPEC_LOCK:
            if key in _SPEC_CACHE:
                return _SPEC_CACHE[key]
        disk = Path(tempfile.gettempdir()) / "mtagwb_cache" / (
            "swirler_spec_" + hashlib.sha1(repr(key).encode("utf-8")).hexdigest()[:16] + ".json")
        data = None
        if all(key[3]) and type(self) is SwirlerDesignEngine:
            data = read_json_atomic(disk, retries=1)
        if not isinstance(data, dict) or not isinstance(data.get("params"), list):
            data = self.backend_describe(settings, log)
            if not isinstance(data.get("params"), list):
                raise EngineError("Swirler köprüsü geçersiz parametre listesi döndürdü (describe: 'params' yok).")
            if all(key[3]) and type(self) is SwirlerDesignEngine:
                try:
                    write_json_atomic(disk, data)
                except OSError:
                    pass
        with _SPEC_LOCK:
            _SPEC_CACHE[key] = data
        return data

    # ------------------------------------------------------------------ belge
    def doc_dir(self, ctx) -> Path:
        prj = getattr(ctx, "project", None)
        if prj is not None and hasattr(prj, "cell_dir"):
            try:
                return prj.cell_dir(ctx.cell.cid, "dp0")
            except Exception:  # noqa: BLE001
                pass
        return Path(ctx.workdir)

    def params_path(self, ctx) -> Path:
        return self.doc_dir(ctx) / PARAMS_NAME

    def editing(self, ctx) -> bool:
        return (self.doc_dir(ctx) / EDIT_STAMP).is_file()

    def ensure_params(self, ctx) -> Path:
        """Hücre belgesi: yoksa ayarlardaki `design`'dan ya da ön ayardan yazılır; ayar `design` dosyadan farklıysa
        (Özellikler'de düzenlendi, geri alındı ...) ve araç açık değilse dosya ayardan yenilenir."""
        pf = self.params_path(ctx)
        st = ctx.cell.settings or {}
        design = st.get("design")
        if pf.is_file():
            if isinstance(design, dict) and design and not self.editing(ctx):
                try:
                    cur = read_design(pf)
                except (OSError, ValueError):
                    cur = None
                if cur != design:
                    write_design(pf, design, {"source": "MiHAD Workbench"})
            return pf
        if isinstance(design, dict) and design:
            return write_design(pf, design, {"source": "MiHAD Workbench"})
        self.backend_init(self._settings(ctx), int(num(st.get("preset"), 0) or 0), pf, getattr(ctx, "log", None))
        return pf

    def current_design(self, ctx) -> dict:
        st = ctx.cell.settings or {}
        pf = self.params_path(ctx)
        if pf.is_file():
            try:
                return read_design(pf)
            except (OSError, ValueError):
                pass
        return dict(st.get("design") or {})

    # ------------------------------------------------------------------ hücre oluşturma kancası (Project.add_system)
    def _bare_ctx(self, project, cell, settings) -> EngineContext:
        return EngineContext(project=project, cell=cell, workdir=project.cell_dir(cell.cid, "dp0"), inputs=[],
                             params={}, log=lambda s: None, cancel=threading.Event(), settings=settings)

    def init_cell(self, project, cell) -> None:
        """Yeni Swirler Tasarımı hücresi: swirler.json (ön ayar 0) + varsayılan parametre yayını."""
        settings = self._settings(getattr(project, "settings", None))
        ctx = self._bare_ctx(project, cell, settings)
        cell.settings.setdefault("preset", 0)
        pf = self.ensure_params(ctx)
        cell.settings["design"] = read_design(pf)
        cell.settings["params_file"] = PARAMS_NAME
        self.publish_defaults(project, cell, settings)

    def param_records(self, spec: dict, design: dict) -> list[dict]:
        out = []
        params = spec.get("params", []) or []
        counts: dict = {}
        for p in params:
            counts[p.get("label") or p.get("key")] = counts.get(p.get("label") or p.get("key"), 0) + 1
        for p in params:
            key = p.get("key")
            if not key:
                continue
            req = bool(p.get("requirement"))
            label = p.get("label") or key
            if counts.get(label, 0) > 1 and p.get("group"):      # aynı etiket farklı gruplarda: "Primer — ..."
                label = f"{_short_group(p['group'])} — {label}"
            out.append({"key": key, "name": (REQ_PREFIX + label) if req else label,
                        "value": design.get(key, p.get("default")), "unit": p.get("unit") or "",
                        "direction": "input", "publish": bool(p.get("publish")), "requirement": req,
                        "group": p.get("group", ""), "kind": p.get("kind", "float"), "min": p.get("min"),
                        "max": p.get("max"), "choices": p.get("choices"),
                        "description": (f"İster ({p.get('group') or 'İsterler'}): {label}" if req else
                                        f"{p.get('group') or 'Swirler'}: {label}")})
        return out

    def output_records(self, spec: dict, last: dict | None = None) -> list[dict]:
        last = last or {}
        out, seen = [], set()
        for o in spec.get("outputs", []) or []:
            key = o.get("key")
            if not key:
                continue
            seen.add(key)
            out.append({"key": key, "name": o.get("label") or key, "value": last.get(key), "unit": o.get("unit") or "",
                        "direction": "output", "publish": bool(o.get("publish")),
                        "description": "Swirler sonucu: " + (o.get("label") or key)})
        for k, v in last.items():          # isterlerden türetilen pay / sağlandı çıktıları
            if k not in seen and isinstance(v, (int, float)):
                out.append({"key": k, "name": k, "value": v, "unit": "", "direction": "output", "publish": False,
                            "description": "Swirler sonucu"})
        return out

    def publish_defaults(self, project, cell, settings=None) -> list:
        """describe `publish:true` girdi/çıktıları Parametre Kümesi'ne aç (zaten açık olanlar atlanır)."""
        spec = self.spec(settings)
        ctx = self._bare_ctx(project, cell, self._settings(settings))
        design = self.current_design(ctx)
        made = []
        have = {(p.key, p.direction) for p in project.parameters.values() if p.owner_cid == cell.cid}
        locked = requirements_attached(project, cell)
        for rec in self.param_records(spec, design) + self.output_records(spec, cell.last_out_params):
            if not rec["publish"] or (rec["key"], rec["direction"]) in have:
                continue
            if locked and rec.get("requirement"):     # isterler İsterler hücresinden gelir (docs/ISTERLER.md §3)
                continue
            v = rec["value"]
            if isinstance(v, bool):
                v = float(v)
            par = project.expose_parameter(cell.cid, rec["key"], rec["name"], v, unit=rec["unit"],
                                           direction=rec["direction"])
            par.description = rec["description"]
            made.append(par)
        if made:
            project.emit("parameters")
        return made

    # ------------------------------------------------------------------ İsterler (docs/ISTERLER.md)
    def requirement_catalog(self, project, cell) -> list[dict]:
        """describe ``requirements`` listesinden (§6) ister kataloğu; liste yoksa ister parametrelerinden türetilir."""
        from workbench.core import requirements as rq
        spec = self.spec(getattr(project, "settings", None))
        lst = spec.get("requirements")
        out = []
        if isinstance(lst, list) and lst:
            for r in lst:
                e = rq.entry_from_describe(r) if isinstance(r, dict) else None
                if e is not None:
                    out.append(e)
            return out
        return derive_catalog(spec)

    def requirement_values(self, project, cell) -> dict:
        """Aracın şu anki ister anahtar değerleri: belge + DP0'daki yayınlanmış girdiler."""
        ctx = self._bare_ctx(project, cell, self._settings(getattr(project, "settings", None)))
        vals = dict(self.current_design(ctx))
        if not vals:
            vals = {p["key"]: p.get("default") for p in self.spec(ctx.settings).get("params", []) or []}
        dp0 = project.dp0().values
        for p in project.parameters.values():
            if p.owner_cid == cell.cid and p.direction == "input":
                vals[p.key] = dp0.get(p.id, p.value)
        return vals

    def requirements_detached(self, project, cell) -> None:
        """İsterler bağı silindi: ister girdileri yeniden yayınlanır (değerler araç belgesinden)."""
        self.publish_defaults(project, cell, getattr(project, "settings", None))

    def _req_sets(self, ctx) -> dict:
        """Bağlı İsterler hücresinin bu DP için verdiği araç anahtar değerleri (``--set req_*=``, ``req_*_on=``)."""
        from workbench.core import requirements as rq
        prj = getattr(ctx, "project", None)
        req = None
        for c in getattr(ctx, "inputs", None) or []:
            if getattr(c, "type", None) == CellType.REQUIREMENTS:
                req = c
        if req is None or prj is None:
            return {}
        tv = ((req.outputs or {}).get("tool_values") or {}).get(ctx.cell.cid)
        if not isinstance(tv, dict):
            tv = rq.tool_values(prj, req, ctx.cell)
        return dict(tv.get("values") or {})

    def requirement_keys(self, settings=None) -> set:
        try:
            spec = self.spec(settings)
        except Exception:  # noqa: BLE001
            return set()
        return {p["key"] for p in spec.get("params", []) or [] if p.get("requirement")}

    # ------------------------------------------------------------------ sözleşme
    def accepts(self, src) -> bool:
        # yalnız İsterler hücresinden ister akışı (docs/ISTERLER.md §1); veri girdisi yok
        return getattr(src, "type", None) == CellType.REQUIREMENTS

    def validate(self, ctx) -> list[str]:
        st = ctx.cell.settings or {}
        if self.params_path(ctx).is_file() or st.get("design"):
            if type(self) is SwirlerDesignEngine and not self.bridge(self._settings(ctx)).is_file():
                return [f"Swirler köprüsü bulunamadı: {self.bridge(self._settings(ctx))}. {MISSING_HINT}"]
            return []
        if type(self) is SwirlerDesignEngine and not self.bridge(self._settings(ctx)).is_file():
            return [f"Swirler Designer bileşeni bulunamadı: {self.swirler_dir(self._settings(ctx))}. {MISSING_HINT}"]
        return []

    def available_parameters(self, ctx) -> list[dict]:
        spec = self.spec(ctx.settings, ctx.log)
        design = self.current_design(ctx)
        recs = self.param_records(spec, design) + self.output_records(spec, ctx.cell.last_out_params)
        if requirements_attached(ctx.project, ctx.cell):
            recs = [r for r in recs if not r.get("requirement")]   # isterler İsterler hücresinde
        for r in recs:          # isterler listenin başında (Parametreleri Yönet penceresinde kolay bulunur)
            r["exposed"] = r["publish"]
        recs.sort(key=lambda r: (r["direction"] != "input", not r.get("requirement"), not r["publish"]))
        return recs

    @guarded
    def update(self, ctx) -> EngineResult:
        st = ctx.cell.settings or {}
        pf = self.ensure_params(ctx)
        check_cancel(ctx)
        out_dir = reset_dir(Path(ctx.workdir) / BUILD_DIR)
        sets = {k: v for k, v in (ctx.params or {}).items() if v is not None}
        req_sets = self._req_sets(ctx)
        if req_sets:
            rk = self.requirement_keys(ctx.settings)
            sets = {k: v for k, v in sets.items() if k not in rk}
            sets.update(req_sets)
        no_cad = bool(st.get("no_cad"))
        ctx.log(f"Swirler build: {pf.name}{' (yalnız hesap, CAD yok)' if no_cad else ''}; "
                f"{len(sets)} parametre Workbench'ten"
                + (f" ({len(req_sets)} ister anahtarı İsterler hücresinden)" if req_sets else ""))
        rc, res = self.backend_build(ctx, pf, sets, out_dir, no_cad)
        check_cancel(ctx)
        if res is None:
            raise EngineError(f"Swirler köprüsü sonuç dosyası yazmadı (kod {rc}): {out_dir / 'results.json'}")
        errors = [str(e) for e in res.get("errors") or []]
        warnings = [str(w) for w in res.get("warnings") or []]
        reqs = res.get("requirements") or {}
        summary = {"ok": bool(res.get("ok")), "errors": errors, "warnings": warnings,
                   "infos": [str(i) for i in res.get("infos") or []], "requirements": reqs,
                   "elapsed_s": res.get("elapsed_s"), "built_at": _now_iso()}
        if not res.get("ok") or rc == 2:
            write_json_atomic(out_dir / "wb_summary.json", summary)
            first = errors[0] if errors else f"köprü çıkış kodu {rc}"
            for e in errors:
                ctx.log("HATA: " + e)
            return EngineResult(False, outputs={"summary": summary, "results": str(out_dir / "results.json")},
                                message=f"Geometrik tasarım hatası: {first}" + (
                                    f" (+{len(errors) - 1} hata daha)" if len(errors) > 1 else ""))
        files = res.get("files") or {}

        def f(k, dflt):
            name = files.get(k) or dflt
            p = Path(name) if os.path.isabs(str(name)) else out_dir / str(name)
            return str(p) if p.exists() else ""

        cfd = f("cfd_step", "swirler_cfd.step")
        if not cfd and not no_cad:
            raise EngineError(f"Swirler köprüsü CFD STEP'ini üretmedi: {out_dir / 'swirler_cfd.step'}")
        out_params: dict = {}
        for k, o in (res.get("outputs") or {}).items():
            v = o.get("value") if isinstance(o, dict) else o
            if isinstance(v, bool):
                v = float(v)
            if isinstance(v, (int, float, str)) and v is not None:
                out_params[k] = v
        bad = []
        for k, r in reqs.items():
            if not isinstance(r, dict):
                continue
            if r.get("enabled") is False:
                continue
            mk = r.get("margin_key") or f"{k}_margin"
            if r.get("margin") is not None and mk not in out_params and isinstance(r.get("margin"), (int, float)):
                out_params[mk] = float(r["margin"])
            vk = r.get("value_key") or f"{k}_value"
            if vk not in out_params and isinstance(r.get("value"), (int, float)):
                out_params[vk] = float(r["value"])
            if f"{k}_ok" not in out_params:
                out_params[f"{k}_ok"] = 1.0 if r.get("ok", True) is not False else 0.0
            if r.get("ok") is False:
                lim = r.get("limit")
                bad.append(f"{r.get('label') or k} = {model_fmt(r.get('value'))} (sınır {model_fmt(lim)})")
        for w in warnings:
            ctx.log("UYARI: " + w)
        for b in bad:
            ctx.log("UYARI: ister sağlanmadı: " + b)
        vols = res.get("volumes") or {}
        vol = None
        for vk in ("fluid_cfd", "V_cfd", "V_fluid"):
            vol = num(vols.get(vk), None)
            if vol is not None:
                break
        metrics = {k: v for k, v in out_params.items() if isinstance(v, (int, float))}
        if vol is not None:
            metrics["volume_mm3"] = vol
        metrics["n_requirements_failed"] = float(len(bad))
        summary["requirements_failed"] = bad
        write_json_atomic(out_dir / "wb_summary.json", summary)
        outputs = {"cfd_step": cfd, "hardware_step": f("hardware_step", "swirler_hardware.step"),
                   "params": f("params", "params.json"), "results": str(out_dir / "results.json"),
                   "swirler_json": str(pf), "summary": summary, "metrics": metrics, "volumes": vols}
        msg = "Swirler üretildi" if cfd else "Swirler hesaplandı (CAD yok)"
        if bad:
            msg += f"; UYARI: {len(bad)} ister sağlanmadı: " + "; ".join(bad[:3])
        elif reqs:
            msg += f"; {len(reqs)} isterin tümü sağlandı"
        if warnings:
            msg += f"; {len(warnings)} tasarım uyarısı"
        return EngineResult(True, outputs=outputs, out_params=out_params, message=msg)

    # ------------------------------------------------------------------ düzenle (GUI wb-save kipi, §4)
    def stamp_record(self, ctx) -> dict:
        pf = self.params_path(ctx)
        wb = read_json_atomic(pf.with_name(WB_STAMP), retries=1)
        return {"file": file_stamp(pf), "wb": wb if isinstance(wb, dict) else None}

    def edit(self, ctx):
        settings = self._settings(ctx)
        app = self.app_script(settings)
        if not app.is_file():
            raise EngineError(f"Swirler Designer arayüzü bulunamadı: {app}. {MISSING_HINT}")
        pf = self.ensure_params(ctx)
        # Parametre Kümesi'ndeki (DP0) yayınlanan değerler belgeye: araç güncel tasarımla açılır
        if ctx.params:
            try:
                design = read_design(pf)
                changed = False
                for k, v in ctx.params.items():
                    if v is None:
                        continue
                    old = design.get(k)
                    if isinstance(old, bool):
                        v = bool(num(v, v))
                    elif isinstance(old, int) and num(v) is not None:
                        v = int(round(num(v)))
                    a, b = num(old), num(v)
                    if (a is not None and b is not None and abs(a - b) <= 1e-12 * max(1.0, abs(a))) or old == v:
                        continue
                    design[k] = v
                    changed = True
                if changed:
                    write_design(pf, design, {"source": "MiHAD Workbench"})
            except (OSError, ValueError) as exc:
                ctx.log(f"UYARI: belge güncellenemedi: {exc}")
        write_json_atomic(pf.with_name(EDIT_STAMP), self.stamp_record(ctx))
        env = self._env(settings)
        env["SWIRLER_WB_SAVE"] = str(pf)
        env["SWIRLER_WB_CELL"] = str(getattr(ctx.cell, "uid", ""))
        cmd = [self.gui_python(settings), str(app), "--params", str(pf), "--wb-save", str(pf)]
        lock = self.write_requirements_lock(ctx)
        if lock is not None:
            env["SWIRLER_WB_REQUIREMENTS"] = str(lock)
            cmd += ["--wb-requirements", str(lock)]
        else:
            env.pop("SWIRLER_WB_REQUIREMENTS", None)
        if getattr(ctx.cell, "uid", ""):
            sysname = ""
            try:
                sysname = ctx.project.owner_system(ctx.cell).title
            except Exception:  # noqa: BLE001
                pass
            cmd += ["--wb-cell", f"{ctx.cell.uid} {sysname}".strip()]
        if not self.python_ok(settings):
            raise EngineError("Swirler Designer açılamadı: cadquery-ocp (OpenCASCADE) kurulu bir Python bulunamadı. "
                              "install_windows.bat'ı çalıştırın ya da Araçlar ▸ Seçenekler'de 'swirler_python' "
                              "olarak OCP kurulu bir python.exe seçin.")
        ctx.log("> " + " ".join(cmd))
        logf = pf.with_name("swirler_gui.log")
        proc = launch_gui(cmd, env=env, cwd=app.parent, log_path=logf)
        try:
            rc = proc.wait(timeout=GUI_START_CHECK_S)
        except subprocess.TimeoutExpired:
            return proc                                        # açıldı, çalışıyor
        except AttributeError:
            return proc
        if rc not in (0, None):
            tail = ""
            try:
                tail = " | ".join([l.strip() for l in logf.read_text(encoding="utf-8", errors="replace").splitlines()
                                   if l.strip()][-4:])
            except OSError:
                pass
            raise EngineError(f"Swirler Designer başlatılamadı (çıkış kodu {rc}): {tail or 'çıktı yok'} "
                              f"— ayrıntı: {logf}")
        return proc                                        # açıldı, çalışıyor
        if rc != 0:
            tail = ""
            try:
                tail = " | ".join([l.strip() for l in logf.read_text(encoding="utf-8", errors="replace").splitlines()
                                   if l.strip()][-4:])
            except OSError:
                pass
            raise EngineError(f"Swirler Designer başlatılamadı (çıkış kodu {rc}): {tail or 'çıktı yok'} "
                              f"— ayrıntı: {logf}")
        return proc

    def write_requirements_lock(self, ctx) -> Path | None:
        """İsterler bağlıysa hücre dizinine ``wb_requirements.json`` (§6 kilit dosyası) yaz; değilse eskisini sil."""
        from workbench.core import requirements as rq
        lock = self.doc_dir(ctx) / rq.LOCK_FILE
        prj = getattr(ctx, "project", None)
        payload = rq.lock_payload(prj, ctx.cell) if prj is not None else None
        if payload is None:
            lock.unlink(missing_ok=True)
            return None
        write_json_atomic(lock, payload)
        return lock

    def edit_changed(self, ctx) -> bool:
        """Araç açıkken: 'Workbench'e Kaydet' ile belge/damga değişti mi?"""
        rec = read_json_atomic(self.params_path(ctx).with_name(EDIT_STAMP), retries=1)
        return isinstance(rec, dict) and rec != self.stamp_record(ctx)

    def collect_edit(self, ctx):
        """Damga değiştiyse yeni ayarlar ({design, param_values, saved_at}); değişmediyse None."""
        pf = self.params_path(ctx)
        sp = pf.with_name(EDIT_STAMP)
        rec = read_json_atomic(sp, retries=1)
        cur = self.stamp_record(ctx)
        if isinstance(rec, dict) and rec == cur:
            return None
        if sp.is_file():
            write_json_atomic(sp, cur)          # araç açık kalabilir: sonraki kayıt yeni damgaya göre
        try:
            design = read_design(pf)
        except (OSError, ValueError) as exc:
            ctx.log(f"UYARI: kaydedilen swirler belgesi okunamadı: {pf} ({exc})")
            return None
        if design == (ctx.cell.settings or {}).get("design") and rec is not None and rec.get("file") == cur["file"]:
            return None
        if self._requirements_locked(ctx, pf):
            # isterler Workbench İsterler hücresinde: kaydedilen JSON'daki req_* değerleri yok sayılır (§6)
            old = dict((ctx.cell.settings or {}).get("design") or {})
            for k in self.requirement_keys(ctx.settings):
                if k in old:
                    design[k] = old[k]
                else:
                    design.pop(k, None)
        values = {k: (float(v) if isinstance(v, bool) else v) for k, v in design.items()
                  if isinstance(v, (int, float, str, bool))}
        when = ((cur.get("wb") or {}).get("saved_at")) or _now_iso()
        return {"design": design, "param_values": values, "saved_at": str(when)}

    def _requirements_locked(self, ctx, pf: Path) -> bool:
        if requirements_attached(getattr(ctx, "project", None), ctx.cell):
            return True
        try:
            meta = json.loads(Path(pf).read_text(encoding="utf-8-sig")).get("meta") or {}
        except (OSError, ValueError, AttributeError):
            return False
        return bool(meta.get("requirements_locked") or (meta.get("workbench") or {}).get("requirements_locked"))

    def end_edit(self, ctx) -> None:
        self.params_path(ctx).with_name(EDIT_STAMP).unlink(missing_ok=True)

    # ------------------------------------------------------------------ ön ayar
    def apply_preset(self, ctx, preset: int) -> dict:
        """Ön ayardan yeni belge yaz; yeni ayarları döndür (çağıran set_cell_settings + parametre eşitleme yapar)."""
        pf = self.params_path(ctx)
        tmp = pf.with_name("swirler_preset.json")
        self.backend_init(self._settings(ctx), int(preset), tmp, getattr(ctx, "log", None))
        design = read_design(tmp)
        tmp.unlink(missing_ok=True)
        write_design(pf, design, {"source": f"ön ayar {int(preset)}"})
        values = {k: (float(v) if isinstance(v, bool) else v) for k, v in design.items()
                  if isinstance(v, (int, float, str, bool))}
        return {"preset": int(preset), "design": design, "param_values": values, "saved_at": _now_iso()}

    def preset_names(self, settings=None) -> list[str]:
        try:
            names = self.spec(settings).get("presets") or []
        except Exception:  # noqa: BLE001
            names = []
        out = []
        for i, n in enumerate(names):
            out.append(str(n[1] if isinstance(n, (list, tuple)) and len(n) > 1 else n))
        return out or [f"Ön ayar {i}" for i in range(5)]

    # ------------------------------------------------------------------ özet (Özellikler paneli)
    @staticmethod
    def build_summary(cell) -> dict:
        return dict((cell.outputs or {}).get("summary") or {})


def requirements_attached(project, cell) -> bool:
    """Hücre bir İsterler hücresinden besleniyor mu (isterleri oradan alır)?"""
    if project is None or cell is None:
        return False
    try:
        if any(getattr(c, "type", None) == CellType.REQUIREMENTS for c in project.inputs(cell)):
            return True
    except Exception:  # noqa: BLE001
        pass
    return False


def derive_catalog(spec: dict) -> list[dict]:
    """describe'da ``requirements`` listesi yoksa: ``requirement_flags`` (bayrak → sınır anahtarları) ya da
    ``requirement:true`` parametrelerden katalog (ölçülen değer anahtarı ``<ister>_value``)."""
    params = {p["key"]: p for p in spec.get("params", []) or [] if p.get("key")}
    flags = spec.get("requirement_flags") or {}
    if not flags:
        reqs = [k for k, p in params.items() if p.get("requirement") and p.get("kind") != "bool"]
        groups: dict[str, list[str]] = {}
        for k in reqs:
            base = k
            for suf in ("_min", "_max", "_tol"):
                if k.endswith(suf) and k[: -len(suf)] != "req":
                    base = k[: -len(suf)]
            groups.setdefault(base, []).append(k)
        for base, ks in groups.items():
            ks.sort(key=lambda x: (x.endswith("_tol"), x.endswith("_max")))
            flags[base + "_on"] = ks
    out = []
    for flag, lks in flags.items():
        rkey = flag[:-3] if flag.endswith("_on") else flag
        lks = list(lks)
        if len(lks) <= 1:
            kind, fmt = ("min" if "_min" in lks[0] else "max"), "single"
        else:
            kind, fmt = "aralik", ("tolerance" if lks[-1].endswith("_tol") else "bounds")
        lab = (params.get(lks[0]) or {}).get("label") or rkey
        out.append({"nicelik": f"{rkey}_value", "label": str(lab).rstrip(" ≤≥"), "unit":
                    (params.get(lks[0]) or {}).get("unit") or "", "kind": kind, "rkey": rkey, "format": fmt,
                    "limit_keys": lks, "enable_key": flag if flag in params else "",
                    "margin_key": f"{rkey}_margin", "ok_key": f"{rkey}_ok"})
    return out


def _short_group(g: str) -> str:
    """'Primer swirler' -> 'Primer'; 'Sekonder swirler (kanat)' -> 'Sekonder' (anlaşılır parametre adı için)."""
    w = str(g).replace("(", " ").split()
    return w[0] if w else str(g)


def model_fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:.6g}"
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(model_fmt(x) for x in v) + "]"
    return "" if v is None else str(v)


def _console_python(exe: str) -> str:
    p = Path(exe)
    if p.name.lower() == "pythonw.exe" and (p.parent / "python.exe").is_file():
        return str(p.parent / "python.exe")
    return str(p)


# --------------------------------------------------------------------------------------------- Geometri geçişi
def swirler_source(ctx):
    """Geometri hücresinin üst akışındaki (doğrudan girdi) Swirler Tasarımı hücresi; yoksa None."""
    for c in reversed(list(getattr(ctx, "inputs", None) or [])):
        if getattr(c, "type", None) == CellType.SWIRLER_DESIGN:
            return c
    return None


GEOM_METRICS = (("volume_mm3", "Hacim", "mm^3"), ("n_named_selections", "Adlandırılmış seçim sayısı", ""))
EXPECTED_PATCHES = ("inlet", "outlet")


def geometry_validate(ctx, src) -> list[str]:
    step = (src.outputs or {}).get("cfd_step") or ""
    if not step:
        return [f"{src.uid} Swirler Tasarımı hücresinde CFD STEP'i yok (önce Swirler hücresini güncelleyin; "
                "'no_cad' ayarı açıksa kapatın)."]
    if not os.path.isfile(step):
        return [f"Swirler CFD STEP dosyası yok: {step}"]
    return []


def geometry_from_swirler(ctx, src) -> EngineResult:
    """Geometri hücresi: Swirler'in CFD akış alanı STEP'ini olduğu gibi al; isimli seçimler = STEP yüz adları."""
    up = src.outputs or {}
    step = up.get("cfd_step") or ""
    if not step or not os.path.isfile(step):
        raise EngineError(geometry_validate(ctx, src)[0] if geometry_validate(ctx, src) else "Swirler STEP'i yok")
    wd = Path(ctx.workdir)
    wd.mkdir(parents=True, exist_ok=True)
    dst = wd / "geometry.step"
    shutil.copyfile(step, dst)
    names = step_face_names(dst)
    sels = [{"name": n, "kind": "face", "status": "Ok"} for n in names]
    if not names:
        ctx.log("UYARI: Swirler STEP'inde adlı yüz yok; ağda yamalar adlandırılamaz.")
    missing = [n for n in EXPECTED_PATCHES if not any(x == n or x.startswith(n + "_") for x in names)]
    if names and missing:
        ctx.log("UYARI: STEP'te beklenen yama adları yok: " + ", ".join(missing))
    um = up.get("metrics") or {}
    metrics: dict = {"n_named_selections": float(len(names))}
    if um.get("volume_mm3") is not None:
        metrics["volume_mm3"] = float(um["volume_mm3"])
    for k in ("D", "L"):
        if k in um:
            metrics[k] = um[k]
    ctx.log(f"Swirler geometrisi aktarıldı ({src.uid}): {dst} — isimli yüzler: {', '.join(names) or '(yok)'}")
    outs = {"step": str(dst), "pcad": "", "named_selections": sels,
            "bodies": [{"name": "fluid_cfd", "volume_mm3": metrics.get("volume_mm3"), "mass_g": None}],
            "metrics": metrics, "source": "swirler", "source_cell": src.uid,
            # polyMesher: STEP adlarıyla eşlenemeyen (analitik olmayan) yüzler swirler duvarıdır
            "default_patch": "wall_swirler" if "wall_swirler" in names else "",
            "hardware_step": up.get("hardware_step") or ""}
    out_params = {k: metrics[k] for k, _l, _u in GEOM_METRICS if k in metrics}
    return EngineResult(True, outputs=outs, out_params=out_params,
                        message=f"Swirler geometrisi aktarıldı ({len(names)} isimli yüz)")


def geometry_parameters(ctx) -> list[dict]:
    m = (ctx.cell.outputs or {}).get("metrics", {}) or {}
    return [{"key": k, "name": label, "value": m.get(k, 0.0), "unit": unit, "direction": "output"}
            for k, label, unit in GEOM_METRICS]


# --------------------------------------------------------------------------------------------- persistCAD görüntüleme
def viewer_pcad(step: str | os.PathLike, out_dir: str | os.PathLike, python: str | None = None) -> Path:
    """STEP'i persistCAD'de (salt görüntüleme) açmak için tek bir 'Bağlı gövde' (External) özellikli .pcad yazar.
    Üretici: `python -m workbench.engines.step_passthrough <step>` (STEP'i kopyalar, yan dosyayı yazar)."""
    from workbench.core.settings import app_root
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    gen = [_console_python(python or sys.executable or "python"), "-m", "workbench.engines.step_passthrough",
           str(Path(step).resolve())]
    doc = {"schema": "persistcad/1", "name": "Swirler CFD akış alanı (Workbench, salt görüntüleme)",
           "parameters": [],
           "features": [{"id": "Swirler", "type": "External", "suppressed": False,
                         "props": {"generator": json.dumps(gen, ensure_ascii=False), "cwd": str(app_root()),
                                   "params": "", "bodyName": "Swirler", "cacheDir": str(out / "pcad_cache"),
                                   "timeout": "120", "mfg": "0"}, "refs": []}],
           "mfg": {}}
    p = out / "swirler_gorunum.pcad"
    p.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    return p
