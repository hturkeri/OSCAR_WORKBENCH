"""MiHAD MCP sunucusu testlerinin ortak donanımı (conftest.py bunu içe aktarır).

Sabitler: SERVER_DIR, REPO, RUN_SCRIPT.
Donanımlar:
  fake_env (autouse) -> MTAGWB_FAKE_ENGINES=1, MTAGWB_SETTINGS=<tmp>, WB_MCP_* temiz
  make_cfg(**env)    -> ServerConfig (work/state tmp altında)
  cfg, sandbox, store
Yardımcılar:
  FakeBridge(cfg, project=None, pid=None) -> Qt'siz sahte köprü: ChannelServer + remote_ops.execute bir iş
                       parçacığında (bellek içi Project). `with FakeBridge(cfg) as fb: ...`
  run_client(cfg, body), call(c, name, args, ok=True), text_of(r)
  dead_pid()         -> artık yaşamayan bir süreç numarası
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

SERVER_DIR = Path(__file__).resolve().parents[1]
REPO = SERVER_DIR.parents[1]
RUN_SCRIPT = SERVER_DIR / "run_workbench_mcp.py"

for _p in (str(SERVER_DIR), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from workbench_mcp import wbcore  # noqa: E402
from workbench_mcp.config import ServerConfig, load_config  # noqa: E402

__all__ = ["SERVER_DIR", "REPO", "RUN_SCRIPT", "fake_env", "make_cfg", "cfg", "sandbox", "store", "FakeBridge",
           "run_client", "call", "text_of", "dead_pid", "write_session_file"]


@pytest.fixture(autouse=True)
def fake_env(monkeypatch, tmp_path):
    for k in list(os.environ):
        if k.startswith("WB_MCP_"):
            monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("MTAGWB_FAKE_ENGINES", "1")
    monkeypatch.setenv("MTAGWB_SETTINGS", str(tmp_path / "ayarlar" / "settings.json"))
    monkeypatch.delenv("MTAGWB_FAKE_DELAY", raising=False)
    monkeypatch.delenv("MTAGWB_ENGINE_FACTORY", raising=False)
    yield


@pytest.fixture
def make_cfg(tmp_path):
    def _make(argv: list[str] | None = None, **env: str) -> ServerConfig:
        e = {k: v for k, v in os.environ.items() if not k.startswith("WB_MCP_")}
        e.update({"WB_MCP_REPO": str(REPO), "WB_MCP_WORK_DIR": str(tmp_path / "work"),
                  "WB_MCP_STATE_DIR": str(tmp_path / "state")})
        e.update({k: str(v) for k, v in env.items()})
        c = load_config(argv or [], e)
        c.ensure_dirs()
        wbcore.init(c)
        return c
    return _make


@pytest.fixture
def cfg(make_cfg) -> ServerConfig:
    return make_cfg()


@pytest.fixture
def sandbox(cfg):
    from workbench_mcp.sandbox import Sandbox
    return Sandbox(cfg)


@pytest.fixture
def store(cfg):
    from workbench_mcp.jobs import JobStore
    st = JobStore(cfg)
    yield st
    from workbench_mcp import procutil
    from workbench_mcp.jobs import read_json
    for jid in st.ids():
        launch = read_json(Path(st.root) / jid / "launch.json") or {}
        pid = launch.get("worker_pid")
        if pid and procutil.pid_alive(pid) and st.state_of(jid) in ("running", "starting"):
            procutil.kill_tree(int(pid), ("python",))


def dead_pid() -> int:
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def write_session_file(cfg, pid: int, project_path: str | None) -> Path:
    """Köprüsüz (yoklamayan) oturum kaydı yazar: gui_timeout ve hedef çözümleme testleri için."""
    from workbench.core import remote_channel as rc
    srv = rc.ChannelServer(cfg.state_dir, pid=pid)
    srv.register({"project_path": project_path, "project_name": "x"})
    return srv.session_file


class FakeBridge:
    """Qt'siz sahte köprü: ChannelServer.poll_once + remote_ops.execute (bellek içi Project) bir iş parçacığında.

    Köprü eylemlerinden status, save, apply_operations, update (eşzamanlı run_update ayrı iş parçacığında),
    stop_update (force), open_cell_tool (yalnız kaydedilir; `cell_jobs`/`open_cell_result` ile yönlendirilir),
    log_message, undo (yalnız 'rule' hatası) desteklenir."""

    def __init__(self, cfg, project=None, *, pid: int | None = None, path: str | Path | None = None,
                 poll: bool = True) -> None:
        from workbench.core import remote_channel as rc
        from workbench.core import remote_ops as ro
        from workbench.core.project import Project
        self.rc, self.ro = rc, ro
        self.cfg = cfg
        if project is None:
            project = Project.load(path) if path else Project()
        self.project = project
        self.engines = wbcore.engines()
        self.project.engines = self.engines
        self.server = rc.ChannelServer(cfg.state_dir, pid=pid)
        self.poll = poll
        self.calls: list[tuple[str, dict]] = []
        self.busy = False
        self.last_update: dict | None = None
        self._n = 0
        self._cancel: threading.Event | None = None
        self.log: list[str] = []
        self.cell_jobs: list[dict] = []           # status.cell_jobs (testler doldurur)
        self.open_cell_result: dict | None = None
        self._stop = threading.Event()
        self._th: threading.Thread | None = None

    # ------------------------------------------------------------------ yaşam döngüsü
    def info(self) -> dict:
        p = self.project
        return {"project_path": str(p.path) if p.path else None, "project_name": p.name, "dirty": False,
                "busy": self.busy, "busy_label": "güncelleme" if self.busy else "", "title": "MiHAD (sahte)",
                "fake_engines": True}

    def __enter__(self) -> "FakeBridge":
        self.server.register(self.info())
        if self.poll:
            self._th = threading.Thread(target=self._loop, daemon=True)
            self._th.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        if self._th:
            self._th.join(5)
        self.server.close()

    @property
    def pid(self) -> int:
        return self.server.pid

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.server.poll_once(self.handle)
                self.server.heartbeat(**self.info())
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.02)

    # ------------------------------------------------------------------ işleyici
    def ctx(self):
        return self.ro.OpContext(engines=self.engines, settings=wbcore.settings())

    def handle(self, action: str, args: dict) -> dict:
        self.calls.append((action, dict(args)))
        ro, RemoteOpError = self.ro, self.ro.RemoteOpError
        if action == "status":
            lines = int(args.get("log_lines") or 0)
            return {"pid": self.pid, "project_path": self.info()["project_path"], "busy": self.busy,
                    "busy_label": self.info()["busy_label"], "dirty": False, "can_undo": False, "can_redo": False,
                    "modal": False, "open_edits": [], "open_watchers": [], "cell_jobs": list(self.cell_jobs),
                    "last_update": self.last_update, "log": self.log[-lines:] if lines else []}
        if action == "open_cell_tool":
            uid = ro.resolve_cell(self.project, str(args["cell"])).uid
            mode = args.get("mode") or "auto"
            has = any(j.get("cell") == uid for j in self.cell_jobs)
            if mode == "watch" and not has:
                raise RemoteOpError(f"{uid} hücresinde arka planda süren bir iş yok", "not_found", {"cell": uid})
            return dict(self.open_cell_result or {"cell": uid, "mode": "watch" if has else "edit", "opened": True,
                                                  "waiting_ready": False, "pending_update": False})
        if action == "save":
            path = args.get("path")
            if not path and self.project.path is None:
                raise RemoteOpError("Adsız proje: path verin", "invalid")
            return {"path": str(self.project.save(path))}
        if action == "undo":
            raise RemoteOpError("Geri alınacak işlem yok", "rule")
        if action == "log_message":
            self.log.append(str(args.get("text")))
            return {"logged": True}
        if action == "update":
            if self.busy:
                raise RemoteOpError("MiHAD meşgul", "busy", {"busy_label": "güncelleme"})
            return self._start_update(args)
        if action == "stop_update":
            force = bool(args.get("force", False))
            if self._cancel is not None and self.busy:
                self._cancel.set()
                return {"stopping": True, "force": force}
            return {"stopping": False, "force": force}
        if action == "apply_operations":
            if self.busy and not args.get("dry_run"):
                raise RemoteOpError("MiHAD meşgul", "busy")
            return ro.apply_operations(self.project, args["operations"], atomic=args.get("atomic", True),
                                       dry_run=args.get("dry_run", False), ctx=self.ctx())
        spec = ro.ACTIONS.get(action)
        if spec is None:
            raise RemoteOpError(f"Bilinmeyen eylem: {action}", "invalid")
        if spec.mutating and self.busy:
            raise RemoteOpError("MiHAD meşgul", "busy", {"busy_label": "güncelleme"})
        return ro.execute(self.project, action, args, ctx=self.ctx())

    def _start_update(self, args: dict) -> dict:
        from workbench.core.update import Updater
        req = self.ro.normalize_update_request(self.project, dict(args))
        self._n += 1
        lu = {"update_no": self._n, "label_tr": req["label_tr"], "request": req, "running": True, "ok": None,
              "cancelled": False, "started_ts": time.time(), "ended_ts": None, "result": None}
        self.last_update = lu
        self.busy = True
        self._cancel = threading.Event()
        upd = Updater(self.project, self.engines, log=lambda lvl, t: self.log.append(f"[{lvl}] {t}"),
                      settings=wbcore.settings())

        def run():
            try:
                res = self.ro.run_update(self.project, upd, req, self._cancel)
                lu.update(result=res, ok=bool(res.get("ok")), cancelled=bool(res.get("cancelled")))
            finally:
                lu.update(running=False, ended_ts=time.time())
                self.busy = False
        threading.Thread(target=run, daemon=True).start()
        return {"update_no": self._n, "label_tr": req["label_tr"], "started": True}


def run_client(cfg, body):
    """body(client) -> awaitable; döndürdüğü değeri verir."""
    import anyio
    from mcp import Client
    from workbench_mcp.server import build_server

    async def main():
        async with Client(build_server(cfg)) as c:
            return await body(c)
    return anyio.run(main)


async def call(c, name, args=None, *, ok=True):
    r = await c.call_tool(name, args or {})
    if ok:
        assert not r.is_error, f"{name}: {[getattr(x, 'text', x) for x in r.content]}"
    else:
        assert r.is_error, f"{name} hata beklenirdi: {r.structured_content}"
    return r


def text_of(r) -> str:
    return " ".join(getattr(x, "text", "") for x in r.content)
