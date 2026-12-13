"""MiHAD CFD (FoamStudio) penceresinin canlı MCP dinleyicisi (mihad-canli / polyMesher canlı MCP mimarisi).

Pencere açılınca 127.0.0.1'de port işletim sisteminden alınarak dinlenir; kullanıcıya özel keşif kaydı
(``foamstudio.core.live_catalog.discovery_dir``) yazılır. Bağlantı ilk satırda ``{"mihadCfdAuth": jeton}`` ile kimlik
doğrular, sonra satır başına bir MCP JSON-RPC iletisi alınır / verilir. Araçlar Qt ana iş parçacığında çalışır:
değişiklikler pencerede anında görünür.

Canlı yayın (``LiveFeed``): 1 sn'de bir pencerenin anlık görüntüsü alınır, öncekiyle farkı olay olarak bellekte ve
``%LOCALAPPDATA%\\MiHAD\\CFD\\canli\\<pid>\\`` altında (oturum.json, durum.json, olaylar.jsonl) tutulur. Kullanıcının
arayüzde değiştirdiği her model alanı ``ayar`` olayı olur (yol eski -> yeni).

``--no-mcp`` ya da ``MIHAD_CFD_NO_MCP=1`` dinleyiciyi kapatır; ``MIHAD_CFD_CANLI=0`` yayının dosyaya yazılmasını kapatır.
"""
from __future__ import annotations

import base64
import collections
import dataclasses
import hmac
import importlib.util
import json
import os
import secrets
import sys
import time
import traceback
import uuid
from pathlib import Path

from PySide6 import QtCore, QtGui, QtNetwork, QtWidgets
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from ..core import live_catalog as cat

MAX_CLIENTS = 8
MAX_WAITING = 4
AUTH_TIMEOUT_MS = 5000
AUTH_MAX_BYTES = 4096
DEFER_TICK_MS = 50
FEED_TICK_MS = 1000
FORBIDDEN = {"exit", "file > exit"}
UNDO_DEPTH = 50
_STD_BUTTONS = {
    "ok": "Ok", "tamam": "Ok", "cancel": "Cancel", "iptal": "Cancel", "yes": "Yes", "evet": "Yes", "no": "No",
    "hayır": "No", "hayir": "No", "save": "Save", "kaydet": "Save", "discard": "Discard", "apply": "Apply",
    "uygula": "Apply", "close": "Close", "kapat": "Close", "reset": "Reset", "abort": "Abort", "retry": "Retry",
    "ignore": "Ignore",
}
_COLOR_LEVEL = {"#b00020": "error", "#9a5b00": "warning"}


class LiveError(Exception):
    pass


def disabled() -> bool:
    return "--no-mcp" in sys.argv or os.environ.get("MIHAD_CFD_NO_MCP", "") in ("1", "true", "on")


def _norm(s) -> str:
    return " ".join(str(s or "").replace("&", "").replace("…", "").replace("...", "").split()).casefold()


def active_dialog():
    """Açık modal iletişim kutusu (yoksa görünen modal üst düzey QDialog)."""
    w = QApplication.activeModalWidget()
    if w is not None:
        return w
    for tl in QApplication.topLevelWidgets():
        if isinstance(tl, QtWidgets.QDialog) and tl.isVisible() and tl.isModal():
            return tl
    return None


def open_dialogs() -> list:
    """Görünen tüm iletişim kutuları (modal olmayan Contours / FGM Display ... dahil)."""
    out = []
    d = active_dialog()
    if d is not None:
        out.append(d)
    for tl in QApplication.topLevelWidgets():
        if isinstance(tl, QtWidgets.QDialog) and tl.isVisible() and tl not in out:
            out.append(tl)
    return out


def _load_modelref():
    """Yol tabanlı kurulum düzenleyicisi (OSCAR MCP ile aynı: mcp_servers/oscar/oscar_mcp/modelref.py)."""
    here = Path(__file__).resolve()
    env = os.environ.get("MIHAD_CFD_MODELREF")
    cands = [Path(env)] if env else []
    for up in here.parents:
        cands.append(up / "mcp_servers" / "oscar" / "oscar_mcp" / "modelref.py")
    for p in cands:
        if p.is_file():
            spec = importlib.util.spec_from_file_location("_mihad_cfd_modelref", p)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            return m
    return None


def flatten(d, prefix: str = "", out: dict | None = None) -> dict:
    """Model sözlüğünü yol -> değer düzlemine indirir (liste ögeleri adlarıyla: boundaries[inlet].vel_mag)."""
    out = {} if out is None else out
    if isinstance(d, dict):
        for k, v in d.items():
            flatten(v, f"{prefix}.{k}" if prefix else str(k), out)
    elif isinstance(d, list) and d and all(isinstance(x, dict) and "name" in x for x in d):
        for x in d:
            flatten(x, f"{prefix}[{x['name']}]", out)
    else:
        out[prefix] = d
    return out


# ====================================================================== canlı yayın
class LiveFeed:
    """Olay halkası (bellek) + isteğe bağlı dosya yayını."""

    def __init__(self, write_files: bool = True):
        self.seq = 0
        self.events: collections.deque = collections.deque(maxlen=5000)
        self.dir = None
        self.ok = False
        if write_files and os.environ.get("MIHAD_CFD_CANLI", "1") not in ("0", "false", "off"):
            try:
                self.dir = cat.feed_root() / str(os.getpid())
                self.dir.mkdir(parents=True, exist_ok=True)
                (self.dir / "oturum.json").write_text(json.dumps(
                    {"pid": os.getpid(), "app": "MiHAD CFD", "schema": "MiHAD.CFD.canli/1",
                     "started": time.strftime("%Y-%m-%d %H:%M:%S")}), encoding="utf-8")
                self.ok = True
            except OSError:
                self.dir = None

    def emit(self, typ: str, **data) -> dict:
        self.seq += 1
        ev = {"seq": self.seq, "t": time.strftime("%H:%M:%S"), "tur": typ, **data}
        self.events.append(ev)
        if self.ok:
            try:
                with open(self.dir / "olaylar.jsonl", "a", encoding="utf-8") as f:
                    f.write(json.dumps(ev, ensure_ascii=False, default=str) + "\n")
            except OSError:
                pass
        return ev

    def state(self, st: dict) -> None:
        if self.ok:
            try:
                tmp = self.dir / "durum.json.tmp"
                tmp.write_text(json.dumps(st, ensure_ascii=False, default=str), encoding="utf-8")
                os.replace(tmp, self.dir / "durum.json")
            except OSError:
                pass

    def since(self, seq: int, types=None, mx: int = 100):
        evs = [e for e in self.events if e["seq"] > seq and (not types or e["tur"] in types)]
        evs = evs[:mx]
        last = evs[-1]["seq"] if evs else max(seq, 0) if not types else self.seq
        if not evs:
            last = self.seq if self.seq > seq else seq
        return evs, last

    def close(self) -> None:
        if self.ok:
            import shutil
            shutil.rmtree(self.dir, ignore_errors=True)


def describe(ev: dict) -> str:
    t = ev.get("tur")
    if t == "ayar":
        return f"{ev.get('yol')}: {ev.get('eski')!r} -> {ev.get('yeni')!r}"
    if t == "mesaj":
        return f"[{ev.get('seviye')}] {ev.get('metin')}"
    if t == "iletisim":
        return f"iletişim kutusu {'açıldı' if ev.get('acik') else 'kapandı'}: {ev.get('baslik')}"
    return f"{t}: " + json.dumps({k: v for k, v in ev.items() if k not in ("seq", "t", "tur")}, ensure_ascii=False,
                                 default=str)[:300]


# ====================================================================== bağlantı
class Deferred:
    def __init__(self, ready, result, wait_s: float):
        self.ready, self.result = ready, result
        self.deadline = time.monotonic() + max(0.0, float(wait_s))


