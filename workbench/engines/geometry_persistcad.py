"""Geometri hücresi: persistCAD (C++/Qt).

Gerçek arayüzler (ref/components/persistcad kaynaklarından doğrulandı):

* `persistcad_runner.exe` YALNIZ `.pcapp` (JSON "persistcad-app/1") ya da gömülü yük kabul eder; `.pcad` kabul ETMEZ
  (`loadPackage`). Bu yüzden her güncellemede `pc_mkapp.exe in.pcad runner out_base --no-exe` ile başsız bir
  `.pcapp` üretilir (adlandırılmış seçimler pcapp'e taşınır), sonra
  `persistcad_runner.exe app.pcapp --set AD=DEĞER... --export-step geometry.step --named-selections` çalışır
  (QCoreApplication: ekran gerekmez; STEP'te yüz adları = adlandırılmış seçimler; stdout'a JSON rapor).
* `persistcad.exe model.pcad [--set AD=İFADE]` tasarımcıyı açar; `DESIGNLOOP_SAVE_TO` tanımlıysa "designLoop için
  kaydet" belgeyi kaydeder ve `designloop-oscarcad/1` JSON'unu yazar. Ctrl+S (fileSave) yalnız .pcad'i yazar.

Projeye ait geometri (ANSYS'teki gibi): Geometri hücresinin belgesi hücre dizinindedir (`geometri.pcad`, boş şablon
`templates/bos.pcad`, ya da "Geometri İçe Aktar" ile kopyalanan dosya; ayar `pcad_owned=True`). persistCAD bu dosyayı
doğrudan açar; kapanınca .pcad'in mtime/boyutu değiştiyse ya da DESIGNLOOP_SAVE_TO yazıldıysa `collect_edit` ayar
döndürür ve arayüz hücreyi otomatik günceller (`auto_update_after_edit`). Hücre dizini dışındaki eski (`pcad_owned`
olmayan) belgeler için hücreye özel çalışma kopyası (`model.pcad`) kullanılmaya devam eder.
"""
from __future__ import annotations

import ast
import json
import math
import operator
import os
import shutil
from pathlib import Path

from workbench.core.registry import CellType

from . import base as _base
from .base import (open_with_system, CellEngine, EngineContext, EngineError, EngineResult, check_cancel, find_exe, fmt_num, guarded,
                   json_content_sha256, launch_gui, num, read_json_atomic, run_process, settled, tool_setting,
                   upstream_output, write_json_atomic)

UNIT_OF_KIND = {"length": "mm", "angle": "deg", "count": "", "scalar": ""}
SAVE_SCHEMA = "designloop-oscarcad/1"
DOC_NAME = "geometri.pcad"                                    # hücre dizinindeki proje belgesi
TEMPLATE = Path(__file__).with_name("templates") / "bos.pcad"  # en küçük geçerli persistCAD belgesi
STAMP = ".pcad_edit_stamp.json"                               # düzenleme başlarken belgenin damgası + içerik özeti


# --------------------------------------------------------------------------------------------- proje belgesi
def file_stamp(path) -> list | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return [int(st.st_mtime_ns), int(st.st_size)]


def create_document(cell_dir: str | os.PathLike, name: str = DOC_NAME) -> Path:
    """Hücre dizininde boş persistCAD belgesi (şablondan); varsa olduğu gibi bırakılır."""
    d = Path(cell_dir)
    d.mkdir(parents=True, exist_ok=True)
    dst = d / name
    if not dst.is_file():
        shutil.copyfile(TEMPLATE, dst)
    return dst


