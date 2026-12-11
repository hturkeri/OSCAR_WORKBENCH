"""Canlı izleme — MiHAD arayüzü (docs/CANLI_IZLEME_PLAN.md §6, §9 D-1..D-4): sahte iş nesneleri ve sahte Updater
kancalarıyla (gerçek ayrık işler tests/test_canli_izleme_e2e.py'de).

* edit_cell: hücrede etkin ayrık iş varken engine.edit ÇAĞRILMAZ, engine.watch çağrılır; gui_ready beklenir.
* stop(): iki kademe (nazik -> force_stop); detach(); kapanışta üç seçenek; açılışta benimseme.
* Köprü: open_cell_tool, status.cell_jobs, stop_update{force}.
* Şema: PENDING hücre menüsünde "Canlı İzle".
"""
from __future__ import annotations

import os
import threading
import time
from types import SimpleNamespace as NS

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QCoreApplication, QThread  # noqa: E402
from PySide6.QtGui import QCloseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from workbench.app import create_app  # noqa: E402
from workbench.core.remote_ops import RemoteOpError  # noqa: E402
from workbench.core.states import CellState  # noqa: E402
from workbench.engines import default_registry  # noqa: E402
from workbench.ui.mainwindow import MainWindow  # noqa: E402
from workbench.ui.mcp_bridge import McpBridge  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return create_app([])


@pytest.fixture
def win(app, tmp_path, monkeypatch):
    monkeypatch.setenv("MTAGWB_SETTINGS", str(tmp_path / "settings.json"))
    w = MainWindow(engines=default_registry(fake=True))
    w.confirm = False
    w.show()
    QApplication.processEvents()
    yield w
    w.controller.stop(force=True)
    w.controller.wait(10000)
    w.confirm = False
    w.close()
    w.deleteLater()
    QApplication.processEvents()


class FakeProc:
    def __init__(self):
        self.rc = None
        self.pid = 4242

    def poll(self):
        return self.rc


def fake_job(tmp_path, *, gui_ready=True, state="running", phase="mesh"):
    jd = tmp_path / ".detjob" / "20261205-120000-abcd"
    jd.mkdir(parents=True, exist_ok=True)
    job = NS(job_id=jd.name, job_dir=jd, state=state, tool="polymesher", title="A2 ağ", phase=phase,
             watch={"phase": phase, "gui_ready": gui_ready, "log": str(tmp_path / "polyMesher.log")},
             started_ts=time.time() - 5, created_ts=time.time() - 6, ended_ts=None, stalled=False,
             cancel_requested=False)
    job.active = lambda: job.state in ("starting", "running", "stopping")
    return job


def pump(ms):
    t0 = time.monotonic()
    while time.monotonic() - t0 < ms / 1000.0:
        QCoreApplication.processEvents()
        QThread.msleep(10)


def mesh_setup(win, monkeypatch, job):
    """fluid_flow sistemi; Ağ hücresinde (sahte motor) ayrık iş varmış gibi: (controller, mesh uid, motor, kayıt)."""
    c = win.controller
    s = c.add_system("fluid_flow", (40, 40))
    mesh = s.cells[1]
    eng = c.engine_for(c.project.cells[mesh])
    rec = {"edit": [], "watch": []}
    monkeypatch.setattr(eng, "detached_update", True, raising=False)
    monkeypatch.setattr(eng, "edit", lambda ctx: rec["edit"].append(ctx.cell.uid) or None, raising=False)
    proc = FakeProc()

    def watch(ctx, j):
        rec["watch"].append((ctx.cell.uid, j))
        return proc
    monkeypatch.setattr(eng, "watch", watch, raising=False)
    box = {"job": job}
    monkeypatch.setattr(c.updater, "cell_job", lambda uid, dp="dp0": box["job"] if uid == mesh else None,
                        raising=False)
    rec["proc"], rec["box"] = proc, box
    return c, mesh, eng, rec


