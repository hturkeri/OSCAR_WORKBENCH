"""MiHAD canlı MCP (workbench/ui/mcp_live.py) ve canlı yayın (workbench/core/live_feed.py) testleri.

Pencere offscreen, sahte motorlarla açılır. İstemci gerçek TCP soketiyle ayrı iş parçacığında konuşur; ana iş
parçacığı Qt olay döngüsünü döndürür (iletişim kutularının exec() iç döngüleri de istekleri işler).
"""
from __future__ import annotations

import base64
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from workbench.app import create_app  # noqa: E402
from workbench.core import live_feed  # noqa: E402
from workbench.core import mcp_live_catalog as cat  # noqa: E402
from workbench.engines import default_registry  # noqa: E402
from workbench.ui import mcp_live  # noqa: E402
from workbench.ui.mainwindow import MainWindow  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
KOPRU = REPO / "mcp_servers" / "mihad_canli" / "mihad_mcp_kopru.py"


@pytest.fixture(scope="module")
def app():
    return create_app([])


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("MTAGWB_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setenv("MIHAD_MCP_DISCOVERY_DIR", str(tmp_path / "kesif"))
    monkeypatch.setenv("MIHAD_CANLI_DIR", str(tmp_path / "canli"))
    monkeypatch.delenv("MIHAD_NO_MCP", raising=False)
    monkeypatch.delenv("MIHAD_GUI_CANLI", raising=False)
    return tmp_path


@pytest.fixture
def win(app, env):
    w = MainWindow(engines=default_registry(fake=True))
    w.confirm = False
    w.resize(1200, 800)
    w.show()
    QApplication.processEvents()
    srv = mcp_live.install(w, start_listener=True)
    assert srv is not None and srv.port > 0
    yield w
    srv.stop()
    w._live_watch.stop()
    w.controller.stop()
    w.controller.wait(10000)
    w.close()
    w.deleteLater()
    QApplication.processEvents()


class Client:
    """Satır tabanlı MCP istemcisi (iş parçacığında, engelleyen soket)."""

    def __init__(self, port: int, token: str):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=30)
        self.buf = b""
        self.n = 0
        self.s.sendall((json.dumps({cat.AUTH_KEY: token, "client": "test"}) + "\n").encode())
        self.auth = self._line()

    def _line(self) -> dict:
        while b"\n" not in self.buf:
            chunk = self.s.recv(65536)
            if not chunk:
                raise OSError("kapandı")
            self.buf += chunk
        line, self.buf = self.buf.split(b"\n", 1)
        return json.loads(line.decode("utf-8"))

    def rpc(self, method: str, params: dict | None = None) -> dict:
        self.n += 1
        self.s.sendall((json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method,
                                    "params": params or {}}) + "\n").encode())
        while True:
            msg = self._line()
            if msg.get("id") == self.n:
                return msg

    def call(self, name: str, **args):
        r = self.rpc("tools/call", {"name": name, "arguments": args})["result"]
        if r.get("isError"):
            raise AssertionError(r["content"][0]["text"])
        c = r["content"]
        if c[0]["type"] == "text":
            return json.loads(c[0]["text"])
        return r

    def call_err(self, name: str, **args) -> str:
        r = self.rpc("tools/call", {"name": name, "arguments": args})["result"]
        assert r.get("isError"), r
        return r["content"][0]["text"]


def run_client(w, fn, timeout=60.0):
    """fn(client)'i iş parçacığında çalıştır; bu arada Qt olay döngüsünü döndür. fn'in dönüşünü ver."""
    srv = w._mcp_live
    box: dict = {}

    def target():
        try:
            c = Client(srv.port, srv.token)
            box["res"] = fn(c)
            c.s.close()
        except BaseException as exc:  # noqa: BLE001
            box["exc"] = exc
    t = threading.Thread(target=target, daemon=True)
    t.start()
    end = time.monotonic() + timeout
    while t.is_alive() and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.003)
    assert not t.is_alive(), "istemci zaman aşımı"
    if "exc" in box:
        raise box["exc"]
    return box.get("res")


