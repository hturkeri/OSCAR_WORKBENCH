"""Geometri hücresi: MitCad (MIT lisanslı parametrik CAD; Rust model + C++ OCCT çekirdeği + Qt arayüzü).

Bileşen klasörü `bilesenler/mitcad/` (docs/MITCAD_ENTEGRASYON.md):
    uygulama/bin/mitcad.exe, mitcad-cli.exe   resmi Windows sürümü (taşınabilir zip; Qt6 + OCCT DLL'leri yanında)
    kaynak/                                    github.com/mitcad/Mitcad git deposu (geliştirme burada yapılır)

Gerçek arayüzler (mitcad-cli 0.81.0 ile doğrulandı):

* Tasarım dosyası `.mitcad` = JSON (`"format": "mitcad"`, `"version": 2`); geometri saklanmaz, açılışta yeniden
  hesaplanır. `parameters[]`: `name`, `expression`, `unit` (`mm`, `deg`, `""`), `value` (mm ya da RADYAN), `comment`,
  `owner` (özelliğin kendi ölçüsü; yoksa kullanıcı parametresi), `favorite`, `published`, `label`, `group`, `min`/`max`.
* Güncelleme: `mitcad-cli run wb_script.json --open geometri.mitcad --json --properties`. Betik JSON komut
  dizisidir: `set_parameter` (ifade birimiyle: "35 mm", "12 deg"), `recompute`, `export` (STEP). Belge DEĞİŞMEZ
  (`--save` verilmez); stdout = `{"report": {bodies, timeline}, "properties": {bodies: [... mass ...]}}`.
* Düzenleme: `mitcad.exe --no-recovery --mcp-folder <hücre> [--set AD=DEĞER ...] geometri.mitcad`
  (`MITCAD_WORKBENCH_SAVE=1`: MiHAD MitCad derlemesinde Kaydet değişiklik yokken de etkin). Kullanıcı Ctrl+S ile
  kaydeder; Workbench belge içeriği değişince (SHA-256) parametreleri alır, hücreyi otomatik günceller ve yeni
  geometriyi alt Ağ hücresine aktarır (Yenile; `auto_mesh_after_edit: true` ise ağı da üretir).
  Pencerede başka bir tasarım açılırsa (Dosya > Aç ya da STEP / IGES içe aktarımı) Workbench bunu MitCad'in yerel MCP
  dinleyicisinden (`mitcad_live`) görür: kayıtlı .mitcad hücre belgesine kopyalanır (kullanıcı onu her kaydettiğinde
  yeniden), hiç kaydedilmemiş tasarım önce hücre klasörüne kaydettirilir (`edit_poll`). `MTAGWB_MITCAD_LIVE=0` kapatır.
* İçe aktarma: `mitcad-cli import <STEP|IGES|BRep|STL|OBJ> --save`, `import-f3d`, `import-fcstd`, `import-ipt`.

Adlandırılmış yüzler (geliştirme kalemi G1): MitCad dalı `tei/g1-named-faces` içinde geliştiriliyor (adlandırılmış
yüzler, `name_faces` komutu, `named_faces` sorgusu ve rapor anahtarı, STEP ADVANCED_FACE adlarının yazılması/okunması).
Workbench tarafı hazırdır: `update()` STEP'teki yüz adlarını ve raporun `named_faces` dizisini `named_selections`
olarak yayınlar. Adlar yalnız o daldan derlenen MitCad CLI ile görünür; 0.81 bu tasarımları açar ama adları yok sayar
(yükleme uyarısı) ve `named_selections` boş kalır (polyMesher tek duvar yaması üretir). Ayrıntı: docs/MITCAD_ENTEGRASYON.md.
"""
from __future__ import annotations

import datetime
import json
import math
import os
import re
import shutil
import time
from pathlib import Path

from workbench.core.registry import CellType

from . import base as _base
from . import mitcad_live as _live
from .swirler_design import step_face_names
from .base import (CellEngine, EngineError, EngineResult, check_cancel, file_stamp, find_exe, fmt_num, guarded,
                   json_content_sha256, launch_gui, num, read_json_atomic, run_process, settled, tool_setting,
                   upstream_output, write_json_atomic)

DOC_NAME = "geometri.mitcad"                 # hücre dizinindeki proje belgesi
STAMP = ".mitcad_edit_stamp.json"            # düzenleme başlarken belgenin damgası + içerik özeti
SCRIPT = "wb_script.json"                    # güncellemede mitcad-cli'ye verilen komut betiği
STEP_OUT = "geometry.step"
EMPTY_DOC = {"format": "mitcad", "version": 2, "units": {"length": "mm", "angle": "deg"},
             "parameters": [], "features": []}

#: `mitcad-cli` alt komutu: uzantı -> içe aktarma komutu (None: .mitcad doğrudan kopyalanır)
IMPORTERS = {".mitcad": None,
             ".step": "import", ".stp": "import", ".iges": "import", ".igs": "import", ".brep": "import",
             ".brp": "import", ".stl": "import", ".obj": "import", ".glb": "import", ".gltf": "import",
             ".f3d": "import-f3d", ".f3z": "import-f3d", ".fcstd": "import-fcstd", ".ipt": "import-ipt"}
