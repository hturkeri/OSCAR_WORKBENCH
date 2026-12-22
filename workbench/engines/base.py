"""Bileşen adaptörlerinin ortak sözleşmesi (SPEC §7) ve yardımcılar.

Qt'siz. Alt süreçler `run_process` ile çalıştırılır (satır satır günlük, iptalde süreç ağacı öldürülür),
bileşenin kendi arayüzü `launch_gui` ile açılır.
"""
from __future__ import annotations

import functools
import json
import os
import queue
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from workbench.core import fsutil
from workbench.core.registry import CellType

IS_WINDOWS = sys.platform == "win32"

RC_CANCELLED = -15      # run_process: cancel olayı nedeniyle öldürüldü
RC_TIMEOUT = -9         # run_process: zaman aşımı
RC_START_FAILED = -127  # run_process: süreç başlatılamadı (exe yok vb.)
KILL_PIPE_GRACE = 10.0  # s: süreç öldürüldükten sonra çıktı borusunun kapanması için azami bekleme


# --------------------------------------------------------------------------------------------- sözleşme
@dataclass
class EngineContext:
    project: Any
    cell: Any
    workdir: Path                                  # project.cell_dir(uid, dp)
    inputs: list                                   # bağlı üst hücreler (share+transfer); çıktıları .outputs içinde
    params: dict                                   # bu hücreye ait giriş parametreleri: key -> değer
    log: Callable[[str], None]
    cancel: threading.Event
    settings: Any                                  # WorkbenchSettings (araç yolları)
    #: ayrık hücre işinde izleyicilere durum yayını (detjob runner.json "watch"); süreç içinde None (no-op).
    #: Doğrudan değil `publish(ctx, phase=..., log=...)` yardımcısıyla çağrılır.
    publish: Callable[[dict], None] | None = None
    #: sahte motor (deneme kipi, testler): bileşen ikilileri aranmaz
    simulated: bool = False

    def __post_init__(self):
        self.workdir = Path(self.workdir)
        if str(getattr(self.cell, "engine_id", "")).startswith("oscar_corrected_"):
            from copy import copy
            from workbench.core.settings import active_solver_dir
            folder = active_solver_dir()
            if not self.simulated and not (folder / "openfoam/bin/reactingFGMFoam.exe").is_file():
                raise EngineError(f"MiHAD Corrected v2106 bulunamadı: {folder}")
            paths = dict(solver_dir=str(folder), foam_root=str(folder / "openfoam"))
            if self.settings is None or isinstance(self.settings, Mapping):
                self.settings = {**(self.settings or {}), **paths}
            else:
                self.settings = copy(self.settings)
                for k, v in paths.items():
                    setattr(self.settings, k, v)


@dataclass
class EngineResult:
    ok: bool
    outputs: dict = field(default_factory=dict)
    out_params: dict = field(default_factory=dict)
    message: str = ""


@dataclass
class EditOutcome:
    """Bileşen arayüzünde kaydedilen SONUCUN (ör. GUI'de üretilen ağ) değerlendirmesi (`CellEngine.edit_outcome`).

    adopt=True: sonuç hücre çıktısı olarak benimsenir, hücre GÜNCEL olur (motor yeniden çalıştırılmaz).
    adopt=False: benimsenmedi; `message` nedeni söyler. mark_update=True ise ayar değişmese de hücre
    "güncelleme gerekiyor" olur (geçersiz ağ, girdi değişti...). Otomatik güncelleme BAŞLATILMAZ.
    key: benimsenen sonucun kimliği (hücre çıktısında `edit_result_key`); aynı sonuç ikinci kez işlenmez."""
    adopt: bool
    outputs: dict = field(default_factory=dict)
    out_params: dict = field(default_factory=dict)
    message: str = ""
    key: str = ""
    mark_update: bool = True
    level: str = "info"


class EngineError(Exception):
    """Motorun kullanıcıya gösterilecek hata iletisi (update içinde EngineResult(False) olur)."""


class EngineCancelled(Exception):
    """İptal olayı görüldü."""


