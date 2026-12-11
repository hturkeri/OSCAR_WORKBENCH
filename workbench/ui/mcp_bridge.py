"""MCP canlı kip köprüsü: açık MiHAD penceresini dosya kanalı üzerinden MCP sunucusuna bağlar.

Protokolün iki ucu ``workbench.core.remote_channel``'dadır; burada yalnız ``QTimer`` ile yoklama ve GUI iş
parçacığında çalışan işleyici (``McpBridge.handle``) bulunur. Şema işlemleri ``workbench.core.remote_ops``
üzerinden yürür; değiştirici işlemler ``ProjectController._op`` içinde çalıştığı için kullanıcı her işlemi
Ctrl+Z ile geri alabilir. Ayrıntılar: ``mcp_servers/workbench/docs/MIMARI_PLAN.md`` §5.
"""
from __future__ import annotations

import collections
import json
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication

from workbench.core import remote_channel, remote_ops
from workbench.core.remote_ops import OpContext, RemoteOpError

POLL_MS = 100
HEARTBEAT_MS = 2000
LOG_RING = 500

# köprüye özgü eylemler ve izinli argümanları (zorunlular ayrıca denetlenir)
BRIDGE_ACTIONS: dict[str, dict] = {
    "status": {"args": ("log_lines",), "required": ()},
    "open_project": {"args": ("path", "discard_changes"), "required": ("path",)},
    "new_project": {"args": ("discard_changes",), "required": ()},
    "save": {"args": ("path",), "required": ()},
    "undo": {"args": (), "required": ()},
    "redo": {"args": (), "required": ()},
    "fit_view": {"args": (), "required": ()},
    "screenshot": {"args": ("path", "target"), "required": ()},
    "update": {"args": ("scope", "target", "design_points", "include_dx"), "required": ("scope",)},
    "stop_update": {"args": ("force",), "required": ()},
    "open_cell_tool": {"args": ("cell", "mode"), "required": ("cell",)},
    "log_message": {"args": ("text", "level"), "required": ("text",)},
    "apply_operations": {"args": ("operations", "atomic", "dry_run"), "required": ("operations",)},
}

_LEVELS = ("info", "warning", "error")


def _check_args(action: str, args: dict, allowed, required) -> None:
    unknown = sorted(set(args) - set(allowed))
    if unknown:
        raise RemoteOpError(f"{action}: bilinmeyen argüman(lar): {', '.join(unknown)}", "invalid",
                            {"unknown": unknown, "allowed": list(allowed)})
    missing = [k for k in required if args.get(k) in (None, "")]
    if missing:
        raise RemoteOpError(f"{action}: zorunlu argüman eksik: {', '.join(missing)}", "invalid",
                            {"missing": missing})


def _bool_arg(action: str, args: dict, key: str, default: bool) -> bool:
    v = args.get(key, default)
    if v is None:
        return default
    if not isinstance(v, bool):
        raise RemoteOpError(f"{action}: '{key}' mantıksal (true/false) olmalı", "invalid", {"arg": key})
    return v


