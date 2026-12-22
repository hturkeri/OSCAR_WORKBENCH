"""MCP canlı kip köprüsü (workbench/ui/mcp_bridge.py) testleri: offscreen, sahte motorlar.

Köprü main() üzerinden değil, açıkça ``McpBridge(win, state_dir=tmp_path)`` ile kurulur (MIMARI_PLAN §5.2, §8 B).
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from workbench.app import create_app  # noqa: E402
from workbench.core import remote_channel, remote_ops  # noqa: E402
from workbench.core.remote_ops import RemoteOpError  # noqa: E402
from workbench.engines import default_registry  # noqa: E402
from workbench.ui import mcp_bridge  # noqa: E402
from workbench.ui.mainwindow import MainWindow  # noqa: E402
from workbench.ui.mcp_bridge import McpBridge  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return create_app([])


def _make_win(tmp_path, monkeypatch):
    monkeypatch.setenv("MTAGWB_SETTINGS", str(tmp_path / "settings.json"))
    w = MainWindow(engines=default_registry(fake=True))
    w.confirm = False
    w.resize(1200, 800)
    w.show()
    QApplication.processEvents()
    return w


def _close_win(w):
    w.controller.stop()
    w.controller.wait(10000)
    w.close()
    w.deleteLater()
    QApplication.processEvents()


@pytest.fixture
def win(app, tmp_path, monkeypatch):
    w = _make_win(tmp_path, monkeypatch)
    yield w
    _close_win(w)


@pytest.fixture
def sd(tmp_path):
    return tmp_path / "durum"


@pytest.fixture
def bridge(win, sd):
    b = McpBridge(win, state_dir=sd)
    b.start()
    yield b
    b.stop()


def flush(n=3):
    for _ in range(n):
        QApplication.processEvents()


def err(fn, *a, **kw) -> RemoteOpError:
    with pytest.raises(RemoteOpError) as ei:
        fn(*a, **kw)
    return ei.value


def session_file(sd) -> Path:
    return Path(sd) / "gui" / "oturumlar" / f"{os.getpid()}.json"


def states(win):
    return {u: str(c.state) for u, c in win.controller.project.cells.items()}


def ready_fluid(bridge):
    bridge.handle("add_system", {"template_id": "fluid_flow_corrected", "pos": [40, 40]})
    bridge.handle("set_cell_settings", {"cell": "A1", "settings": {"pcad": "boru.pcad"}})
    flush()


# --------------------------------------------------------------------------- şema işlemleri + geri al
def test_add_system_undo_redo(win, bridge):
    c = win.controller
    env = bridge.handle("add_system", {"template_id": "fluid_flow_corrected"})
    assert env["changed"] and env["result"]["system"]["letter"] == "A"
    flush()
    assert set(win.scene.system_items) == {"A"}
    assert c.can_undo() and c.dirty
    assert "MCP: add_system" in win.messages.text()
    r = bridge.handle("undo", {})
    assert r["done"] and r["can_redo"]
    flush()
    assert not win.scene.system_items and not c.project.systems
    bridge.handle("redo", {})
    flush()
    assert set(win.scene.system_items) == {"A"}
    # yapılacak işlem yoksa rule
    bridge.handle("undo", {})
    assert err(bridge.handle, "undo", {}).code == "rule"


def test_readonly_and_errors(win, bridge):
    bridge.handle("add_system", {"template_id": "fluid_flow_corrected"})
    n_undo = len(win.controller._undo)
    d = bridge.handle("describe", {"detail": "brief"})
    assert d["action"] == "describe" and d["result"]["counts"]["systems"] == 1
    assert len(win.controller._undo) == n_undo
    assert err(bridge.handle, "no_such_action", {}).code == "invalid"
    assert err(bridge.handle, "status", {"bogus": 1}).code == "invalid"
    assert err(bridge.handle, "log_message", {}).code == "invalid"
    # çekirdek hatası: geri al kaydı eklenmez, Mesajlar'a yazılır
    e = err(bridge.handle, "delete_system", {"system": "Z"})
    assert e.code == "not_found"
    assert len(win.controller._undo) == n_undo
    assert "MCP: delete_system" in win.messages.text()


def test_noop_mutation_leaves_no_undo_step(win, bridge):
    bridge.handle("add_system", {"template_id": "fluid_flow_corrected", "title": "Akış"})
    n = len(win.controller._undo)
    bridge.handle("modify_system", {"system": "A", "title": "Akış"})
    assert len(win.controller._undo) == n


def test_apply_operations_single_undo_and_rollback(win, bridge):
    c = win.controller
    ops = [
        {"action": "add_system", "args": {"template_id": "fluid_flow_corrected", "as": "f"}},
        {"action": "set_cell_settings", "args": {"cell": "$f#1", "settings": {"pcad": "boru.pcad"}}},
        {"action": "add_system", "args": {"template_id": "fluid_flow_corrected", "share_from": "$f:geometry", "as": "g"}},
        {"action": "modify_system", "args": {"system": "$g", "title": "İkinci akış"}},
    ]
    res = bridge.handle("apply_operations", {"operations": ops})
    assert res["ok"] and res["applied"] == 4
    flush()
    assert set(win.scene.system_items) == {"A", "B"}
    assert len(c._undo) == 1
    snap0 = c._snapshot()
    scene0 = sorted(win.scene.system_items)
    bad = ops[:3] + [{"action": "modify_system", "args": {"system": "$yok", "title": "x"}}]
    e = err(bridge.handle, "apply_operations", {"operations": bad})
    assert e.details.get("rolled_back") is True
    flush()
    assert len(c._undo) == 1
    assert c._snapshot() == snap0
    assert sorted(win.scene.system_items) == scene0
    # dry_run: geri al kaydı yok, model değişmez
    res = bridge.handle("apply_operations", {"operations": ops[:1], "dry_run": True})
    assert res["dry_run"] and len(c._undo) == 1 and c._snapshot() == snap0
    # tek Ctrl+Z bütün toplu işlemi geri alır
    bridge.handle("undo", {})
    flush()
    assert not c.project.systems and not win.scene.system_items


# --------------------------------------------------------------------------- güncelleme / meşguliyet
def test_update_runs_and_reports(win, bridge):
    ready_fluid(bridge)
    r = bridge.handle("update", {"scope": "project"})
    assert r["started"] and r["update_no"] == 1
    st = bridge.handle("status", {})
    assert st["busy"] and st["last_update"]["running"]
    assert win.controller.wait(60000)
    flush()
    st = bridge.handle("status", {"log_lines": 50})
    lu = st["last_update"]
    assert lu["ok"] is True and not lu["running"] and not lu["cancelled"] and lu["result"]["ok"]
    assert set(states(win).values()) == {"uptodate"}
    assert st["log"]


def test_busy_rejects_mutation_and_stop(win, bridge, monkeypatch):
    monkeypatch.setenv("MTAGWB_FAKE_DELAY", "0.5")
    ready_fluid(bridge)
    bridge.handle("update", {"scope": "project"})
    assert win.controller.busy
    e = err(bridge.handle, "add_system", {"template_id": "results"})
    assert e.code == "busy" and e.details.get("busy_label")
    assert err(bridge.handle, "update", {"scope": "project"}).code == "busy"
    assert bridge.handle("describe", {"detail": "brief"})["result"]["counts"]["systems"] == 1
    st = bridge.handle("status", {})
    assert st["busy"] and st["busy_label"]
    assert bridge.handle("stop_update", {})["stopping"] is True
    assert win.controller.wait(30000)
    flush()
    lu = bridge.handle("status", {})["last_update"]
    assert lu["cancelled"] is True and not lu["running"]
    assert bridge.handle("stop_update", {})["stopping"] is False


def test_modal_dialog_blocks_mutation(win, bridge):
    dlg = QDialog(win)
    dlg.setModal(True)
    dlg.open()
    flush()
    try:
        assert QApplication.activeModalWidget() is not None
        assert err(bridge.handle, "add_system", {"template_id": "results"}).code == "gui_modal"
        assert bridge.handle("status", {})["modal"] is True
        bridge.handle("describe", {"detail": "brief"})          # salt okunur çalışır
    finally:
        dlg.close()
        dlg.deleteLater()
        flush()
    bridge.handle("add_system", {"template_id": "results"})


# --------------------------------------------------------------------------- dosya / görünüm
def test_save_open_project(win, bridge, sd, tmp_path):
    assert err(bridge.handle, "save", {}).code == "invalid"        # adsız proje
    bridge.handle("add_system", {"template_id": "fluid_flow_corrected"})
    path = tmp_path / "proje.wbpj"
    r = bridge.handle("save", {"path": str(path)})
    assert path.is_file() and r["dirty"] is False
    info = json.loads(session_file(sd).read_text(encoding="utf-8"))
    assert remote_channel.same_path(info["project_path"], path) and info["dirty"] is False
    bridge.handle("add_system", {"template_id": "results"})
    assert win.controller.dirty
    assert err(bridge.handle, "open_project", {"path": str(path)}).code == "conflict"
    assert err(bridge.handle, "new_project", {}).code == "conflict"
    r = bridge.handle("open_project", {"path": str(path), "discard_changes": True})
    flush()
    assert r["counts"]["systems"] == 1 and set(win.scene.system_items) == {"A"}
    assert not win.controller.dirty
    info = json.loads(session_file(sd).read_text(encoding="utf-8"))
    assert remote_channel.same_path(info["project_path"], path)
    assert err(bridge.handle, "open_project", {"path": str(tmp_path / "yok.wbpj")}).code == "not_found"
    bridge.handle("new_project", {})
    assert not win.controller.project.systems


def test_open_project_warns_on_active_mcp_lock(win, bridge, tmp_path):
    bridge.handle("add_system", {"template_id": "fluid_flow_corrected"})
    path = tmp_path / "kilitli.wbpj"
    bridge.handle("save", {"path": str(path)})
    lock = Path(str(path.resolve()) + ".mcp.lock")
    lock.write_text(json.dumps({"pid": os.getpid(), "purpose": "job", "job_id": "20261205-xyz"}), encoding="utf-8")
    bridge.handle("open_project", {"path": str(path)})
    assert "20261205-xyz" in win.messages.text()


def test_none_args_are_ignored(win, bridge):
    assert bridge.handle("status", {"log_lines": None, "bogus": None})["pid"] == os.getpid()


def test_screenshot_fit_view_log_message(win, bridge, tmp_path):
    bridge.handle("add_system", {"template_id": "fluid_flow_corrected"})
    assert bridge.handle("fit_view", {})["done"]
    r = bridge.handle("screenshot", {})
    p = Path(r["path"])
    assert p.is_file() and p.stat().st_size > 0 and r["width"] > 0 and r["height"] > 0
    assert p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    out = tmp_path / "çıktı" / "şema.png"
    r = bridge.handle("screenshot", {"path": str(out), "target": "schematic"})
    assert out.is_file() and r["width"] > 0
    assert err(bridge.handle, "screenshot", {"target": "nope"}).code == "invalid"
    bridge.handle("log_message", {"text": "Ajan selamı", "level": "warning"})
    assert "Ajan selamı" in win.messages.text()
    assert err(bridge.handle, "log_message", {"text": "x", "level": "debug"}).code == "invalid"


def test_auto_layout_matches_scene(win, bridge):
    c = win.controller
    bridge.handle("add_system", {"template_id": "fluid_flow_corrected", "pos": [900, 500]})
    bridge.handle("add_system", {"template_id": "fluid_flow_corrected", "share_from": "A2", "pos": [10, 700]})
    bridge.handle("add_system", {"template_id": "results", "transfer_from": "B5", "pos": [300, 10]})
    bridge.handle("add_system", {"template_id": "geometry", "pos": [600, 600]})
    bridge.handle("add_system", {"template_id": "doe", "pos": [0, 0]})
    flush()
    expected = remote_ops.auto_layout(c.project, apply=False)["positions"]
    win.scene.auto_layout()
    flush()
    got = {s.id: [float(s.pos[0]), float(s.pos[1])] for s in c.project.systems.values()}
    assert set(expected) == set(got)
    for k, v in expected.items():
        assert got[k] == pytest.approx(v), k


# --------------------------------------------------------------------------- kanal ve oturum
def test_session_file_lifecycle(win, sd):
    b = McpBridge(win, state_dir=sd)
    assert not session_file(sd).exists()
    b.start()
    f = session_file(sd)
    assert f.is_file()
    info = json.loads(f.read_text(encoding="utf-8"))
    assert info["pid"] == os.getpid() and info["busy"] is False and "heartbeat_ts" in info
    hb0 = info["heartbeat_ts"]
    time.sleep(0.05)
    b._heartbeat()
    assert json.loads(f.read_text(encoding="utf-8"))["heartbeat_ts"] > hb0
    assert remote_channel.find_session(sd, pid=os.getpid()) is not None
    b.stop()
    assert not f.exists()
    b.stop()                                   # ikinci kez sorun çıkarmaz


def test_end_to_end_request_through_channel(win, bridge, sd):
    sess = remote_channel.find_session(sd, pid=os.getpid())
    assert sess is not None
    box: dict = {}

    def client():
        try:
            box["res"] = remote_channel.request(sess, "add_system", {"template_id": "fluid_flow_corrected"}, timeout=5.0)
            try:
                remote_channel.request(sess, "delete_system", {"system": "Q"}, timeout=5.0)
            except RemoteOpError as exc:
                box["err"] = exc
            box["status"] = remote_channel.request(sess, "status", {}, timeout=5.0)
        except BaseException as exc:  # noqa: BLE001
            box["fatal"] = exc
    t0 = time.monotonic()
    th = threading.Thread(target=client, daemon=True)
    th.start()
    while th.is_alive() and time.monotonic() - t0 < 10:
        QApplication.processEvents()
        time.sleep(0.005)
    th.join(1)
    assert "fatal" not in box, box.get("fatal")
    assert time.monotonic() - t0 < 2.0 * 3
    assert box["res"]["result"]["system"]["letter"] == "A"
    assert box["err"].code == "not_found"
    assert box["status"]["counts"]["systems"] == 1 and box["status"]["can_undo"]
    flush()
    assert set(win.scene.system_items) == {"A"}


def test_end_to_end_single_request_fast(win, bridge, sd):
    sess = remote_channel.find_session(sd, pid=os.getpid())
    box: dict = {}
    t0 = time.monotonic()
    th = threading.Thread(target=lambda: box.setdefault("r", remote_channel.request(sess, "status", {})),
                          daemon=True)
    th.start()
    while th.is_alive() and time.monotonic() - t0 < 5:
        QApplication.processEvents()
        time.sleep(0.005)
    assert box.get("r") is not None and time.monotonic() - t0 < 2.0


# --------------------------------------------------------------------------- kurulum / kabul
def test_mainwindow_alone_writes_nothing(app, tmp_path, monkeypatch):
    sdir = tmp_path / "durum_bos"
    monkeypatch.setenv("WB_MCP_STATE_DIR", str(sdir))
    w = _make_win(tmp_path, monkeypatch)
    try:
        assert getattr(w, "_mcp_bridge", None) is None
        assert not sdir.exists() or not any(sdir.iterdir())
    finally:
        _close_win(w)


def test_install_failure_returns_none(win, monkeypatch, sd):
    class Boom:
        def __init__(self, *a, **kw):
            raise RuntimeError("kanal yok")
    monkeypatch.setattr(remote_channel, "ChannelServer", Boom)
    monkeypatch.setenv("WB_MCP_STATE_DIR", str(sd))
    assert mcp_bridge.install(win) is None
    assert getattr(win, "_mcp_bridge", None) is None


def test_install_sets_window_attr(win, monkeypatch, sd):
    monkeypatch.setenv("WB_MCP_STATE_DIR", str(sd))
    b = mcp_bridge.install(win)
    try:
        assert b is not None and win._mcp_bridge is b and mcp_bridge.install(win) is b
        assert session_file(sd).is_file()
    finally:
        b.stop()
    assert not session_file(sd).exists()


def test_poll_errors_do_not_raise(win, bridge, monkeypatch):
    def broken(*a, **kw):
        raise OSError("disk yok")
    monkeypatch.setattr(bridge.server, "poll_once", broken)
    bridge._poll()
    bridge._poll()
    assert win.messages.text().count("MCP kanalı okunamadı") == 1


@pytest.mark.parametrize("env,expected", [("0", 0), ("1", 1), (None, 1)])
def test_main_hook_respects_env(monkeypatch, env, expected):
    """main() içindeki kanca: MTAGWB_MCP_BRIDGE=0 köprüyü kurmaz; köprü istisnası main'i düşürmez."""
    import workbench.app as wapp
    import workbench.crashlog as crashlog
    import workbench.ui.mainwindow as mw

    class FakeApp:
        def exec(self):
            return 0

    class FakeWin:
        def __init__(self):
            self.controller = type("C", (), {"settings": None})()
            self.messages = type("M", (), {"add": lambda *a: None})()

        def show(self):
            pass

    calls = []

    def fake_install(w):
        calls.append(w)
        raise RuntimeError("köprü patladı")       # uygulamayı düşürmemeli
    monkeypatch.setattr(wapp, "create_app", lambda argv: FakeApp())
    monkeypatch.setattr(wapp, "apply_taskbar_identity", lambda w: None)
    monkeypatch.setattr(crashlog, "install", lambda *a, **kw: None)
    monkeypatch.setattr(crashlog, "set_notifier", lambda *a, **kw: None, raising=False)
    monkeypatch.setattr(mw, "MainWindow", FakeWin)
    monkeypatch.setattr(mcp_bridge, "install", fake_install)
    monkeypatch.setenv("MTAGWB_NO_SYNC", "1")
    if env is None:
        monkeypatch.delenv("MTAGWB_MCP_BRIDGE", raising=False)
    else:
        monkeypatch.setenv("MTAGWB_MCP_BRIDGE", env)
    assert mw.main([]) == 0
    assert len(calls) == expected
