"""MiHAD Workbench penceresinin canlı MCP dinleyicisi (MitCad / polyMesher canlı MCP mimarisi).

Pencere açılınca 127.0.0.1'de port işletim sisteminden alınarak dinlenir; kullanıcıya özel keşif kaydı
(``workbench.core.mcp_live_catalog.discovery_dir``) yazılır. Bağlantı ilk satırda ``{"mihadAuth": jeton}`` ile kimlik
doğrular, sonra satır başına bir MCP JSON-RPC iletisi alınır / verilir. Araçlar Qt ana iş parçacığında çalışır:
değişiklikler pencerede anında görünür, şema ve ayar değişiklikleri MiHAD'in geri al yığınına girer.

Şema işlemleri dosya kanalı köprüsünün (``workbench.ui.mcp_bridge.McpBridge``) işleyicisinden geçer; böylece Workbench
MCP sunucusunun canlı kipiyle aynı kurallar (meşgulken / iletişim kutusu açıkken değiştirme yok, tek geri al adımı,
Mesajlar'da ``MCP: ...`` satırı) geçerlidir. ``--no-mcp`` ya da ``MIHAD_NO_MCP=1`` dinleyiciyi kapatır.
"""
from __future__ import annotations

import base64
import copy
import dataclasses
import hmac
import importlib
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

from workbench.core import yerel_guncelleme as yg
from workbench.core import live_feed, remote_ops
from workbench.core import mcp_live_catalog as cat
from workbench.core.remote_ops import RemoteOpError

from .live_watch import active_dialog

MAX_CLIENTS = 8
MAX_WAITING = 4
AUTH_TIMEOUT_MS = 5000
AUTH_MAX_BYTES = 4096
DEFER_TICK_MS = 50
FORBIDDEN_ACTIONS = {"actQuit"}
_STD_BUTTONS = {
    "ok": "Ok", "tamam": "Ok", "cancel": "Cancel", "iptal": "Cancel", "yes": "Yes", "evet": "Yes", "no": "No",
    "hayır": "No", "hayir": "No", "save": "Save", "kaydet": "Save", "discard": "Discard", "apply": "Apply",
    "uygula": "Apply", "close": "Close", "kapat": "Close", "reset": "Reset", "restoredefaults": "RestoreDefaults",
    "yes_to_all": "YesToAll", "no_to_all": "NoToAll", "abort": "Abort", "retry": "Retry", "ignore": "Ignore",
}


def disabled() -> bool:
    return "--no-mcp" in sys.argv or os.environ.get("MIHAD_NO_MCP", "") in ("1", "true", "on")


def _norm(s) -> str:
    return " ".join(str(s or "").replace("&", "").replace("…", "").replace("...", "").split()).casefold()


class Deferred:
    """Yanıtı sonra gelecek araç: ``ready()`` doğru olunca ya da süre dolunca ``result()`` gönderilir."""

    def __init__(self, ready, result, wait_s: float):
        self.ready, self.result = ready, result
        self.deadline = time.monotonic() + max(0.0, float(wait_s))


class _Client(QtCore.QObject):
    def __init__(self, server: "LiveServer", sock: QtNetwork.QTcpSocket):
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
        a = QtCore.QCryptographicHash.hash(tok.encode(), QtCore.QCryptographicHash.Algorithm.Sha256)
        b = QtCore.QCryptographicHash.hash(self.server.token.encode(), QtCore.QCryptographicHash.Algorithm.Sha256)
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


