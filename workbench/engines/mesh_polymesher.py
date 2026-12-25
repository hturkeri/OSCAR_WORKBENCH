"""Ağ hücresi: polyMesher v30 (C++ exe + PyQt5 arayüzü).

Gerçek arayüzler (ref/Claude_Mesher_BL):
* `polyMesher.exe --list geometry.step` (ve GUI'nin kullandığı `--tessellate geometry.step cad.vtk`) stdout'a
  `BBOX`, `VOLUME`, `FACE <id> <tür> <alan> <cx> <cy> <cz> <STEP-yüz-adı>` satırlarını yazar.
* cfg'de yama `patch <ad> [type <tip>] [faces <id...>] [label <lab...>]` (polyMesher.cpp ~1242-1256, ~8460): `label`,
  STEP yüz adıyla ALT DİZE eşleşmesidir, satırlar sırayla uygulanır (sonraki ezer), eşleşmeyenler `defaultPatch`.
  Varsayılan kip `label` (`patch <ad> type <tip> label <ad>`, ad uzunluğuna göre artan sırada); ayar
  `patch_mode="faces"` eski FACE-numarası eşlemesini kullanır (`--list` zorunlu).
* `polyMesher.exe case.cfg`; stdout'ta `[STAGE]`, `[TETQ]`, `[POLYQ]`, son satır `RESULT: ...`.
* Arayüz: `python polymesher_gui.py [project.json]`. v30 kopyasında `DESIGNLOOP_SAVE_TO` kancası YOK (docs/BILESEN_EKSIKLERI.md);
  kanca varsa o dosya, yoksa GUI'nin "Projeyi kaydet" ile yazdığı project.json okunur.
* GUI'de üretilen ağın benimsenmesi (ANSYS Meshing gibi): GUI kaydederken proje dosyasına `workflow` kaydı yazar
  (görev durumları + hacim ağının üretildiği ayar parmak izi ve `polyMesh/faces` dosya damgası; v29+). Kaydedilen
  ayarlar ağı üreten ayarlarla aynıysa, ağ geçerliyse (`status[Hacim]=="done"`, `polyMesher_kayit.json` sonuç
  "tamam") ve geometri ağın üretildiği geometriyle aynıysa (`girdi.sha256` / açılıştaki STEP özeti) ağ hücre çıktısı
  olarak benimsenir (`edit_outcome`), polyMesher yeniden çalıştırılmaz. Aksi hâlde hücre "güncelleme gerekiyor" olur;
  ağ üretimi otomatik başlatılmaz.
* Yerel yeniden ağlama (hücre ayarı `yerel_yeniden_ag: otomatik`; varsayılan `kapali` = akış aynen eskisi): güncelleme
  `<mesher_dir>/pmyerel` paketinin `yerel_ag` işleviyle yapılır; CAD değişikliğinden sonra yalnız değişen bölge
  ağlanır, birleşik ağ doğrudan `foamCase`'e yazılır (`constant/polyMesh/hucreEslesme`, `constant/polyMesh.onceki`),
  durum `<hücre>/yerel_durum/` altında güncellemeler arasında kalır. HPC'de, `--faces-json` / `--split` kipleri olmayan
  eski exe ile ya da paket yoksa nedeni günlüğe yazılıp normal akışa dönülür. Belge:
  `bilesenler/polymesher/docs/yerel_yeniden_ag.md` bölüm 4a.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path

from workbench.core import fsutil, hpc
from workbench.core.registry import CellType

from . import mesher_cfg as mc
from .base import (gui_python_exe, CellEngine, EditOutcome, EngineContext, EngineError, EngineResult, check_cancel, file_sha256,
                   file_stamp, find_exe, guarded, launch_gui, publish, read_json_atomic, reset_dir, run_process, settled,
                   text_sha256, tool_setting, upstream_output, write_json_atomic)
from .foamtools import has_polymesh, patches_of, read_counts, read_regions, region_patches

STAGE = ".pm_stage"
SURF = "surface.pmsurf"
EDIT_STAMP = ".pm_edit_stamp.json"          # düzenleme açılışındaki dosya damgaları / ayar ve geometri özetleri
GUI_T_VOLUME = 6                            # polymesher_gui görev sırası: T_IMPORT ... T_VOLUME
GUI_RECORD = "polyMesher_kayit.json"        # polyMesher yeniden üretilebilirlik kaydı (ağ klasöründe)
_GUI_STATE_DROP = ("geometry", "workdir", "workflow")   # hücre ayarlarına yazılmayan GUI durum anahtarları
_GENERIC_LABEL = __import__("re").compile(r"^((face|f|surface|s)[_ .\-]?\d+|(scdoc|sab):.*)$", __import__("re").I)


def has_gui_modules() -> bool:
    """Workbench'in kendi ortamında polyMesher arayüzünün bağımlılıkları (PyQt5, vtk) var mı?"""
    import importlib.util
    try:
        return all(importlib.util.find_spec(m) is not None for m in ("PyQt5", "vtk"))
    except (ImportError, ValueError):
        return False


_VERSION_CACHE: dict = {}


def mesher_version(backend: str) -> str | None:
    """`polyMesher --version` çıktısındaki sürüm ("33.6"); desteklemeyen eski exe ya da hata -> None.
    Exe yolu + boyut + değişiklik zamanına göre önbelleğe alınır."""
    import re
    import subprocess
    try:
        stt = os.stat(backend)
    except OSError:
        return None
    key = (os.path.abspath(backend), stt.st_size, int(stt.st_mtime))
    if key in _VERSION_CACHE:
        return _VERSION_CACHE[key]
    ver = None
    try:
        kw = {"creationflags": 0x08000000} if os.name == "nt" else {}      # CREATE_NO_WINDOW
        p = subprocess.run([backend, "--version"], capture_output=True, text=True, timeout=15, **kw)
        m = re.search(r"polyMesher v(\d+(?:\.\d+)*)", p.stdout or "")
        if p.returncode == 0 and m:
            ver = m.group(1)
    except (OSError, subprocess.SubprocessError, ValueError):
        ver = None
    _VERSION_CACHE[key] = ver
    return ver


# --------------------------------------------------------------------------------------------- yerel yeniden ağ
YEREL_KEY = "yerel_yeniden_ag"              # hücre ayarı: "kapali" (varsayılan) | "otomatik"
YEREL_AXIS_KEY = "yerel_bolge_eksen"        # isteğe bağlı sabit tasarım bölgesi: "x" | "y" | "z"
YEREL_PLANES_KEY = "yerel_bolge_konumlar"   # isteğe bağlı: bir ya da iki düzlem konumu (geometri birimi, `scale` öncesi)
YEREL_STATE = "yerel_durum"                 # hücre klasöründe pmyerel durum / önbellek dizini (güncellemeler arasında kalır)
YEREL_CONTEXT = "wb_baglam.json"            # durum dizininde: bu durumun anlattığı ağın kimliği (hücre ağıyla eşleşmeli)
YEREL_RECORD = "yerel_yeniden_ag.json"      # ağ klasöründe pmyerel sonuç kaydı
YEREL_CELL_MAP = "hucreEslesme"             # constant/polyMesh altında: yeni hücre -> önceki ağdaki hücre (-1 = yeni)
YEREL_PREVIOUS = "polyMesh.onceki"          # constant altında: üzerine yazılan önceki ağ
CHT_EXE_MARKER = b"polymesher-cht/1"        # çok bölgeli (region satırlı) ağı bilen polyMesher
YEREL_EXE_MARKERS = (b"--faces-json", b"--split")
_YEREL_ON = ("otomatik", "acik", "açık", "on", "true", "evet", "sabit", "1")
_YEREL_OFF = ("", "kapali", "kapalı", "off", "false", "hayir", "hayır", "0", "none")


def yerel_setting(st: dict | None) -> tuple[str, dict | None, list[str]]:
    """Hücre ayarlarından yerel yeniden ağ isteği: (kip, sabit_duzlemler, uyarılar).

    kip "kapali" | "otomatik". `yerel_bolge_eksen` + `yerel_bolge_konumlar` ikisi de geçerliyse sabit_duzlemler
    `{"eksen": "x", "konumlar": [a, b]}` olur (pmyerel `sabit_duzlemler`); yoksa None (bölge otomatik seçilir)."""
    st = st or {}
    warns: list[str] = []
    raw = st.get(YEREL_KEY)
    if isinstance(raw, bool):
        mode = "otomatik" if raw else "kapali"
    else:
        v = str(raw if raw is not None else "").strip().lower()
        if v in _YEREL_OFF:
            mode = "kapali"
        elif v in _YEREL_ON:
            mode = "otomatik"
        else:
            mode = "kapali"
            warns.append(f"'{YEREL_KEY}' ayarı tanınmadı ({raw!r}); 'kapali' ya da 'otomatik' olmalı. Kapalı sayıldı.")
    if mode == "kapali":
        return mode, None, warns
    axis, planes = st.get(YEREL_AXIS_KEY), st.get(YEREL_PLANES_KEY)
    if axis in (None, "") and planes in (None, "", []):
        return mode, None, warns
    ax = str(axis or "").strip().lower()
    if isinstance(planes, str):
        planes = [t for t in planes.replace(";", " ").replace(",", " ").split() if t]
    elif isinstance(planes, (int, float)) and not isinstance(planes, bool):
        planes = [planes]
    try:
        pos = sorted({float(x) for x in (planes or [])})
    except (TypeError, ValueError):
        pos = []
    if ax not in ("x", "y", "z") or not 1 <= len(pos) <= 2:
        warns.append(f"sabit tasarım bölgesi ayarı geçersiz ({YEREL_AXIS_KEY}={axis!r}, {YEREL_PLANES_KEY}={planes!r}): "
                     "eksen x | y | z ve bir ya da iki farklı düzlem konumu gerekir. Bölge otomatik seçilecek.")
        return mode, None, warns
    return mode, {"eksen": ax, "konumlar": pos}, warns


_YEREL_EXE_CACHE: dict = {}


def exe_supports_yerel(backend: str) -> bool:
    """polyMesher'da yerel yeniden ağın gerektirdiği `--faces-json` ve `--split` kipleri var mı? (ikilide işaret dizesi
    aranır; exe çalıştırılmaz. Yol + boyut + değişiklik zamanına göre önbelleğe alınır.)"""
    try:
        stt = os.stat(backend)
        key = (os.path.abspath(backend), stt.st_size, int(stt.st_mtime))
        if key not in _YEREL_EXE_CACHE:
            with open(backend, "rb") as f:
                data = f.read()
            _YEREL_EXE_CACHE[key] = all(m in data for m in YEREL_EXE_MARKERS)
        return _YEREL_EXE_CACHE[key]
    except OSError:
        return False