class CellEngine:
    engine_id: str = ""
    cell_type: CellType = None            # alt sınıf doldurur
    title: str = ""
    #: üst hücre tiplerinden hangileri bu motora girdi olabilir (accepts varsayılanı)
    input_types: tuple = ()
    #: True: update() MiHAD'dan bağımsız ayrık hücre işçisinde çalıştırılır (workbench.core.celljobs; CANLI_IZLEME_PLAN
    #: §3). update() yalnız ctx.cell.settings/outputs, ctx.inputs, ctx.params, ctx.workdir, ctx.settings, ctx.log,
    #: ctx.cancel, ctx.publish kullanmalıdır (ctx.project işçide None'dır).
    detached_update: bool = False

    # -- bağlantı / doğrulama
    def accepts(self, src) -> bool:
        return src.type in self.input_types

    def validate(self, ctx: EngineContext) -> list[str]:
        return []

    def available_parameters(self, ctx: EngineContext) -> list[dict]:
        return []

    # -- hesap
    def update(self, ctx: EngineContext) -> EngineResult:
        raise NotImplementedError(f"{self.engine_id}.update")

    # -- bileşenin kendi arayüzü
    def edit(self, ctx: EngineContext):
        return None

    def collect_edit(self, ctx: EngineContext):
        """Arayüz kapanınca: hücre ayarlarına eklenecek/üzerine yazılacak anahtarlar (dict) ya da None."""
        return None

    #: collect_edit sonucunda "değişiklik var mı" karşılaştırmasına girmeyen anahtarlar (kayıt yolu, zaman...)
    edit_volatile_keys: tuple = ()

    def edit_settings_changed(self, ctx: EngineContext, new: dict) -> bool:
        """collect_edit'in döndürdüğü ayarlar hücrenin güncel ayarlarından farklı mı (motor anlamsal karşılaştırma
        yapabilir; varsayılan: uçucu olmayan anahtarların eşitliği)."""
        cur = ctx.cell.settings or {}
        skip = set(self.edit_volatile_keys) | set(getattr(self, "settings_exclude", ()) or ())
        return any(cur.get(k) != v for k, v in (new or {}).items() if k not in skip)

    def edit_outcome(self, ctx: EngineContext, new: dict | None) -> "EditOutcome | None":
        """Arayüzde kaydedilen sonucun benimsenip benimsenmeyeceği (bkz. EditOutcome); sonuç yoksa None."""
        return None

    def open_results(self, ctx: EngineContext) -> None:
        return None

    def watch(self, ctx: EngineContext, job) -> "subprocess.Popen | None":
        """Süren ayrık işi (detjob.JobInfo) bileşen arayüzünde izleme kipinde aç; girdilere dokunmaz.
        Varsayılan: izleme desteklenmiyor (None)."""
        return None


def publish(ctx: EngineContext, **kv) -> None:
    """Ayrık işin izleyicilerine durum yayını (phase, gui_ready, log, solver, case_dir, result_dir ...).
    Süreç içi güncellemede (ctx.publish None) hiçbir şey yapmaz; yayın hatası güncellemeyi bozmaz."""
    fn = getattr(ctx, "publish", None)
    if fn is None:
        return
    try:
        fn({k: (str(v) if isinstance(v, os.PathLike) else v) for k, v in kv.items()})
    except Exception:  # noqa: BLE001
        pass


def guarded(fn):
    """update() sarmalayıcı: EngineError / EngineCancelled / beklenmeyen istisna -> EngineResult(False)."""
    @functools.wraps(fn)
    def wrapper(self, ctx, *a, **kw):
        try:
            return fn(self, ctx, *a, **kw)
        except EngineCancelled:
            return EngineResult(False, message="İptal edildi")
        except EngineError as exc:
            return EngineResult(False, message=str(exc))
        except Exception as exc:  # noqa: BLE001
            ctx.log("HATA: " + "".join(traceback.format_exception_only(type(exc), exc)).strip())
            ctx.log(traceback.format_exc())
            return EngineResult(False, message=f"{type(exc).__name__}: {exc}")
    return wrapper