class LiveServer(QtCore.QObject):
    """Pencereye bağlı MCP dinleyicisi; ``LiveServer(win, bridge, watcher)`` ile başlar, ``stop()`` kaydı siler."""

    def __init__(self, window, bridge, watcher=None, listen: bool = True):
        super().__init__(window)
        self.win = window
        self.c = window.controller
        self.bridge = bridge
        self.watcher = watcher
        self.token = secrets.token_hex(32)
        self.instance = uuid.uuid4().hex[:12]
        self.activated_ms = int(time.time() * 1000)
        self.clients: list[_Client] = []
        self.deferred: list[tuple] = []           # (client, id, Deferred)
        self.app_undo: list[dict] = []
        self.last_error = {"text": None, "t": 0.0}
        self._menus: list = []                    # tıklanana dek yaşaması gereken sağ tık menüleri
        self._record_sig = None
        self._schema_names = {t["name"] for t in cat.schema_tools()}
        self.tools = cat.all_tools()
        self.tool_names = {t["name"] for t in self.tools}
        self.port = 0
        self.record_path = None
        self.srv = None
        self.c.logMessage.connect(self._on_log)
        self.defer_timer = QTimer(self)
        self.defer_timer.setInterval(DEFER_TICK_MS)
        self.defer_timer.timeout.connect(self._tick_deferred)
        self.defer_timer.start()
        if listen:
            self.srv = QtNetwork.QTcpServer(self)
            self.srv.newConnection.connect(self._accept)
            if not self.srv.listen(QtNetwork.QHostAddress(QtNetwork.QHostAddress.SpecialAddress.LocalHost), 0):
                raise RuntimeError("MCP dinleyicisi açılamadı: " + self.srv.errorString())
            self.port = int(self.srv.serverPort())
            self.record_path = cat.discovery_dir() / f"{self.instance}.json"
            window.installEventFilter(self)
            self._write_record(force=True)
            self.rec_timer = QTimer(self)
            self.rec_timer.setInterval(1000)
            self.rec_timer.timeout.connect(self._write_record)
            self.rec_timer.start()
            self._cleanup_stale()
            app = QApplication.instance()
            if app is not None:
                app.aboutToQuit.connect(self.stop)
            try:
                self.c.logMessage.emit("info", f"Canlı MCP dinleyicisi açık (127.0.0.1:{self.port}, örnek "
                                               f"{self.instance}).")
            except RuntimeError:
                pass

    # ================================================================ keşif kaydı
    def _record(self) -> dict:
        p = self.c.project
        path = getattr(p, "path", None)
        try:
            title = self.win.windowTitle()
        except RuntimeError:
            title = ""
        return {"instance": self.instance, "pid": os.getpid(), "host": "127.0.0.1", "port": self.port,
                "token": self.token, "activated_ms": self.activated_ms, "title": title,
                "project": str(path) if path else "", "dirty": bool(self.c.dirty), "busy": bool(self.c.busy),
                "clients": [c.client_name for c in self.clients if c.authed],
                "app": "MiHAD Workbench", "protocol": cat.PROTOCOL_VERSION}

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
        self.defer_timer.stop()
        for c in list(self.clients):
            c.close()
        if self.srv is not None:
            self.srv.close()
            try:
                self.rec_timer.stop()
            except (AttributeError, RuntimeError):
                pass
        if self.record_path is not None:
            try:
                os.remove(self.record_path)
            except OSError:
                pass

    def eventFilter(self, obj, ev):
        if obj is self.win and ev.type() == QtCore.QEvent.Type.WindowActivate:
            self.activated_ms = int(time.time() * 1000)
            self._write_record()
        return False

    # ================================================================ bağlantılar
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

    def _on_log(self, level, text) -> None:
        if str(level) == "error":
            self.last_error["text"], self.last_error["t"] = str(text), time.time()

    # ================================================================ MCP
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
        if method is None or mid is None:                 # yanıt ya da bildirim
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
                client.send({"jsonrpc": "2.0", "id": mid,
                             "error": {"code": -32601, "message": f"no method {method}"}})
                return
            client.send({"jsonrpc": "2.0", "id": mid, "result": res})
        except Exception as exc:  # noqa: BLE001
            client.send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": f"{exc}",
                                                                 "data": traceback.format_exc()[-1500:]}})

    def call(self, name: str, args: dict):
        """Tek araç çağrısı (GUI iş parçacığında). Deferred ya da MCP sonuç sözlüğü döndürür."""
        if name not in self.tool_names:
            return self._text(f"bilinmeyen araç: {name}", True)
        if not isinstance(args, dict):
            return self._text("argümanlar bir nesne olmalı", True)
        try:
            if name in self._schema_names:
                out = self.schema_op(name, args)
            else:
                out = getattr(self, "t_" + name)(**args)
            if isinstance(out, Deferred):
                return out
            return out if isinstance(out, dict) and "content" in out else self._text(out)
        except RemoteOpError as exc:
            code = getattr(exc, "code", "") or ""
            return self._text(f"{exc}" + (f" [{code}]" if code else ""), True)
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
            except RemoteOpError as exc:
                res = self._text(f"{exc} [{getattr(exc, 'code', '')}]", True)
            except Exception as exc:  # noqa: BLE001
                res = self._text(f"{type(exc).__name__}: {exc}", True)
            client.send({"jsonrpc": "2.0", "id": mid, "result": res})
        self.deferred = keep

    def _mcp_event(self, tool: str, summary=None) -> None:
        if self.watcher is not None:
            try:
                self.watcher.mcp_event(tool, summary)
            except Exception:  # noqa: BLE001
                pass

    # ================================================================ yardımcılar
    @property
    def project(self):
        return self.c.project

    def _cell(self, ref: str):
        return remote_ops.resolve_cell(self.project, str(ref))

    def _require_idle(self, what: str, modal: bool = True) -> None:
        self.bridge._require_idle(what, modal=modal)

    def _flush_scene(self) -> None:
        try:
            self.bridge._flush_scene()
        except Exception:  # noqa: BLE001
            pass

    def _log_tail(self, n: int) -> list[str]:
        return list(self.bridge.log_ring)[-n:] if n else []

    def _feed_seq(self) -> int:
        return int(self.watcher.feed.seq) if self.watcher is not None else 0

    def _progress(self) -> dict:
        pp = getattr(self.win, "progress", None)
        if pp is None:
            return {}
        rows = []
        t = pp.table
        for r in range(t.rowCount()):
            row = []
            for col in range(t.columnCount()):
                it = t.item(r, col)
                w = t.cellWidget(r, col)
                if isinstance(w, QtWidgets.QProgressBar):
                    row.append(f"{w.value()}%" if w.format() in ("%p%", "") else w.text())
                else:
                    row.append(it.text() if it is not None else "")
            rows.append(dict(zip(["hucre", "durum", "ilerleme", "ayrinti"], row)))
        return {"genel": pp.overall.text() or pp.overall.format(), "deger": pp.overall.value(), "satirlar": rows}

    def _dock_state(self) -> dict:
        w = self.win
        out = {}
        for name in ("dock_toolbox", "dock_props", "dock_messages", "dock_progress"):
            d = getattr(w, name, None)
            if d is not None:
                out[name.replace("dock_", "")] = d.isVisible()
        return out

    def _units(self) -> dict:
        ex = getattr(self.c.settings, "extra", {}) if self.c.settings is not None else {}
        from .mainwindow import UNIT_SYSTEMS
        sa = getattr(self.win, "act_show_units", None)
        return {"units": (ex or {}).get("units", "si_mm"), "choices": dict(UNIT_SYSTEMS),
                "show_units": bool(sa.isChecked()) if sa is not None else None}

    # ---------------------------------------------------------------- widget ağacı
    def _root(self, root: str | None):
        w = self.win
        r = (root or "window").strip()
        if r == "window":
            return w
        if r == "dialog":
            d = active_dialog()
            if d is None:
                raise RemoteOpError("Açık iletişim kutusu yok", "not_found", {})
            return d
        if r == "tab":
            return w.tabs.currentWidget()
        if r == "properties":
            return w.props
        if r == "progress":
            return w.progress
        if r == "messages":
            return w.messages
        if r == "toolbox":
            return w.toolbox
        found = self._find_widget(r, None)
        if found is None:
            raise RemoteOpError(f"'{r}' adlı arayüz öğesi bulunamadı", "not_found", {"root": r})
        return found

    def _all_roots(self) -> list:
        roots = [self.win]
        d = active_dialog()
        if d is not None and d not in roots:
            roots.insert(0, d)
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

    def _synthetic_names(self, root) -> dict:
        """objectName'i olmayan alanlara kök içinde kalıcı sıralı ad: '#QLineEdit:3'."""
        out, counts = {}, {}
        for wd in root.findChildren(QtWidgets.QWidget):
            if not self._editable(wd) or self._internal(wd):
                continue
            cls = type(wd).__name__
            counts[cls] = counts.get(cls, 0) + 1
            out[id(wd)] = wd.objectName() or f"#{cls}:{counts[cls]}"
        return out

    @staticmethod
    def _internal(wd) -> bool:
        """Spin kutusu / açılır liste / tablo içi yardımcı öğe mi?"""
        p = wd.parentWidget()
        while p is not None:
            if isinstance(p, (QtWidgets.QAbstractSpinBox, QtWidgets.QComboBox)):
                return True
            if isinstance(p, QtWidgets.QAbstractItemView) and not isinstance(wd, QtWidgets.QAbstractItemView):
                return True
            p = p.parentWidget()
        return False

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
                    # alan bir satır kabının içindeyse kabın etiketi
                    q = wd.parentWidget()
                    while q is not None and q is not p:
                        lab = lay.labelForField(q)
                        if lab is not None:
                            break
                        q = q.parentWidget()
                if lab is not None and hasattr(lab, "text"):
                    return lab.text()
                break
            p = p.parentWidget()
        if isinstance(wd, QtWidgets.QAbstractButton):
            return wd.text()
        return wd.accessibleName() or wd.toolTip()[:120] or getattr(wd, "placeholderText", lambda: "")()

    def _widget_info(self, wd, name: str) -> dict:
        W = QtWidgets
        d = {"object_name": name, "class": type(wd).__name__, "label": self._label_of(wd).replace("&", ""),
             "enabled": wd.isEnabled(), "visible": wd.isVisible()}
        if isinstance(wd, W.QLineEdit):
            d.update(value=wd.text(), read_only=wd.isReadOnly())
            if wd.placeholderText():
                d["placeholder"] = wd.placeholderText()
        elif isinstance(wd, (W.QSpinBox, W.QDoubleSpinBox)):
            d.update(value=wd.value(), min=wd.minimum(), max=wd.maximum())
            if wd.specialValueText():
                d["special_value_text"] = wd.specialValueText()
        elif isinstance(wd, W.QAbstractSpinBox):
            d.update(value=wd.text())
        elif isinstance(wd, W.QComboBox):
            d.update(value=wd.currentText(), index=wd.currentIndex(), editable=wd.isEditable(),
                     options=[wd.itemText(i) for i in range(min(wd.count(), 100))])
        elif isinstance(wd, (W.QPlainTextEdit, W.QTextEdit)):
            d.update(value=wd.toPlainText()[:4000], read_only=wd.isReadOnly())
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
                        inner = self._widget_info(cw, "") if self._editable(cw) else {"value": None}
                        row.append(inner.get("value"))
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
                items.append({"depth": depth, "cols": [it.text(c) for c in range(wd.columnCount())]})
                for i in range(it.childCount()):
                    walk(it.child(i), depth + 1)
            for i in range(wd.topLevelItemCount()):
                walk(wd.topLevelItem(i), 0)
            d.update(items=items)
        elif isinstance(wd, W.QListWidget):
            d.update(items=[wd.item(i).text() for i in range(min(wd.count(), 300))],
                     current=wd.currentRow())
        return d

    def _set_widget(self, wd, value, row=None, col=None) -> dict:
        W = QtWidgets
        if not wd.isEnabled():
            raise RemoteOpError(f"'{wd.objectName() or type(wd).__name__}' şu an pasif", "rule", {})
        if isinstance(wd, W.QTableWidget):
            if row is None or col is None:
                raise RemoteOpError("tablo için row ve col verin", "invalid", {})
            if not (0 <= row < wd.rowCount() and 0 <= col < wd.columnCount()):
                raise RemoteOpError(f"tablo sınırı dışında: {row},{col}", "invalid", {})
            cw = wd.cellWidget(row, col)
            if cw is not None:
                return self._set_widget(cw, value)
            it = wd.item(row, col)
            if it is None:
                it = W.QTableWidgetItem("")
                wd.setItem(row, col, it)
            if not (it.flags() & QtCore.Qt.ItemFlag.ItemIsEditable):
                raise RemoteOpError("tablo hücresi düzenlenemez", "rule", {"row": row, "col": col})
            it.setText(str(value))
            return {"row": row, "col": col, "value": it.text()}
        if isinstance(wd, W.QLineEdit):
            if wd.isReadOnly():
                raise RemoteOpError("alan salt okunur", "rule", {})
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
                    raise RemoteOpError(f"liste sırası dışında: {value}", "invalid", {"count": wd.count()})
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
                    raise RemoteOpError(f"'{value}' listede yok", "invalid",
                                        {"options": [wd.itemText(k) for k in range(wd.count())]})
            try:
                wd.activated.emit(wd.currentIndex())
            except Exception:  # noqa: BLE001
                pass
            return {"value": wd.currentText(), "index": wd.currentIndex()}
        if isinstance(wd, (W.QPlainTextEdit, W.QTextEdit)):
            if wd.isReadOnly():
                raise RemoteOpError("alan salt okunur", "rule", {})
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
                    raise RemoteOpError(f"'{value}' listede yok", "invalid", {})
                wd.setCurrentItem(items[0])
            return {"current": wd.currentRow()}
        raise RemoteOpError(f"{type(wd).__name__} türü değiştirilemiyor", "invalid", {})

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
            if isinstance(wd, QtWidgets.QPushButton):
                out.append({"object_name": name, "class": "QPushButton", "text": wd.text().replace("&", ""),
                            "enabled": wd.isEnabled(), "visible": wd.isVisible()})
                continue
            out.append(self._widget_info(wd, name))
        return out

    # ---------------------------------------------------------------- iletişim kutusu
    def _dialog_state(self, d=None, fields: bool = True) -> dict | None:
        d = d if d is not None else active_dialog()
        if d is None:
            return None
        W = QtWidgets
        out = {"title": d.windowTitle(), "class": type(d).__name__, "object_name": d.objectName()}
        if isinstance(d, W.QMessageBox):
            out["text"] = d.text()
            if d.informativeText():
                out["informative_text"] = d.informativeText()
            if d.detailedText():
                out["detailed_text"] = d.detailedText()[:3000]
        if isinstance(d, W.QFileDialog):
            out["file_dialog"] = {"directory": d.directory().absolutePath(),
                                  "accept_mode": "save" if d.acceptMode() == W.QFileDialog.AcceptMode.AcceptSave
                                  else "open", "name_filters": d.nameFilters()}
            out["hint_tr"] = "Dosya adını fileNameEdit alanına yazıp press(button='Open' / 'Save') ile yanıtlayın."
        labels = [lb.text()[:300] for lb in d.findChildren(W.QLabel) if lb.isVisible() and lb.text().strip()]
        out["labels"] = labels[:30]
        out["buttons"] = [{"text": b.text().replace("&", ""), "object_name": b.objectName(), "enabled": b.isEnabled(),
                           "default": bool(getattr(b, "isDefault", lambda: False)())}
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

    # ---------------------------------------------------------------- eylemler ve menüler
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

    def _context_menu(self, scope: str, ref: str | None):
        sc = self.win.scene
        self._flush_scene()
        if scope == "cell_menu":
            if not ref:
                raise RemoteOpError("cell_menu için ref (hücre) verin", "invalid", {})
            m = sc.cell_menu(self._cell(ref).uid)
        elif scope == "system_menu":
            if not ref:
                raise RemoteOpError("system_menu için ref (sistem) verin", "invalid", {})
            m = sc.system_menu(remote_ops.resolve_system(self.project, ref).id)
        elif scope == "link_menu":
            if not ref or ref not in self.project.links:
                raise RemoteOpError("link_menu için geçerli ref (bağ kimliği, ör. 'L1') verin", "invalid", {})
            m = sc.link_menu(ref)
        elif scope == "params_menu":
            m = sc.param_row_menu()
        else:
            m = sc.background_menu(QtCore.QPointF(0, 0))
        return m

    def _scope_actions(self, scope: str, ref: str | None):
        """[(yol, QAction|QAbstractButton)] ve canlı tutulması gereken menü."""
        w = self.win
        menu = None
        if scope == "menu":
            items = self._menu_actions(w.menuBar())
        elif scope == "toolbar":
            items = [(a.text().replace("&", ""), a) for a in w.toolbar.actions() if not a.isSeparator()]
        elif scope.endswith("_menu"):
            menu = self._context_menu(scope, ref)
            items = self._menu_actions(menu)
        else:
            root = self._root(scope)
            items = []
            for b in root.findChildren(QtWidgets.QAbstractButton):
                if isinstance(b, (QtWidgets.QCheckBox, QtWidgets.QRadioButton)):
                    continue
                if not (b.text() or b.accessibleName() or b.objectName()) or not b.isVisible():
                    continue
                items.append((b.text().replace("&", "") or b.accessibleName() or b.objectName(), b))
        return items, menu

    @staticmethod
    def _control_info(path, obj) -> dict:
        if isinstance(obj, QtGui.QAction):
            d = {"path": path, "object_name": obj.objectName(), "text": obj.text().replace("&", ""),
                 "enabled": obj.isEnabled()}
            if obj.isCheckable():
                d["checked"] = obj.isChecked()
            if not obj.shortcut().isEmpty():
                d["shortcut"] = obj.shortcut().toString()
            if obj.toolTip() and obj.toolTip() != obj.text():
                d["tooltip"] = obj.toolTip()[:200]
            return d
        return {"path": path, "object_name": obj.objectName(), "text": obj.text().replace("&", ""),
                "name": obj.accessibleName(), "enabled": obj.isEnabled(), "tooltip": (obj.toolTip() or "")[:200]}

    def _resolve_control(self, items, target: str):
        h = _norm(target)
        exact, loose = [], []
        for path, obj in items:
            names = {obj.objectName(), path}
            texts = {_norm(path), _norm(obj.text())}
            if hasattr(obj, "accessibleName"):
                texts.add(_norm(obj.accessibleName()))
            if target in names or h in texts:
                exact.append((path, obj))
            elif len(h) > 3 and any(h in t for t in texts):
                loose.append((path, obj))
        found = exact or loose
        if not found:
            return None
        return found[0]

    def _state_brief(self, lines: int = 10) -> dict:
        c = self.c
        return {"busy": bool(c.busy), "busy_label": self.bridge._busy_label(), "dirty": bool(c.dirty),
                "can_undo": bool(c.can_undo()), "can_redo": bool(c.can_redo()),
                "tab": self.win.tabs.tabText(self.win.tabs.currentIndex()),
                "dialog": self._dialog_state(fields=False), "log_tail": self._log_tail(lines),
                "feed_seq": self._feed_seq()}

    def _click_later(self, obj, wait_ms: int, menu=None, extra: dict | None = None) -> Deferred:
        n0 = len(self.bridge.log_ring)
        ring0 = list(self.bridge.log_ring)
        self.last_error["text"] = None
        if menu is not None:
            self._menus.append(menu)

        def fire():
            try:
                if isinstance(obj, QtGui.QAction):
                    obj.trigger()
                else:
                    obj.click()
            finally:
                if menu is not None:
                    QTimer.singleShot(0, lambda: self._release_menu(menu))
        QTimer.singleShot(0, fire)

        def result():
            ring = list(self.bridge.log_ring)
            new = ring[len(ring0):] if ring[:len(ring0)] == ring0 else ring[-max(0, len(ring) - n0):]
            out = dict(extra or {})
            out.update(self._state_brief(0))
            out["log_new"] = new[-60:]
            if self.last_error["text"]:
                out["error"] = self.last_error["text"]
            return out
        return Deferred(lambda: False, result, max(0, int(wait_ms)) / 1000.0)

    def _release_menu(self, menu) -> None:
        if menu in self._menus:
            self._menus.remove(menu)
        try:
            menu.deleteLater()
        except RuntimeError:
            pass

    # ================================================================ araçlar: gözlem
    def t_ui_state(self, lines: int = 30):
        lines = max(0, min(int(lines), 200))
        st = self.bridge.handle("status", {"log_lines": lines})
        w = self.win
        tabs = w.tabs
        st.update({
            "instance": self.instance, "window_title": w.windowTitle(),
            "tab": tabs.tabText(tabs.currentIndex()), "tabs": [tabs.tabText(i) for i in range(tabs.count())],
            "selection": ({"kind": w.props.kind, "key": w.props.key} if w.props.kind else None),
            "dialog": self._dialog_state(fields=False), "zoom": round(w.view.transform().m11(), 3),
            "docks": self._dock_state(), "units": self._units(), "progress": self._progress(),
            "undo_depth": len(getattr(self.c, "_undo", [])), "redo_depth": len(getattr(self.c, "_redo", [])),
            "last_error": self.last_error["text"], "feed_seq": self._feed_seq(),
            "feed_dir": (str(self.watcher.feed.dir) if self.watcher is not None and self.watcher.feed.ok else None),
        })
        return st

    def t_ui_log(self, lines: int = 100, level: str | None = None, grep: str | None = None, progress: bool = True):
        rows = list(self.bridge.log_ring)
        if level:
            rows = [r for r in rows if f"[{level}]" in r]
        if grep:
            g = grep.casefold()
            rows = [r for r in rows if g in r.casefold()]
        n = max(0, min(int(lines), 400))
        out = {"lines": rows[-n:] if n else [], "total": len(rows), "status_bar": self.win.statusBar().currentMessage()}
        if progress:
            out["progress"] = self._progress()
        return out

    def t_ui_screenshot(self, target: str = "window", object_name: str | None = None, max_size: int = 1400,
                        format: str = "jpeg"):
        w = self.win
        self._flush_scene()
        if target == "window":
            wd = w
        elif target == "schematic":
            w.tabs.setCurrentIndex(0)
            wd = w.view
        elif target == "tab":
            wd = w.tabs.currentWidget()
        elif target in ("properties", "messages", "progress", "toolbox"):
            wd = getattr(w, {"properties": "dock_props", "messages": "dock_messages", "progress": "dock_progress",
                             "toolbox": "dock_toolbox"}[target])
        elif target == "dialog":
            wd = active_dialog()
            if wd is None:
                raise RemoteOpError("Açık iletişim kutusu yok", "not_found", {})
        elif target == "widget":
            if not object_name:
                raise RemoteOpError("target=widget için object_name verin", "invalid", {})
            wd = self._find_widget(object_name, None)
            if wd is None:
                raise RemoteOpError(f"'{object_name}' bulunamadı", "not_found", {})
        else:
            raise RemoteOpError(f"bilinmeyen target: {target}", "invalid", {})
        img = wd.grab().toImage()
        if img.isNull():
            raise RemoteOpError("görüntü alınamadı", "io_error", {})
        m = max(64, min(int(max_size), 2560))
        if max(img.width(), img.height()) > m:
            img = img.scaled(m, m, QtCore.Qt.AspectRatioMode.KeepAspectRatio,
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
        if self.watcher is None:
            raise RemoteOpError("Canlı yayın kapalı", "unavailable", {})
        feed = self.watcher.feed
        since = max(0, int(since_seq))
        mx = max(1, min(int(max_events), 500))
        tps = list(types) if types else None
        bad = [t for t in (tps or []) if t not in live_feed.EVENT_TYPES]
        if bad:
            raise RemoteOpError(f"bilinmeyen olay türü: {bad}", "invalid", {"types": list(live_feed.EVENT_TYPES)})
        self.watcher.tick()

        def ready():
            self.watcher.tick()
            evs, _ = feed.events_since(since, tps, mx)
            return bool(evs)

        def result():
            evs, last = feed.events_since(since, tps, mx)
            return {"events": evs, "count": len(evs), "next_seq": last,
                    "ozet": [live_feed.describe(e) for e in evs][-60:],
                    "hint_tr": f"Sonraki değişiklikler için ui_watch(since_seq={last})."}
        return Deferred(ready, result, max(0.0, min(float(wait_sec), 50.0)))

    # ================================================================ araçlar: görünüm
    def t_ui_select(self, kind: str, ref: str | None = None):
        w = self.win
        sc = w.scene
        self._flush_scene()
        w.tabs.setCurrentIndex(0)
        if kind == "none":
            sc.clearSelection()
            w.props.show_item("", "")
        elif kind == "cell":
            uid = self._cell(ref or "").uid
            sc.select_cell(uid)
            w.props.show_item("cell", uid)
        elif kind == "system":
            s = remote_ops.resolve_system(self.project, ref or "")
            sc.select_system(s.id)
            w.props.show_item("system", s.id)
        elif kind == "link":
            if not ref or ref not in self.project.links:
                raise RemoteOpError(f"bağ bulunamadı: {ref}", "not_found", {"links": list(self.project.links)})
            sc.clearSelection()
            w.props.show_item("link", ref)
        elif kind == "params":
            sc.clearSelection()
            w.props.show_item("params", "")
        else:
            raise RemoteOpError(f"bilinmeyen kind: {kind}", "invalid", {})
        w.dock_props.show()
        return {"selection": {"kind": w.props.kind, "key": w.props.key}, "title": w.props.title.text()}

    def t_ui_open(self, view: str, cell: str | None = None, visible: bool = True):
        w = self.win
        docks = {"properties": w.dock_props, "messages": w.dock_messages, "progress": w.dock_progress,
                 "toolbox": w.dock_toolbox}
        if view in docks:
            d = docks[view]
            d.setVisible(bool(visible))
            if visible:
                d.raise_()
            return {"view": view, "visible": d.isVisible()}
        if view == "schematic":
            w.tabs.setCurrentIndex(0)
        elif view == "parameters":
            w.open_parameters()
        elif view in ("requirements", "dx", "dx_monitor"):
            if not cell:
                raise RemoteOpError(f"{view} için cell verin", "invalid", {})
            uid = self._cell(cell).uid
            if view == "requirements":
                w.open_requirements_view(uid)
            elif view == "dx":
                w.open_dx_view(uid)
            else:
                w.open_dx_monitor(uid)
        else:
            raise RemoteOpError(f"bilinmeyen view: {view}", "invalid", {})
        return {"view": view, "tab": w.tabs.tabText(w.tabs.currentIndex()),
                "tabs": [w.tabs.tabText(i) for i in range(w.tabs.count())]}

    def _item_for(self, ref: str):
        sc = self.win.scene
        self._flush_scene()
        try:
            uid = self._cell(ref).uid
            it = sc._cell_item_for(uid)
            if it is not None:
                return it, ("cell", uid)
        except RemoteOpError:
            pass
        s = remote_ops.resolve_system(self.project, ref)
        it = sc.system_items.get(s.id) if hasattr(sc, "system_items") else None
        if it is None:
            raise RemoteOpError(f"şemada bulunamadı: {ref}", "not_found", {})
        return it, ("system", s.id)

    def t_view_camera(self, action: str = "fit", factor: float | None = None, ref: str | None = None):
        w = self.win
        v = w.view
        w.tabs.setCurrentIndex(0)
        self._flush_scene()
        if action == "fit":
            v.zoom_fit()
        elif action == "zoom_in":
            v.zoom(1.15)
        elif action == "zoom_out":
            v.zoom(1 / 1.15)
        elif action == "reset":
            v.reset_zoom()
        elif action == "zoom":
            if not factor:
                raise RemoteOpError("zoom için factor verin", "invalid", {})
            v.zoom(float(factor))
        elif action == "center":
            if not ref:
                raise RemoteOpError("center için ref verin", "invalid", {})
            it, _ = self._item_for(ref)
            v.centerOn(it)
        elif action == "running":
            return {"action": action, "cells": w.show_running(), "zoom": round(v.transform().m11(), 3)}
        else:
            raise RemoteOpError(f"bilinmeyen action: {action}", "invalid", {})
        return {"action": action, "zoom": round(v.transform().m11(), 3)}

    def t_ui_highlight(self, ref: str | None = None, text: str | None = None, seconds: float = 4.0):
        w = self.win
        out: dict = {}
        if ref:
            it, (kind, key) = self._item_for(ref)
            w.tabs.setCurrentIndex(0)
            if kind == "cell":
                w.scene.select_cell(key)
            else:
                w.scene.select_system(key)
            w.view.centerOn(it)
            r = it.sceneBoundingRect().adjusted(-6, -6, 6, 6)
            box = QtWidgets.QGraphicsRectItem(r)
            pen = QtGui.QPen(QtGui.QColor("#e8590c"))
            pen.setWidthF(3.0)
            pen.setStyle(QtCore.Qt.PenStyle.DashLine)
            box.setPen(pen)
            box.setZValue(1e6)
            w.scene.addItem(box)

            def drop():
                try:
                    if box.scene() is not None:
                        box.scene().removeItem(box)
                except RuntimeError:
                    pass
            QTimer.singleShot(int(max(0.5, min(float(seconds), 30.0)) * 1000), drop)
            out["highlighted"] = {"kind": kind, "key": key}
        if text:
            w.statusBar().showMessage(f"MCP: {text}", int(max(0.5, min(float(seconds), 30.0)) * 1000) + 4000)
            self.c.logMessage.emit("info", f"MCP rehber: {text}")
            out["text"] = text
        if not out:
            raise RemoteOpError("ref ya da text verin", "invalid", {})
        return out

    # ================================================================ araçlar: düğmeler / alanlar
    def t_controls_list(self, scope: str = "menu", ref: str | None = None):
        items, menu = self._scope_actions(scope, ref)
        try:
            return {"scope": scope, "controls": [self._control_info(p, o) for p, o in items][:400]}
        finally:
            if menu is not None:
                menu.deleteLater()

    def t_control_click(self, target: str, scope: str = "menu", ref: str | None = None, wait_ms: int = 500):
        items, menu = self._scope_actions(scope, ref)
        hit = self._resolve_control(items, target)
        if hit is None and scope == "menu":       # araç çubuğu ve pencere eylemleri (Ctrl+... kısayollu)
            more = [(a.text().replace("&", ""), a) for a in self.win.actions()]
            hit = self._resolve_control(more, target)
        if hit is None:
            if menu is not None:
                menu.deleteLater()
            raise RemoteOpError(f"'{target}' bulunamadı; controls_list(scope='{scope}') ile bakın", "not_found",
                                {"scope": scope})
        path, obj = hit
        if obj.objectName() in FORBIDDEN_ACTIONS:
            if menu is not None:
                menu.deleteLater()
            raise RemoteOpError("Çıkış MCP'den yapılamaz; kullanıcı pencereyi kendisi kapatır", "rule", {})
        if not obj.isEnabled():
            if menu is not None:
                menu.deleteLater()
            tip = obj.toolTip() if hasattr(obj, "toolTip") else ""
            raise RemoteOpError(f"'{path}' şu an pasif" + (f": {tip}" if tip else ""), "rule", {})
        self._mcp_event("control_click", {"target": path, "scope": scope, "ref": ref})
        return self._click_later(obj, wait_ms, menu, {"clicked": self._control_info(path, obj)})

    def t_cell_action(self, cell: str, action: str | None = None, wait_ms: int = 500):
        if not action:
            return self.t_controls_list("cell_menu", cell)
        return self.t_control_click(action, "cell_menu", cell, wait_ms)

    def t_widgets_list(self, root: str = "dialog", editable_only: bool = True, max_items: int = 300):
        r = self._root(root)
        return {"root": root, "root_object": r.objectName(), "root_class": type(r).__name__,
                "widgets": self._widgets(r, bool(editable_only), max(1, min(int(max_items), 1000)))}

    def t_widget_set(self, object_name: str, value=None, row: int | None = None, col: int | None = None,
                     root: str = "window"):
        r = None if root in (None, "", "window") else self._root(root)
        wd = self._find_widget(object_name, r)
        if wd is None:
            raise RemoteOpError(f"'{object_name}' bulunamadı; widgets_list ile bakın", "not_found", {})
        res = self._set_widget(wd, value, row, col)
        self._mcp_event("widget_set", {"object_name": object_name, "value": value})
        res.update({"object_name": object_name, "class": type(wd).__name__})
        return res

    def t_ui_dialog(self, action: str = "state", fields: dict | None = None, button: str | None = None,
                    wait_ms: int = 300):
        d = active_dialog()
        if d is None:
            if action == "state":
                return {"dialog": None}
            raise RemoteOpError("Açık iletişim kutusu yok", "not_found", {})
        if action == "state":
            return {"dialog": self._dialog_state(d)}
        applied = {}
        for name, val in (fields or {}).items():
            wd = self._find_widget(name, d)
            if wd is None:
                raise RemoteOpError(f"iletişim kutusunda '{name}' yok", "not_found",
                                    {"fields": [x["object_name"] for x in self._widgets(d, True, 200)]})
            applied[name] = self._set_widget(wd, val)
        if action == "set":
            self._mcp_event("ui_dialog", {"title": d.windowTitle(), "fields": list(applied)})
            return {"applied": applied, "dialog": self._dialog_state(d)}
        if action != "press":
            raise RemoteOpError(f"bilinmeyen action: {action}", "invalid", {})
        if not button:
            raise RemoteOpError("press için button verin", "invalid", {})
        b = self._dialog_button(d, button)
        if b is None:
            raise RemoteOpError(f"'{button}' düğmesi yok", "not_found",
                                {"buttons": [x["text"] for x in self._dialog_state(d, False)["buttons"]]})
        if not b.isEnabled():
            raise RemoteOpError(f"'{b.text()}' şu an pasif", "rule", {})
        title = d.windowTitle()
        self._mcp_event("ui_dialog", {"title": title, "button": b.text().replace("&", ""), "fields": list(applied)})
        return self._click_later(b, wait_ms, None, {"pressed": b.text().replace("&", ""), "dialog_title": title,
                                                    "applied": applied})

    def t_ui_type(self, text: str | None = None, key: str | None = None, object_name: str | None = None):
        from PySide6.QtTest import QTest
        target = self._find_widget(object_name, None) if object_name else QApplication.focusWidget()
        if object_name and target is None:
            raise RemoteOpError(f"'{object_name}' bulunamadı", "not_found", {})
        if target is None:
            target = active_dialog() or self.win
        out: dict = {"target": target.objectName() or type(target).__name__}
        if text:
            target.setFocus()
            QTest.keyClicks(target, str(text))
            out["typed"] = len(str(text))
        if key:
            seq = QtGui.QKeySequence(str(key))
            if seq.isEmpty():
                raise RemoteOpError(f"tuş anlaşılmadı: {key}", "invalid", {})
            if target is self.win or not object_name:
                for a in self.win.actions():
                    if not a.shortcut().isEmpty() and a.shortcut().matches(seq) == \
                            QtGui.QKeySequence.SequenceMatch.ExactMatch:
                        if a.objectName() in FORBIDDEN_ACTIONS:
                            raise RemoteOpError("Çıkış MCP'den yapılamaz", "rule", {})
                        if not a.isEnabled():
                            raise RemoteOpError(f"'{a.text()}' şu an pasif", "rule", {})
                        out["action"] = a.objectName()
                        return self._click_later(a, 300, None, out)
            comb = seq[0]
            QTest.keyClick(target, comb.key(), comb.keyboardModifiers())
            out["key"] = seq.toString()
        return out

    # ================================================================ araçlar: proje / ayarlar
    def t_project_get(self, detail: str = "normal", settings: bool = True):
        p = self.project
        out = remote_ops.describe_project(p, detail)
        out["parameters"] = self.bridge.handle("list_parameters", {}).get("result")
        out["design_points"] = self.bridge.handle("list_design_points", {}).get("result")
        if settings:
            out["cell_settings"] = {uid: c.settings or {} for uid, c in p.cells.items()}
        out["dirty"] = bool(self.c.dirty)
        out["project_path"] = str(p.path) if getattr(p, "path", None) else None
        return out

    def t_settings_catalog(self, cell: str | None = None, defaults: bool = True):
        if not cell:
            return self.t_app_options_get()
        from workbench.core import hpc

        from .icons import norm_type
        c = self._cell(cell)
        t = norm_type(c.type)
        flat = live_feed.flatten(c.settings or {})
        out: dict = {"cell": c.uid, "type": t, "engine_id": c.engine_id, "state": str(getattr(c.state, "value",
                                                                                              c.state)),
                     "settings": [{"path": k, "type": type(v).__name__, "value": live_feed.short(v)}
                                  for k, v in flat.items()],
                     "how_tr": "settings_set(cell, values={'yol': değer}) ile değiştirin (Özellikler paneliyle aynı; "
                               "tek geri al adımı). Motor parametrelerini Parametre Kümesi'ne açmak: "
                               "expose_parameter(cell, key)."}
        try:
            out["engine_parameters"] = self.c.available_parameters(c.uid)
        except Exception as exc:  # noqa: BLE001
            out["engine_parameters"] = []
            out["engine_parameters_error"] = f"{type(exc).__name__}: {exc}"
        out["exposed_parameters"] = [{"id": par.id, "name": par.name, "key": par.key, "value": par.value,
                                      "unit": par.unit, "direction": par.direction}
                                     for par in self.project.parameters.values()
                                     if par.owner_cid == c.cid or (not par.owner_cid and par.owner == c.uid)]
        if t in ("mesh", "solution"):
            dm, dn = ("parallel", 0) if t == "mesh" else ("serial", 1)
            mode, n = hpc.run_location(c.settings, None, dm, dn)
            out["run_location"] = {"run_mode": mode, "nprocs": n, "modes": list(hpc.RUN_MODES),
                                   "rules_tr": ("Ağ: paralelde nprocs 0 = tüm çekirdekler (OpenMP)" if t == "mesh"
                                                else "Çözüm: paralelde nprocs ≥ 2 (decomposePar + MPI)"),
                                   "tool": "run_location_set"}
        editors: dict = {}
        if t == "solution" and yg.is_solution(c):
            from workbench.engines.solution_oscar import (INIT_GEOMETRY_FOLLOW_LABELS, INIT_SOURCE_LABELS,
                                                          init_geometry_follow_of, init_source_of)
            editors["init_geometry_follow"] = {
                "settings_key": "init_geometry_follow", "value": init_geometry_follow_of(c.settings),
                "default": "auto", "choices": dict(INIT_GEOMETRY_FOLLOW_LABELS),
                "outputs": ["init_report"],
                "how_tr": "settings_set(cell, values={'init_geometry_follow': 'auto'|'off'}) ya da "
                          "cell_action(cell, 'Başlangıç Alanı > Geometriyi Takip Et (taşınan delik / duvar)'). "
                          "auto: önceki sonuç aktarılırken taşınan geometri parçası (delik, çıkıntı) ya da kendi "
                          "normali boyunca kayan duvar saptanırsa alanlar geometriyle birlikte taşınır; saptanan "
                          "bölgeler init_report dosyasındaki 'tasinan' listesindedir. off: her hücre kendi "
                          "konumundaki eski değeri alır."}
            editors["init_source"] = {
                "settings_key": "init_source", "value": init_source_of(c.settings), "default": "none",
                "choices": dict(INIT_SOURCE_LABELS),
                "outputs": ["init_source_used", "init_report", "metrics.init_mapped"],
                "how_tr": "settings_set(cell, values={'init_source': 'auto'|'self'|'linked'|'none'}) ya da "
                          "cell_action(cell, 'Başlangıç Alanı > <seçenek>'). Başlangıç alanı önceki sonuçtan yeni ağa "
                          "aktarılır (auto: bağlı çözüm hücresi varsa o, yoksa bu hücrenin önceki sonucu). Verilmemişse "
                          "'none' (olağan davranış). Ağ ile birlikte açıp kapatmak için set_local_update."}
        if c.engine_id == "oscar_private_setup" and defaults:
            try:
                from workbench.engines.oscar_private_foamstudio import DEFAULTS
                editors["oscar_private_case_defaults"] = {"settings_key": "case", "defaults": copy.deepcopy(DEFAULTS)}
            except Exception:  # noqa: BLE001
                pass
        if t == "swirler_design":
            try:
                editors["swirler_presets"] = {"names": self.c.swirler_presets(c.uid),
                                              "how_tr": "cell_action(cell, 'Ön Ayar Uygula > <ad>')"}
            except Exception:  # noqa: BLE001
                pass
        if t == "requirements":
            from workbench.core import requirements as rq
            editors["requirements"] = {"fields": list(rq.FIELDS), "records": rq.records(c),
                                       "tools": ["add_requirement", "set_requirement", "remove_requirement",
                                                 "set_requirements"]}
        if t == "mesh" and c.engine_id == "polymesher":
            try:
                from workbench.engines import mesh_polymesher as mp
                ymode, yplanes, ywarn = mp.yerel_setting(c.settings)
                editors["yerel_yeniden_ag"] = {
                    "label_tr": "Yerel yeniden ağlama",
                    "keys": {mp.YEREL_KEY: {"values": ["kapali", "otomatik"], "default": "kapali"},
                             mp.YEREL_AXIS_KEY: {"values": ["x", "y", "z"], "optional": True},
                             mp.YEREL_PLANES_KEY: {"type": "list[float]", "optional": True,
                                                   "unit_tr": "geometri birimi (cfg scale öncesi)"}},
                    "current": {"mode": ymode, "sabit_duzlemler": yplanes, "warnings": ywarn},
                    "last_result": (c.outputs or {}).get("yerel_ag"),
                    "how_tr": "settings_set(cell, values={'yerel_yeniden_ag': 'otomatik'}): CAD değişikliğinden sonra "
                              "yalnız değişen bölge yeniden ağlanır, önceki ağın kalanı korunur. Tasarım bölgesini "
                              "sabitlemek: yerel_bolge_eksen + yerel_bolge_konumlar (bir ya da iki düzlem). Sonuç: hücre "
                              "çıktısı yerel_ag (kip, hücre sayıları, hucre_eslesme, onceki_ag). HPC'de ve eski "
                              "polyMesher.exe ile tam ağa döner (nedeni günlükte)."}
            except Exception:  # noqa: BLE001
                pass
        if t == "external_data":
            editors["external_data"] = {"keys": ["file", "case_dir"],
                                        "how_tr": "replace_cell_source ya da settings_set(values={'file': yol})"}
        if editors:
            out["editors"] = editors
        try:
            items, menu = self._scope_actions("cell_menu", c.uid)
            out["context_menu"] = [self._control_info(p, o) for p, o in items]
            menu.deleteLater()
        except Exception:  # noqa: BLE001
            pass
        return out

    def _set_path(self, d: dict, path: str, value) -> None:
        keys = [k for k in str(path).split(".") if k != ""]
        if not keys:
            raise RemoteOpError(f"geçersiz yol: {path!r}", "invalid", {})
        cur = d
        for k in keys[:-1]:
            nxt = cur.get(k)
            if not isinstance(nxt, dict):
                nxt = {}
                cur[k] = nxt
            cur = nxt
        cur[keys[-1]] = value

    @staticmethod
    def _unset_path(d: dict, path: str) -> bool:
        keys = [k for k in str(path).split(".") if k != ""]
        cur = d
        for k in keys[:-1]:
            cur = cur.get(k) if isinstance(cur, dict) else None
            if not isinstance(cur, dict):
                return False
        return isinstance(cur, dict) and cur.pop(keys[-1], KeyError) is not KeyError

    def t_settings_set(self, cell: str, values: dict | None = None, unset: list | None = None,
                       replace: bool = False):
        if not values and not unset and not replace:
            raise RemoteOpError("values ya da unset verin", "invalid", {})
        self._require_idle("settings_set")
        c = self._cell(cell)
        old = copy.deepcopy(c.settings or {})
        new = {} if replace else copy.deepcopy(old)
        for path, v in (values or {}).items():
            self._set_path(new, path, copy.deepcopy(v))
        missing = [p for p in (unset or []) if not self._unset_path(new, p)]
        if missing:
            raise RemoteOpError(f"silinecek yol yok: {missing}", "not_found", {"paths": missing})
        ch = live_feed.diff(old, new)
        if not ch:
            return {"cell": c.uid, "changed": [], "note_tr": "değişiklik yok"}
        uid = c.uid
        self.bridge._run_mutating("settings_set", lambda: remote_ops.execute(
            self.project, "set_cell_settings", {"cell": uid, "settings": new, "replace": True}, ctx=self.bridge._ctx()))
        self._refresh_props(uid)
        summ = [{"path": k, "old": live_feed.short(a), "new": live_feed.short(b)} for k, a, b in ch[:80]]
        self._mcp_event("settings_set", {"cell": uid, "changed": summ[:10]})
        cell_now = self.project.cells.get(uid)
        return {"cell": uid, "changed": summ, "n_changed": len(ch),
                "state": str(getattr(cell_now.state, "value", cell_now.state)) if cell_now else None,
                "undo_tr": "Geri almak: undo (ya da kullanıcı Ctrl+Z)."}

    def _refresh_props(self, uid: str) -> None:
        pr = self.win.props
        if pr.kind == "cell" and pr.key == uid:
            try:
                pr.show_item("cell", uid)
            except Exception:  # noqa: BLE001
                pass

    def t_run_location_set(self, cell: str, run_mode: str, nprocs: int | None = None):
        from workbench.core import hpc

        from .icons import norm_type
        c = self._cell(cell)
        t = norm_type(c.type)
        if t not in ("mesh", "solution"):
            raise RemoteOpError(f"{c.uid}: çalıştırma konumu yalnız Ağ ve Çözüm hücrelerinde var", "rule", {"type": t})
        if run_mode not in hpc.RUN_MODES:
            raise RemoteOpError(f"run_mode {list(hpc.RUN_MODES)} olmalı", "invalid", {})
        cores = os.cpu_count() or 1
        if run_mode == "serial":
            n = 1
        elif run_mode == "parallel":
            n = int(nprocs) if nprocs is not None else (0 if t == "mesh" else min(4, max(2, cores)))
            if t == "solution" and n < 2:
                raise RemoteOpError("Çözüm paralelde nprocs ≥ 2 olmalı", "invalid", {})
            if n < 0:
                raise RemoteOpError("nprocs ≥ 0 olmalı", "invalid", {})
        else:
            n = max(1, int(nprocs) if nprocs is not None else 16)
        res = self.t_settings_set(c.uid, {"run_mode": run_mode, "nprocs": n})
        prof = hpc.load_profile(self.c.settings) if run_mode == "hpc" else None
        res["run_location"] = hpc.describe(run_mode, n, prof)
        if run_mode == "hpc" and prof is not None:
            res["hpc_profile_warnings"] = prof.validate()
        return res

    def _app_snapshot(self) -> dict:
        s = self.c.settings
        sa = getattr(self.win, "act_show_units", None)
        return {"settings": copy.deepcopy(s.to_dict()) if hasattr(s, "to_dict") else {},
                "show_units": bool(sa.isChecked()) if sa is not None else None}

    def t_app_options_get(self):
        from workbench.core import hpc

        from .options_dialog import LABELS
        s = self.c.settings
        if s is None:
            raise RemoteOpError("Program ayarları yüklenemedi", "unavailable", {})
        opts = []
        for f in dataclasses.fields(s):
            if f.name == "extra":
                continue
            v = getattr(s, f.name)
            opts.append({"name": f.name, "label": LABELS.get(f.name, f.name), "type": type(v).__name__,
                         "value": v})
        ex = dict(getattr(s, "extra", {}) or {})
        prof = hpc.load_profile(s).to_dict()
        prof.pop("password", None)
        try:
            from workbench.core.settings import default_config_path
            cfgp = str(default_config_path())
        except Exception:  # noqa: BLE001
            cfgp = None
        return {"options": opts, "extra": {k: v for k, v in ex.items() if k not in ("recent", hpc.SETTINGS_KEY)},
                "recent": ex.get("recent", []), "units": self._units(),
                "hpc": {"profile": prof, "schedulers": list(hpc.SCHEDULERS), "auth": ["password", "key"],
                        "note_tr": "Parola ayarlara yazılmaz; HPC'ye bağlanırken kullanıcı girer."},
                "config_path": cfgp, "undo_depth": len(self.app_undo)}

    def t_app_options_set(self, options: dict | None = None, extra: dict | None = None, units: str | None = None,
                          show_units: bool | None = None, hpc: dict | None = None, save: bool = True):
        from workbench.core import hpc as hpcmod

        from .mainwindow import UNIT_SYSTEMS
        s = self.c.settings
        if s is None:
            raise RemoteOpError("Program ayarları yüklenemedi", "unavailable", {})
        if not any(x is not None for x in (options, extra, units, show_units, hpc)):
            raise RemoteOpError("değiştirilecek bir şey yok", "invalid", {})
        names = {f.name: f for f in dataclasses.fields(s)}
        for k in (options or {}):
            if k not in names or k == "extra":
                raise RemoteOpError(f"bilinmeyen seçenek: {k}", "invalid",
                                    {"options": [n for n in names if n != "extra"]})
        if units is not None and units not in dict(UNIT_SYSTEMS):
            raise RemoteOpError(f"birim sistemi {list(dict(UNIT_SYSTEMS))} olmalı", "invalid", {})
        if hpc is not None and "password" in hpc:
            raise RemoteOpError("Parola MCP ile ayarlanmaz", "rule", {})
        snap = self._app_snapshot()
        changed = []
        for k, v in (options or {}).items():
            cur = getattr(s, k)
            try:
                if isinstance(cur, bool):
                    v = v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "evet", "on", "yes")
                elif isinstance(cur, int):
                    v = int(v)
                elif isinstance(cur, dict):
                    v = dict(v)
                else:
                    v = "" if v is None else str(v)
            except (TypeError, ValueError) as exc:
                raise RemoteOpError(f"{k}: değer türü uygun değil ({exc})", "invalid", {}) from exc
            if v != cur:
                setattr(s, k, v)
                changed.append(k)
        if extra:
            ex = getattr(s, "extra", None)
            if not isinstance(ex, dict):
                s.extra = ex = {}
            for k, v in extra.items():
                if k == hpcmod.SETTINGS_KEY:
                    raise RemoteOpError("HPC profili için hpc argümanını kullanın", "invalid", {})
                if ex.get(k) != v:
                    ex[k] = v
                    changed.append(f"extra.{k}")
        if units is not None:
            for a in self.win.units_group.actions():
                if a.objectName() == f"actUnits_{units}":
                    a.setChecked(True)
            self.win._extra()["units"] = units
            changed.append("units")
        if show_units is not None:
            self.win.act_show_units.setChecked(bool(show_units))
            changed.append("show_units")
        warnings = []
        if hpc is not None:
            cur = hpcmod.load_profile(s).to_dict()
            cur.update(hpc)
            prof = hpcmod.HpcProfile.from_dict(cur)
            hpcmod.save_profile(s, prof)
            warnings = prof.validate()
            changed.append("hpc")
        self.app_undo.append(snap)
        del self.app_undo[:-20]
        saved = self._apply_app_settings(save)
        self.c.logMessage.emit("info", "MCP: program ayarları değişti — " + ", ".join(changed))
        self._mcp_event("app_options_set", {"changed": changed})
        return {"changed": changed, "saved": saved, "warnings": warnings,
                "undo_tr": "Geri almak: app_options_undo."}

    def _apply_app_settings(self, save: bool) -> bool:
        s = self.c.settings
        try:
            self.c.updater.settings = s
        except Exception:  # noqa: BLE001
            pass
        try:
            self.project.settings = s
        except Exception:  # noqa: BLE001
            pass
        if save:
            self.win._save_settings()
            return True
        return False

    def t_app_options_undo(self, save: bool = True):
        if not self.app_undo:
            raise RemoteOpError("geri alınacak program ayarı değişikliği yok", "rule", {})
        snap = self.app_undo.pop()
        s = self.c.settings
        d = snap["settings"]
        for f in dataclasses.fields(s):
            if f.name in d:
                setattr(s, f.name, copy.deepcopy(d[f.name]))
        if snap.get("show_units") is not None:
            self.win.act_show_units.setChecked(bool(snap["show_units"]))
        u = (getattr(s, "extra", {}) or {}).get("units")
        for a in self.win.units_group.actions():
            a.setChecked(a.objectName() == f"actUnits_{u}")
        saved = self._apply_app_settings(save)
        self.c.logMessage.emit("info", "MCP: program ayarları geri alındı")
        return {"undone": True, "saved": saved, "undo_depth": len(self.app_undo)}

    # ================================================================ araçlar: güncelleme / işler
    def t_update(self, scope: str = "project", target: str | None = None, design_points: list | None = None,
                 include_dx: bool | None = None):
        args = {"scope": scope, "target": target, "design_points": design_points, "include_dx": include_dx}
        res = self.bridge.handle("update", args)
        self._mcp_event("update", {"scope": scope, "target": target})
        res["hint_tr"] = "job_wait(wait_sec=40) ile finished=true olana dek bekleyin."
        return res

    def _job_state(self, lines: int) -> dict:
        lu = self.bridge.last_update
        out = {"busy": bool(self.c.busy), "busy_label": self.bridge._busy_label(), "finished": not self.c.busy,
               "last_update": ({k: v for k, v in lu.items() if k != "request"} if lu else None),
               "progress": self._progress(), "cell_jobs": self.bridge._cell_jobs(),
               "log_tail": self._log_tail(lines), "feed_seq": self._feed_seq()}
        if lu and lu.get("result") and not self.c.busy:
            out["result"] = lu.get("result")
        return out

    def t_job_wait(self, wait_sec: float = 40.0, lines: int = 20):
        n = max(0, min(int(lines), 200))
        return Deferred(lambda: not self.c.busy, lambda: self._job_state(n), max(0.0, min(float(wait_sec), 50.0)))

    def t_job_cancel(self, force: bool = False):
        res = self.bridge.handle("stop_update", {"force": bool(force)})
        self._mcp_event("job_cancel", res)
        return res

    def t_cell_log(self, cell: str, lines: int = 80, source: str = "tool"):
        c = self._cell(cell)
        job = self.c.cell_job(c.uid) if hasattr(self.c, "cell_job") else None
        if job is None:
            raise RemoteOpError(f"{c.uid} hücresinde ayrık iş kaydı yok", "not_found", {"cell": c.uid})
        watch = dict(getattr(job, "watch", None) or {})
        engine_log = Path(str(job.job_dir)) / "log.txt"
        log_path, note = engine_log, None
        if source == "tool":
            tl = watch.get("log")
            if tl and Path(str(tl)).is_file():
                log_path = Path(str(tl))
            else:
                note = "Araç logu henüz yok; motor/olay günlüğü gösteriliyor."
        n = max(1, min(int(lines), 400))
        try:
            with open(log_path, "rb") as f:
                size = f.seek(0, 2)
                f.seek(max(0, size - 512 * 1024))
                rows = f.read().decode("utf-8", errors="replace").splitlines()[-n:]
        except FileNotFoundError:
            rows, size = [], 0
        out = {"cell": c.uid, "source": "tool" if log_path != engine_log else "engine", "log_path": str(log_path),
               "size_bytes": size, "lines": rows, "job_state": str(getattr(job, "state", "")),
               "job_dir": str(job.job_dir)}
        if note:
            out["note_tr"] = note
        return out

    def t_open_cell_tool(self, cell: str, mode: str = "auto"):
        return self.bridge.handle("open_cell_tool", {"cell": cell, "mode": mode})

    def _debug_files(self, c) -> list[Path]:
        dirs = []
        try:
            dirs.append(self.project.cell_dir(c.uid, create=False))
        except Exception:  # noqa: BLE001
            pass
        job = None
        try:
            job = self.c.cell_job(c.uid)
        except Exception:  # noqa: BLE001
            pass
        if job is not None:
            for k in ("anchor", "job_dir"):
                v = getattr(job, k, None)
                if v:
                    dirs.append(Path(str(v)))
        found, seen = [], set()
        pats = ("OSCAR_debug.json", "polyMesher_debug*.json")
        for d in dirs:
            if not d or not Path(d).is_dir():
                continue
            for depth in ("", "*/", "*/*/", "*/*/*/"):
                for pat in pats:
                    for p in Path(d).glob(depth + pat):
                        rp = p.resolve()
                        if rp not in seen:
                            seen.add(rp)
                            found.append(p)
        found.sort(key=lambda p: -p.stat().st_mtime)
        return found

    @staticmethod
    def _import_from(path: Path, module: str):
        sp = str(path)
        if sp not in sys.path:
            sys.path.insert(0, sp)
        return importlib.import_module(module)

    def t_debug_report(self, cell: str, section: str = "summary"):
        c = self._cell(cell)
        files = self._debug_files(c)
        if not files:
            raise RemoteOpError(f"{c.uid}: debug raporu bulunamadı (Ağ: Hacim Ağı > Debug raporu; Çözüm: run.debug_level "
                                "on/full ile koşun)", "not_found", {"cell": c.uid})
        jp = files[0]
        try:
            data = json.loads(jp.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise RemoteOpError(f"rapor okunamadı: {exc}", "io_error", {"path": str(jp)}) from exc
        schema = str(data.get("schema") or data.get("sema") or "")
        out: dict = {"cell": c.uid, "json": str(jp), "schema": schema,
                     "files": [str(p) for p in files[:20]],
                     "age_s": round(time.time() - jp.stat().st_mtime, 1)}
        if section == "md":
            md = jp.with_suffix(".md")
            log = jp.with_suffix(".log")
            src = md if md.is_file() else log if log.is_file() else None
            out["text"] = src.read_text(encoding="utf-8", errors="replace")[-20000:] if src else None
            return out
        if section == "diagnose":
            from workbench.core.settings import app_root
            try:
                if schema.startswith("polyMesher"):
                    mod = self._import_from(app_root() / "mcp_servers" / "polymesher", "polymesher_mcp.debugreport")
                    out["diagnose"] = mod.diagnose(data)
                else:
                    keep = ("durum", "ozet", "bulgular", "plan", "sonuc", "hatalar")
                    out["diagnose"] = {k: data.get(k) for k in keep if k in data}
            except Exception as exc:  # noqa: BLE001
                out["diagnose_error"] = f"{type(exc).__name__}: {exc}"
                out["diagnose"] = {k: data.get(k) for k in ("errors", "warnings", "hatalar", "bulgular") if k in data}
            return out
        keys = list(data)[:40]
        out["keys"] = keys
        for k in ("durum", "status", "ozet", "summary", "sonuc", "result"):
            if k in data:
                out[k] = live_feed.short(data[k])
        for k in ("errors", "warnings", "hatalar", "bulgular"):
            v = data.get(k)
            if isinstance(v, list):
                out[f"n_{k}"] = len(v)
                out[k] = v[:10]
        return out

    # ================================================================ araçlar: dosya / geri al
    def t_undo(self):
        res = self.bridge.handle("undo", {})
        self._mcp_event("undo")
        return res

    def t_redo(self):
        res = self.bridge.handle("redo", {})
        self._mcp_event("redo")
        return res

    def t_project_save(self, path: str | None = None):
        res = self.bridge.handle("save", {"path": path})
        self._mcp_event("project_save", res)
        return res

    def t_project_open(self, path: str, discard_changes: bool = False):
        res = self.bridge.handle("open_project", {"path": path, "discard_changes": bool(discard_changes)})
        self._mcp_event("project_open", res)
        return res

    def t_project_new(self, discard_changes: bool = False):
        res = self.bridge.handle("new_project", {"discard_changes": bool(discard_changes)})
        self._mcp_event("project_new", res)
        return res

    def t_log_message(self, text: str, level: str = "info"):
        return self.bridge.handle("log_message", {"text": text, "level": level})

    def t_apply_operations(self, operations: list, atomic: bool = True, dry_run: bool = False):
        res = self.bridge.handle("apply_operations", {"operations": operations, "atomic": atomic, "dry_run": dry_run})
        if not dry_run:
            self._mcp_event("apply_operations", {"n": len(operations or [])})
        return res

    def schema_op(self, name: str, args: dict):
        spec = remote_ops.ACTIONS[name]
        res = self.bridge.handle(name, args)
        if spec.mutating:
            self._mcp_event(name, {k: v for k, v in args.items() if k != "settings"})
            for k in ("cell", "target"):
                if isinstance(args.get(k), str):
                    try:
                        self._refresh_props(self._cell(args[k]).uid)
                    except Exception:  # noqa: BLE001
                        pass
        return res


def install(window, start_listener: bool | None = None):
    """Canlı yayını ve (kapalı değilse) canlı MCP dinleyicisini kur; ``window._mcp_live`` / ``_live_watch``'a saklar.

    Dosya kanalı köprüsü (``_mcp_bridge``) yoksa yalnız işleyici olarak (yoklamasız) bir köprü oluşturulur.
    Hata olursa None (uygulama etkilenmez)."""
    existing = getattr(window, "_mcp_live", None)
    if existing is not None:
        return existing
    try:
        bridge = getattr(window, "_mcp_bridge", None)
        if bridge is None:
            from .mcp_bridge import McpBridge
            bridge = McpBridge(window)
            c = window.controller
            c.logMessage.connect(bridge._on_log)
            c.updateFinished.connect(bridge._on_update_finished)
            window._mcp_bridge_handler = bridge
        watcher = getattr(window, "_live_watch", None)
        if watcher is None:
            from .live_watch import LiveWatcher
            watcher = LiveWatcher(window, bridge)
            window._live_watch = watcher
        listen = (not disabled()) if start_listener is None else bool(start_listener)
        srv = LiveServer(window, bridge, watcher, listen=listen)
    except Exception as exc:  # noqa: BLE001 - canlı MCP hatası uygulamayı durdurmasın
        try:
            print(f"Canlı MCP başlatılamadı: {exc}", file=sys.stderr)
        except Exception:  # noqa: BLE001
            pass
        return None
    window._mcp_live = srv
    return srv