# ============================================================================================ katalog
def test_catalog_names_unique_and_schema_tools():
    tools = cat.all_tools()
    names = [t["name"] for t in tools]
    assert len(names) == len(set(names))
    for must in ("ui_state", "ui_screenshot", "ui_watch", "controls_list", "control_click", "ui_dialog",
                 "widgets_list", "widget_set", "settings_catalog", "settings_set", "run_location_set",
                 "app_options_get", "app_options_set", "update", "job_wait", "add_system", "set_parameter",
                 "add_design_point", "describe_cell"):
        assert must in names
    assert "save" not in names                          # GUI karşılığı project_save
    for t in tools:
        assert t["inputSchema"]["type"] == "object"
        assert t["description"]


def test_discovery_record_and_auth(win):
    srv = win._mcp_live
    recs = cat.read_records()
    assert len(recs) == 1 and recs[0]["port"] == srv.port and recs[0]["token"] == srv.token
    s = socket.create_connection(("127.0.0.1", srv.port), timeout=5)
    s.sendall((json.dumps({cat.AUTH_KEY: "yanlis"}) + "\n").encode())
    box = {}

    def rd():
        try:
            box["data"] = s.recv(4096)
        except OSError:
            box["data"] = b""
    t = threading.Thread(target=rd, daemon=True)
    t.start()
    end = time.monotonic() + 5
    while t.is_alive() and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.003)
    assert b'"authenticated": false' in box["data"]

    def fn(c):
        assert c.auth["authenticated"] is True
        init = c.rpc("initialize", {"protocolVersion": cat.PROTOCOL_VERSION})["result"]
        tl = c.rpc("tools/list")["result"]["tools"]
        return init, tl
    init, tl = run_client(win, fn)
    assert init["serverInfo"]["name"] == "mihad-canli"
    assert len(tl) == len(cat.all_tools())


# ============================================================================================ durum / görüntü
def test_ui_state_screenshot_log(win):
    def fn(c):
        st = c.call("ui_state", lines=5)
        shot = c.rpc("tools/call", {"name": "ui_screenshot", "arguments": {"target": "schematic",
                                                                           "format": "png"}})["result"]
        c.call("log_message", text="merhaba")
        lg = c.call("ui_log", grep="merhaba")
        return st, shot, lg
    st, shot, lg = run_client(win, fn)
    assert st["pid"] == os.getpid() and st["busy"] is False and st["dialog"] is None
    assert st["tab"] == "Proje Şeması" and "units" in st
    img = shot["content"][0]
    assert img["type"] == "image" and img["mimeType"] == "image/png"
    assert base64.b64decode(img["data"])[:4] == b"\x89PNG"
    assert any("merhaba" in x for x in lg["lines"])


# ============================================================================================ şema / ayarlar
def test_schema_settings_set_and_undo(win):
    def fn(c):
        add = c.call("add_system", template_id="mesh", title="Ağ")
        cat_ = c.call("settings_catalog", cell="A:mesh")
        st = c.call("settings_set", cell="A:mesh", values={"maxSize": 3.5, "bl.n": 4})
        after = c.call("project_get", detail="brief")
        u = c.call("undo")
        back = c.call("project_get", detail="brief")
        return add, cat_, st, after, u, back
    add, cat_, st, after, u, back = run_client(win, fn)
    assert add["result"]["system"]["letter"] == "A"
    uid = cat_["cell"]
    assert cat_["type"] == "mesh" and cat_["run_location"]["run_mode"] in ("parallel", "serial")
    assert any(p["key"] == "maxSize" for p in cat_["engine_parameters"])
    assert cat_["context_menu"], "sağ tık menüsü listelenmeli"
    if cat_["engine_id"] == "polymesher":                # yerel yeniden ağlama ayarı katalogda (varsayılan kapalı)
        y = cat_["editors"]["yerel_yeniden_ag"]
        assert y["current"]["mode"] == "kapali" and y["keys"]["yerel_yeniden_ag"]["values"] == ["kapali", "otomatik"]
    assert {x["path"] for x in st["changed"]} == {"maxSize", "bl.n"}
    assert after["cell_settings"][uid]["maxSize"] == 3.5 and after["cell_settings"][uid]["bl"] == {"n": 4}
    assert u["done"] is True
    assert "maxSize" not in back["cell_settings"][uid]
    assert win.controller.can_redo()


