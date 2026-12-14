"""MitCad canlı bağlantısı (mitcad_live) ve Geometri (MitCad) hücresinin edit_poll akışı: MitCad'de açılan başka bir
tasarım hücre belgesine alınır, içe aktarılmış (kaydedilmemiş) tasarım hücre klasörüne kaydettirilir. Sahte MitCad
dinleyicisi (keşif kaydı + kimlik doğrulama + satır satır JSON-RPC) ile."""
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_engines_common import make_cell, make_ctx, settings  # noqa: E402

from workbench.engines import geometry_mitcad as gm  # noqa: E402
from workbench.engines import mitcad_live as ml  # noqa: E402
from workbench.engines.geometry_mitcad import MitCadEngine  # noqa: E402

DOC = {"format": "mitcad", "version": 2, "units": {"length": "mm", "angle": "deg"},
       "parameters": [{"name": "genislik", "expression": "60 mm", "unit": "mm", "value": 60.0}], "features": []}


class FakeMitCad:
    """MitCad'in yerel MCP dinleyicisi gibi davranan küçük sunucu."""

    def __init__(self, discovery: Path, folders: list[str], pid: int = 4242, token: str = "t0k3n"):
        self.docs: list[dict] = []
        self.folders = folders
        self.calls: list[tuple] = []
        self.token = token
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(4)
        self.port = self.srv.getsockname()[1]
        discovery.mkdir(parents=True, exist_ok=True)
        (discovery / "inst1.json").write_text(json.dumps(
            {"protocol": 1, "host": "127.0.0.1", "instance": "inst1", "pid": pid, "port": self.port, "token": token}))
        self._stop = False
        threading.Thread(target=self._serve, daemon=True).start()

    def close(self):
        self._stop = True
        self.srv.close()

    def _serve(self):
        while not self._stop:
            try:
                conn, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._client, args=(conn,), daemon=True).start()

    def _client(self, conn):
        f = conn.makefile("rwb")
        auth = json.loads(f.readline())
        ok = auth.get("mitcadAuth") == self.token
        f.write(json.dumps({"authenticated": ok}).encode() + b"\n")
        f.flush()
        if not ok:
            conn.close()
            return
        for line in f:
            msg = json.loads(line)
            if "id" not in msg:
                continue
            if msg["method"] == "initialize":
                result = {"protocolVersion": "2025-11-25", "capabilities": {"tools": {}},
                          "serverInfo": {"name": "mitcad", "version": "0"}}
            elif msg["method"] == "tools/call":
                result = self._tool(msg["params"]["name"], msg["params"].get("arguments") or {})
            else:
                f.write(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601,
                                                                                 "message": "Unknown"}}).encode() + b"\n")
                f.flush()
                continue
            # araya bir bildirim karışsın (istemci atlamalı)
            f.write(b'{"jsonrpc":"2.0","method":"notifications/resources/updated","params":{}}\n')
            f.write(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}).encode() + b"\n")
            f.flush()

    def _tool(self, name, args):
        self.calls.append((name, args))
        if name == "document_list":
            value = {"documents": self.docs, "folders": self.folders}
        elif name == "document_save":
            doc = next(d for d in self.docs if d["document"] == args["document"])
            p = Path(args["path"])
            if p.exists() and not args.get("overwrite"):
                return {"content": [{"type": "text", "text": '{"error":"exists"}'}],
                        "structuredContent": {"error": "exists"}, "isError": True}
            p.write_text(json.dumps(doc["_content"]))
            doc["path"] = str(p)
            doc["state"] = {"modified": False}
            value = {"document": doc["document"], "path": str(p), "saved": True}
        else:
            return {"content": [], "structuredContent": {"error": "unknown tool"}, "isError": True}
        clean = json.loads(json.dumps(value, default=str))
        for d in clean.get("documents", []):
            d.pop("_content", None)
        return {"content": [{"type": "text", "text": json.dumps(clean)}], "structuredContent": clean, "isError": False}


@pytest.fixture
def cell(tmp_path, monkeypatch):
    disc = tmp_path / "disc"
    monkeypatch.setenv("MITCAD_MCP_DISCOVERY_DIR", str(disc))
    monkeypatch.setattr(gm, "LIVE_PERIOD", 0.0)
    d = tmp_path / "hucre"
    d.mkdir()
    doc = d / gm.DOC_NAME
    doc.write_text(json.dumps(DOC), encoding="utf-8")
    c = make_cell(engine_id="mitcad", settings={"mitcad": str(doc)})
    ctx = make_ctx(c, d, tool_settings=settings(mitcad_dir=str(tmp_path / "yok")))
    eng = MitCadEngine()
    # edit() yerine: düzenleme başlarken yazılan damga (pid yanlış: klasörle bulunmalı)
    gm.write_json_atomic(eng.stamp_path(ctx), {"doc": str(doc), "stamp": gm.file_stamp(doc),
                                               "sha": gm.json_content_sha256(doc), "pid": 1})
    srv = FakeMitCad(disc, [str(d)])
    yield eng, ctx, doc, srv
    eng.end_edit(ctx)
    srv.close()


def _settle(p: Path):
    os.utime(p, (time.time() - 5, time.time() - 5))


def test_client_lists_documents_and_rejects_bad_token(tmp_path, monkeypatch):
    disc = tmp_path / "disc"
    srv = FakeMitCad(disc, ["C:/x"], pid=77)
    try:
        c = ml.connect_instance(77, directory=disc)
        assert c is not None
        srv.docs.append({"document": "live-1", "path": None, "name": "Untitled", "active": True, "state": {}})
        docs, folders = c.documents()
        assert docs[0]["document"] == "live-1" and folders == ["C:/x"]
        with pytest.raises(ml.LiveError):
            c.call("nope")
        c.close()
        rec = dict(ml.records(disc)[0], token="yanlis")
        with pytest.raises(ml.LiveError):
            ml.LiveClient(rec).connect()
        assert ml.connect_instance(78, directory=disc) is None           # pid tutmuyor, klasör verilmedi
    finally:
        srv.close()


