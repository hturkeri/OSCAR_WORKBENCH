"""polyMesher penceresinin canlı MCP dinleyicisi (MitCad mimarisi: bilesenler/mitcad/docs/mcp.md).

Pencere açılınca 127.0.0.1'de port işletim sisteminden alınarak dinlenir; kullanıcıya özel keşif kaydı
(pmgui/mcp_live_araclar.discovery_dir) yazılır. Bağlantı ilk satırda {"pmAuth": jeton} ile kimlik doğrular, sonra
satır başına bir MCP JSON-RPC iletisi alınır/verilir. Araçlar Qt ana iş parçacığında çalışır: değişiklikler pencerede
anında görünür. `--no-mcp` ya da POLYMESHER_NO_MCP=1 dinleyiciyi kapatır.
"""
from __future__ import annotations

import base64
import copy
import hmac
import json
import os
import secrets
import sys
import tempfile
import time
import traceback
import uuid

from PyQt5 import QtCore, QtGui, QtNetwork, QtWidgets

try:
    from pmgui import mcp_live_araclar as cat
except ImportError:  # testler: aynı klasörden
    import mcp_live_araclar as cat

MAX_CLIENTS = 8
MAX_WAITING = 4
AUTH_TIMEOUT_MS = 5000
AUTH_MAX_BYTES = 4096
SETTING_KEYS = ("sizing", "local", "zones", "periodics", "layers", "volume")
SURFACE_KEYS = {"sizing", "local", "zones", "periodics"}


def disabled() -> bool:
    return "--no-mcp" in sys.argv or os.environ.get("POLYMESHER_NO_MCP", "") in ("1", "true", "on")