class EngineRegistry:
    def __init__(self):
        self._engines: dict[str, CellEngine] = {}

    def register(self, engine: CellEngine, *aliases: str) -> CellEngine:
        self._engines[engine.engine_id] = engine
        for a in aliases:
            self._engines[a] = engine
        return engine

    def get(self, engine_id: str) -> CellEngine:
        try:
            return self._engines[engine_id]
        except KeyError:
            raise KeyError(f"Bilinmeyen motor: {engine_id!r} (kayıtlı: {', '.join(sorted(self._engines))})") from None

    def __contains__(self, engine_id: str) -> bool:
        return engine_id in self._engines

    def ids(self) -> list[str]:
        return sorted(self._engines)

    def for_cell_type(self, cell_type) -> list[CellEngine]:
        seen, out = set(), []
        for e in self._engines.values():
            if e.cell_type == cell_type and id(e) not in seen:
                seen.add(id(e))
                out.append(e)
        return out


# --------------------------------------------------------------------------------------------- araç yolları
#: WorkbenchSettings alan adı -> (olası alternatif adlar, varsayılan)  (SPEC §1 konumları)
#: Bileşen klasörlerinin varsayılanı: <uygulama kökü>/bilesenler/{persistcad,polymesher,oscar} (varsa), yoksa eski
#: Downloads konumları (workbench.core.settings.default_tool_dir). Boş / eski varsayılan değerler gömülüye çevrilir.
TOOL_DEFAULTS: dict[str, tuple[tuple[str, ...], str]] = {
    "persistcad_dir": (("persistcad_path", "persistcad"), ""),
    "mesher_dir": (("polymesher_dir", "mesher_path", "mesher"), ""),
    "mesher_python": (("polymesher_python",), ""),     # boş: otomatik (mesh_polymesher.gui_python)
    "solver_dir": (("oscar_dir", "solver_path", "solver"), ""),
    "solver_python": (("foamstudio_python", "oscar_python"), ""),   # boş: python
    "foam_root": (("openfoam_dir", "openfoam_root"), ""),            # boş: <solver_dir>\openfoam
    "paraview_exe": (("paraview", "paraview_path"), ""),
    "swirler_dir": (("swirler_path", "swirler"), ""),
    "swirler_python": (("swirler_py",), ""),                         # boş: otomatik (swirler_design.python_for)
    "mitcad_dir": (("mitcad_path",), ""),                            # MitCad (uygulama/bin + kaynak)
}


def tool_setting(settings, name: str, default: str | None = None) -> str:
    """WorkbenchSettings'ten (nesne, sözlük ya da .get'li nesne) araç yolu; bulunamazsa SPEC varsayılanı."""
    alts, dflt = TOOL_DEFAULTS.get(name, ((), ""))
    names = (name,) + tuple(alts)
    for n in names:
        v = None
        if settings is None:
            break
        if isinstance(settings, Mapping):
            v = settings.get(n)
        else:
            v = getattr(settings, n, None)
            if v is None and hasattr(settings, "get") and callable(settings.get):
                try:
                    v = settings.get(n)
                except Exception:  # noqa: BLE001
                    v = None
            if v is None:
                tools = getattr(settings, "tools", None)
                if isinstance(tools, Mapping):
                    v = tools.get(n)
            if v is None:       # WorkbenchSettings'te alanı olmayan yollar (foam_root, paraview_exe): settings.extra
                extra = getattr(settings, "extra", None)
                if isinstance(extra, Mapping):
                    v = extra.get(n)
        if v:
            return _resolve(name, str(v))
    env = os.environ.get("MTAGWB_" + name.upper())
    if env:
        return env
    if default is not None:
        return default
    return _resolve(name, dflt)


def _resolve(name: str, value: str) -> str:
    """Bileşen klasörleri: boş / eski varsayılan dış yol -> gömülü klasör (varsa)."""
    from workbench.core import settings as _s
    if name in _s.BUNDLED:
        return _s.resolve_tool_dir(name, value)
    return value


def exe_path(p: str | os.PathLike) -> str:
    """Windows'ta '.exe' ekler; başka yerde, '.exe'siz dosya varsa onu (geliştirme/test), yoksa '.exe'li adı verir."""
    s = str(p)
    if s.lower().endswith(".exe"):
        return s
    if IS_WINDOWS:
        return s + ".exe"
    return s if os.path.exists(s) and not os.path.exists(s + ".exe") else s + ".exe"


def find_exe(dirs: Iterable[str | os.PathLike], name: str) -> str:
    """dirs içinde name(.exe) ara; bulunamazsa ilk dizindeki beklenen yol."""
    dirs = [Path(d) for d in dirs]
    for d in dirs:
        c = exe_path(d / name)
        if os.path.exists(c):
            return c
    return exe_path(dirs[0] / name)