# ------------------------------------------------------------------------------------------ D-1 edit -> watch
def test_edit_cell_with_active_job_watches_not_edits(win, monkeypatch, tmp_path):
    c, mesh, _eng, rec = mesh_setup(win, monkeypatch, fake_job(tmp_path))
    assert c.edit_cell(mesh)
    assert rec["edit"] == [] and [u for u, _ in rec["watch"]] == [mesh]
    assert c.open_watchers() == [mesh]
    assert mesh not in c._edits                       # izleme penceresinden sonuç toplanmaz
    assert not c.busy                                  # üst hücre güncellemesi başlatılmadı
    msgs = []
    c.statusMessage.connect(msgs.append)
    assert c.watch_cell(mesh)                          # zaten açık
    assert any("zaten açık" in m for m in msgs) and len(rec["watch"]) == 1
    rec["proc"].rc = 0                                 # pencere kapandı
    pump(700)
    assert c.open_watchers() == [] and rec["edit"] == []


def test_watch_waits_for_gui_ready(win, monkeypatch, tmp_path):
    job = fake_job(tmp_path, gui_ready=False, phase="prepare")
    c, mesh, _eng, rec = mesh_setup(win, monkeypatch, job)
    msgs = []
    c.statusMessage.connect(msgs.append)
    assert c.watch_cell(mesh)
    assert rec["watch"] == [] and any("hazırlanıyor" in m for m in msgs)
    pump(700)
    assert rec["watch"] == []
    job.watch = dict(job.watch, gui_ready=True, phase="mesh")
    pump(1200)
    assert [u for u, _ in rec["watch"]] == [mesh] and rec["edit"] == []


def test_watch_wait_times_out(win, monkeypatch, tmp_path):
    c, mesh, _eng, rec = mesh_setup(win, monkeypatch, fake_job(tmp_path, gui_ready=False))
    monkeypatch.setattr(c, "WATCH_READY_TIMEOUT_S", 0.3)
    errs = []
    c.editError.connect(lambda u, m: errs.append((u, m)))
    c.watch_cell(mesh)
    pump(1500)
    assert errs and errs[0][0] == mesh and "hazırlanmadı" in errs[0][1] and rec["watch"] == []


def test_without_job_edit_is_unchanged(win, monkeypatch, tmp_path):
    c, mesh, _eng, rec = mesh_setup(win, monkeypatch, None)
    geo = c.project.inputs(mesh)[0].uid
    c.set_cell_settings(geo, {"pcad": "boru.pcad"})
    assert c.watch_cell(mesh)                          # iş yok: normal Düzenle (önce üst hücre güncellenir)
    assert c.wait(20000)
    pump(100)
    assert rec["edit"] == [mesh] and rec["watch"] == []


def test_watch_unsupported_engine_reports(win, monkeypatch, tmp_path):
    c, mesh, eng, rec = mesh_setup(win, monkeypatch, fake_job(tmp_path))
    monkeypatch.setattr(eng, "watch", lambda ctx, j: None, raising=False)
    errs = []
    c.editError.connect(lambda u, m: errs.append(m))
    assert c.watch_cell(mesh) is False
    assert errs and "izleme kipini desteklemiyor" in errs[0]


# ------------------------------------------------------------------------------------------ D-3 stop / detach
def _block(c, label="test güncellemesi"):
    started = threading.Event()

    def fn(cancel):
        started.set()
        t0 = time.monotonic()
        while not cancel.is_set() and time.monotonic() - t0 < 20:
            time.sleep(0.02)
        return not cancel.is_set()
    assert c.run_background(label, fn)
    started.wait(5)


def test_stop_two_stages(win, monkeypatch):
    c = win.controller
    forced = []
    monkeypatch.setattr(c.updater, "force_stop", lambda: forced.append(1), raising=False)
    msgs = []
    c.statusMessage.connect(msgs.append)
    _block(c)
    c.stop()
    assert c._cancel.is_set() and forced == []
    assert any("yeniden Durdur: zorla sonlandır" in m for m in msgs)
    c.stop()
    assert forced == [1] and any("Zorla" in m for m in msgs)
    assert c.wait(10000)
    # yeni güncellemede ilk Durdur yine nazik
    _block(c)
    c.stop()
    assert forced == [1]
    c.stop(force=True)
    assert forced == [1, 1]
    assert c.wait(10000)
    c.stop()                                           # boşta: yan etki yok
    assert forced == [1, 1]