class _Client(QtCore.QObject):
    def __init__(self, server: "LiveServer", sock: QtNetwork.QTcpSocket):
        super().__init__(server)
        self.server, self.sock = server, sock
        self.buf = b""
        self.authed = False
        self.created = time.monotonic()
        sock.readyRead.connect(self._read)
        sock.disconnected.connect(self._gone)
        self.auth_timer = QtCore.QTimer(self, singleShot=True, interval=AUTH_TIMEOUT_MS)
        self.auth_timer.timeout.connect(lambda: self.close())
        self.auth_timer.start()

    def send(self, obj: dict):
        if self.sock.state() == QtNetwork.QAbstractSocket.ConnectedState:
            self.sock.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
            self.sock.flush()

    def close(self):
        try:
            self.sock.disconnectFromHost()
        except RuntimeError:
            pass

    def _gone(self):
        self.server._drop(self)

    def _read(self):
        self.buf += bytes(self.sock.readAll())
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

    def _auth(self, msg):
        tok = str((msg or {}).get(cat.AUTH_KEY) or "") if isinstance(msg, dict) else ""
        a = QtCore.QCryptographicHash.hash(tok.encode(), QtCore.QCryptographicHash.Sha256)
        b = QtCore.QCryptographicHash.hash(self.server.token.encode(), QtCore.QCryptographicHash.Sha256)
        ok = hmac.compare_digest(bytes(a), bytes(b))
        if not ok:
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
    """Pencereye bağlı MCP dinleyicisi; `LiveServer(win)` ile başlar, `stop()` ile kaydı siler."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.g = sys.modules[type(win).__module__]          # polymesher_gui modülü (TASKS, T_*, ayar yardımcıları)
        self.token = secrets.token_hex(32)
        self.instance = uuid.uuid4().hex[:12]
        self.activated_ms = int(time.time() * 1000)
        self.clients: list[_Client] = []
        self.undo: list[dict] = []
        self.waits: list[tuple] = []                        # (client, id, deadline, lines)
        self.last_error = {"text": None, "t": 0.0}
        self._record_sig = None
        self.srv = QtNetwork.QTcpServer(self)
        self.srv.newConnection.connect(self._accept)
        if not self.srv.listen(QtNetwork.QHostAddress(QtNetwork.QHostAddress.LocalHost), 0):
            raise RuntimeError("MCP dinleyicisi açılamadı: " + self.srv.errorString())
        self.port = int(self.srv.serverPort())
        self.record_path = cat.discovery_dir() / f"{self.instance}.json"
        self._wrap_error()
        win.installEventFilter(self)
        self._write_record(force=True)
        self.timer = QtCore.QTimer(self, interval=300)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        self._cleanup_stale()
        try:
            win.log(f"Canlı MCP dinleyicisi açık (127.0.0.1:{self.port}, örnek {self.instance}).")
        except Exception:  # noqa: BLE001
            pass

    # ---------------------------------------------------------------- keşif kaydı
    def _record(self) -> dict:
        w = self.win
        return {"instance": self.instance, "pid": os.getpid(), "host": "127.0.0.1", "port": self.port,
                "token": self.token, "activated_ms": self.activated_ms,
                "title": w.windowTitle().replace("[*]", "").strip(),
                "project": getattr(w, "project_file", "") or "",
                "geometry": (getattr(w, "state", {}) or {}).get("geometry", ""),
                "clients": [getattr(c, "client_name", "") for c in self.clients if c.authed],
                "app": "polyMesher", "protocol": cat.PROTOCOL_VERSION}

    def _write_record(self, force=False):
        rec = self._record()
        sig = json.dumps({k: v for k, v in rec.items() if k != "token"}, sort_keys=True)
        if not force and sig == self._record_sig:
            return
        d = self.record_path.parent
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

    def _cleanup_stale(self):
        for r in cat.read_records():
            try:
                if r.get("instance") != self.instance and not cat.pid_alive(int(r.get("pid") or 0)):
                    os.remove(r["_path"])
            except Exception:  # noqa: BLE001
                pass

    def stop(self):
        self.timer.stop()
        for c in list(self.clients):
            c.close()
        self.srv.close()
        try:
            os.remove(self.record_path)
        except OSError:
            pass

    def eventFilter(self, obj, ev):
        if obj is self.win and ev.type() == QtCore.QEvent.WindowActivate:
            self.activated_ms = int(time.time() * 1000)
            self._write_record()
        return False

    # ---------------------------------------------------------------- bağlantılar
    def n_authed(self):
        return sum(1 for c in self.clients if c.authed)

    def _accept(self):
        while self.srv.hasPendingConnections():
            s = self.srv.nextPendingConnection()
            waiting = [c for c in self.clients if not c.authed]
            if len(waiting) >= MAX_WAITING:
                waiting[0].close()
            self.clients.append(_Client(self, s))

    def _drop(self, c):
        if c in self.clients:
            self.clients.remove(c)
            self.waits = [w for w in self.waits if w[0] is not c]
            self._write_record()

    def _tick(self):
        self._write_record()
        now = time.monotonic()
        keep = []
        for c, rid, deadline, lines in self.waits:
            busy = self.win.proc is not None
            if not busy or now >= deadline:
                st = self.state(lines)
                st["finished"] = not busy
                c.send({"jsonrpc": "2.0", "id": rid, "result": self._text(st)})
            else:
                keep.append((c, rid, deadline, lines))
        self.waits = keep

    def _wrap_error(self):
        orig = self.win._error
        le = self.last_error

        def _error(text):
            le["text"], le["t"] = str(text), time.time()
            return orig(text)
        self.win._error = _error

    # ---------------------------------------------------------------- MCP
    @staticmethod
    def _text(obj, is_error=False) -> dict:
        r = {"content": [{"type": "text", "text": obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False,
                                                                                               indent=1, default=str)}]}
        if is_error:
            r["isError"] = True
        return r

    def handle(self, client: _Client, msg: dict):
        if not isinstance(msg, dict):
            return
        mid, method = msg.get("id"), msg.get("method")
        if method is None:                                   # istemciden yanıt: yok sayılır
            return
        if mid is None:                                      # bildirim
            return
        try:
            if method == "initialize":
                res = {"protocolVersion": cat.PROTOCOL_VERSION,
                       "capabilities": {"tools": {"listChanged": False}},
                       "serverInfo": {"name": cat.SERVER_NAME, "version": cat.SERVER_VERSION},
                       "instructions": cat.INSTRUCTIONS}
            elif method == "ping":
                res = {}
            elif method == "tools/list":
                res = {"tools": cat.TOOLS}
            elif method in ("resources/list", "resources/templates/list", "prompts/list"):
                res = {method.split("/")[0] if method != "resources/templates/list" else "resourceTemplates": []}
            elif method == "tools/call":
                p = msg.get("params") or {}
                name, args = p.get("name"), p.get("arguments") or {}
                if name not in cat.TOOL_NAMES:
                    res = self._text(f"bilinmeyen araç: {name}", True)
                elif name == "job_wait":
                    lines = int(args.get("lines") or 40)
                    wait = max(0.0, min(50.0, float(args.get("wait_sec", 40))))
                    self.waits.append((client, mid, time.monotonic() + wait, lines))
                    self._tick()
                    return
                else:
                    try:
                        out = getattr(self, "t_" + name)(**args)
                        res = out if isinstance(out, dict) and "content" in out else self._text(out)
                    except Exception as exc:  # noqa: BLE001
                        res = self._text(f"{type(exc).__name__}: {exc}", True)
            else:
                client.send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"no method {method}"}})
                return
            client.send({"jsonrpc": "2.0", "id": mid, "result": res})
        except Exception as exc:  # noqa: BLE001
            client.send({"jsonrpc": "2.0", "id": mid,
                         "error": {"code": -32603, "message": f"{exc}", "data": traceback.format_exc()[-1500:]}})

    # ---------------------------------------------------------------- yardımcılar
    def _tasks(self):
        return {n: i for i, n in enumerate(cat.TASK_NAMES)}

    def _console(self):
        try:
            return self.win.console.toPlainText().splitlines()
        except Exception:  # noqa: BLE001
            return (getattr(self.win, "_out", "") or "").splitlines()

    def state(self, lines=30) -> dict:
        w, g = self.win, self.g
        st = getattr(w, "state", {}) or {}
        statuses = {}
        for n, i in self._tasks().items():
            try:
                statuses[n] = str(w.display_status(i)) if hasattr(w, "display_status") else str(w.status[i])
            except Exception:  # noqa: BLE001
                statuses[n] = str(w.status[i])
        row = w.task_list.currentRow() if hasattr(w, "task_list") else -1
        job = getattr(w, "_job", None)
        return {"instance": self.instance, "window_title": w.windowTitle(),
                "project": getattr(w, "project_file", ""), "geometry": st.get("geometry"),
                "workdir": st.get("workdir"),
                "geometry_loaded": bool(getattr(w, "faces", None)), "n_faces": len(getattr(w, "faces", {}) or {}),
                "volumes": [v if isinstance(v, (int, float, str)) else str(v) for v in (getattr(w, "volumes", []) or [])][:20],
                "current_task": cat.TASK_NAMES[row] if 0 <= row < len(cat.TASK_NAMES) else None,
                "task_status": statuses, "busy": w.proc is not None,
                "job": ({"label": job.get("label"), "elapsed_s": self._elapsed(job.get("t0"))}
                        if isinstance(job, dict) and w.proc is not None else None),
                "display_mode": ["cad", "surface", "volume"][w.display_mode.currentIndex()]
                if hasattr(w, "display_mode") else None,
                "quality": (w.lbl_quality.text().split("\ntime ")[0][:2500] if hasattr(w, "lbl_quality") else None),
                "undo_depth": len(self.undo), "undo_label": self.undo[-1]["label"] if self.undo else None,
                "last_error": self.last_error["text"],
                "log_tail": self._console()[-int(lines):] if lines else []}

    @staticmethod
    def _elapsed(t0):
        """İşin süresi: t0 time.time() ya da time.monotonic() / perf_counter olabilir."""
        if not isinstance(t0, (int, float)):
            return None
        for now in (time.time(), time.monotonic(), time.perf_counter()):
            d = now - t0
            if 0 <= d < 7 * 86400:
                return round(d, 1)
        return None

    def _goto(self, task):
        t = self._tasks()
        if task not in t:
            raise ValueError(f"bilinmeyen görev: {task}")
        self.win._goto_task(t[task])

    def _refresh(self):
        w = self.win
        was, w._loading = w._loading, True
        try:
            w._refresh_all()
        finally:
            w._loading = was
        try:
            w._queue_all_boi()
        except Exception:  # noqa: BLE001
            pass
        w._refresh_tasks()
        w._redraw()

    # ---------------------------------------------------------------- araçlar
    def t_ui_state(self, lines=30):
        return self.state(lines)

    def t_project_get(self, faces=False):
        w = self.win
        s = w.state
        zones = [{"name": z["name"], "type": z["type"], "n_faces": len(z.get("faces", [])),
                  **({"faces": z.get("faces", [])} if faces else {})} for z in s.get("zones", [])]
        return {"project": w.project_file, "geometry": s.get("geometry"), "unit": s.get("unit"),
                "sizing": s.get("sizing"), "local": s.get("local"), "zones": zones, "periodics": s.get("periodics"),
                "layers": s.get("layers"), "volume": s.get("volume"),
                "task_status": dict(zip(cat.TASK_NAMES, map(str, w.status))),
                "volumes_of_faces": len(set((getattr(w, "facevol", {}) or {}).values())) or None}

    def t_settings_set(self, sizing=None, layers=None, volume=None, local=None, zones=None, periodics=None,
                       save=True, label=None):
        w, g = self.win, self.g
        if w.proc is not None:
            raise RuntimeError("bir iş çalışıyor: ayarlar iş bitince değiştirilebilir (job_wait / job_cancel)")
        given = {k: v for k, v in (("sizing", sizing), ("layers", layers), ("volume", volume), ("local", local),
                                   ("zones", zones), ("periodics", periodics)) if v is not None}
        if not given:
            raise ValueError("değiştirilecek ayar yok")
        snap = {"label": label or ("Ayar: " + ", ".join(given)),
                "state": {k: copy.deepcopy(w.state.get(k)) for k in SETTING_KEYS},
                "status": list(w.status)}
        for k in ("sizing", "layers", "volume"):
            if k in given:
                if not isinstance(given[k], dict):
                    raise ValueError(f"{k} bir nesne olmalı")
                merged = dict(w.state.get(k) or {})
                merged.update(given[k])
                if k == "sizing":
                    merged = g.run_settings.normalize_sizing(merged)
                elif k == "layers":
                    merged = g.bl_settings.normalize_layers(merged)
                else:
                    merged.update(g.run_settings.normalize_volume(merged))
                w.state[k] = merged
        for k in ("local", "zones", "periodics"):
            if k in given:
                if not isinstance(given[k], list):
                    raise ValueError(f"{k} bir liste olmalı")
                v = copy.deepcopy(given[k])
                if k == "local":
                    for l in v:
                        if l.get("kind") == "boi":
                            l.setdefault("source", "box")
                w.state[k] = v
        T = self._tasks()
        if set(given) & SURFACE_KEYS:
            for t in ("surface", "layers", "volume"):
                if w.status[T[t]] == "done":
                    w.status[T[t]] = "stale"
        elif "layers" in given:
            for t in ("layers", "volume"):
                if w.status[T[t]] == "done":
                    w.status[T[t]] = "stale"
        elif "volume" in given and w.status[T["volume"]] == "done":
            w.status[T["volume"]] = "stale"
        for k, t in (("zones", "zones"), ("periodics", "periodic"), ("local", "local")):
            if k in given and w.status[T[t]] == "todo" and (given[k] or k != "zones"):
                w.status[T[t]] = "done"
        self.undo.append(snap)
        del self.undo[:-50]
        self._refresh()
        w.log(f"[MCP] {snap['label']}")
        saved = self._save() if save else False
        return {"applied": sorted(given), "saved": saved, "undo_label": snap["label"],
                "task_status": dict(zip(cat.TASK_NAMES, map(str, w.status)))}

    def t_settings_undo(self, save=True):
        w = self.win
        if not self.undo:
            raise RuntimeError("geri alınacak adım yok")
        if w.proc is not None:
            raise RuntimeError("bir iş çalışıyor")
        snap = self.undo.pop()
        for k, v in snap["state"].items():
            w.state[k] = v
        w.status[:] = snap["status"]
        self._refresh()
        w.log(f"[MCP] Geri alındı: {snap['label']}")
        return {"undone": snap["label"], "saved": self._save() if save else False,
                "undo_depth": len(self.undo)}

    def _save(self):
        w = self.win
        if not w.project_file:
            return False
        w._save_project()
        return True

    def t_project_save(self):
        if not self._save():
            raise RuntimeError("projenin dosyası yok (arayüzde Farklı Kaydet ile bir kez kaydedin)")
        return {"saved": self.win.project_file}

    def t_task_select(self, task):
        self._goto(task)
        self._front()
        return self.state(5)

    def _front(self):
        w = self.win
        if w.isMinimized():
            w.showNormal()
        w.raise_()

    # düğmeler (polymesher_mcp/gui_launcher.py ile aynı eşleme)
    @staticmethod
    def _norm(s):
        return " ".join((s or "").replace("&", "").split()).casefold()

    def _pages(self, task):
        out = []
        t = self._tasks()
        if task in t:
            for st in (getattr(self.win, "action_stack", None), getattr(self.win, "stack", None)):
                try:
                    out.append(st.widget(t[task]))
                except Exception:  # noqa: BLE001
                    pass
        return [p for p in out if p is not None]

    @staticmethod
    def _inside(wd, root):
        p = wd
        while p is not None:
            if p is root:
                return True
            p = p.parentWidget()
        return False

    def t_controls_list(self, task=None):
        if task:
            self._goto(task)
        roots = self._pages(task)
        out = []
        for b in self.win.findChildren(QtWidgets.QAbstractButton):
            if isinstance(b, (QtWidgets.QCheckBox, QtWidgets.QRadioButton)) or not (b.text() or b.accessibleName()):
                continue
            if roots and not any(self._inside(b, r) for r in roots):
                continue
            if not roots and not b.isVisible():
                continue
            out.append({"text": b.text().replace("&", ""), "name": b.accessibleName(), "enabled": b.isEnabled(),
                        "tooltip": (b.toolTip() or "")[:200]})
        if task is None:
            for key, a in (getattr(self.win, "act", {}) or {}).items():
                out.append({"action_key": key, "text": a.text().replace("&", ""), "enabled": a.isEnabled()})
        return {"controls": out[:200]}

    def t_control_click(self, target, task=None):
        if task:
            self._goto(task)
        h = self._norm(target)
        acts = getattr(self.win, "act", {}) or {}
        n0 = len(self._console())
        self.last_error["text"] = None
        if target in acts:
            a = acts[target]
            if not a.isEnabled():
                raise RuntimeError(f"'{target}' eylemi şu an pasif: {a.toolTip()}")
            a.trigger()
            clicked = {"kind": "action", "key": target}
        else:
            roots = self._pages(task)
            cand = []
            for b in self.win.findChildren(QtWidgets.QAbstractButton):
                tx, nm = self._norm(b.text()), self._norm(b.accessibleName())
                if h in (tx, nm) or (len(h) > 3 and h in nm):
                    score = (2 if any(self._inside(b, r) for r in roots) else 0) + (1 if b.isVisible() else 0) + \
                        (1 if h in (tx, nm) else 0)
                    cand.append((score, b))
            if not cand:
                for key, a in acts.items():
                    if self._norm(a.text()) == h:
                        if not a.isEnabled():
                            raise RuntimeError(f"'{a.text()}' eylemi şu an pasif: {a.toolTip()}")
                        a.trigger()
                        cand = None
                        clicked = {"kind": "action", "key": key}
                        break
                else:
                    raise RuntimeError(f"'{target}' bulunamadı; controls_list ile bakın")
            if cand:
                cand.sort(key=lambda x: -x[0])
                b = cand[0][1]
                if not b.isEnabled():
                    raise RuntimeError(f"'{b.text()}' düğmesi şu an pasif: {b.toolTip()}")
                b.click()
                clicked = {"kind": "button", "text": b.text().replace("&", "")}
        res = self.state(10)
        res["clicked"] = clicked
        res["console_new"] = self._console()[n0:][-60:]
        if self.last_error["text"]:
            res["dialog_error"] = self.last_error["text"]
        return res

    def t_generate(self, kind):
        w = self.win
        if w.proc is not None:
            raise RuntimeError("bir iş zaten çalışıyor")
        if not getattr(w, "faces", None):
            raise RuntimeError("geometri henüz yüklenmedi")
        self.last_error["text"] = None
        self._goto("surface" if kind == "surface" else "volume")
        (w.generate_surface if kind == "surface" else w.generate_volume)()
        if w.proc is None and self.last_error["text"]:
            raise RuntimeError("iş başlamadı: " + self.last_error["text"])
        self._front()
        st = self.state(10)
        st["started"] = w.proc is not None
        return st

    def t_job_cancel(self):
        if self.win.proc is None:
            return {"cancelled": False, "note": "çalışan iş yok"}
        self.win.cancel_job()
        return {"cancelled": True}

    def t_view_camera(self, view="fit"):
        v = self.win.viewer
        if view == "fit":
            v.fit()
        else:
            v.view(view.upper() if view != "iso" else "iso")
        return {"view": view}

    def t_display_mode(self, mode):
        self.win.display_mode.setCurrentIndex(["cad", "surface", "volume"].index(mode))
        return {"display_mode": mode}

    def t_ui_screenshot(self, target="view", max_size=1280, format="jpeg"):
        w = self.win
        if target == "view":
            fd, path = tempfile.mkstemp(suffix=".png")
            os.close(fd)
            try:
                w.viewer.screenshot(path)
                img = QtGui.QImage(path)
            finally:
                try:
                    os.remove(path)
                except OSError:
                    pass
        else:
            scr = w.screen() if hasattr(w, "screen") else QtWidgets.QApplication.primaryScreen()
            img = scr.grabWindow(int(w.winId())).toImage()
        if img.isNull():
            raise RuntimeError("görüntü alınamadı")
        m = int(max_size)
        if max(img.width(), img.height()) > m:
            img = img.scaled(m, m, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
        ba = QtCore.QByteArray()
        buf = QtCore.QBuffer(ba)
        buf.open(QtCore.QIODevice.WriteOnly)
        fmt = "JPG" if format == "jpeg" else "PNG"
        img.save(buf, fmt, 88 if fmt == "JPG" else -1)
        return {"content": [{"type": "image", "data": base64.b64encode(bytes(ba)).decode("ascii"),
                             "mimeType": "image/jpeg" if fmt == "JPG" else "image/png"},
                            {"type": "text", "text": json.dumps({"target": target, "width": img.width(),
                                                                 "height": img.height()})}]}