STEP_SUFFIXES = (".step", ".stp")
IMPORT_FILTER = ("MitCad ve CAD dosyaları (*.mitcad *.step *.stp *.iges *.igs *.brep *.stl *.obj *.f3d *.f3z "
                 "*.FCStd *.ipt);;MitCad (*.mitcad);;STEP (*.step *.stp);;Tüm dosyalar (*)")

METRIC_PARAMS = (("volume_mm3", "Hacim", "mm^3"), ("area_mm2", "Yüzey alanı", "mm^2"), ("n_bodies", "Gövde sayısı", ""),
                 ("mass_g", "Kütle", "g"), ("bbox_x_mm", "Sınır kutusu X", "mm"), ("bbox_y_mm", "Sınır kutusu Y", "mm"),
                 ("bbox_z_mm", "Sınır kutusu Z", "mm"), ("n_features_failed", "Hatalı özellik sayısı", ""),
                 ("n_named_selections", "Adlandırılmış yüz sayısı", ""))


# --------------------------------------------------------------------------------------------- belge
def load_doc(path: str | os.PathLike) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise EngineError(f"MitCad belgesi okunamadı: {path} ({exc})") from exc
    if not isinstance(data, dict) or data.get("format") != "mitcad":
        raise EngineError(f"MitCad belgesi değil ('format': 'mitcad' bekleniyor): {path}")
    return data


def create_document(cell_dir: str | os.PathLike, name: str = DOC_NAME) -> Path:
    """Hücre dizininde boş MitCad belgesi; varsa olduğu gibi bırakılır."""
    d = Path(cell_dir)
    d.mkdir(parents=True, exist_ok=True)
    dst = d / name
    if not dst.is_file():
        dst.write_text(json.dumps(EMPTY_DOC, indent=2), encoding="utf-8")
    return dst


def owned_settings(path: str | os.PathLike) -> dict:
    """Hücrenin kendi belgesini gösteren ayarlar (önceki kayıt bilgileri temizlenir)."""
    return {"mitcad": str(path), "mitcad_owned": True, "param_values": {}, "parameters_snapshot": [], "saved_at": ""}


def _backup(doc: Path) -> None:
    if doc.is_file():
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        shutil.copyfile(doc, doc.with_name(f"{doc.stem}_{stamp}.mitcad.bak"))


def import_document(cell_dir: str | os.PathLike, src: str | os.PathLike, settings=None,
                    log=lambda s: None, cancel=None) -> Path:
    """Bir .mitcad'i hücre dizinine KOPYALA ya da başka bir CAD dosyasını (STEP, IGES, f3d, FCStd, ipt ...)
    mitcad-cli ile hücre dizinindeki geometri.mitcad'e içe aktar. Özgün dosyaya dokunulmaz; var olan belge
    `<ad>_<zaman>.mitcad.bak` olarak saklanır. Dönen: belgenin yolu."""
    src = Path(src)
    if not src.is_file():
        raise EngineError(f"Dosya bulunamadı: {src}")
    ext = src.suffix.lower()
    if ext not in IMPORTERS:
        raise EngineError(f"MitCad bu dosya türünü içe aktaramıyor: {src.name} "
                          f"(desteklenen: {', '.join(sorted(IMPORTERS))})")
    d = Path(cell_dir)
    d.mkdir(parents=True, exist_ok=True)
    doc = d / DOC_NAME
    if IMPORTERS[ext] is None:
        load_doc(src)                                   # biçim denetimi
        if doc.exists() and doc.resolve() == src.resolve():
            return doc
        _backup(doc)
        shutil.copyfile(src, doc)
        return doc
    cli = cli_path(settings)
    if not os.path.isfile(cli):
        raise EngineError(f"mitcad-cli bulunamadı: {cli} (Seçenekler > MitCad dizini)")
    copy = d / ("kaynak_" + src.name)                    # içe aktarılan dosyanın proje içi kopyası (izlenebilirlik)
    if not (copy.exists() and copy.resolve() == src.resolve()):
        shutil.copyfile(src, copy)
    tmp = d / (DOC_NAME + ".tmp.mitcad")
    tmp.unlink(missing_ok=True)
    lines: list[str] = []
    rc = run_process([cli, IMPORTERS[ext], str(copy), "--save", str(tmp)], cwd=d, env=cli_env(settings), log=log,
                     cancel=cancel, capture=lines)
    if rc != 0 or not tmp.is_file():
        tmp.unlink(missing_ok=True)
        tail = " | ".join([ln for ln in lines if ln.strip()][-3:])
        raise EngineError(f"MitCad içe aktarma başarısız (kod {rc}): {tail}")
    _backup(doc)
    os.replace(tmp, doc)
    return doc


def import_step_document(cell_dir, step_src, settings=None, log=lambda s: None, cancel=None) -> Path:
    if Path(step_src).suffix.lower() not in STEP_SUFFIXES:
        raise EngineError(f"STEP dosyası değil (.step / .stp bekleniyor): {step_src}")
    return import_document(cell_dir, step_src, settings, log=log, cancel=cancel)


def _rad_to(unit: str, v: float) -> float:
    return math.degrees(v) if unit == "deg" else v


