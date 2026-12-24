"""Disk üzerinde durumlu, ayrık koşuculu işler (PLAN_MCP.md §2 "Job persistence", "Detached runner").

`state_dir/jobs/<job_id>/`:
  job.json        spec (değişmez)
  launch.json     {runner_pid, survives_client_exit, launched_at, launched_ts}  (başlatan sunucu yazar)
  runner.json     {runner_pid, child_pid, child_image, started_at, started_ts, heartbeat_at, heartbeat_ts}
  log.txt         çocuğun ham çıktısı
  runner.err      koşucunun kendi stderr çıktısı
  cancel.request  iptal bayrağı
  exit.json       {rc, state, reason, ended_at, ended_ts}  (os.replace ile atomik)
  result.json     worker türleri

Durum: exit.json varsa ondan; yoksa koşucu ölü ya da kalp atışı HEARTBEAT_STALE_SEC'ten eski ise "lost";
yoksa "running". Başka bir istemci ya da yeniden başlayan sunucu aynı dosyaları okur.

Ağ (kind="mesh") işleri ortak ayrık iş sözleşmesine de uyar (docs/CANLI_IZLEME_PLAN.md §2, §7): job.json'a
`schema/tool/title/owner/anchor/steps` eklenir ve `<cwd>/.detjob/active.json` işaretçisi iş klasörünü gösterir;
böylece polyMesher GUI ve MiHAD `detjob.find_active(<cfg klasörü>)` ile işi bulup canlı izler.

Komutta / çıktı yollarında / result_file'da `{job_dir}` yer tutucusu iş klasörüyle değiştirilir (worker'ın
`--out {job_dir}/result.json` yazabilmesi için).
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import secrets
import shutil
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterator, Literal

from . import procutil
from .config import RUN_SCRIPT, ServerConfig
from .errors import PmMcpError
from .textdecode import read_lines

IS_WINDOWS = sys.platform == "win32"

HEARTBEAT_SEC = 2.0
HEARTBEAT_STALE_SEC = 20.0
STARTUP_GRACE_SEC = 20.0
CANCEL_GRACE_SEC = 3.0
LOCK_TIMEOUT_SEC = 30.0
JOB_ID_RE = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{4}$")
JOB_KINDS = ("mesh", "tessellate", "quality", "compare", "tune", "checkmesh")
# Ağ dışı (hafif) işlerin aynı anda en fazla sayısı; PM_MCP_MAX_LIGHT_JOBS ile değiştirilebilir.
LIGHT_MAX_JOBS = max(1, int(os.environ.get("PM_MCP_MAX_LIGHT_JOBS", "2") or 2))
STATES = ("running", "done", "error", "cancelled", "lost")
ENV_EXTRA_ALLOWED = ("PM_DIAG", "PM_JT_DIAG")
LOG_READ_MAX_BYTES = 64 * 1024 * 1024
DETJOB_SCHEMA = "detjob/1"
DETJOB_DIRNAME = ".detjob"


# --------------------------------------------------------------------------------------------- veri
@dataclass
class JobSpec:
    kind: Literal["mesh", "tessellate", "quality", "compare", "checkmesh"]
    cmd: list[str]
    cwd: Path
    label: str = ""
    inputs: dict = field(default_factory=dict)
    outputs: dict[str, str] = field(default_factory=dict)
    locks: list[str] = field(default_factory=list)
    env_extra: dict[str, str] = field(default_factory=dict)
    max_runtime_sec: float | None = None
    result_file: str | None = None
    child_image: str = "polyMesher.exe"


@dataclass
class JobRecord:
    job_id: str
    kind: str
    state: str
    exit_code: int | None
    label: str
    cwd: str
    cmd: list[str]
    inputs: dict
    outputs: dict
    log_path: str
    result_path: str | None
    created_at: str
    started_at: str | None
    ended_at: str | None
    elapsed_s: float
    runner_pid: int | None
    child_pid: int | None
    survives_client_exit: bool | None
    reason: str
    stalled: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


# --------------------------------------------------------------------------------------------- dosya yardımcıları
def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def write_json_atomic(path: Path, data: dict) -> None:
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{secrets.token_hex(3)}.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
        fh.flush()
        with contextlib.suppress(OSError):
            os.fsync(fh.fileno())
    for i in range(10):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:  # Windows: hedef o an başka süreçte açık
            time.sleep(0.05 * (i + 1))
    try:
        os.replace(tmp, path)
    except OSError:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise


class _Unreadable:
    """read_json(strict=True) sentinel: dosya var ama okunamadı (ör. Windows paylaşım ihlali)."""
    def __repr__(self) -> str:  # pragma: no cover
        return "<UNREADABLE>"

    def __bool__(self) -> bool:
        return False


_UNREADABLE = _Unreadable()


def read_json(path: Path, *, strict: bool = False):
    """JSON sözlüğü oku. Dosya yoksa ya da sözlük değilse None. `strict=True` iken dosya var ama 3 denemede
    okunamıyorsa (OSError / yarım yazım) `_UNREADABLE` döner; böylece çağıran "yok" ile "geçici okunamadı"yı ayırır."""
    unreadable = False
    for _ in range(3):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                d = json.load(fh)
            return d if isinstance(d, dict) else None
        except FileNotFoundError:
            return None
        except (OSError, json.JSONDecodeError):
            unreadable = True
            time.sleep(0.05)
    return _UNREADABLE if (strict and unreadable) else None


def _norm_lock(p: str) -> str:
    return os.path.normcase(os.path.realpath(os.path.abspath(p)))


def _overlap(a: str, b: str) -> bool:
    try:
        c = os.path.commonpath([a, b])
    except ValueError:
        return False
    return c == a or c == b


def _subst(v, job_dir: str):
    if isinstance(v, str):
        return v.replace("{job_dir}", job_dir)
    if isinstance(v, list):
        return [_subst(x, job_dir) for x in v]
    if isinstance(v, dict):
        return {k: _subst(x, job_dir) for k, x in v.items()}
    return v


def count_lines(path: Path, chunk: int = 4 << 20) -> int:
    """Dosyadaki satır sayısı (b"\\n" sayımı, sonda yeni satırsız son satır dahil); belleğe tümü okunmaz."""
    n = 0
    last = b"\n"
    with open(path, "rb") as fh:
        while True:
            buf = fh.read(chunk)
            if not buf:
                break
            n += buf.count(b"\n")
            last = buf[-1:]
    return n + (0 if last == b"\n" else 1)


def _tail_lines(path: Path, n: int, block: int = 1 << 20) -> list[str]:
    """Dosyanın son `n` satırı; sondan blok blok okur (en çok LOG_READ_MAX_BYTES bayt)."""
    if n <= 0:
        return []
    with open(path, "rb") as fh:
        size = fh.seek(0, os.SEEK_END)
        pos = size
        data = b""
        while pos > 0 and data.count(b"\n") <= n and len(data) < LOG_READ_MAX_BYTES:
            step = min(block, pos)
            pos -= step
            fh.seek(pos)
            data = fh.read(step) + data
    if pos > 0:  # ilk satır yarım olabilir
        nl = data.find(b"\n")
        data = data[nl + 1:] if nl >= 0 else data
    from .textdecode import split_lines
    return split_lines(data)[-n:]


def _read_window(path: Path, total: int, start: int, count: int | None) -> tuple[list[str], int]:
    """Büyük logda `start` (1 tabanlı) satırından en çok `count` satır; LOG_READ_MAX_BYTES'tan fazla okumaz.
    Satır başlangıcına kadar baytlar akışla atlanır."""
    if start > total:
        return [], start
    want = LOG_READ_MAX_BYTES if count is None else max(0, int(count))
    out: list[bytes] = []
    got = 0
    with open(path, "rb") as fh:
        lineno = 0
        for raw in fh:
            lineno += 1
            if lineno < start:
                continue
            out.append(raw)
            got += len(raw)
            if len(out) >= want or got >= LOG_READ_MAX_BYTES:
                break
    from .textdecode import split_lines
    return split_lines(b"".join(out)), start


@contextlib.contextmanager
def file_lock(path: Path, timeout: float = LOCK_TIMEOUT_SEC) -> Iterator[None]:
    """Süreçler arası özel kilit: Windows msvcrt.locking, POSIX fcntl.flock."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(path, "a+b")  # noqa: SIM115
    t0 = time.monotonic()
    try:
        if IS_WINDOWS:  # pragma: no cover - Windows
            import msvcrt
            while True:
                try:
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() - t0 > timeout:
                        raise PmMcpError("İş kilidi alınamadı (başka bir sunucu meşgul); biraz sonra yeniden deneyin.",
                                         code="lock_timeout") from None
                    time.sleep(0.1)
            try:
                yield
            finally:
                try:
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
        else:
            import fcntl
            while True:
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic() - t0 > timeout:
                        raise PmMcpError("İş kilidi alınamadı (başka bir sunucu meşgul); biraz sonra yeniden deneyin.",
                                         code="lock_timeout") from None
                    time.sleep(0.05)
            try:
                yield
            finally:
                with contextlib.suppress(OSError):
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    finally:
        fh.close()