class _Client(QtCore.QObject):
    def __init__(self, server: "LiveServer", sock):
        super().__init__(server)
        self.server, self.sock = server, sock
        self.buf = b""
        self.authed = False
        self.client_name = ""
        sock.readyRead.connect(self._read)
        sock.disconnected.connect(self._gone)
        self.auth_timer = QTimer(self)
        self.auth_timer.setSingleShot(True)
        self.auth_timer.setInterval(AUTH_TIMEOUT_MS)
        self.auth_timer.timeout.connect(self.close)
        self.auth_timer.start()

    def send(self, obj: dict) -> None:
        try:
            if self.sock.state() == QtNetwork.QAbstractSocket.SocketState.ConnectedState:
                self.sock.write((json.dumps(obj, ensure_ascii=False, default=str) + "\n").encode("utf-8"))
                self.sock.flush()
        except RuntimeError:
            pass

    def close(self) -> None:
        try:
            self.sock.disconnectFromHost()
        except RuntimeError:
            pass

    def _gone(self) -> None:
        self.server._drop(self)

    def _read(self) -> None:
        self.buf += bytes(self.sock.readAll().data())
        if not self.authed and len(self.buf) > AUTH_MAX_BYTES and b"\n" not in self.buf:
            self.close()
            return
        while b"\n" in self.buf:
            line, self.buf = self.buf.split(b"\n", 1)
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line.decode("utf-8"))
            except Exception:  # noqa: BLE001
                if not self.authed:
                    self.close()
                    return
                self.send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
                continue
            if not self.authed:
                self._auth(msg)
                if not self.authed:
                    return
                continue
            self.server.handle(self, msg)

    def _auth(self, msg) -> None:
        tok = str((msg or {}).get(cat.AUTH_KEY) or "") if isinstance(msg, dict) else ""
        H = QtCore.QCryptographicHash
        a = H.hash(tok.encode(), H.Algorithm.Sha256)
        b = H.hash(self.server.token.encode(), H.Algorithm.Sha256)
        if not hmac.compare_digest(bytes(a.data()), bytes(b.data())):
            self.send({"authenticated": False, "error": "bad token"})
            self.close()
            return
        if self.server.n_authed() >= MAX_CLIENTS:
            self.send({"authenticated": False, "error": "too many clients"})
            self.close()
            return
        self.authed = True
        self.auth_timer.stop()
        self.client_name = str(msg.get("client") or "")
        self.send({"authenticated": True, "instance": self.server.instance, "pid": os.getpid()})
        self.server._write_record()


