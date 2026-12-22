"""remote_channel (MCP canlı kip dosya kanalı) testleri — Qt'siz (MIMARI_PLAN §8 A)."""
import ast
import json
import os
import subprocess
import sys
import threading
import time

import pytest
from core_support import *  # noqa: F401,F403
from core_support import ROOT

from workbench.core import remote_channel as rc
from workbench.core import remote_ops as ro
from workbench.core.remote_ops import RemoteOpError


class ServerThread:
    """ChannelServer'ı ayrı iş parçacığında yoklayan sahte köprü."""

    def __init__(self, sd, handler, pid=None, interval=0.01):
        self.server = rc.ChannelServer(sd, pid=pid)
        self.server.register({"project_path": None, "project_name": "Adsız"})
        self.handler = handler
        self.interval = interval
        self._stop = threading.Event()
        self.t = threading.Thread(target=self._loop, daemon=True)

    def _loop(self):
        while not self._stop.is_set():
            self.server.poll_once(self.handler)
            time.sleep(self.interval)

    def __enter__(self):
        self.t.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self.t.join(5)
        self.server.close()

    @property
    def session(self):
        return rc.find_session(self.server.sd, pid=self.server.pid)


def _dead_pid():
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


# --------------------------------------------------------------------------- durum klasörü / oturum

def test_state_dir_priority(tmp_path, monkeypatch):
    monkeypatch.delenv("WB_MCP_STATE_DIR", raising=False)
    monkeypatch.setenv("MTAGWB_APP_ROOT", str(tmp_path / "kok"))
    assert rc.state_dir() == tmp_path / "kok" / ".wb_mcp"
    monkeypatch.setenv("WB_MCP_STATE_DIR", str(tmp_path / "env"))
    assert rc.state_dir() == tmp_path / "env"
    assert rc.state_dir(tmp_path / "x") == tmp_path / "x"


def test_session_register_heartbeat_close(tmp_path):
    srv = rc.ChannelServer(tmp_path, pid=os.getpid())
    srv.register({"project_path": str(tmp_path / "a.wbpj"), "project_name": "a", "title": "MiHAD"})
    s = rc.list_sessions(tmp_path)
    assert len(s) == 1 and s[0]["pid"] == os.getpid() and s[0]["alive"] and not s[0]["stale"]
    assert s[0]["api"] == 1 and os.path.isdir(s[0]["kanal"]) and s[0]["started_ts"] > 0
    hb0 = s[0]["heartbeat_ts"]
    time.sleep(0.02)
    srv.heartbeat(dirty=True, busy=True, busy_label="Güncelleme")
    s = rc.find_session(tmp_path, project_path=str(tmp_path / "." / "a.wbpj"))
    assert s["dirty"] and s["busy_label"] == "Güncelleme" and s["heartbeat_ts"] > hb0
    assert rc.find_session(tmp_path, pid=os.getpid() + 999999) is None
    srv.heartbeat(heartbeat_ts=0)          # kalp atışını eskit (heartbeat yine yazar)
    srv.info["heartbeat_ts"] = time.time() - 60
    rc._write_json(srv.session_file, srv.info)
    assert rc.list_sessions(tmp_path)[0]["stale"] is True
    srv.close()
    assert rc.list_sessions(tmp_path) == [] and not srv.kanal.exists()


def test_dead_session_cleaned(tmp_path):
    dead = _dead_pid()
    srv = rc.ChannelServer(tmp_path, pid=dead)
    srv.register({})
    assert srv.session_file.exists()
    assert rc.list_sessions(tmp_path) == []
    assert not srv.session_file.exists()
    srv.register({})
    me = rc.ChannelServer(tmp_path)
    assert me.cleanup_stale() == 1
    assert not srv.session_file.exists() and not srv.kanal.exists()


def test_pid_alive_and_same_path(tmp_path):
    assert rc.pid_alive(os.getpid())
    assert not rc.pid_alive(_dead_pid())
    assert not rc.pid_alive(0) and not rc.pid_alive("x")
    assert rc.same_path(tmp_path / "a" / ".." / "b", tmp_path / "b")
    assert not rc.same_path(None, tmp_path)


# --------------------------------------------------------------------------- istek / yanıt