def test_detach_calls_updater(win, monkeypatch):
    c = win.controller
    assert c.detach() is False                         # boşta
    calls = []

    def detach():
        calls.append(1)
        c._cancel.set()                                # sahte: DETACHED dönüşünü taklit et
    monkeypatch.setattr(c.updater, "detach", detach, raising=False)
    _block(c)
    assert c.detach() is True and calls == [1]
    assert c.wait(10000)


# ------------------------------------------------------------------------------------------ D-2 kapanış
def test_close_event_three_options(win, monkeypatch, tmp_path):
    c, mesh, _eng, _rec = mesh_setup(win, monkeypatch, fake_job(tmp_path))
    jobs = c.cell_jobs()
    assert [j["cell"] for j in jobs] == [mesh] and jobs[0]["tool"] == "polymesher" and jobs[0]["phase"] == "mesh"
    assert jobs[0]["elapsed_s"] >= 4 and jobs[0]["log"].endswith("polyMesher.log")
    calls = []
    monkeypatch.setattr(c.updater, "detach", lambda: (calls.append("detach"), c._cancel.set()), raising=False)
    monkeypatch.setattr(c.updater, "force_stop", lambda: calls.append("force"), raising=False)
    win.confirm = True
    monkeypatch.setattr(win, "_confirm_discard", lambda: True)
    c.save(tmp_path / "proje.wbpj")                     # "arka planda sürdür" yalnız kayıtlı projede sunulur
    saves = []
    real_save = win._do_save
    monkeypatch.setattr(win, "_do_save", lambda path: saves.append(path) or real_save(path))

    # Vazgeç: pencere açık kalır, güncelleme sürer
    asked = []
    monkeypatch.setattr(win, "_ask_close_busy", lambda js: asked.append(js) or "cancel")
    _block(c)
    ev = QCloseEvent()
    win.closeEvent(ev)
    assert not ev.isAccepted() and c.busy and asked and asked[0][0]["cell"] == mesh
    # Arka planda sürdür ve çık: detach, beklenir, kabul
    monkeypatch.setattr(win, "_ask_close_busy", lambda js: "detach")
    ev = QCloseEvent()
    win.closeEvent(ev)
    assert ev.isAccepted() and not c.busy and calls == ["detach"]
    assert saves == [None] and not c.dirty              # proje kendiliğinden kaydedildi (benimseme bunu gerektirir)
    # Durdur ve çık
    monkeypatch.setattr(win, "_ask_close_busy", lambda js: "stop")
    _block(c)
    ev = QCloseEvent()
    win.closeEvent(ev)
    assert ev.isAccepted() and not c.busy and calls == ["detach"]


def test_close_detach_saves_project_so_reopen_can_adopt(win, monkeypatch, tmp_path):
    """D'nin bulgusu: ayrılıp çıkarken proje kaydedilmezse üst hücre çıktıları diskte eski kalır ve iş yeniden
    açılışta benimsenmez. "Arka planda sürdür ve çık" projeyi KENDİLİĞİNDEN kaydeder (soru sorulmadan)."""
    import json
    c, mesh, _eng, _rec = mesh_setup(win, monkeypatch, fake_job(tmp_path))
    path = tmp_path / "p.wbpj"
    c.save(path)
    geo = c.project.cells[c.project.systems[c.project.cells[mesh].system].cells[0]]
    geo.outputs["step"] = str(tmp_path / "yeni.step")   # güncelleme sırasında değişen üst hücre çıktısı (bellekte)
    c.dirty = True
    monkeypatch.setattr(c.updater, "detach", lambda: c._cancel.set(), raising=False)
    monkeypatch.setattr(win, "_ask_close_busy", lambda js: "detach")
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: pytest.fail("kaydetme sorusu sorulmamalı"))
    win.confirm = True
    _block(c)
    ev = QCloseEvent()
    win.closeEvent(ev)
    assert ev.isAccepted() and not c.dirty
    disk = json.loads(path.read_text(encoding="utf-8"))
    assert "yeni.step" in json.dumps(disk, ensure_ascii=False)
    # kayıt başarısızsa pencere kapanmaz (iş sürer; kullanıcı görür)
    monkeypatch.setattr(win, "_do_save", lambda p: False)
    _block(c)
    ev = QCloseEvent()
    win.closeEvent(ev)
    assert not ev.isAccepted()


