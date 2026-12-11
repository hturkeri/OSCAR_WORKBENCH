"""Sunucu yapılandırması: CLI argümanı > ortam değişkeni > varsayılan (PLAN_MCP.md §2).

Bu modül stdout'a hiçbir şey yazmaz ve klasör oluşturmak dışında yan etkisi yoktur.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from .errors import PmMcpError

IS_WINDOWS = sys.platform == "win32"
PACKAGE_DIR = Path(__file__).resolve().parent
SERVER_DIR = PACKAGE_DIR.parent                      # <repo>/mcp_servers/polymesher
RUN_SCRIPT = SERVER_DIR / "run_polymesher_mcp.py"

PRIORITIES = ("normal", "below_normal")


@dataclass(frozen=True)
class Root:
    path: Path
    writable: bool
    name: str


@dataclass(frozen=True)
class ServerConfig:
    repo_root: Path
    mesher_dir: Path
    workbench_engines_dir: Path
    polymesher_exe: Path
    exe_prefix: tuple[str, ...]
    work_dir: Path
    state_dir: Path
    roots: tuple[Root, ...]
    max_jobs: int
    max_threads: int
    max_wait_sec: float
    sync_budget_sec: float
    job_priority: str
    keep_jobs_days: int
    # Yazmaya her zaman kapalı kökler (bilesenler/, mesher_dir, state_dir). Sandbox kullanır.
    deny_write: tuple[Path, ...] = field(default=())
    warnings_tr: tuple[str, ...] = field(default=())

    def polymesher_cmd(self, *args: str) -> list[str]:
        """polyMesher komut satırı. PM_MCP_POLYMESHER_PREFIX verilmişse (test/geliştirme) exe yerine o kullanılır."""
        if self.exe_prefix:
            return [*self.exe_prefix, *[str(a) for a in args]]
        return [str(self.polymesher_exe), *[str(a) for a in args]]

    @property
    def jobs_dir(self) -> Path:
        return self.state_dir / "jobs"

    @property
    def server_log(self) -> Path:
        return self.state_dir / "server.log"

    @property
    def exe_image(self) -> str:
        """Çocuk sürecin beklenen imaj adı (PID kimlik denetimi için)."""
        if self.exe_prefix:
            return Path(self.exe_prefix[0]).name
        return self.polymesher_exe.name

    def ensure_dirs(self) -> None:
        """work_dir ve state_dir'i oluştur (yoksa)."""
        for d in (self.work_dir, self.state_dir, self.jobs_dir):
            try:
                d.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise PmMcpError(f"Klasör oluşturulamadı: {d} ({exc})", code="io_error") from exc


# --------------------------------------------------------------------------------------------- yardımcılar
def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="polymesher_mcp", add_help=False)
    p.add_argument("--repo")
    p.add_argument("--mesher-dir")
    p.add_argument("--polymesher")
    p.add_argument("--work-dir")
    p.add_argument("--state-dir")
    p.add_argument("--allow-root", action="append", default=[])
    return p


def _abs(p: str | os.PathLike) -> Path:
    return Path(os.path.abspath(os.path.expanduser(str(p))))


def _is_repo(d: Path) -> bool:
    return (d / "bilesenler" / "polymesher").is_dir() and (d / "workbench").is_dir()


def find_repo_root(start: Path | None = None) -> Path | None:
    d = (start or PACKAGE_DIR).resolve()
    for cand in (d, *d.parents):
        if _is_repo(cand):
            return cand
    return None


def _int(env: Mapping[str, str], key: str, default: int, lo: int = 0) -> int:
    v = env.get(key, "").strip()
    if not v:
        return default
    try:
        return max(lo, int(v))
    except ValueError as exc:
        raise PmMcpError(f"{key} bir tamsayı olmalı (verilen: {v!r})", code="config") from exc


def _float(env: Mapping[str, str], key: str, default: float, lo: float = 0.0) -> float:
    v = env.get(key, "").strip()
    if not v:
        return default
    try:
        return max(lo, float(v))
    except ValueError as exc:
        raise PmMcpError(f"{key} bir sayı olmalı (verilen: {v!r})", code="config") from exc


def parse_root_spec(spec: str, *, cli: bool) -> tuple[str, bool]:
    """`--allow-root PATH[:rw|:ro]` ya da PM_MCP_ROOTS ögesi (`PATH*` = yazılabilir) -> (yol, yazılabilir)."""
    s = spec.strip()
    if cli:
        low = s.lower()
        if low.endswith(":rw"):
            return s[:-3], True
        if low.endswith(":ro"):
            return s[:-3], False
        return s, False
    if s.endswith("*"):
        return s[:-1], True
    return s, False


def _exe_name() -> str:
    return "polyMesher.exe" if IS_WINDOWS else "polyMesher"


def _resolve_exe(cli: str | None, env: Mapping[str, str], mesher_dir: Path) -> Path:
    if cli:
        return _abs(cli)
    if env.get("PM_MCP_POLYMESHER"):
        return _abs(env["PM_MCP_POLYMESHER"])
    pm = env.get("POLYMESHER", "")
    if pm and os.path.isfile(pm):
        return _abs(pm)
    cands = [mesher_dir / "polyMesher.exe"]
    if not IS_WINDOWS:
        cands.insert(0, mesher_dir / "polyMesher")
    for c in cands:
        if c.is_file():
            return c
    return mesher_dir / _exe_name()