def read_mitcad_parameters(path: str | os.PathLike) -> list[dict]:
    """.mitcad -> Workbench parametre kayıtları. Değer belgenin birimindedir (açılar derece)."""
    data = load_doc(path)
    doc_units = data.get("units") or {}
    out = []
    for p in data.get("parameters", []) or []:
        if not isinstance(p, dict) or not p.get("name"):
            continue
        ptype = str(p.get("type") or "")
        if ptype in ("text", "string") or isinstance(p.get("value"), str):
            continue                                  # metin parametreleri sayısal akışa girmez
        unit = str(p.get("unit") if p.get("unit") is not None else doc_units.get("length", "mm"))
        raw = p.get("value")
        if isinstance(raw, bool):
            value = 1.0 if raw else 0.0
        elif isinstance(raw, (int, float)):
            value = _rad_to(unit, float(raw))
        else:
            value = str(p.get("expression", ""))
        user = not p.get("owner")
        out.append({"key": p["name"], "name": p.get("label") or p["name"], "value": value, "unit": unit,
                    "direction": "input", "expression": str(p.get("expression", "")),
                    "kind": "angle" if unit in ("deg", "rad") else ("length" if unit else "scalar"),
                    "min": p.get("min"), "max": p.get("max"), "group": p.get("group", ""),
                    "description": p.get("comment", "") or p.get("help", ""),
                    "exposed": bool(p.get("favorite") or p.get("published") or user), "user": user})
    return out


def parameter_units(path) -> dict:
    try:
        return {p["key"]: p["unit"] for p in read_mitcad_parameters(path)}
    except EngineError:
        return {}


def set_commands(values: dict, units: dict, log=lambda s: None) -> list[dict]:
    """Parametre değerleri -> `set_parameter` komutları. Değer belgedeki birimle ifade olarak verilir ("35 mm",
    "12 deg"): MitCad'in JSON sayıları mm/radyan okuması nedeniyle açı karışıklığı olmaz. Belgede olmayan atlanır."""
    cmds = []
    for k, v in values.items():
        if k not in units:
            log(f"UYARI: '{k}' MitCad belgesinde tanımlı bir parametre değil, atlandı")
            continue
        x = num(v)
        if x is None:
            cmds.append({"cmd": "set_parameter", "name": k, "expression": str(v)})
            continue
        u = units[k]
        cmds.append({"cmd": "set_parameter", "name": k, "expression": f"{fmt_num(x)} {u}".strip()})
    return cmds


# --------------------------------------------------------------------------------------------- araçlar
def mitcad_root(settings) -> Path:
    return Path(tool_setting(settings, "mitcad_dir"))


#: G1 derlemesi (adlandırılmış yüzler): bilesenler/mitcad/mitcad_derle.bat'ın kurduğu yerel derleme. Varsa resmi
#: sürümün önüne geçer (bilesenler/mitcad/*.bat betikleriyle aynı sıra). MITCAD_G1_DIR başka klasör gösterir;
#: MITCAD_G1=0 kapatır (resmi sürüm kullanılır).
G1_DEFAULT_DIR = r"C:\dev\src\mitcad\build\dev"
G1_DEP_DIRS = (r"vcpkg_installed\x64-windows\bin", r"C:\dev\Qt\6.12.0\msvc2022_64\bin",
               r"C:\dev\mitcad-render-deps\bin", "app")


def g1_dir() -> Path | None:
    """Kullanılabilir G1 derleme klasörü (mitcad.exe ve mitcad-cli.exe birlikte), yoksa None."""
    if os.environ.get("MITCAD_G1", "1").strip() in ("0", "false", "no", "hayir"):
        return None
    d = os.environ.get("MITCAD_G1_DIR") or (G1_DEFAULT_DIR if _base.IS_WINDOWS else "")
    if not d:
        return None
    b = Path(d)
    gui = os.path.exists(_base.exe_path(b / "mitcad"))
    cli = any(os.path.exists(_base.exe_path(x / "mitcad-cli")) for x in (b, b / "tools" / "cli", b / "app"))
    return b if gui and cli else None


def _g1_bins() -> list[Path]:
    b = g1_dir()
    return [b, b / "tools" / "cli", b / "app"] if b is not None else []


def _bins(settings) -> list[Path]:
    root = mitcad_root(settings)
    # gömülü düzen: <mitcad_dir>/uygulama/bin; kaynaktan derleme: kaynak/build/<preset>/{app,tools/cli}
    # (preset: setup betiklerinin yazdığı "dev" ya da "windows-release"); açılmış Linux AppImage: usr/bin
    out = [root / "uygulama" / "bin", root / "bin"]
    for preset in ("windows-release", "dev", "linux-release"):
        out += [root / "kaynak" / "build" / preset / "app", root / "kaynak" / "build" / preset / "tools" / "cli"]
    return out + [root / "usr" / "bin", root]


def cli_path(settings) -> str:
    g1 = _g1_bins()
    if g1:
        return find_exe(g1, "mitcad-cli")
    return find_exe(_bins(settings), "mitcad-cli")


def gui_path(settings) -> str:
    g1 = _g1_bins()
    if g1:
        return find_exe(g1, "mitcad")
    return find_exe(_bins(settings), "mitcad")


