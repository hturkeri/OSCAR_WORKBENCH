"""Canlı yayın okuyucu araçları (gui_sessions, gui_snapshot, gui_watch): yazıcı workbench.core.live_feed.LiveFeed.

MiHAD penceresi açılmaz; yayın klasörü LiveFeed ile bu süreçten yazılır (pid = bu süreç).
"""
from __future__ import annotations

import os

import pytest

pytest.importorskip("mcp")

from wbmcp_support import call, run_client, text_of  # noqa: E402

from workbench.core import live_feed  # noqa: E402


def _snap(**kw):
    s = {"pencere": "a.wbpj — MiHAD", "proje": "C:/x/a.wbpj", "kirli": False, "mesgul": False, "is": "",
         "sekme": "Proje Şeması", "secim": None, "iletisim": None, "sistemler": {"A": {"baslik": "Ağ"}},
         "baglar": [], "hucreler": {"A2": {"durum": "update"}}, "ayarlar": {"A2": {"maxSize": 2.0}},
         "parametreler": {}, "tasarim_noktalari": {}}
    s.update(kw)
    return s


def test_gui_tools_read_feed(cfg, tmp_path, monkeypatch):
    root = tmp_path / "canli"
    monkeypatch.setenv("MIHAD_CANLI_DIR", str(root))
    feed = live_feed.LiveFeed(root=root)
    feed.publish(_snap())
    feed.message("info", "Proje açıldı")
    feed.publish(_snap(kirli=True, ayarlar={"A2": {"maxSize": 3.0}}, secim={"tur": "cell", "anahtar": "A2"},
                       hucreler={"A2": {"durum": "attention"}}))

    async def body(c):
        ss = (await call(c, "gui_sessions")).structured_content
        assert ss["count"] == 1 and ss["sessions"][0]["pid"] == os.getpid()
        snap = (await call(c, "gui_snapshot")).structured_content
        assert snap["ayarlar"]["A2"]["maxSize"] == 3.0 and snap["kirli"] is True
        assert any("Proje açıldı" in x for x in snap["mesajlar_son"])
        w = (await call(c, "gui_watch", {"since_seq": 0, "wait_sec": 0})).structured_content
        kinds = [e["tur"] for e in w["events"]]
        assert {"oturum_basladi", "mesaj", "ayar", "secim", "hucre_durumu"} <= set(kinds)
        ayar = next(e for e in w["events"] if e["tur"] == "ayar")
        assert ayar["degisen"] == [{"yol": "A2.maxSize", "eski": 2.0, "yeni": 3.0}]
        w2 = (await call(c, "gui_watch", {"since_seq": w["next_seq"], "wait_sec": 0,
                                          "types": ["ayar"]})).structured_content
        assert w2["count"] == 0 and w2["gui_open"] is True
        feed.close()
        w3 = (await call(c, "gui_watch", {"pid": os.getpid(), "since_seq": w["next_seq"], "wait_sec": 0})).structured_content
        assert w3["events"][-1]["tur"] == "oturum_kapandi" and w3["gui_open"] is False
        e = await call(c, "gui_snapshot", {"pid": 1}, ok=False)
        assert "pid 1" in text_of(e)
    run_client(cfg, body)


def test_gui_sessions_empty(cfg, tmp_path, monkeypatch):
    monkeypatch.setenv("MIHAD_CANLI_DIR", str(tmp_path / "bos"))

    async def body(c):
        ss = (await call(c, "gui_sessions")).structured_content
        assert ss["count"] == 0 and "open_workbench" in ss["hint_tr"]
        e = await call(c, "gui_watch", ok=False)
        assert "Açık MiHAD penceresi yok" in text_of(e)
    run_client(cfg, body)