def test_roundtrip_and_error(tmp_path):
    calls = []

    def handler(action, args):
        calls.append((action, args))
        if action == "patla":
            raise RemoteOpError("Kural ihlali: ğüşıöç", "rule", {"x": 1})
        if action == "beklenmez":
            raise ZeroDivisionError("sıfır")
        return {"echo": args, "action": action}

    with ServerThread(tmp_path, handler) as st:
        s = st.session
        r = rc.request(s, "merhaba", {"a": "ç"}, timeout=5)
        assert r == {"echo": {"a": "ç"}, "action": "merhaba"}
        with pytest.raises(RemoteOpError) as ei:
            rc.request(s, "patla", timeout=5)
        assert ei.value.code == "rule" and ei.value.details == {"x": 1} and "ğüşıöç" in ei.value.message_tr
        with pytest.raises(RemoteOpError) as ei:
            rc.request(s, "beklenmez", timeout=5)
        assert ei.value.code == "internal"
    assert [c[0] for c in calls] == ["merhaba", "patla", "beklenmez"]
    assert not any((st.server.kanal / d).exists() and list((st.server.kanal / d).iterdir())
                   for d in ("istek", "islenen", "yanit"))


def test_remote_ops_through_channel(tmp_path, prj, reg):
    prj.engines = reg
    ctx = ro.OpContext(engines=reg)

    def handler(action, args):
        return ro.execute(prj, action, args, ctx=ctx)

    with ServerThread(tmp_path, handler) as st:
        r = rc.request(st.session, "add_system", {"template_id": "fluid_flow_corrected"}, timeout=5)
        assert r["result"]["system"]["letter"] == "A"
        with pytest.raises(RemoteOpError) as ei:
            rc.request(st.session, "connect", {"src": "A5", "dst": "A1"}, timeout=5)
        assert ei.value.code == "rule"


def test_expired_request_not_handled(tmp_path):
    called = []
    srv = rc.ChannelServer(tmp_path)
    srv.register({})
    now = time.time()
    req = {"api": 1, "id": "e" * 32, "action": "x", "args": {}, "created_ts": now - 10, "deadline_ts": now - 1,
           "client": {"pid": 1, "name": "t"}}
    rc._write_json(srv.kanal / "istek" / f"{'e' * 32}.json", req)
    bad = dict(req, id="f" * 32, api=99, deadline_ts=now + 10)
    rc._write_json(srv.kanal / "istek" / f"{'f' * 32}.json", bad)
    assert srv.poll_once(lambda a, b: called.append(a) or {}) == 2
    assert called == []
    r1 = json.loads((srv.kanal / "yanit" / f"{'e' * 32}.json").read_text(encoding="utf-8"))
    r2 = json.loads((srv.kanal / "yanit" / f"{'f' * 32}.json").read_text(encoding="utf-8"))
    assert r1["ok"] is False and r1["error"]["code"] == "expired"
    assert r2["error"]["code"] == "invalid"
    assert not list((srv.kanal / "islenen").iterdir())
    srv.close()


def test_poll_order_and_limit(tmp_path):
    srv = rc.ChannelServer(tmp_path)
    srv.register({})
    now = time.time()
    for i, ts in enumerate([3, 1, 2, 5, 4, 6, 7]):
        rid = f"{i:032x}"
        rc._write_json(srv.kanal / "istek" / f"{rid}.json",
                       {"api": 1, "id": rid, "action": f"a{ts}", "args": {}, "created_ts": now + ts,
                        "deadline_ts": now + 100})
    seen = []
    assert srv.poll_once(lambda a, b: seen.append(a) or {}) == 5
    assert srv.poll_once(lambda a, b: seen.append(a) or {}) == 2
    assert seen == [f"a{i}" for i in range(1, 8)]
    srv.close()


def test_timeout_not_claimed(tmp_path):
    srv = rc.ChannelServer(tmp_path)        # kayıtlı ama yoklamıyor
    srv.register({})
    s = rc.find_session(tmp_path, pid=os.getpid())
    t0 = time.time()
    with pytest.raises(RemoteOpError) as ei:
        rc.request(s, "x", timeout=0.3, grace=5)
    assert ei.value.code == "gui_timeout" and ei.value.details["claimed"] is False
    assert time.time() - t0 < 2
    assert not list((srv.kanal / "istek").iterdir())
    assert srv.poll_once(lambda a, b: pytest.fail("işlenmemeli")) == 0
    srv.close()


def test_timeout_claimed(tmp_path):
    release = threading.Event()

    def slow(action, args):
        release.wait(5)
        return {}

    with ServerThread(tmp_path, slow) as st:
        with pytest.raises(RemoteOpError) as ei:
            rc.request(st.session, "x", timeout=0.3, grace=0.3)
        assert ei.value.code == "gui_timeout" and ei.value.details["claimed"] is True
        assert "uygulanmış olabilir" in ei.value.message_tr
        release.set()