class McpBridge(QObject):
    """MiHAD penceresi ile MCP sunucusu arasındaki canlı kanal (GUI iş parçacığında)."""

    def __init__(self, window, state_dir: str | os.PathLike | None = None, poll_ms: int = POLL_MS, parent=None):
        super().__init__(parent if parent is not None else window)
        self.window = window
        self.controller = window.controller
        self.state_dir = remote_channel.state_dir(state_dir)
        self.server = remote_channel.ChannelServer(self.state_dir)
        self.poll_ms = int(poll_ms)
        self.log_ring: collections.deque[str] = collections.deque(maxlen=LOG_RING)
        self.last_update: dict | None = None
        self._update_no = 0
        self._started = False
        self._polling = False
        self._poll_error_logged = False
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(self.poll_ms)
        self._poll_timer.timeout.connect(self._poll)
        self._hb_timer = QTimer(self)
        self._hb_timer.setInterval(HEARTBEAT_MS)
        self._hb_timer.timeout.connect(self._heartbeat)
        self._connections: list[tuple] = []

    # ------------------------------------------------------------------ yaşam döngüsü
    @property
    def project(self):
        return self.controller.project

    @property
    def channel_dir(self) -> Path:
        for name in ("kanal", "channel_dir", "channel", "kdir"):
            v = getattr(self.server, name, None)
            if isinstance(v, (str, os.PathLike)):
                return Path(v)
        pid = getattr(self.server, "pid", None) or os.getpid()
        return Path(self.state_dir) / "gui" / "kanal" / str(pid)

    def start(self) -> None:
        if self._started:
            return
        try:
            self.server.cleanup_stale()
        except Exception:  # noqa: BLE001 - kalıntı temizliği başarısızsa da köprü çalışsın
            pass
        self.server.register(self._session_info())
        self._started = True
        c = self.controller
        self._connect(c.projectReplaced, self._on_project_replaced)
        self._connect(c.busyChanged, self._on_busy_changed)
        self._connect(c.updateFinished, self._on_update_finished)
        self._connect(c.logMessage, self._on_log)
        app = QApplication.instance()
        if app is not None:
            self._connect(app.aboutToQuit, self.stop)
        self._poll_timer.start()
        self._hb_timer.start()
        self._check_mcp_lock()

    def stop(self) -> None:
        if not self._started:
            return
        self._started = False
        self._poll_timer.stop()
        self._hb_timer.stop()
        for sig, slot in self._connections:
            try:
                sig.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        self._connections.clear()
        try:
            self.server.close()
        except Exception:  # noqa: BLE001
            pass

    def _connect(self, signal, slot) -> None:
        signal.connect(slot)
        self._connections.append((signal, slot))

    # ------------------------------------------------------------------ oturum kaydı
    def _busy_label(self) -> str:
        c = self.controller
        return str(getattr(c, "_label", "") or "") if c.busy else ""

    def _session_fields(self) -> dict:
        c = self.controller
        p = c.project
        path = getattr(p, "path", None)
        try:
            title = self.window.windowTitle()
        except RuntimeError:
            title = ""
        return {"project_path": str(path) if path else None,
                "project_name": str(getattr(p, "name", "") or (path.stem if path else "Adsız")),
                "dirty": bool(c.dirty), "busy": bool(c.busy), "busy_label": self._busy_label(),
                "title": title}

    def _session_info(self) -> dict:
        from workbench.core.settings import app_root
        info = {"api": getattr(remote_channel, "API", 1)}
        info.update(self._session_fields())
        info["app_root"] = str(app_root())
        info["fake_engines"] = bool(getattr(self.controller.engines, "fake", False)) or \
            os.environ.get("MTAGWB_FAKE_ENGINES") == "1"
        return info

    def _heartbeat(self) -> None:
        if not self._started:
            return
        try:
            self.server.heartbeat(**self._session_fields())
        except Exception:  # noqa: BLE001 - kalp atışı yazılamazsa sonraki tikte yeniden denenir
            pass

    # ------------------------------------------------------------------ sinyaller
    def _on_project_replaced(self) -> None:
        self._heartbeat()
        self._check_mcp_lock()

    def _on_busy_changed(self, _on) -> None:
        self._heartbeat()

    def _on_update_finished(self, ok) -> None:
        lu = self.last_update
        if lu is not None and lu.get("running"):
            cancel = getattr(self.controller, "_cancel", None)
            lu["running"] = False
            lu["ok"] = bool(ok)
            lu["cancelled"] = bool(cancel is not None and cancel.is_set())
            lu["ended_ts"] = time.time()
        self._heartbeat()

    def _on_log(self, level, text) -> None:
        stamp = time.strftime("%H:%M:%S")
        for line in (str(text).splitlines() or [""]):
            self.log_ring.append(f"{stamp} [{level}] {line}")

    def _check_mcp_lock(self) -> None:
        """Açılan projede etkin bir MCP kilidi (dosya kipi güncelleme işi) varsa kullanıcıyı uyar (§9 karar 12)."""
        path = getattr(self.project, "path", None)
        if not path:
            return
        lock = Path(str(path) + ".mcp.lock")
        try:
            if not lock.is_file():
                return
            info = json.loads(lock.read_text(encoding="utf-8") or "{}")
        except (OSError, ValueError):
            return
        pid = info.get("pid")
        try:
            alive = bool(pid) and remote_channel.pid_alive(int(pid))
        except Exception:  # noqa: BLE001
            alive = False
        if not alive:
            return
        if info.get("purpose") == "job":
            msg = (f"Bu proje için MCP güncelleme işi çalışıyor (iş: {info.get('job_id') or '?'}). "
                   "İş bitince proje dosyası üzerine yazılacak; burada yaptığınız değişiklikleri kaydetmeyin "
                   "ya da önce işi iptal edin.")
        else:
            msg = "Bu proje şu anda bir MCP sunucusu tarafından yazılıyor; kaydetmeden önce yeniden açın."
        self.controller.logMessage.emit("warning", msg)

    # ------------------------------------------------------------------ yoklama
    def _poll(self) -> None:
        if self._polling or not self._started:
            return
        self._polling = True
        try:
            self.server.poll_once(self.handle)
            self._poll_error_logged = False
        except Exception as exc:  # noqa: BLE001 - kanal hatası uygulamayı durdurmasın
            if not self._poll_error_logged:
                self._poll_error_logged = True
                try:
                    self.controller.logMessage.emit("warning", f"MCP kanalı okunamadı: {exc}")
                except RuntimeError:
                    pass
        finally:
            self._polling = False

    # ------------------------------------------------------------------ işleyici
    def _ctx(self) -> OpContext:
        c = self.controller
        return OpContext(engines=c.engines, settings=c.settings)

    def _modal_open(self) -> bool:
        return QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None

    def _require_idle(self, action: str, modal: bool = True) -> None:
        c = self.controller
        if c.busy:
            label = self._busy_label()
            raise RemoteOpError(f"MiHAD Workbench meşgul ({label or 'güncelleme'} sürüyor); '{action}' şimdi yapılamaz",
                                "busy", {"busy_label": label})
        if modal and self._modal_open():
            raise RemoteOpError("MiHAD Workbench'te açık bir iletişim kutusu var; kullanıcı kapatana kadar şema değiştirilemez",
                                "gui_modal", {})

    def handle(self, action: str, args: dict | None) -> dict:
        """Tek isteği GUI iş parçacığında yürüt. Hata: ``RemoteOpError``."""
        if args is None:
            args = {}
        if not isinstance(args, dict):
            raise RemoteOpError("Argümanlar bir sözlük olmalı", "invalid", {})
        action = str(action or "")
        if action in BRIDGE_ACTIONS:
            spec = BRIDGE_ACTIONS[action]
            args = {k: v for k, v in args.items() if v is not None}     # remote_ops ile aynı: None = verilmedi
            _check_args(action, args, spec["args"], spec["required"])
            return getattr(self, f"_a_{action}")(args)
        spec = remote_ops.ACTIONS.get(action)
        if spec is None:
            raise RemoteOpError(f"Bilinmeyen eylem: {action}", "invalid", {"action": action})
        if not spec.mutating:
            return remote_ops.execute(self.project, action, args, ctx=self._ctx())
        self._require_idle(action)
        return self._run_mutating(action, lambda: remote_ops.execute(self.project, action, args, ctx=self._ctx()))

    def _run_mutating(self, action: str, fn) -> dict:
        """fn'i ``controller._op`` içinde (tek geri al adımı) yürüt; hatada geri al kaydı oluşmaz."""
        c = self.controller
        box: dict = {}

        def run():
            try:
                box["res"] = fn()
            except BaseException as exc:  # noqa: BLE001 - _op Mesajlar'a yazsın, köprü yanıta taşısın
                box["exc"] = exc
                raise
            return box["res"]
        n_undo = len(c._undo)
        c._op(f"MCP: {action}", run)
        exc = box.get("exc")
        if exc is not None:
            if isinstance(exc, RemoteOpError):
                raise exc
            raise RemoteOpError(f"Beklenmeyen hata: {type(exc).__name__}: {exc}", "internal",
                                {"type": type(exc).__name__}) from exc
        if "res" not in box:          # _op hiç çağırmadı (ör. arada meşgul oldu)
            raise RemoteOpError("İşlem yapılamadı (MiHAD Workbench meşgul)", "busy", {"busy_label": self._busy_label()})
        res = box["res"]
        self._drop_noop_undo(n_undo)
        self._announce(action, res)
        self._heartbeat()
        return res

    def _drop_noop_undo(self, n_before: int) -> None:
        """Modeli değiştirmeyen işlemin bıraktığı boş geri al adımını kaldır."""
        c = self.controller
        if len(c._undo) <= n_before:
            return
        try:
            if c._undo[-1] == c._snapshot():
                c._undo.pop()
                c.undoChanged.emit()
        except Exception:  # noqa: BLE001
            pass

    def _announce(self, action: str, res) -> None:
        text = f"MCP: {action}"
        summ = _summarize(action, res)
        if summ:
            text += f" — {summ}"
        self.controller.logMessage.emit("info", text)
        self.controller.statusMessage.emit(text)

    # ------------------------------------------------------------------ köprü eylemleri
    def _a_apply_operations(self, args: dict) -> dict:
        ops = args.get("operations")
        if not isinstance(ops, list):
            raise RemoteOpError("apply_operations: 'operations' bir liste olmalı", "invalid", {})
        atomic = _bool_arg("apply_operations", args, "atomic", True)
        dry_run = _bool_arg("apply_operations", args, "dry_run", False)
        if dry_run:
            self._require_idle("apply_operations", modal=False)
            return remote_ops.apply_operations(self.project, ops, atomic=atomic, dry_run=True, ctx=self._ctx())
        self._require_idle("apply_operations")
        return self._run_mutating("apply_operations", lambda: remote_ops.apply_operations(
            self.project, ops, atomic=atomic, dry_run=False, ctx=self._ctx()))

    def _a_status(self, args: dict) -> dict:
        n = args.get("log_lines", 20)
        if n is None:
            n = 20
        if not isinstance(n, int) or isinstance(n, bool) or not 0 <= n <= 200:
            raise RemoteOpError("status: 'log_lines' 0–200 arası tam sayı olmalı", "invalid", {"arg": "log_lines"})
        c = self.controller
        p = c.project
        try:
            brief = remote_ops.describe_project(p, "brief")
        except Exception:  # noqa: BLE001
            brief = {}
        f = self._session_fields()
        return {"pid": os.getpid(), "project_path": f["project_path"], "project_name": f["project_name"],
                "dirty": f["dirty"], "busy": f["busy"], "busy_label": f["busy_label"],
                "can_undo": bool(c.can_undo()), "can_redo": bool(c.can_redo()), "modal": self._modal_open(),
                "open_edits": self._open_edits(), "open_watchers": self._open_watchers(),
                "cell_jobs": self._cell_jobs(),
                "last_update": dict(self.last_update) if self.last_update else None,
                "log": list(self.log_ring)[-n:] if n else [],
                "counts": brief.get("counts", {}), "state_summary": brief.get("state_summary", {})}

    def _open_edits(self) -> list[str]:
        out = []
        for uid, entry in list(getattr(self.controller, "_edits", {}).items()):
            try:
                if entry[0].poll() is None:
                    out.append(uid)
            except Exception:  # noqa: BLE001
                continue
        return out

    def _open_watchers(self) -> list[str]:
        fn = getattr(self.controller, "open_watchers", None)
        try:
            return list(fn()) if callable(fn) else []
        except Exception:  # noqa: BLE001
            return []

    def _cell_jobs(self) -> list[dict]:
        fn = getattr(self.controller, "cell_jobs", None)
        try:
            return list(fn()) if callable(fn) else []
        except Exception:  # noqa: BLE001 - iş kayıtları okunamazsa durum yine dönsün
            return []

    def _guard_discard(self, action: str, args: dict) -> None:
        self._require_idle(action)
        discard = _bool_arg(action, args, "discard_changes", False)
        c = self.controller
        if c.dirty and c.project.systems and not discard:
            raise RemoteOpError("Projede kaydedilmemiş değişiklikler var; önce save ile kaydedin ya da "
                                "discard_changes=true verin", "conflict",
                                {"project_path": self._session_fields()["project_path"]})

    def _project_result(self) -> dict:
        f = self._session_fields()
        try:
            counts = remote_ops.describe_project(self.project, "brief").get("counts", {})
        except Exception:  # noqa: BLE001
            counts = {}
        return {"project_path": f["project_path"], "project_name": f["project_name"], "dirty": f["dirty"],
                "counts": counts}

    def _a_open_project(self, args: dict) -> dict:
        self._guard_discard("open_project", args)
        path = Path(str(args["path"])).expanduser()
        if not path.is_file():
            raise RemoteOpError(f"Proje dosyası bulunamadı: {path}", "not_found", {"path": str(path)})
        c = self.controller
        try:
            if path.suffix.lower() == ".wbpz":
                arc = path.resolve()
                c.restore_archive(str(arc), str(arc.with_suffix("")))
                c.dirty = False
            else:
                c.open_project(str(path))
        except OSError as exc:
            raise RemoteOpError(f"Proje açılamadı: {exc}", "io_error", {"path": str(path)}) from exc
        except Exception as exc:  # noqa: BLE001 - bozuk dosya vb.
            raise RemoteOpError(f"Proje açılamadı: {exc}", "invalid", {"path": str(path)}) from exc
        w = self.window
        try:
            if c.project.path:
                w._add_recent(c.project.path)
        except Exception:  # noqa: BLE001
            pass
        QTimer.singleShot(50, w.view.zoom_fit)
        self._announce("open_project", {"path": str(c.project.path or path)})
        self._heartbeat()
        return self._project_result()

    def _a_new_project(self, args: dict) -> dict:
        self._guard_discard("new_project", args)
        self.controller.new_project()
        self._announce("new_project", None)
        self._heartbeat()
        return self._project_result()

    def _a_save(self, args: dict) -> dict:
        c = self.controller
        path = args.get("path")
        if path in (None, ""):
            path = None
            if c.project.path is None:
                raise RemoteOpError("Proje adsız; kaydetmek için 'path' verin", "invalid", {})
        else:
            path = str(Path(str(path)).expanduser())
        try:
            c.save(path)
        except OSError as exc:
            raise RemoteOpError(f"Kaydedilemedi: {exc}", "io_error", {"path": path}) from exc
        except Exception as exc:  # noqa: BLE001
            raise RemoteOpError(f"Kaydedilemedi: {exc}", "internal", {"path": path}) from exc
        w = self.window
        try:
            w._add_recent(c.project.path)
        except Exception:  # noqa: BLE001
            pass
        w._update_title()
        self._announce("save", {"path": str(c.project.path)})
        self._heartbeat()
        return {"path": str(c.project.path), "dirty": bool(c.dirty)}

    def _undo_redo(self, action: str) -> dict:
        self._require_idle(action)
        c = self.controller
        ok = c.undo() if action == "undo" else c.redo()
        if not ok:
            raise RemoteOpError("Geri alınacak işlem yok" if action == "undo" else "İleri alınacak işlem yok",
                                "rule", {})
        self.controller.logMessage.emit("info", f"MCP: {action}")
        self._heartbeat()
        return {"done": True, "can_undo": bool(c.can_undo()), "can_redo": bool(c.can_redo())}

    def _a_undo(self, args: dict) -> dict:
        return self._undo_redo("undo")

    def _a_redo(self, args: dict) -> dict:
        return self._undo_redo("redo")

    def _flush_scene(self) -> None:
        sc = getattr(self.window, "scene", None)
        t = getattr(sc, "_rebuild_timer", None)
        if t is not None and t.isActive():
            sc.rebuild()

    def _a_fit_view(self, args: dict) -> dict:
        w = self.window
        self._flush_scene()
        w.tabs.setCurrentIndex(0)
        w.view.zoom_fit()
        return {"done": True}

    def _a_screenshot(self, args: dict) -> dict:
        target = args.get("target") or "window"
        if target not in ("window", "schematic"):
            raise RemoteOpError("screenshot: 'target' window ya da schematic olmalı", "invalid", {"arg": "target"})
        w = self.window
        self._flush_scene()
        widget = w if target == "window" else w.view
        if target == "schematic":
            w.tabs.setCurrentIndex(0)
        path = args.get("path")
        if path in (None, ""):
            shots = self.channel_dir / "shots"
            stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}"
            out = shots / f"{stamp}.png"
        else:
            out = Path(str(path)).expanduser()
            if out.suffix.lower() != ".png":
                out = out.with_suffix(out.suffix + ".png") if out.suffix else out.with_suffix(".png")
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise RemoteOpError(f"Ekran görüntüsü klasörü oluşturulamadı: {exc}", "io_error",
                                {"path": str(out)}) from exc
        pix = widget.grab()
        if pix.isNull() or not pix.save(str(out), "PNG"):
            raise RemoteOpError(f"Ekran görüntüsü kaydedilemedi: {out}", "io_error", {"path": str(out)})
        return {"path": str(out.resolve()), "width": pix.width(), "height": pix.height(), "target": target}

    def _a_update(self, args: dict) -> dict:
        self._require_idle("update")
        c = self.controller
        project = c.project
        req = remote_ops.normalize_update_request(project, dict(args))
        label = str(req.get("label_tr") or "MCP güncellemesi")
        updater = c.updater
        self._update_no += 1
        lu = {"update_no": self._update_no, "label_tr": label, "request": req, "running": True, "ok": None,
              "cancelled": False, "started_ts": time.time(), "ended_ts": None, "result": None}

        def fn(cancel):
            res = remote_ops.run_update(project, updater, req, cancel)
            lu["result"] = res
            return bool(res.get("ok"))
        prev = self.last_update
        self.last_update = lu
        if not c.run_background(label, fn):
            self.last_update = prev
            self._update_no -= 1
            raise RemoteOpError("MiHAD Workbench meşgul; güncelleme başlatılamadı", "busy", {"busy_label": self._busy_label()})
        self.controller.logMessage.emit("info", f"MCP: update — {label}")
        return {"update_no": lu["update_no"], "label_tr": label, "started": True}

    def _a_stop_update(self, args: dict) -> dict:
        c = self.controller
        force = _bool_arg("stop_update", args, "force", False)
        stopping = bool(c.busy)
        if stopping:
            if force:
                c.stop(force=True)
            else:
                c.stop()
            self.controller.logMessage.emit("info", "MCP: stop_update" + (" (zorla)" if force else ""))
        return {"stopping": stopping, "force": force}

    def _a_open_cell_tool(self, args: dict) -> dict:
        """Hücrenin bileşen arayüzünü aç: mode=watch (süren ayrık işi izle), edit (Düzenle), auto (iş varsa izle,
        yoksa Düzenle). Meşguliyet denetimi yok: güncelleme sürerken izleme penceresi açılabilir."""
        mode = args.get("mode") or "auto"
        if mode not in ("auto", "watch", "edit"):
            raise RemoteOpError("open_cell_tool: 'mode' auto, watch ya da edit olmalı", "invalid", {"arg": "mode"})
        c = self.controller
        cell = remote_ops.resolve_cell(self.project, str(args["cell"]))
        uid = cell.uid
        job = c.active_cell_job(uid) if hasattr(c, "active_cell_job") else None
        if mode == "watch" and job is None:
            raise RemoteOpError(f"{uid} hücresinde arka planda süren bir iş yok; izlenecek bir şey yok",
                                "not_found", {"cell": uid})
        if mode == "edit" and job is not None:
            raise RemoteOpError(f"{uid} hücresinde iş sürüyor; Düzenle şimdi açılamaz (izlemek için mode=watch)",
                                "conflict", {"cell": uid, "job_dir": str(getattr(job, "job_dir", ""))})
        errors: list[str] = []

        def on_err(u, msg):
            if u == uid:
                errors.append(str(msg))
        c.editError.connect(on_err)
        try:
            ok = c.watch_cell(uid) if job is not None else c.edit_cell(uid)
        finally:
            try:
                c.editError.disconnect(on_err)
            except (RuntimeError, TypeError):
                pass
        if errors or not ok:
            raise RemoteOpError(f"{uid}: yazılım açılamadı: {errors[0] if errors else 'bilinmeyen neden'}", "rule",
                                {"cell": uid})
        used = "watch" if job is not None else "edit"
        out = {"cell": uid, "mode": used, "opened": True,
               "waiting_ready": uid in getattr(c, "_watch_waits", {}),
               "pending_update": getattr(c, "_pending_edit", None) == uid}
        if job is not None:
            out["job"] = {"job_dir": str(getattr(job, "job_dir", "")), "state": str(getattr(job, "state", "")),
                          "tool": getattr(job, "tool", ""), "phase": (getattr(job, "watch", None) or {}).get("phase")}
        self.controller.logMessage.emit("info", f"MCP: open_cell_tool {uid} ({used})")
        return out

    def _a_log_message(self, args: dict) -> dict:
        level = args.get("level") or "info"
        if level not in _LEVELS:
            raise RemoteOpError("log_message: 'level' info, warning ya da error olmalı", "invalid", {"arg": "level"})
        text = str(args["text"])
        self.controller.logMessage.emit(level, f"MCP: {text}")
        return {"logged": True}