# --------------------------------------------------------------------------------------------- süreçler
def _kill_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if IS_WINDOWS:
        try:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=15,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:  # noqa: BLE001
            pass
        try:
            proc.kill()
        except OSError:
            pass
        return
    try:
        pgid = os.getpgid(proc.pid)
    except OSError:
        pgid = None
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            if pgid is not None:
                os.killpg(pgid, sig)
            else:
                proc.send_signal(sig)
        except (OSError, ProcessLookupError):
            return
        try:
            proc.wait(timeout=2.0)
            return
        except subprocess.TimeoutExpired:
            continue


#: run_process'in canlı süreçleri (zorla iptal: kill_live_processes)
_LIVE: set = set()
_LIVE_LOCK = threading.Lock()


def live_processes() -> list:
    with _LIVE_LOCK:
        return [p for p in _LIVE if p.poll() is None]


def kill_live_processes() -> int:
    """run_process ile başlatılmış, hâlâ çalışan tüm süreç ağaçlarını öldür (zorla iptal). Öldürülen sayısı."""
    n = 0
    for p in live_processes():
        _kill_tree(p)
        n += 1
    return n


def _popen_flags() -> dict:
    if IS_WINDOWS:
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {"start_new_session": True}


def decode_line(raw: bytes) -> str:
    """Araç çıktısını çöz: önce UTF-8; olmazsa yerel ANSI kod sayfası (Türkçe Windows'ta cp1254), son çare 'replace'.

    Bazı araçlar (MinGW OpenFOAM, eski C++ exe'ler) yerel kod sayfasıyla yazar; yalnız UTF-8 + 'replace' Türkçe
    harfleri '?' karakterine çevirirdi."""
    try:
        return raw.decode("utf-8").rstrip("\r\n")
    except UnicodeDecodeError:
        pass
    import locale
    enc = locale.getpreferredencoding(False) or "cp1254"
    if enc.lower().replace("-", "") in ("utf8", "ascii", "ansix3.41968", "usascii"):
        enc = "cp1254"          # UTF-8 yereli (Linux) ama girdi UTF-8 değil: Türkçe Windows aracı varsay
    try:
        return raw.decode(enc).rstrip("\r\n")
    except (UnicodeDecodeError, LookupError):
        return raw.decode("utf-8", errors="replace").rstrip("\r\n")


def format_cmd(cmd: Iterable) -> str:
    out = []
    for a in cmd:
        a = str(a)
        out.append(f'"{a}"' if (" " in a or not a) else a)
    return " ".join(out)


