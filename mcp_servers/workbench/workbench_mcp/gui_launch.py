"""`open_workbench`: MiHAD GUI'sini ayrık süreçte başlatır ve köprü oturumunun belirmesini bekler.

GUI `run_workbench.py [proje]` ile başlar; köprü (workbench/ui/mcp_bridge.py) `WB_MCP_STATE_DIR` altındaki
`gui/oturumlar/<pid>.json` dosyasını yazar. Windows'ta venv `python.exe` bir başlatıcı olabildiği için oturum pid'i
başlatılan pid'den farklı olabilir; eşleştirme başlatma zamanından sonra beliren yeni oturumla (ve varsa proje yoluyla)
yapılır.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Any, Optional

from . import livemode, procutil
from .errors import WbMcpError
from .target import list_sessions, same_path, session_brief

IS_WINDOWS = sys.platform == "win32"


def gui_python() -> str:
    """GUI için yorumlayıcı: Windows'ta yanında pythonw.exe varsa o (konsol penceresi açılmasın)."""
    exe = Path(sys.executable)
    if IS_WINDOWS:
        w = exe.with_name("pythonw.exe")
        if w.is_file():
            return str(w)
    return str(exe)


def launch(cfg, project: Optional[Path], *, extra_env: Optional[dict] = None) -> tuple[int, bool, Path]:
    """GUI'yi başlat -> (pid, kopma_tamam, çıktı dosyası)."""
    script = cfg.workbench_script
    if not script.is_file():
        raise WbMcpError(f"run_workbench.py bulunamadı: {script}", code="not_found")
    env = dict(os.environ)
    env["WB_MCP_STATE_DIR"] = str(cfg.state_dir)
    env.pop("MTAGWB_MCP_BRIDGE", None)            # köprü açık olmalı
    env.setdefault("MTAGWB_APP_ROOT", str(cfg.repo_root))
    env["PYTHONUTF8"] = "1"
    env.update({k: str(v) for k, v in (extra_env or {}).items()})
    cmd = [gui_python(), str(script)]
    if project is not None:
        cmd.append(str(project))
    logs = Path(cfg.state_dir) / "gui"
    logs.mkdir(parents=True, exist_ok=True)
    out = logs / f"gui_{time.strftime('%Y%m%d-%H%M%S')}_{os.getpid()}.log"
    pid, ok = procutil.spawn_detached(cmd, cwd=cfg.repo_root, env=env, stdout_path=out)
    return pid, ok, out


def open_workbench(cfg, project: Optional[Path], *, wait_sec: float = 30.0, wait_idle: bool = True) -> dict[str, Any]:
    """Proje zaten bir pencerede açıksa o oturumu döndürür; değilse GUI'yi başlatıp oturumu bekler."""
    if project is not None:
        live = [s for s in list_sessions(cfg) if same_path(s.get("project_path"), project)]
        if live:
            s = live[0]
            return {"session": session_brief(s), "launched": False, "already_open": True,
                    "hint_tr": f"Proje zaten açık (pid {s.get('pid')}); bu oturumda çalışılır."}
    before = {int(s.get("pid") or 0) for s in list_sessions(cfg)}
    t_launch = time.time()
    pid, ok, out = launch(cfg, project)
    deadline = time.monotonic() + max(1.0, float(wait_sec))
    found: Optional[dict] = None
    while time.monotonic() < deadline:
        for s in list_sessions(cfg):
            spid = int(s.get("pid") or 0)
            if spid in before:
                continue
            if spid == pid or float(s.get("started_ts") or 0.0) >= t_launch - 2.0:
                if project is None or same_path(s.get("project_path"), project) or spid == pid:
                    found = s
                    break
        if found:
            break
        if not procutil.pid_alive(pid):
            tail = ""
            try:
                tail = out.read_text(encoding="utf-8", errors="replace")[-2000:]
            except OSError:
                pass
            raise WbMcpError(f"MiHAD başlatıldı ama hemen kapandı (pid {pid}). Çıktı: {tail.strip() or '(boş)'}",
                             code="internal", details={"log": str(out)})
        time.sleep(0.25)
    if found is None:
        raise WbMcpError(f"MiHAD {wait_sec:g} sn içinde köprü oturumu açmadı (pid {pid}). Pencere açıldıysa "
                         "biraz sonra list_sessions ile bakın; MTAGWB_MCP_BRIDGE=0 tanımlı olmamalı.",
                         code="gui_timeout", details={"pid": pid, "log": str(out)})
    res: dict[str, Any] = {"session": session_brief(found), "launched": True, "launcher_pid": pid,
                           "survives_client_exit": bool(ok), "gui_log": str(out)}
    if wait_idle:
        remain = max(0.0, deadline - time.monotonic()) + 5.0
        st = livemode.wait_idle(cfg, found, remain)
        res["idle"] = bool(st.get("idle"))
        if not st.get("idle"):
            res["hint_tr"] = (f"MiHAD hâlâ meşgul ({st.get('busy_label') or 'açılış'}); değiştirici araçlar 'busy' "
                              "alabilir. Biraz sonra yeniden deneyin.")
    return res