def test_close_unsaved_project_does_not_offer_detach(win, monkeypatch, tmp_path):
    """Adsız (kaydedilmemiş) projede "Arka planda sürdür" sunulmaz; nedeni iletişimde açıklanır."""
    from PySide6.QtWidgets import QMessageBox
    c, mesh, _eng, _rec = mesh_setup(win, monkeypatch, fake_job(tmp_path))
    assert c.project.path is None
    seen = {}

    def fake_exec(box):
        seen["buttons"] = [b.text() for b in box.buttons()]
        seen["info"] = box.informativeText()
        seen["default"] = box.defaultButton().text()
        return 0
    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda box: None)
    assert win._ask_close_busy(c.cell_jobs()) == "cancel"
    assert sorted(seen["buttons"]) == ["Durdur ve çık", "Vazgeç"] and seen["default"] == "Vazgeç"
    assert "kaydedilmedi" in seen["info"] and "Adsız" in seen["info"]
    # seçenek bir biçimde gelse bile (ör. eski çağıran) kapanış reddedilir, iş sürer, ayrılma çağrılmaz
    calls = []
    monkeypatch.setattr(c.updater, "detach", lambda: calls.append(1), raising=False)
    monkeypatch.setattr(win, "_ask_close_busy", lambda js: "detach")
    win.confirm = True
    _block(c)
    ev = QCloseEvent()
    win.closeEvent(ev)
    assert not ev.isAccepted() and c.busy and calls == []
    # kayıtlı projede seçenek sunulur ve varsayılandır
    win.confirm = False
    c.stop(force=True)
    assert c.wait(10000)
    c.save(tmp_path / "k.wbpj")
    assert MainWindow._ask_close_busy(win, c.cell_jobs()) == "cancel"
    assert "Arka planda sürdür ve çık" in seen["buttons"] and seen["default"] == "Arka planda sürdür ve çık"
    assert "kaydedilir" in seen["info"]


def test_close_event_without_jobs_or_confirm_is_unchanged(win, monkeypatch, tmp_path):
    c, mesh, _eng, _rec = mesh_setup(win, monkeypatch, fake_job(tmp_path))
    monkeypatch.setattr(win, "_ask_close_busy", lambda js: pytest.fail("soru sorulmamalı"))
    _block(c)
    ev = QCloseEvent()
    win.closeEvent(ev)                                  # confirm=False: bugünkü davranış (durdur)
    assert ev.isAccepted() and not c.busy and c._cancel.is_set()


# ------------------------------------------------------------------------------------------ benimseme
def test_adopt_running_jobs_on_project_replace(win, monkeypatch, tmp_path):
    from workbench.core import celljobs
    c, mesh, _eng, _rec = mesh_setup(win, monkeypatch, fake_job(tmp_path))
    cell = c.project.cells[mesh]
    monkeypatch.setattr(celljobs, "scan_project", lambda prj, engines: [(cell, fake_job(tmp_path))])
    got = []

    def adopt(uids, cancel=None):
        got.append(list(uids))
        return {u: True for u in uids}
    monkeypatch.setattr(c.updater, "adopt_running", adopt, raising=False)
    monkeypatch.setenv("MTAGWB_DETACH", "0")
    assert c._adopt_running_jobs() is False and got == []
    monkeypatch.setenv("MTAGWB_DETACH", "1")
    assert c._adopt_running_jobs()
    assert c.wait(10000) and got == [[mesh]]
    # set_project sonunda kendiliğinden (olay döngüsüne dönünce); yeni Updater'a da aynı sahte kanca
    from workbench.core.update import Updater
    monkeypatch.setattr(Updater, "adopt_running", lambda self, uids, cancel=None: adopt(uids, cancel), raising=False)
    labels = []
    c.logMessage.connect(lambda lvl, t: labels.append(t))
    c.set_project(c.project, keep_undo=True)
    pump(200)
    assert c.wait(10000) and got == [[mesh], [mesh]]
    assert any("Çalışan işler izleniyor" in t for t in labels)


