"""Tam debug raporu (debugreport) ve arayüz canlı yayını (pmgui.live_feed -> canli) testleri.

Debug verileri tests/data/debug/: gerçek polyMesher v33.6 koşularından (Linux derlemesi, `--debug` / `debug on`):
sektor_tamam (ornek/sektor.cfg, geçerli ağ) ve yuz_yok (olmayan yüz numarası, SURFACE başarısız).
"""
from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

import anyio
import pytest

from conftest import MESHER_DIR
from polymesher_mcp import canli, debugreport
from polymesher_mcp.errors import PmMcpError

DATA = Path(__file__).resolve().parent / "data" / "debug"


def _live_feed():
    spec = importlib.util.spec_from_file_location("pm_live_feed_test", MESHER_DIR / "pmgui" / "live_feed.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ------------------------------------------------------------------------------------------------ debugreport
def test_load_and_summary_ok():
    d = debugreport.load(DATA / "sektor_tamam.json")
    s = debugreport.summary(d)
    assert s["durum"] == "bitti" and s["cikis_kodu"] == 0 and s["seviye"] == "full"
    assert s["sonuc"].startswith("RESULT: mesh valid")
    names = [a["ad"] for a in s["asamalar"]]
    assert names[0] == "SURFACE" and "WRITE" in names
    assert s["tepe_bellek_mb"] and s["tepe_bellek_mb"] > 0
    assert s["etiketler"]["STAGE"] >= 20


def test_log_section_filters():
    d = debugreport.load(DATA / "sektor_tamam.json")
    r = debugreport.read_section(d, "log", stage="PLANAR", lines=5)
    assert r["eslesen"] > 0 and len(r["satirlar"]) <= 5
    assert all("PLANAR" in x for x in r["satirlar"])
    r = debugreport.read_section(d, "log", tag="STAGE", lines=500)
    assert all("[STAGE]" in x for x in r["satirlar"]) and r["eslesen"] >= 20
    r = debugreport.read_section(d, "log", grep=r"^RESULT:")
    assert r["eslesen"] == 1
    with pytest.raises(PmMcpError):
        debugreport.read_section(d, "log", grep="(")
    t = debugreport.read_section(d, "timers", lines=3)
    assert len(t["zamanlayicilar_oz_sureye_gore"]) == 3


def test_diagnose_ok_and_failed():
    ok = debugreport.diagnose(debugreport.load(DATA / "sektor_tamam.json"))
    assert ok["bulgular"][0]["oncelik"] >= 2
    bad = debugreport.diagnose(debugreport.load(DATA / "yuz_yok.json"))
    kods = [f["kod"] for f in bad["bulgular"]]
    assert "asama_basarisiz" in kods and "yuz_yok" in kods
    top = bad["bulgular"][0]
    assert top["oncelik"] == 1 and top["asama"] == "SURFACE"
    assert bad["plan"] and any("inspect_geometry" in p for p in bad["plan"])


def test_announced_paths_and_find(tmp_path):
    lines = ["x", "[DEBUG] tam debug raporu acik (seviye full): log=/a/b.log json=/a/b.json", "y"]
    assert debugreport.announced_paths(lines) == {"level": "full", "log": "/a/b.log", "json": "/a/b.json"}
    (tmp_path / "debug").mkdir()
    shutil.copy(DATA / "yuz_yok.json", tmp_path / "debug" / "polyMesher_debug_hacim.json")
    assert debugreport.find_in_dir(tmp_path)[0].name == "polyMesher_debug_hacim.json"


def test_wrong_schema(tmp_path):
    p = tmp_path / "x.json"
    p.write_text(json.dumps({"sema": "baska"}), encoding="utf-8")
    with pytest.raises(PmMcpError):
        debugreport.load(p)


# ------------------------------------------------------------------------------------------------ canlı yayın
def _snap(**kw):
    s = {"gorev": "import", "gorev_durumu": {"import": "todo"}, "mesgul": False, "proje": None, "geometri": None,
         "yuz_sayisi": 0, "secim": [], "ayarlar": {"sizing": {"minSize": 0.5, "maxSize": 3.0}, "zones": []},
         "son_sonuc": None, "son_hata": None}
    s.update(kw)
    return s


def test_live_feed_events_and_reader(tmp_path):
    lf = _live_feed()
    clock = [1000.0]
    feed = lf.LiveFeed(root=str(tmp_path), pid=4242, clock=lambda: clock[0])
    feed.publish(_snap())                                     # temel: olay yok
    feed.publish(_snap(ayarlar={"sizing": {"minSize": 0.25, "maxSize": 3.0}, "zones": [{"name": "inlet"}]}, gorev="surface"))
    feed.console("[STAGE] SURFACE begin\nHATA: bir şey oldu")
    feed.publish(_snap(ayarlar={"sizing": {"minSize": 0.25, "maxSize": 3.0}, "zones": [{"name": "inlet"}]}, gorev="surface",
                       mesgul=True, is_={"etiket": "Yüzey"}))
    feed.publish(_snap(ayarlar={"sizing": {"minSize": 0.25, "maxSize": 3.0}, "zones": [{"name": "inlet"}]}, gorev="surface",
                       son_sonuc="RESULT: mesh valid", son_ok=True,
                       debug_raporu={"log": "/w/debug/a.log", "json": "/w/debug/a.json"}))
    folder = tmp_path / "4242"
    evs, last = canli.read_events(folder, 0)
    kinds = [e["tur"] for e in evs]
    assert kinds[0] == "oturum_basladi"
    assert "ayar" in kinds and "gorev" in kinds and "konsol" in kinds and "is_basladi" in kinds and "is_bitti" in kinds
    ayar = next(e for e in evs if e["tur"] == "ayar")
    paths = {c["yol"]: (c["eski"], c["yeni"]) for c in ayar["degisen"]}
    assert paths["sizing.minSize"] == (0.5, 0.25) and "zones" in paths
    kons = next(e for e in evs if e["tur"] == "konsol")
    assert kons["onemli"] == ["HATA: bir şey oldu"]
    bit = next(e for e in evs if e["tur"] == "is_bitti")
    assert bit["debug_raporu"]["json"] == "/w/debug/a.json"
    assert last == evs[-1]["seq"]
    # since_seq ve tür süzgeci
    evs2, last2 = canli.read_events(folder, last)
    assert evs2 == [] and last2 == last
    only, _ = canli.read_events(folder, 0, types=["ayar"])
    assert [e["tur"] for e in only] == ["ayar"]
    assert all(isinstance(canli.describe(e), str) for e in evs)
    assert "sizing.minSize" in canli.describe(ayar)
    snap = canli.snapshot(folder)
    assert snap["gorev"] == "surface" and snap["sema"] == canli.SCHEMA
    assert canli.console_tail(folder)[-1] == "HATA: bir şey oldu"
    feed.close()
    evs3, _ = canli.read_events(folder, last)
    assert [e["tur"] for e in evs3] == ["oturum_kapandi"]


def test_sessions_lists_only_live(tmp_path, monkeypatch):
    lf = _live_feed()
    import os
    feed = lf.LiveFeed(root=str(tmp_path), pid=os.getpid())
    feed.publish(_snap())
    dead = lf.LiveFeed(root=str(tmp_path), pid=99999999)
    dead.close()
    ss = canli.sessions(tmp_path)
    assert [s["pid"] for s in ss] == [os.getpid()]
    assert {s["pid"] for s in canli.sessions(tmp_path, include_closed=True)} == {os.getpid(), 99999999}
    assert canli.pick(None, tmp_path)["pid"] == os.getpid()
    with pytest.raises(LookupError):
        canli.pick(None, tmp_path / "yok")


def test_cli_follower_prints(tmp_path, capsys):
    lf = _live_feed()
    import os
    feed = lf.LiveFeed(root=str(tmp_path), pid=os.getpid())
    feed.publish(_snap())
    feed.publish(_snap(gorev="layers"))
    assert canli.main(["--kok", str(tmp_path), "--pid", str(os.getpid())]) == 0
    out = capsys.readouterr().out
    assert "görev import -> layers" in out


# ------------------------------------------------------------------------------------------------ MCP araçları
def test_tools_debug_and_live(make_cfg, tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    from mcp import Client
    from polymesher_mcp.server import build_server
    import os
    lf = _live_feed()
    root = tmp_path / "canli"
    monkeypatch.setenv("PM_CANLI_DIR", str(root))
    cfg = make_cfg()
    case = cfg.work_dir / "vaka" / "debug"
    case.mkdir(parents=True)
    shutil.copy(DATA / "yuz_yok.json", case / "polyMesher_debug_hacim.json")
    shutil.copy(DATA / "yuz_yok.log", case / "polyMesher_debug_hacim.log")
    feed = lf.LiveFeed(root=str(root), pid=os.getpid())
    feed.publish(_snap())
    feed.publish(_snap(gorev="volume"))

    async def body():
        async with Client(build_server(cfg)) as c:
            names = {t.name for t in (await c.list_tools()).tools}
            assert {"read_debug_report", "diagnose_debug", "gui_sessions", "gui_snapshot", "gui_watch"} <= names
            r = await c.call_tool("diagnose_debug", {"case_dir": str(cfg.work_dir / "vaka")})
            assert not r.is_error, r.content
            assert r.structured_content["bulgular"][0]["asama"] == "SURFACE"
            r = await c.call_tool("read_debug_report", {"path": str(case / "polyMesher_debug_hacim.log"), "section": "errors"})
            assert not r.is_error and r.structured_content["adet"] >= 1
            r = await c.call_tool("read_debug_report", {"case_dir": str(cfg.work_dir / "vaka"), "path": "x"})
            assert r.is_error
            r = await c.call_tool("gui_sessions", {})
            assert r.structured_content["count"] == 1
            r = await c.call_tool("gui_snapshot", {})
            assert r.structured_content["gorev"] == "volume"
            seq = r.structured_content["seq"]
            r = await c.call_tool("gui_watch", {"since_seq": 0, "wait_sec": 0})
            assert any(e["tur"] == "gorev" for e in r.structured_content["events"])
            feed.publish(_snap(gorev="layers"))
            r = await c.call_tool("gui_watch", {"since_seq": seq, "wait_sec": 2})
            assert [e["tur"] for e in r.structured_content["events"]] == ["gorev"]
            assert r.structured_content["next_seq"] > seq
            p = await c.get_prompt("plan_from_debug", {"source": "job_id=x"})
            assert "diagnose_debug" in p.messages[0].content.text
    anyio.run(body)