# ====================================================================== sunucu
class LiveServer(QtCore.QObject):
    """FoamStudio ana penceresine bağlı MCP dinleyicisi + canlı yayın."""

    def __init__(self, window, listen: bool = True, write_feed: bool = True):
        super().__init__(window)
        self.win = window
        self.token = secrets.token_hex(32)
        self.instance = uuid.uuid4().hex[:12]
        self.activated_ms = int(time.time() * 1000)
        self.clients: list[_Client] = []
        self.deferred: list[tuple] = []
        self.undo_stack: list[tuple[str, str]] = []      # (açıklama, model json)
        self.redo_stack: list[tuple[str, str]] = []
        self.console_ring: collections.deque = collections.deque(maxlen=4000)
        self.last_error = None
        self.tools = cat.all_tools()
        self.tool_names = {t["name"] for t in self.tools}
        self.modelref = _load_modelref()
        self.feed = LiveFeed(write_feed)
        self._prev: dict | None = None
        self._prev_flat: dict | None = None
        self._hook_console()
        self.port = 0
        self.record_path = None
        self._record_sig = None
        self.srv = None
        self.defer_timer = QTimer(self)
        self.defer_timer.setInterval(DEFER_TICK_MS)
        self.defer_timer.timeout.connect(self._tick_deferred)
        self.defer_timer.start()
        self.feed_timer = QTimer(self)
        self.feed_timer.setInterval(FEED_TICK_MS)
        self.feed_timer.timeout.connect(self.tick)
        self.feed_timer.start()
        window.installEventFilter(self)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.stop)
        if listen:
            self.srv = QtNetwork.QTcpServer(self)
            self.srv.newConnection.connect(self._accept)
            if not self.srv.listen(QtNetwork.QHostAddress(QtNetwork.QHostAddress.SpecialAddress.LocalHost), 0):
                raise RuntimeError("MCP dinleyicisi açılamadı: " + self.srv.errorString())
            self.port = int(self.srv.serverPort())
            self.record_path = cat.discovery_dir() / f"{self.instance}.json"
            self._write_record(force=True)
            self.rec_timer = QTimer(self)
            self.rec_timer.setInterval(1000)
            self.rec_timer.timeout.connect(self._write_record)
            self.rec_timer.start()
            self._cleanup_stale()
            self.win.console.write(f"Live MCP listener (mihad-cfd-canli) on 127.0.0.1:{self.port}, "
                                   f"instance {self.instance}.", "#2f5f8f")
        self.tick()

    # ---------------------------------------------------------------- konsol kancası
    def _hook_console(self) -> None:
        con = self.win.console
        orig = con.write

        def write(text, color=None, _orig=orig):
            lvl = _COLOR_LEVEL.get(str(color or "").lower(), "info")
            ts = time.strftime("%H:%M:%S")
            for ln in str(text).splitlines() or [""]:
                self.console_ring.append(f"{ts} [{lvl}] {ln}")
            if lvl == "error":
                self.last_error = str(text)[:2000]
            try:
                self.feed.emit("hata" if lvl == "error" else "mesaj", seviye=lvl, metin=str(text)[:2000])
            except Exception:  # noqa: BLE001
                pass
            return _orig(text, color)
        con.write = write                       # error() / warn() write'ı çağırır

    # ---------------------------------------------------------------- keşif kaydı
    def _record(self) -> dict:
        w = self.win
        try:
            title = w.windowTitle()
        except RuntimeError:
            title = ""
        return {"instance": self.instance, "pid": os.getpid(), "host": "127.0.0.1", "port": self.port,
                "token": self.token, "activated_ms": self.activated_ms, "title": title,
                "case": str(w.case_dir) if w.case_dir else "", "dirty": bool(w.dirty),
                "busy": bool(w.runner.busy), "clients": [c.client_name for c in self.clients if c.authed],
                "app": "MiHAD CFD", "protocol": cat.PROTOCOL_VERSION}

    def _write_record(self, force: bool = False) -> None:
        if self.record_path is None:
            return
        try:
            rec = self._record()
        except RuntimeError:
            return
        sig = json.dumps({k: v for k, v in rec.items() if k != "token"}, sort_keys=True)
        if not force and sig == self._record_sig:
            return
        d = self.record_path.parent
        try:
            d.mkdir(parents=True, exist_ok=True)
            try:
                os.chmod(d, 0o700)
            except OSError:
                pass
            tmp = d / (self.record_path.name + ".tmp")
            fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(rec, f)
            os.replace(tmp, self.record_path)
            self._record_sig = sig
        except OSError:
            pass

    def _cleanup_stale(self) -> None:
        for r in cat.read_records():
            try:
                if r.get("instance") != self.instance and not cat.pid_alive(int(r.get("pid") or 0)):
                    os.remove(r["_path"])
            except Exception:  # noqa: BLE001
                pass

    def stop(self) -> None:
        for t in ("defer_timer", "feed_timer", "rec_timer"):
            try:
                getattr(self, t).stop()
            except (AttributeError, RuntimeError):
                pass
        for c in list(self.clients):
            c.close()
        if self.srv is not None:
            self.srv.close()
        if self.record_path is not None:
            try:
                os.remove(self.record_path)
            except OSError:
                pass
        self.feed.close()

    def eventFilter(self, obj, ev):
        if obj is self.win and ev.type() == QtCore.QEvent.Type.WindowActivate:
            self.activated_ms = int(time.time() * 1000)
            self._write_record()
        return False

    def n_authed(self) -> int:
        return sum(1 for c in self.clients if c.authed)

    def _accept(self) -> None:
        while self.srv.hasPendingConnections():
            s = self.srv.nextPendingConnection()
            waiting = [c for c in self.clients if not c.authed]
            if len(waiting) >= MAX_WAITING:
                waiting[0].close()
            self.clients.append(_Client(self, s))

    def _drop(self, c) -> None:
        if c in self.clients:
            self.clients.remove(c)
            self.deferred = [d for d in self.deferred if d[0] is not c]
            self._write_record()

    # ---------------------------------------------------------------- MCP
    @staticmethod
    def _text(obj, is_error: bool = False) -> dict:
        r = {"content": [{"type": "text", "text": obj if isinstance(obj, str) else
                          json.dumps(obj, ensure_ascii=False, indent=1, default=str)}]}
        if is_error:
            r["isError"] = True
        return r

    def initialize_result(self) -> dict:
        return {"protocolVersion": cat.PROTOCOL_VERSION, "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": cat.SERVER_NAME, "version": cat.SERVER_VERSION},
                "instructions": cat.INSTRUCTIONS}

    def handle(self, client, msg: dict) -> None:
        if not isinstance(msg, dict):
            return
        mid, method = msg.get("id"), msg.get("method")
        if method is None or mid is None:
            return
        try:
            if method == "initialize":
                res = self.initialize_result()
            elif method == "ping":
                res = {}
            elif method == "tools/list":
                res = {"tools": self.tools}
            elif method == "resources/list":
                res = {"resources": []}
            elif method == "resources/templates/list":
                res = {"resourceTemplates": []}
            elif method == "prompts/list":
                res = {"prompts": []}
            elif method == "tools/call":
                p = msg.get("params") or {}
                out = self.call(p.get("name"), p.get("arguments") or {})
                if isinstance(out, Deferred):
                    self.deferred.append((client, mid, out))
                    self._tick_deferred()
                    return
                res = out
            else:
                client.send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"no method {method}"}})
                return
            client.send({"jsonrpc": "2.0", "id": mid, "result": res})
        except Exception as exc:  # noqa: BLE001
            client.send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": f"{exc}",
                                                                 "data": traceback.format_exc()[-1500:]}})

    def call(self, name: str, args: dict):
        if name not in self.tool_names:
            return self._text(f"bilinmeyen araç: {name}", True)
        if not isinstance(args, dict):
            return self._text("argümanlar bir nesne olmalı", True)
        try:
            out = getattr(self, "t_" + name)(**args)
            if name not in ("ui_state", "ui_log", "ui_screenshot", "ui_watch", "controls_list", "widgets_list",
                            "case_get", "settings_catalog", "settings_get", "job_wait", "solver_log"):
                self.feed.emit("mcp", arac=name)
            if isinstance(out, Deferred):
                return out
            return out if isinstance(out, dict) and "content" in out else self._text(out)
        except LiveError as exc:
            return self._text(str(exc), True)
        except TypeError as exc:
            if "argument" in str(exc):
                return self._text(f"argüman hatası: {exc}", True)
            return self._text(f"{type(exc).__name__}: {exc}", True)
        except Exception as exc:  # noqa: BLE001
            return self._text(f"{type(exc).__name__}: {exc}", True)

    def _tick_deferred(self) -> None:
        if not self.deferred:
            return
        now = time.monotonic()
        keep = []
        for client, mid, d in self.deferred:
            try:
                done = d.ready() or now >= d.deadline
            except Exception:  # noqa: BLE001
                done = True
            if not done:
                keep.append((client, mid, d))
                continue
            try:
                out = d.result()
                res = out if isinstance(out, dict) and "content" in out else self._text(out)
            except Exception as exc:  # noqa: BLE001
                res = self._text(f"{type(exc).__name__}: {exc}", True)
            client.send({"jsonrpc": "2.0", "id": mid, "result": res})
        self.deferred = keep

    # ================================================================ anlık görüntü / yayın
    def _page_key(self) -> str | None:
        cur = self.win.pages_stack.currentWidget()
        for k, p in self.win.pages.items():
            if p is cur:
                return k
        return None

    def _init_status(self) -> str:
        pg = self.win.pages.get("initialization")
        lab = getattr(pg, "init_status", None)
        return lab.text() if lab is not None and lab.isVisible() or (lab is not None and lab.text()) else ""

    def _job(self) -> dict:
        r = self.win.runner
        out = {"busy": bool(r.busy), "solver_running": bool(self.win.solver_running)}
        cur = getattr(r, "current", None)
        if cur is not None:
            out["app"] = getattr(cur, "app", None) or getattr(cur, "program", None)
        if getattr(r, "det_job", None) is not None:
            out["detached"] = True
        out["queue"] = len(getattr(r, "queue", []) or [])
        out["pause"] = self.win._pause_state if self.win.solver_running else None
        return out

    def snapshot(self) -> dict:
        w = self.win
        d = active_dialog()
        return {"case": str(w.case_dir) if w.case_dir else None, "dirty": bool(w.dirty), "title": w.windowTitle(),
                "page": self._page_key(), "ribbon_tab": w.ribbon.tabs.tabText(w.ribbon.tabs.currentIndex()),
                "graphics_tab": w.gtabs.tabText(w.gtabs.currentIndex()),
                "dialog": d.windowTitle() if d is not None else None, "job": self._job(),
                "init_status": self._init_status(), "iteration": getattr(w.model, "iteration_count", 0)}

    def tick(self) -> None:
        """Anlık görüntüyü öncekiyle karşılaştırıp olay yayar (1 sn'de bir ve ui_watch çağrılarında)."""
        try:
            s = self.snapshot()
            flat = flatten(dataclasses.asdict(self.win.model))
        except RuntimeError:
            return
        p = self._prev
        f = self.feed
        if p is not None:
            if s["case"] != p["case"]:
                f.emit("vaka", klasor=s["case"])
            elif self._prev_flat is not None:
                keys = set(flat) | set(self._prev_flat)
                n = 0
                for k in sorted(keys):
                    a, b = self._prev_flat.get(k, "<yok>"), flat.get(k, "<yok>")
                    if a != b:
                        n += 1
                        if n <= 200:
                            f.emit("ayar", yol=k, eski=a, yeni=b)
            if s["dirty"] != p["dirty"]:
                f.emit("kirli" if s["dirty"] else "kaydedildi", kirli=s["dirty"])
            if s["page"] != p["page"]:
                f.emit("sayfa", sayfa=s["page"])
            if s["ribbon_tab"] != p["ribbon_tab"] or s["graphics_tab"] != p["graphics_tab"]:
                f.emit("sekme", serit=s["ribbon_tab"], grafik=s["graphics_tab"])
            if s["dialog"] != p["dialog"]:
                if p["dialog"]:
                    f.emit("iletisim", acik=False, baslik=p["dialog"])
                if s["dialog"]:
                    f.emit("iletisim", acik=True, baslik=s["dialog"])
            if s["job"]["busy"] != p["job"]["busy"]:
                f.emit("is_basladi" if s["job"]["busy"] else "is_bitti", **s["job"])
            if s["job"]["solver_running"] != p["job"]["solver_running"]:
                f.emit("cozucu", calisiyor=s["job"]["solver_running"])
            if s["init_status"] != p["init_status"] and s["init_status"]:
                f.emit("baslatma", durum=s["init_status"])
        self._prev, self._prev_flat = s, flat
        f.state(dict(s, seq=f.seq))

    # ================================================================ widget yardımcıları
    def _root(self, root: str | None):
        w = self.win
        r = (root or "window").strip()
        if r == "window":
            return w
        if r == "dialog":
            d = active_dialog() or (open_dialogs() or [None])[0]
            if d is None:
                raise LiveError("Açık iletişim kutusu yok")
            return d
        if r == "page":
            return w.pages_stack.currentWidget()
        if r == "console":
            return w.console
        if r == "ribbon":
            return w.ribbon
        if r == "outline":
            return w.outline
        found = self._find_widget(r, None)
        if found is None:
            raise LiveError(f"'{r}' adlı arayüz öğesi bulunamadı")
        return found

    def _all_roots(self) -> list:
        roots = list(open_dialogs())
        if self.win not in roots:
            roots.append(self.win)
        for tl in QApplication.topLevelWidgets():
            if tl.isVisible() and tl not in roots:
                roots.append(tl)
        return roots

    @staticmethod
    def _editable(wd) -> bool:
        W = QtWidgets
        return isinstance(wd, (W.QLineEdit, W.QAbstractSpinBox, W.QComboBox, W.QPlainTextEdit, W.QTextEdit,
                               W.QAbstractSlider, W.QTableWidget, W.QTreeWidget, W.QListWidget)) or \
            (isinstance(wd, W.QAbstractButton) and wd.isCheckable())

    @staticmethod
    def _internal(wd) -> bool:
        p = wd.parentWidget()
        while p is not None:
            if isinstance(p, (QtWidgets.QAbstractSpinBox, QtWidgets.QComboBox)):
                return True
            if isinstance(p, QtWidgets.QAbstractItemView) and not isinstance(wd, QtWidgets.QAbstractItemView):
                return True
            p = p.parentWidget()
        return False

    def _synthetic_names(self, root) -> dict:
        """objectName'i olmayan alanlara kök içinde kalıcı sıralı ad: '#QLineEdit:3'."""
        out, counts = {}, {}
        for wd in root.findChildren(QtWidgets.QWidget):
            if not self._editable(wd) or self._internal(wd):
                continue
            cls = type(wd).__name__
            counts[cls] = counts.get(cls, 0) + 1
            name = wd.objectName()
            out[id(wd)] = name if name and name not in ("TaskPage", "Console") else f"#{cls}:{counts[cls]}"
        return out

    def _find_widget(self, name: str, root):
        roots = [root] if root is not None else self._all_roots()
        for r in roots:
            if r.objectName() == name:
                return r
            if name.startswith("#"):
                names = self._synthetic_names(r)
                for wd in r.findChildren(QtWidgets.QWidget):
                    if names.get(id(wd)) == name:
                        return wd
                continue
            w = r.findChild(QtWidgets.QWidget, name)
            if w is not None:
                return w
        return None

    @staticmethod
    def _label_of(wd) -> str:
        p = wd.parentWidget()
        while p is not None:
            lay = p.layout()
            if isinstance(lay, QtWidgets.QFormLayout):
                lab = lay.labelForField(wd)
                if lab is None:
                    q = wd.parentWidget()
                    while q is not None and q is not p:
                        lab = lay.labelForField(q)
                        if lab is not None:
                            break
                        q = q.parentWidget()
                if lab is not None and hasattr(lab, "text"):
                    return lab.text()
                break
            if isinstance(lay, QtWidgets.QGridLayout):
                idx = lay.indexOf(wd)
                if idx >= 0:
                    r, c, _rs, _cs = lay.getItemPosition(idx)
                    if c > 0:
                        it = lay.itemAtPosition(r, c - 1)
                        if it is not None and isinstance(it.widget(), QtWidgets.QLabel):
                            return it.widget().text()
            p = p.parentWidget()
        if isinstance(wd, QtWidgets.QAbstractButton):
            return wd.text()
        gb = wd.parentWidget()
        while gb is not None and not isinstance(gb, QtWidgets.QGroupBox):
            gb = gb.parentWidget()
        base = wd.accessibleName() or wd.toolTip()[:120] or getattr(wd, "placeholderText", lambda: "")()
        return base or (f"[{gb.title()}]" if gb is not None else "")

    def _widget_info(self, wd, name: str) -> dict:
        W = QtWidgets
        d = {"object_name": name, "class": type(wd).__name__, "label": self._label_of(wd).replace("&", ""),
             "enabled": wd.isEnabled(), "visible": wd.isVisible()}
        if isinstance(wd, W.QLineEdit):
            d.update(value=wd.text(), read_only=wd.isReadOnly())
        elif isinstance(wd, (W.QSpinBox, W.QDoubleSpinBox)):
            d.update(value=wd.value(), min=wd.minimum(), max=wd.maximum())
            if wd.suffix():
                d["suffix"] = wd.suffix()
        elif isinstance(wd, W.QAbstractSpinBox):
            d.update(value=wd.text())
        elif isinstance(wd, W.QComboBox):
            d.update(value=wd.currentText(), index=wd.currentIndex(), editable=wd.isEditable(),
                     options=[wd.itemText(i) for i in range(min(wd.count(), 100))])
        elif isinstance(wd, (W.QPlainTextEdit, W.QTextEdit)):
            d.update(value=wd.toPlainText()[-4000:], read_only=wd.isReadOnly())
        elif isinstance(wd, W.QAbstractSlider):
            d.update(value=wd.value(), min=wd.minimum(), max=wd.maximum())
        elif isinstance(wd, W.QAbstractButton):
            d.update(value=wd.isChecked(), text=wd.text().replace("&", ""))
        elif isinstance(wd, W.QTableWidget):
            heads = [(wd.horizontalHeaderItem(c).text() if wd.horizontalHeaderItem(c) else str(c))
                     for c in range(wd.columnCount())]
            rows = []
            for r in range(min(wd.rowCount(), 200)):
                row = []
                for c in range(wd.columnCount()):
                    cw = wd.cellWidget(r, c)
                    if cw is not None:
                        row.append(self._widget_info(cw, "").get("value") if self._editable(cw) else None)
                    else:
                        it = wd.item(r, c)
                        row.append(it.text() if it is not None else "")
                rows.append(row)
            d.update(columns=heads, rows=rows, n_rows=wd.rowCount())
        elif isinstance(wd, W.QTreeWidget):
            items = []

            def walk(it, depth):
                if len(items) >= 300:
                    return
                items.append({"depth": depth, "cols": [it.text(c) for c in range(wd.columnCount())],
                              "key": it.data(0, QtCore.Qt.ItemDataRole.UserRole)})
                for i in range(it.childCount()):
                    walk(it.child(i), depth + 1)
            for i in range(wd.topLevelItemCount()):
                walk(wd.topLevelItem(i), 0)
            d.update(items=items)
        elif isinstance(wd, W.QListWidget):
            d.update(items=[wd.item(i).text() for i in range(min(wd.count(), 300))], current=wd.currentRow())
        return d

    def _set_widget(self, wd, value, row=None, col=None) -> dict:
        W = QtWidgets
        if not wd.isEnabled():
            raise LiveError(f"'{wd.objectName() or type(wd).__name__}' şu an pasif")
        if isinstance(wd, W.QTableWidget):
            if row is None or col is None:
                raise LiveError("tablo için row ve col verin")
            if not (0 <= row < wd.rowCount() and 0 <= col < wd.columnCount()):
                raise LiveError(f"tablo sınırı dışında: {row},{col}")
            cw = wd.cellWidget(row, col)
            if cw is not None:
                return self._set_widget(cw, value)
            it = wd.item(row, col)
            if it is None:
                it = W.QTableWidgetItem("")
                wd.setItem(row, col, it)
            if not (it.flags() & QtCore.Qt.ItemFlag.ItemIsEditable):
                raise LiveError("tablo hücresi düzenlenemez")
            it.setText(str(value))
            return {"row": row, "col": col, "value": it.text()}
        if isinstance(wd, W.QLineEdit):
            if wd.isReadOnly():
                raise LiveError("alan salt okunur")
            wd.setText("" if value is None else str(value))
            wd.editingFinished.emit()
            return {"value": wd.text()}
        if isinstance(wd, W.QSpinBox):
            wd.setValue(int(round(float(value))))
            wd.editingFinished.emit()
            return {"value": wd.value()}
        if isinstance(wd, W.QDoubleSpinBox):
            wd.setValue(float(value))
            wd.editingFinished.emit()
            return {"value": wd.value()}
        if isinstance(wd, W.QAbstractSpinBox):
            le = wd.findChild(W.QLineEdit)
            if le is not None:
                le.setText(str(value))
            wd.editingFinished.emit()
            return {"value": wd.text()}
        if isinstance(wd, W.QComboBox):
            if isinstance(value, int) and not isinstance(value, bool):
                if not 0 <= value < wd.count():
                    raise LiveError(f"liste sırası dışında: {value} (öge sayısı {wd.count()})")
                wd.setCurrentIndex(value)
            else:
                i = wd.findText(str(value))
                if i < 0:
                    for k in range(wd.count()):
                        if _norm(wd.itemText(k)) == _norm(value) or str(wd.itemData(k)) == str(value):
                            i = k
                            break
                if i >= 0:
                    wd.setCurrentIndex(i)
                elif wd.isEditable():
                    wd.setCurrentText(str(value))
                else:
                    raise LiveError(f"'{value}' listede yok: {[wd.itemText(k) for k in range(wd.count())]}")
            try:
                wd.activated.emit(wd.currentIndex())
            except Exception:  # noqa: BLE001
                pass
            return {"value": wd.currentText(), "index": wd.currentIndex()}
        if isinstance(wd, (W.QPlainTextEdit, W.QTextEdit)):
            if wd.isReadOnly():
                raise LiveError("alan salt okunur")
            wd.setPlainText("" if value is None else str(value))
            return {"value": wd.toPlainText()[:4000]}
        if isinstance(wd, W.QAbstractSlider):
            wd.setValue(int(round(float(value))))
            return {"value": wd.value()}
        if isinstance(wd, W.QAbstractButton) and wd.isCheckable():
            want = value if isinstance(value, bool) else str(value).strip().lower() in ("1", "true", "evet", "on",
                                                                                          "yes")
            if wd.isChecked() != want:
                wd.click()
            return {"value": wd.isChecked()}
        if isinstance(wd, W.QListWidget):
            if isinstance(value, int):
                wd.setCurrentRow(value)
            else:
                items = wd.findItems(str(value), QtCore.Qt.MatchFlag.MatchExactly)
                if not items:
                    raise LiveError(f"'{value}' listede yok")
                wd.setCurrentItem(items[0])
            return {"current": wd.currentRow()}
        raise LiveError(f"{type(wd).__name__} türü değiştirilemiyor")

    def _widgets(self, root, editable_only=True, max_items=300) -> list[dict]:
        names = self._synthetic_names(root)
        out = []
        for wd in root.findChildren(QtWidgets.QWidget):
            if len(out) >= max_items:
                break
            if self._internal(wd):
                continue
            if editable_only and not self._editable(wd):
                continue
            if not editable_only and not (self._editable(wd) or isinstance(wd, (QtWidgets.QLabel,
                                                                                 QtWidgets.QPushButton))):
                continue
            name = names.get(id(wd)) or wd.objectName() or f"#{type(wd).__name__}"
            if isinstance(wd, QtWidgets.QLabel):
                if not wd.text().strip() or not wd.isVisible():
                    continue
                out.append({"object_name": name, "class": "QLabel", "text": wd.text()[:300]})
                continue
            if isinstance(wd, QtWidgets.QPushButton) and not wd.isCheckable():
                out.append({"object_name": name, "class": "QPushButton", "text": wd.text().replace("&", ""),
                            "enabled": wd.isEnabled(), "visible": wd.isVisible()})
                continue
            out.append(self._widget_info(wd, name))
        return out

    def _dialog_state(self, d=None, fields: bool = True) -> dict | None:
        d = d if d is not None else (active_dialog() or (open_dialogs() or [None])[0])
        if d is None:
            return None
        W = QtWidgets
        out = {"title": d.windowTitle(), "class": type(d).__name__, "object_name": d.objectName(),
               "modal": bool(d.isModal())}
        if isinstance(d, W.QMessageBox):
            out["text"] = d.text()
            if d.informativeText():
                out["informative_text"] = d.informativeText()
            if d.detailedText():
                out["detailed_text"] = d.detailedText()[:3000]
        if isinstance(d, W.QFileDialog):
            out["file_dialog"] = {"directory": d.directory().absolutePath(), "name_filters": d.nameFilters()}
            out["hint_tr"] = "Yolu fileNameEdit alanına yazıp press(button='Open' / 'Choose' / 'Save') ile yanıtlayın."
        out["labels"] = [lb.text()[:300] for lb in d.findChildren(W.QLabel) if lb.isVisible() and lb.text().strip()][:30]
        out["buttons"] = [{"text": b.text().replace("&", ""), "object_name": b.objectName(), "enabled": b.isEnabled()}
                          for b in d.findChildren(W.QAbstractButton)
                          if b.isVisible() and not b.isCheckable() and b.text().strip()]
        if fields:
            out["fields"] = self._widgets(d, True, 200)
        return out

    def _dialog_button(self, d, button: str):
        W = QtWidgets
        h = _norm(button)
        std = _STD_BUTTONS.get(h.replace(" ", "_")) or _STD_BUTTONS.get(h.replace(" ", ""))
        if std:
            if isinstance(d, W.QMessageBox):
                b = d.button(getattr(W.QMessageBox.StandardButton, std))
                if b is not None:
                    return b
            for bb in d.findChildren(W.QDialogButtonBox):
                b = bb.button(getattr(W.QDialogButtonBox.StandardButton, std))
                if b is not None and b.isVisible():
                    return b
        cands = []
        for b in d.findChildren(W.QAbstractButton):
            if b.isCheckable() or not b.isVisible():
                continue
            if b.objectName() == button or _norm(b.text()) == h:
                cands.append((2, b))
            elif len(h) > 2 and h in _norm(b.text()):
                cands.append((1, b))
        if not cands:
            return None
        cands.sort(key=lambda x: -x[0])
        return cands[0][1]

    # ---------------------------------------------------------------- düğmeler
    def _menu_actions(self, menu, path=""):
        out = []
        for a in menu.actions():
            if a.isSeparator():
                continue
            text = a.text().replace("&", "")
            p = f"{path} > {text}" if path else text
            if a.menu() is not None:
                out.extend(self._menu_actions(a.menu(), p))
                continue
            out.append((p, a))
        return out

    def _ribbon_buttons(self):
        out = []
        rb = self.win.ribbon
        for tab, page in rb.pages.items():
            for gname, g in page.groups.items():
                for text, b in g.buttons.items():
                    out.append((f"{tab} > {gname} > {text}", b))
        return out

    def _scope_items(self, scope: str):
        w = self.win
        if scope == "ribbon":
            return self._ribbon_buttons()
        if scope == "file_menu":
            return self._menu_actions(w.file_menu, "File")
        root = self._root(scope if scope != "window" else "window")
        items = []
        for b in root.findChildren(QtWidgets.QAbstractButton):
            if isinstance(b, (QtWidgets.QCheckBox, QtWidgets.QRadioButton)):
                continue
            label = b.text().replace("&", "") or b.toolTip() or b.accessibleName() or b.objectName()
            if not label or not b.isVisible():
                continue
            items.append((label, b))
        return items

    @staticmethod
    def _control_info(path, obj) -> dict:
        d = {"path": path, "object_name": obj.objectName(), "text": obj.text().replace("&", ""),
             "enabled": obj.isEnabled()}
        if obj.isCheckable():
            d["checked"] = obj.isChecked()
        if isinstance(obj, QtGui.QAction) and not obj.shortcut().isEmpty():
            d["shortcut"] = obj.shortcut().toString()
        tip = obj.toolTip() if hasattr(obj, "toolTip") else ""
        if tip and tip != obj.text():
            d["tooltip"] = tip[:200]
        return d

    @staticmethod
    def _resolve_control(items, target: str):
        h = _norm(target)
        exact, loose = [], []
        for path, obj in items:
            texts = {_norm(path), _norm(obj.text())}
            if target in (obj.objectName(), path) or h in texts:
                exact.append((path, obj))
            elif len(h) > 3 and any(h in t for t in texts):
                loose.append((path, obj))
        found = exact or loose
        return found[0] if found else None

    def _console_tail(self, n: int) -> list[str]:
        return list(self.console_ring)[-n:] if n > 0 else []

    def _brief(self, lines: int = 10) -> dict:
        w = self.win
        return {"dirty": bool(w.dirty), "job": self._job(), "page": self._page_key(),
                "dialog": self._dialog_state(fields=False), "init_status": self._init_status(),
                "console_tail": self._console_tail(lines), "feed_seq": self.feed.seq}

    def _soon(self, fn) -> None:
        """fn'i olay döngüsünün sonraki turunda çalıştırır. QTimer.singleShot(0, ...) bir modal exec() iç döngüsünde
        (ör. Initialize'ın soru kutusu açıkken) teslim edilmeyebiliyor; kendi zamanlayıcı nesnesi her döngüde çalışır."""
        t = QTimer(self)
        t.setSingleShot(True)

        def run():
            try:
                fn()
            finally:
                t.deleteLater()
        t.timeout.connect(run)
        t.start(0)

    def _run_later(self, fn, wait_ms: int, ready=None, extra: dict | None = None) -> Deferred:
        """fn'i olay döngüsünde çalıştırır (modal iletişim kutusu açsa da araç yanıt verir)."""
        n0 = len(self.console_ring)
        state = {"fired": False, "error": None}
        self.last_error = None

        def fire():
            state["fired"] = True            # fn modal bir exec() içinde kalabilir: başladı say
            try:
                fn()
            except Exception as exc:  # noqa: BLE001
                state["error"] = f"{type(exc).__name__}: {exc}"
        self._soon(fire)

        def result():
            self.tick()
            ring = list(self.console_ring)
            out = dict(extra or {})
            out.update(self._brief(0))
            out["console_new"] = ring[n0:][-80:] if len(ring) >= n0 else ring[-40:]
            if state["error"]:
                out["error"] = state["error"]
            elif self.last_error:
                out["error"] = self.last_error
            if out.get("dialog"):
                out["hint_tr"] = "İletişim kutusu açık: ui_dialog(action='state' | 'press', button=...) ile yanıtlayın."
            return out
        rd = (lambda: state["fired"] and (ready() if ready is not None else active_dialog() is not None))
        return Deferred(rd, result, max(0, int(wait_ms)) / 1000.0)

    def _idle_ready(self):
        """İş bitti mi: runner boşta ve iletişim kutusu yok, art arda 0.6 sn (zincirleme işler arası boşluk)."""
        st = {"since": None}

        def ready():
            w = self.win
            if active_dialog() is not None:
                return True
            idle = not w.runner.busy and not w.solver_running
            if not idle:
                st["since"] = None
                return False
            if st["since"] is None:
                st["since"] = time.monotonic()
            return time.monotonic() - st["since"] >= 0.6
        return ready

    # ---------------------------------------------------------------- model
    def _mr(self):
        if self.modelref is None:
            raise LiveError("modelref bulunamadı (mcp_servers/oscar/oscar_mcp/modelref.py); MIHAD_CFD_MODELREF ile "
                            "yolunu verin")
        return self.modelref

    def _model_mod(self):
        from ..core import model as M
        return M

    def _push_undo(self, what: str) -> None:
        self.undo_stack.append((what, self.win.model.to_json()))
        del self.undo_stack[:-UNDO_DEPTH]
        self.redo_stack.clear()

    def _restore(self, js: str) -> None:
        from ..core.model import CaseModel
        self.win.model = CaseModel.from_dict(json.loads(js))
        self._after_model_change()

    def _after_model_change(self) -> None:
        w = self.win
        w.set_dirty()
        w.refresh_all()
        self.tick()

    def _require_free(self, what: str) -> None:
        d = active_dialog()
        if d is not None:
            raise LiveError(f"{what}: iletişim kutusu açık ('{d.windowTitle()}'); önce ui_dialog ile kapatın")

    # ================================================================ araçlar: gözlem
    def t_ui_state(self, lines: int = 30):
        w = self.win
        lines = max(0, min(int(lines), 200))
        mi = w.mesh_info
        out = {"instance": self.instance, "window_title": w.windowTitle(),
               "case": str(w.case_dir) if w.case_dir else None, "dirty": bool(w.dirty),
               "mesh": ({"cells": mi.n_cells, "faces": mi.n_faces, "points": mi.n_points, "patches": len(mi.patches),
                         "cell_zones": mi.cell_zones, "is_2d": mi.is_2d} if mi else None),
               "foam": (w.inst.describe() if w.inst else None), "job": self._job(),
               "page": self._page_key(), "ribbon_tab": w.ribbon.tabs.tabText(w.ribbon.tabs.currentIndex()),
               "graphics_tab": w.gtabs.tabText(w.gtabs.currentIndex()),
               "dialog": self._dialog_state(fields=False),
               "open_dialogs": [d.windowTitle() for d in open_dialogs()],
               "init_status": self._init_status(), "iteration_count": w.model.iteration_count,
               "undo_depth": len(self.undo_stack), "redo_depth": len(self.redo_stack),
               "last_error": self.last_error, "feed_seq": self.feed.seq,
               "feed_dir": str(self.feed.dir) if self.feed.ok else None,
               "status_bar": [w.sb_solver.text(), w.sb_foam.text(), w.sb_case.text()],
               "console_tail": self._console_tail(lines)}
        if w.case_dir:
            try:
                wr = w.writer()
                out["solver_app"] = wr.solver
                out["latest_time"] = wr.latest_time_dir()
                out["processor_dirs"] = len(list(Path(w.case_dir).glob("processor[0-9]*")))
            except Exception as exc:  # noqa: BLE001
                out["writer_error"] = str(exc)
        return out

    def t_ui_log(self, lines: int = 100, level: str | None = None, grep: str | None = None, raw: bool = False):
        n = max(0, min(int(lines), 400))
        if raw:
            rows = self.win.console.text.toPlainText().splitlines()
        else:
            rows = list(self.console_ring)
            if level:
                rows = [r for r in rows if f"[{level}]" in r]
        if grep:
            g = grep.casefold()
            rows = [r for r in rows if g in r.casefold()]
        return {"lines": rows[-n:] if n else [], "total": len(rows)}

    def t_ui_screenshot(self, target: str = "window", object_name: str | None = None, max_size: int = 1400,
                        format: str = "jpeg"):
        w = self.win
        m = {"window": w, "graphics": w.graphics, "page": w.pages_stack, "console": w.console, "ribbon": w.ribbon,
             "outline": w.outline, "residuals": w.residual_plot, "tab": w.gtabs.currentWidget()}
        if target in m:
            wd = m[target]
            if target == "residuals":
                w.gtabs.setCurrentWidget(w.residual_plot)
        elif target == "dialog":
            wd = active_dialog() or (open_dialogs() or [None])[0]
            if wd is None:
                raise LiveError("Açık iletişim kutusu yok")
        elif target == "widget":
            if not object_name:
                raise LiveError("target=widget için object_name verin")
            wd = self._find_widget(object_name, None)
            if wd is None:
                raise LiveError(f"'{object_name}' bulunamadı")
        else:
            raise LiveError(f"bilinmeyen target: {target}")
        QApplication.processEvents()
        img = wd.grab().toImage()
        if img.isNull():
            raise LiveError("görüntü alınamadı")
        mx = max(64, min(int(max_size), 2560))
        if max(img.width(), img.height()) > mx:
            img = img.scaled(mx, mx, QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                             QtCore.Qt.TransformationMode.SmoothTransformation)
        ba = QtCore.QByteArray()
        buf = QtCore.QBuffer(ba)
        buf.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
        fmt = "JPG" if format == "jpeg" else "PNG"
        img.save(buf, fmt, 88 if fmt == "JPG" else -1)
        return {"content": [{"type": "image", "data": base64.b64encode(bytes(ba.data())).decode("ascii"),
                             "mimeType": "image/jpeg" if fmt == "JPG" else "image/png"},
                            {"type": "text", "text": json.dumps({"target": target, "width": img.width(),
                                                                 "height": img.height()})}]}

    def t_ui_watch(self, since_seq: int = 0, wait_sec: float = 20.0, types: list | None = None,
                   max_events: int = 100):
        since = max(0, int(since_seq))
        mx = max(1, min(int(max_events), 500))
        tps = list(types) if types else None
        bad = [t for t in (tps or []) if t not in cat.EVENT_TYPES]
        if bad:
            raise LiveError(f"bilinmeyen olay türü: {bad}; türler: {cat.EVENT_TYPES}")
        self.tick()

        def ready():
            return bool(self.feed.since(since, tps, mx)[0])

        def result():
            self.tick()
            evs, last = self.feed.since(since, tps, mx)
            return {"events": evs, "count": len(evs), "next_seq": last, "ozet": [describe(e) for e in evs][-60:],
                    "hint_tr": f"Sonraki değişiklikler için ui_watch(since_seq={last})."}
        return Deferred(ready, result, max(0.0, min(float(wait_sec), 50.0)))

    # ================================================================ görünüm
    def t_ui_open(self, page: str | None = None, ribbon_tab: str | None = None, graphics_tab: str | None = None):
        w = self.win
        done = {}
        if page:
            if page not in w.pages:
                raise LiveError(f"bilinmeyen sayfa: {page}; sayfalar: {list(w.pages)}")
            w.show_page(page)
            done["page"] = page
        if ribbon_tab:
            names = [w.ribbon.tabs.tabText(i) for i in range(w.ribbon.tabs.count())]
            hit = [i for i, n in enumerate(names) if _norm(n) == _norm(ribbon_tab)]
            if not hit:
                raise LiveError(f"bilinmeyen şerit sekmesi: {ribbon_tab}; sekmeler: {names}")
            w.ribbon.tabs.setCurrentIndex(hit[0])
            done["ribbon_tab"] = names[hit[0]]
        if graphics_tab:
            names = [w.gtabs.tabText(i) for i in range(w.gtabs.count())]
            hit = [i for i, n in enumerate(names) if _norm(n) == _norm(graphics_tab)]
            if not hit:
                raise LiveError(f"bilinmeyen grafik sekmesi: {graphics_tab}; sekmeler: {names}")
            w.gtabs.setCurrentIndex(hit[0])
            done["graphics_tab"] = names[hit[0]]
        if not done:
            raise LiveError("page, ribbon_tab ya da graphics_tab verin")
        self.tick()
        return done

    def _outline_keys(self) -> list[dict]:
        tree = self.win.outline.findChild(QtWidgets.QTreeWidget)
        out = []
        if tree is None:
            return out

        def walk(it, depth):
            out.append({"key": it.data(0, QtCore.Qt.ItemDataRole.UserRole), "text": it.text(0), "depth": depth})
            for i in range(it.childCount()):
                walk(it.child(i), depth + 1)
        for i in range(tree.topLevelItemCount()):
            walk(tree.topLevelItem(i), 0)
        return out

    def t_outline_open(self, key: str | None = None, edit: bool = False, wait_ms: int = 500):
        if not key:
            return {"items": self._outline_keys()}
        self._require_free("outline_open")
        w = self.win
        fn = (lambda: w._outline_double(key)) if edit else (lambda: w._outline_clicked(key))
        return self._run_later(fn, wait_ms, extra={"key": key, "edit": edit})

    # ================================================================ düğmeler / alanlar
    def t_controls_list(self, scope: str = "ribbon"):
        if scope == "outline":
            return {"scope": scope, "items": self._outline_keys()}
        items = self._scope_items(scope)
        return {"scope": scope, "count": len(items), "controls": [self._control_info(p, o) for p, o in items]}

    def t_control_click(self, target: str, scope: str = "ribbon", wait_ms: int = 500):
        items = self._scope_items(scope)
        hit = self._resolve_control(items, target)
        if hit is None:
            raise LiveError(f"'{target}' bulunamadı ({scope}); controls_list(scope='{scope}') ile bakın")
        path, obj = hit
        if _norm(obj.text()) in FORBIDDEN or _norm(path) in FORBIDDEN:
            raise LiveError("Çıkış MCP'den yapılamaz")
        if not obj.isEnabled():
            raise LiveError(f"'{path}' şu an pasif")
        if isinstance(obj, QtWidgets.QToolButton) and obj.menu() is not None:
            return {"path": path, "menu": [p for p, _ in self._menu_actions(obj.menu(), path)],
                    "hint_tr": "Bu düğme bir menü açar: öğeyi tam yoluyla tıklayın (scope='file_menu' ya da yol)."}

        def fire():
            if isinstance(obj, QtGui.QAction):
                obj.trigger()
            else:
                obj.click()
        return self._run_later(fire, wait_ms, extra={"clicked": path})

    def t_ui_dialog(self, action: str = "state", fields: dict | None = None, button: str | None = None,
                    wait_ms: int = 300):
        d = active_dialog() or (open_dialogs() or [None])[0]
        if d is None:
            raise LiveError("Açık iletişim kutusu yok")
        if action == "state":
            return self._dialog_state(d)
        applied = {}
        for name, val in (fields or {}).items():
            wd = self._find_widget(name, d)
            if wd is None:
                raise LiveError(f"iletişim kutusunda '{name}' alanı yok")
            applied[name] = self._set_widget(wd, val)
        if action == "set":
            return {"applied": applied, "dialog": self._dialog_state(d, fields=False)}
        if not button:
            raise LiveError("press için button verin")
        b = self._dialog_button(d, button)
        if b is None:
            raise LiveError(f"'{button}' düğmesi yok; düğmeler: "
                            f"{[x['text'] for x in self._dialog_state(d, False)['buttons']]}")
        title = d.windowTitle()

        def press():
            # Düğme sarmalayıcısı olay döngüsü turları arasında geçersizleşebilir (PySide6, yığında kurulan
            # QMessageBox.question): basılacak düğme o anda yeniden bulunur.
            d2 = active_dialog() or (open_dialogs() or [None])[0]
            b2 = self._dialog_button(d2, button) if d2 is not None else None
            if b2 is None:
                raise LiveError(f"'{button}' düğmesi artık yok")
            b2.click()
        return self._run_later(press, wait_ms, ready=lambda: active_dialog() is None or
                               active_dialog().windowTitle() != title,
                               extra={"pressed": b.text().replace("&", ""), "dialog_title": title,
                                      "applied": applied})

    def t_widgets_list(self, root: str = "page", editable_only: bool = True, max_items: int = 300):
        r = self._root(root)
        return {"root": root, "widgets": self._widgets(r, editable_only, max(1, min(int(max_items), 1000)))}

    def t_widget_set(self, object_name: str, value=None, row: int | None = None, col: int | None = None,
                     root: str = "page"):
        r = self._root(root)
        wd = self._find_widget(object_name, r) or self._find_widget(object_name, None)
        if wd is None:
            raise LiveError(f"'{object_name}' bulunamadı (widgets_list ile bakın)")
        out = self._set_widget(wd, value, row, col)
        QApplication.processEvents()
        self.tick()
        out["dirty"] = bool(self.win.dirty)
        return out

    def t_ui_type(self, text: str | None = None, key: str | None = None, object_name: str | None = None):
        wd = self._find_widget(object_name, None) if object_name else QApplication.focusWidget()
        if wd is None:
            raise LiveError("odakta alan yok (object_name verin)")
        from PySide6.QtTest import QTest
        if text:
            QTest.keyClicks(wd, text)
        if key:
            seq = QtGui.QKeySequence(key)
            if seq.count() == 0:
                raise LiveError(f"tuş anlaşılmadı: {key}")
            kc = seq[0]
            QTest.keyClick(wd, kc.key(), kc.keyboardModifiers())
        QApplication.processEvents()
        return {"widget": wd.objectName() or type(wd).__name__}

    # ================================================================ vaka / ayarlar
    def t_case_get(self, full: bool = False):
        w = self.win
        m = w.model
        if full:
            return dataclasses.asdict(m)
        bcs = []
        for b in m.boundaries:
            d = {"name": b.name, "type": b.zone_type, "mesh_type": b.mesh_type}
            for k in ("vel_mag", "vel_spec", "mass_flow", "gauge_pressure", "temperature", "mixture_fraction",
                      "progress", "turb_spec"):
                if hasattr(b, k):
                    d[k] = getattr(b, k)
            bcs.append(d)
        out = {"case": str(w.case_dir) if w.case_dir else None, "title": m.title, "dirty": bool(w.dirty),
               "general": dataclasses.asdict(m.general),
               "models": {"energy": m.models.energy, "viscous": m.models.viscous.model,
                          "species": getattr(m.models, "species", None), "fgm_on": bool(m.models.fgm_on),
                          "dpm": getattr(getattr(m.models, "dpm", None), "enabled", None)},
               "materials": [x.name for x in m.materials],
               "cell_zones": [{"name": z.name, "material": z.material} for z in m.cell_zones],
               "boundaries": bcs, "init": dataclasses.asdict(m.init), "run": dataclasses.asdict(m.run),
               "iteration_count": m.iteration_count, "last_solver": m.last_solver, "managed": m.managed}
        if w.case_dir:
            try:
                wr = w.writer()
                cd = Path(w.case_dir)
                out["solver_app"] = wr.solver
                out["latest_time"] = wr.latest_time_dir()
                out["initialized"] = wr.latest_time_dir() is not None
                out["processor_dirs"] = sorted(p.name for p in cd.glob("processor[0-9]*"))[:64]
                out["time_dirs"] = sorted((p.name for p in cd.iterdir() if p.is_dir() and
                                           p.name.replace(".", "", 1).replace("e-", "", 1).isdigit()),
                                          key=lambda s: float(s))[-20:]
            except Exception as exc:  # noqa: BLE001
                out["writer_error"] = str(exc)
        return out

    def t_settings_catalog(self, section: str | None = None):
        mr = self._mr()
        M = self._model_mod()
        try:
            from ..core import materials as mats
            db = getattr(mats, "FLUIDS", None)
        except Exception:  # noqa: BLE001
            db = None
        ref = mr.reference(M, section, db)
        if section and not ref:
            raise LiveError(f"Bölüm yok: {section}. Bölümler: {list(mr.SECTIONS)}")
        return {"sections": dict(mr.SECTION_TR), "reference": ref,
                "syntax_tr": "yol: general.time, models.viscous.model, boundaries[inlet].vel_mag, "
                             "models.dpm.injections[inj1].mass_flow"}

    def t_settings_get(self, section: str | None = None):
        mr = self._mr()
        try:
            return {"section": section or "(tümü)", "value": mr.get_section(self.win.model, section)}
        except (AttributeError, KeyError, IndexError, ValueError) as exc:
            raise LiveError(f"{section}: {exc}") from exc

    def t_settings_set(self, values: dict, force: bool = False):
        if not isinstance(values, dict) or not values:
            raise LiveError("values = {'yol': değer} verin")
        self._require_free("settings_set")
        mr = self._mr()
        M = self._model_mod()
        backup = self.win.model.to_json()
        trial = M.CaseModel.from_dict(json.loads(backup))
        changes = []
        old_family = self.win.writer().solver
        try:
            for path, val in values.items():
                old, new = mr.set_value(M, trial, path, val, force=bool(force))
                changes.append({"path": path, "old": old, "new": new})
        except mr.EditError as exc:
            raise LiveError(f"hiçbir değişiklik uygulanmadı: {exc}") from exc
        self.undo_stack.append(("settings_set " + ", ".join(values), backup))
        del self.undo_stack[:-UNDO_DEPTH]
        self.redo_stack.clear()
        self.win.model = trial
        self._after_model_change()
        new_family = self.win.writer().solver
        out = {"changed": changes, "dirty": True, "solver_app": new_family}
        if new_family != old_family:
            out["note_tr"] = f"Çözücü uygulaması değişti: {old_family} -> {new_family}; yeniden initialize gerekir."
        return out

    def t_settings_add_item(self, path: str, value: dict):
        self._require_free("settings_add_item")
        mr = self._mr()
        M = self._model_mod()
        self._push_undo(f"settings_add_item {path}")
        try:
            item = mr.add_item(M, self.win.model, path, value)
        except mr.EditError as exc:
            self.undo_stack.pop()
            raise LiveError(str(exc)) from exc
        self._after_model_change()
        return {"added": item}

    def t_settings_remove_item(self, path: str, name: str):
        self._require_free("settings_remove_item")
        mr = self._mr()
        self._push_undo(f"settings_remove_item {path}[{name}]")
        try:
            gone = mr.remove_item(self.win.model, path, name)
        except mr.EditError as exc:
            self.undo_stack.pop()
            raise LiveError(str(exc)) from exc
        self._after_model_change()
        return {"removed": gone}

    def t_undo(self):
        if not self.undo_stack:
            raise LiveError("geri alınacak MCP değişikliği yok")
        what, js = self.undo_stack.pop()
        self.redo_stack.append((what, self.win.model.to_json()))
        self._restore(js)
        return {"undone": what, "undo_depth": len(self.undo_stack)}

    def t_redo(self):
        if not self.redo_stack:
            raise LiveError("ileri alınacak değişiklik yok")
        what, js = self.redo_stack.pop()
        self.undo_stack.append((what, self.win.model.to_json()))
        self._restore(js)
        return {"redone": what}

    def t_check_case(self):
        wr = self.win.writer()
        msgs = [{"level": lv, "text": t} for lv, t in wr.check()]
        return {"solver_app": wr.solver, "messages": msgs,
                "errors": sum(1 for m in msgs if m["level"] == "error")}

    # ================================================================ eylemler
    def t_case_write(self):
        self._require_free("case_write")
        w = self.win
        if w.case_dir is None:
            raise LiveError("Açık vaka yok (case_open)")
        if not w.model.managed:
            w.model.managed = True          # onay sorusu yerine: MCP çağrısı yazma isteğidir
        ok = w.write_case()
        self.tick()
        return {"written": bool(ok), "case": str(w.case_dir), "dirty": bool(w.dirty),
                "console_tail": self._console_tail(5)}

    def t_case_open(self, path: str, discard_changes: bool = False, wait_sec: float = 20.0):
        self._require_free("case_open")
        w = self.win
        p = Path(path)
        if not p.is_dir():
            raise LiveError(f"klasör yok: {p}")
        if w.runner.busy:
            raise LiveError("Bir iş sürüyor; önce bitmesini bekleyin")
        if w.dirty and not discard_changes:
            raise LiveError("Yazılmamış değişiklik var: case_write ya da discard_changes=true")
        if discard_changes:
            w.dirty = False
        self.undo_stack.clear()
        self.redo_stack.clear()
        st = {"done": False}

        def fire():
            w.open_case(p)
            st["done"] = True
        d = self._run_later(fire, int(max(0.0, min(float(wait_sec), 50.0)) * 1000),
                            extra={"opened": str(p)})
        d.ready = lambda: st["done"] or active_dialog() is not None
        return d

    def t_initialize(self, method: str | None = None, discard_solution: bool = False, wait_sec: float = 40.0):
        self._require_free("initialize")
        w = self.win
        if w.case_dir is None:
            raise LiveError("Açık vaka yok")
        if w.runner.busy:
            raise LiveError("Bir iş sürüyor (job_wait); initialize başlatılamaz")
        if method and method != w.model.init.method:
            self._push_undo(f"init.method={method}")
            w.model.init.method = method
            self._after_model_change()
        idle = self._idle_ready()
        auto = {"pressed": []}

        def ready():
            d = active_dialog()
            if d is not None and discard_solution and isinstance(d, QtWidgets.QMessageBox) \
                    and "discard the current solution" in d.text():
                auto["pressed"].append(d.text()[:120])

                def yes():
                    d2 = active_dialog()
                    if isinstance(d2, QtWidgets.QMessageBox):
                        b2 = d2.button(QtWidgets.QMessageBox.StandardButton.Yes)
                        if b2 is not None:
                            b2.click()
                self._soon(yes)
                return False
            return idle()
        d = self._run_later(w.initialize, int(max(0.0, min(float(wait_sec), 50.0)) * 1000), ready=ready,
                            extra={"method": w.model.init.method})
        base = d.result

        def result():
            out = base()
            out["auto_confirmed"] = auto["pressed"]
            out["finished"] = not w.runner.busy and active_dialog() is None
            try:
                out["latest_time"] = w.writer().latest_time_dir()
            except Exception:  # noqa: BLE001
                pass
            if not out["finished"] and not out.get("dialog"):
                out["hint_tr"] = "Hâlâ sürüyor (FGM tablosu / potentialFoam): job_wait ile bekleyin."
            return out
        d.result = result
        return d

    def t_calculate(self, iterations: int | None = None, wait_sec: float = 5.0):
        self._require_free("calculate")
        w = self.win
        if w.case_dir is None:
            raise LiveError("Açık vaka yok")
        if iterations:
            self._push_undo("iterations")
            if w.model.transient:
                w.model.run.n_time_steps = int(iterations)
            else:
                w.model.run.iterations = int(iterations)
            w.pages["run-calculation"].refresh()
        d = self._run_later(w.calculate, int(max(0.0, min(float(wait_sec), 50.0)) * 1000),
                            ready=lambda: active_dialog() is not None)
        return d

    def t_interrupt(self):
        w = self.win
        if not w.runner.busy:
            raise LiveError("Süren hesap yok")
        return self._run_later(w.stop_calculation, 500)

    def t_job_wait(self, wait_sec: float = 40.0, lines: int = 20):
        w = self.win
        idle = self._idle_ready()

        def result():
            self.tick()
            out = self._brief(max(0, min(int(lines), 200)))
            out["finished"] = not w.runner.busy and not w.solver_running
            out["iteration_count"] = w.model.iteration_count
            if w.residual_history:
                out["last_residuals"] = w.residual_history[-1]
            return out
        return Deferred(idle, result, max(0.0, min(float(wait_sec), 50.0)))

    def t_solver_log(self, name: str | None = None, lines: int = 80, grep: str | None = None):
        w = self.win
        if w.case_dir is None:
            raise LiveError("Açık vaka yok")
        cd = Path(w.case_dir)
        logs = sorted(cd.glob("log.*"), key=lambda p: p.stat().st_mtime)
        if name:
            p = cd / (name if name.startswith("log.") else f"log.{name}")
            if not p.is_file():
                raise LiveError(f"{p.name} yok; loglar: {[x.name for x in logs]}")
        elif logs:
            p = logs[-1]
        else:
            return {"logs": [], "lines": []}
        with open(p, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 400_000))
            rows = f.read().decode("utf-8", "replace").splitlines()
        if grep:
            g = grep.casefold()
            rows = [r for r in rows if g in r.casefold()]
        n = max(0, min(int(lines), 400))
        return {"log": p.name, "logs": [x.name for x in logs], "size": size, "lines": rows[-n:] if n else []}

    def t_console_command(self, command: str, wait_ms: int = 500):
        self._require_free("console_command")
        cmd = str(command).strip()
        if not cmd:
            raise LiveError("komut boş")
        con = self.win.console

        def fire():
            con.history.append(cmd)
            con._hpos = len(con.history)
            con.write(f"> {cmd}", "#1a4f8b")
            con.command.emit(cmd)
        return self._run_later(fire, wait_ms, extra={"command": cmd})

    def t_log_message(self, text: str, level: str = "info"):
        con = self.win.console
        {"error": con.error, "warning": con.warn}.get(level, con.write)(f"MCP: {text}")
        return {"ok": True}


def install(window, start_listener: bool | None = None):
    """Pencereye canlı MCP'yi bağlar (hata pencereyi düşürmez). LiveServer ya da None döndürür."""
    try:
        listen = (not disabled()) if start_listener is None else bool(start_listener)
        srv = LiveServer(window, listen=listen)
        window._mcp_live = srv
        return srv
    except Exception as exc:  # noqa: BLE001
        try:
            window.console.warn(f"Live MCP could not start: {exc}")
        except Exception:  # noqa: BLE001
            pass
        return None