def run_process(cmd: list, cwd: str | os.PathLike | None = None, env: Mapping | None = None,
                log: Callable[[str], None] | None = None, cancel: threading.Event | None = None,
                capture: list | None = None, timeout: float | None = None, log_file: str | os.PathLike | None = None,
                echo: bool = True) -> int:
    """Alt süreci çalıştırır; stdout+stderr satır satır `log`'a (çağıranın iş parçacığında) gider.

    `capture` verilirse satırlar oraya da eklenir. `log_file` verilirse tam çıktı dosyaya yazılır.
    İptalde süreç ağacı öldürülür ve RC_CANCELLED döner; başlatılamazsa RC_START_FAILED.
    """
    cmd = [str(c) for c in cmd]
    log = log or (lambda s: None)
    if echo:
        log("> " + format_cmd(cmd))
    try:
        proc = subprocess.Popen(cmd, cwd=str(cwd) if cwd else None, env=dict(env) if env is not None else None,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                **_popen_flags())
    except (FileNotFoundError, PermissionError, OSError) as exc:
        log(f"HATA: süreç başlatılamadı: {cmd[0]} ({exc})")
        return RC_START_FAILED
    with _LIVE_LOCK:
        _LIVE.add(proc)
    q: "queue.Queue[str | None]" = queue.Queue()

    def reader():
        try:
            for raw in iter(proc.stdout.readline, b""):
                q.put(decode_line(raw))
        finally:
            q.put(None)

    t = threading.Thread(target=reader, daemon=True)
    t.start()
    fh = None
    if log_file:
        try:
            Path(log_file).parent.mkdir(parents=True, exist_ok=True)
            fh = open(log_file, "w", encoding="utf-8", newline="\n")
        except OSError:
            fh = None
    t0 = time.monotonic()
    rc_override = None
    t_kill = None
    done = False
    t_flush = t0
    try:
        while not done:
            try:
                line = q.get(timeout=0.1)
            except queue.Empty:
                line = ""
                if fh:              # canlı izleyiciler (detjob LogFollower) log dosyasını en geç ~0,2 sn geriden görsün
                    fh.flush()
                    t_flush = time.monotonic()
                if cancel is not None and cancel.is_set() and rc_override is None:
                    rc_override = RC_CANCELLED
                    _kill_tree(proc)
                    t_kill = time.monotonic()
                if timeout is not None and time.monotonic() - t0 > timeout and rc_override is None:
                    rc_override = RC_TIMEOUT
                    log(f"HATA: zaman aşımı ({timeout:g} s), süreç sonlandırılıyor")
                    _kill_tree(proc)
                    t_kill = time.monotonic()
                if t_kill is not None and time.monotonic() - t_kill > KILL_PIPE_GRACE:
                    # süreç öldü ama bir torun boruyu açık tutuyor (Windows'ta kopuk süreç): sonsuza dek bekleme
                    log("UYARI: çıktı borusu kapanmadı; okuma bırakıldı")
                    break
                continue
            if line is None:
                done = True
                break
            if fh:
                fh.write(line + "\n")
                now = time.monotonic()
                if now - t_flush >= 0.2:
                    fh.flush()
                    t_flush = now
            if capture is not None:
                capture.append(line)
            log(line)
            if cancel is not None and cancel.is_set() and rc_override is None:
                rc_override = RC_CANCELLED
                _kill_tree(proc)
    finally:
        if rc_override is not None:
            _kill_tree(proc)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            _kill_tree(proc)
        if fh:
            fh.close()
        with _LIVE_LOCK:
            _LIVE.discard(proc)
    if rc_override is None and cancel is not None and cancel.is_set() and proc.returncode not in (0, None):
        return RC_CANCELLED
    return rc_override if rc_override is not None else proc.returncode


def launch_gui(cmd: list, env: Mapping | None = None, cwd: str | os.PathLike | None = None,
               log_path: str | os.PathLike | None = None) -> subprocess.Popen:
    """Bileşenin kendi arayüzünü açar (Popen döner; çağıran kapanmasını bekler).

    log_path verilirse arayüzün stdout/stderr çıktısı oraya yazılır (açılışta çökerse nedeni görülsün diye)."""
    cmd = [str(c) for c in cmd]
    fh = None
    if log_path:
        try:
            fh = open(log_path, "w", encoding="utf-8", errors="replace")  # noqa: SIM115
        except OSError:
            fh = None
    try:
        kw = dict(cwd=str(cwd) if cwd else None, env=dict(env) if env is not None else None,
                  stdin=subprocess.DEVNULL, stdout=fh or subprocess.DEVNULL,
                  stderr=subprocess.STDOUT if fh else subprocess.DEVNULL)
        flags = _popen_flags()
        if IS_WINDOWS:
            # MiHAD'ın (ya da MCP sunucusunun) iş nesnesinden kop: MiHAD kapanınca arayüz kapanmasın
            try:
                return subprocess.Popen(cmd, creationflags=flags["creationflags"]
                                        | getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0x01000000), **kw)
            except OSError:
                pass
        return subprocess.Popen(cmd, **kw, **flags)
    finally:
        if fh:
            fh.close()


def gui_python_exe(python: str | os.PathLike) -> str:
    """Windows'ta python.exe yerine yanındaki pythonw.exe (arayüz açılırken konsol penceresi çıkmasın)."""
    p = Path(str(python))
    if IS_WINDOWS and p.name.lower() == "python.exe" and (p.parent / "pythonw.exe").is_file():
        return str(p.parent / "pythonw.exe")
    return str(p)