def cli_env(settings) -> dict:
    env = dict(os.environ)
    bindir = Path(cli_path(settings)).parent
    extra = [str(bindir)]
    b = g1_dir()
    if b is not None:                                 # G1 derlemesi DLL'lerini yanında taşımaz (mitcad_g1_ac.bat gibi)
        extra = [str(b)] + [str(b / d) if not os.path.isabs(d) else d for d in G1_DEP_DIRS] + extra
    env["PATH"] = os.pathsep.join(extra + [env.get("PATH", "")])
    if not _base.IS_WINDOWS:                         # Linux AppImage'dan açılmış düzen: usr/lib
        lib = bindir.parent / "lib"
        if lib.is_dir():
            env["LD_LIBRARY_PATH"] = os.pathsep.join([str(lib), env.get("LD_LIBRARY_PATH", "")])
    env.setdefault("MITCAD_NO_UPDATE_CHECK", "1")
    return env


def extract_json(lines: list[str]):
    text = "\n".join(lines)
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        return None
    try:
        return json.loads(text[a:b + 1])
    except json.JSONDecodeError:
        return None


def summarize(report: dict) -> tuple[list, dict, list, list]:
    """mitcad-cli --json --properties çıktısı -> (gövdeler, ölçüler, hatalı özellikler, uyarılar)."""
    rep = report.get("report", report) or {}
    props = {b.get("uid"): b for b in (report.get("properties") or {}).get("bodies", []) or [] if isinstance(b, dict)}
    bodies, lo, hi = [], [math.inf] * 3, [-math.inf] * 3
    vol = area = mass = 0.0
    for b in rep.get("bodies", []) or []:
        pr = props.get(b.get("uid"), {})
        m = pr.get("mass")
        bodies.append({"name": b.get("name"), "uid": b.get("uid"), "kind": b.get("kind"),
                       "volume_mm3": b.get("volume"), "area_mm2": b.get("area"), "faces": b.get("faces"),
                       "mass_g": (m * 1000.0 if isinstance(m, (int, float)) else None)})   # MitCad: kg
        vol += num(b.get("volume"), 0.0)
        area += num(b.get("area"), 0.0)
        mass += num(bodies[-1]["mass_g"], 0.0)
        bb = b.get("bbox") or {}
        for i in range(3):
            try:
                lo[i] = min(lo[i], float(bb["min"][i]))
                hi[i] = max(hi[i], float(bb["max"][i]))
            except (KeyError, IndexError, TypeError, ValueError):
                pass
    failed, warns = [], []
    for f in (rep.get("timeline") or {}).get("features", []) or []:
        if f.get("suppressed"):
            continue
        if f.get("status") == "error":
            failed.append(f"{f.get('name')}: {f.get('error') or 'hata'}")
        elif f.get("status") not in (None, "ok", "rolled_back") or f.get("level") == "warning":
            warns.append(f"{f.get('name')}: {f.get('error') or f.get('status')}")
    ext = [(hi[i] - lo[i]) if math.isfinite(lo[i]) and math.isfinite(hi[i]) else 0.0 for i in range(3)]
    metrics = {"volume_mm3": vol, "area_mm2": area, "n_bodies": float(len(bodies)), "mass_g": mass,
               "bbox_x_mm": ext[0], "bbox_y_mm": ext[1], "bbox_z_mm": ext[2], "n_features_failed": float(len(failed))}
    return bodies, metrics, failed, warns


def named_selections(report: dict, step: str | os.PathLike, log=lambda s: None) -> list[dict]:
    """STEP'teki ADVANCED_FACE adları + raporun `named_faces` dizisi -> `[{"name", "kind": "face", "status"}]`.
    Önce rapor sırası, sonra yalnız STEP'te olan adlar. Durum: STEP'te ve ok/renamed -> "Ok" (renamed için NOT),
    partial -> "Partial"; STEP'te olmayıp lost -> "Lost", empty -> "Empty", diğerleri -> "NotExported";
    yalnız STEP'te olan -> "Ok"."""
    try:
        in_step = step_face_names(step)
    except OSError:
        in_step = []
    rep = report.get("report", report) if isinstance(report, dict) else {}
    entries = [e for e in ((rep or {}).get("named_faces") or []) if isinstance(e, dict) and e.get("name")]
    out: list[dict] = []
    seen: set[str] = set()
    for e in entries:
        name, st = str(e["name"]), str(e.get("status") or "ok")
        if name in seen:
            continue
        seen.add(name)
        if name in in_step and st in ("ok", "renamed", "partial"):
            status = "Partial" if st == "partial" else "Ok"
            if st == "renamed":
                log(f"NOT: '{name}' yüzleri yeniden adlandırılmış yüzlerden bulundu")
            elif st == "partial":
                log(f"UYARI: '{name}' adlı yüzlerin bir kısmı bulunamadı (kısmi); STEP'e bulunanlar yazıldı")
        elif st == "lost":
            status = "Lost"
            log(f"UYARI: '{name}' adlı yüzler kayboldu (yeniden hesapta bulunamadı); STEP'e yazılmadı")
        elif st == "empty":
            status = "Empty"
            log(f"UYARI: '{name}' adlı yüz grubu boş; STEP'e yazılmadı")
        else:
            status = "NotExported"
            log(f"UYARI: '{name}' adlı yüzler ({st}) STEP'e yazılmadı")
        out.append({"name": name, "kind": "face", "status": status})
    for name in in_step:
        if name not in seen:
            seen.add(name)
            out.append({"name": name, "kind": "face", "status": "Ok"})
    return out


