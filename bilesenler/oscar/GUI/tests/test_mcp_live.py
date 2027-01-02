"""MiHAD CFD canlı MCP (mihad-cfd-canli): gerçek FoamStudio penceresi + gerçek TCP soketi + stdio köprüsü alt süreci.

İstemci ayrı iş parçacığında köprüye yazar / köprüden okur; ana iş parçacığı Qt olay döngüsünü döndürür. Modal soru
kutularının exec() iç döngüsü de istekleri yanıtlar (Initialize'ın 'mevcut çözüm silinecek' sorusu ui_dialog ile
yanıtlanır). OpenFOAM yerine mcp_servers/oscar/tests'teki sahte kurulum ve kutu ağı kullanılır.
"""
from __future__ import annotations

import importlib.util
import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_API", "pyside6")
GUI = Path(__file__).resolve().parents[1]
REPO = GUI.parents[2]
sys.path.insert(0, str(GUI))

pytest.importorskip("PySide6")
pytest.importorskip("pyvista")
pytest.importorskip("pyvistaqt")

from PySide6.QtCore import QCoreApplication, QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

_spec = importlib.util.spec_from_file_location("_oscar_mcp_conftest", REPO / "mcp_servers" / "oscar" / "tests" /
                                               "conftest.py")
_cf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_cf)
sys.path.insert(0, str(GUI))        # conftest MiHAD Corrected'ı öne koyar; bu test bu klasördeki pencereyi dener
write_box_mesh = _cf.write_box_mesh
fake_foam = _cf.fake_foam          # pytest fixture (sahte OpenFOAM kökü)

KOPRU = REPO / "mcp_servers" / "mihad_cfd_canli" / "cfd_mcp_kopru.py"


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    return a


class BridgeClient:
    def __init__(self, app, env):
        self.app = app
        self.p = subprocess.Popen([sys.executable, "-I", str(KOPRU), "--repo", str(REPO)], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True,
                                  encoding="utf-8")
        self.q: queue.Queue = queue.Queue()
        self.n = 0
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        for line in self.p.stdout:
            if line.strip():
                self.q.put(json.loads(line))

    def request(self, method, params=None, timeout=60.0):
        self.n += 1
        mid = self.n
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}}) + "\n")
        self.p.stdin.flush()
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                msg = self.q.get(timeout=0.05)
            except queue.Empty:
                continue
            if msg.get("id") == mid:
                return msg
        raise TimeoutError(method)

    def call(self, name, timeout=60.0, **args):
        if os.environ.get("CFD_TEST_TRACE"):
            print("CALL", name, args, file=sys.stderr, flush=True)
        r = self.request("tools/call", {"name": name, "arguments": args}, timeout)
        res = r["result"]
        if os.environ.get("CFD_TEST_TRACE"):
            print("RES", str(res)[:600], file=sys.stderr, flush=True)
        return res

    def data(self, name, **args):
        res = self.call(name, **args)
        assert not res.get("isError"), res
        txt = [c for c in res["content"] if c["type"] == "text"][-1]["text"]
        return json.loads(txt)

    def close(self):
        try:
            self.p.stdin.close()
            self.p.wait(5)
        except Exception:  # noqa: BLE001
            self.p.kill()


MAIN: queue.Queue = queue.Queue()


def on_main(fn, timeout=10.0):
    """fn'i ana (GUI) iş parçacığında çalıştırıp bekler (senaryo iş parçacığından)."""
    ev = threading.Event()
    MAIN.put((fn, ev))
    assert ev.wait(timeout)


def in_thread(app, fn, timeout=120.0):
    """Senaryoyu ayrı iş parçacığında koşturur; ana iş parçacığı Qt olay döngüsünü döndürür (modal exec() dahil)."""
    box = {}

    def run():
        try:
            box["ok"] = fn()
        except BaseException as exc:  # noqa: BLE001
            box["exc"] = exc
    th = threading.Thread(target=run, daemon=True)
    th.start()
    t0 = time.time()
    while th.is_alive() and time.time() - t0 < timeout:
        app.processEvents()
        while not MAIN.empty():
            f, ev = MAIN.get()
            try:
                f()
            finally:
                ev.set()
        time.sleep(0.005)
    assert not th.is_alive(), "senaryo zaman aşımı"
    if "exc" in box:
        raise box["exc"]
    return box.get("ok")


def pump(app, sec):
    t = time.time()
    while time.time() - t < sec:
        app.processEvents()
        time.sleep(0.01)


@pytest.fixture()
def live(app, tmp_path, fake_foam, monkeypatch):
    QCoreApplication.setOrganizationName("FoamStudioTest")
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "qs"))
    disc, feed = tmp_path / "disc", tmp_path / "feed"
    monkeypatch.setenv("MIHAD_CFD_MCP_DISCOVERY_DIR", str(disc))
    monkeypatch.setenv("MIHAD_CFD_CANLI_DIR", str(feed))
    monkeypatch.setenv("FOAMSTUDIO_WINE", "0")
    from foamstudio.config import Settings
    from foamstudio.core.foamenv import FoamInstallation
    from foamstudio.ui.mainwindow import MainWindow
    from foamstudio.ui import mcp_live
    inst = FoamInstallation.detect(fake_foam)
    w = MainWindow(Settings(), inst)
    w.show()
    srv = mcp_live.install(w, start_listener=True)
    assert srv is not None and srv.port > 0
    case = tmp_path / "case"
    write_box_mesh(case, 3)
    env = dict(os.environ)
    cl = BridgeClient(app, env)
    init = in_thread(app, lambda: cl.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                     "clientInfo": {"name": "test", "version": "1"}}))
    assert init["result"]["serverInfo"]["name"] == "mihad-cfd-canli"
    yield cl, w, srv, case, disc, feed
    cl.close()
    srv.stop()
    w.dirty = False
    w.close()
    w.deleteLater()
    pump(app, 0.2)