def test_run_location_and_unset(win):
    def fn(c):
        c.call("add_system", template_id="fluid_flow_corrected")
        r = c.call("run_location_set", cell="A:mesh", run_mode="parallel", nprocs=0)
        e = c.call_err("run_location_set", cell="A:solution", run_mode="parallel", nprocs=1)
        r2 = c.call("run_location_set", cell="A:solution", run_mode="parallel", nprocs=4)
        un = c.call("settings_set", cell="A:solution", unset=["nprocs"])
        e2 = c.call_err("run_location_set", cell="A:geometry", run_mode="serial")
        return r, e, r2, un, e2
    r, e, r2, un, e2 = run_client(win, fn)
    assert "paralel" in r["run_location"] and "tüm çekirdekler" in r["run_location"]
    assert "≥ 2" in e
    assert r2["n_changed"] >= 1
    assert un["changed"][0]["path"] == "nprocs"
    assert "yalnız Ağ ve Çözüm" in e2


def test_app_options_set_and_undo(win, env):
    s = win.controller.settings

    def fn(c):
        g = c.call("app_options_get")
        st = c.call("app_options_set", options={"nprocs": 6}, units="si", show_units=False,
                    hpc={"host": "kume.example", "user": "u1", "scheduler": "slurm"})
        e = c.call_err("app_options_set", hpc={"password": "x"})
        g2 = c.call("app_options_get")
        u = c.call("app_options_undo")
        return g, st, e, g2, u
    g, st, e, g2, u = run_client(win, fn)
    assert any(o["name"] == "nprocs" for o in g["options"])
    assert set(st["changed"]) >= {"nprocs", "units", "show_units", "hpc"} and st["saved"] is True
    assert "Parola" in e
    assert g2["units"]["units"] == "si" and g2["hpc"]["profile"]["host"] == "kume.example"
    assert json.loads((env / "settings.json").read_text(encoding="utf-8"))["nprocs"] in (1, s.nprocs)
    assert u["undone"] is True
    assert s.nprocs == 1 and s.extra.get("units", "si_mm") == "si_mm"
    assert win.act_show_units.isChecked() is True


# ============================================================================================ düğmeler / iletişim kutusu
def test_control_click_options_dialog_fill_and_ok(win):
    win.confirm = True

    def fn(c):
        menu = c.call("controls_list", scope="menu")
        clk = c.call("control_click", target="actOptions", wait_ms=400)
        dlg = c.call("ui_dialog")
        wl = c.call("widgets_list", root="dialog")
        press = c.call("ui_dialog", action="press", fields={"opt_nprocs": 3}, button="Tamam", wait_ms=400)
        quit_ = c.call_err("control_click", target="actQuit")
        return menu, clk, dlg, wl, press, quit_
    menu, clk, dlg, wl, press, quit_ = run_client(win, fn)
    assert any(x["object_name"] == "actOptions" for x in menu["controls"])
    assert clk["dialog"]["title"] == "Seçenekler"
    names = [f["object_name"] for f in dlg["dialog"]["fields"]]
    assert "opt_nprocs" in names and any(w["object_name"] == "opt_nprocs" for w in wl["widgets"])
    assert press["dialog"] is None
    assert win.controller.settings.nprocs == 3
    assert "Çıkış" in quit_


def test_cell_action_lists_context_menu(win):
    def fn(c):
        c.call("add_system", template_id="mesh")
        return c.call("cell_action", cell="A:mesh")
    out = run_client(win, fn)
    objs = {x["object_name"] for x in out["controls"]}
    assert "act_edit" in objs


def test_select_open_camera_highlight_widget_set(win):
    def fn(c):
        c.call("add_system", template_id="mesh")
        sel = c.call("ui_select", kind="cell", ref="A:mesh")
        op = c.call("ui_open", view="parameters")
        cam = c.call("view_camera", action="center", ref="A")
        hl = c.call("ui_highlight", ref="A:mesh", text="Bu hücre ağ ayarlarını tutar", seconds=1)
        dock = c.call("ui_open", view="messages", visible=False)
        return sel, op, cam, hl, dock
    sel, op, cam, hl, dock = run_client(win, fn)
    assert sel["selection"]["kind"] == "cell"
    assert "Parametre Kümesi" in op["tabs"]
    assert cam["action"] == "center" and hl["highlighted"]["kind"] == "cell"
    assert dock["visible"] is False


