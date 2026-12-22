"""ProjectController — arayüz ile Qt'siz çekirdek (Project/Updater) arasındaki köprü.

* Project olay dinleyicisi -> Qt sinyali (``projectEvent``). Updater iş parçacığından gelen olaylar
  AutoConnection sayesinde ana iş parçacığına kuyruklanarak (QueuedConnection) iletilir.
* Şema işlemleri tek noktadan geçer: hata yakalama, durum çubuğu mesajı, geri al/ileri al anlık görüntüsü.
* Güncellemeler QThread içinde; ``threading.Event`` ile iptal.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import traceback
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot

from . import model

_UID_PREFIX = re.compile(r"^\[([A-Z]{1,2}\d+)\]\s?(.*)$", re.S)


class UpdateThread(QThread):
    done = Signal(bool, str)

    def __init__(self, fn: Callable[[threading.Event], Any], cancel: threading.Event, parent=None):
        super().__init__(parent)
        self._fn = fn
        self.cancel = cancel
        self.result: Any = None

    def run(self):  # noqa: D401 - QThread
        try:
            self.result = self._fn(self.cancel)
            res = self.result
            if isinstance(res, dict):
                ok = all(bool(v) for v in res.values())
            else:
                ok = bool(res) if res is not None else True
            self.done.emit(ok, "")
        except Exception:  # noqa: BLE001
            self.done.emit(False, traceback.format_exc())


class ProjectController(QObject):
    projectReplaced = Signal()
    projectEvent = Signal(str, object)
    logMessage = Signal(str, str)          # düzey ("info"|"warning"|"error"|hücre uid), metin
    statusMessage = Signal(str)
    busyChanged = Signal(bool)
    updateFinished = Signal(bool)
    undoChanged = Signal()
    editFinished = Signal(str)
    editError = Signal(str, str)           # hücre uid, ileti (bileşen yazılımı açılamadı)

    MAX_UNDO = 50

    def __init__(self, engines=None, settings=None, parent=None):
        super().__init__(parent)
        from workbench.core.project import Project
        self._Project = Project
        if engines is None:
            from workbench.engines import default_registry
            engines = default_registry(fake=os.environ.get("MTAGWB_FAKE_ENGINES") == "1")
        self.engines = engines
        if settings is None:
            settings = self._load_settings()
        self.settings = settings
        self.project = None
        self.updater = None
        self._thread: UpdateThread | None = None
        self._cancel: threading.Event | None = None
        self._undo: list[str] = []
        self._redo: list[str] = []
        self._edits: dict[str, tuple] = {}
        self._queued_updates: list[str] = []
        self._edit_seen: set[str] = set()        # açık düzenlemede kaydı alınmış hücreler (kapanış iletisi için)
        self._edit_deferred: set[str] = set()    # güncelleme sürerken kaydedilen (alınması ertelenen) düzenlemeler
        self._edit_transfer: set[str] = set()    # kaydedilip otomatik güncellenen; bitince alt ağ hücreleri yenilenir
        self._edit_timer = QTimer(self)
        self._edit_timer.setInterval(500)
        self._edit_timer.timeout.connect(self._poll_edits)
        # canlı izleme (ayrık hücre işleri; docs/CANLI_IZLEME_PLAN.md §6)
        self._watchers: dict[str, Any] = {}       # uid -> izleme kipinde açılmış bileşen arayüzü (Popen)
        self._watch_waits: dict[str, float] = {}  # uid -> gui_ready bekleme son anı (time.monotonic)
        self._watch_timer = QTimer(self)
        self._watch_timer.setInterval(500)
        self._watch_timer.timeout.connect(self._poll_watch)
        # otomatik izleme: güncelleme sürerken bir hücre ayrık iş (Ağ/Çözüm) başlatınca bileşen arayüzü izleme
        # kipinde kendiliğinden açılır (işi kim başlatırsa: kullanıcı, MCP istemcisi). MTAGWB_AUTO_WATCH=0 kapatır.
        # Bir güncellemede her hücre için en çok bir kez açılır: kullanıcı pencereyi kapatırsa yeniden açılmaz.
        self._autowatch_done: set[str] = set()
        self._autowatch_timer = QTimer(self)
        self._autowatch_timer.setInterval(2000)
        self._autowatch_timer.timeout.connect(self._poll_autowatch)
        self._stop_requested = False
        self.dirty = False
        from .dx_monitor import DxMonitorHub
        self.dx_hub = DxMonitorHub(self, self)
        self.set_project(self._new_project_obj())

    # ------------------------------------------------------------------ kurulum
    @staticmethod
    def _load_settings():
        try:
            from workbench.core.settings import WorkbenchSettings
            load = getattr(WorkbenchSettings, "load", None)
            return load() if callable(load) else WorkbenchSettings()
        except Exception:  # noqa: BLE001
            return None

    def _new_project_obj(self):
        P = self._Project
        try:
            return P()
        except TypeError:
            d = Path(tempfile.mkdtemp(prefix="mtagwb_"))
            return P(d)

    def _make_updater(self):
        from workbench.core.update import Updater
        return Updater(self.project, self.engines, log=self._log_from_core, settings=self.settings)

    def _log_from_core(self, level, text):
        """Updater günlüğü: '[A3] metin' biçimindeki satırlar kaynak hücreyle birlikte iletilir."""
        text = str(text)
        m = _UID_PREFIX.match(text)
        if m:
            self.logMessage.emit(m.group(1), f"{level.upper()}: {m.group(2)}" if level != "info" else m.group(2))
        else:
            self.logMessage.emit(str(level), text)

    def _listener(self, event: str, data=None):
        # Updater iş parçacığından da çağrılır: sinyal yayını Qt tarafından kuyruklanır.
        if event == "dx_progress":
            # yüksek frekanslı izleme olayları: kilitli kuyruk + QueuedConnection + birleştirme (dx_monitor.DxMonitorHub);
            # projectEvent'e gönderilmez (şema/görünümler her olayda yeniden kurulmasın)
            if isinstance(data, dict):
                self.dx_hub.post(data)
            return
        self.projectEvent.emit(event, data if data is not None else {})
        if event == "message" and isinstance(data, dict):
            self.logMessage.emit(str(data.get("level", "info")), str(data.get("text", data.get("message", ""))))
        elif event == "cell_state" and isinstance(data, dict) and data.get("message") and \
                str(data.get("state")) in ("failed", "attention"):
            self.logMessage.emit("warning" if str(data.get("state")) == "attention" else "error",
                                 f"{data.get('cell')}: {data.get('message')}")

    def set_project(self, project, keep_undo=False):
        old = self.project
        if old is not None:
            try:
                old.listeners.remove(self._listener)
            except (ValueError, AttributeError):
                pass
        self.project = project
        if not hasattr(project, "listeners"):
            project.listeners = []
        project.listeners.append(self._listener)
        if getattr(project, "engines", None) is None:
            try:
                project.engines = self.engines
            except Exception:  # noqa: BLE001
                pass
        if self.settings is not None:
            try:
                project.settings = self.settings
            except Exception:  # noqa: BLE001
                pass
        self.updater = self._make_updater()
        hub = getattr(self, "dx_hub", None)
        if hub is not None and old is not project:
            hub.clear()
        if not keep_undo:
            self._undo.clear()
            self._redo.clear()
            self.undoChanged.emit()
        self.projectReplaced.emit()
        # açılan projede MiHAD kapalıyken süren/biten ayrık hücre işleri: olay döngüsüne dönünce benimse
        QTimer.singleShot(0, lambda prj=project: self._adopt_running_jobs(prj))

    # ------------------------------------------------------------------ dosya işlemleri
    def new_project(self):
        self.set_project(self._new_project_obj())
        self.dirty = False

    def open_project(self, path):
        self.set_project(self._Project.load(Path(path)))
        self.dirty = False
        self.statusMessage.emit(f"Proje açıldı: {path}")

    def save(self, path=None):
        if path is not None:
            self.project.save(Path(path))
        else:
            self.project.save()
        self.dirty = False
        self.statusMessage.emit(f"Kaydedildi: {self.project.path}")

    def archive(self, zip_path):
        self.project.archive(Path(zip_path))
        self.statusMessage.emit(f"Arşivlendi: {zip_path}")

    def restore_archive(self, zip_path, target_dir):
        self.set_project(self._Project.restore(Path(zip_path), Path(target_dir)))
        self.statusMessage.emit(f"Arşivden açıldı: {zip_path}")

    # ------------------------------------------------------------------ geri al / ileri al
    def _snapshot(self) -> str:
        return json.dumps(self.project.to_dict(), ensure_ascii=False, default=str)

    def _restore_snapshot(self, snap: str):
        """Anlık görüntüyü aynı Project nesnesine geri yükle (dinleyiciler, dizin, günlük korunur)."""
        p = self.project
        data = json.loads(snap)
        with p.lock:
            p._load_dict(data)
        p.emit("project_loaded", path=str(p.path or ""), undo=True)

    def checkpoint(self):
        try:
            snap = self._snapshot()
        except Exception:  # noqa: BLE001
            return
        if self._undo and self._undo[-1] == snap:
            return
        self._undo.append(snap)
        del self._undo[:-self.MAX_UNDO]
        self._redo.clear()
        self.dirty = True
        self.undoChanged.emit()

    def can_undo(self):
        return bool(self._undo) and not self.busy

    def can_redo(self):
        return bool(self._redo) and not self.busy

    def undo(self):
        if not self.can_undo():
            return False
        self._redo.append(self._snapshot())
        self._restore_snapshot(self._undo.pop())
        self.undoChanged.emit()
        self.statusMessage.emit("Geri alındı")
        return True

    def redo(self):
        if not self.can_redo():
            return False
        self._undo.append(self._snapshot())
        self._restore_snapshot(self._redo.pop())
        self.undoChanged.emit()
        self.statusMessage.emit("İleri alındı")
        return True

    # ------------------------------------------------------------------ işlem sarmalayıcı
    def _op(self, label: str, fn: Callable, *args, undo=True, **kw):
        if self.busy:
            self.statusMessage.emit("Güncelleme sürerken şema değiştirilemez")
            return None
        snap = None
        if undo:
            try:
                snap = self._snapshot()
            except Exception:  # noqa: BLE001
                snap = None
        try:
            res = fn(*args, **kw)
        except Exception as exc:  # noqa: BLE001
            msg = f"{label}: {exc}"
            self.statusMessage.emit(msg)
            self.logMessage.emit("error", msg)
            return None
        if snap is not None:
            self._undo.append(snap)
            del self._undo[:-self.MAX_UNDO]
            self._redo.clear()
            self.undoChanged.emit()
        self.dirty = True
        return res if res is not None else True

    # ------------------------------------------------------------------ şema işlemleri
    def add_system(self, template_id, pos=(0.0, 0.0), share_from=None, transfer_from=None):
        p = self.project

        def do():
            kw = {}
            if share_from:
                kw["share_from"] = share_from
            if transfer_from:
                kw["transfer_from"] = transfer_from
            s = p.add_system(template_id, pos=(float(pos[0]), float(pos[1])), **kw)
            if model.is_dx_template(template_id):
                self._ensure_dx_link(s)
            return s
        sys_ = self._op("Sistem eklenemedi", do)
        if sys_:
            self.statusMessage.emit(f"Sistem eklendi: {sys_.id} — {sys_.title}")
        return sys_

    def _ensure_dx_link(self, system):
        p = self.project
        cells = set(system.cells)
        for l in p.links.values():
            if l.kind == "dx" and l.dst in cells:
                return
        for uid in system.cells:
            c = p.cells.get(uid)
            if c is not None and model.norm_type(c.type) in ("doe", "optimization"):
                try:
                    p.connect("PARAMS", uid, kind="dx")
                except Exception:  # noqa: BLE001
                    pass
                return

    def connect_cells(self, src, dst, kind=None):
        p = self.project
        ok, why = self.can_connect(src, dst, kind)
        if not ok:
            self.statusMessage.emit(why or "Bağlantı geçersiz")
            return None

        def do():
            kinds = [kind] if kind else self._kind_order(src, dst)
            last = None
            for k in kinds:
                try:
                    return p.connect(src, dst, kind=k)
                except ValueError as exc:
                    last = exc
            raise last or ValueError("Bağlantı kurulamadı")
        link = self._op("Bağlantı kurulamadı", do)
        if link:
            self.statusMessage.emit(f"Bağlandı: {src} → {dst}")
        return link

    def _kind_order(self, a, b) -> list[str]:
        """Aynı tip Geometri/Ağ/Kurulum: önce paylaşım (ANSYS gibi); diğerleri: önce veri aktarımı."""
        p = self.project
        ca, cb = p.cells.get(a), p.cells.get(b)
        if ca is not None and cb is not None and model.norm_type(ca.type) == model.norm_type(cb.type):
            if model.norm_type(ca.type) in ("geometry", "mesh", "setup"):
                return ["share", "transfer"]
            return ["transfer", "share"]
        return ["transfer"]

    def can_connect(self, src, dst, kind=None) -> tuple[bool, str]:
        kinds = [kind] if kind else self._kind_order(src, dst)
        first_msg = ""
        for k in kinds:
            try:
                res = self.project.can_connect(src, dst, k)
            except Exception as exc:  # noqa: BLE001
                res = (False, str(exc))
            ok, why = (bool(res[0]), str(res[1] if len(res) > 1 else "")) if isinstance(res, tuple) else (bool(res), "")
            if ok:
                return True, ("paylaşım" if k == "share" else "veri aktarımı")
            first_msg = first_msg or why
        return False, first_msg

    def valid_drop_targets(self, template_id) -> dict[str, list[str]]:
        try:
            res = self.project.valid_drop_targets(template_id) or {}
        except Exception:  # noqa: BLE001
            res = {}
        out = {"share": list(res.get("share", [])), "transfer": list(res.get("transfer", []))}
        if "feed" in res:          # Tasarım Araçları: hücreye veri VEREN üst sistem (transfer_from_new)
            out["feed"] = list(res.get("feed", []))
        return out

    def delete_system(self, sid):
        r = self._op("Sistem silinemedi", self.project.delete_system, sid)
        if r:
            self.statusMessage.emit(f"Sistem silindi: {sid}")
        return r

    def delete_link(self, lid):
        return self._op("Bağlantı silinemedi", self.project.delete_link, lid)

    def delete_many(self, system_ids=(), link_ids=()):
        p = self.project

        def do():
            for lid in link_ids:
                if lid in p.links:
                    p.delete_link(lid)
            # harf kaymasına karşı sid üzerinden sil
            sids = [p.systems[s].sid for s in system_ids if s in p.systems]
            for sid in sids:
                for s in list(p.systems.values()):
                    if s.sid == sid:
                        p.delete_system(s.id)
            return True
        return self._op("Silinemedi", do)

    def duplicate_system(self, sid):
        return self._op("Çoğaltılamadı", self.project.duplicate_system, sid)

    def rename_system(self, sid, title):
        sys_ = self.project.systems.get(sid)
        if sys_ is None or sys_.title == title or not title.strip():
            return None
        return self._op("Yeniden adlandırılamadı", self.project.rename_system, sid, title.strip())

    def move_system(self, sid, pos):
        p = self.project
        sys_ = p.systems.get(sid)
        if sys_ is None:
            return None
        new = (round(float(pos[0]), 1), round(float(pos[1]), 1))
        if tuple(sys_.pos) == new:
            return None

        def do():
            fn = getattr(p, "move_system", None)
            if callable(fn):
                fn(sid, new)
            else:
                sys_.pos = new
            return True
        return self._op("Taşınamadı", do)

    def move_many(self, positions: dict):
        p = self.project

        def do():
            fn = getattr(p, "move_system", None)
            for sid, pos in positions.items():
                if sid in p.systems:
                    if callable(fn):
                        fn(sid, tuple(pos))
                    else:
                        p.systems[sid].pos = tuple(pos)
            return True
        return self._op("Yerleşim uygulanamadı", do)

    def transfer_to_new(self, uid, tid):
        return self._op("Veri aktarılamadı", self.project.transfer_to_new, uid, tid)

    def transfer_from_new(self, uid, tid, pos=None):
        if pos is not None:
            return self._op("Veri alınamadı", self.project.transfer_from_new, uid, tid,
                            pos=(float(pos[0]), float(pos[1])))
        return self._op("Veri alınamadı", self.project.transfer_from_new, uid, tid)

    def replace_cell_source(self, uid, tid="external_data"):
        return self._op("Değiştirilemedi", self.project.replace_cell_source, uid, tid)

    def reset_cell(self, uid):
        return self._op("Sıfırlanamadı", self.project.reset_cell, uid)

    def set_cell_settings(self, uid, settings: dict):
        return self._op("Ayarlar uygulanamadı", self.project.set_cell_settings, uid, settings)

    def set_local_update(self, on: bool, uids=None):
        """Yerel Güncelleme kipi (tüm uygun hücreler ya da `uids`); geri alınabilir."""
        return self._op("Yerel güncelleme ayarlanamadı", self.project.set_local_update, bool(on),
                        None if uids is None else list(uids))

    def links_of_cell(self, uid) -> list:
        return [l for l in self.project.links.values() if uid in (l.src, l.dst)]

    # ------------------------------------------------------------------ parametreler / DP
    def expose_parameter(self, uid, key, name, value, unit="", direction="input"):
        return self._op("Parametre açığa çıkarılamadı", self.project.expose_parameter, uid, key, name, value,
                        unit=unit, direction=direction)

    def unexpose_parameter(self, pid):
        return self._op("Parametre kaldırılamadı", self.project.unexpose_parameter, pid)

    def set_parameter(self, pid, value):
        return self._op("Parametre değeri ayarlanamadı", self.project.set_parameter, pid, value)

    def add_derived_parameter(self, name, expression, unit=""):
        return self._op("Türetilmiş parametre eklenemedi", self.project.add_derived_parameter, name, expression,
                        unit=unit)

    def update_parameter_meta(self, pid, **fields):
        p = self.project

        def do():
            par = p.parameters[pid]
            fn = getattr(p, "update_parameter", None)
            if callable(fn):
                fn(pid, **fields)
            else:
                for k, v in fields.items():
                    setattr(par, k, v)
                p.emit("parameters", id=pid)
            return True
        return self._op("Parametre güncellenemedi", do)

    def available_parameters(self, uid) -> list[dict]:
        cell = self.project.cells[uid]
        eng = self.engine_for(cell)
        if eng is None:
            return []
        try:
            return list(eng.available_parameters(self.make_context(uid)) or [])
        except Exception as exc:  # noqa: BLE001
            self.logMessage.emit("warning", f"{uid}: parametre listesi alınamadı: {exc}")
            return []

    def dp_op(self, label, fn_name, *args, **kw):
        p = self.project
        fn = getattr(p, fn_name, None)
        if fn is None:
            ps = getattr(p, "params", None) or getattr(p, "parameter_set", None)
            fn = getattr(ps, fn_name, None) if ps is not None else None
        if fn is None:
            self.statusMessage.emit(f"{label}: çekirdekte '{fn_name}' yok")
            return None
        return self._op(label, fn, *args, **kw)

    # ------------------------------------------------------------------ motor / düzenleme
    def engine_for(self, cell):
        try:
            return self.engines.get(cell.engine_id)
        except Exception:  # noqa: BLE001
            return None

    def make_context(self, uid, dp="dp0"):
        cell = self.project.get_cell(uid)
        return self.updater.make_context(cell, dp)

    # Düzenle'den önce güncel olması gereken üst hücreler (ANSYS: Mesh'i açmak geometriyi günceller)
    _EDIT_NEEDS_UPSTREAM = ("mesh", "setup", "solution", "results")

    def _stale_inputs(self, cell) -> list[str]:
        t = str(getattr(cell.type, "value", cell.type)).lower()
        if t not in self._EDIT_NEEDS_UPSTREAM:
            return []
        out = []
        for c in self.project.inputs(cell.uid):
            ct = str(getattr(c.type, "value", c.type)).lower()
            st = str(getattr(c.state, "value", c.state)).lower()
            if ct not in ("doe", "optimization") and st != "uptodate":
                out.append(c.uid)
        return out

    def edit_cell(self, uid, _after_update: bool = False) -> bool:
        """Hücrenin bileşen yazılımını açar (engine.edit). Üst hücreler güncel değilse önce onları günceller;
        yazılım kapanınca collect_edit ile ayarları geri alır. Hücrede ayrık iş sürüyorsa yazılım izleme kipinde
        açılır (watch_cell; engine.edit çağrılmaz, girdilere dokunulmaz)."""
        if self.active_cell_job(uid) is not None:
            return self.watch_cell(uid)
        cell = self.project.cells.get(uid)
        sw = self.swirler_upstream(uid) if cell is not None else None
        if sw is not None:
            # Geometri Swirler Designer'dan geliyor: çift tık / Düzenle aktarılan akış alanını CAD'de (MitCad ya da
            # eski projelerde persistCAD) açar
            # (Swirler Designer'ın kendisi Swirler Tasarımı hücresinden açılır).
            from .icons import norm_state as _ns
            st = _ns(cell.state)
            if not (cell.outputs or {}).get("step") or st != "uptodate":
                stale = [u for u in (*self._stale_inputs(cell), uid) if u]
                if self.busy:
                    self.editError.emit(uid, "Bir güncelleme sürüyor; bittikten sonra yeniden deneyin.")
                    return False
                if not _after_update:
                    up = self.updater
                    ok = self._run(f"{uid} {self.geometry_tool_title(uid)}'de açılmadan önce güncelleme",
                                   lambda c: all(up.update_cell(u, cancel=c) for u in dict.fromkeys(stale)))
                    if ok:
                        self._pending_edit = uid
                    return ok
            self.logMessage.emit("info", f"{uid}: Swirler akış alanı ({sw}) {self.geometry_tool_title(uid)}'de açılıyor")
            return self.view_geometry_in_persistcad(uid)
        eng = self.engine_for(cell) if cell else None
        if eng is None:
            self.editError.emit(uid, f"{uid}: bu hücre için motor bulunamadı")
            return False
        stale = [] if _after_update else self._stale_inputs(cell)
        if stale:
            if self.busy:
                self.editError.emit(uid, "Bir güncelleme sürüyor; bittikten sonra yeniden deneyin.")
                return False
            up = self.updater
            ok = self._run(f"{uid} açılmadan önce {', '.join(stale)} güncellemesi",
                           lambda c: all(up.update_cell(u, cancel=c) for u in stale))
            if ok:
                self._pending_edit = uid
            return ok
        if uid in self._edits and self._edits[uid][0].poll() is None:
            self.statusMessage.emit(f"{uid}: yazılım zaten açık")
            self.logMessage.emit("info", f"{uid}: {getattr(eng, 'title', '') or 'yazılım'} zaten açık")
            return True
        if getattr(self, "_edit_prepared", None) == uid:
            self._edit_prepared = None
        elif callable(getattr(eng, "edit_prepare_needed", None)) and callable(getattr(eng, "edit_prepare", None)):
            # uzun hazırlık (ör. polyMesher --tessellate) GUI iş parçacığında koşup pencereyi dondurmasın:
            # işçi iş parçacığında yapılır, bitince yazılım açılır (önbellekten)
            try:
                need = bool(eng.edit_prepare_needed(self.make_context(uid)))
            except Exception:  # noqa: BLE001
                need = False
            if need:
                if self.busy:
                    self.editError.emit(uid, "Bir güncelleme sürüyor; bittikten sonra yeniden deneyin.")
                    return False
                up = self.updater

                def _prepare(c, _cell=cell, _eng=eng):
                    _eng.edit_prepare(up.make_context(_cell, "dp0", cancel=c))
                    return True
                ok = self._run(f"{uid} açılmadan önce geometri hazırlığı", _prepare)
                if ok:
                    self._pending_edit = uid
                    self._edit_prepared = uid
                return ok
        try:
            ctx = self.make_context(uid)
            proc = eng.edit(ctx)
        except Exception as exc:  # noqa: BLE001
            msg = str(exc) or exc.__class__.__name__
            self.logMessage.emit("error", f"{uid}: yazılım açılamadı: {msg}")
            self.editError.emit(uid, msg)
            return False
        if proc is None:
            self._collect(uid, eng, ctx)
            return True
        self._edits[uid] = (proc, eng, ctx)
        self._edit_timer.start()
        self.statusMessage.emit(f"{uid}: yazılım açıldı — kapatınca ayarlar alınacak")
        return True

    def _poll_edits(self):
        for uid, (proc, eng, ctx) in list(self._edits.items()):
            if self.busy:
                # güncelleme sürerken şema/ayar değiştirilemez: kayıt / kapanan yazılımın sonucu güncelleme bitince
                # alınır; kullanıcıya hemen söylenir (yoksa Kaydet'e bastığında hiçbir şey olmamış gibi görünür)
                self._note_deferred_edit(uid, proc, eng, ctx)
                continue
            if proc.poll() is not None:
                del self._edits[uid]
                self._collect(uid, eng, ctx)
                continue
            self._edit_poll(uid, eng, ctx)
            if getattr(eng, "live_collect", False):
                # yazılım açıkken "Workbench'e Kaydet": damga değiştiyse hemen al (pencere açık kalır)
                if self._edit_changed_now(eng, ctx):
                    self._collect(uid, eng, ctx, final=False)
                else:
                    self._hint_unsaved_result(uid, eng, ctx)
        if not self._edits:
            self._edit_timer.stop()

    def _edit_poll(self, uid, eng, ctx):
        """Yazılım açıkken motorun canlı izlemesi (ör. MitCad'de açılan başka tasarımı hücre belgesine almak).
        Motor bildirmek istediği iletileri döndürür."""
        fn = getattr(eng, "edit_poll", None)
        if not callable(fn):
            return
        try:
            msgs = fn(ctx) or []
        except Exception as exc:  # noqa: BLE001
            msgs = [("warning", f"canlı izleme hatası: {exc}")]
        for item in msgs:
            level, msg = item if isinstance(item, tuple) else ("info", str(item))
            self.logMessage.emit(level, f"{uid}: {msg}")
            self.statusMessage.emit(f"{uid}: {msg}")

    @staticmethod
    def _edit_changed_now(eng, ctx) -> bool:
        fn = getattr(eng, "edit_changed", None)
        if not callable(fn):
            return False
        try:
            return bool(fn(ctx))
        except Exception:  # noqa: BLE001
            return False

    def _note_deferred_edit(self, uid, proc, eng, ctx):
        """Güncelleme sürerken arayüzde Kaydet'e basıldı: bir kez bildir (sonuç güncelleme bitince alınır)."""
        if uid in self._edit_deferred or not self._edit_changed_now(eng, ctx):
            return
        self._edit_deferred.add(uid)
        from .icons import norm_state as _ns
        cell = self.project.cells.get(uid) if self.project is not None else None
        title = getattr(eng, "title", "") or "yazılım"
        msg = (f"{uid}: {title} kaydı alındı; '{self._label}' sürdüğü için kayıt güncelleme bitince işlenecek "
               f"(geçerli ağ o zaman benimsenir, hücre güncel olur)")
        if cell is not None and _ns(cell.state) == "pending":
            msg += (f" — {uid} şu an güncellemede yeniden üretiliyor; arayüzdeki sonucu kullanacaksanız güncellemeyi "
                    "durdurabilirsiniz")
        self.logMessage.emit("info", msg)
        self.statusMessage.emit(f"{uid}: kayıt güncelleme bitince alınacak")

    def _hint_unsaved_result(self, uid, eng, ctx):
        fn = getattr(eng, "edit_unsaved_result", None)
        if not callable(fn):
            return
        try:
            msg = fn(ctx)
        except Exception:  # noqa: BLE001
            msg = None
        if msg:
            self.logMessage.emit("info", f"{uid}: {msg}")
            self.statusMessage.emit(f"{uid}: {msg}")

    def _collect(self, uid, eng, ctx, final: bool = True):
        self._edit_deferred.discard(uid)
        try:
            new = eng.collect_edit(ctx)
        except Exception as exc:  # noqa: BLE001
            self.logMessage.emit("error", f"{uid}: düzenleme sonucu okunamadı: {exc}")
            new = None
        outcome = None
        if callable(getattr(eng, "edit_outcome", None)) and uid in self.project.cells:
            try:
                ctx.cell = self.project.cells[uid]          # açılıştan beri hücre güncellenmiş olabilir
                ctx.inputs = self.project.inputs(uid)
                outcome = eng.edit_outcome(ctx, new)
            except Exception as exc:  # noqa: BLE001
                self.logMessage.emit("error", f"{uid}: arayüzde kaydedilen sonuç değerlendirilemedi: {exc}")
                outcome = None
        changed = bool(new) and self._edit_changed_settings(eng, ctx, new)
        if outcome is not None:
            self._apply_outcome(uid, eng, new, outcome, changed)
        elif new and not changed:
            # kaydedildi ama ayarlar aynı (ANSYS: değişiklik yoksa hücre durumu değişmez)
            self.logMessage.emit("info", f"{uid}: kaydedildi, ayarlarda değişiklik yok — durum değişmedi")
        elif new:
            new = dict(new)
            p = self.project
            values = new.get("param_values") or {}
            for k in getattr(eng, "settings_exclude", ()):     # ayarlara yazılmayan geçici anahtarlar
                new.pop(k, None)

            def do():
                p.set_cell_settings(uid, new)          # birleştirir + mark_changed (durum yayılımı)
                self._sync_parameters(uid, values)
                return True
            self._op("Düzenleme ayarları uygulanamadı", do)
            self.logMessage.emit("info", f"{uid}: düzenleme ayarları alındı")
            if getattr(eng, "auto_update_after_edit", False):
                self._auto_update_after_edit(uid, eng)
        elif final and uid in self._edit_seen:
            self.logMessage.emit("info", f"{uid}: yazılım kapatıldı (son kayıt zaten alınmıştı)")
        elif final and (new is not None or getattr(eng, "auto_update_after_edit", False)):
            self.logMessage.emit("info", f"{uid}: kaydedilmeden kapatıldı, değişiklik yok")
        if new or outcome is not None:
            self._edit_seen.add(uid)
        if final:
            self._edit_seen.discard(uid)
            end = getattr(eng, "end_edit", None)
            if callable(end):
                try:
                    end(ctx)
                except Exception:  # noqa: BLE001
                    pass
            self.editFinished.emit(uid)

    @staticmethod
    def _edit_changed_settings(eng, ctx, new) -> bool:
        fn = getattr(eng, "edit_settings_changed", None)
        if not callable(fn):
            return True
        try:
            return bool(fn(ctx, new))
        except Exception:  # noqa: BLE001
            return True

    def _apply_outcome(self, uid, eng, new, outcome, changed: bool):
        """Arayüzde kaydedilen sonuç (EditOutcome): benimse (hücre güncel, alt hücreler yenileme/güncelleme bekler)
        ya da nedenini bildirip hücreyi 'güncelleme gerekiyor' yap. Hiçbir durumda otomatik güncelleme başlatılmaz."""
        p = self.project
        cell = p.cells[uid]
        settings = dict(new or {})
        values = settings.get("param_values") or {}
        for k in getattr(eng, "settings_exclude", ()):
            settings.pop(k, None)
        from .icons import norm_state as _ns
        if outcome.adopt:
            key = outcome.key or ""
            if key and key == (cell.outputs or {}).get("edit_result_key") and not changed \
                    and _ns(cell.state) == "uptodate":
                self.logMessage.emit("info", f"{uid}: arayüzdeki sonuç zaten benimsenmiş, değişiklik yok — durum değişmedi")
                return
            outputs = dict(outcome.outputs or {})
            if key:
                outputs["edit_result_key"] = key

            def do():
                self._sync_parameters(uid, values)        # önce: parametre eşitlemesi hücreyi 'update' yapar
                p.adopt_cell_result(uid, settings, outputs, dict(outcome.out_params or {}), outcome.message)
                return True
            if self._op("Arayüz sonucu benimsenemedi", do):
                downs = [d.uid for d in p.downstream(uid)]
                tail = "; alt hücreler güncelleme bekliyor" if downs else ""
                self.logMessage.emit("info", f"{uid}: {outcome.message} — {uid} güncel{tail}")
                self.statusMessage.emit(f"{uid}: {outcome.message}")
            return
        level = outcome.level if outcome.level in ("info", "warning", "error") else "warning"
        if not changed and not outcome.mark_update:
            self.logMessage.emit(level, f"{uid}: {outcome.message}")
            return

        def do2():
            if changed:
                p.set_cell_settings(uid, settings)         # birleştirir + mark_changed
            else:
                p.mark_changed(uid)
            self._sync_parameters(uid, values)
            return True
        self._op("Düzenleme ayarları uygulanamadı", do2)
        self.logMessage.emit(level, f"{uid}: {outcome.message} — hücre 'güncelleme gerekiyor' (otomatik "
                                    "güncelleme başlatılmadı; Güncelle ile çalıştırın)")

    def _sync_parameters(self, uid, values: dict):
        """Belgede değişen değerleri açığa çıkarılmış giriş parametrelerine yansıt (ANSYS: DM'de değişen parametre)."""
        p = self.project
        try:
            pars = p.cell_parameters(uid, "input")
        except Exception:  # noqa: BLE001
            return
        for par in pars:
            k = par.key or par.name
            if k not in values:
                continue
            v = values[k]
            try:
                same = float(v) == float(par.value)
            except (TypeError, ValueError):
                same = v == par.value
            if not same:
                p.set_parameter(par.id, v)

    def _mesh_downstream(self, uid) -> list:
        """Hücrenin altındaki Ağ hücreleri (geçişli, bağımlılık sırasıyla)."""
        from workbench.core.registry import CellType
        try:
            return [d for d in self.project.downstream(uid) if d.type == CellType.MESH]
        except Exception:  # noqa: BLE001
            return []

    def _auto_update_after_edit(self, uid, eng):
        """Kaydedilen belge: hücre arka planda güncellenir ve yeni veri alt Ağ hücresine aktarılır (Yenile). Hücre
        ayarı `auto_mesh_after_edit` açıksa ağ da üretilir (Ağ hücresinin güncellemesi geometriyi önce günceller)."""
        title = getattr(eng, "title", "yazılım")
        cell = self.project.cells.get(uid)
        meshes = self._mesh_downstream(uid)
        if meshes and bool(((cell.settings if cell else None) or {}).get("auto_mesh_after_edit")):
            names = ", ".join(m.uid for m in meshes)
            self.logMessage.emit("info", f"{uid}: {title} belgesi kaydedildi — geometri güncellenip ağ ({names}) "
                                         "arka planda otomatik üretiliyor")
            for m in meshes:
                self._queue_update(m.uid)
            return
        tail = (f"; bitince yeni geometri ağ hücresine ({', '.join(m.uid for m in meshes)}) aktarılacak"
                if meshes else " (alt hücreler yeni veriyi alacak)")
        self.logMessage.emit("info", f"{uid}: {title} belgesi kaydedildi — hücre arka planda otomatik "
                                     f"güncelleniyor{tail}")
        if meshes:
            self._edit_transfer.add(uid)
        self._queue_update(uid)

    def _transfer_after_edit(self, ok: bool):
        """Otomatik güncellenen (kaydedilen) hücre güncel olduysa alt Ağ hücrelerini yenile: yeni geometri ağ
        hücresine aktarılır (ANSYS: Refresh), hücre 'güncelleme gerekiyor' olur; çift tık polyMesher'ı yeni
        geometriyle açar."""
        if not self._edit_transfer or self.project is None:
            return
        from .icons import norm_state as _ns
        for uid in list(self._edit_transfer):
            cell = self.project.cells.get(uid)
            if cell is None:
                self._edit_transfer.discard(uid)
                continue
            if _ns(cell.state) != "uptodate":
                if self._label == f"{uid} güncellemesi":     # bu hücrenin güncellemesi başarısız / durduruldu
                    self._edit_transfer.discard(uid)
                continue
            self._edit_transfer.discard(uid)
            done = []
            for m in self._mesh_downstream(uid):
                if _ns(m.state) != "refresh":
                    continue
                if self._op("Ağ hücresi yenilenemedi", lambda u=m.uid: (self.updater.refresh_cell(u), True)[1]):
                    done.append(m.uid)
            if done:
                self.logMessage.emit("info", f"{uid}: yeni geometri ağ hücresine aktarıldı ({', '.join(done)}: "
                                             "'güncelleme gerekiyor'; Güncelle ile ağ üretin ya da çift tıkla "
                                             "polyMesher'da açın)")
                self.statusMessage.emit(f"{uid}: yeni geometri {', '.join(done)} hücresine aktarıldı")

    def _queue_update(self, uid):
        """Hücreyi arka planda güncelle; bir güncelleme sürüyorsa bitince başlat."""
        if self.busy:
            if uid not in self._queued_updates:
                self._queued_updates.append(uid)
            return False
        return self.update_cell(uid)

    # ------------------------------------------------------------------ canlı izleme (ayrık hücre işleri)
    def cell_job(self, uid, dp="dp0"):
        """Hücrenin son ayrık işi (detjob.JobInfo) ya da None (Updater.cell_job; yoksa/hata: None)."""
        fn = getattr(self.updater, "cell_job", None)
        if not callable(fn) or self.project is None or uid not in self.project.cells:
            return None
        try:
            return fn(uid, dp)
        except Exception:  # noqa: BLE001 - iş kaydı okunamazsa iş yokmuş gibi davran
            return None

    @staticmethod
    def _job_active(job) -> bool:
        if job is None:
            return False
        fn = getattr(job, "active", None)
        if callable(fn):
            try:
                return bool(fn())
            except Exception:  # noqa: BLE001
                return False
        return str(getattr(job, "state", "")) in ("starting", "running", "stopping")

    def active_cell_job(self, uid, dp="dp0"):
        job = self.cell_job(uid, dp)
        return job if self._job_active(job) else None

    def _detached_cells(self) -> list:
        out = []
        for c in list(self.project.cells.values()):
            eng = self.engine_for(c)
            if eng is not None and getattr(eng, "detached_update", False):
                out.append(c)
        return out

    def cell_jobs(self, include_finished: bool = False) -> list[dict]:
        """Projedeki ayrık hücre işleri (MCP köprüsü status.cell_jobs, kapanış sorusu):
        [{cell, tool, state, phase, job_dir, log, elapsed_s}]. Varsayılan: yalnız etkin işler."""
        import time as _time
        out = []
        for c in self._detached_cells():
            job = self.cell_job(c.uid)
            if job is None or (not include_finished and not self._job_active(job)):
                continue
            watch = dict(getattr(job, "watch", None) or {})
            started = getattr(job, "started_ts", None) or getattr(job, "created_ts", None)
            ended = getattr(job, "ended_ts", None)
            try:
                elapsed = round(float(ended or _time.time()) - float(started), 1) if started else None
            except (TypeError, ValueError):
                elapsed = None
            jd = str(getattr(job, "job_dir", "") or "")
            out.append({"cell": c.uid, "tool": getattr(job, "tool", "") or "",
                        "state": str(getattr(job, "state", "") or ""),
                        "phase": watch.get("phase") or getattr(job, "phase", None) or "",
                        "job_dir": jd, "log": str(watch.get("log") or (Path(jd) / "log.txt" if jd else "")),
                        "elapsed_s": elapsed, "stalled": bool(getattr(job, "stalled", False)),
                        "cancel_requested": bool(getattr(job, "cancel_requested", False))})
        return out

    WATCH_READY_TIMEOUT_S = 60.0

    def watch_cell(self, uid) -> bool:
        """Hücrede süren ayrık işi bileşen arayüzünde izleme kipinde aç (engine.watch). İş yoksa normal Düzenle.
        Vaka henüz hazır değilse (watch.gui_ready yok) en çok 60 sn beklenir."""
        import time as _time
        job = self.active_cell_job(uid)
        if job is None:
            return self.edit_cell(uid)
        proc = self._watchers.get(uid)
        if proc is not None and _proc_alive(proc):
            self.statusMessage.emit(f"{uid}: izleme penceresi zaten açık")
            self.logMessage.emit("info", f"{uid}: izleme penceresi zaten açık")
            return True
        cell = self.project.cells.get(uid)
        eng = self.engine_for(cell) if cell is not None else None
        if eng is None or not callable(getattr(eng, "watch", None)):
            self.editError.emit(uid, f"{uid}: bu hücrenin yazılımı izleme kipini desteklemiyor")
            return False
        if uid in self._watch_waits:
            self.statusMessage.emit(f"{uid}: vaka hazırlanıyor — izleme penceresi hazır olunca açılacak")
            return True
        if not (getattr(job, "watch", None) or {}).get("gui_ready"):
            self._watch_waits[uid] = _time.monotonic() + self.WATCH_READY_TIMEOUT_S
            self._watch_timer.start()
            msg = f"{uid}: vaka hazırlanıyor — izleme penceresi hazır olunca açılacak"
            self.statusMessage.emit(msg)
            self.logMessage.emit("info", msg)
            return True
        return self._open_watcher(uid, eng, job)

    def _open_watcher(self, uid, eng, job) -> bool:
        try:
            ctx = self.make_context(uid)
            proc = eng.watch(ctx, job)
        except Exception as exc:  # noqa: BLE001
            msg = str(exc) or exc.__class__.__name__
            self.logMessage.emit("error", f"{uid}: izleme penceresi açılamadı: {msg}")
            self.editError.emit(uid, msg)
            return False
        if proc is None:
            self.editError.emit(uid, f"{uid}: bu hücrenin yazılımı izleme kipini desteklemiyor")
            return False
        self._watchers[uid] = proc
        self._watch_timer.start()
        title = getattr(eng, "title", "") or "yazılım"
        self.statusMessage.emit(f"{uid}: {title} izleme kipinde açıldı (iş arka planda sürüyor)")
        self.logMessage.emit("info", f"{uid}: {title} izleme kipinde açıldı — süren iş: {getattr(job, 'title', '') or ''}"
                             .rstrip(" :—"))
        return True

    def _poll_watch(self):
        import time as _time
        for uid, deadline in list(self._watch_waits.items()):
            job = self.active_cell_job(uid) if uid in self.project.cells else None
            if job is None:
                del self._watch_waits[uid]
                self.logMessage.emit("info", f"{uid}: iş bitti; izleme penceresi açılmadı")
                continue
            if (getattr(job, "watch", None) or {}).get("gui_ready"):
                del self._watch_waits[uid]
                eng = self.engine_for(self.project.cells[uid])
                if eng is not None:
                    self._open_watcher(uid, eng, job)
                continue
            if _time.monotonic() > deadline:
                del self._watch_waits[uid]
                self.editError.emit(uid, f"{uid}: vaka {int(self.WATCH_READY_TIMEOUT_S)} sn içinde hazırlanmadı; "
                                         "izleme penceresi açılamadı (iş sürüyor, sonra yeniden deneyin)")
        for uid, proc in list(self._watchers.items()):
            if not _proc_alive(proc):
                del self._watchers[uid]          # izleme penceresinden sonuç toplanmaz (işin sahibi Updater)
        if not self._watch_waits and not self._watchers:
            self._watch_timer.stop()

    def _poll_autowatch(self):
        """Güncelleme sürerken: ayrık işi süren ve izlenmeyen hücreler için izleme penceresini aç (watch_cell;
        vaka hazır değilse watch_cell kendi bekleme yolunu kullanır)."""
        if not self.busy or self.project is None:
            self._autowatch_timer.stop()
            return
        for uid, cell in list(self.project.cells.items()):
            if uid in self._autowatch_done or uid in self._watch_waits:
                continue
            proc = self._watchers.get(uid)
            if proc is not None and _proc_alive(proc):
                self._autowatch_done.add(uid)
                continue
            try:
                job = self.active_cell_job(uid)
            except Exception:  # noqa: BLE001
                job = None
            if job is None:
                continue
            eng = self.engine_for(cell)
            if eng is None or not callable(getattr(eng, "watch", None)):
                self._autowatch_done.add(uid)
                continue
            self._autowatch_done.add(uid)
            self.logMessage.emit("info", f"{uid}: arka planda iş başladı — izleme penceresi kendiliğinden açılıyor")
            self.watch_cell(uid)

    def open_watchers(self) -> list[str]:
        return [u for u, p in list(self._watchers.items()) if _proc_alive(p)]

    def _same_input_key(self, celljobs, cell, job) -> bool:
        eng = self.engine_for(cell)
        if eng is None:
            return False
        try:
            return celljobs.input_key(eng, self.make_context(cell.uid)) == getattr(job, "input_key", None)
        except Exception:  # noqa: BLE001
            return False

    def _adopt_running_jobs(self, project=None) -> bool:
        """Açılan projede süren (ya da MiHAD kapalıyken bitmiş) ayrık hücre işlerini Updater.adopt_running ile
        benimse: hücre PENDING, bitişte sonuç normal yoldan uygulanır. MTAGWB_DETACH=0 iken hiçbir şey yapmaz."""
        if os.environ.get("MTAGWB_DETACH", "1").strip() == "0":
            return False
        if project is not None and project is not self.project:
            return False
        if self.busy or self.project is None:
            return False
        up = self.updater
        if not callable(getattr(up, "adopt_running", None)):
            return False
        try:
            from workbench.core import celljobs
        except ImportError:
            return False
        try:
            found = celljobs.scan_project(self.project, self.engines) or []
        except Exception as exc:  # noqa: BLE001
            self.logMessage.emit("warning", f"Ayrık hücre işleri taranamadı: {exc}")
            return False
        uids = []
        for cell, job in found:
            if self._job_active(job):
                uids.append(cell.uid)
            elif str(getattr(job, "state", "")) in ("done", "error") and \
                    str(getattr(cell.state, "value", cell.state)) != "uptodate" and \
                    self._same_input_key(celljobs, cell, job):
                uids.append(cell.uid)          # MiHAD kapalıyken bitmiş, sonucu henüz alınmamış iş
        uids = list(dict.fromkeys(uids))
        if not uids:
            return False
        return self._run(f"Çalışan işler izleniyor ({', '.join(uids)})",
                         lambda c: up.adopt_running(uids, cancel=c))

    # ------------------------------------------------------------------ Tasarım Araçları: Swirler Designer
    def swirler_upstream(self, uid) -> str | None:
        """Geometri hücresinin doğrudan girdisi bir Swirler Tasarımı hücresiyse onun uid'i."""
        p = self.project
        cell = p.cells.get(uid)
        if cell is None or model.norm_type(cell.type) != "geometry":
            return None
        try:
            ins = p.inputs(uid)
        except Exception:  # noqa: BLE001
            return None
        for c in reversed(ins):
            if model.norm_type(c.type) == "swirler_design":
                return c.uid
        return None

    def _swirler_engine(self, uid):
        cell = self.project.cells.get(uid)
        if cell is None or model.norm_type(cell.type) != "swirler_design":
            raise ValueError(f"{uid} bir Swirler Tasarımı hücresi değil")
        eng = self.engine_for(cell)
        if eng is None:
            raise ValueError(f"{uid}: Swirler Designer motoru yok")
        return cell, eng

    def swirler_publish_defaults(self, uid):
        """Swirler'in varsayılan (publish) parametrelerini Parametre Kümesi'ne aç (eksik olanlar)."""
        def do():
            cell, eng = self._swirler_engine(uid)
            return list(eng.publish_defaults(self.project, cell, self.settings)) or True
        r = self._op("Swirler parametreleri yayınlanamadı", do)
        if r:
            n = len(r) if isinstance(r, list) else 0
            self.statusMessage.emit(f"{uid}: {n} swirler parametresi yayınlandı")
        return r

    def swirler_apply_preset(self, uid, preset: int):
        """Ön ayarı belgeye uygula (tasarım değişir; yayınlanan girdilerin DP0 değerleri eşitlenir)."""
        if uid in self._edits and self._edits[uid][0].poll() is None:
            self.statusMessage.emit(f"{uid}: önce açık Swirler Designer penceresini kapatın")
            return None

        def do():
            _cell, eng = self._swirler_engine(uid)
            new = eng.apply_preset(self.make_context(uid), int(preset))
            values = new.pop("param_values", None) or {}
            self.project.set_cell_settings(uid, new)
            self._sync_parameters(uid, values)
            return True
        r = self._op("Ön ayar uygulanamadı", do)
        if r:
            self.logMessage.emit("info", f"{uid}: ön ayar {preset} uygulandı")
        return r

    def swirler_presets(self, uid) -> list[str]:
        try:
            _cell, eng = self._swirler_engine(uid)
            return list(eng.preset_names(self.settings))
        except Exception:  # noqa: BLE001
            return []

    # ------------------------------------------------------------------ İsterler (docs/ISTERLER.md)
    #: Uygunluk Raporu yazıldıktan sonra tarayıcıda açılsın mı (testlerde False)
    open_reports = True

    def requirements_source(self, uid) -> str | None:
        """Tasarım aracı hücresini besleyen İsterler hücresinin uid'i."""
        p = self.project
        cell = p.cells.get(uid)
        if cell is None:
            return None
        try:
            for c in p.inputs(uid):
                if model.norm_type(c.type) == "requirements":
                    return c.uid
        except Exception:  # noqa: BLE001
            pass
        return None

    def attach_requirements(self, uid, req_uid=None):
        """Sağ tık (Swirler Tasarımı) ▸ İsterler Bağla ▸ Yeni İsterler (req_uid=None) / mevcut İsterler hücresi."""
        p = self.project

        def do():
            if req_uid is None:
                sp = p.owner_system(uid).pos
                return p.transfer_from_new(uid, "requirements", pos=(sp[0] - 310.0, sp[1]))
            return p.connect(req_uid, uid, kind="transfer")
        r = self._op("İsterler bağlanamadı", do)
        if r:
            self.statusMessage.emit(f"{uid}: isterler {self.requirements_source(uid) or ''} İsterler hücresinden")
        return r

    def set_requirements(self, uid, records):
        return self._op("İsterler uygulanamadı", self.project.set_requirements, uid, records)

    def set_requirement(self, uid, rid, **fields):
        return self._op("İster değiştirilemedi", self.project.set_requirement, uid, rid, **fields)

    def requirements_report(self, uid, out_dir=None, open_=None):
        """Sağ tık ▸ Uygunluk Raporu…: uygunluk.html + uygunluk.csv yazar (ve HTML'i açar)."""
        try:
            html_p, csv_p = self.project.requirements_report(uid, out_dir)
        except Exception as exc:  # noqa: BLE001
            self.statusMessage.emit(f"{uid}: uygunluk raporu yazılamadı: {exc}")
            self.logMessage.emit("error", f"{uid}: uygunluk raporu yazılamadı: {exc}")
            return None
        self.logMessage.emit("info", f"{uid}: uygunluk raporu: {html_p} (CSV: {csv_p})")
        self.statusMessage.emit(f"Uygunluk raporu: {html_p}")
        if self.open_reports if open_ is None else open_:
            self.open_path(html_p)
        return html_p, csv_p

    def view_geometry_in_persistcad(self, uid):
        """Geometri hücresinin (Swirler'den gelen) STEP'ini hücrenin CAD'inde (MitCad / persistCAD) salt görüntüle."""
        cell = self.project.cells.get(uid)
        tool = self.geometry_tool_title(uid)
        eng = self.engine_for(cell) if cell else None
        fn = getattr(eng, "view_step", None)
        try:
            if not callable(fn):
                step = (cell.outputs or {}).get("step") if cell else ""
                if not step:
                    raise RuntimeError("görüntülenecek STEP yok — önce hücreyi güncelleyin")
                return self.open_path(step)
            fn(self.make_context(uid))
        except Exception as exc:  # noqa: BLE001
            self.statusMessage.emit(f"{uid}: {tool}'de görüntülenemedi: {exc}")
            self.logMessage.emit("warning", f"{uid}: {tool}'de görüntülenemedi: {exc}")
            return False
        self.statusMessage.emit(f"{uid}: STEP {tool}'de açıldı (salt görüntüleme)")
        return True

    # ------------------------------------------------------------------ Geometri hücresi belgesi (ANSYS gibi projeye ait)
    def _geometry_engine(self, uid):
        cell = self.project.cells.get(uid)
        if cell is None or model.norm_type(cell.type) != "geometry":
            raise ValueError(f"{uid} bir Geometri hücresi değil")
        return cell, self.engine_for(cell)

    def _geometry_doc_module(self, eng):
        """Geometri hücresinin belge işlemleri (oluştur / içe aktar / ayarlar): MitCad motoru için geometry_mitcad,
        aksi halde persistCAD (geometry_persistcad)."""
        if getattr(eng, "engine_id", "") == "mitcad":
            from workbench.engines import geometry_mitcad as gm
            return gm
        from workbench.engines import geometry_persistcad as gp
        return gp

    def geometry_doc_key(self, uid) -> str:
        """Hücre ayarlarında geometri belgesinin anahtarı: 'pcad' (persistCAD) ya da 'mitcad' (MitCad)."""
        cell = self.project.cells.get(uid)
        eng = self.engine_for(cell) if cell is not None else None
        return getattr(eng, "doc_key", "pcad") or "pcad"

    def geometry_tool_title(self, uid) -> str:
        cell = self.project.cells.get(uid)
        eng = self.engine_for(cell) if cell is not None else None
        return getattr(eng, "title", "") or "persistCAD"

    def create_geometry_document(self, uid):
        """Hücre dizininde boş geometri belgesi (geometri.pcad / geometri.mitcad) oluştur ve hücrenin belgesi yap."""

        def do():
            cell, eng = self._geometry_engine(uid)
            gm = self._geometry_doc_module(eng)
            path = gm.create_document(self.project.cell_dir(cell.cid, "dp0"))
            self.project.set_cell_settings(uid, gm.owned_settings(path))
            return path
        path = self._op("Geometri belgesi oluşturulamadı", do)
        if path:
            self.logMessage.emit("info", f"{uid}: yeni geometri belgesi oluşturuldu: {path}")
        return path

    def import_geometry(self, uid, src):
        """Seçilen .pcad'i hücre dizinine KOPYALA ve hücrenin belgesi yap (özgün dosyaya dokunulmaz)."""
        from workbench.engines import geometry_persistcad as gp
        if uid in self._edits and self._edits[uid][0].poll() is None:
            self.statusMessage.emit(f"{uid}: önce açık persistCAD penceresini kapatın")
            self.logMessage.emit("warning", f"{uid}: persistCAD açıkken geometri içe aktarılamaz")
            return None

        def do():
            cell, eng = self._geometry_engine(uid)
            gm = self._geometry_doc_module(eng)
            d = self.project.cell_dir(cell.cid, "dp0")
            if gm is gp:
                path = gp.import_document(d, src)
            else:                       # MitCad: .mitcad kopyalanır, diğer CAD dosyaları mitcad-cli ile içe aktarılır
                path = gm.import_document(d, src, self.settings, log=lambda t: self.logMessage.emit("info", t))
            self.project.set_cell_settings(uid, gm.owned_settings(path))
            return path
        path = self._op("Geometri içe aktarılamadı", do)
        if path:
            self.logMessage.emit("info", f"{uid}: geometri içe aktarıldı: {src} → {path}")
            self.statusMessage.emit(f"{uid}: geometri içe aktarıldı ({Path(path).name})")
        return path

    def can_import_step(self, uid) -> bool:
        """Sağ tık > STEP İçe Aktar (persistCAD) etkin mi? Swirler Tasarımı bağlıyken geometri oradan gelir: hayır."""
        cell = self.project.cells.get(uid)
        if cell is None or model.norm_type(cell.type) != "geometry":
            return False
        return self.swirler_upstream(uid) is None

    def import_step_geometry(self, uid, src):
        """STEP'i hücre dizinine KOPYALA ve onu 'STEP İçe Aktar' (ImportStep) özelliğiyle okuyan yeni proje belgesi
        (geometri.pcad, göreli yol) yap. Önceki belge .bak olarak saklanır. Çift tık persistCAD'i bu belgeyle açar;
        güncelleme STEP'i ve STEP'teki yüz adlarını (adlandırılmış seçimler) aşağı akışa verir."""
        from workbench.engines import geometry_persistcad as gp
        if uid in self._edits and self._edits[uid][0].poll() is None:
            self.statusMessage.emit(f"{uid}: önce açık persistCAD penceresini kapatın")
            self.logMessage.emit("warning", f"{uid}: persistCAD açıkken STEP içe aktarılamaz")
            return None

        def do():
            cell, eng = self._geometry_engine(uid)
            if self.swirler_upstream(uid) is not None:
                raise ValueError("Swirler Tasarımı bağlı: geometri swirler'dan gelir, STEP içe aktarılamaz")
            gm = self._geometry_doc_module(eng)
            d = self.project.cell_dir(cell.cid, "dp0")
            if gm is gp:
                path = gp.import_step_document(d, src)
            else:
                path = gm.import_step_document(d, src, self.settings,
                                               log=lambda t: self.logMessage.emit("info", t))
            self.project.set_cell_settings(uid, gm.owned_settings(path))
            return path
        path = self._op("STEP içe aktarılamadı", do)
        if path:
            self.logMessage.emit("info", f"{uid}: STEP içe aktarıldı (persistCAD ImportStep): {src} → {path}")
            self.statusMessage.emit(f"{uid}: STEP içe aktarıldı ({Path(src).name} → {Path(path).name})")
        return path

    def cell_folder(self, uid) -> Path:
        """Hücrenin belgesinin (yoksa hücre dizininin) klasörü."""
        cell = self.project.cells[uid]
        pc = (cell.settings or {}).get("pcad") or (cell.settings or {}).get("mitcad")
        if pc and Path(pc).parent.is_dir():
            return Path(pc).parent
        return self.project.cell_dir(cell.cid, "dp0")

    def open_cell_folder(self, uid):
        from workbench.engines.base import open_with_system
        try:
            d = self.cell_folder(uid)
            open_with_system(d)
        except Exception as exc:  # noqa: BLE001
            self.statusMessage.emit(f"{uid}: dosya konumu açılamadı: {exc}")
            return None
        return d

    def open_results(self, uid):
        cell = self.project.cells.get(uid)
        eng = self.engine_for(cell) if cell else None
        if eng is None:
            return
        try:
            eng.open_results(self.make_context(uid))
        except Exception as exc:  # noqa: BLE001
            self.statusMessage.emit(f"{uid}: sonuç görüntüleyici açılamadı: {exc}")

    # ------------------------------------------------------------------ dosya / bileşen yazılımında açma (yalnız görüntüleme)
    def open_path(self, path):
        """Dosya/dizini işletim sisteminin ilişkili uygulamasıyla aç."""
        from workbench.engines.base import open_with_system
        try:
            open_with_system(str(path))
        except Exception as exc:  # noqa: BLE001
            self.statusMessage.emit(f"Açılamadı: {exc}")
            self.logMessage.emit("warning", f"Açılamadı: {path}: {exc}")
            return False
        self.statusMessage.emit(f"Açıldı: {path}")
        return True

    def _engine_ctx(self, ctype: str, engine_hint: str = ""):
        """Projede verilen tipteki ilk hücrenin (motor, bağlam) çifti — araç yollarını (Seçenekler) çözmek için."""
        for c in self.project.cells.values():
            if model.norm_type(c.type) != ctype:
                continue
            if engine_hint and engine_hint not in str(getattr(c, "engine_id", "")):
                continue
            eng = self.engine_for(c)
            if eng is None:
                continue
            try:
                return eng, self.make_context(c.uid)
            except Exception:  # noqa: BLE001
                continue
        return None, None

    def open_in_persistcad(self, pcad):
        """Bir .pcad'i persistCAD'de yalnız görüntülemek için aç (hücreye geri alınmaz); olmazsa ilişkili uygulama."""
        from workbench.engines.base import launch_gui
        eng, ctx = self._engine_ctx("geometry", "persistcad")
        try:
            if eng is None or not hasattr(eng, "tool"):
                raise RuntimeError("persistCAD motoru yok")
            exe = eng.tool(ctx, "persistcad")
            if not os.path.isfile(exe):
                raise RuntimeError(f"persistcad.exe bulunamadı: {exe}")
            env = eng._env(ctx) if hasattr(eng, "_env") else None
            launch_gui([exe, str(pcad)], env=env, cwd=Path(exe).parent)
        except Exception as exc:  # noqa: BLE001
            self.logMessage.emit("info", f"persistCAD başlatılamadı ({exc}); ilişkili uygulama deneniyor")
            return self.open_path(pcad)
        self.statusMessage.emit(f"persistCAD açıldı (yalnız görüntüleme): {pcad}")
        return True

    def open_in_polymesher(self, cfg="", case="", step=""):
        """En iyi ağı polyMesher arayüzünde aç (cfg'den GUI durumu); olmazsa ağ vakası FoamStudio'da / klasör."""
        from workbench.engines.base import launch_gui, write_json_atomic
        eng, ctx = self._engine_ctx("mesh", "mesher")
        try:
            if eng is None or not cfg or not os.path.isfile(cfg):
                raise RuntimeError("MiHAD Mesher motoru ya da mesh.cfg yok")
            from workbench.engines import mesher_cfg as mc
            lines = mc.split_lines(Path(cfg).read_text(encoding="utf-8", errors="replace"))
            state = mc.state_from_cfg(lines, {})
            d = Path(cfg).parent
            stp = step if step and os.path.isfile(step) else next((str(x) for x in d.glob("*.step")), "")
            if stp:
                state["geometry"] = stp
            state["workdir"] = str(d / "gui_view")
            proj = d / "mesher_view.json"
            write_json_atomic(proj, state)
            env = dict(os.environ)
            env["PATH"] = str(eng.mesher_dir(ctx)) + os.pathsep + env.get("PATH", "")
            env["QT_API"] = "pyqt5"
            launch_gui([eng.gui_python(ctx), str(eng.gui_script(ctx)), str(proj)], env=env, cwd=eng.mesher_dir(ctx))
        except Exception as exc:  # noqa: BLE001
            self.logMessage.emit("info", f"MiHAD Mesher arayüzü başlatılamadı ({exc})")
            if case and os.path.isdir(case):
                return self.open_in_foamstudio(case)
            return self.open_path(cfg or case)
        self.statusMessage.emit(f"MiHAD Mesher açıldı (yalnız görüntüleme): {cfg}")
        return True

    def _case_settings(self, case):
        """Vakayı açacak çözücünün ayarları: vaka emekli bir çözücü hücresinin dizinindeyse kayıtlı `solver_dir`
        (MiHAD CFD), değilse etkin çözücü MiHAD Corrected."""
        from copy import copy
        from workbench.core.registry import is_retired_engine
        from workbench.core.settings import active_solver_dir
        path = "/" + str(case).replace("\\", "/").strip("/") + "/"
        for c in self.project.cells.values():
            if is_retired_engine(c.engine_id) and c.dirname and f"/{c.dirname}/" in path:
                return self.settings
        s = copy(self.settings)
        s.solver_dir = str(active_solver_dir())
        s.foam_root = str(active_solver_dir() / "openfoam")
        return s

    def open_in_foamstudio(self, case):
        """Vakayı FoamStudio'da aç (kalıntılar, raporlar, alanlar); olmazsa vaka klasörü."""
        from workbench.engines.base import launch_gui
        try:
            from workbench.engines.oscar_common import foamstudio_command, foamstudio_env, gui_dir
            st = self._case_settings(case)
            launch_gui(foamstudio_command(st, case), env=foamstudio_env(st), cwd=gui_dir(st))
        except Exception as exc:  # noqa: BLE001
            self.logMessage.emit("info", f"MiHAD CFD başlatılamadı ({exc}); vaka klasörü açılıyor")
            return self.open_path(case)
        self.statusMessage.emit(f"MiHAD CFD açıldı: {case}")
        return True

    # ------------------------------------------------------------------ tasarım keşfi: en iyiye erişim
    def dx_best_paths(self, uid, state=None) -> dict:
        """En iyi değerlendirmenin dosyaları (dx.best_paths) + rapor/CSV; çekirdekte yoksa en_iyi/ dizininden tahmin."""
        from workbench.core import dx
        out: dict = {}
        fn = getattr(dx, "best_paths", None)
        if callable(fn):
            try:
                out = {k: str(v) for k, v in (fn(self.project, uid) or {}).items() if v}
            except Exception as exc:  # noqa: BLE001
                self.logMessage.emit("warning", f"{uid}: en iyi dosya yolları alınamadı: {exc}")
        end = getattr(state, "end", None) or {}
        if not out and isinstance(end.get("best_paths"), dict):
            out = {k: str(v) for k, v in end["best_paths"].items() if isinstance(v, str) and v}
            if end.get("best_dir"):
                out.setdefault("dir", str(end["best_dir"]))
        if not out:
            out = _guess_best_paths(self.project, uid, state)
        try:
            run = Path(getattr(state, "run_dir", "") or self.project.cell_dir(uid, "dp0", create=False) / "run")
        except Exception:  # noqa: BLE001
            run = None
        for k, fname in (("report", "rapor.html"), ("csv", "history.csv")):
            if not out.get(k):
                if end.get(k) and os.path.exists(str(end[k])):
                    out[k] = str(end[k])
                elif run is not None and (run / fname).is_file():
                    out[k] = str(run / fname)
        return {k: v for k, v in out.items() if v and os.path.exists(v)}

    def dx_apply_best(self, uid, state=None):
        """En iyi noktayı geçerli tasarım (DP0) yap: dx.apply_best; yoksa en iyi DP'nin / satırın girdileri DP0'a."""
        from workbench.core import dx
        fn = getattr(dx, "apply_best", None)
        p = self.project
        if callable(fn):
            # dx.apply_best: DP adı; DP tabloda yoksa değerleri DP0'a yazar ve "" döndürür
            name = self._op("En iyi nokta uygulanamadı", lambda: fn(p, uid) or "DP0")
        else:
            cell = p.cells.get(uid)
            dpn = ((cell.outputs or {}).get("best_design_point") if cell else None) or \
                (getattr(state, "end", {}) or {}).get("best_dp")
            best = getattr(state, "best", None) or ((cell.outputs or {}).get("best") if cell else None)

            def do():
                if dpn and any(d.name == dpn for d in p.design_points):
                    p.set_current_design_point(dpn)
                    return dpn
                if not best:
                    raise ValueError("en iyi nokta yok")
                for pid, par in p.parameters.items():
                    if par.direction == "input" and pid in best and best[pid] is not None and best[pid] != par.value:
                        p.set_parameter(pid, best[pid])
                return f"#{best.get('eval')}"
            name = self._op("En iyi nokta uygulanamadı", do)
        if name:
            name = str(name) if name is not True else "en iyi"
            self.statusMessage.emit(f"{uid}: en iyi nokta ({name}) geçerli tasarım yapıldı")
            self.logMessage.emit("info", f"{uid}: en iyi nokta ({name}) DP0'a kopyalandı — hücreler güncelleme bekliyor")
        return name

    # ------------------------------------------------------------------ güncelleme (QThread)
    @property
    def busy(self) -> bool:
        return self._thread is not None

    def sync_components(self, build: bool = True, bundled_build: bool = False) -> bool:
        """Gömülü bileşenleri geliştirme klasörlerinden güncelle; persistCAD kaynağı yeniyse derle (arka planda).
        bundled_build (menü): dış eşitleme kapalıyken gömülü persistCAD kaynağını derle (scripts/windows/derle_ve_kur.sh)."""
        from ..core.components_sync import sync_components
        settings = self.settings
        log = self._log_from_core

        def fn(cancel):
            rep = sync_components(settings, log, cancel, build=build, bundled_build=bundled_build)
            return rep.ok
        return self._run("Bileşenleri derleme / güncelleme", fn)

    def _run(self, label: str, fn: Callable[[threading.Event], Any]):
        if self.busy:
            self.statusMessage.emit("Zaten bir güncelleme çalışıyor")
            return False
        self._stop_requested = False
        self._cancel = threading.Event()
        th = UpdateThread(fn, self._cancel, self)
        th.done.connect(self._on_done)
        self._thread = th
        self._label = label
        self.busyChanged.emit(True)
        self._autowatch_done = set()
        if os.environ.get("MTAGWB_AUTO_WATCH", "1").strip() not in ("0", "false", "no", "hayir"):
            self._autowatch_timer.start()
        self.logMessage.emit("info", f"{label} başladı")
        self.statusMessage.emit(f"{label}…")
        th.start()
        return True

    @Slot(bool, str)
    def _on_done(self, ok, err):
        th = self._thread
        if th is not None:
            th.wait(2000)
        self._thread = None
        if err:
            self.logMessage.emit("error", err.strip().splitlines()[-1])
        cancelled = self._cancel is not None and self._cancel.is_set()
        if cancelled:
            msg = f"{self._label} durduruldu"
        else:
            msg = f"{self._label} {'tamamlandı' if ok else 'hatalarla bitti'}"
        self.logMessage.emit("info" if ok else "warning", msg)
        self.statusMessage.emit(msg)
        self._autowatch_timer.stop()
        self.busyChanged.emit(False)
        self.dirty = True
        self.updateFinished.emit(ok)
        self._transfer_after_edit(ok)
        uid, self._pending_edit = getattr(self, "_pending_edit", None), None
        if uid:
            if ok and not cancelled:
                self.edit_cell(uid, _after_update=True)
            else:
                self._edit_prepared = None
                self.editError.emit(uid, f"{uid} açılamadı: üst hücrelerin güncellemesi başarısız (Mesajlar paneline bakın).")
        if self._queued_updates and not self.busy:
            nxt = self._queued_updates.pop(0)
            if nxt in self.project.cells:
                self.update_cell(nxt)

    def stop(self, *_signal_args, force: bool = False):
        """Durdur: ilk çağrı nazik (ayrık işte cancel.request force=false: çözücü yazıp durur); güncelleme sürerken
        ikinci çağrı ya da force=True zorla sonlandırır (Updater.force_stop: süreç ağacı öldürülür)."""
        if self._cancel is None:
            return
        second = self.busy and self._stop_requested
        self._cancel.set()
        if not self.busy:
            return
        self._stop_requested = True
        if force or second:
            fn = getattr(self.updater, "force_stop", None)
            if callable(fn):
                try:
                    fn()
                except Exception as exc:  # noqa: BLE001
                    self.logMessage.emit("warning", f"Zorla durdurma başarısız: {exc}")
            self.statusMessage.emit("Zorla sonlandırılıyor…")
            self.logMessage.emit("warning", "Güncelleme zorla sonlandırılıyor (süreç ağacı öldürülüyor)")
        else:
            self.statusMessage.emit("Durduruluyor… (yeniden Durdur: zorla sonlandır)")

    def detach(self) -> bool:
        """Süren güncellemeden ayrıl: ayrık hücre işleri arka planda sürer, hücre PENDING kalır (Updater.detach).
        Proje yeniden açılınca iş kendiliğinden benimsenir."""
        if not self.busy:
            return False
        fn = getattr(self.updater, "detach", None)
        if not callable(fn):
            return False
        self._queued_updates.clear()           # sıradaki güncellemeler ayrılmadan sonra başlamasın
        self._pending_edit = None
        self._edit_prepared = None
        fn()
        self.statusMessage.emit("Güncellemeden ayrılınıyor — iş arka planda sürüyor")
        self.logMessage.emit("info", "Ayrık hücre işleri arka planda sürüyor; proje yeniden açılınca izlenecek")
        return True

    def update_project(self):
        up = self.updater
        return self._run("Proje güncellemesi", lambda c: up.update_project(cancel=c))

    def refresh_project(self):
        up = self.updater
        return self._run("Proje yenileme", lambda c: _call_opt(up.refresh_project, cancel=c))

    def update_cell(self, uid):
        up = self.updater
        return self._run(f"{uid} güncellemesi", lambda c: up.update_cell(uid, cancel=c))

    def refresh_cell(self, uid):
        up = self.updater
        fn = getattr(up, "refresh_cell", None)
        if fn is None:
            return self.refresh_project()
        return self._run(f"{uid} yenileme", lambda c: _call_opt(fn, uid, cancel=c))

    def update_system(self, sid):
        up = self.updater
        return self._run(f"Sistem {sid} güncellemesi", lambda c: up.update_system(sid, cancel=c))

    def update_design_points(self, names=None):
        up = self.updater
        p = self.project
        if names is None:
            names = [dp.name for dp in p.design_points]
        names = list(names)
        return self._run("Tasarım noktası güncellemesi", lambda c: up.update_design_points(names, cancel=c))

    def run_background(self, label, fn):
        return self._run(label, fn)

    def wait(self, timeout_ms=60000):
        """Testler için: güncelleme bitene kadar olay döngüsünü döndür."""
        from PySide6.QtCore import QCoreApplication, QElapsedTimer
        t = QElapsedTimer()
        t.start()
        while self.busy and t.elapsed() < timeout_ms:
            QCoreApplication.processEvents()
            QThread.msleep(5)
        QCoreApplication.processEvents()
        return not self.busy


def _guess_best_paths(project, uid, state=None) -> dict:
    """Çekirdekte dx.best_paths yoksa: <dx hücre dizini>/en_iyi/ (ya da bitiş olayındaki best_dir) içinde ara."""
    out: dict = {}
    cands = []
    end = getattr(state, "end", None) or {}
    if end.get("best_dir"):
        cands.append(Path(end["best_dir"]))
    try:
        cands.append(project.cell_dir(uid, "dp0", create=False) / "en_iyi")
    except Exception:  # noqa: BLE001
        pass
    base = next((d for d in cands if d.is_dir()), None)
    if base is None:
        return out
    out["dir"] = str(base)

    def first(pattern):
        return next((str(x) for x in sorted(base.rglob(pattern))), "")
    out["geometry_pcad"] = first("*.pcad")
    out["geometry_step"] = first("geometry.step")
    out["mesh_cfg"] = first("mesh.cfg")
    for d in sorted(base.rglob("*")):
        if not d.is_dir():
            continue
        if d.name == "foamCase" and not out.get("mesh_case"):
            out["mesh_case"] = str(d)
        if d.name == "case" and d.parent.name == "setup" and not out.get("setup_case"):
            out["setup_case"] = str(d)
        if d.name == "case" and d.parent.name == "solution" and not out.get("solution_case"):
            out["solution_case"] = str(d)
        if d.name == "results" and not out.get("results_dir"):
            out["results_dir"] = str(d)
    log = first("log.*Foam")
    if log:
        out["solution_log"] = log
    return {k: v for k, v in out.items() if v}


def _proc_alive(proc) -> bool:
    try:
        return proc.poll() is None
    except Exception:  # noqa: BLE001
        return False


def _call_opt(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except TypeError:
        return fn(*args)