def test_opened_design_is_copied_into_cell_and_followed(cell, tmp_path):
    eng, ctx, doc, srv = cell
    other = tmp_path / "baska" / "kanat.mitcad"
    other.parent.mkdir()
    content = dict(DOC, parameters=[dict(DOC["parameters"][0], value=99.0, expression="99 mm")])
    other.write_text(json.dumps(content))
    _settle(other)
    srv.docs[:] = [{"document": "live-1", "path": str(doc), "name": doc.name, "active": False, "state": {}},
                   {"document": "live-2", "path": str(other), "name": other.name, "active": True, "state": {}}]
    msgs = eng.edit_poll(ctx)
    assert any("kanat.mitcad hücre belgesine alındı" in m for _l, m in msgs)
    assert json.loads(doc.read_text())["parameters"][0]["value"] == 99.0
    assert list(doc.parent.glob("geometri_*.mitcad.bak"))                 # eski belge saklandı
    _settle(doc)
    assert eng.edit_changed(ctx)                                          # olağan kayıt akışı devralır
    new = eng.collect_edit(ctx)
    assert new["param_values"]["genislik"] == 99.0
    assert eng.edit_poll(ctx) == []                                       # aynı içerik yeniden kopyalanmaz
    # kullanıcı kanat.mitcad'i MitCad'de değiştirip kaydeder -> yeniden alınır
    content["parameters"][0]["value"] = 120.0
    other.write_text(json.dumps(content))
    _settle(other)
    msgs = eng.edit_poll(ctx)
    assert any("kaydedildi, hücre belgesine alındı" in m for _l, m in msgs)
    assert json.loads(doc.read_text())["parameters"][0]["value"] == 120.0
    assert not [c for c in srv.calls if c[0] == "document_save"]


def test_cell_document_active_is_left_alone(cell):
    eng, ctx, doc, srv = cell
    srv.docs[:] = [{"document": "live-1", "path": str(doc), "name": doc.name, "active": True,
                    "state": {"modified": True}}]
    before = doc.read_text()
    assert eng.edit_poll(ctx) == []
    assert doc.read_text() == before


def test_untitled_import_is_saved_into_cell_folder(cell):
    eng, ctx, doc, srv = cell
    imported = dict(DOC, parameters=[], features=[{"uid": "F1", "type": "base"}])
    srv.docs[:] = [{"document": "live-3", "path": None, "name": "kanat.step", "active": True,
                    "state": {"modified": True}, "_content": imported}]
    msgs = eng.edit_poll(ctx)
    saves = [c for c in srv.calls if c[0] == "document_save"]
    assert saves and Path(saves[0][1]["path"]) == doc.parent / "kanat.mitcad" and saves[0][1]["overwrite"]
    assert any("içe aktarılan tasarım kaydedildi" in m for _l, m in msgs)
    # yeni dosya henüz "oturmadı": bir sonraki turda hücre belgesine alınır
    _settle(doc.parent / "kanat.mitcad")
    eng.edit_poll(ctx)
    assert json.loads(doc.read_text())["features"] == [{"uid": "F1", "type": "base"}]


def test_unmodified_untitled_design_is_not_saved(cell):
    eng, ctx, doc, srv = cell
    srv.docs[:] = [{"document": "live-4", "path": None, "name": "Untitled", "active": True, "state": {}}]
    assert eng.edit_poll(ctx) == []
    assert not [c for c in srv.calls if c[0] == "document_save"]


def test_cell_document_with_unsaved_changes_is_not_overwritten(cell, tmp_path):
    eng, ctx, doc, srv = cell
    other = tmp_path / "b.mitcad"
    other.write_text(json.dumps(dict(DOC, features=[{"uid": "F9"}])))
    _settle(other)
    srv.docs[:] = [{"document": "live-1", "path": str(doc), "name": doc.name, "active": False,
                    "state": {"modified": True}},
                   {"document": "live-2", "path": str(other), "name": other.name, "active": True, "state": {}}]
    before = doc.read_text()
    msgs = eng.edit_poll(ctx)
    assert doc.read_text() == before and any("kaydedilmemiş" in m for _l, m in msgs)
    assert eng.edit_poll(ctx) == []                                       # uyarı bir kez


def test_no_mitcad_window_is_quiet(tmp_path, monkeypatch):
    monkeypatch.setenv("MITCAD_MCP_DISCOVERY_DIR", str(tmp_path / "bos"))
    monkeypatch.setattr(gm, "LIVE_PERIOD", 0.0)
    d = tmp_path / "h"
    d.mkdir()
    doc = d / gm.DOC_NAME
    doc.write_text(json.dumps(DOC))
    ctx = make_ctx(make_cell(engine_id="mitcad", settings={"mitcad": str(doc)}), d,
                   tool_settings=settings(mitcad_dir=str(tmp_path)))
    eng = MitCadEngine()
    gm.write_json_atomic(eng.stamp_path(ctx), {"doc": str(doc), "stamp": gm.file_stamp(doc), "sha": "x"})
    assert eng.edit_poll(ctx) == []
    eng.end_edit(ctx)


def test_untitled_name():
    assert gm.untitled_name("kanat.step") == "kanat.mitcad"
    assert gm.untitled_name("geometri") == "geometri_mitcad.mitcad"
    assert gm.untitled_name("") == "tasarim.mitcad"