# --------------------------------------------------------------------------------------------- detjob uyumu
def detjob_fields(job_id: str, d: Path, cmd: list[str], cwd: Path, spec: "JobSpec") -> dict:
    """Ağ işinin job.json'una eklenen ortak ayrık iş alanları (detjob/1). `kind` polymesher_mcp'nin kalır."""
    return {
        "schema": DETJOB_SCHEMA, "tool": "polymesher", "title": spec.label or "polyMesher ağ işi",
        "anchor": str(cwd), "owner": {"app": "polymesher_mcp", "pid": os.getpid()}, "input_key": "",
        "steps": [{"name": "polyMesher", "role": "main", "argv": list(cmd), "cwd": str(cwd),
                   "log": str(d / "log.txt"), "log_mode": "a", "env_set": dict(spec.env_extra), "env_unset": [],
                   "path_prepend": [], "allow_fail": False, "stop_file": None, "stop_content": "stop\n",
                   "grace_s": 0}],
        "max_runtime_s": spec.max_runtime_sec,
        "meta": {"pm_mcp_job_id": job_id, "cfg_path": (spec.inputs or {}).get("cfg_path"),
                 "mode": (spec.inputs or {}).get("mode"), "outputs": dict(spec.outputs or {})},
    }


def _load_detjob(mesher_dir: str | os.PathLike | None = None):
    """Ortak detjob kitaplığı (varsa): polyMesher'ın kopyası (pmgui/detjob.py) ya da MiHAD çekirdeği. Yoksa None."""
    import importlib.util
    if "pm_mcp_detjob" in sys.modules:
        return sys.modules["pm_mcp_detjob"]
    here = Path(__file__).resolve()
    cands = [here.parents[3] / "workbench" / "core" / "detjob.py",
             here.parents[3] / "bilesenler" / "polymesher" / "pmgui" / "detjob.py"]
    if mesher_dir:
        cands.insert(0, Path(mesher_dir) / "pmgui" / "detjob.py")
    for c in cands:
        if c.is_file():
            try:
                spec = importlib.util.spec_from_file_location("pm_mcp_detjob", c)
                mod = importlib.util.module_from_spec(spec)
                sys.modules["pm_mcp_detjob"] = mod
                spec.loader.exec_module(mod)
                return mod
            except Exception:  # noqa: BLE001
                sys.modules.pop("pm_mcp_detjob", None)
                continue
    return None