def test_session_died_while_waiting(tmp_path):
    srv = rc.ChannelServer(tmp_path, pid=_dead_pid())
    srv.register({})
    s = dict(srv.info)
    with pytest.raises(RemoteOpError) as ei:
        rc.request(s, "x", timeout=5)
    assert ei.value.code == "no_session"
    with pytest.raises(RemoteOpError) as ei:
        rc.request({"pid": 1, "kanal": str(tmp_path / "yok")}, "x")
    assert ei.value.code == "no_session"
    srv.close()


def test_two_clients_fifty_requests(tmp_path):
    handled = []
    lock = threading.Lock()

    def handler(action, args):
        with lock:
            handled.append(args["n"])
        return {"n": args["n"], "client": args["c"]}

    errors, got = [], {0: [], 1: []}

    with ServerThread(tmp_path, handler, interval=0.005) as st:
        s = st.session

        def client(c):
            try:
                for i in range(25):
                    n = c * 100 + i
                    r = rc.request(s, "say", {"n": n, "c": c}, timeout=10, client_name=f"istemci{c}")
                    assert r == {"n": n, "client": c}
                    got[c].append(n)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        ts = [threading.Thread(target=client, args=(c,)) for c in (0, 1)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(60)
    assert not errors, errors
    assert sorted(handled) == sorted(got[0] + got[1]) and len(handled) == 50 == len(set(handled))


def test_turkish_path(tmp_path):
    sd = tmp_path / "çalışma ĞÜŞİÖÇ klasörü"
    with ServerThread(sd, lambda a, b: {"yol": str(sd), "ileti": "şğüıöç"}) as st:
        assert st.session["kanal"].startswith(str(sd.resolve()))
        r = rc.request(st.session, "x", timeout=5)
        assert r["ileti"] == "şğüıöç"


def test_old_responses_gc(tmp_path):
    srv = rc.ChannelServer(tmp_path)
    srv.register({})
    old = srv.kanal / "yanit" / "eski.json"
    old.write_text("{}", encoding="utf-8")
    t = time.time() - rc.RESPONSE_TTL_SEC - 10
    os.utime(old, (t, t))
    srv.heartbeat()
    assert not old.exists()
    srv.close()


# --------------------------------------------------------------------------- kabul

def test_channel_imports_stdlib_only():
    tree = ast.parse((ROOT / "workbench" / "core" / "remote_channel.py").read_text(encoding="utf-8"))
    mods = set()
    for node in tree.body:                       # yalnız modül düzeyi (tembel içe aktarmalar hariç)
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            mods.add(("." * node.level) + (node.module or ""))
    allowed_local = {".", ".fsutil", ".settings"}
    local = {m for m in mods if m.startswith(".")}
    assert local <= allowed_local, local
    for m in mods - local:
        assert m in sys.stdlib_module_names or m == "__future__", m


def test_response_path_from_filename_not_request_id(tmp_path):
    """İstek içeriğindeki "id" yanıt dosyasının yolunu belirleyemez (yol kaçışı yok)."""
    srv = rc.ChannelServer(tmp_path)
    srv.register({})
    evil = {"api": rc.API, "id": "../../../kacak", "action": "x", "args": {}, "created_ts": time.time(),
            "deadline_ts": time.time() + 30}
    (srv.kanal / "istek" / "abc123.json").write_text(json.dumps(evil), encoding="utf-8")
    assert srv.poll_once(lambda a, b: {"ok": 1}) == 1
    assert (srv.kanal / "yanit" / "abc123.json").is_file()
    assert not list(tmp_path.rglob("kacak*"))
    srv.close()


def test_heartbeat_locked_file_does_not_block_long(tmp_path, monkeypatch):
    """Oturum dosyası kilitliyken (Windows) kalp atışı GUI iş parçacığını uzun süre bekletmez, tmp bırakmaz."""
    srv = rc.ChannelServer(tmp_path)
    srv.register({})
    calls = []

    def locked(src, dst):
        calls.append(dst)
        raise PermissionError(13, "kilitli")
    monkeypatch.setattr(rc.os, "replace", locked)
    t0 = time.time()
    srv.heartbeat(dirty=True)            # istisna yok
    assert time.time() - t0 < 1.5 and len(calls) == 3
    monkeypatch.undo()
    assert not [f for f in srv.session_file.parent.iterdir() if f.name.endswith(".tmp")]
    srv.close()
