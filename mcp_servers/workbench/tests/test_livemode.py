"""Canlı kip: Qt'siz sahte köprü (iş parçacığında ChannelServer.poll_once + remote_ops.execute, bellek içi Project)
ile sunucu araçları; gui_timeout (claimed=False)."""
from __future__ import annotations

import os
import time

import pytest

pytest.importorskip("mcp")

from wbmcp_support import FakeBridge, call, run_client, text_of, write_session_file  # noqa: E402
from workbench_mcp import livemode, wbcore  # noqa: E402


@pytest.fixture
def saved_project(cfg):
    from workbench.core.project import Project
    p = Project()
    p.save(cfg.work_dir / "canli.wbpj")
    return p


def test_live_tools_through_fake_bridge(cfg, saved_project):
    path = str(saved_project.path)
    with FakeBridge(cfg, saved_project) as fb:
        async def body(c):
            ss = (await call(c, "list_sessions")).structured_content
            assert ss["count"] == 1 and ss["sessions"][0]["pid"] == fb.pid
            r = (await call(c, "add_system", {"template_id": "fluid_flow_corrected", "title": "Akış"})).structured_content
            assert r["mode"] == "live" and r["session"] == fb.pid and r["saved"] is False
            assert r["result"]["system"]["letter"] == "A"
            assert r["schematic"] and r["schematic"][0]["cells"].startswith("A1:geometry")
            assert "save_project" in r["hint_tr"]
            # project ile aynı yol -> canlı kip
            r = (await call(c, "connect_cells", {"src": "A1", "dst": "A2", "kind": "auto", "project": path},
                            ok=False))
            assert "[" in text_of(r)                         # zaten bağlı/kural: kodlu Türkçe ileti
            d = (await call(c, "describe_project", {"detail": "brief"})).structured_content
            assert d["mode"] == "live" and d["counts"]["systems"] == 1
            ap = (await call(c, "apply_operations", {"operations": [
                {"action": "add_system", "args": {"template_id": "results", "as": "r"}},
                {"action": "connect", "args": {"src": "A5", "dst": "$r:results"}}]})).structured_content
            assert ap["ok"] and ap["result"]["applied"] == 2 and ap["mode"] == "live"
            g = (await call(c, "gui_command", {"command": "status"})).structured_content
            assert g["result"]["pid"] == fb.pid
            (await call(c, "gui_command", {"command": "log_message", "text": "merhaba"}))
            assert "merhaba" in fb.log
            u = (await call(c, "gui_command", {"command": "undo"}, ok=False))
            assert "[rule]" in text_of(u)
            s = (await call(c, "save_project", {})).structured_content
            assert s["saved"] and s["mode"] == "live"
            return True
        assert run_client(cfg, body)
    # bellek içi proje değişti ve kaydedildi
    from workbench.core.project import Project
    assert len(Project.load(path).systems) == 2


def test_live_update_and_status(cfg, saved_project, monkeypatch):
    monkeypatch.setenv("MTAGWB_FAKE_DELAY", "0.3")
    with FakeBridge(cfg, saved_project) as fb:
        async def body(c):
            await call(c, "add_system", {"template_id": "fluid_flow_corrected"})
            await call(c, "set_cell_settings", {"cell": "A1", "settings": {"pcad": "x.pcad"}})
            u = (await call(c, "update", {"scope": "project"})).structured_content
            assert u["update_id"] == f"live:{fb.pid}:1" and u["mode"] == "live"
            busy = await call(c, "add_system", {"template_id": "geometry"}, ok=False)
            assert "[busy]" in text_of(busy)
            fin = None
            for _ in range(30):
                s = (await call(c, "get_update_status", {"update_id": u["update_id"], "wait_sec": 5})).structured_content
                if s["finished"]:
                    fin = s
                    break
            assert fin and fin["state"] == "done" and fin["ok"], fin
            assert set(fin["cells"].values()) == {"uptodate"}
            # update_id olmadan: hedefin son güncellemesi
            s2 = (await call(c, "get_update_status", {})).structured_content
            assert s2["update_id"] == u["update_id"]
            return True
        assert run_client(cfg, body)


def test_live_cancel(cfg, saved_project, monkeypatch):
    monkeypatch.setenv("MTAGWB_FAKE_DELAY", "3")
    with FakeBridge(cfg, saved_project) as fb:
        async def body(c):
            await call(c, "add_system", {"template_id": "fluid_flow_corrected"})
            await call(c, "set_cell_settings", {"cell": "A1", "settings": {"pcad": "x.pcad"}})
            u = (await call(c, "update", {"scope": "project"})).structured_content
            cz = (await call(c, "cancel_update", {"update_id": u["update_id"]})).structured_content
            assert cz["result"]["stopping"] is True
            s = (await call(c, "get_update_status", {"update_id": u["update_id"], "wait_sec": 10})).structured_content
            assert s["finished"] and s["state"] == "cancelled", s
            return True
        assert run_client(cfg, body)


def test_gui_timeout_not_claimed(make_cfg, saved_project):
    cfg = make_cfg(WB_MCP_GUI_TIMEOUT="1")
    write_session_file(cfg, os.getpid(), str(saved_project.path))       # kayıt var, yoklayan köprü yok

    async def body(c):
        t0 = time.monotonic()
        r = await call(c, "add_system", {"template_id": "geometry"}, ok=False)
        assert time.monotonic() - t0 < 6
        t = text_of(r)
        assert "[gui_timeout]" in t and '"claimed": false' in t
        return True
    assert run_client(cfg, body)
    # istek dosyası geri çekildi
    kanal = cfg.state_dir / "gui" / "kanal" / str(os.getpid()) / "istek"
    assert not list(kanal.glob("*.json"))


def test_wait_idle_helper(cfg, saved_project):
    with FakeBridge(cfg, saved_project) as fb:
        fb.busy = True
        s = wbcore.core().remote_channel.list_sessions(cfg.state_dir)[0]
        st = livemode.wait_idle(cfg, s, 0.5)
        assert st["idle"] is False
        fb.busy = False
        assert livemode.wait_idle(cfg, s, 2)["idle"] is True


def test_gui_command_requires_live(cfg):
    async def body(c):
        r = await call(c, "gui_command", {"command": "status"}, ok=False)
        assert "[no_session]" in text_of(r)
        return True
    assert run_client(cfg, body)


def test_file_write_refused_for_live_project_via_session_mismatch(cfg, saved_project):
    with FakeBridge(cfg, saved_project) as fb:
        other = cfg.work_dir / "baska.wbpj"

        async def body(c):
            r = await call(c, "add_system", {"template_id": "geometry", "session": fb.pid, "project": str(other)},
                           ok=False)
            assert "[conflict]" in text_of(r)
            return True
        assert run_client(cfg, body)