# ============================================================================================ canlı izleme
def test_ui_watch_sees_user_changes(win, env):
    c = win.controller
    c.add_system("mesh", (0.0, 0.0))
    QApplication.processEvents()
    win._live_watch.tick()
    seq0 = win._live_watch.feed.seq
    uid = next(u for u, cell in c.project.cells.items() if str(getattr(cell.type, "value", cell.type)) == "mesh")
    c.set_cell_settings(uid, {"maxSize": 7.0})        # kullanıcının Özellikler panelinden yaptığı değişiklik
    win.props.show_item("cell", uid)
    QApplication.processEvents()

    def fn(cl):
        return cl.call("ui_watch", since_seq=seq0, wait_sec=5, types=["ayar", "secim"])
    out = run_client(win, fn)
    kinds = {e["tur"] for e in out["events"]}
    assert "ayar" in kinds
    ayar = next(e for e in out["events"] if e["tur"] == "ayar")
    assert any(x["yol"] == f"{uid}.maxSize" and x["yeni"] == 7.0 for x in ayar["degisen"])
    assert out["next_seq"] > seq0
    # dosya yayını: oturum + olaylar + durum
    folder = env / "canli" / str(os.getpid())
    evs, last = live_feed.read_events(folder, 0)
    assert any(e["tur"] == "ayar" for e in evs)
    snap = live_feed.snapshot(folder)
    assert snap["sema"] == live_feed.SCHEMA and snap["ayarlar"][uid]["maxSize"] == 7.0
    ss = live_feed.sessions(env / "canli")
    assert ss and ss[0]["pid"] == os.getpid()


def test_update_and_job_wait(win):
    def fn(c):
        c.call("add_system", template_id="fluid_flow_corrected")
        up = c.call("update", scope="project")
        for _ in range(10):
            jw = c.call("job_wait", wait_sec=10)
            if jw["finished"]:
                return up, jw
        return up, jw
    up, jw = run_client(win, fn, timeout=120)
    assert up["started"] is True
    assert jw["finished"] is True and jw["last_update"]["running"] is False


def test_errors_are_tool_errors(win):
    def fn(c):
        return (c.call_err("settings_set", cell="Z9", values={"a": 1}),
                c.call_err("ui_dialog", action="press", button="Tamam"),
                c.rpc("tools/call", {"name": "yok_boyle", "arguments": {}})["result"])
    e1, e2, e3 = run_client(win, fn)
    assert "Z9" in e1 or "bulunamadı" in e1.lower()
    assert "iletişim kutusu yok" in e2
    assert e3["isError"]


# ============================================================================================ stdio köprüsü
def _bridge_proc(env_dir):
    e = dict(os.environ, MIHAD_MCP_DISCOVERY_DIR=str(env_dir / "kesif"), PYTHONUNBUFFERED="1")
    return subprocess.Popen([sys.executable, "-u", str(KOPRU), "--connect"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=e, text=True, encoding="utf-8")


def _talk(p, msgs, n_replies, timeout=30.0):
    for m in msgs:
        p.stdin.write(json.dumps(m) + "\n")
    p.stdin.flush()
    out = []
    end = time.monotonic() + timeout
    while len(out) < n_replies and time.monotonic() < end:
        line = p.stdout.readline()
        if not line:
            break
        out.append(json.loads(line))
    return out


def test_bridge_without_window(tmp_path):
    p = _bridge_proc(tmp_path)
    try:
        rep = _talk(p, [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                         "params": {"name": "ui_state", "arguments": {}}}], 3)
    finally:
        p.kill()
    assert rep[0]["result"]["serverInfo"]["name"] == "mihad-canli"
    assert len(rep[1]["result"]["tools"]) == len(cat.all_tools())
    assert rep[2]["result"]["isError"] and "MiHAD açık değil" in rep[2]["result"]["content"][0]["text"]