def load_pmyerel(mesher_dir):
    """`<mesher_dir>/pmyerel` paketini içe aktarır (mesher dizini sys.path'te değildir; sys.path değiştirilmez).

    Dönüş: (modül, None) ya da (None, neden). Paket yoksa (eski bileşen kopyası) ya da bağımlılığı (numpy) eksikse
    neden Türkçe metindir. Başka bir dizinden yüklenmiş `pmyerel` varsa bu dizindeki ile değiştirilir."""
    import importlib.util
    pkg = Path(mesher_dir) / "pmyerel"
    init = pkg / "__init__.py"
    if not init.is_file():
        return None, f"pmyerel paketi bulunamadı: {pkg} (eski MiHAD Mesher bileşen kopyası)"
    cur = sys.modules.get("pmyerel")
    try:
        if cur is not None and getattr(cur, "__file__", None) and callable(getattr(cur, "yerel_ag", None)) \
                and os.path.samefile(cur.__file__, init):
            return cur, None
    except OSError:
        pass
    old = {k: sys.modules.pop(k) for k in list(sys.modules) if k == "pmyerel" or k.startswith("pmyerel.")}
    try:
        spec = importlib.util.spec_from_file_location("pmyerel", str(init), submodule_search_locations=[str(pkg)])
        mod = importlib.util.module_from_spec(spec)
        sys.modules["pmyerel"] = mod
        spec.loader.exec_module(mod)
        if not callable(getattr(mod, "yerel_ag", None)):
            raise ImportError("pmyerel.yerel_ag yok")
        return mod, None
    except Exception as exc:  # noqa: BLE001 - numpy yok, bozuk kopya ...: nedeniyle normal ağa dönülür
        for k in [k for k in sys.modules if k == "pmyerel" or k.startswith("pmyerel.")]:
            sys.modules.pop(k, None)
        sys.modules.update(old)
        return None, f"pmyerel paketi yüklenemedi ({type(exc).__name__}: {exc})"


class _YerelFallback(Exception):
    """Yerel yeniden ağ yapılamıyor: nedeni günlüğe yazılır, normal (tek parça) ağ akışı sürer."""


class _YerelLog:
    """pmyerel'in ilerleme satırlarını ve polyMesher günlük dosyalarını (durum/yeni/gunluk.txt, durum/bolgeler/b<i>/
    gunluk.txt) hücre günlüğüne ve polyMesher.log'a aktarır. İş parçacığı açmaz: pmyerel `gunluk` ve (süreç koşarken
    0,25 s'de bir çağrılan) `iptal` geri çağrıları çağıranın iş parçacığındadır."""

    def __init__(self, state: Path, log, log_file: Path):
        self.state, self.log = Path(state), log
        self.off: dict[Path, int] = {}
        self.buf: dict[Path, bytes] = {}
        try:
            self.fh = open(log_file, "w", encoding="utf-8", newline="\n")
        except OSError:
            self.fh = None
        self._mark_existing()

    def _files(self) -> list[Path]:
        out = [self.state / "yeni" / "gunluk.txt"]
        try:
            out += sorted((self.state / "bolgeler").glob("*/gunluk.txt"))
        except OSError:
            pass
        return out

    def _mark_existing(self) -> None:
        """Şu an var olan günlükler bitmiş koşulara aittir (yeniden gösterilmez); olmayanlar baştan izlenir."""
        self.off, self.buf = {}, {}
        for p in self._files():
            try:
                self.off[p] = os.stat(p).st_size
            except OSError:
                pass

    def _emit(self, line: str) -> None:
        self.log(line)
        if self.fh is not None:
            try:
                self.fh.write(line + "\n")
            except OSError:
                pass

    def message(self, line: str) -> None:
        """pmyerel `gunluk` geri çağrısı."""
        line = str(line)
        start = line.startswith("polyMesher:") and line.rstrip().endswith("...")
        if not start:
            self.pump(final=True)
        self._emit("[yerel ağ] " + line)
        if start:                      # yeni polyMesher koşusu: günlüğü henüz yok, eskiler bitmiş sayılır
            self._mark_existing()
        if self.fh is not None:
            try:
                self.fh.flush()
            except OSError:
                pass

    def pump(self, final: bool = False) -> None:
        from .base import decode_line
        for p in self._files():
            try:
                size = os.stat(p).st_size
            except OSError:
                continue
            o = self.off.get(p, 0)
            if size < o:
                o = 0
                self.buf.pop(p, None)
            if size == o:
                continue
            try:
                with open(p, "rb") as f:
                    f.seek(o)
                    data = f.read(size - o)
            except OSError:
                continue
            self.off[p] = o + len(data)
            data = self.buf.pop(p, b"") + data
            parts = data.split(b"\n")
            if parts[-1]:
                self.buf[p] = parts[-1]
            for raw in parts[:-1]:
                self._emit(decode_line(raw + b"\n"))
        if final:
            for p, rest in list(self.buf.items()):
                if rest.strip():
                    self._emit(decode_line(rest))
            self.buf = {}

    def close(self) -> None:
        self.pump(final=True)
        if self.fh is not None:
            try:
                self.fh.close()
            except OSError:
                pass
            self.fh = None


def _read_lines(p: Path) -> list[str]:
    try:
        return Path(p).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