def test_record_and_tools(live, app):
    in_thread(app, lambda: _record_and_tools(*live))


def _record_and_tools(cl, w, srv, case, disc, feed):
    recs = list(disc.glob("*.json"))
    assert len(recs) == 1
    rec = json.loads(recs[0].read_text())
    assert rec["port"] == srv.port and rec["app"] == "MiHAD CFD"
    tools = cl.request("tools/list")["result"]["tools"]
    names = {t["name"] for t in tools}
    assert {"ui_state", "ui_watch", "ui_screenshot", "settings_set", "initialize", "case_write",
            "control_click", "ui_dialog"} <= names
    st = cl.data("ui_state")
    assert st["case"] is None and st["instance"] == srv.instance
    rb = cl.data("controls_list", scope="ribbon")
    paths = [c["path"] for c in rb["controls"]]
    assert "Solution > Initialization > Initialize" in paths
    fm = cl.data("controls_list", scope="file_menu")
    assert any(c["path"] == "File > Write Case" for c in fm["controls"])
    shot = cl.call("ui_screenshot", target="window", max_size=400)
    assert shot["content"][0]["type"] == "image" and len(shot["content"][0]["data"]) > 100
    bad = cl.call("control_click", target="Exit", scope="file_menu")
    assert bad.get("isError")


def test_setup_write_initialize_and_watch(live, app):
    in_thread(app, lambda: _setup_write_initialize_and_watch(*live), timeout=180)


def _setup_write_initialize_and_watch(cl, w, srv, case, disc, feed):
    o = cl.data("case_open", path=str(case))
    assert o["opened"] == str(case)
    assert w.case_dir == case and w.mesh_info is not None
    cg = cl.data("case_get")
    assert {b["name"] for b in cg["boundaries"]} == {"inlet", "outlet", "walls"}
    seq0 = cl.data("ui_state")["feed_seq"]

    # ayar: yol sözdizimi, hepsi-ya-da-hiçbiri, geri al
    r = cl.data("settings_set", values={"run.iterations": 7, "boundaries[inlet].vel_mag": 3.5})
    assert w.model.run.iterations == 7 and w.model.boundary("inlet").vel_mag == 3.5 and w.dirty
    err = cl.call("settings_set", values={"run.iterations": 9, "models.viscous.model": "yok-boyle-model"})
    assert err.get("isError") and w.model.run.iterations == 7
    cl.data("undo")
    assert w.model.run.iterations != 7
    cl.data("redo")
    assert w.model.run.iterations == 7
    assert r["changed"][0]["new"] == 7

    # kullanıcının arayüzdeki değişikliği 'ayar' olayı olarak gelir
    def user_edit():                     # kullanıcı Initialization sayfasında basıncı değiştirmiş gibi
        w.model.init.gauge_pressure = 12.0
        w.set_dirty()
    on_main(user_edit)
    ev = cl.data("ui_watch", since_seq=seq0, wait_sec=5, types=["ayar"])
    paths = {e["yol"] for e in ev["events"]}
    assert "init.gauge_pressure" in paths and "run.iterations" in paths
    assert (feed / str(os.getpid()) / "olaylar.jsonl").is_file()

    # sayfa ve alanlar
    cl.data("ui_open", page="initialization", ribbon_tab="Solution")
    assert srv._page_key() == "initialization"
    wl = cl.data("widgets_list", root="page")
    assert wl["widgets"]

    ck = cl.data("check_case")
    assert "solver_app" in ck

    wr = cl.data("case_write")
    assert wr["written"] and (case / "system" / "controlDict").is_file() and (case / "foamstudio.json").is_file()

    ini = cl.data("initialize", method="standard", wait_sec=20)
    assert ini["finished"], ini
    assert (case / "0" / "U").is_file()
    assert "complete" in ini["init_status"].lower()

    # zaman klasörü > 0 varken Initialize sorusu: düğmeyle bas, ui_dialog ile Hayır de
    (case / "5").mkdir()
    (case / "5" / "U").write_text((case / "0" / "U").read_text())
    clk = cl.data("control_click", target="Solution > Initialization > Initialize", wait_ms=3000)
    assert clk["dialog"] and "discard" in clk["dialog"]["text"].lower()
    ans = cl.data("ui_dialog", action="press", button="No")
    assert ans["pressed"] in ("No", "&No") and ans["dialog"] is None
    assert (case / "5").is_dir()

    # discard_solution=true soruyu kendisi Evet'ler
    ini2 = cl.data("initialize", discard_solution=True, wait_sec=20)
    assert ini2["auto_confirmed"] and ini2["finished"]
    assert not (case / "5").exists()

    lg = cl.data("ui_log", grep="initializ")
    assert lg["lines"]