def _resolve_prefix(env: Mapping[str, str]) -> tuple[str, ...]:
    raw = env.get("PM_MCP_POLYMESHER_PREFIX", "").strip()
    if not raw:
        return ()
    try:
        val = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise PmMcpError("PM_MCP_POLYMESHER_PREFIX bir JSON listesi olmalı, ör. [\"python\", \"fake_polymesher.py\"]",
                         code="config") from exc
    if not isinstance(val, list) or not val or not all(isinstance(x, str) and x for x in val):
        raise PmMcpError("PM_MCP_POLYMESHER_PREFIX boş olmayan bir metin listesi olmalı", code="config")
    return tuple(val)


def _inside(child: Path, parent: Path) -> bool:
    try:
        a = os.path.normcase(os.path.realpath(child))
        b = os.path.normcase(os.path.realpath(parent))
        return os.path.commonpath([a, b]) == b
    except ValueError:
        return False


# --------------------------------------------------------------------------------------------- yükleme
def load_config(argv: list[str] | None = None, env: Mapping[str, str] | None = None) -> ServerConfig:
    """Yapılandırmayı oku. Tanınmayan argümanlar yok sayılır (çağıran kendi kiplerini ayrıştırır).

    Klasör oluşturmaz; bunun için `cfg.ensure_dirs()`."""
    env = dict(os.environ if env is None else env)
    args, _rest = _parser().parse_known_args(list(argv or []))
    warnings: list[str] = []

    # repo
    repo_s = args.repo or env.get("PM_MCP_REPO")
    if repo_s:
        repo = _abs(repo_s)
        if not repo.is_dir():
            raise PmMcpError(f"Depo klasörü bulunamadı: {repo}", code="config")
        if not _is_repo(repo):
            warnings.append(f"{repo} içinde bilesenler/polymesher ve workbench/ bulunamadı; depo kökü doğru mu?")
    else:
        found = find_repo_root()
        if found is None:
            raise PmMcpError("Depo kökü bulunamadı (bilesenler/polymesher ve workbench/ içeren klasör). "
                             "--repo ya da PM_MCP_REPO verin.", code="config")
        repo = found

    # mesher dir
    md = args.mesher_dir or env.get("PM_MCP_MESHER_DIR") or env.get("MTAGWB_MESHER_DIR")
    mesher_dir = _abs(md) if md else repo / "bilesenler" / "polymesher"
    if not mesher_dir.is_dir():
        warnings.append(f"polyMesher klasörü bulunamadı: {mesher_dir}")

    engines_dir = repo / "workbench" / "engines"
    exe = _resolve_exe(args.polymesher, env, mesher_dir)
    prefix = _resolve_prefix(env)
    if not prefix and not exe.is_file():
        warnings.append(f"polyMesher yürütülebilir dosyası bulunamadı: {exe}")

    work_dir = _abs(args.work_dir or env.get("PM_MCP_WORK_DIR") or (repo / "calisma_mcp"))
    state_dir = _abs(args.state_dir or env.get("PM_MCP_STATE_DIR") or (repo / ".pm_mcp"))

    roots: list[Root] = [Root(repo, False, "repo"), Root(work_dir, True, "work")]
    if not _inside(mesher_dir, repo):
        roots.append(Root(mesher_dir, False, "mesher"))
    if not _inside(state_dir, repo) and not _inside(state_dir, work_dir):
        roots.append(Root(state_dir, False, "state"))
    extra: list[tuple[str, bool]] = [parse_root_spec(s, cli=True) for s in args.allow_root]
    for item in (env.get("PM_MCP_ROOTS") or "").split(os.pathsep):
        if item.strip():
            extra.append(parse_root_spec(item, cli=False))
    for i, (p, rw) in enumerate(extra, 1):
        rp = _abs(p)
        if not rp.is_dir():
            warnings.append(f"Ek kök bulunamadı, yok sayıldı: {rp}")
            continue
        roots.append(Root(rp, rw, f"extra{i}"))

    deny = [repo / "bilesenler", mesher_dir, state_dir]

    cpu = os.cpu_count() or 1
    max_jobs = _int(env, "PM_MCP_MAX_JOBS", 1, lo=1)
    max_threads = _int(env, "PM_MCP_MAX_THREADS", max(1, cpu - 2), lo=1)
    max_wait = _float(env, "PM_MCP_MAX_WAIT", 50.0, lo=1.0)
    budget = _float(env, "PM_MCP_SYNC_BUDGET", 40.0, lo=1.0)
    prio = (env.get("PM_MCP_PRIORITY") or "below_normal").strip().lower()
    if prio not in PRIORITIES:
        raise PmMcpError(f"PM_MCP_PRIORITY şunlardan biri olmalı: {', '.join(PRIORITIES)} (verilen: {prio!r})",
                         code="config")
    keep = _int(env, "PM_MCP_KEEP_DAYS", 30, lo=0)

    return ServerConfig(
        repo_root=repo, mesher_dir=mesher_dir, workbench_engines_dir=engines_dir, polymesher_exe=exe,
        exe_prefix=prefix, work_dir=work_dir, state_dir=state_dir, roots=tuple(roots),
        max_jobs=max_jobs, max_threads=max_threads, max_wait_sec=max_wait, sync_budget_sec=budget,
        job_priority=prio, keep_jobs_days=keep, deny_write=tuple(deny), warnings_tr=tuple(warnings),
    )