def import_document(cell_dir: str | os.PathLike, src: str | os.PathLike) -> Path:
    """Var olan .pcad'i hücre dizinine KOPYALA (özgün dosyaya dokunulmaz) ve kopyanın yolunu döndür."""
    src = Path(src)
    if not src.is_file():
        raise EngineError(f"Dosya bulunamadı: {src}")
    try:
        data = json.loads(src.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise EngineError(f"persistCAD belgesi okunamadı: {src} ({exc})") from exc
    if not isinstance(data, dict) or not str(data.get("schema", "persistcad/1")).startswith("persistcad/"):
        raise EngineError(f"persistCAD belgesi değil (şema 'persistcad/…' bekleniyor): {src}")
    d = Path(cell_dir)
    d.mkdir(parents=True, exist_ok=True)
    name = src.name if src.suffix.lower() == ".pcad" else src.stem + ".pcad"
    if name.lower() == "model.pcad":          # eski çalışma kopyası adıyla çakışmasın
        name = DOC_NAME
    dst = d / name
    if dst.resolve() != src.resolve():
        shutil.copyfile(src, dst)
    return dst


STEP_SUFFIXES = (".step", ".stp")
_RESERVED = {"geometry.step", "model.pcad", "app.pcapp", "edit_save.json"}   # hücrenin kendi çıktılarıyla çakışmasın


def import_step_document(cell_dir: str | os.PathLike, step_src: str | os.PathLike, name: str = DOC_NAME,
                         feature_props: dict | None = None) -> Path:
    """STEP'i hücre dizinine KOPYALA ve onu tek bir ImportStep ("STEP İçe Aktar") özelliğiyle okuyan yeni proje
    belgesini (geometri.pcad) yaz. Yol belgeye göre göreli tutulur (proje taşınınca da bulunur), mutlak yol yedektir.
    Var olan belge silinmez: `<ad>_<zaman>.pcad.bak` olarak saklanır. Dönen: .pcad yolu.

    STEP'teki adlı yüzler (ADVANCED_FACE('inlet', …)) persistCAD açılınca / güncellemede adlandırılmış seçimlere
    dönüşür ve `--export-step --named-selections` ile aynı adlarla geri yazılır (polyMesher yamaları)."""
    src = Path(step_src)
    if not src.is_file():
        raise EngineError(f"STEP dosyası bulunamadı: {src}")
    if src.suffix.lower() not in STEP_SUFFIXES:
        raise EngineError(f"STEP dosyası değil (.step / .stp bekleniyor): {src}")
    try:
        head = src.open("rb").read(64)
    except OSError as exc:
        raise EngineError(f"STEP dosyası okunamadı: {src} ({exc})") from exc
    if b"ISO-10303-21" not in head:
        raise EngineError(f"STEP dosyası değil (ISO-10303-21 başlığı yok): {src}")
    d = Path(cell_dir)
    d.mkdir(parents=True, exist_ok=True)
    stem = src.stem or "geometri"
    copy_name = src.name if src.name.lower() not in _RESERVED else f"{stem}_kaynak{src.suffix}"
    dst_step = d / copy_name
    if not (dst_step.exists() and dst_step.resolve() == src.resolve()):
        shutil.copyfile(src, dst_step)
    doc = d / name
    if doc.is_file():
        import datetime
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        shutil.copyfile(doc, d / f"{doc.stem}_{stamp}.pcad.bak")
    props = {"path": copy_name, "relative": "1", "absPath": str(dst_step.resolve())}
    props.update({k: str(v) for k, v in (feature_props or {}).items()})
    data = {"schema": "persistcad/1", "name": stem, "parameters": [],
            "features": [{"id": "ImportStep1", "type": "ImportStep", "suppressed": False, "props": props, "refs": []}]}
    tmp = doc.with_suffix(".pcad.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, doc)
    return doc


def import_step_files(pcad: str | os.PathLike) -> list[Path]:
    """Belgedeki ImportStep özelliklerinin GÖRELİ STEP yolları (belge klasörüne göre, var olanlar)."""
    try:
        data = json.loads(Path(pcad).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    out = []
    for f in data.get("features", []) or []:
        if not isinstance(f, dict) or f.get("type") != "ImportStep":
            continue
        rel = str((f.get("props") or {}).get("path") or "")
        if not rel or os.path.isabs(rel) or (len(rel) > 1 and rel[1] == ":"):
            continue
        p = Path(pcad).parent / rel
        if p.is_file():
            out.append(Path(rel))
    return out


def has_import_step(pcad: str | os.PathLike) -> bool:
    try:
        data = json.loads(Path(pcad).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    return any(isinstance(f, dict) and f.get("type") == "ImportStep" for f in data.get("features", []) or [])


def owned_settings(path: str | os.PathLike) -> dict:
    """Hücrenin kendi belgesini gösteren ayarlar (eski çalışma kopyası / kayıt bilgileri temizlenir)."""
    return {"pcad": str(path), "pcad_owned": True, "pcad_work": "", "pcad_work_of": "", "param_values": {},
            "parameters_snapshot": [], "saved_at": ""}


# --------------------------------------------------------------------------------------------- .pcad okuma
_BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
           ast.Pow: operator.pow, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv}
_FUNCS = {"sqrt": math.sqrt, "abs": abs, "min": min, "max": max}
_CONSTS = {"pi": math.pi, "PI": math.pi}


def eval_expr(expr: str, env: dict):
    """Güvenli aritmetik değerlendirme (+ - * / ** sqrt abs min max pi ve diğer parametre adları). Olmazsa ValueError."""
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return float(n.value)
        if isinstance(n, ast.Name):
            if n.id in env:
                return float(env[n.id])
            if n.id in _CONSTS:
                return _CONSTS[n.id]
            raise ValueError(n.id)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            v = ev(n.operand)
            return -v if isinstance(n.op, ast.USub) else v
        if isinstance(n, ast.BinOp) and type(n.op) in _BINOPS:
            return _BINOPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCS and not n.keywords:
            return float(_FUNCS[n.func.id](*[ev(a) for a in n.args]))
        raise ValueError(ast.dump(n)[:40])
    try:
        return ev(ast.parse(expr.strip().replace(",", ".") if expr.count(",") and "(" not in expr else expr.strip(),
                            mode="eval"))
    except (SyntaxError, ZeroDivisionError, OverflowError, TypeError) as exc:
        raise ValueError(str(exc)) from exc


def read_pcad_parameters(path: str | os.PathLike) -> list[dict]:
    """.pcad (JSON, 'persistcad/1') -> parametre kayıtları (değerlendirilmiş değerle, olabildiğince)."""
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    raw = data.get("parameters", []) or []
    env: dict = {}
    pending = list(raw)
    for _ in range(len(pending) + 1):          # bağımlılık sırası bilinmiyor: yakınsayana dek dene
        rest = []
        for p in pending:
            try:
                env[p["name"]] = eval_expr(str(p.get("expr", "0")), env)
            except ValueError:
                rest.append(p)
        if len(rest) == len(pending):
            break
        pending = rest
    out = []
    for p in raw:
        name = p["name"]
        kind = str(p.get("kind", "length")).lower()
        value = env.get(name, str(p.get("expr", "")))
        out.append({"key": name, "name": (p.get("label") or name), "value": value,
                    "unit": UNIT_OF_KIND.get(kind, ""), "direction": "input", "expression": str(p.get("expr", "")),
                    "kind": kind, "min": p.get("min"), "max": p.get("max"), "group": p.get("group", ""),
                    "description": p.get("description", ""), "exposed": bool(p.get("exposed", False))})
    return out


def params_from_save_json(data: dict) -> list[dict]:
    """DESIGNLOOP_SAVE_TO ('designloop-oscarcad/1') -> aynı kayıt biçimi."""
    out = []
    for p in data.get("parameters", []):
        kind = str(p.get("kind", "length")).lower()
        v = p.get("value")
        out.append({"key": p["name"], "name": p.get("label") or p["name"],
                    "value": v if v is not None else str(p.get("expr", "")),
                    "unit": UNIT_OF_KIND.get(kind, ""), "direction": "input", "expression": str(p.get("expr", "")),
                    "kind": kind, "min": p.get("min"), "max": p.get("max"), "group": p.get("group", ""),
                    "description": p.get("description", ""), "exposed": bool(p.get("exposed", False))})
    return out


def extract_json(lines: list[str]):
    """Çıktı satırları içinden ilk '{' ... son '}' arasındaki JSON'u çıkar (stderr karışmış olabilir)."""
    text = "\n".join(lines)
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        return None
    try:
        return json.loads(text[a:b + 1])
    except json.JSONDecodeError:
        return None


METRIC_PARAMS = (("volume_mm3", "Hacim", "mm^3"), ("n_bodies", "Gövde sayısı", ""), ("mass_g", "Kütle", "g"),
                 ("bbox_x_mm", "Sınır kutusu X", "mm"), ("bbox_y_mm", "Sınır kutusu Y", "mm"),
                 ("bbox_z_mm", "Sınır kutusu Z", "mm"), ("n_named_selections", "Adlandırılmış seçim sayısı", ""))


class PersistCadEngine(CellEngine):
    engine_id = "persistcad"
    cell_type = CellType.GEOMETRY
    title = "persistCAD"
    input_types = (CellType.GEOMETRY, CellType.EXTERNAL_DATA, CellType.SWIRLER_DESIGN)

    # ------------------------------------------------------------------ araçlar
    def _bins(self, ctx) -> list[Path]:
        root = Path(tool_setting(ctx.settings, "persistcad_dir"))
        # gömülü düzen: <persistcad_dir>/bin/*.exe (../share'e göreli bakar); eski: build-clang64/bin
        return [root / "bin", root / "build-clang64" / "bin", root / "build" / "bin", root]

    def tool(self, ctx, name: str) -> str:
        return find_exe(self._bins(ctx), name)

    def _env(self, ctx) -> dict:
        env = dict(os.environ)
        bindir = Path(self.tool(ctx, "persistcad")).parent
        dirs = [str(bindir)]
        # exe'ler MSYS2 CLANG64 çalışma zamanı DLL'lerine (Qt6, OCCT) bağlı; bunlar Workbench'e kopyalanmadı:
        # %USERPROFILE%\msys64\clang64\bin PATH'e eklenir (Seçenekler > Ek seçenekler: "msys_dir" ile değiştirilebilir)
        msys = tool_setting(ctx.settings, "msys_dir") or os.environ.get("PC_MSYS") or str(Path.home() / "msys64")
        found = False
        for sub in ("clang64", "ucrt64"):
            b = Path(msys) / sub / "bin"
            if b.is_dir():
                dirs.append(str(b))
                found = True
                break
        if not found and _base.IS_WINDOWS and bindir.is_dir() and not (bindir / "Qt6Core.dll").is_file():
            raise EngineError(
                f"persistCAD çalışma zamanı DLL'leri (Qt6, OpenCASCADE) bulunamadı: {Path(msys) / 'clang64' / 'bin'} "
                "yok. persistCAD MSYS2 CLANG64 ortamına bağlıdır: MSYS2'yi %USERPROFILE%\\msys64 altına kurup "
                "'pacman -S mingw-w64-clang-x86_64-qt6-base mingw-w64-clang-x86_64-opencascade' çalıştırın ya da "
                "Seçenekler > Ek seçenekler'e {\"msys_dir\": \"<msys64 klasörü>\"} yazın.")
        env["PATH"] = os.pathsep.join(dirs + [env.get("PATH", "")])
        return env

    # ------------------------------------------------------------------ kaynak belirleme
    def accepts(self, src) -> bool:
        if src.type == CellType.GEOMETRY:
            return True
        if src.type == CellType.EXTERNAL_DATA:
            o = src.outputs or {}
            return (not o) or ("pcad" in o) or ("step" in o)
        if src.type == CellType.SWIRLER_DESIGN:      # Tasarım Araçları: CFD STEP geçişi (swirler_design)
            return True
        return False

    def swirler_source(self, ctx):
        """Üst akışta Swirler Tasarımı varsa o hücre (geometri ve isimli yüzler oradan gelir), yoksa None."""
        from .swirler_design import swirler_source
        return swirler_source(ctx)

    def source_pcad(self, ctx) -> str:
        p = (ctx.cell.settings or {}).get("pcad") or ""
        if not p:
            _c, p = upstream_output(ctx, "pcad")
        return str(p or "")

    def is_owned(self, ctx) -> bool:
        """Belge projeye mi ait (hücre dizininde oluşturuldu / içe aktarıldı)?"""
        st = ctx.cell.settings or {}
        return bool(st.get("pcad_owned")) and bool(st.get("pcad"))

    def work_pcad(self, ctx) -> Path:
        if self.is_owned(ctx):
            src = Path(self.source_pcad(ctx))
            if _same_dir(src.parent, ctx.workdir):
                return src                       # dp0: hücrenin kendi belgesi
        return ctx.workdir / "model.pcad"

    def _prepare_work_copy(self, ctx, force: bool = False) -> Path:
        """Projeye ait belge dp0'da doğrudan kullanılır (DP dizinlerinde kopyalanır). Eski dış belgeler için hücreye
        özel çalışma kopyası: kullanıcının .pcad'i asla değiştirilmez (designLoop için kaydet belgeyi yazar)."""
        src = self.source_pcad(ctx)
        if not src or not os.path.isfile(src):
            raise EngineError(f"persistCAD dosyası (.pcad) bulunamadı: {src or '(ayarlanmadı)'}")
        st = ctx.cell.settings or {}
        work = self.work_pcad(ctx)
        ctx.workdir.mkdir(parents=True, exist_ok=True)
        if self.is_owned(ctx):
            if work != Path(src):
                shutil.copyfile(src, work)
                for rel in import_step_files(src):      # ImportStep: göreli STEP'ler belgeyle birlikte gider
                    dst = work.parent / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(Path(src).parent / rel, dst)
            return work
        edited = work.is_file() and st.get("pcad_work_of") == str(src)
        if force or not edited:
            shutil.copyfile(src, work)
        return work

    def _doc_param_names(self, pcad: Path) -> set[str]:
        try:
            return {p["key"] for p in read_pcad_parameters(pcad)}
        except (OSError, ValueError, KeyError):
            return set()

    def set_args(self, ctx, known: set[str] | None, current: dict | None = None) -> list[str]:
        """--set AD=DEĞER ... (ayar 'overrides' + DP/parametre değerleri; belgede olmayanlar atlanır).
        `current` verilirse (tasarımcı açılışı) belgedeki değerle aynı olanlar atlanır: belge gereksiz yere
        'değişti' olmaz."""
        vals = dict((ctx.cell.settings or {}).get("overrides", {}) or {})
        vals.update(ctx.params or {})
        out: list[str] = []
        for k, v in vals.items():
            if known is not None and k not in known:
                if known:
                    ctx.log(f"UYARI: '{k}' belgede tanımlı bir parametre değil, atlandı")
                continue
            if current is not None and k in current:
                a, b = num(current[k]), num(v)
                if a is not None and b is not None and abs(a - b) <= 1e-12 * max(1.0, abs(a)):
                    continue
            out += ["--set", f"{k}={fmt_num(v)}"]
        return out

    # ------------------------------------------------------------------ sözleşme
    def validate(self, ctx) -> list[str]:
        sw = self.swirler_source(ctx)
        if sw is not None:          # Swirler Designer geçişi: persistCAD araçları gerekmez
            from .swirler_design import geometry_validate
            return geometry_validate(ctx, sw)
        msgs = []
        src = self.source_pcad(ctx)
        if not src and not (ctx.cell.settings or {}).get("pcad"):
            _c, ext_step = upstream_output(ctx, "step")
            if ext_step:            # yalnız STEP geçişi (Dış Veri): persistCAD araçları gerekmez
                return [] if os.path.isfile(ext_step) else [f"Üst hücrenin STEP dosyası yok: {ext_step}"]
        if not src:
            msgs.append("persistCAD dosyası (.pcad) seçilmedi.")
        elif not os.path.isfile(src):
            msgs.append(f"persistCAD dosyası bulunamadı: {src}")
        if not os.path.isfile(self.tool(ctx, "persistcad_runner")):
            msgs.append("persistcad_runner.exe bulunamadı (Seçenekler > persistCAD klasörü).")
        if not os.path.isfile(self.tool(ctx, "pc_mkapp")):
            msgs.append("pc_mkapp.exe bulunamadı (Seçenekler > persistCAD klasörü).")
        return msgs

    def available_parameters(self, ctx) -> list[dict]:
        if self.swirler_source(ctx) is not None:
            from .swirler_design import geometry_parameters
            return geometry_parameters(ctx)
        st = ctx.cell.settings or {}
        params: list[dict] = []
        cand = []
        w = self.work_pcad(ctx)
        src = self.source_pcad(ctx)
        if w.is_file() and st.get("pcad_work_of") == src and not self.is_owned(ctx):
            cand.append(w)
        if src and os.path.isfile(src):
            cand.append(Path(src))
        for c in cand:
            try:
                params = read_pcad_parameters(c)
                break
            except (OSError, ValueError, KeyError):
                continue
        if not params:
            params = [dict(p) for p in st.get("parameters_snapshot", [])]
        # düzenleme sonrası kaydedilen değerler dosyadan daha günceldir
        saved = st.get("param_values") or {}
        for p in params:
            if p["key"] in saved:
                p["value"] = saved[p["key"]]
        params.sort(key=lambda p: (not p.get("exposed", False), ))
        metrics = (ctx.cell.outputs or {}).get("metrics", {}) or {}
        for key, label, unit in METRIC_PARAMS:
            params.append({"key": key, "name": label, "value": metrics.get(key, 0.0), "unit": unit,
                           "direction": "output"})
        return params

    @guarded
    def update(self, ctx) -> EngineResult:
        sw = self.swirler_source(ctx)
        if sw is not None:
            # Swirler Designer üst akışta: kendi .pcad'ini üretmez; CFD STEP'i olduğu gibi alır (Dış Veri STEP geçişi
            # gibi), isimli seçimler STEP yüz adlarından (inlet/outlet/wall_*)
            from .swirler_design import geometry_from_swirler
            return geometry_from_swirler(ctx, sw)
        st = ctx.cell.settings or {}
        src_cell, ext_step = upstream_output(ctx, "step")
        if not self.source_pcad(ctx):
            # yalnız STEP geçiriliyorsa (Dış Veri: step): geometriyi olduğu gibi aktar
            if ext_step and os.path.isfile(ext_step) and not st.get("pcad"):
                ctx.workdir.mkdir(parents=True, exist_ok=True)
                dst = ctx.workdir / "geometry.step"
                shutil.copyfile(ext_step, dst)
                ctx.log(f"STEP aktarıldı: {dst}")
                up = dict(src_cell.outputs or {}) if src_cell is not None else {}
                outs = {"step": str(dst), "pcad": "", "named_selections": up.get("named_selections") or [],
                        "bodies": [], "metrics": {}}
                for k in ("face_identities", "unit", "scdoc", "body_name"):   # Dış Veri (SCDOC) bilgisi aşağı akar
                    if up.get(k):
                        outs[k] = up[k]
                return EngineResult(True, outputs=outs, message="STEP aktarıldı (parametresiz).")
            raise EngineError("persistCAD dosyası (.pcad) seçilmedi.")
        work = self._prepare_work_copy(ctx)
        check_cancel(ctx)
        runner, mkapp = self.tool(ctx, "persistcad_runner"), self.tool(ctx, "pc_mkapp")
        for exe in (runner, mkapp):
            if not os.path.isfile(exe):
                raise EngineError(f"Araç bulunamadı: {exe}")
        env = self._env(ctx)
        # 1) .pcad -> .pcapp (runner .pcad okumaz)
        app_base = ctx.workdir / "app"
        pcapp = Path(str(app_base) + ".pcapp")
        pcapp.unlink(missing_ok=True)
        rc = run_process([mkapp, work, runner, app_base, "--no-exe", "--name", "geometry"], cwd=ctx.workdir,
                         env=env, log=ctx.log, cancel=ctx.cancel)
        check_cancel(ctx)
        if rc != 0 or not pcapp.is_file():
            hint = ""
            if has_import_step(work):
                hint = (" Belge 'STEP İçe Aktar' (ImportStep) özelliği içeriyor: persistCAD ikilileri bu özellikten eski "
                        "olabilir — Araçlar > Bileşenleri Derle ve Güncelle ile persistCAD'i yeniden derleyin.")
            raise EngineError(f"pc_mkapp başarısız (kod {rc}): .pcapp üretilemedi.{hint}")
        # 2) STEP + adlandırılmış seçimler (tek çağrı; stdout = JSON rapor)
        step = ctx.workdir / "geometry.step"
        step.unlink(missing_ok=True)
        sets = self.set_args(ctx, self._doc_param_names(work))
        cmd = [runner, pcapp, *sets, "--export-step", step, "--named-selections"]
        for b in st.get("bodies", []) or []:
            cmd += ["--body", b]
        lines: list[str] = []
        rc = run_process(cmd, cwd=ctx.workdir, env=env, log=ctx.log, cancel=ctx.cancel, capture=lines)
        check_cancel(ctx)
        if rc != 0:
            tail = " | ".join([l for l in lines if l.strip()][-3:])
            raise EngineError(f"persistcad_runner başarısız (kod {rc}): {tail}")
        if not step.is_file() or step.stat().st_size == 0:
            raise EngineError("STEP dosyası üretilmedi.")
        report = extract_json(lines) or {}
        sels = []
        warns = []
        for s in report.get("selections", []) or []:
            kind = ("face" if s.get("faces") else "edge" if s.get("edges") else
                    "body" if s.get("bodies") else "empty")
            sels.append({"name": s.get("name", ""), "kind": kind, "status": s.get("status", "")})
            if str(s.get("status", "")).lower() in ("lost", "empty", "failed", "suspect"):
                warns.append(f"'{s.get('name')}': {s.get('statusLabel') or s.get('status')}")
        if report and report.get("ok") is False:
            warns.append("adlandırılmış seçim raporu ok=false")
        # sınır bölgesi yalnız YÜZ seçiminden olur: kenar/gövde seçimleri ağa yama olarak geçmez
        for s in sels:
            if s.get("kind") != "face":
                what = {"edge": "kenar", "body": "gövde"}.get(s.get("kind"), "boş")
                w = (f"'{s.get('name')}' bir {what} seçimi, yüz değil: ağda sınır bölgesi olmaz. persistCAD'de "
                     f"Seçim filtresini 'Yüz' yapıp yüzü seçin ve seçimi yeniden oluşturun.")
                ctx.log("UYARI: " + w)
                warns.append(w)
        # 3) ölçüler (--validate-only; çıkış 0 uygun, 2 imalata uygun değil, 1 hata)
        metrics: dict = {}
        bodies: list = []
        if st.get("metrics", True):
            vlines: list[str] = []
            rc = run_process([runner, pcapp, *sets, "--validate-only"], cwd=ctx.workdir, env=env, log=lambda s: None,
                             cancel=ctx.cancel, capture=vlines, echo=False)
            check_cancel(ctx)
            v = extract_json(vlines) if rc in (0, 2) else None
            if v:
                bodies = [{"name": b.get("name"), "volume_mm3": b.get("volumeMm3"), "mass_g": b.get("massG")}
                          for b in v.get("bodies", [])] or []
                bb = v.get("bbox", {}) or {}
                metrics = {"volume_mm3": num(v.get("volumeMm3"), 0.0),
                           "n_bodies": float(len(bodies) or 1),
                           "mass_g": float(sum((b["mass_g"] or 0.0) for b in bodies)),
                           "bbox_x_mm": num(bb.get("xmax"), 0.0) - num(bb.get("xmin"), 0.0),
                           "bbox_y_mm": num(bb.get("ymax"), 0.0) - num(bb.get("ymin"), 0.0),
                           "bbox_z_mm": num(bb.get("zmax"), 0.0) - num(bb.get("zmin"), 0.0)}
                if v.get("acceptable") is False:
                    ctx.log("NOT: imalat denetimi 'uygun değil' (CFD için geometri yine üretildi).")
            else:
                ctx.log("UYARI: --validate-only raporu okunamadı; hacim/gövde sayısı çıkış parametreleri yok.")
        metrics["n_named_selections"] = float(len(sels))
        outputs = {"step": str(step), "pcad": str(work), "named_selections": sels, "bodies": bodies, "metrics": metrics,
                   "pcad_sha": json_content_sha256(work) or "", "pcad_sets": sets}
        msg = "STEP üretildi" + (f"; dikkat: {'; '.join(warns)}" if warns else "")
        return EngineResult(True, outputs=outputs, out_params=dict(metrics), message=msg)

    # ------------------------------------------------------------------ düzenle
    #: arayüz kapanıp collect_edit ayar döndürünce hücre otomatik güncellenir (Ağ yeni STEP'i hemen alabilsin)
    auto_update_after_edit = True
    #: tasarımcı açıkken "designLoop için kaydet" / Ctrl+S: belge değiştiyse hemen alınır (pencere açık kalabilir)
    live_collect = True
    edit_volatile_keys = ("saved_at",)

    def save_path(self, ctx) -> Path:
        return ctx.workdir / "edit_save.json"

    def stamp_path(self, ctx) -> Path:
        return ctx.workdir / STAMP

    def new_document(self, ctx) -> Path:
        """Hücre dizininde boş belge (geometri.pcad) oluştur; ayarları çağıran yazar (owned_settings)."""
        return create_document(ctx.workdir)

    def import_document(self, ctx, src) -> Path:
        return import_document(ctx.workdir, src)

    def import_step(self, ctx, step) -> Path:
        """Sağ tık > STEP İçe Aktar (persistCAD): STEP'i hücre dizinine kopyala, ImportStep'li yeni belge yaz."""
        if self.swirler_source(ctx) is not None:
            raise EngineError("Swirler Tasarımı bağlı: geometri swirler'dan gelir, STEP içe aktarılamaz.")
        return import_step_document(ctx.workdir, step)

    def edit(self, ctx):
        sw = self.swirler_source(ctx)
        if sw is not None:
            # (Arayüz çift tıkta Swirler Designer'ı açar — ProjectController.edit_cell.) Doğrudan çağrılırsa: aktarılan
            # STEP persistCAD'de salt görüntülenir.
            return self.view_step(ctx)
        if not self.source_pcad(ctx):
            # Dış Veri'den gelen STEP / SCDOC: kaynağı ilişkili CAD uygulamasında aç (.scdoc -> SpaceClaim)
            src = ""
            for c in ctx.inputs:
                st = getattr(c, "settings", None) or {}
                o = getattr(c, "outputs", None) or {}
                src = st.get("path") or o.get("scdoc") or o.get("step") or ""
                if src:
                    break
            if not src:
                raise EngineError("Geometri kaynağı yok: hücreye bir .pcad seçin ya da Dış Veri bağlayın.")
            ctx.log(f"Geometri kaynağı ilişkili uygulamada açılıyor: {src}")
            open_with_system(src)
            return None
        exe = self.tool(ctx, "persistcad")
        if not os.path.isfile(exe):
            raise EngineError(f"persistcad.exe bulunamadı: {exe} (Seçenekler > persistCAD klasörü)")
        env = self._env(ctx)
        work = self._prepare_work_copy(ctx)
        sp = self.save_path(ctx)
        sp.unlink(missing_ok=True)
        env["DESIGNLOOP_SAVE_TO"] = str(sp)
        write_json_atomic(self.stamp_path(ctx), {"pcad": str(work), "stamp": file_stamp(work), "save": None,
                                                 "sha": json_content_sha256(work)})
        try:
            current = {p["key"]: p["value"] for p in read_pcad_parameters(work)}
        except (OSError, ValueError, KeyError):
            current = None
        cmd = [exe, str(work), *self.set_args(ctx, self._doc_param_names(work), current)]
        ctx.log("> " + " ".join(cmd) + f"   (DESIGNLOOP_SAVE_TO={sp})")
        return launch_gui(cmd, env=env, cwd=Path(exe).parent if Path(exe).parent.is_dir() else ctx.workdir)

    def view_step(self, ctx, step: str | None = None):
        """Geometri hücresinin STEP'ini persistCAD'de salt görüntüle: tek 'Bağlı gövde' özellikli .pcad yazılır
        (üretici STEP'i kopyalar). persistCAD yoksa ilişkili uygulama."""
        from .swirler_design import viewer_pcad
        step = step or (ctx.cell.outputs or {}).get("step") or ""
        if not step or not os.path.isfile(step):
            sw = self.swirler_source(ctx)
            step = ((sw.outputs or {}).get("cfd_step") if sw is not None else "") or ""
        if not step or not os.path.isfile(step):
            raise EngineError("Görüntülenecek STEP yok: önce hücreyi güncelleyin.")
        exe = self.tool(ctx, "persistcad")
        if not os.path.isfile(exe):
            ctx.log(f"persistCAD bulunamadı ({exe}); STEP ilişkili uygulamada açılıyor")
            open_with_system(step)
            return None
        pc = viewer_pcad(step, Path(ctx.workdir) / "gorunum")
        ctx.log(f"persistCAD'de salt görüntüleme: {pc} (kaynak {step})")
        return launch_gui([exe, str(pc)], env=self._env(ctx), cwd=Path(exe).parent)

    def edit_changed(self, ctx) -> bool:
        """Tasarımcı açıkken: belge ya da DESIGNLOOP_SAVE_TO kaydı son işlenenden sonra yazıldı mı?"""
        stamp = read_json_atomic(self.stamp_path(ctx), retries=1)
        if not isinstance(stamp, dict):
            return False
        work = Path(stamp.get("pcad") or self.work_pcad(ctx))
        changed = stamp.get("stamp") != file_stamp(work) or stamp.get("save") != file_stamp(self.save_path(ctx))
        return changed and settled(work, self.save_path(ctx))

    def end_edit(self, ctx) -> None:
        self.stamp_path(ctx).unlink(missing_ok=True)

    def edit_settings_changed(self, ctx, new) -> bool:
        # collect_edit yalnız belge içeriği değiştiğinde ayar döndürür (parametreler aynı kalsa da geometri değişmiştir)
        return bool(new)

    def collect_edit(self, ctx):
        """Tasarımcıda kaydedildi: belge İÇERİĞİ değiştiyse yeni ayarlar; kaydedilmedi ya da içerik aynıysa None
        (yalnız zaman damgası değişen Ctrl+S hiçbir şeyi yeniden üretmez). Aynı kayıt iki kez işlenmez (damga
        güncellenir; damga dosyası end_edit'te silinir)."""
        data = read_json_atomic(self.save_path(ctx))
        if not (isinstance(data, dict) and data.get("parameters") is not None and data.get("schema", SAVE_SCHEMA)
                == SAVE_SCHEMA):
            data = None
        stamp = read_json_atomic(self.stamp_path(ctx)) or {}
        work = Path(stamp.get("pcad") or (data or {}).get("pcad") or self.work_pcad(ctx))
        now_stamp, now_save = file_stamp(work), file_stamp(self.save_path(ctx))
        if stamp:
            if stamp.get("stamp") == now_stamp and stamp.get("save") == now_save:
                return None                                    # açılıştan / son işlenenden beri kaydedilmedi
            sha = json_content_sha256(work)
            same = bool(sha) and sha == stamp.get("sha")
            out = ctx.cell.outputs or {}
            st = str(getattr(ctx.cell.state, "value", ctx.cell.state))
            if not same and sha and sha == out.get("pcad_sha") and st == "uptodate" and not out.get("pcad_sets"):
                same = True                                    # belge, hücre çıktısını üreten içerikle aynı
            stamp.update({"stamp": now_stamp, "save": now_save, "sha": sha})
            write_json_atomic(self.stamp_path(ctx), stamp)
            if same:
                ctx.log("persistCAD kaydı: belge içeriği değişmedi, yeniden üretim gerekmiyor")
                return None
        elif data is None:
            return None
        if data is not None:
            snap = params_from_save_json(data)
        else:
            try:
                snap = read_pcad_parameters(work)
            except (OSError, ValueError, KeyError) as exc:
                ctx.log(f"UYARI: kaydedilen belge okunamadı: {work} ({exc})")
                snap = []
        values = {p["key"]: p["value"] for p in snap if isinstance(p["value"], (int, float))}
        when = (data or {}).get("saved_at") or _now_iso()
        if self.is_owned(ctx):
            return {"param_values": values, "parameters_snapshot": snap, "saved_at": when}
        w = (data or {}).get("pcad") or str(work)
        return {"pcad_work": w, "pcad_work_of": self.source_pcad(ctx), "param_values": values,
                "parameters_snapshot": snap, "saved_at": when}


def _same_dir(a, b) -> bool:
    try:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
    except (TypeError, ValueError):
        return False


def _now_iso() -> str:
    import datetime
    return datetime.datetime.now().isoformat(timespec="milliseconds")