def active_pointer(anchor: Path) -> dict | None:
    return read_json(Path(anchor) / DETJOB_DIRNAME / "active.json")


def write_active_pointer(anchor: Path, job_id: str, job_dir: Path, mesher_dir=None) -> None:
    """`<anchor>/.detjob/active.json` -> bu iş. Çapada başka bir uygulamanın etkin işi varsa (ör. polyMesher GUI'nin
    kendi koşusu) üzerine yazılmaz: lock_conflict."""
    base = Path(anchor) / DETJOB_DIRNAME
    base.mkdir(parents=True, exist_ok=True)
    with file_lock(base / "lock"):
        cur = read_json(base / "active.json")
        if cur and cur.get("job_dir") and os.path.normcase(str(cur["job_dir"])) != os.path.normcase(str(job_dir)):
            dj = _load_detjob(mesher_dir)
            if dj is not None:
                try:
                    other = dj.get(cur["job_dir"])
                    owner = (getattr(other, "owner", None) or {}).get("app")
                    if other.active() and owner != "polymesher_mcp":
                        raise PmMcpError(f"Bu klasörde başka bir uygulamanın ({owner or '?'}) işi sürüyor: "
                                         f"{other.title or other.job_id}. Bitmesini bekleyin ya da o uygulamadan "
                                         "durdurun.", code="lock_conflict",
                                         details={"job_dir": str(cur["job_dir"])})
                except PmMcpError:
                    raise
                except Exception:  # noqa: BLE001 - bozuk/silinmiş işaretçi: üzerine yazılır
                    pass
        write_json_atomic(base / "active.json", {"schema": DETJOB_SCHEMA, "job_id": job_id, "job_dir": str(job_dir)})