def _summarize(action: str, res) -> str:
    """Mesajlar paneli için kısa özet."""
    if not isinstance(res, dict):
        return ""
    if "path" in res and len(res) <= 2:
        return str(res["path"])
    if action == "apply_operations":
        s = f"{res.get('applied', 0)} işlem"
        if res.get("ok") is False:
            s += " (yarıda kaldı)"
        return s
    r = res.get("result") if isinstance(res.get("result"), dict) else {}
    sysinfo = r.get("system")
    if isinstance(sysinfo, dict):
        return f"{sysinfo.get('letter', '')} {sysinfo.get('title', '')}".strip()
    link = r.get("link")
    if isinstance(link, dict):
        return f"{link.get('src', '')} → {link.get('dst', '')} ({r.get('kind', link.get('kind', ''))})"
    if isinstance(r.get("deleted"), dict):
        d = r["deleted"]
        return f"{d.get('letter', '')} {d.get('title', '')} silindi".strip()
    for key in ("cell", "parameter", "design_point", "requirement"):
        v = r.get(key)
        if isinstance(v, dict):
            name = v.get("uid") or v.get("name") or v.get("id") or ""
            return str(name)
    if "removed" in r:
        rem = r["removed"]
        if isinstance(rem, list):
            return f"{len(rem)} bağ kaldırıldı"
        return f"{rem} kaldırıldı"
    if "moved" in r:
        return f"{r['moved']} sistem taşındı"
    return ""


def install(window) -> McpBridge | None:
    """Köprüyü kur ve başlat; ``window._mcp_bridge``'e saklar. Hata olursa None (uygulama etkilenmez)."""
    existing = getattr(window, "_mcp_bridge", None)
    if existing is not None:
        return existing
    try:
        bridge = McpBridge(window)
        bridge.start()
    except Exception as exc:  # noqa: BLE001 - köprü hatası uygulamayı durdurmasın
        try:
            print(f"MCP köprüsü başlatılamadı: {exc}", file=sys.stderr)
        except Exception:  # noqa: BLE001
            pass
        return None
    window._mcp_bridge = bridge
    return bridge