class PolyMesherEngine(CellEngine):
    engine_id = "polymesher"
    cell_type = CellType.MESH
    title = "MiHAD Mesher"
    input_types = (CellType.GEOMETRY, CellType.EXTERNAL_DATA, CellType.MESH)
    #: update() ayrık hücre işçisinde (MiHAD kapansa da ağ üretimi sürer; CANLI_IZLEME_PLAN §3)
    detached_update = True

    # ------------------------------------------------------------------ yollar
    def mesher_dir(self, ctx) -> Path:
        return Path(tool_setting(ctx.settings, "mesher_dir"))

    def backend(self, ctx) -> str:
        env = os.environ.get("POLYMESHER", "")
        if env and os.path.isfile(env):
            return env
        return find_exe([self.mesher_dir(ctx)], "polyMesher")

    def gui_python(self, ctx) -> str:
        """polyMesher arayüzünü (PyQt5 + VTK) çalıştıracak Python. Öncelik: Seçenekler'de açıkça verilen yol >
        Workbench'in kendi ortamı (PyQt5 ve vtk içe aktarılabiliyorsa; PySide6 ile aynı ortamda durabilir, arayüz
        ayrı süreçtir) > <mesher_dir>/.venv > %USERPROFILE%/Downloads/Claude_Mesher_BL/.venv."""
        from workbench.core.settings import is_legacy_default
        p = tool_setting(ctx.settings, "mesher_python")
        if p and p not in ("python", "pythonw") and not (is_legacy_default("mesher_python", p)
                                                         and not os.path.isfile(p)):
            return gui_python_exe(p)
        if has_gui_modules():
            return gui_python_exe(sys.executable)
        dirs = [self.mesher_dir(ctx) / ".venv", Path.home() / "Downloads" / "Claude_Mesher_BL" / ".venv"]
        for d in dirs:
            for cand in (d / "Scripts" / "pythonw.exe", d / "Scripts" / "python.exe", d / "bin" / "python"):
                if cand.is_file():
                    return str(cand)
        raise EngineError("MiHAD Mesher arayüzü için Python ortamı bulunamadı (PyQt5 + vtk gerekli). Workbench klasöründeki "
                          "install_windows.bat'ı çalıştırın (PyQt5 kurar) ya da Seçenekler > MiHAD Mesher arayüzü "
                          "Python'a PyQt5 ve vtk kurulu bir python(w).exe yazın.")

    def gui_script(self, ctx) -> Path:
        gui = self.mesher_dir(ctx) / "polymesher_gui.py"
        if not gui.is_file():
            raise EngineError(f"MiHAD Mesher arayüzü bulunamadı: {gui} (Seçenekler > MiHAD Mesher dizini; gömülü kopya: "
                              "bilesenler\\polymesher)")
        return gui

    def _template(self, ctx) -> list[str]:
        txt = (ctx.cell.settings or {}).get("cfg_text")
        return mc.template_lines(txt if txt and txt.strip() else mc.DEFAULT_TEMPLATE)

    # ------------------------------------------------------------------ sözleşme
    def accepts(self, src) -> bool:
        if src.type in (CellType.GEOMETRY, CellType.MESH):
            return True
        if src.type == CellType.EXTERNAL_DATA:
            o = src.outputs or {}
            return (not o) or any(k in o for k in ("step", "foam_case", "fluent_msh"))
        return False

    def validate(self, ctx) -> list[str]:
        msgs = []
        if not os.path.isfile(self.backend(ctx)):
            msgs.append(f"polyMesher.exe bulunamadı: {self.backend(ctx)} (Seçenekler > MiHAD Mesher klasörü).")
        st = ctx.cell.settings or {}
        if st.get("cfg_text") is not None and not str(st["cfg_text"]).strip():
            msgs.append("cfg şablonu boş.")
        return msgs

    def available_parameters(self, ctx) -> list[dict]:
        lines = self._template(ctx)
        out = []
        for key, (label, unit) in {**mc.SCALAR_PARAMS, **mc.LAYER_PARAMS}.items():
            v = mc.get_param(lines, key)
            if v is None:
                continue
            out.append({"key": key, "name": label, "value": v, "unit": unit, "direction": "input"})
        metrics = (ctx.cell.outputs or {}).get("metrics", {}) or {}
        for key, label, unit in mc.OUTPUT_PARAMS:
            out.append({"key": key, "name": label, "value": metrics.get(key, 0.0), "unit": unit, "direction": "output"})
        return out

    # ------------------------------------------------------------------ yardımcılar
    FACE_CACHE = ".pm_yuz_onbellek.pkl"

    def _face_cache_key(self, ctx, backend: str, step: Path) -> str:
        _c, ident = upstream_output(ctx, "face_identities")
        try:
            bst = os.stat(backend)
            be = f"{bst.st_size}:{int(bst.st_mtime)}"
        except OSError:
            be = "?"
        idsha = file_sha256(Path(ident)) if ident and os.path.isfile(ident) else ""
        return "v2|" + file_sha256(step) + "|" + be + "|" + idsha

    def _list_faces(self, ctx, backend: str, step: Path) -> dict:
        """Yüz listesi ve STEP ad eşlemesi; aynı STEP (sha256) + aynı polyMesher için önbellekten.

        `--list` + `--tessellate` büyük geometrilerde onlarca saniye sürer ve hem güncellemede hem çift tıkta
        (GUI açılmadan önce) çalışıyordu; geometri değişmediyse sonuç yeniden kullanılır. Önbellek kaçarsa eski
        cad.vtk silinir (geometri değiştiyse bayat üçgenleme ile eşleme yapılmasın)."""
        import pickle
        cache = step.parent / self.FACE_CACHE
        key = self._face_cache_key(ctx, backend, step)
        info = self._face_cache_read(cache, key, step.parent)
        if info is not None:
            ctx.log("Yüz listesi önbellekten (geometri değişmedi): MiHAD Mesher --list/--tessellate atlandı")
            return info
        (step.parent / "cad.vtk").unlink(missing_ok=True)
        info = self._list_faces_uncached(ctx, backend, step)
        try:
            with open(cache, "wb") as fh:
                pickle.dump({"key": key, "info": info, "needs_vtk": (step.parent / "cad.vtk").is_file()}, fh)
        except OSError:
            pass
        return info

    @staticmethod
    def _face_cache_read(cache: Path, key: str, folder: Path):
        """Önbellekteki yüz listesi (anahtar tutuyorsa ve gereken cad.vtk duruyorsa), yoksa None."""
        import pickle
        try:
            with open(cache, "rb") as fh:
                data = pickle.load(fh)
            if isinstance(data, dict) and data.get("key") == key and (
                    not data.get("needs_vtk") or (folder / "cad.vtk").is_file()):
                return data["info"]
        except (OSError, EOFError, pickle.UnpicklingError, AttributeError, KeyError, TypeError, ValueError):
            pass
        return None

    def _list_faces_uncached(self, ctx, backend: str, step: Path) -> dict:
        _c, ident = upstream_output(ctx, "face_identities")
        if ident and os.path.isfile(ident):
            # SCDOC kaynağı: GUI'deki gibi --tessellate + face_identities -> "MATCH <yüz> <moniker>"
            shutil.copyfile(ident, step.parent / "face_identities.txt")
            lines: list[str] = []
            rc = run_process([backend, "--tessellate", step.name, "cad.vtk", "face_identities.txt"], cwd=step.parent,
                             log=ctx.log, cancel=ctx.cancel, capture=lines)
            check_cancel(ctx)
            info = mc.parse_face_lines(lines) if rc == 0 else {"faces": {}}
            if not info["faces"]:
                raise EngineError("MiHAD Mesher SCDOC geometrisini okuyamadı (FACE satırı yok).")
            info["match"] = mc.parse_match_lines(lines)
            return info
        lines = []
        rc = run_process([backend, "--list", step.name], cwd=step.parent, log=ctx.log, cancel=ctx.cancel, capture=lines)
        check_cancel(ctx)
        info = mc.parse_face_lines(lines) if rc == 0 else {"faces": {}}
        if not any(f.get("label") for f in info["faces"].values()):
            # GUI'nin kullandığı yol: --tessellate (aynı FACE satırları)
            lines = []
            rc = run_process([backend, "--tessellate", step.name, "cad.vtk"], cwd=step.parent, log=ctx.log,
                             cancel=ctx.cancel, capture=lines)
            check_cancel(ctx)
            info2 = mc.parse_face_lines(lines) if rc == 0 else {"faces": {}}
            if info2["faces"]:
                info = info2
        if not info["faces"]:
            raise EngineError("MiHAD Mesher geometriyi okuyamadı (FACE satırı yok): STEP dosyasını kontrol edin.")
        if not any(f.get("label") for f in info["faces"].values()):
            # Gmsh STEP yüz adlarını içe aktarmaz: persistCAD'in adlandırılmış seçimlerini geometrik olarak eşle
            info["geo_match"] = self._geometric_match(ctx, backend, step)
        return info

    def _geometric_match(self, ctx, backend: str, step: Path) -> dict:
        from .step_faces import match_named_faces, read_cad_vtk
        try:
            text = step.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return {}
        if "ADVANCED_FACE('" not in text.replace("ADVANCED_FACE('',", ""):
            return {}                                     # STEP'te adlı yüz yok
        vtk = step.parent / "cad.vtk"
        if not vtk.is_file():
            run_process([backend, "--tessellate", step.name, "cad.vtk"], cwd=step.parent, log=ctx.log,
                        cancel=ctx.cancel, capture=[])
            check_cancel(ctx)
        try:
            pts, tris, face = read_cad_vtk(vtk)
            got, warns = match_named_faces(text, pts, tris, face)
        except Exception as exc:  # noqa: BLE001 - eşleme yedektir; başarısızsa ad/etiket yolu sürer
            ctx.log(f"UYARI: STEP yüz adları geometrik olarak eşlenemedi: {exc}")
            return {}
        for w in warns:
            ctx.log("UYARI: " + w)
        if got:
            ctx.log("STEP yüz adları geometrik eşlendi: " + ", ".join(f"{n} -> {ids}" for n, ids in got.items()))
        return got

    def _wanted_names(self, ctx, faces: dict) -> list[str]:
        st = ctx.cell.settings or {}
        names: list[str] = []
        _c, ns = upstream_output(ctx, "named_selections")
        for s in ns or []:
            n = s.get("name") if isinstance(s, dict) else str(s)
            if n and n not in names:
                names.append(n)
        for n in (st.get("patch_map") or {}):
            if n not in names:
                names.append(n)
        if not names:       # adlandırılmış seçim bilgisi yok (Dış Veri STEP): STEP'teki anlamlı yüz adları
            for f in faces.values():
                lab = f.get("label", "").strip()
                if lab and not _GENERIC_LABEL.match(lab) and lab not in names:
                    names.append(lab)
        return names

    def _patches_for(self, ctx, info: dict):
        st = ctx.cell.settings or {}
        faces = info["faces"]
        if "match" in info:
            return self._patches_from_monikers(ctx, info)
        if info.get("geo_match"):
            return self._patches_from_geo(ctx, info)
        wanted = self._wanted_names(ctx, faces)
        labels: dict = {}
        if st.get("patch_mode", "label") == "label" and wanted:
            patches, labels, warns = mc.label_patches(wanted, st.get("patch_map"))
            for w in warns:
                ctx.log("UYARI: " + w)
            got, missing, unassigned = mc.replay_labels(faces, patches, labels)
            patches = [(n, t, got.get(n, [])) for n, t, _x in patches if n not in missing]
            labels = {n: l for n, l in labels.items() if n not in missing}
            if not got:          # --list etiket vermedi: doğrulanamaz, yamalar yine de yazılır
                missing = []
        else:
            patches, missing, unassigned = mc.assign_faces(faces, wanted, st.get("patch_map"))
        taken = {i for _, _, ids in patches for i in ids}
        # GUI durumundan gelen açık yüz numaralı bölgeler (adla eşleşemeyenler)
        have = {p[0] for p in patches}
        for z in st.get("zones", []) or []:
            tok = mc.patch_token(z["name"])
            ids = [i for i in z.get("faces", []) if i in faces and i not in taken]
            if tok in have or not ids:
                continue
            patches.append((tok, z.get("type", "wall"), ids))
            labels.pop(tok, None)
            taken.update(ids)
            have.add(tok)
            missing = [m for m in missing if mc.patch_token(m) != tok]
        unassigned = sorted(i for i in faces if i not in taken)
        return patches, missing, unassigned, labels

    def _drop_boi_faces(self, ctx, info, patches, unassigned):
        """BOI gövdelerinin (boiBody volume N) yalnız kendilerine ait yüzleri akışkan sınırı değildir: hiçbir yamaya
        girmez. Geometrik ad eşlemesi düzlemsel BOI yan yüzlerini (ör. periyodik düzlemdeki) yanlışlıkla bir yamaya
        katabiliyordu; polyMesher bunu 'face N belongs to the BOI volume' hatasıyla reddeder."""
        boi = set()
        for l in self._template(ctx) + list((ctx.cell.settings or {}).get("extra_cfg", []) or []):
            a = str(l).split()
            if len(a) >= 3 and a[0] == "boiBody" and a[1] == "volume":
                try:
                    boi.add(int(float(a[2])))
                except ValueError:
                    pass
        fv = info.get("facevol") or {}
        if not boi or not fv:
            return patches, unassigned
        drop = {f for f, vs in fv.items() if vs and set(vs) <= boi}
        if not drop:
            return patches, unassigned
        out = []
        for n, t, ids in patches:
            keep = [i for i in ids if i not in drop]
            gone = [i for i in ids if i in drop]
            if gone:
                ctx.log(f"Yama '{n}': BOI gövdesine ait {len(gone)} yüz çıkarıldı ({', '.join(map(str, gone))})")
            if keep:
                out.append((n, t, keep))
        return out, [i for i in unassigned if i not in drop]

    def _apply_default_patch(self, ctx, patches, unassigned, labels):
        """Üst geometri 'default_patch' ipucu verirse (Swirler Designer: 'wall_swirler') eşleşmeyen yüzler o yamaya
        katılır — step_faces analitik olmayan yüzleri (SURFACE_OF_REVOLUTION / LINEAR_EXTRUSION) eşleyemez. İpucu
        yoksa davranış değişmez (atanmamış yüzler varsayılan 'walls' yaması)."""
        _c, hint = upstream_output(ctx, "default_patch")
        if not hint or not unassigned:
            return patches, unassigned
        tok = mc.patch_token(str(hint))
        out, done = [], False
        for n, t, ids in patches:
            if n == tok:
                ids = sorted(set(ids) | set(unassigned))
                done = True
            out.append((n, t, ids))
        if not done:
            out.append((tok, "wall", sorted(unassigned)))
        labels.pop(tok, None)
        ctx.log(f"{len(unassigned)} eşleşmeyen yüz '{tok}' yamasına katıldı (geometri ipucu)")
        return out, []

    def _patches_from_geo(self, ctx, info: dict):
        """STEP adlı yüzlerinin geometrik eşlemesinden yüz numaralı yamalar."""
        st = ctx.cell.settings or {}
        pmap = st.get("patch_map") or {}
        faces, got = info["faces"], info["geo_match"]
        wanted = self._wanted_names(ctx, faces)
        used: set[int] = set()
        patches, missing = [], []
        for name in wanted or list(got):
            tok = mc.patch_token(name)
            ids = sorted(set(got.get(name, [])) - used)
            if tok == mc.DEFAULT_PATCH:
                continue
            if not ids:
                missing.append(tok)
                continue
            used.update(ids)
            patches.append((tok, pmap.get(tok) or mc.zone_type_from_name(tok), ids))
        unassigned = sorted(i for i in faces if i not in used)
        return patches, missing, unassigned, {}

    def _patches_from_monikers(self, ctx, info: dict):
        """SCDOC adlandırılmış seçimleri -> yüz numaralı yamalar (polymesher_gui._zones_from_named_selections)."""
        st = ctx.cell.settings or {}
        faces, match = info["faces"], info["match"]
        if match.get("error"):
            raise EngineError("SCDOC yüz eşleşmesi başarısız: " + match["error"])
        tag_of = match["tags"]
        _c, ns = upstream_output(ctx, "named_selections")
        pmap = st.get("patch_map") or {}
        used: set[int] = set()
        patches, missing = [], []
        for sel in ns or []:
            if not isinstance(sel, dict):
                continue
            tok = mc.patch_token(sel.get("name", ""))
            ids = sorted({tag_of[m] for m in sel.get("monikers") or [] if m in tag_of} - used)
            if tok == mc.DEFAULT_PATCH:          # GUI: varsayılan duvar bölgesi atanmamış yüzlerdir
                continue
            if not ids:
                missing.append(tok)
                continue
            used.update(ids)
            patches.append((tok, pmap.get(tok) or mc.zone_type_from_name(tok), ids))
        unassigned = sorted(i for i in faces if i not in used)
        ctx.log("Adlandırılmış seçimler: " + ", ".join(f"{n} ({t}, {len(i)} yüz)" for n, t, i in patches))
        return patches, missing, unassigned, {}

    # ------------------------------------------------------------------ güncelle
    @guarded
    def update(self, ctx) -> EngineResult:
        st = ctx.cell.settings or {}
        _c, step_src = upstream_output(ctx, "step")
        if not step_src:
            # Dış Veri'den hazır ağ: olduğu gibi geçir
            _c2, fc = upstream_output(ctx, "foam_case")
            _c3, fm = upstream_output(ctx, "fluent_msh")
            if fc or fm:
                return self._passthrough(ctx, fc, fm)
            raise EngineError("Üst hücrede STEP geometrisi yok (önce geometriyi güncelleyin).")
        backend = self.backend(ctx)
        if not os.path.isfile(backend):
            raise EngineError(f"polyMesher.exe bulunamadı: {backend}")
        wd = ctx.workdir
        wd.mkdir(parents=True, exist_ok=True)
        step = wd / "geometry.step"
        shutil.copyfile(step_src, step)
        publish(ctx, phase="prepare", gui_ready=False)
        info = self._list_faces(ctx, backend, step)
        patches, missing, unassigned, labels = self._patches_for(ctx, info)
        patches, unassigned = self._apply_default_patch(ctx, patches, unassigned, labels)
        patches, unassigned = self._drop_boi_faces(ctx, info, patches, unassigned)
        for m in missing:
            ctx.log(f"UYARI: adlandırılmış seçim '{m}' STEP yüz adlarında bulunamadı (yama oluşturulmadı)")
        lines, bad = mc.apply_params(self._template(ctx), ctx.params or {})
        for k in bad:
            ctx.log(f"UYARI: parametre '{k}' cfg'ye uygulanamadı")
        # BOI... adlı katılar akış hacmi değil etki gövdesi: boiBody volume satırı, yüzleri yama değil (pmgui.boi_auto)
        lines, patches, unassigned, notes = mc.apply_auto_boi(info, lines, patches, unassigned, self.mesher_dir(ctx), step)
        for n in notes:
            ctx.log(n)
        wall_names = [n for n, t, _ in patches if t == "wall"] + ([mc.DEFAULT_PATCH] if unassigned else [])
        lines = mc.resolve_walls(lines, wall_names)
        mode, nproc = self.run_loc(ctx)
        prof = hpc.load_profile(ctx.settings) if mode == "hpc" else None
        lines, omp = self._apply_threads(lines, mode, nproc, prof)
        ctx.log("Çalıştırma konumu: " + hpc.describe(mode, nproc, prof))
        fluent = bool(st.get("fluent", True))
        extra = list(st.get("extra_cfg", []) or [])
        regions = mc.regions_of(lines + extra)
        if regions:
            if (mc.state_from_cfg(lines, st.get("state") or {}).get("regions") or {}).get("pending"):
                raise EngineError("Bölge türleri (akışkan / katı) henüz polyMesher'ın önerisi: ağ hücresini açıp geometri adımında "
                                  "'Öneriyi Onayla'ya basın ve kaydedin.")
            self._check_regions(ctx, backend, mode)
            fluent = False                   # çok bölgeli ağ yalnız OpenFOAM biçiminde yazılır
            ctx.log("Çok bölgeli ağ (CHT): " + ", ".join(
                f"{r['name']} ({'akışkan' if r['type'] == 'fluid' else 'katı'})" for r in regions))
        # yüzey ağı yeniden kullanımı (polyMesher parmak izini kendisi doğrular)
        ver = mesher_version(backend)
        ctx.log(f"polyMesher sürümü: {ver or 'bilinmiyor (exe --version desteklemiyor; v33.6 öncesi)'} ({backend})")
        # yerel yeniden ağ (ayar kapalıysa aşağıdaki akış aynen eskisi gibidir)
        yerel_mode, yerel_planes, yerel_warns = yerel_setting(st)
        for w in yerel_warns:
            ctx.log("UYARI: " + w)
        yerel_note = None
        if yerel_mode != "kapali" and regions:
            yerel_note = "çok bölgeli ağda yerel yeniden ağ desteklenmiyor"
            ctx.log(f"NOT: {yerel_note}; bütün bölgeler ağlanacak")
        elif yerel_mode != "kapali":
            try:
                return self._update_yerel(ctx, backend=backend, mode=mode, omp=omp, lines=lines, patches=patches,
                                          labels=labels, unassigned=unassigned, info=info, fluent=fluent, ver=ver,
                                          planes=yerel_planes)
            except _YerelFallback as exc:
                yerel_note = str(exc)
                ctx.log(f"UYARI: yerel yeniden ağ yapılamıyor, normal (tek parça) ağ üretilecek: {yerel_note}")
        reuse = not regions and self._supports_reuse(backend)
        surface_load = None
        if reuse:
            cand = wd / SURF
            _c4, up_surf = upstream_output(ctx, "surface_file", types=(CellType.MESH,))
            if not cand.is_file() and up_surf and os.path.isfile(up_surf):
                shutil.copyfile(up_surf, cand)
            if cand.is_file():
                surface_load = SURF
        user_cfg = mc.build_cfg(lines, geometry="geometry.step", patches=patches, labels=labels,
                                output_openfoam="foamCase",
                                output_fluent="mesh.msh" if fluent else None, bbox=info.get("bbox"),
                                extra=extra, surface_load=surface_load)
        (wd / "mesh.cfg").write_text("\n".join(user_cfg) + "\n", encoding="utf-8")
        try:   # izleme penceresi bu koşunun TÜM ayarlarını göstersin (bölgeler, yerel boyutlar, BOI, periyodik)
            self._write_watch_project(ctx, run_lines=user_cfg, patches=patches)
        except Exception as exc:  # noqa: BLE001
            ctx.log(f"NOT: izleme proje dosyası yazılamadı: {exc}")
        stage = reset_dir(wd / STAGE)
        run_cfg = mc.build_cfg(lines, geometry="geometry.step", patches=patches, labels=labels,
                               output_openfoam=f"{STAGE}/foamCase",
                               output_fluent=f"{STAGE}/mesh.msh" if fluent else None, bbox=info.get("bbox"),
                               extra=extra, surface_load=surface_load,
                               surface_save=f"{STAGE}/{SURF}" if reuse else None)
        (stage / "mesh.cfg").write_text("\n".join(run_cfg) + "\n", encoding="utf-8")
        ctx.log(f"cfg yazıldı: {wd / 'mesh.cfg'} ({len(patches)} adlı yama, atanmamış yüz: {len(unassigned)})")
        t0 = time.monotonic()
        out_lines: list[str] = []
        if mode == "hpc":
            rc = self._run_hpc(ctx, prof, wd, nproc, surface_load, out_lines)
        else:
            publish(ctx, phase="mesh", gui_ready=True, log=wd / "polyMesher.log", result_dir=wd / "foamCase")
            rc = run_process([backend, f"{STAGE}/mesh.cfg"], cwd=wd, env=self._env(ctx, omp), log=ctx.log,
                             cancel=ctx.cancel, capture=out_lines, log_file=wd / "polyMesher.log")
        check_cancel(ctx)
        parsed = mc.parse_mesher_log(out_lines)
        verdict = parsed["verdict"]
        if rc != 0 or not parsed["result"] or verdict in ("invalid", "unknown", None):
            why = parsed["result"] or ("; ".join(parsed["errors"][-2:]) or f"çıkış kodu {rc}")
            raise EngineError(f"MiHAD Mesher başarısız: {why}")
        if regions:
            if read_regions(stage / "foamCase") is None:
                raise EngineError("MiHAD Mesher bölge ağlarını üretmedi (foamCase/constant/cht_ag.json yok).")
            shutil.rmtree(stage / "foamCase" / "cht_bolge", ignore_errors=True)   # ara dosyalar (yüz kayıtları, bölge CAD'i)
        elif not has_polymesh(stage / "foamCase"):
            raise EngineError("MiHAD Mesher polyMesh üretmedi (foamCase/constant/polyMesh yok).")
        # sahnelenen çıktıları yerine taşı (başarısız koşu önceki çıktıyı bozmaz)
        self._commit(stage / "foamCase", wd / "foamCase")
        fluent_path = None
        if fluent and (stage / "mesh.msh").is_file():
            fsutil.replace(stage / "mesh.msh", wd / "mesh.msh")
            fluent_path = str(wd / "mesh.msh")
        surf_path = None
        if (stage / SURF).is_file():
            fsutil.replace(stage / SURF, wd / SURF)
        if (wd / SURF).is_file():
            surf_path = str(wd / SURF)
        shutil.rmtree(stage, ignore_errors=True)
        hints = {n: t for n, t, _ in patches}
        hints[mc.DEFAULT_PATCH] = "wall"
        cht = read_regions(wd / "foamCase") if regions else None
        plist = region_patches(wd / "foamCase", cht, hints) if cht else patches_of(wd / "foamCase", hints)
        counts = {} if cht else read_counts(wd / "foamCase")
        s = parsed["summary"]
        cells = int(s.get("cells") or counts.get("nCells") or 0)
        metrics = {"cells": float(cells)}
        if "nonOrthoMax" in s:
            metrics["non_orthogonality_max"] = s["nonOrthoMax"]
        if "skewnessMax" in s:
            metrics["skewness_max"] = s["skewnessMax"]
        if "min" in parsed["polyq"]:
            metrics["orthogonal_quality_min"] = float(parsed["polyq"]["min"])
        if parsed["tetq"] and "min" in parsed["tetq"][0]:
            metrics["tet_quality_min"] = float(parsed["tetq"][0]["min"])
        outputs = {"foam_case": str(wd / "foamCase"), "fluent_msh": fluent_path, "patches": plist, "cells": cells,
                   "step": str(step), "surface_file": surf_path, "metrics": metrics, "cfg": str(wd / "mesh.cfg"),
                   "verdict": verdict, "mesher_version": ver,
                   "named_selections": [{"name": n, "kind": "patch", "status": t} for n, t, _ in patches]}
        msg = f"{cells} hücre, {len(plist)} yama ({time.monotonic() - t0:.0f} s)"
        if cht:
            outputs["regions"], outputs["interfaces"] = self._region_outputs(cht)
            msg = f"{len(cht['regions'])} bölge, {len(cht['interfaces'])} ortak duvar, " + msg
        if verdict == "valid_limits_exceeded":
            msg += f"; kalite sınırları aşıldı: {parsed['result']}"
        if any("using layerMethod legacy" in l for l in out_lines):
            outputs["bl_legacy_fallback"] = True
            ctx.log("UYARI: periyodik yamalar nedeniyle sınır tabakası eski yöntemle (poly ağından SONRA) eklendi; "
                    "BL-çekirdek geçişi BL-önce yönteminden daha zayıf olabilir.")
            msg += "; BL eski yöntemle (periyodik)"
        if yerel_note:
            outputs["yerel_ag"] = {"kip": "tam", "yerel": "hayir", "neden": [yerel_note], "hucre_eslesme": None,
                                   "onceki_ag": None}
            msg += f"; yerel yeniden ağ yapılmadı (tek parça ağ): {yerel_note}"
        return EngineResult(True, outputs=outputs, out_params=dict(metrics), message=msg)

    # ------------------------------------------------------------------ yerel yeniden ağ (pmyerel)
    def yerel_state_dir(self, ctx) -> Path:
        return ctx.workdir / YEREL_STATE

    @staticmethod
    def _mesh_identity(case: Path) -> dict | None:
        """Ağın ucuz kimliği: points SHA-256 + faces / owner boyutları (yerel durum bu ağı mı anlatıyor?)."""
        pm = Path(case) / "constant" / "polyMesh"
        try:
            return {"points_sha256": file_sha256(pm / "points"), "faces": os.stat(pm / "faces").st_size,
                    "owner": os.stat(pm / "owner").st_size}
        except OSError:
            return None

    def _update_yerel(self, ctx, *, backend, mode, omp, lines, patches, labels, unassigned, info, fluent, ver,
                      planes) -> EngineResult:
        """Ayar açıkken ağ üretimi: `pmyerel.yerel_ag` (tam / bolgeli_ilk / yerel / ayni kararını kendisi verir).

        Yapılamıyorsa (HPC, eski exe, paket yok, beklenmeyen hata) `_YerelFallback` atar; çağıran normal akışı sürdürür.
        Birleşik ağ doğrudan `foamCase` içine yazılır (sahneleme yok): pmyerel önceki ağı ancak yenisi hazır olunca
        `constant/polyMesh.onceki`'ye taşır, başarısız koşu önceki çıktıyı bozmaz."""
        st = ctx.cell.settings or {}
        wd = ctx.workdir
        if mode == "hpc":
            raise _YerelFallback("çalıştırma konumu HPC: yerel yeniden ağ yalnız bu bilgisayarda (seri / paralel) koşar")
        if not exe_supports_yerel(backend):
            raise _YerelFallback(f"bu polyMesher sürümünde yerel yeniden ağın gerektirdiği --faces-json / --split kipleri "
                                 f"yok ({backend}); polyMesher'ı güncel kaynaktan yeniden derleyin")
        pmy, why = load_pmyerel(self.mesher_dir(ctx))
        if pmy is None:
            raise _YerelFallback(why)
        # yamalar yüz numarasıyla (pmyerel `patch ... label` satırını bölgelere taşıyamaz); numarası bilinmeyen
        # (--list etiket vermedi) yama label ile kalır -> pmyerel nedenini söyleyip tam ağ yapar
        ylabels = {n: labels[n] for n, _t, ids in patches if not ids and labels.get(n)}
        extra = list(st.get("extra_cfg", []) or [])
        cfg = mc.build_cfg(lines, geometry="geometry.step", patches=patches, labels=ylabels, output_openfoam="foamCase",
                           output_fluent=None, bbox=info.get("bbox"), extra=extra)
        (wd / "mesh.cfg").write_text("\n".join(cfg) + "\n", encoding="utf-8")
        try:
            self._write_watch_project(ctx, run_lines=cfg, patches=patches)
        except Exception as exc:  # noqa: BLE001
            ctx.log(f"NOT: izleme proje dosyası yazılamadı: {exc}")
        ctx.log(f"cfg yazıldı: {wd / 'mesh.cfg'} ({len(patches)} adlı yama, atanmamış yüz: {len(unassigned)})")
        notes: list[str] = []
        if fluent:
            notes.append("Fluent .msh yerel yeniden ağlamada yazılmaz (birleşik .msh üretilmez)")
            ctx.log("NOT: yerel yeniden ağlama açıkken Fluent .msh yazılmaz ('fluent' ayarı yok sayıldı). Fluent çıktısı "
                    f"gerekiyorsa '{YEREL_KEY}: kapali' yapın.")
        foam = wd / "foamCase"
        state = self.yerel_state_dir(ctx)
        self._yerel_check_state(ctx, state, foam)
        ctx.log("Yerel yeniden ağlama: " + ("sabit tasarım bölgesi (%s = %s)" % (
            planes["eksen"], ", ".join("%g" % x for x in planes["konumlar"])) if planes else "otomatik (değişen bölge "
            "önceki geometriyle karşılaştırılarak bulunur)") + f"; durum dizini: {state}")
        t0 = time.monotonic()
        publish(ctx, phase="mesh", gui_ready=True, log=wd / "polyMesher.log", result_dir=foam)
        pump = _YerelLog(state, ctx.log, wd / "polyMesher.log")

        def cancelled() -> bool:
            pump.pump()
            return ctx.cancel is not None and ctx.cancel.is_set()

        env = self._env(ctx, omp)
        saved = {k: os.environ.get(k) for k in ("PATH", "OMP_NUM_THREADS")}
        try:
            for k in saved:
                if k in env:
                    os.environ[k] = env[k]
            try:
                res = pmy.yerel_ag(backend, wd / "mesh.cfg", state, sabit_duzlemler=planes, gunluk=pump.message,
                                   iptal=cancelled)
            except Exception as exc:  # noqa: BLE001 - pmyerel'de beklenmeyen hata: normal ağ akışına dön
                check_cancel(ctx)
                raise _YerelFallback(f"pmyerel beklenmeyen hata verdi ({type(exc).__name__}: {exc})") from exc
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            pump.close()
        check_cancel(ctx)
        if not isinstance(res, dict):
            raise _YerelFallback("pmyerel sonuç döndürmedi")
        if res.get("durum") == "iptal":
            from .base import EngineCancelled
            raise EngineCancelled()
        reasons = [str(x) for x in res.get("neden") or []]
        if res.get("durum") != "tamam":
            raise EngineError("MiHAD Mesher başarısız (yerel yeniden ağ): " + ("; ".join(reasons) or res.get("ozet", "?")))
        if not has_polymesh(foam):
            raise EngineError("MiHAD Mesher polyMesh üretmedi (foamCase/constant/polyMesh yok).")
        kip = str(res.get("kip") or "tam")
        # Fluent çıktısı bu ağı anlatmaz: eski dosya kaldırılır
        if kip != "ayni":
            (wd / "mesh.msh").unlink(missing_ok=True)
        write_json_atomic(state / YEREL_CONTEXT, {"mesh": self._mesh_identity(foam), "foam_case": str(foam)})
        hints = {n: t for n, t, _ in patches}
        hints[mc.DEFAULT_PATCH] = "wall"
        plist = patches_of(foam, hints)
        counts = read_counts(foam)
        hc = res.get("hucre") or {}
        cells = int(hc.get("toplam") or counts.get("nCells") or 0)
        prev = ctx.cell.outputs or {}
        metrics, verdict = self._yerel_metrics(res, state, kip, cells, prev)
        warns = [str(x) for x in res.get("uyarilar") or []]
        for w in warns:
            ctx.log("UYARI: " + w)
        pmdir = foam / "constant" / "polyMesh"
        cmap = pmdir / YEREL_CELL_MAP
        prev_mesh = foam / "constant" / YEREL_PREVIOUS
        kept, new = int(hc.get("korunan") or 0), int(hc.get("yeni") or 0)
        if kip == "ayni":
            old_y = prev.get("yerel_ag") if isinstance(prev.get("yerel_ag"), dict) else {}
            kept, new = int((old_y.get("hucre") or {}).get("korunan") or 0), int((old_y.get("hucre") or {}).get("yeni") or 0)
        plan = res.get("plan") or {}
        cut = ""
        if plan.get("konumlar"):
            ax = "xyz"[int(plan.get("eksen", 0))] if str(plan.get("eksen", 0)).isdigit() else str(plan.get("eksen"))
            cut = f"{ax} = " + ", ".join("%g" % float(x) for x in plan["konumlar"])
        yerel = {"kip": kip, "yerel": res.get("yerel", "hayir"), "neden": reasons, "uyarilar": warns,
                 "hucre": {"toplam": cells, "korunan": kept, "yeni": new},
                 "kesim_duzlemleri": res.get("kesim_duzlemleri") or [], "kesim": cut,
                 "bolgeler": [{"ad": b.get("ad"), "hucre": b.get("hucre"), "yeniden_kullanildi": b.get("yeniden_kullanildi"),
                               "tasarim_bolgesi": b.get("tasarim_bolgesi"), "neden": b.get("neden")}
                              for b in res.get("bolgeler") or []],
                 "sureler": res.get("sureler") or {},
                 "hucre_eslesme": str(cmap) if cmap.is_file() else None,
                 "onceki_ag": str(prev_mesh) if prev_mesh.is_dir() else None,
                 "kayit": str(foam / YEREL_RECORD) if (foam / YEREL_RECORD).is_file() else None,
                 "durum_dizini": str(state), "notlar": notes}
        kip_tr = {"tam": "tam ağ (tek parça)", "bolgeli_ilk": "bölgeli ilk kuruluş (bütün bölgeler ağlandı)",
                  "yerel": "yerel (yalnız değişen bölge ağlandı)", "ayni": "aynı (değişiklik yok, ağ yeniden üretilmedi)"}
        ctx.log("---- Yerel yeniden ağlama özeti ----")
        ctx.log(f"  kip: {kip_tr.get(kip, kip)}")
        if kip == "yerel":
            ctx.log(f"  hücre: {cells} toplam, {kept} korundu (önceki ağdan), {new} yeniden ağlandı")
        elif kip != "ayni":
            ctx.log(f"  hücre: {cells} toplam (hepsi yeni; korunan hücre yok)")
        if cut:
            ctx.log(f"  kesim düzlemleri: {cut} (geometri birimi)")
        for b in yerel["bolgeler"]:
            ctx.log(f"  bölge {b['ad']}{' (tasarım bölgesi)' if b.get('tasarim_bolgesi') else ''}: {b.get('hucre')} hücre, "
                    + ("önbellekten" if b.get("yeniden_kullanildi") else "yeniden ağlandı") + f" — {b.get('neden')}")
        if reasons:
            ctx.log("  neden: " + " | ".join(reasons))
        if yerel["hucre_eslesme"]:
            ctx.log(f"  hücre eşlemesi: {cmap}" + (f"; önceki ağ: {prev_mesh}" if yerel["onceki_ag"] else ""))
        for n in notes:
            ctx.log("  not: " + n)
        outputs = {"foam_case": str(foam), "fluent_msh": None, "patches": plist, "cells": cells,
                   "step": str(wd / "geometry.step"), "surface_file": None, "metrics": metrics, "cfg": str(wd / "mesh.cfg"),
                   "verdict": verdict, "mesher_version": ver,
                   "named_selections": [{"name": n, "kind": "patch", "status": t} for n, t, _ in patches],
                   "yerel_ag": yerel}
        msg = f"{cells} hücre, {len(plist)} yama ({time.monotonic() - t0:.0f} s); yerel yeniden ağ: {kip_tr.get(kip, kip)}"
        if kip == "yerel":
            msg += f", {kept} hücre korundu, {new} hücre yeniden ağlandı"
        if cut:
            msg += f"; kesim {cut}"
        if reasons and kip != "yerel":
            msg += "; neden: " + " | ".join(reasons)
        if verdict == "valid_limits_exceeded":
            msg += "; kalite sınırları aşıldı"
        for n in notes:
            msg += "; " + n
        return EngineResult(True, outputs=outputs, out_params=dict(metrics), message=msg)

    def _yerel_check_state(self, ctx, state: Path, foam: Path) -> None:
        """Durum dizini hücrenin şimdiki ağını anlatmıyorsa (ağ arada normal koşuyla / arayüzde üretilip benimsenerek
        yenilenmiş, ağ klasörü silinmiş) sıfırlanır: bayat önbellekten hücre eşlemesi üretilmesin."""
        if not (state / "durum.json").is_file():
            return
        rec = read_json_atomic(state / YEREL_CONTEXT, retries=1)
        same = isinstance(rec, dict) and rec.get("mesh") is not None and rec.get("mesh") == self._mesh_identity(foam)
        if same:
            return
        ctx.log("Yerel yeniden ağlama: kayıtlı durum hücrenin şimdiki ağıyla eşleşmiyor (ağ başka bir yolla yenilenmiş ya "
                "da silinmiş); durum sıfırlandı, bu güncellemede tam ağ yapılacak.")
        try:
            fsutil.rmtree(state, what="Yerel yeniden ağ durum dizini")
        except fsutil.FileLockedError as exc:
            raise EngineError(str(exc)) from exc

    @staticmethod
    def _yerel_metrics(res: dict, state: Path, kip: str, cells: int, prev: dict) -> tuple[dict, str]:
        """Normal koşuda polyMesher günlüğünden okunan ölçülerin karşılıkları: (metrics, verdict).

        tam: tek parça koşunun günlüğü (durum/yeni/gunluk.txt). bolgeli_ilk / yerel: non-orthogonality ve skewness
        birleşik ağın pmyerel denetiminden (`denetim.sayilar`), orthogonal quality / tet kalitesi bölge günlüklerinin en
        küçüğü. ayni: önceki hücre çıktısındaki ölçüler."""
        metrics: dict = {"cells": float(cells)}
        if kip == "ayni" and isinstance(prev.get("metrics"), dict) and prev.get("cells") == cells:
            m = dict(prev["metrics"])
            m["cells"] = float(cells)
            return m, str(prev.get("verdict") or "valid")
        logs = []
        if kip == "tam":
            logs = [state / "yeni" / "gunluk.txt"]
        if not logs or not logs[0].is_file():
            logs = sorted((state / "bolgeler").glob("*/gunluk.txt")) or [state / "yeni" / "gunluk.txt"]
        verdict = "valid"
        no, sk, oq, tq = [], [], [], []
        for p in logs:
            parsed = mc.parse_mesher_log(_read_lines(p))
            if parsed["verdict"] == "valid_limits_exceeded":
                verdict = "valid_limits_exceeded"
            s = parsed["summary"]
            if "nonOrthoMax" in s:
                no.append(float(s["nonOrthoMax"]))
            if "skewnessMax" in s:
                sk.append(float(s["skewnessMax"]))
            if "min" in parsed["polyq"]:
                oq.append(float(parsed["polyq"]["min"]))
            if parsed["tetq"] and "min" in parsed["tetq"][0]:
                tq.append(float(parsed["tetq"][0]["min"]))
        say = ((res.get("denetim") or {}).get("sayilar") or {}) if kip in ("bolgeli_ilk", "yerel") else {}
        if "non_ortho_max" in say:
            no = [float(say["non_ortho_max"])]
        if "carpiklik_max" in say:
            sk = [float(say["carpiklik_max"])]
        if no:
            metrics["non_orthogonality_max"] = max(no)
        if sk:
            metrics["skewness_max"] = max(sk)
        if oq:
            metrics["orthogonal_quality_min"] = min(oq)
        if tq:
            metrics["tet_quality_min"] = min(tq)
        if any("kalite sınır" in str(u) or str(u).startswith(("non-orthogonality", "skewness"))
               for u in res.get("uyarilar") or []):
            verdict = "valid_limits_exceeded"
        return metrics, verdict

    @staticmethod
    def _region_outputs(cht: dict) -> tuple[list, list]:
        """Hücre çıktısındaki bölge ve ortak duvar listeleri (cht_ag.json'dan)."""
        return ([{k: r.get(k) for k in ("name", "type", "mesh", "cells", "maxNonOrtho", "maxSkewness")} for r in cht["regions"]],
                [{k: i.get(k) for k in ("region", "patch", "neighbourRegion", "neighbourPatch", "faces")}
                 for i in cht["interfaces"]])

    @staticmethod
    def _check_regions(ctx, backend: str, mode: str) -> None:
        """Yerel polyMesher çok bölgeli ağı bilmiyorsa anlaşılır hata (kümedeki derleme burada denetlenemez)."""
        if mode == "hpc":
            return
        with open(backend, "rb") as f:
            data = f.read()
        if data.startswith((b"MZ", b"\x7fELF")) and CHT_EXE_MARKER not in data:
            raise EngineError(f"Bu polyMesher sürümü çok bölgeli (CHT) ağı bilmiyor ({backend}); güncel polyMesher gerekir.")

    def _supports_reuse(self, backend: str) -> bool:
        try:
            with open(backend, "rb") as f:
                return b"surfaceLoad" in f.read()
        except OSError:
            return False

    def _env(self, ctx, omp_threads: int | None = None) -> dict:
        env = dict(os.environ)
        env["PATH"] = str(self.mesher_dir(ctx)) + os.pathsep + env.get("PATH", "")
        if omp_threads:
            env["OMP_NUM_THREADS"] = str(int(omp_threads))
        return env

    # ------------------------------------------------------------------ çalıştırma konumu
    def run_loc(self, ctx) -> tuple[str, int]:
        """("serial" | "parallel" | "hpc", N). Ayar yoksa eski davranış: paralel, şablondaki `threads` (0 = tümü)."""
        return hpc.run_location(ctx.cell.settings, None, default_mode="parallel", default_n=0)

    @staticmethod
    def _apply_threads(lines: list[str], mode: str, n: int, prof=None) -> tuple[list[str], int | None]:
        """cfg `threads` satırı ve OMP_NUM_THREADS. Seri: 1; paralel: N (0 = şablon / tüm çekirdekler);
        HPC: N iş parçacığı ya da (PM_MPI derlemesinde) N MPI süreci x 1 iş parçacığı."""
        if mode == "serial":
            return mc.set_key(lines, "threads", 1), 1
        if mode == "hpc":
            t = 1 if (prof is not None and prof.mesher_mpi) else max(1, n)
            return mc.set_key(lines, "threads", t), t
        if n > 0:
            return mc.set_key(lines, "threads", n), n
        return lines, None

    def _run_hpc(self, ctx, prof, wd: Path, n: int, surface_load, out_lines: list) -> int:
        """geometry.step + sahne cfg'sini kümeye yükle, polyMesher'ı (Linux derlemesi) çalıştır, ağı indir."""
        from . import remote
        exe = (prof.polymesher or "polyMesher").strip()
        cmd = f"{exe} {STAGE}/mesh.cfg"
        if prof.mesher_mpi and n > 1:
            cmd = remote.mpi_launch(prof, n, cmd)
        body = [f'echo "[WB] polyMesher ({"MPI " + str(n) + " süreç" if prof.mesher_mpi and n > 1 else str(n) + " iş parçacığı"})"',
                f"{cmd} 2>&1 | tee polyMesher.log"]
        upload = ["geometry.step", STAGE] + ([surface_load] if surface_load else [])

        def sink(line: str) -> None:
            if not line.startswith("[WB]"):
                out_lines.append(line)
            ctx.log(line)
        rc = remote.run_on_hpc(
            ctx, kind="ag", local_dir=wd, upload=upload, body="\n".join(body), nprocs=max(1, n), sink=sink,
            mpi=bool(prof.mesher_mpi), omp_threads=1 if prof.mesher_mpi else max(1, n),
            download=[f"{STAGE}/foamCase", f"{STAGE}/mesh.msh", f"{STAGE}/{SURF}", "polyMesher.log"],
            download_on_failure=("polyMesher.log", remote.RUN_LOG, remote.RUN_SCRIPT, remote.SCHED_OUT))
        check_cancel(ctx)
        return rc

    @staticmethod
    def _commit(src: Path, dst: Path) -> None:
        """Sahnelenen dizini yerine taşı; Windows kilidinde yeniden dener, kalıcı kilitte anlaşılır EngineError."""
        old = dst.with_name(dst.name + ".old")
        try:
            fsutil.rmtree(old, what="Eski ağ dizini")
            if dst.exists():
                fsutil.replace(dst, old)
            fsutil.replace(src, dst)
        except fsutil.FileLockedError as exc:
            raise EngineError(str(exc)) from exc
        shutil.rmtree(old, ignore_errors=True)   # artık: kilitliyse bir sonraki koşuda yeniden denenir

    def _passthrough(self, ctx, foam_case, fluent_msh) -> EngineResult:
        """Dış Veri'den gelen hazır ağ (polyMesh dizini / Fluent .msh): yeniden ağ üretmeden aktarır."""
        wd = ctx.workdir
        wd.mkdir(parents=True, exist_ok=True)
        out_case = None
        patches, cells = [], 0
        if foam_case:
            if not has_polymesh(foam_case):
                raise EngineError(f"polyMesh bulunamadı: {foam_case}")
            patches = patches_of(foam_case)
            cells = int(read_counts(foam_case).get("nCells", 0))
            out_case = str(foam_case)
        ctx.log("Hazır ağ aktarıldı (MiHAD Mesher çalıştırılmadı).")
        outputs = {"foam_case": out_case, "fluent_msh": str(fluent_msh) if fluent_msh else None, "patches": patches,
                   "cells": cells, "metrics": {"cells": float(cells)}}
        return EngineResult(True, outputs=outputs, out_params={"cells": float(cells)}, message="hazır ağ aktarıldı")

    # ------------------------------------------------------------------ düzenle
    def save_path(self, ctx) -> Path:
        return ctx.workdir / "edit_save.json"

    def project_path(self, ctx) -> Path:
        return ctx.workdir / "mesher_project.json"

    def stamp_path(self, ctx) -> Path:
        return ctx.workdir / EDIT_STAMP

    def watch_project_path(self, ctx) -> Path:
        """İzleme penceresinin proje dosyası: süren işin ayarları (düzenlemenin mesher_project.json'u ve damgası
        değişmesin diye ayrı dosya)."""
        return ctx.workdir / "mesher_project_izleme.json"

    def _write_watch_project(self, ctx, run_lines=None, patches=None) -> Path:
        """Hücrenin güncel ayarlarından (parametreler uygulanmış) izleme penceresinin proje dosyasını yazar: izleme
        penceresi koşan işin ayarlarını gösterir (ör. katman sayısı), son düzenlemedekini değil. Güncellemenin
        başında ve izleme penceresi açılırken yazılır; düzenlemenin dosyalarına dokunmaz."""
        wd = ctx.workdir
        st = ctx.cell.settings or {}
        base = {k: v for k, v in (st.get("state") or {}).items() if k != "workflow"}
        if run_lines is None and (wd / "mesh.cfg").is_file():
            # pencere iş sürerken açılıyor: koşan cfg kaynak (yamalar yüz numaralarıyla cfg'de; label kipinde
            # numara yoksa önceki izleme dosyasının bölgeleri korunur)
            run_lines = (wd / "mesh.cfg").read_text(encoding="utf-8", errors="replace").splitlines()
            prev = read_json_atomic(self.watch_project_path(ctx), retries=1)
            if isinstance(prev, dict) and prev.get("zones"):
                base = dict(base, zones=prev["zones"])
        if run_lines is not None:
            state = mc.state_from_run_cfg(list(run_lines), base, patches=patches)
        else:
            lines, _bad = mc.apply_params(self._template(ctx), ctx.params or {})
            state = mc.state_from_cfg(lines, base)
        state["volume"]["fluent"] = bool(st.get("fluent", True))
        state["geometry"] = str(wd / "geometry.step")
        state["workdir"] = str(wd / "gui")
        if not state.get("zones") and st.get("zones"):
            state["zones"] = json.loads(json.dumps(st["zones"]))
        path = self.watch_project_path(ctx)
        write_json_atomic(path, state)
        return path

    #: GUI açıkken "Kaydet": damga değiştiyse sonuç hemen alınır (pencere açık kalabilir)
    live_collect = True
    #: ayarlara yazılmayan anahtarlar (param_values: açığa çıkarılmış parametrelere yansıtılır)
    settings_exclude = ("param_values",)
    edit_volatile_keys = ("state_source",)

    def edit(self, ctx):
        _c, step_src = upstream_output(ctx, "step")
        if not step_src or not os.path.isfile(step_src):
            raise EngineError("Üst hücrede STEP yok; önce Geometri hücresini güncelleyin.")
        wd = ctx.workdir
        wd.mkdir(parents=True, exist_ok=True)
        gui = self.gui_script(ctx)
        python = self.gui_python(ctx)          # ortam yoksa dosya yazmadan önce anlaşılır hata
        step = wd / "geometry.step"
        shutil.copyfile(step_src, step)
        state = self._edit_state(ctx, step)
        if not state.get("zones"):
            try:
                backend = self.backend(ctx)
                if os.path.isfile(backend):
                    info = self._list_faces(ctx, backend, step)
                    patches, _m, _u, _l = self._patches_for(ctx, info)
                    state["zones"] = [{"name": n, "type": t, "faces": ids} for n, t, ids in patches]
            except EngineError:
                pass
        return self._edit_launch(ctx, gui, python, step, state)

    # Düzenle'den önce arka planda (MiHAD penceresini dondurmadan) yapılacak hazırlık: yüz listesi / üçgenleme.
    # Yeni projede ya da geometri değişince `--tessellate` büyük STEP'te dakikalar sürer; edit() GUI iş
    # parçacığında çağrıldığı için bu iş önce denetleyicinin işçi iş parçacığında koşturulur (önbelleğe yazar),
    # sonra edit() önbellekten anında açar.
    def edit_prepare_needed(self, ctx) -> bool:
        try:
            _c, step_src = upstream_output(ctx, "step")
            if not step_src or not os.path.isfile(step_src):
                return False
            backend = self.backend(ctx)
            if not os.path.isfile(backend):
                return False
            wd = ctx.workdir
            if self._edit_state(ctx, wd / "geometry.step").get("zones"):
                return False
            key = self._face_cache_key(ctx, backend, Path(step_src))   # anahtar STEP içeriğinden (kopya ile aynı)
            return self._face_cache_read(wd / self.FACE_CACHE, key, wd) is None
        except Exception:  # noqa: BLE001 - emin değilsek eski yol (edit içinde) sürer
            return False

    def edit_prepare(self, ctx) -> None:
        _c, step_src = upstream_output(ctx, "step")
        if not step_src or not os.path.isfile(step_src):
            return
        backend = self.backend(ctx)
        if not os.path.isfile(backend):
            return
        wd = ctx.workdir
        wd.mkdir(parents=True, exist_ok=True)
        step = wd / "geometry.step"
        shutil.copyfile(step_src, step)
        ctx.log("MiHAD Mesher açılmadan önce geometri yüzleri okunuyor (büyük STEP'te birkaç dakika sürebilir)")
        try:
            self._list_faces(ctx, backend, step)
        except EngineError as exc:
            ctx.log(f"UYARI: yüz listesi alınamadı: {exc}")

    def _edit_state(self, ctx, step: Path) -> dict:
        st = ctx.cell.settings or {}
        # hücrenin güncel ayarları (parametre/DP değerleri uygulanmış) GUI durumuna; önceki GUI durumu taban
        lines, _bad = mc.apply_params(self._template(ctx), ctx.params or {})
        base = {k: v for k, v in (st.get("state") or {}).items() if k != "workflow"}
        state = mc.state_from_cfg(lines, base)
        state["volume"]["fluent"] = bool(st.get("fluent", True))
        state["geometry"] = str(step)
        state["workdir"] = str(ctx.workdir / "gui")
        if base.get("volume") is not None:
            # son GUI kaydı hücrenin güncel ayarlarıyla (parametreler dahil) aynı cfg'yi veriyorsa GUI durumu AYNEN
            # verilir: cfg -> durum dönüşümü sayı türlerini/varsayılanları değiştirip GUI'nin ağ parmak izini bozmasın
            # (yoksa GUI kendi ağını "güncel değil" sayar ve kaydedince benimsenmez)
            exact = json.loads(json.dumps(base))
            exact["geometry"], exact["workdir"] = state["geometry"], state["workdir"]
            exact.setdefault("volume", {})["fluent"] = state["volume"]["fluent"]
            mdir = self.mesher_dir(ctx)
            if mc.cfg_from_state(exact, mdir) == mc.cfg_from_state(state, mdir):
                state = exact
        return state

    def _edit_launch(self, ctx, gui, python, step: Path, state: dict):
        # önceki GUI kaydının sonuç kaydı (workflow) korunur: GUI, ayar parmak izi ve dosya damgası tutuyorsa
        # önceki ağı yeniden gösterir (kendi denetimi); tutmuyorsa yok sayar
        old = read_json_atomic(self.project_path(ctx), retries=1)
        if isinstance(old, dict) and isinstance(old.get("workflow"), dict):
            state["workflow"] = self._carry_workflow(old, state, step)
        write_json_atomic(self.project_path(ctx), state)
        self.save_path(ctx).unlink(missing_ok=True)
        cfg0, meta0 = mc.cfg_from_state(state, self.mesher_dir(ctx))
        write_json_atomic(self.stamp_path(ctx), {
            "project": file_stamp(self.project_path(ctx)), "save": None,
            "settings_sha": self._settings_sha("\n".join(cfg0) + "\n", meta0),
            "step_sha": file_sha256(step), "mesh": self._gui_mesh_stamp(state),
            "faces": str(self._gui_paths(state)[2]) if state.get("workdir") else None})
        env = dict(os.environ)
        env["DESIGNLOOP_SAVE_TO"] = str(self.save_path(ctx))
        env["PATH"] = str(self.mesher_dir(ctx)) + os.pathsep + env.get("PATH", "")   # gmsh-5.0.dll
        env["QT_API"] = "pyqt5"      # Workbench ortamında PySide6 de var: qtpy kullanan modüller PyQt5'i seçsin
        be = self.backend(ctx)
        if os.path.isfile(be):
            env["POLYMESHER"] = be
        cmd = [python, str(gui), str(self.project_path(ctx))]
        ctx.log("> " + " ".join(cmd) + f"   (DESIGNLOOP_SAVE_TO={self.save_path(ctx)})")
        return launch_gui(cmd, env=env, cwd=self.mesher_dir(ctx))

    def watch(self, ctx, job):
        """Süren ağ işini polyMesher arayüzünde izleme kipinde aç (DETJOB_WATCH). Girdilere dokunmaz: STEP
        kopyalanmaz, DESIGNLOOP_SAVE_TO verilmez; pencere hücrenin güncel ayarlarından yazılan mesher_project_izleme.json ile açılır."""
        wd = ctx.workdir
        wd.mkdir(parents=True, exist_ok=True)
        gui = self.gui_script(ctx)
        python = self.gui_python(ctx)
        # izleme penceresi süren işin ayarlarıyla açılır (hücrenin güncel ayarları; düzenlemenin dosyası değil)
        proj = self._write_watch_project(ctx)
        job_dir = str(getattr(job, "job_dir", job))
        env = dict(os.environ)
        env.pop("DESIGNLOOP_SAVE_TO", None)
        env["DETJOB_WATCH"] = job_dir
        env["PATH"] = str(self.mesher_dir(ctx)) + os.pathsep + env.get("PATH", "")
        env["QT_API"] = "pyqt5"
        be = self.backend(ctx)
        if os.path.isfile(be):
            env["POLYMESHER"] = be
        cmd = [python, str(gui), str(proj)]
        ctx.log("> " + " ".join(cmd) + f"   (izleme: DETJOB_WATCH={job_dir})")
        return launch_gui(cmd, env=env, cwd=self.mesher_dir(ctx))

    def _carry_workflow(self, old: dict, state: dict, step: Path) -> dict:
        """Önceki GUI kaydının workflow'u. Proje taşındıysa (Farklı Kaydet: hücre dizini değişti) GUI'nin ağ parmak
        izi yalnız geometri YOLU yüzünden tutmaz: içerik aynıysa parmak izi yeni yola çevrilir ve GUI çalışma
        klasörünün kaynak işareti (pmgui.project_paths.MARKER) yeni geometri yoluna yazılır; ağ yeniden üretilmez."""
        wf = json.loads(json.dumps(old["workflow"]))
        vol = (wf.get("results") or {}).get("volume")
        if not isinstance(vol, dict) or str(old.get("geometry") or "") == state["geometry"]:
            return wf
        gui_wd = Path(state["workdir"])
        if file_sha256(gui_wd / "geometry.step") != file_sha256(step):
            return wf                                         # geometri içeriği farklı: GUI kendisi karar verir
        if vol.get("fingerprint") == self.gui_fingerprint(old):
            moved = dict(old)
            moved["geometry"] = state["geometry"]
            if self.gui_fingerprint(moved) == self.gui_fingerprint(state):
                vol["fingerprint"] = self.gui_fingerprint(state)
        marker = gui_wd / "kaynak_geometri.txt"
        if marker.is_file():
            try:
                marker.write_text(os.path.abspath(state["geometry"]) + "\n", encoding="utf-8")
            except OSError:
                pass
        return wf

    # ------------------------------------------------------------------ düzenleme damgası / değişiklik algılama
    @staticmethod
    def _settings_sha(cfg_text: str, meta: dict) -> str:
        return text_sha256(json.dumps({"cfg": cfg_text, "zones": meta.get("zones"), "fluent": bool(meta.get("fluent")),
                                       "patch_map": meta.get("patch_map")}, sort_keys=True))

    def _file_stamps(self, ctx) -> dict:
        return {"project": file_stamp(self.project_path(ctx)), "save": file_stamp(self.save_path(ctx))}

    def edit_changed(self, ctx) -> bool:
        """GUI açıkken: proje dosyası ya da DESIGNLOOP_SAVE_TO kaydı son işlenenden sonra değişti mi?"""
        rec = read_json_atomic(self.stamp_path(ctx), retries=1)
        if not isinstance(rec, dict):
            return False
        cur = self._file_stamps(ctx)
        changed = rec.get("project") != cur["project"] or rec.get("save") != cur["save"]
        return changed and settled(self.project_path(ctx), self.save_path(ctx))

    def end_edit(self, ctx) -> None:
        self.stamp_path(ctx).unlink(missing_ok=True)

    def edit_unsaved_result(self, ctx) -> str | None:
        """GUI açıkken: hacim ağı dosyası son işlenen kayıttan / son uyarıdan sonra değişti mi? Değiştiyse (yeni ağ
        üretildi ama henüz Kaydet'e basılmadı) kullanıcıya söylenecek ileti; yoksa None. Aynı ağ için bir kez döner.
        Ör. ayarlar değiştirilip önce Kaydet'e basıldı (ağ eski: benimsenmedi), sonra ağ üretildi: hücre ancak
        yeniden Kaydet'le güncel olur."""
        rec = read_json_atomic(self.stamp_path(ctx), retries=1)
        if not isinstance(rec, dict) or not rec.get("faces"):
            return None
        faces = Path(rec["faces"])
        now = file_stamp(faces)
        if now is None or now in (rec.get("mesh"), rec.get("hint_mesh")) or not settled(faces, age=1.0):
            return None
        rec["hint_mesh"] = now
        write_json_atomic(self.stamp_path(ctx), rec)
        return ("MiHAD Mesher'da yeni hacim ağı üretildi ama henüz kaydedilmedi; hücrenin güncel olması (ağın "
                "benimsenmesi) için MiHAD Mesher'da Kaydet'e basın")

    def collect_edit(self, ctx):
        rec = read_json_atomic(self.stamp_path(ctx), retries=1)
        if isinstance(rec, dict):
            cur = self._file_stamps(ctx)
            if rec.get("project") == cur["project"] and rec.get("save") == cur["save"]:
                return None                      # açılıştan / son işlenen kayıttan beri kaydedilmedi
            rec.update(cur)                      # aynı kayıt iki kez işlenmesin
            write_json_atomic(self.stamp_path(ctx), rec)
        cands = [p for p in (self.save_path(ctx), self.project_path(ctx)) if p.is_file()]
        if not cands:
            return None
        cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        for p in cands:
            state = mc.extract_state(read_json_atomic(p))
            if state:
                break
        else:
            return None
        lines, meta = mc.cfg_from_state(state, self.mesher_dir(ctx))
        keep = {k: v for k, v in state.items() if k not in _GUI_STATE_DROP}
        values = {}
        for key in {**mc.SCALAR_PARAMS, **mc.LAYER_PARAMS}:
            v = mc.get_param(lines, key)
            if v is not None:
                values[key] = v
        return {"cfg_text": "\n".join(lines) + "\n", "patch_map": meta["patch_map"], "zones": meta["zones"],
                "fluent": meta["fluent"], "state": keep, "state_source": str(p), "param_values": values}

    def edit_settings_changed(self, ctx, new: dict) -> bool:
        """Kaydedilen GUI ayarları anlamca değişti mi? Hücrenin ayarlarıyla ya da açılışta GUI'ye yazılan durumla
        (cfg + yamalar + Fluent) aynıysa değişmemiştir (GUI açılıp kaydedildi ama bir şey değiştirilmedi)."""
        cur = ctx.cell.settings or {}
        keys = ("cfg_text", "patch_map", "zones", "fluent")
        if all(cur.get(k) == new.get(k) for k in keys):
            return False
        rec = read_json_atomic(self.stamp_path(ctx), retries=1)
        if isinstance(rec, dict) and rec.get("settings_sha"):
            return self._settings_sha(new.get("cfg_text", ""), new) != rec["settings_sha"]
        return True

    # ------------------------------------------------------------------ GUI'de üretilen ağın benimsenmesi
    @staticmethod
    def _gui_paths(state: dict) -> tuple[Path, Path, Path]:
        gui_wd = Path(str(state.get("workdir") or ""))
        foam = gui_wd / str((state.get("volume") or {}).get("foamCase") or "foamCase")
        if (state.get("regions") or {}).get("on"):
            return gui_wd, foam, foam / "constant" / "cht_ag.json"
        return gui_wd, foam, foam / "constant" / "polyMesh" / "faces"

    def _gui_mesh_stamp(self, state: dict):
        if not state.get("workdir"):
            return None
        return file_stamp(self._gui_paths(state)[2])

    @staticmethod
    def gui_fingerprint(state: dict) -> str | None:
        """polymesher_gui.MainWindow._fingerprint('volume') ile aynı (ağın üretildiği ayarların parmak izi)."""
        keys = ["geometry", "unit", "zones", "periodics", "local", "sizing", "layers", "volume"]
        try:
            sub = {k: state[k] for k in keys}
            sub["volume"] = {k: v for k, v in state["volume"].items() if k not in ("threads", "tetThreads")}
            if (state.get("regions") or {}).get("on"):
                sub["regions"] = state["regions"]
        except (KeyError, AttributeError, TypeError):
            return None
        return json.dumps(sub, sort_keys=True)

    def edit_outcome(self, ctx, new):
        rec = read_json_atomic(self.stamp_path(ctx), retries=1)
        rec = rec if isinstance(rec, dict) else {}
        if new is None:
            # kaydedilmeden kapatıldı: GUI'de yeni ağ üretildiyse kullanıcıya söyle (benimsenmez)
            st = mc.extract_state(read_json_atomic(self.project_path(ctx), retries=1)) or {}
            if rec and st.get("workdir"):
                now = self._gui_mesh_stamp(st)
                if now is not None and now != rec.get("mesh"):
                    rec["mesh"] = now
                    write_json_atomic(self.stamp_path(ctx), rec)
                    out = ctx.cell.outputs or {}
                    own = out.get("source") == "polymesher_gui" and \
                        os.path.normcase(str(out.get("foam_case") or "")) == os.path.normcase(str(self._gui_paths(st)[1]))
                    msg = ("MiHAD Mesher'da yeni ağ üretildi ama proje kaydedilmedi; ağ benimsenmedi (benimsetmek için "
                           "MiHAD Mesher'ı açıp Kaydet'e basın)")
                    if own:
                        msg += "; hücrenin benimsenmiş ağı GUI'de değiştirildi"
                    return EditOutcome(False, mark_update=own, level="warning", message=msg)
            return None
        src = new.get("state_source") or ""
        data = read_json_atomic(src) if src else None
        state = mc.extract_state(data) or {}
        wf = state.get("workflow") if isinstance(state.get("workflow"), dict) else \
            (data.get("workflow") if isinstance(data, dict) else None)
        if not isinstance(wf, dict):
            return None                          # eski GUI / sonuç kaydı yok: yalnız ayarlar alınır
        status = list(wf.get("status") or [])
        vstat = status[GUI_T_VOLUME] if len(status) > GUI_T_VOLUME else None
        res = (wf.get("results") or {}).get("volume")
        if vstat in (None, "todo") and not res:
            return None                          # GUI'de hacim ağı üretilmedi
        gui_wd, foam, faces = self._gui_paths(state)
        if rec.get("mesh") != self._gui_mesh_stamp(state):
            rec["mesh"] = self._gui_mesh_stamp(state)
            write_json_atomic(self.stamp_path(ctx), rec)

        def no(msg):
            return EditOutcome(False, message=msg, level="warning")
        if vstat == "failed":
            inv = foam.with_name(foam.name + "_invalid")
            why = "GEÇERSİZ (RESULT: MESH INVALID)" if inv.is_dir() else "başarısız ya da geçersiz"
            return no(f"MiHAD Mesher'da son hacim ağı üretimi {why}; ağ benimsenmedi")
        if vstat == "stale":
            return no("MiHAD Mesher'da ayarlar ağ üretildikten sonra değişti; ağ benimsenmedi")
        if vstat != "done" or not isinstance(res, dict):
            return no(f"MiHAD Mesher'da hacim ağı tamamlanmadı (durum: {vstat or '?'}); ağ benimsenmedi")
        fp = self.gui_fingerprint(state)
        if fp is None or fp != res.get("fingerprint"):
            return no("MiHAD Mesher'da kaydedilen ayarlar ağı üreten ayarlardan farklı; ağ benimsenmedi")
        try:
            fst = os.stat(faces)
        except OSError:
            return no(f"MiHAD Mesher ağı bulunamadı ({faces}); ağ benimsenmedi")
        if fst.st_size != res.get("size") or abs(fst.st_mtime - float(res.get("mtime") or 0.0)) >= 2.0:
            return no("MiHAD Mesher ağ dosyası kayıttan sonra değişmiş; MiHAD Mesher'da yeniden Kaydet'e basın")
        record = read_json_atomic(foam / GUI_RECORD, retries=1)
        record = record if isinstance(record, dict) else {}
        if record and not str(record.get("sonuc", "tamam")).startswith("tamam"):
            return no(f"MiHAD Mesher kaydı ağın geçersiz olduğunu söylüyor (sonuc: {record.get('sonuc')}); ağ benimsenmedi")
        # girdi: geometri GUI açıkken değişmemeli ve ağ şimdiki geometriden üretilmiş olmalı
        up_cell, up_step = upstream_output(ctx, "step")
        if up_cell is not None and str(getattr(up_cell.state, "value", up_cell.state)) != "uptodate":
            return no(f"üst hücre {up_cell.uid} güncel değil (geometri değişti); ağ benimsenmedi")
        cur_sha = file_sha256(up_step) if up_step else None
        if cur_sha is None:
            return no("üst hücrede STEP yok; ağ benimsenmedi")
        if rec.get("step_sha") and rec["step_sha"] != cur_sha:
            return no("geometri MiHAD Mesher açıkken değişti; ağ eski geometriden üretildi, benimsenmedi")
        meshed = ((record.get("girdi") or {}).get("sha256") or file_sha256(gui_wd / "geometry.step") or "").lower()
        if meshed and meshed != cur_sha:
            return no("ağ, üst hücrenin şimdiki geometrisinden üretilmemiş; ağ benimsenmedi")
        return self._adopt_outputs(ctx, state, wf, res, foam, record, fp, meshed or cur_sha)

    def _adopt_outputs(self, ctx, state, wf, res, foam: Path, record: dict, fp: str, geo_sha: str) -> EditOutcome:
        vol = state.get("volume") or {}
        gui_wd = foam.parent
        zones = state.get("zones") or []
        hints = {z["name"]: z.get("type", "wall") for z in zones if isinstance(z, dict) and z.get("name")}
        hints.setdefault(mc.DEFAULT_PATCH, "wall")
        cht = read_regions(foam) if (state.get("regions") or {}).get("on") else None
        plist = region_patches(foam, cht, hints) if cht else patches_of(foam, hints)
        counts = {"nCells": sum(int(r["cells"]) for r in cht["regions"])} if cht else read_counts(foam)
        lines = str(wf.get("quality") or "").splitlines()
        bl = wf.get("blLog") if isinstance(wf.get("blLog"), dict) else {}
        lines += [str(x) for x in bl.get("lines") or []]
        parsed = mc.parse_mesher_log(lines)
        s = parsed["summary"]
        cells = int(counts.get("nCells") or s.get("cells") or 0)
        metrics = {"cells": float(cells)}
        if "nonOrthoMax" in s:
            metrics["non_orthogonality_max"] = s["nonOrthoMax"]
        if "skewnessMax" in s:
            metrics["skewness_max"] = s["skewnessMax"]
        if "min" in parsed["polyq"]:
            metrics["orthogonal_quality_min"] = float(parsed["polyq"]["min"])
        if parsed["tetq"] and "min" in parsed["tetq"][0]:
            metrics["tet_quality_min"] = float(parsed["tetq"][0]["min"])
        fluent = None
        if vol.get("fluent", True) and vol.get("fluentFile") and not cht:
            f = gui_wd / str(vol["fluentFile"])
            fluent = str(f) if f.is_file() else None
        surf = gui_wd / SURF
        cfg = gui_wd / "mesh.cfg"
        outputs = {"foam_case": str(foam), "fluent_msh": fluent, "patches": plist, "cells": cells,
                   "step": str(ctx.workdir / "geometry.step"), "surface_file": str(surf) if surf.is_file() else None,
                   "metrics": metrics, "cfg": str(cfg) if cfg.is_file() else None,
                   "named_selections": [{"name": n, "kind": "patch", "status": t} for n, t in hints.items()
                                        if n != mc.DEFAULT_PATCH],
                   "source": "polymesher_gui", "verdict": parsed.get("verdict")}
        if cht:
            outputs["regions"], outputs["interfaces"] = self._region_outputs(cht)
            metrics.update(non_orthogonality_max=max(float(r["maxNonOrtho"]) for r in cht["regions"]),
                           skewness_max=max(float(r["maxSkewness"]) for r in cht["regions"]))
        if record.get("cfg", {}).get("sha256"):
            outputs["cfg_sha256"] = record["cfg"]["sha256"]
        # sonuç kimliği yoldan bağımsız (proje taşınınca aynı ağ yeniden "yeni sonuç" sayılmasın)
        fp_rel = json.loads(fp)
        fp_rel.pop("geometry", None)
        key = text_sha256(json.dumps([res.get("size"), res.get("mtime"), geo_sha, fp_rel], sort_keys=True))
        msg = f"MiHAD Mesher'da üretilen ağ benimsendi ({cells} hücre, geçerli)"
        return EditOutcome(True, outputs=outputs, out_params=dict(metrics), message=msg, key=key)