def new_job_id() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)


# --------------------------------------------------------------------------------------------- JobStore
class JobStore:
    def __init__(self, cfg: ServerConfig) -> None:
        self.cfg = cfg
        self.root = cfg.jobs_dir
        self.lock_path = cfg.state_dir / "jobs.lock"
        self.root.mkdir(parents=True, exist_ok=True)

    # ----------------------------------------------------------------------------- yollar
    def job_dir(self, job_id: str) -> Path:
        if not isinstance(job_id, str) or not JOB_ID_RE.match(job_id):
            raise PmMcpError(f"Geçersiz iş kimliği: {job_id!r} (biçim YYYYMMDD-HHMMSS-xxxx).", code="not_found")
        d = self.root / job_id
        if not (d / "job.json").is_file():
            raise PmMcpError(f"İş bulunamadı: {job_id}", code="not_found")
        return d

    def _ids(self) -> list[str]:
        try:
            names = os.listdir(self.root)
        except OSError:
            return []
        return sorted((n for n in names if JOB_ID_RE.match(n) and (self.root / n / "job.json").is_file()),
                      reverse=True)

    # ----------------------------------------------------------------------------- durum
    def _record(self, job_id: str, d: Path) -> JobRecord:
        job = read_json(d / "job.json") or {}
        launch = read_json(d / "launch.json") or {}
        runner_raw = read_json(d / "runner.json", strict=True)
        runner_unreadable = runner_raw is _UNREADABLE
        runner = {} if runner_unreadable else (runner_raw or {})
        exit_ = read_json(d / "exit.json", strict=True)
        now = time.time()
        runner_pid = runner.get("runner_pid") or launch.get("runner_pid")
        child_pid = runner.get("child_pid")
        started_ts = runner.get("started_ts") or launch.get("launched_ts")
        started_at = runner.get("started_at") or launch.get("launched_at")
        ended_at = None
        ended_ts = None
        exit_code = None
        reason = ""
        stalled = False
        if exit_ is _UNREADABLE:  # exit.json var ama geçici okunamıyor: iş bitmek üzere, kayıp sayma
            state = "running"
            exit_ = None
        elif exit_ is not None:
            state = exit_.get("state") or "error"
            exit_code = exit_.get("rc")
            reason = exit_.get("reason") or ""
            ended_at = exit_.get("ended_at")
            ended_ts = exit_.get("ended_ts")
        else:
            state = "running"
            if not runner_unreadable:
                hb = runner.get("heartbeat_ts")
                alive = self._runner_alive(d, job, launch, runner) if runner_pid else None
                if hb is not None:
                    stale = now - float(hb) > HEARTBEAT_STALE_SEC
                else:
                    t_ref = launch.get("launched_ts") or job.get("created_ts") or now
                    stale = now - float(t_ref) > STARTUP_GRACE_SEC
                if stale or alive is False:
                    # yarış: koşucu tam o an exit.json yazmış olabilir
                    exit_ = read_json(d / "exit.json")
                    if exit_ is not None:
                        return self._record(job_id, d)
                    if alive:  # kalp atışı eski ama koşucu yaşıyor (ağır yük / uyku): çalışıyor, takılmış olabilir
                        stalled = True
                        reason = "kalp atışı gecikti ama koşucu süreci yaşıyor"
                    else:
                        state = "lost"
                        reason = "koşucu süreci yanıt vermiyor (kalp atışı yok)" if alive is not False \
                            else "koşucu süreci beklenmedik şekilde sonlandı"
                        ended_ts = runner.get("heartbeat_ts")
                        if self._child_alive(d, job, launch, runner):
                            reason += "; çocuk süreç hâlâ çalışıyor (kilitler korunuyor)"
        if started_ts is not None:
            end = float(ended_ts) if ended_ts is not None else (now if state == "running" else now)
            elapsed = max(0.0, end - float(started_ts))
        else:
            elapsed = 0.0
        result_path = job.get("result_file")
        if result_path:
            rp = Path(result_path)
            result_path = str(rp if rp.is_absolute() else d / rp)
        survives = launch.get("survives_client_exit")
        return JobRecord(
            job_id=job_id, kind=job.get("kind", "?"), state=state, exit_code=exit_code, label=job.get("label", ""),
            cwd=job.get("cwd", ""), cmd=list(job.get("cmd", [])), inputs=dict(job.get("inputs", {})),
            outputs=dict(job.get("outputs", {})), log_path=str(d / "log.txt"), result_path=result_path,
            created_at=job.get("created_at", ""), started_at=started_at, ended_at=ended_at,
            elapsed_s=round(elapsed, 2), runner_pid=runner_pid, child_pid=child_pid,
            survives_client_exit=survives if survives is None else bool(survives), reason=reason,
            stalled=stalled,
        )

    @staticmethod
    def _ref_ts(job: dict, launch: dict, runner: dict) -> float | None:
        v = runner.get("started_ts") or launch.get("launched_ts") or job.get("created_ts")
        try:
            return float(v) if v is not None else None
        except (TypeError, ValueError):
            return None

    def _runner_alive(self, d: Path, job: dict, launch: dict, runner: dict) -> bool:
        """Koşucu süreci (pid + kimlik: saklı ctime / başlangıç zamanı / imaj) yaşıyor mu?"""
        pid = runner.get("runner_pid") or launch.get("runner_pid")
        ct = runner.get("runner_ctime") or launch.get("runner_ctime")
        return procutil.identity_alive(pid, ct, (Path(sys.executable).name, "python.exe", "python"))

    def _child_alive(self, d: Path, job: dict, launch: dict, runner: dict) -> bool:
        pid = runner.get("child_pid")
        if not pid:
            return False
        img = runner.get("child_image") or job.get("child_image") or "polyMesher.exe"
        return procutil.identity_alive(pid, runner.get("child_ctime"), (img,))

    def active(self) -> list[JobRecord]:
        """Slot ve çıktı kilidi tutan işler: çalışanlar + koşucusu kaybolmuş ama çocuğu hâlâ yaşayanlar."""
        procutil.reap()
        res = []
        for jid in self._ids():
            d = self.root / jid
            if (d / "exit.json").exists():
                continue
            try:
                r = self._record(jid, d)
                if r.state == "running":
                    res.append(r)
                elif r.state == "lost":
                    runner = read_json(d / "runner.json") or {}
                    if self._child_alive(d, read_json(d / "job.json") or {}, read_json(d / "launch.json") or {}, runner):
                        res.append(r)
            except Exception:  # noqa: BLE001
                continue
        return res

    def get(self, job_id: str) -> JobRecord:
        procutil.reap()
        return self._record(job_id, self.job_dir(job_id))

    def list(self, state: str | None = None, kind: str | None = None, limit: int = 20) -> list[JobRecord]:  # noqa: A003
        procutil.reap()
        out: list[JobRecord] = []
        for jid in self._ids():
            try:
                r = self._record(jid, self.root / jid)
            except Exception:  # noqa: BLE001
                continue
            if state and r.state != state:
                continue
            if kind and r.kind != kind:
                continue
            out.append(r)
            if limit and len(out) >= limit:
                break
        return out

    def _running(self) -> list[JobRecord]:
        procutil.reap()
        res = []
        for jid in self._ids():
            d = self.root / jid
            if (d / "exit.json").exists():
                continue
            try:
                r = self._record(jid, d)
            except Exception:  # noqa: BLE001
                continue
            if r.state == "running":
                res.append(r)
        return res

    def running_count(self) -> int:
        return len(self._running())

    # ----------------------------------------------------------------------------- başlatma
    def _check_cmd(self, cmd: list[str]) -> None:
        if not cmd:
            raise PmMcpError("Boş komut.", code="invalid")
        allowed = {os.path.normcase(os.path.abspath(sys.executable)), os.path.normcase(str(self.cfg.polymesher_exe))}
        first = os.path.normcase(os.path.abspath(cmd[0])) if os.path.isabs(cmd[0]) else os.path.normcase(cmd[0])
        prefix = list(self.cfg.exe_prefix)
        if prefix and cmd[:len(prefix)] == prefix:
            return
        if first in allowed:
            return
        raise PmMcpError(f"İzin verilmeyen yürütülebilir dosya: {cmd[0]} (yalnız yapılandırılmış polyMesher ve "
                         "sunucunun Python'u çalıştırılabilir).", code="not_allowed")

    def start(self, spec: JobSpec) -> JobRecord:
        if spec.kind not in JOB_KINDS:
            raise PmMcpError(f"Bilinmeyen iş türü: {spec.kind}", code="invalid")
        bad_env = [k for k in spec.env_extra if k not in ENV_EXTRA_ALLOWED and not k.startswith("PM_MCP_")]
        if bad_env:
            raise PmMcpError(f"İzin verilmeyen ortam değişkeni: {', '.join(bad_env)} "
                             f"(yalnız {', '.join(ENV_EXTRA_ALLOWED)}).", code="not_allowed")
        cwd = Path(spec.cwd)
        if not cwd.is_dir():
            raise PmMcpError(f"Çalışma klasörü bulunamadı: {cwd}", code="not_found")
        self._check_cmd([str(c) for c in spec.cmd])
        if spec.max_runtime_sec is not None and spec.max_runtime_sec <= 0:
            raise PmMcpError("max_runtime pozitif olmalı.", code="invalid")

        with file_lock(self.lock_path):
            # Ağ (mesh) işleri max_jobs ile sınırlı; hafif işler (tessellate/quality/compare) kendi
            # sınırıyla (LIGHT_MAX_JOBS) sayılır, böylece ağ koşarken geometri/kalite denetimi yapılabilir.
            heavy = spec.kind in ("mesh", "tune")
            running = [r for r in self.active() if (r.kind in ("mesh", "tune")) == heavy]
            limit = self.cfg.max_jobs if heavy else LIGHT_MAX_JOBS
            if len(running) >= limit:
                ids = ", ".join(r.job_id for r in running)
                raise PmMcpError(f"Aynı anda en fazla {limit} {'ağ' if heavy else 'yardımcı'} işi çalışabilir; "
                                 f"şu an çalışan: {ids}. "
                                 "Bitmesini bekleyin (wait_job) ya da iptal edin (cancel_job).", code="max_jobs",
                                 details={"running": [r.job_id for r in running]})
            # iş klasörü
            for _ in range(20):
                job_id = new_job_id()
                d = self.root / job_id
                try:
                    d.mkdir(parents=True)
                    break
                except FileExistsError:
                    continue
            else:  # pragma: no cover
                raise PmMcpError("İş kimliği üretilemedi.", code="io_error")
            jd = str(d)
            cmd = _subst([str(c) for c in spec.cmd], jd)
            outputs = _subst(dict(spec.outputs), jd)
            locks = [_norm_lock(_subst(str(x), jd)) for x in spec.locks]
            # çıktı kilitleri
            for r in running:
                other = read_json(self.root / r.job_id / "job.json") or {}
                for a in locks:
                    for b in other.get("locks", []):
                        if _overlap(a, b):
                            shutil.rmtree(d, ignore_errors=True)
                            raise PmMcpError(f"Çıktı yolu çalışan başka bir işle çakışıyor ({r.job_id}): {a}. "
                                             "O iş bitene kadar bekleyin ya da başka bir çıktı klasörü kullanın.",
                                             code="lock_conflict", details={"job_id": r.job_id, "path": a})
            result_file = _subst(spec.result_file, jd) if spec.result_file else None
            child_image = spec.child_image
            if self.cfg.exe_prefix and cmd[:len(self.cfg.exe_prefix)] == list(self.cfg.exe_prefix):
                child_image = Path(self.cfg.exe_prefix[0]).name
            elif os.path.normcase(os.path.abspath(cmd[0])) == os.path.normcase(os.path.abspath(sys.executable)):
                child_image = Path(sys.executable).name
            job = {
                "job_id": job_id, "kind": spec.kind, "label": spec.label, "cmd": cmd, "cwd": str(cwd),
                "inputs": spec.inputs, "outputs": outputs, "locks": locks, "env_extra": dict(spec.env_extra),
                "max_runtime_sec": spec.max_runtime_sec, "result_file": result_file, "child_image": child_image,
                "priority": self.cfg.job_priority, "polymesher_exe": str(self.cfg.polymesher_exe),
                "created_at": now_iso(), "created_ts": time.time(), "server_pid": os.getpid(),
            }
            if spec.kind == "mesh":
                job.update(detjob_fields(job_id, d, cmd, cwd, spec))
            write_json_atomic(d / "job.json", job)
            if spec.kind == "mesh":
                try:
                    write_active_pointer(cwd, job_id, d, getattr(self.cfg, "mesher_dir", None))
                except PmMcpError:
                    shutil.rmtree(d, ignore_errors=True)
                    raise
            runner_cmd = [sys.executable, "-I", str(RUN_SCRIPT), "--runner", jd]
            env = dict(os.environ)  # not: `-I` PYTHON* ortam değişkenlerini yok sayar; UTF-8 ayarı burada etkisizdir
            try:
                pid, ok = procutil.spawn_detached(runner_cmd, d, env, stdout_path=d / "runner.err")
            except OSError as exc:
                write_json_atomic(d / "exit.json", {"rc": None, "state": "error", "reason": f"koşucu başlatılamadı: {exc}",
                                                    "ended_at": now_iso(), "ended_ts": time.time()})
                raise PmMcpError(f"İş koşucusu başlatılamadı: {exc}", code="start_failed") from exc
            write_json_atomic(d / "launch.json", {"runner_pid": pid, "runner_ctime": procutil.process_ctime(pid),
                                                  "survives_client_exit": ok, "survives_parent_exit": ok,
                                                  "launched_at": now_iso(), "launched_ts": time.time()})
        return self._record(job_id, d)

    # ----------------------------------------------------------------------------- iptal
    def cancel(self, job_id: str) -> JobRecord:
        d = self.job_dir(job_id)
        rec = self._record(job_id, d)
        if rec.state in ("done", "error", "cancelled"):
            return rec
        try:
            (d / "cancel.request").write_text(now_iso(), encoding="utf-8")
        except OSError:
            pass
        if rec.state == "running":
            t0 = time.monotonic()
            while time.monotonic() - t0 < CANCEL_GRACE_SEC + HEARTBEAT_SEC:
                if (d / "exit.json").exists():
                    return self._record(job_id, d)
                procutil.reap()
                time.sleep(0.1)
        # koşucu yanıt vermedi ya da kayıp: zorla. PID yeniden kullanımına karşı yalnız kimliği (ctime) doğrulanan
        # süreçler öldürülür; kayıp işte saklı ctime yoksa hiçbir süreç öldürülmez.
        job = read_json(d / "job.json") or {}
        launch = read_json(d / "launch.json") or {}
        runner = read_json(d / "runner.json") or {}
        lost = rec.state == "lost"
        child_img = (runner.get("child_image") or job.get("child_image") or "polyMesher.exe",)
        py_img = (Path(sys.executable).name, "python.exe", "python")
        ref = self._ref_ts(job, launch, runner)
        if rec.runner_pid:
            rct = runner.get("runner_ctime") or launch.get("runner_ctime")
            if rct is not None:
                procutil.kill_tree(rec.runner_pid, py_img, ctime=rct)
            elif not lost:
                procutil.kill_tree(rec.runner_pid, py_img, not_after=ref)
        child = runner.get("child_pid")
        if child:
            cct = runner.get("child_ctime")
            if cct is not None:
                procutil.kill_tree(child, child_img, ctime=cct)
            elif not lost:
                procutil.kill_tree(child, child_img, not_after=ref)
        procutil.reap()
        # koşucu son anda yazmış olabilir
        time.sleep(0.2)
        if read_json(d / "exit.json") is None:
            write_json_atomic(d / "exit.json", {
                "rc": None, "state": "cancelled",
                "reason": "iptal edildi (koşucu yanıt vermediği için süreç ağacı zorla sonlandırıldı)"
                if rec.state == "running" else "kayıp iş iptal edildi",
                "ended_at": now_iso(), "ended_ts": time.time(), "forced": True})
        return self._record(job_id, d)

    # ----------------------------------------------------------------------------- log
    def read_log(self, job_id: str, *, tail: int | None = None,
                 from_line: int | None = None) -> tuple[list[str], int, int]:
        """-> (satırlar, ilk satır no (1 tabanlı), toplam satır). `from_line` verilirse oradan itibaren en çok `tail`
        satır (tail yoksa hepsi); yalnız `tail` verilirse son `tail` satır."""
        d = self.job_dir(job_id)
        p = d / "log.txt"
        try:
            size = p.stat().st_size
        except FileNotFoundError:
            return [], 1, 0
        except OSError as exc:
            raise PmMcpError(f"Log okunamadı: {exc}", code="io_error") from exc
        total_known: int | None = None
        try:
            if size > LOG_READ_MAX_BYTES:
                # büyük log: toplam satır sayısı ucuz bir bayt sayımıyla, satırlar sınırlı pencereden
                total_known = count_lines(p)
                if from_line is not None:
                    start = max(1, int(from_line))
                    lines, first_no = _read_window(p, total_known, start, tail)
                    return lines, first_no, total_known
                if tail is not None:
                    lines = _tail_lines(p, max(0, int(tail)))
                else:
                    lines = read_lines(p, max_bytes=LOG_READ_MAX_BYTES)
                return lines, max(1, total_known - len(lines) + 1), total_known
            lines = read_lines(p)
        except FileNotFoundError:
            lines = []
        except OSError as exc:
            raise PmMcpError(f"Log okunamadı: {exc}", code="io_error") from exc
        total = len(lines)
        if from_line is not None:
            start = max(1, int(from_line))
            sel = lines[start - 1:]
            if tail is not None:
                sel = sel[:max(0, int(tail))]
            return sel, start, total
        if tail is not None:
            n = max(0, int(tail))
            sel = lines[-n:] if n else []
            return sel, total - len(sel) + 1, total
        return lines, 1, total

    # ----------------------------------------------------------------------------- temizlik
    def prune(self) -> int:
        """keep_jobs_days'ten eski, bitmiş/kayıp işlerin klasörlerini sil. Çalışan işlere dokunulmaz."""
        if self.cfg.keep_jobs_days <= 0:
            return 0
        limit = time.time() - self.cfg.keep_jobs_days * 86400.0
        n = 0
        root = os.path.normcase(os.path.realpath(self.root))
        for jid in self._ids():
            d = self.root / jid
            try:
                r = self._record(jid, d)
            except Exception:  # noqa: BLE001
                continue
            if r.state == "running":
                continue
            ex = read_json(d / "exit.json") or {}
            job = read_json(d / "job.json") or {}
            ts = ex.get("ended_ts") or job.get("created_ts") or 0
            if float(ts) > limit:
                continue
            real = os.path.normcase(os.path.realpath(d))
            if os.path.dirname(real) != root:
                continue
            shutil.rmtree(d, ignore_errors=True)
            if not d.exists():
                n += 1
        return n
