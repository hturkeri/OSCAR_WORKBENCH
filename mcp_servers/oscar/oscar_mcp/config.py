"""Sunucu yapılandırması: CLI argümanı > ortam değişkeni > varsayılan. stdout'a yazmaz."""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from .errors import OscarMcpError

IS_WINDOWS = sys.platform == "win32"
PACKAGE_DIR = Path(__file__).resolve().parent
SERVER_DIR = PACKAGE_DIR.parent                      # <repo>/mcp_servers/oscar
RUN_SCRIPT = SERVER_DIR / "run_oscar_mcp.py"


@dataclass(frozen=True)
class Root:
    path: Path
    writable: bool
    name: str


@dataclass(frozen=True)
class ServerConfig:
    repo_root: Path
    gui_dir: Path                      # bilesenler/mihad_corrected/GUI (foamstudio paketinin üstü)
    oscar_dir: Path                    # bilesenler/oscar (ortak belgeler, öğreticiler)
    foam_root: Path | None             # açıkça verilmiş OpenFOAM kökü (yoksa otomatik bulunur)
    fgm_python: str | None
    work_dir: Path
    state_dir: Path
    roots: tuple[Root, ...]
    max_wait_sec: float = 50.0
    deny_write: tuple[Path, ...] = field(default=())
    warnings_tr: tuple[str, ...] = field(default=())

    @property
    def server_log(self) -> Path:
        return self.state_dir / "server.log"

    @property
    def trace_log(self) -> Path:
        return self.state_dir / "trace.jsonl"

    @property
    def jobs_index(self) -> Path:
        return self.state_dir / "jobs.json"

    def ensure_dirs(self) -> None:
        for d in (self.work_dir, self.state_dir):
            try:
                d.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise OscarMcpError(f"Klasör oluşturulamadı: {d} ({exc})", code="io_error") from exc


def _abs(p: str | os.PathLike) -> Path:
    return Path(os.path.abspath(os.path.expanduser(os.fspath(p))))


def find_repo(start: Path) -> Path | None:
    for p in [start, *start.parents]:
        if (p / "bilesenler" / "oscar").is_dir() and (p / "mcp_servers").is_dir():
            return p
    return None


def parse_root_spec(spec: str, *, cli: bool) -> tuple[str, bool]:
    """`--allow-root PATH[:rw|:ro]` ya da OSCAR_MCP_ROOTS ögesi (`PATH*` = yazılabilir)."""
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


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="oscar_mcp", add_help=True)
    p.add_argument("--repo")
    p.add_argument("--gui-dir", help="foamstudio paketini içeren klasör (varsayılan bilesenler/mihad_corrected/GUI)")
    p.add_argument("--foam-root", help="OpenFOAM (OSCAR çalışma zamanı) kökü")
    p.add_argument("--fgm-python", help="FGM motoru için Cantera'lı Python")
    p.add_argument("--work-dir")
    p.add_argument("--state-dir")
    p.add_argument("--allow-root", action="append", default=[])
    p.add_argument("--selftest", action="store_true")
    return p


def load_config(argv: list[str] | None = None, env: Mapping[str, str] | None = None) -> ServerConfig:
    env = os.environ if env is None else env
    args, _ = build_parser().parse_known_args(argv or [])
    warnings: list[str] = []
    repo = _abs(args.repo or env.get("OSCAR_MCP_REPO") or "") if (args.repo or env.get("OSCAR_MCP_REPO")) \
        else find_repo(SERVER_DIR)
    if repo is None or not repo.is_dir():
        raise OscarMcpError("Depo kökü bulunamadı (--repo / OSCAR_MCP_REPO).", code="config")
    solver_dir = repo / "bilesenler" / "mihad_corrected"     # etkin tek CFD çözücüsü (oscar emekli; --gui-dir ile açılır)
    oscar_dir = repo / "bilesenler" / "oscar"                # ortak FGM belgeleri ve öğreticiler burada
    gui = _abs(args.gui_dir or env.get("OSCAR_MCP_GUI_DIR") or solver_dir / "GUI")
    if not (gui / "foamstudio" / "core" / "model.py").is_file():
        raise OscarMcpError(f"foamstudio paketi bulunamadı: {gui}", code="config")
    fr = args.foam_root or env.get("OSCAR_MCP_FOAM_ROOT") or env.get("FOAMSTUDIO_FOAM_ROOT")
    foam_root = _abs(fr) if fr else None
    work = _abs(args.work_dir or env.get("OSCAR_MCP_WORK_DIR") or repo / "calisma_mcp" / "oscar")
    state = _abs(args.state_dir or env.get("OSCAR_MCP_STATE_DIR") or repo / ".oscar_mcp")
    roots: list[Root] = [Root(repo, False, "repo"), Root(work, True, "work")]
    extra = [parse_root_spec(s, cli=True) for s in args.allow_root]
    for s in (env.get("OSCAR_MCP_ROOTS") or "").split(os.pathsep):
        if s.strip():
            extra.append(parse_root_spec(s, cli=False))
    for i, (p, rw) in enumerate(extra):
        rp = _abs(p)
        if not rp.is_dir():
            warnings.append(f"Ek kök bulunamadı, atlandı: {rp}")
            continue
        roots.append(Root(rp, rw, f"extra{i}"))
    try:
        mw = float(env.get("OSCAR_MCP_MAX_WAIT") or 50)
    except ValueError:
        mw = 50.0
    deny = (repo / "bilesenler", state)
    return ServerConfig(repo_root=repo, gui_dir=gui, oscar_dir=oscar_dir, foam_root=foam_root,
                        fgm_python=args.fgm_python or env.get("OSCAR_MCP_FGM_PYTHON") or None,
                        work_dir=work, state_dir=state, roots=tuple(roots), max_wait_sec=max(1.0, min(mw, 290.0)),
                        deny_write=deny, warnings_tr=tuple(warnings))


def read_site_json(gui_dir: Path) -> dict:
    for p in (gui_dir / "site.json", gui_dir.parent / "site.json"):
        try:
            if p.is_file():
                return json.loads(p.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            pass
    return {}