def open_with_system(path: str | os.PathLike) -> None:
    """Dosyayı/dizini işletim sisteminin ilişkili uygulamasıyla aç (.scdoc -> SpaceClaim, dizin -> Gezgin)."""
    path = str(path)
    if not os.path.exists(path):
        raise EngineError(f"Dosya bulunamadı: {path}")
    if IS_WINDOWS:
        try:
            os.startfile(path)  # type: ignore[attr-defined]  # noqa: S606
        except OSError as exc:
            raise EngineError(f"{Path(path).suffix or 'dizin'} için ilişkili bir uygulama yok: {path} ({exc})") from exc
    else:
        opener = shutil.which("xdg-open") or shutil.which("open")
        if not opener:
            raise EngineError(f"Dosyayı açacak bir uygulama bulunamadı: {path}")
        subprocess.Popen([opener, path], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, **_popen_flags())


# --------------------------------------------------------------------------------------------- dosya / json
def read_json_atomic(path: str | os.PathLike, retries: int = 6, delay: float = 0.15):
    """JSON oku. Dosya yoksa None; yazım sürüyorsa (kısmi içerik) birkaç kez yeniden dener; olmazsa None."""
    p = Path(path)
    for i in range(max(1, retries)):
        try:
            return json.loads(p.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            return None
        except (json.JSONDecodeError, PermissionError, OSError):
            if i + 1 < retries:
                time.sleep(delay)
    return None


def write_json_atomic(path: str | os.PathLike, data) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    fsutil.replace(tmp, p)       # Windows kilidinde kısa geri çekilmeli yeniden deneme
    return p


def file_sha256(path: str | os.PathLike, chunk: int = 1 << 20) -> str | None:
    """Dosyanın SHA-256'sı (onaltılık); okunamazsa None."""
    import hashlib
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for b in iter(lambda: f.read(chunk), b""):
                h.update(b)
    except OSError:
        return None
    return h.hexdigest()


def text_sha256(text: str) -> str:
    import hashlib
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def json_content_sha256(path: str | os.PathLike) -> str | None:
    """JSON belgesinin İÇERİK özeti (biçimlendirme/anahtar sırasından bağımsız); JSON değilse ham bayt özeti."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return file_sha256(path)
    return text_sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")))


def file_stamp(path: str | os.PathLike) -> list | None:
    """[mtime_ns, boyut]; dosya yoksa None."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return [int(st.st_mtime_ns), int(st.st_size)]


def settled(*paths: str | os.PathLike, age: float = 0.3) -> bool:
    """Dosyalar en az `age` saniyedir değişmedi mi (yazım sürüyor olabilir: canlı toplama bir sonraki turu bekler)."""
    now = time.time()
    for p in paths:
        try:
            if now - os.stat(p).st_mtime < age:
                return False
        except OSError:
            continue
    return True


def reset_dir(p: str | os.PathLike) -> Path:
    p = Path(p)
    shutil.rmtree(p, ignore_errors=True)
    p.mkdir(parents=True, exist_ok=True)
    return p


# --------------------------------------------------------------------------------------------- bağlam yardımcıları
def upstream_output(ctx: EngineContext, key: str, types: Iterable | None = None):
    """Üst hücrelerin çıktılarında `key` taşıyan ilk (en yakın = listede son) hücre ve değeri: (cell, value)."""
    for c in reversed(list(ctx.inputs or [])):
        if types is not None and c.type not in tuple(types):
            continue
        v = (c.outputs or {}).get(key)
        if v not in (None, "", [], {}):
            return c, v
    return None, None


def check_cancel(ctx: EngineContext) -> None:
    if ctx.cancel is not None and ctx.cancel.is_set():
        raise EngineCancelled()


def num(v, default=None):
    """Sayıya çevir (float); olmazsa default."""
    try:
        if isinstance(v, bool):
            return float(v)
        return float(v)
    except (TypeError, ValueError):
        return default


def fmt_num(v) -> str:
    """Komut satırı için sayı biçimi: tam duyarlık, ondalık nokta."""
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float) or type(v).__name__.startswith(("float", "int")):   # numpy sayıları dahil
        try:
            f = float(v)
        except (TypeError, ValueError):
            return str(v)
        if f == int(f) and abs(f) < 1e15:
            return str(int(f))
        return repr(f)
    return str(v)


def safe_name(s: str) -> str:
    import re
    return re.sub(r"[^A-Za-z0-9_]+", "_", str(s)).strip("_") or "x"
