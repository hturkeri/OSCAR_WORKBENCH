"""Sunucu yapılandırması: CLI argümanı > ortam değişkeni > varsayılan (MIMARI_PLAN.md §6.1).

Bu modül stdout'a hiçbir şey yazmaz ve klasör oluşturmak dışında yan etkisi yoktur.
"""
from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from .errors import WbMcpError

IS_WINDOWS = sys.platform == "win32"
PACKAGE_DIR = Path(__file__).resolve().parent
SERVER_DIR = PACKAGE_DIR.parent                      # <repo>/mcp_servers/workbench
RUN_SCRIPT = SERVER_DIR / "run_workbench_mcp.py"

#: Depo kökünde yazmaya her zaman kapalı klasörler (§6.2)
DENY_SUBDIRS = ("bilesenler", "workbench", "mcp_servers", ".venv", ".git", "docs", "tests", "kurulum", "scripts")

#: İşçi sürece aktarılan çekirdek ortam değişkenleri (-I kipinde PYTHON* yok sayılır, bunlar okunur)
CORE_ENV_VARS = ("MTAGWB_FAKE_ENGINES", "MTAGWB_SETTINGS", "MTAGWB_APP_ROOT", "MTAGWB_ENGINE_FACTORY",
                 "MTAGWB_FAKE_DELAY")


@dataclass(frozen=True)
class Root:
    path: Path
    writable: bool
    name: str


@dataclass(frozen=True)
class ServerConfig:
    repo_root: Path
    work_dir: Path
    state_dir: Path
    roots: tuple[Root, ...]
    max_jobs: int
    max_wait_sec: float
    gui_timeout_sec: float
    keep_jobs_days: int
    # Yazmaya her zaman kapalı konumlar (depo alt klasörleri + durum klasörü). Sandbox kullanır.
    deny_write: tuple[Path, ...] = field(default=())
    warnings_tr: tuple[str, ...] = field(default=())

    @property
    def jobs_dir(self) -> Path:
        return self.state_dir / "jobs"

    @property
    def server_log(self) -> Path:
        return self.state_dir / "server.log"

    @property
    def run_script(self) -> Path:
        return RUN_SCRIPT

    @property
    def workbench_script(self) -> Path:
        return self.repo_root / "run_workbench.py"

    def ensure_dirs(self) -> None:
        """work_dir, state_dir ve jobs klasörünü oluştur (yoksa)."""
        for d in (self.work_dir, self.state_dir, self.jobs_dir):
            try:
                d.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise WbMcpError(f"Klasör oluşturulamadı: {d} ({exc})", code="io_error") from exc


# --------------------------------------------------------------------------------------------- yardımcılar
def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="workbench_mcp", add_help=False)
    p.add_argument("--repo")
    p.add_argument("--work-dir")
    p.add_argument("--state-dir")
    p.add_argument("--allow-root", action="append", default=[])
    return p


def _abs(p: str | os.PathLike) -> Path:
    return Path(os.path.abspath(os.path.expanduser(str(p))))


def is_repo(d: Path) -> bool:
    """MiHAD depo kökü: `workbench/` paketi ve `run_workbench.py` içerir."""
    return (d / "workbench").is_dir() and (d / "run_workbench.py").is_file()


def find_repo_root(start: Path | None = None) -> Path | None:
    d = (start or PACKAGE_DIR).resolve()
    for cand in (d, *d.parents):
        if is_repo(cand):
            return cand
    return None


def _int(env: Mapping[str, str], key: str, default: int, lo: int = 0) -> int:
    v = (env.get(key) or "").strip()
    if not v:
        return default
    try:
        return max(lo, int(v))
    except ValueError as exc:
        raise WbMcpError(f"{key} bir tamsayı olmalı (verilen: {v!r})", code="config") from exc


def _float(env: Mapping[str, str], key: str, default: float, lo: float = 0.0) -> float:
    v = (env.get(key) or "").strip()
    if not v:
        return default
    try:
        return max(lo, float(v))
    except ValueError as exc:
        raise WbMcpError(f"{key} bir sayı olmalı (verilen: {v!r})", code="config") from exc


def parse_root_spec(spec: str, *, cli: bool) -> tuple[str, bool]:
    """`--allow-root YOL[:rw|:ro]` ya da WB_MCP_ROOTS ögesi (`YOL*` = yazılabilir) -> (yol, yazılabilir)."""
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

    repo_s = args.repo or env.get("WB_MCP_REPO")
    if repo_s:
        repo = _abs(repo_s)
        if not repo.is_dir():
            raise WbMcpError(f"Depo klasörü bulunamadı: {repo}", code="config")
        if not is_repo(repo):
            warnings.append(f"{repo} içinde workbench/ ve run_workbench.py bulunamadı; depo kökü doğru mu?")
    else:
        found = find_repo_root()
        if found is None:
            raise WbMcpError("Depo kökü bulunamadı (workbench/ ve run_workbench.py içeren klasör). "
                             "--repo ya da WB_MCP_REPO verin.", code="config")
        repo = found

    work_dir = _abs(args.work_dir or env.get("WB_MCP_WORK_DIR") or (repo / "calisma_mcp" / "workbench"))
    state_dir = _abs(args.state_dir or env.get("WB_MCP_STATE_DIR") or (repo / ".wb_mcp"))

    roots: list[Root] = [Root(repo, True, "repo"), Root(work_dir, True, "work")]
    if not _inside(state_dir, repo) and not _inside(state_dir, work_dir):
        roots.append(Root(state_dir, False, "state"))
    extra: list[tuple[str, bool]] = [parse_root_spec(s, cli=True) for s in args.allow_root]
    for item in (env.get("WB_MCP_ROOTS") or "").split(os.pathsep):
        if item.strip():
            extra.append(parse_root_spec(item, cli=False))
    for i, (p, rw) in enumerate(extra, 1):
        rp = _abs(p)
        if not rp.is_dir():
            warnings.append(f"Ek kök bulunamadı, yok sayıldı: {rp}")
            continue
        roots.append(Root(rp, rw, f"extra{i}"))

    deny = [repo / d for d in DENY_SUBDIRS] + [state_dir]

    return ServerConfig(
        repo_root=repo, work_dir=work_dir, state_dir=state_dir, roots=tuple(roots),
        max_jobs=_int(env, "WB_MCP_MAX_JOBS", 1, lo=1),
        max_wait_sec=_float(env, "WB_MCP_MAX_WAIT", 50.0, lo=1.0),
        gui_timeout_sec=_float(env, "WB_MCP_GUI_TIMEOUT", 15.0, lo=1.0),
        keep_jobs_days=_int(env, "WB_MCP_KEEP_DAYS", 30, lo=0),
        deny_write=tuple(deny), warnings_tr=tuple(warnings),
    )