#: canlı izleme durumu (hücre klasörü -> bağlantı, sonraki yoklama anı); edit_poll
_LIVE: dict[str, dict] = {}
LIVE_PERIOD = 2.0


def untitled_name(name, cell_doc: str = DOC_NAME) -> str:
    """Kaydedilmemiş (içe aktarılmış) tasarımın hücre klasöründeki dosya adı: MitCad'in verdiği addan,
    hücre belgesiyle çakışmadan."""
    stem = Path(str(name or "")).stem or "tasarim"
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", stem).strip(" .") or "tasarim"
    if stem.lower() == Path(cell_doc).stem.lower():
        stem += "_mitcad"
    return stem + ".mitcad"


def _now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="milliseconds")


# --------------------------------------------------------------------------------------------- motor
class MitCadEngine(CellEngine):
    engine_id = "mitcad"
    cell_type = CellType.GEOMETRY
    title = "MitCad"
    doc_key = "mitcad"                       # hücre ayarlarında belgenin anahtarı (persistCAD: "pcad")
    import_filter = IMPORT_FILTER
    input_types = (CellType.GEOMETRY, CellType.EXTERNAL_DATA)

    # ------------------------------------------------------------------ araçlar
    def tool(self, ctx, name: str) -> str:
        return find_exe(_bins(ctx.settings), name)

    def accepts(self, src) -> bool:
        if src.type == CellType.GEOMETRY:
            return True
        if src.type == CellType.EXTERNAL_DATA:
            o = src.outputs or {}
            return (not o) or ("step" in o) or ("mitcad" in o)
        return False

    # ------------------------------------------------------------------ belge
    def source_doc(self, ctx) -> str:
        p = (ctx.cell.settings or {}).get("mitcad") or ""
        if not p:
            _c, p = upstream_output(ctx, "mitcad")
        return str(p or "")

    def new_document(self, ctx) -> Path:
        return create_document(ctx.workdir)

    def import_document(self, ctx, src) -> Path:
        return import_document(ctx.workdir, src, ctx.settings, log=ctx.log, cancel=ctx.cancel)

    def import_step(self, ctx, step) -> Path:
        return import_step_document(ctx.workdir, step, ctx.settings, log=ctx.log, cancel=ctx.cancel)

    def values(self, ctx) -> dict:
        vals = dict((ctx.cell.settings or {}).get("overrides", {}) or {})
        vals.update(ctx.params or {})
        return vals

    # ------------------------------------------------------------------ sözleşme
    def validate(self, ctx) -> list[str]:
        src = self.source_doc(ctx)
        if not src:
            _c, ext_step = upstream_output(ctx, "step")
            if ext_step:
                return [] if os.path.isfile(ext_step) else [f"Üst hücrenin STEP dosyası yok: {ext_step}"]
            return ["MitCad belgesi (.mitcad) seçilmedi (çift tıklayın: boş belge oluşturulur)."]
        msgs = []
        if not os.path.isfile(src):
            msgs.append(f"MitCad belgesi bulunamadı: {src}")
        if (ctx.cell.settings or {}).get("gate"):          # kapı kendi mitcad-cli'sini kullanır
            return msgs
        if not os.path.isfile(cli_path(ctx.settings)):
            msgs.append(f"mitcad-cli bulunamadı: {cli_path(ctx.settings)} (Seçenekler > MitCad dizini).")
        return msgs

    def available_parameters(self, ctx) -> list[dict]:
        st = ctx.cell.settings or {}
        src = self.source_doc(ctx)
        params: list[dict] = []
        if src and os.path.isfile(src):
            try:
                params = read_mitcad_parameters(src)
            except EngineError:
                params = []
        if not params:
            params = [dict(p) for p in st.get("parameters_snapshot", [])]
        saved = st.get("param_values") or {}
        for p in params:
            if p["key"] in saved:
                p["value"] = saved[p["key"]]
        params.sort(key=lambda p: not p.get("exposed", False))
        metrics = (ctx.cell.outputs or {}).get("metrics", {}) or {}
        for key, label, unit in METRIC_PARAMS:
            params.append({"key": key, "name": label, "value": metrics.get(key, 0.0), "unit": unit,
                           "direction": "output"})
        return params

    def _gated_update(self, ctx, gate: dict, src: str) -> EngineResult:
        """Parametreleri bir dış imalat/aero kapısından geçirerek uygula (ör. AeroJET).

        Ayar: ``"gate": {"kind": "aerojet", "cmd": ["python", "-m", "aerojet"], "cwd": "<aerojet>",
        "design": "<başlangıç .mitcad; boşsa hücre belgesi>"}``. Kapı ``apply --out <dp>/aerojet --step --json-last``
        ile çağrılır: DFM + sert aero kriterleri, MitCAD yeniden kurulum, fillet onarımı, topoloji kontrolü, adlı
        yüzlü STEP (inlet/outlet/periodic_*). Kapı reddederse hücre başarısız olur; geometri yazılmaz, ağ/çözüm
        koşmaz. Son satır JSON: {"ok", "mitcad", "step", "faces", "report"} ya da {"ok": false, "error"}."""
        cmd0 = list(gate.get("cmd") or [])
        if not cmd0:
            raise EngineError("gate.cmd eksik (ör. [\"python\", \"-m\", \"aerojet\"])")
        out_dir = ctx.workdir / "aerojet"
        shutil.rmtree(out_dir, ignore_errors=True)
        vals = {k: v for k, v in self.values(ctx).items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
        design = gate.get("design") or src
        cmd = cmd0 + ["apply", "--name", "dp", "--out", str(out_dir), "--step", "--json-last",
                      "--note", f"MiHAD Workbench {ctx.cell.uid}"]
        if design:
            cmd += ["--design", str(design)]
        for k, v in sorted(vals.items()):
            cmd += ["--set", f"{k}={fmt_num(v)}"]
        lines: list[str] = []
        ctx.log(f"Kapı ({gate.get('kind', 'dış')}): {len(vals)} parametre")
        rc = run_process(cmd, cwd=gate.get("cwd") or None, log=lambda s: None, cancel=ctx.cancel, capture=lines,
                         echo=False, log_file=ctx.workdir / "kapi.log")
        check_cancel(ctx)
        res = None
        for ln in reversed(lines):
            ln = ln.strip()
            if ln.startswith("{") and ln.endswith("}"):
                try:
                    res = json.loads(ln)
                    break
                except ValueError:
                    continue
        if rc != 0 or not res or not res.get("ok"):
            why = (res or {}).get("error") or " | ".join([x for x in lines if x.strip()][-4:])
            raise EngineError(f"Kapı reddetti ya da başarısız (kod {rc}): {why}")
        step_src = res.get("step")
        if not step_src or not os.path.isfile(step_src):
            raise EngineError("Kapı STEP üretmedi")
        step = ctx.workdir / STEP_OUT
        shutil.copyfile(step_src, step)
        named = named_selections({}, step, ctx.log)
        metrics = {"n_named_selections": float(len(named))}
        ctx.log(f"Kapı: OK, {len(named)} adlandırılmış yüz: " + ", ".join(n["name"] for n in named))
        outputs = {"step": str(step), "mitcad": res.get("mitcad") or "", "named_selections": named, "bodies": [],
                   "metrics": metrics, "gate_report": res.get("report") or "", "gate": gate.get("kind", "")}
        return EngineResult(True, outputs=outputs, out_params=dict(metrics), message="Kapıdan geçti, STEP üretildi")

    @guarded
    def update(self, ctx) -> EngineResult:
        st = ctx.cell.settings or {}
        src = self.source_doc(ctx)
        ctx.workdir.mkdir(parents=True, exist_ok=True)
        if st.get("gate"):
            return self._gated_update(ctx, st["gate"], src)
        if not src:
            src_cell, ext_step = upstream_output(ctx, "step")
            if ext_step and os.path.isfile(ext_step):          # Dış Veri STEP geçişi (parametresiz)
                dst = ctx.workdir / STEP_OUT
                shutil.copyfile(ext_step, dst)
                up = dict(src_cell.outputs or {}) if src_cell is not None else {}
                return EngineResult(True, outputs={"step": str(dst), "mitcad": "",
                                                   "named_selections": up.get("named_selections") or [],
                                                   "bodies": [], "metrics": {}},
                                    message="STEP aktarıldı (parametresiz).")
            raise EngineError("MitCad belgesi (.mitcad) seçilmedi.")
        if not os.path.isfile(src):
            raise EngineError(f"MitCad belgesi bulunamadı: {src}")
        cli = cli_path(ctx.settings)
        if not os.path.isfile(cli):
            raise EngineError(f"mitcad-cli bulunamadı: {cli} (Seçenekler > MitCad dizini)")
        step = ctx.workdir / STEP_OUT
        step.unlink(missing_ok=True)
        units = parameter_units(src)
        script = set_commands(self.values(ctx), units, ctx.log)
        script.append({"cmd": "recompute"})
        exp: dict = {"cmd": "export", "path": str(step), "format": "step",
                     "schema": st.get("step_schema") or "ap214"}
        if st.get("bodies"):
            exp["bodies"] = list(st["bodies"])
        elif st.get("visible_only", True):
            exp["visible"] = True                      # yalnız görünen gövdeler (yardımcı gövdeler STEP'e gitmez)
        script.append(exp)
        sp = ctx.workdir / SCRIPT
        write_json_atomic(sp, script)
        check_cancel(ctx)
        lines: list[str] = []
        cmd = [cli, "run", str(sp), "--open", str(src), "--json", "--properties"]
        if st.get("density"):
            cmd += ["--density", fmt_num(st["density"])]
        rc = run_process(cmd, cwd=ctx.workdir, env=cli_env(ctx.settings), log=lambda s: None, cancel=ctx.cancel,
                         capture=lines, echo=False)
        check_cancel(ctx)
        report = extract_json(lines)
        if rc != 0 or report is None:
            tail = " | ".join([ln for ln in lines if ln.strip() and not ln.lstrip().startswith(("{", "}", "\""))][-4:])
            raise EngineError(f"mitcad-cli başarısız (kod {rc}): {tail or 'rapor okunamadı'}")
        bodies, metrics, failed, warns = summarize(report)
        for w in warns:
            ctx.log("UYARI: " + w)
        if failed and not st.get("allow_feature_errors"):
            raise EngineError("MitCad özellikleri yeniden hesaplanamadı: " + "; ".join(failed[:5]))
        if not step.is_file() or step.stat().st_size == 0:
            raise EngineError("STEP dosyası üretilmedi (dışa aktarılacak gövde yok mu? Görünen gövde olmalı).")
        ctx.log(f"MitCad: {len(bodies)} gövde, hacim {metrics['volume_mm3']:.6g} mm^3 → {step}")
        named = named_selections(report, step, ctx.log)
        metrics["n_named_selections"] = float(len(named))
        if named:
            ctx.log(f"MitCad: {len(named)} adlandırılmış yüz: " + ", ".join(n["name"] for n in named))
        outputs = {"step": str(step), "mitcad": str(src), "named_selections": named, "bodies": bodies,
                   "metrics": metrics, "mitcad_sha": json_content_sha256(src) or "", "mitcad_script": script}
        msg = "STEP üretildi"
        if failed:
            msg += f"; {len(failed)} özellik hatalı (allow_feature_errors)"
        return EngineResult(True, outputs=outputs, out_params=dict(metrics), message=msg)

    # ------------------------------------------------------------------ düzenle
    auto_update_after_edit = True
    live_collect = True
    edit_volatile_keys = ("saved_at",)

    def stamp_path(self, ctx) -> Path:
        return ctx.workdir / STAMP

    def edit(self, ctx):
        src = self.source_doc(ctx)
        if not src:
            for c in ctx.inputs:
                o = getattr(c, "outputs", None) or {}
                s = (getattr(c, "settings", None) or {}).get("path") or o.get("step") or ""
                if s:
                    ctx.log(f"Geometri kaynağı ilişkili uygulamada açılıyor: {s}")
                    _base.open_with_system(s)
                    return None
            raise EngineError("Geometri kaynağı yok: hücreye bir MitCad belgesi seçin ya da Dış Veri bağlayın.")
        exe = gui_path(ctx.settings)
        if not os.path.isfile(exe):
            raise EngineError(f"mitcad.exe bulunamadı: {exe} (Seçenekler > MitCad dizini)")
        doc = Path(src)
        write_json_atomic(self.stamp_path(ctx), {"doc": str(doc), "stamp": file_stamp(doc),
                                                 "sha": json_content_sha256(doc)})
        try:
            current = {p["key"]: p["value"] for p in read_mitcad_parameters(doc)}
        except EngineError:
            current = {}
        sets: list[str] = []
        for k, v in self.values(ctx).items():
            if k not in current:
                continue
            a, b = num(current[k]), num(v)
            if a is not None and b is not None and abs(a - b) <= 1e-12 * max(1.0, abs(a)):
                continue
            sets += ["--set", f"{k}={fmt_num(v)}"]
        # --mcp-folder: canlı MCP bağlantısındaki asistan belgeyi yalnız bu hücre klasörüne kaydedebilsin (kullanıcı onayıyla)
        cmd = [exe, "--no-recovery", "--mcp-folder", str(doc.parent), *sets, str(doc)]
        ctx.log("MitCad açılıyor: " + _base.format_cmd(cmd))
        env = cli_env(ctx.settings)
        env["MITCAD_WORKBENCH_SAVE"] = "1"            # Kaydet değişiklik yokken de etkin (MiHAD MitCad derlemesi)
        proc = launch_gui(cmd, env=env, cwd=Path(exe).parent, log_path=ctx.workdir / "mitcad_gui.log")
        stamp = read_json_atomic(self.stamp_path(ctx), retries=1) or {}
        stamp["pid"] = getattr(proc, "pid", None)
        write_json_atomic(self.stamp_path(ctx), stamp)
        _LIVE.pop(str(ctx.workdir), None)
        return proc

    # ------------------------------------------------------------------ canlı izleme (MitCad penceresi)
    def edit_poll(self, ctx) -> list:
        """MitCad açıkken (yaklaşık 2 s'de bir): pencerede hücre belgesi dışında bir tasarım açıldıysa onu hücre
        belgesine al. Kaydedilmiş bir .mitcad açıldıysa (Dosya > Aç) içeriği hücre belgesine kopyalanır ve kullanıcı o
        dosyayı her kaydettiğinde yeniden kopyalanır; hiç kaydedilmemiş bir tasarım (STEP / IGES / f3d ... içe
        aktarımı) önce MitCad'e hücre klasörüne kaydettirilir. Hücre belgesi değişince olağan kayıt akışı
        (collect_edit -> otomatik güncelleme -> ağ hücresine aktarım) çalışır. Dönen: [(düzey, ileti)]."""
        if os.environ.get("MTAGWB_MITCAD_LIVE", "1").strip() in ("0", "false", "no", "hayir"):
            return []
        key = str(ctx.workdir)
        st = _LIVE.setdefault(key, {"next": 0.0, "fails": 0, "client": None, "said": set()})
        now = time.monotonic()
        if now < st["next"]:
            return []
        st["next"] = now + LIVE_PERIOD
        stamp = read_json_atomic(self.stamp_path(ctx), retries=1)
        if not isinstance(stamp, dict):
            return []
        doc = Path(stamp.get("doc") or self.source_doc(ctx))
        client = st.get("client")
        if client is None or not client.connected:
            client = _live.connect_instance(stamp.get("pid"), folder=doc.parent)
            st["client"] = client
            if client is None:
                st["fails"] += 1
                st["next"] = now + min(LIVE_PERIOD * (1 + st["fails"]), 10.0)
                return []
            st["fails"] = 0
        try:
            docs, _folders = client.documents()
        except _live.LiveError:
            client.close()
            return []
        return self._follow_document(ctx, client, docs, doc, stamp, st)

    def _follow_document(self, ctx, client, docs, doc: Path, stamp: dict, st: dict) -> list:
        msgs: list = []

        def say(level, text):
            if text not in st["said"]:              # aynı uyarı her turda yinelenmesin
                st["said"].add(text)
                msgs.append((level, text))
        cur = _live.pick_document(docs)
        if cur is None or cur.get("busy"):
            return msgs
        path = cur.get("path")
        if path and _live.same_path(path, doc):
            return msgs                                 # hücre belgesi: olağan Ctrl+S akışı
        if not path:
            # hiç kaydedilmemiş tasarım (içe aktarılmış STEP vb.): hücre klasörüne kaydettir
            if not _live.document_modified(cur) or cur.get("editable") is False:
                return msgs
            target = doc.parent / untitled_name(cur.get("name"), doc.name)
            try:
                res = client.call("document_save", {"document": cur.get("document"), "path": str(target),
                                                    "overwrite": True})
            except _live.LiveError as exc:
                say("warning", f"MitCad'deki kaydedilmemiş tasarım hücre klasörüne kaydedilemedi: {exc}")
                return msgs
            path = str(res.get("path") or target)
            msgs.append(("info", f"MitCad'de içe aktarılan tasarım kaydedildi: {path}"))
        src = Path(path)
        if src.suffix.lower() != ".mitcad" or not src.is_file() or not settled(src, age=0.5):
            return msgs
        sha = json_content_sha256(src)
        if not sha or (stamp.get("source") == str(src) and stamp.get("source_sha") == sha):
            return msgs
        if any(_live.same_path(d.get("path"), doc) and _live.document_modified(d) for d in docs):
            say("warning", f"MitCad'de {src.name} açık, ama hücre belgesi {doc.name} başka bir pencerede kaydedilmemiş "
                           "değişikliklerle açık: önce onu kaydedin ya da kapatın")
            return msgs
        try:
            load_doc(src)
        except EngineError as exc:
            say("warning", str(exc))
            return msgs
        if sha != json_content_sha256(doc):
            _backup(doc)
            tmp = doc.with_name(doc.name + ".wb_tmp")
            shutil.copyfile(src, tmp)
            os.replace(tmp, doc)
            first = stamp.get("source") != str(src)
            msgs.append(("info", (f"MitCad'de açılan {src.name} hücre belgesine alındı" if first else
                                  f"{src.name} kaydedildi, hücre belgesine alındı") +
                         " — geometri güncellenip ağ hücresine aktarılacak"))
        cur_stamp = read_json_atomic(self.stamp_path(ctx), retries=1) or stamp
        cur_stamp.update({"source": str(src), "source_sha": sha})
        write_json_atomic(self.stamp_path(ctx), cur_stamp)
        stamp.update({"source": str(src), "source_sha": sha})
        return msgs

    def edit_changed(self, ctx) -> bool:
        stamp = read_json_atomic(self.stamp_path(ctx), retries=1)
        if not isinstance(stamp, dict):
            return False
        doc = Path(stamp.get("doc") or self.source_doc(ctx))
        return stamp.get("stamp") != file_stamp(doc) and settled(doc)

    def end_edit(self, ctx) -> None:
        st = _LIVE.pop(str(ctx.workdir), None)
        if st and st.get("client") is not None:
            st["client"].close()
        self.stamp_path(ctx).unlink(missing_ok=True)

    def edit_settings_changed(self, ctx, new) -> bool:
        return bool(new)

    def collect_edit(self, ctx):
        """MitCad'de kaydedildi ve belge İÇERİĞİ değiştiyse yeni ayarlar; değilse None."""
        stamp = read_json_atomic(self.stamp_path(ctx)) or {}
        doc = Path(stamp.get("doc") or self.source_doc(ctx))
        if not doc.is_file():
            return None
        now = file_stamp(doc)
        if stamp and stamp.get("stamp") == now:
            return None
        sha = json_content_sha256(doc)
        same = bool(sha) and sha == stamp.get("sha")
        if stamp:
            stamp.update({"stamp": now, "sha": sha})
            write_json_atomic(self.stamp_path(ctx), stamp)
        if same:
            ctx.log("MitCad kaydı: belge içeriği değişmedi, yeniden üretim gerekmiyor")
            return None
        try:
            snap = read_mitcad_parameters(doc)
        except EngineError as exc:
            ctx.log(f"UYARI: {exc}")
            snap = []
        values = {p["key"]: p["value"] for p in snap if isinstance(p["value"], (int, float))}
        return {"param_values": values, "parameters_snapshot": snap, "saved_at": _now_iso()}

    def open_results(self, ctx) -> None:
        step = (ctx.cell.outputs or {}).get("step")
        if step and os.path.isfile(step):
            exe = gui_path(ctx.settings)
            if os.path.isfile(exe):
                launch_gui([exe, "--no-recovery", step], env=cli_env(ctx.settings), cwd=Path(exe).parent)
            else:
                _base.open_with_system(step)