# ------------------------------------------------------------------------------------------ şema menüsü
def test_schematic_pending_menu_has_live_watch(win, monkeypatch, tmp_path):
    c, mesh, _eng, rec = mesh_setup(win, monkeypatch, fake_job(tmp_path))
    m = win.scene.cell_menu(mesh)
    assert m.findChild(type(m.actions()[0]), "act_watch") is None      # PENDING değil: yok
    c.project.cells[mesh].state = CellState.PENDING
    m = win.scene.cell_menu(mesh)
    a = [x for x in m.actions() if x.objectName() == "act_watch"]
    assert a and a[0].isEnabled() and a[0].text() == "Canlı İzle"
    a[0].trigger()
    assert [u for u, _ in rec["watch"]] == [mesh]
    rec["box"]["job"] = None
    m = win.scene.cell_menu(mesh)
    a = [x for x in m.actions() if x.objectName() == "act_watch"]
    assert a and not a[0].isEnabled()


# ------------------------------------------------------------------------------------------ D-4 köprü
def test_bridge_open_cell_tool_status_and_force_stop(win, monkeypatch, tmp_path):
    c, mesh, _eng, rec = mesh_setup(win, monkeypatch, fake_job(tmp_path))
    bridge = McpBridge(win, state_dir=tmp_path / "durum")
    st = bridge.handle("status", {})
    assert [j["cell"] for j in st["cell_jobs"]] == [mesh] and st["cell_jobs"][0]["state"] == "running"
    res = bridge.handle("open_cell_tool", {"cell": mesh, "mode": "watch"})
    assert res["mode"] == "watch" and res["opened"] and res["job"]["tool"] == "polymesher"
    assert bridge.handle("status", {})["open_watchers"] == [mesh]
    with pytest.raises(RemoteOpError) as ei:
        bridge.handle("open_cell_tool", {"cell": mesh, "mode": "edit"})
    assert ei.value.code == "conflict"
    with pytest.raises(RemoteOpError) as ei:
        bridge.handle("open_cell_tool", {"cell": mesh, "mode": "bad"})
    assert ei.value.code == "invalid"
    # iş yok: watch -> not_found; auto -> Düzenle
    rec["box"]["job"] = None
    with pytest.raises(RemoteOpError) as ei:
        bridge.handle("open_cell_tool", {"cell": mesh, "mode": "watch"})
    assert ei.value.code == "not_found"
    geo = c.project.inputs(mesh)[0].uid
    c.set_cell_settings(geo, {"pcad": "boru.pcad"})
    res = bridge.handle("open_cell_tool", {"cell": mesh})
    assert res["mode"] == "edit" and res["pending_update"] is True
    assert c.wait(20000)
    pump(100)
    assert rec["edit"] == [mesh]
    assert bridge.handle("status", {})["cell_jobs"] == []
    # stop_update force
    forced = []
    monkeypatch.setattr(c.updater, "force_stop", lambda: forced.append(1), raising=False)
    _block(c)
    r = bridge.handle("stop_update", {"force": True})
    assert r == {"stopping": True, "force": True} and forced == [1]
    assert c.wait(10000)
    with pytest.raises(RemoteOpError):
        bridge.handle("stop_update", {"force": "evet"})