def test_bridge_connects_to_window(win, env):
    box = {}

    def talk():
        p = _bridge_proc(env)
        try:
            box["rep"] = _talk(p, [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                                   {"jsonrpc": "2.0", "method": "notifications/initialized"},
                                   {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                    "params": {"name": "ui_state", "arguments": {"lines": 0}}}], 2)
        finally:
            p.kill()
    t = threading.Thread(target=talk, daemon=True)
    t.start()
    end = time.monotonic() + 40
    while t.is_alive() and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.003)
    rep = box["rep"]
    assert rep[0]["result"]["serverInfo"]["name"] == "mihad-canli"
    st = json.loads(rep[1]["result"]["content"][0]["text"])
    assert st["pid"] == os.getpid()
    lst = subprocess.run([sys.executable, str(KOPRU), "--list-instances"], capture_output=True, text=True,
                         env=dict(os.environ, MIHAD_MCP_DISCOVERY_DIR=str(env / "kesif")), timeout=30)
    # pencere bu süreçte; --list-instances yoklarken olay döngüsü dönmediği için doğrulama zaman aşımına uğrar,
    # bu yüzden yalnız biçim denetlenir
    assert "instances" in json.loads(lst.stdout)


def test_istemci_kaydet_claude_desktop_and_registered_command(tmp_path, monkeypatch):
    cfgp = tmp_path / "Claude" / "claude_desktop_config.json"
    cfgp.parent.mkdir()
    cfgp.write_text(json.dumps({"mcpServers": {"polymesher-canli": {"command": "x"}}}), encoding="utf-8")
    env = dict(os.environ, WB_MCP_CLAUDE_DESKTOP_CONFIG=str(cfgp))
    kaydet = REPO / "mcp_servers" / "mihad_canli" / "istemci_kaydet.py"
    r = subprocess.run([sys.executable, "-I", str(kaydet), "--client", "claude-desktop", "--python", sys.executable,
                        "--repo", str(REPO)], capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    data = json.loads(cfgp.read_text(encoding="utf-8"))
    assert "polymesher-canli" in data["mcpServers"]                 # diğer girdi korunur
    ent = data["mcpServers"]["mihad-canli"]
    assert ent["args"][1].endswith("mihad_mcp_kopru.py") and ent["args"][-2:] == ["--repo", str(REPO)]
    # kaydedilen komut olduğu gibi çalışır (pencere yok: yerel yanıt)
    p = subprocess.Popen([ent["command"], *ent["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True, encoding="utf-8",
                         env=dict(os.environ, MIHAD_MCP_DISCOVERY_DIR=str(tmp_path / "kesif")))
    try:
        rep = _talk(p, [{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}], 1)
    finally:
        p.kill()
    assert len(rep[0]["result"]["tools"]) == len(cat.all_tools())


def test_solution_init_source_catalog_and_set(win):
    """MiHAD CFD Çözüm hücresi: başlangıç alanı kaynağı (init_source) kataloğu, settings_set ve sağ tık menüsü."""
    def fn(c):
        c.call("add_system", template_id="fluid_flow_corrected", title="Akış")
        cat0 = c.call("settings_catalog", cell="A:solution")
        st = c.call("settings_set", cell="A:solution", values={"init_source": "auto"})
        cat1 = c.call("settings_catalog", cell="A:solution")
        return cat0, st, cat1
    cat0, st, cat1 = run_client(win, fn)
    ed = cat0["editors"]["init_source"]
    assert ed["value"] == "none" and ed["default"] == "none" and set(ed["choices"]) == {"auto", "self", "linked", "none"}
    assert ed["choices"]["linked"] == "Bağlı çözüm hücresi"
    assert st["n_changed"] == 1 and cat1["editors"]["init_source"]["value"] == "auto"
    gt = cat0["editors"]["init_geometry_follow"]
    assert gt["value"] == "auto" and gt["default"] == "auto" and set(gt["choices"]) == {"auto", "off"}
    assert gt["settings_key"] == "init_geometry_follow"
    assert any("Başlangıç Alanı" in str(x) for x in cat1.get("context_menu", []))
