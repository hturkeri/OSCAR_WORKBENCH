"""Güncelleyici: bağımlılık sırası, motor çağrısı, durum yayılımı, iptal, tasarım noktası döngüsü."""
from __future__ import annotations

import copy
import shutil
import threading
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from .journal import journaled_updater
from .params import DesignPoint, Value, dp_dirname
from .registry import CELL_INFO
from .settings import WorkbenchSettings
from .states import CellState

if TYPE_CHECKING:  # pragma: no cover
    from .project import Cell, Project

try:  # SPEC §7 sözleşmesi (engines ajanı)
    from workbench.engines.base import EngineContext  # type: ignore
except Exception:  # noqa: BLE001 - motor paketi henüz yoksa aynı alanlı yedek
    @dataclass
    class EngineContext:  # type: ignore[no-redef]
        project: Any
        cell: Any
        workdir: Path
        inputs: list = field(default_factory=list)
        params: dict = field(default_factory=dict)
        log: Callable[[str], None] = print
        cancel: threading.Event = field(default_factory=threading.Event)
        settings: Any = None
        publish: Any = None
        simulated: bool = False

LogFn = Callable[[str, str], None]
StageFn = Callable[[dict], None]


def _default_log(level: str, text: str) -> None:
    print(f"[{level}] {text}")


class Updater:
    """Hücre/sistem/proje güncelleme. Qt'siz; GUI bunu bir iş parçacığında çağırır.

    log(level, text): level ∈ {"info","warning","error"}.
    engines: EngineRegistry (get(engine_id)) ya da onu döndüren sıfır argümanlı fabrika (tembel).
    """

    def __init__(self, project: "Project", engines: Any = None, log: LogFn | None = None,
                 settings: WorkbenchSettings | None = None):
        self.project = project
        self._engines_src = engines
        self._engines: Any = None
        self.log: LogFn = log or _default_log
        self.settings = settings
        self._in_call = False
        self.cancel_event = threading.Event()
        self._stage_cb: StageFn | None = None    # DX izleme: değerlendirme sırasında hücre başlangıç/bitişi
        self._req_last: dict = {}                # son _run'ın İsterler durumları {cid: durum}
        # ayrık hücre işleri (CANLI_IZLEME_PLAN §3.5)
        self.detach_event = threading.Event()    # "arka planda sürdür": dp0 hücre işini bırak, hücre PENDING kalır
        self.force_event = threading.Event()     # zorla durdur: hücre işinin süreç ağacı hemen öldürülür
        self.on_cell_job: Callable[[str, dict], None] | None = None   # (uid, JobInfo.to_dict()) iş başladı/bağlandı
        self._active_cancel: threading.Event | None = None
        self._running_dp0 = True

    # ------------------------------------------------------------------ motorlar
    @property
    def engines(self) -> Any:
        if self._engines is None:
            src = self._engines_src
            if src is None:
                from .journal import make_engine_registry
                src = make_engine_registry()
            elif callable(src) and not hasattr(src, "get"):
                src = src()
            self._engines = src
            if self.project.engines is None:
                self.project.engines = src
            if getattr(self.project, "settings", None) is None and self.settings is not None:
                self.project.settings = self.settings
        return self._engines

    def _get_settings(self) -> WorkbenchSettings:
        if self.settings is None:
            self.settings = WorkbenchSettings.load()
        if getattr(self.project, "settings", None) is None:
            self.project.settings = self.settings
        return self.settings

    def engine_for(self, cell: "Cell") -> Any:
        try:
            return self.engines.get(cell.engine_id)
        except Exception:  # noqa: BLE001
            return None

    # ------------------------------------------------------------------ DX izleme (aşama bildirimi)
    def _stage(self, cell: "Cell", state: str, message: str = "", log: str | None = None,
               outputs: dict | None = None, workdir: Path | None = None) -> None:
        """on_stage geri çağırmasına {cid, cell, cell_type, state, message, log, outputs, workdir} gönder."""
        cb = self._stage_cb
        if cb is None:
            return
        try:
            cb({"cid": cell.cid, "cell": cell.uid, "cell_type": cell.type.value, "state": state,
                "message": message or "", "log": log, "outputs": outputs or {},
                "workdir": str(workdir) if workdir is not None else None})
        except Exception:  # noqa: BLE001 - izleme hatası güncellemeyi bozmasın
            pass

    @staticmethod
    def _guess_log(cell: "Cell", ctx: Any, eng: Any) -> str | None:
        """Çalışmaya başlarken motorun yazacağı günlük dosyası (motor değiştirilmeden tahmin).

        Motorda ``log_path(ctx)`` varsa o; çözüm hücresinde ``<workdir>/case/log.<çözücü>`` (OSCAR),
        sahte motorda ``<workdir>/log.<çözücü>``. Çözücü adı üst Kurulum hücresinin ``outputs["solver"]``'ından.
        """
        fn = getattr(eng, "log_path", None)
        if callable(fn):
            try:
                r = fn(ctx)
                return str(r) if r else None
            except Exception:  # noqa: BLE001
                pass
        from .registry import CellType
        if cell.type != CellType.SOLUTION:
            return None
        solver = ""
        for i in getattr(ctx, "inputs", []) or []:
            solver = str((i.outputs or {}).get("solver") or "") or solver
        solver = solver or str((cell.outputs or {}).get("solver") or "")
        if not solver:
            return None
        wd = Path(ctx.workdir)
        if type(eng).__module__.endswith(".fake"):
            return str(wd / f"log.{solver}")
        return str(wd / "case" / f"log.{solver}")

    def make_context(self, cell: "Cell", dp: str = "dp0", values: dict[str, Value] | None = None,
                     cancel: threading.Event | None = None) -> Any:
        """Hücre için EngineContext (GUI 'Düzenle' için de kullanılır)."""
        prj = self.project
        if values is None:
            values = prj.dp_values(_dp_name(prj, dp))
        params = {(p.key or p.name): values.get(p.id, p.value)
                  for p in prj.parameters.values() if p.owner_cid == cell.cid and p.direction == "input"}
        uid = cell.uid
        return EngineContext(
            project=prj, cell=cell, workdir=prj.cell_dir(cell.cid, dp), inputs=prj.inputs(cell),
            params=params, log=lambda text, _u=uid: self.log("info", f"[{_u}] {text}"),
            cancel=cancel or threading.Event(), settings=self._get_settings(),
            simulated=bool(getattr(self.engine_for(cell), "simulated", False)))

    # ------------------------------------------------------------------ çekirdek döngü
    def _plan(self, targets: list[str]) -> list[str]:
        prj = self.project
        need: set[str] = set()
        for cid in targets:
            need.add(cid)
            need |= prj._ancestors(cid)
        return prj._topo(need)

    def _run(self, targets: list[str], dp: str = "dp0", values: dict[str, Value] | None = None,
             force: bool = False, cancel: threading.Event | None = None,
             dp_obj: DesignPoint | None = None) -> bool:
        """targets (cid) ve üstlerini sırayla güncelle. Tüm hedefler UP_TO_DATE ise True."""
        prj = self.project
        cancel = cancel or self.cancel_event
        is_dp0 = dp_dirname(dp) == "dp0"
        self._active_cancel, self._running_dp0 = cancel, is_dp0
        if not is_dp0 and self.detach_event.is_set():
            cancel.set()                          # dp0 dışında "arka planda sürdür" = iptal
        with prj.lock:
            order = self._plan(targets)
            if values is None:
                values = prj.dp_values(_dp_name(prj, dp))
        if self._stage_cb is not None:
            for cid in order:
                c0 = prj._cells.get(cid)
                if c0 is not None and not CELL_INFO[c0.type].dx and c0.state != CellState.UNFULFILLED:
                    self._stage(c0, "pending")
        bad: set[str] = set()
        for cid in order:
            cell = prj._cells.get(cid)
            if cell is None:
                continue
            if CELL_INFO[cell.type].dx:
                if cid in targets and is_dp0:
                    ok = self._run_dx(cell, cancel)
                    if not ok:
                        bad.add(cid)
                continue
            if cancel.is_set() or (is_dp0 and self.detach_event.is_set()):
                return False
            with prj.lock:
                ins = prj._input_cids(cell)
                upstream_bad = any(i in bad or prj._cells[i].state != CellState.UP_TO_DATE for i in ins
                                   if not CELL_INFO[prj._cells[i].type].dx)
            if cell.state == CellState.UNFULFILLED or upstream_bad:
                bad.add(cid)
                if upstream_bad:
                    self._stage(cell, "failed", "Üst hücre güncel değil")
                continue
            if not force and cell.state == CellState.UP_TO_DATE:
                self._stage(cell, "uptodate", cell.message, outputs=cell.outputs)
                continue
            if not self._update_one(cell, dp, values, cancel, is_dp0):
                bad.add(cid)
                if cancel.is_set() or (is_dp0 and self.detach_event.is_set()):
                    return False
        # İsterler: bağlı araçlar güncellendikten sonra sağlanma durumu (docs/ISTERLER.md §4)
        from . import requirements as _rq
        try:
            self._req_last = _rq.after_run(prj, order, values, _dp_name(prj, dp) if is_dp0 else dp, is_dp0)
        except Exception as exc:  # noqa: BLE001 - durum toplama güncellemeyi bozmasın
            self._req_last = {}
            self.log("warning", f"İster durumu toplanamadı: {exc}")
        if is_dp0:
            with prj.lock:
                prj._recompute_derived()
            prj.emit("parameters")
        return not (bad & set(targets)) and all(
            prj._cells[t].state == CellState.UP_TO_DATE for t in targets
            if t in prj._cells and not CELL_INFO[prj._cells[t].type].dx)

    def _update_one(self, cell: "Cell", dp: str, values: dict[str, Value], cancel: threading.Event,
                    is_dp0: bool) -> bool:
        prep = self._prepare_one(cell, dp, values, cancel)
        if prep is None:
            return False
        eng, ctx = prep
        uid = cell.uid
        try:
            res = self._execute(eng, ctx, cell, dp)
        except Exception as exc:  # noqa: BLE001
            self.log("error", f"[{uid}] Hata: {exc}\n{traceback.format_exc()}")
            with self.project.lock:
                self.project._set_state(cell, CellState.FAILED, str(exc))
            self._stage(cell, "failed", str(exc), workdir=ctx.workdir)
            return False
        from . import celljobs
        if res is celljobs.DETACHED:
            # MiHAD işi bıraktı; iş arka planda sürüyor, hücre PENDING kalır (yeniden açılışta adopt_running)
            self.log("warning", f"[{uid}] iş arka planda sürüyor")
            self._stage(cell, "failed", "İş arka planda sürüyor", workdir=ctx.workdir)
            return False
        return self._apply_result(cell, ctx, res, values, cancel, is_dp0)

    def _prepare_one(self, cell: "Cell", dp: str, values: dict[str, Value], cancel: threading.Event):
        """Motoru bul, bağlamı kur, doğrula, hücreyi PENDING yap → (motor, ctx) ya da None (hata işlendi)."""
        prj = self.project
        uid = cell.uid
        eng = self.engine_for(cell)
        if eng is None:
            with prj.lock:
                prj._set_state(cell, CellState.FAILED, f"Motor bulunamadı: {cell.engine_id}")
            self.log("error", f"[{uid}] Motor bulunamadı: {cell.engine_id}")
            self._stage(cell, "failed", f"Motor bulunamadı: {cell.engine_id}")
            return None
        with prj.lock:
            ctx = self.make_context(cell, dp, values, cancel)
        try:
            problems = list(eng.validate(ctx) or [])
        except Exception as exc:  # noqa: BLE001
            problems = [f"validate hatası: {exc}"]
        if problems:
            with prj.lock:
                prj._set_state(cell, CellState.ATTENTION, "; ".join(problems))
            self.log("warning", f"[{uid}] Dikkat: {'; '.join(problems)}")
            self._stage(cell, "failed", "; ".join(problems), workdir=ctx.workdir)
            return None
        with prj.lock:
            prj._set_state(cell, CellState.PENDING, "")
        if self._stage_cb is not None:
            self._stage(cell, "running", log=self._guess_log(cell, ctx, eng), workdir=ctx.workdir)
        self.log("info", f"[{uid}] {cell.title or cell.type.value} güncelleniyor ({dp_dirname(dp)})")
        return eng, ctx

    def _execute(self, eng: Any, ctx: Any, cell: "Cell", dp: str) -> Any:
        """Motoru çalıştır: ayrık hücre işi (celljobs.enabled) ya da süreç içinde eng.update(ctx).
        Dönüş: EngineResult ya da celljobs.DETACHED."""
        from . import celljobs
        if not celljobs.enabled(eng, dp):
            return eng.update(ctx)
        uid = cell.uid

        def on_job(job, _u=uid):
            cb = self.on_cell_job
            if cb is not None:
                try:
                    cb(_u, job.to_dict())
                except Exception:  # noqa: BLE001
                    pass
        return celljobs.run(eng, ctx, dp, log=ctx.log, cancel=ctx.cancel, detach=self.detach_event,
                            force=self.force_event, owner={"app": "mihad"}, on_job=on_job)

    def _apply_result(self, cell: "Cell", ctx: Any, res: Any, values: dict[str, Value], cancel: threading.Event,
                      is_dp0: bool) -> bool:
        """Motor sonucunu hücreye uygula (çıktılar, çıktı parametreleri, durum)."""
        prj = self.project
        uid = cell.uid
        r_out = dict(getattr(res, "outputs", {}) or {})
        r_log = r_out.get("log") if isinstance(r_out.get("log"), str) else None
        if cancel is not None and cancel.is_set():
            with prj.lock:
                prj._set_state(cell, CellState.INTERRUPTED, "İptal edildi")
            self.log("warning", f"[{uid}] İptal edildi")
            self._stage(cell, "failed", "İptal edildi", log=r_log, workdir=ctx.workdir)
            return False
        if not getattr(res, "ok", False):
            msg = getattr(res, "message", "") or "Güncelleme başarısız"
            with prj.lock:
                prj._set_state(cell, CellState.INTERRUPTED if msg == "İptal edildi" else CellState.FAILED, msg)
            self.log("error", f"[{uid}] {msg}")
            self._stage(cell, "failed", msg, log=r_log, outputs=r_out, workdir=ctx.workdir)
            return False
        with prj.lock:
            cell.outputs = dict(getattr(res, "outputs", {}) or {})
            outp = dict(getattr(res, "out_params", {}) or {})
            cell.last_out_params = copy.deepcopy(outp)
            for p in prj.parameters.values():
                if p.owner_cid == cell.cid and p.direction == "output":
                    k = p.key or p.name
                    if k in outp:
                        values[p.id] = outp[k]
                        if is_dp0:
                            p.value = outp[k]
                            prj.dp0().values[p.id] = outp[k]
            prj._set_state(cell, CellState.UP_TO_DATE, getattr(res, "message", "") or "")
        self.log("info", f"[{uid}] tamam")
        self._stage(cell, "uptodate", getattr(res, "message", "") or "", log=r_log, outputs=r_out,
                    workdir=ctx.workdir)
        return True

    def _run_dx(self, cell: "Cell", cancel: threading.Event) -> bool:
        from . import dx
        from .registry import CellType
        if cell.type == CellType.DOE:
            return dx.run_doe(self.project, self, cell.cid, cancel=cancel)
        return dx.run_optimization(self.project, self, cell.cid, cancel=cancel)

    def _finish_dp0(self, ok: bool) -> None:
        prj = self.project
        with prj.lock:
            dp0 = prj.dp0()
            all_ok = all(c.state == CellState.UP_TO_DATE for c in prj._cells.values()
                         if not CELL_INFO[c.type].dx and c.state != CellState.UNFULFILLED)
            dp0.state = "uptodate" if ok and all_ok else ("failed" if not ok else "update")
            dp0.values = prj.parameter_set.evaluate_derived(dp0.values)
        prj.emit("design_points")

    # ------------------------------------------------------------------ kamu API
    @journaled_updater
    def update_cell(self, uid: str, dp: str = "dp0", cancel: threading.Event | None = None) -> bool:
        """Hücreyi (önce üst hücreleri) güncelle."""
        self._top_reset()
        c = self.project.get_cell(uid)
        ok = self._run([c.cid], dp=dp, cancel=cancel)
        if dp_dirname(dp) == "dp0":
            self._finish_dp0(ok)
        return ok

    @journaled_updater
    def update_system(self, sys_id: str, dp: str = "dp0", cancel: threading.Event | None = None) -> bool:
        self._top_reset()
        s = self.project.get_system(sys_id)
        ok = self._run(list(s.cell_ids), dp=dp, cancel=cancel)
        if dp_dirname(dp) == "dp0":
            self._finish_dp0(ok)
        return ok

    @journaled_updater
    def update_project(self, dp: str = "dp0", cancel: threading.Event | None = None,
                       include_dx: bool = False) -> bool:
        """Tüm (DX dışı; include_dx=True ise DX dahil) hücreleri güncelle. UNFULFILLED hücreler atlanır."""
        self._top_reset()
        prj = self.project
        with prj.lock:
            targets = [c.cid for c in prj._cells.values()
                       if c.state != CellState.UNFULFILLED and (include_dx or not CELL_INFO[c.type].dx)]
        ok = self._run(targets, dp=dp, cancel=cancel)
        if dp_dirname(dp) == "dp0":
            self._finish_dp0(ok)
        return ok

    @journaled_updater
    def refresh_project(self) -> None:
        """Yenile: üst verisi değişmiş hücreler veriyi alır (motorda varsa refresh(ctx)) ve UPDATE_REQUIRED olur."""
        prj = self.project
        for c in prj.topological_cells():
            if c.state != CellState.REFRESH_REQUIRED:
                continue
            eng = self.engine_for(c)
            if eng is not None and hasattr(eng, "refresh"):
                try:
                    with prj.lock:
                        ctx = self.make_context(c)
                    eng.refresh(ctx)
                except Exception as exc:  # noqa: BLE001
                    self.log("warning", f"[{c.uid}] yenileme hatası: {exc}")
            with prj.lock:
                prj._set_state(c, CellState.UPDATE_REQUIRED)

    @journaled_updater
    def refresh_cell(self, uid: str) -> None:
        """Tek hücreyi yenile (ANSYS: hücrede Refresh): üst verisi değişmişse (REFRESH_REQUIRED) veriyi alır
        (motorda varsa refresh(ctx)) ve UPDATE_REQUIRED olur. Yenilenmesi gerekmiyorsa bir şey yapmaz."""
        prj = self.project
        c = prj.get_cell(uid)
        if c.state != CellState.REFRESH_REQUIRED:
            return
        eng = self.engine_for(c)
        if eng is not None and hasattr(eng, "refresh"):
            try:
                with prj.lock:
                    ctx = self.make_context(c)
                eng.refresh(ctx)
            except Exception as exc:  # noqa: BLE001
                self.log("warning", f"[{c.uid}] yenileme hatası: {exc}")
        with prj.lock:
            prj._set_state(c, CellState.UPDATE_REQUIRED)

    def cancel(self) -> None:
        """Varsayılan iptal olayını tetikle (GUI 'Durdur')."""
        self.cancel_event.set()

    # ------------------------------------------------------------------ ayrık hücre işleri (CANLI_IZLEME_PLAN §3.5)
    def detach(self) -> None:
        """Süren dp0 hücre işini arka planda bırak (MiHAD kapanırken). dp0 dışı DP/DX'te iptal gibi davranır."""
        self.detach_event.set()
        if not self._running_dp0 and self._active_cancel is not None:
            self._active_cancel.set()

    def force_stop(self) -> None:
        """Zorla durdur: iptal + hücre işinin / süreç içi araçların süreç ağaçları hemen öldürülür."""
        self.force_event.set()
        (self._active_cancel or self.cancel_event).set()
        try:
            from workbench.engines.base import kill_live_processes
            kill_live_processes()
        except Exception:  # noqa: BLE001
            pass

    def _top_reset(self) -> None:
        j = getattr(self.project, "journal", None)
        if j is None or getattr(j, "depth", 1) <= 1:      # iç içe çağrılarda (DX → update) temizleme
            self.reset_events()

    def reset_events(self) -> None:
        """Yeni bir güncelleme öncesi ayrılma/zorla durdurma olaylarını temizle."""
        self.detach_event.clear()
        self.force_event.clear()

    def cell_job(self, uid: str, dp: str = "dp0"):
        """Hücrenin son ayrık motor işi (detjob.JobInfo; etkin ya da bitmiş) ya da None."""
        from . import celljobs
        try:
            cell = self.project.get_cell(uid)
        except Exception:  # noqa: BLE001
            return None
        return celljobs.find(self.project, cell, dp)

    def adopt_running(self, uids: list[str] | None = None,
                      cancel: threading.Event | None = None) -> dict[str, bool]:
        """Proje açılışında hücre işlerini benimse: etkin + girdi anahtarı aynı → PENDING, bitene kadar izlenir ve
        sonuç uygulanır; bitmiş (done/error) + anahtar aynı + hücre güncel değil → result.json doğrudan uygulanır;
        anahtar farklı → uyarı, durum değişmez. Dönüş {uid: hücre güncel mi}."""
        from . import celljobs, detjob
        prj = self.project
        cancel = cancel or self.cancel_event
        self.reset_events()        # önceki güncellemeden kalan zorla durdur/ayrıl olayı benimsenen işi öldürmesin
        self._active_cancel, self._running_dp0 = cancel, True
        res_map: dict[str, bool] = {}
        try:
            pairs = celljobs.scan_project(prj, self.engines)
        except Exception as exc:  # noqa: BLE001
            self.log("warning", f"Hücre işleri taranamadı: {exc}")
            return res_map
        if uids is not None:
            want = set(uids)
            pairs = [(c, j) for c, j in pairs if c.uid in want or c.cid in want]
        applied = False
        for cell, job in pairs:
            if cancel.is_set() or self.detach_event.is_set():
                break
            uid = cell.uid
            eng = self.engine_for(cell)
            if eng is None:
                continue
            with prj.lock:
                values = prj.dp_values(_dp_name(prj, "dp0"))
                ctx = self.make_context(cell, "dp0", values, cancel)
            key = celljobs.input_key(eng, ctx)
            if job.input_key != key:
                if job.active():
                    self.log("warning", f"[{uid}] süren iş farklı girdilerle başlatılmış; benimsenmedi ({job.job_id})")
                continue
            if job.active():
                with prj.lock:
                    prj._set_state(cell, CellState.PENDING, "")
                self.log("info", f"[{uid}] süren iş izleniyor ({job.job_id})")
                if self.on_cell_job is not None:
                    try:
                        self.on_cell_job(uid, job.to_dict())
                    except Exception:  # noqa: BLE001
                        pass
                res = celljobs.wait_result(job, ctx, log=ctx.log, cancel=cancel, detach=self.detach_event,
                                           force=self.force_event, from_start=False)
                if res is celljobs.DETACHED:
                    self.log("warning", f"[{uid}] iş arka planda sürüyor")
                    res_map[uid] = False
                    continue
            elif job.state in ("done", "error") and cell.state != CellState.UP_TO_DATE:
                res = celljobs.result_from_job(job)
                self.log("info", f"[{uid}] MiHAD kapalıyken biten işin sonucu uygulanıyor ({job.job_id})")
            else:
                if job.state == "lost":
                    detjob.reap(job)
                continue
            res_map[uid] = self._apply_result(cell, ctx, res, values, cancel, True)
            applied = True
        if applied:
            with prj.lock:
                prj._recompute_derived()
            prj.emit("parameters")
            self._finish_dp0(all(res_map.values()))
        return res_map

    # ------------------------------------------------------------------ tasarım noktaları
    def _snapshot(self) -> dict:
        prj = self.project
        return {
            "cells": {cid: (c.state, copy.deepcopy(c.outputs), c.message, copy.deepcopy(c.last_out_params))
                      for cid, c in prj._cells.items()},
            "params": {pid: p.value for pid, p in prj.parameters.items()},
        }

    def _restore(self, snap: dict) -> None:
        prj = self.project
        for cid, (st, out, msg, lop) in snap["cells"].items():
            c = prj._cells.get(cid)
            if c is None:
                continue
            c.outputs, c.last_out_params = out, lop
            prj._set_state(c, st, msg)
        for pid, v in snap["params"].items():
            if pid in prj.parameters:
                prj.parameters[pid].value = v

    def run_design_point(self, dp: DesignPoint, cancel: threading.Event | None = None,
                         keep_files: bool | None = None, on_stage: StageFn | None = None) -> bool:
        """Tek bir (DP0 dışı ya da geçici) DP'yi kendi dizininde çalıştır; DP0 durumunu geri yükle.

        on_stage(info): her zincir hücresi için aşama bildirimi (pending/running/uptodate/failed; bkz. _stage).
        """
        if on_stage is not None:
            prev, self._stage_cb = self._stage_cb, on_stage
            try:
                return self.run_design_point(dp, cancel, keep_files)
            finally:
                self._stage_cb = prev
        prj = self.project
        cancel = cancel or self.cancel_event
        with prj.lock:
            snap = self._snapshot()
            values = prj.parameter_set.evaluate_derived(dp.values)
            targets = []
            for c in prj._cells.values():
                if CELL_INFO[c.type].dx or c.state == CellState.UNFULFILLED:
                    continue
                c.state = CellState.UPDATE_REQUIRED
                targets.append(c.cid)
        self.log("info", f"Tasarım noktası {dp.name} güncelleniyor")
        ok = False
        self._req_last = {}
        try:
            ok = self._run(targets, dp=dp.name, values=values, force=True, cancel=cancel, dp_obj=dp)
        finally:
            with prj.lock:
                self._restore(snap)
                if self._req_last:
                    from . import requirements as _rq
                    _rq.remember_dp(prj, self._req_last, dp.name)
                dp.values = prj.parameter_set.evaluate_derived(values)
                dp.state = "uptodate" if ok else ("update" if cancel.is_set() else "failed")
                dp.message = "" if ok else ("İptal edildi" if cancel.is_set() else "Güncelleme başarısız")
        keep = self._get_settings().keep_dp_files if keep_files is None else keep_files
        if not keep and not dp.retain:
            shutil.rmtree(prj.dir / dp_dirname(dp.name), ignore_errors=True)
        return ok

    @journaled_updater
    def update_design_points(self, names: list[str] | None = None, cancel: threading.Event | None = None,
                             keep_files: bool | None = None) -> dict[str, bool]:
        """Seçili (None = tümü) DP'leri güncelle; her DP kendi dizininde (dp1/...)."""
        self._top_reset()
        prj = self.project
        cancel = cancel or self.cancel_event
        names = names if names is not None else [d.name for d in prj.design_points]
        res: dict[str, bool] = {}
        for n in names:
            if cancel.is_set():
                break
            dp = prj.get_design_point(n)
            if dp is prj.dp0():
                ok = self._run([c.cid for c in prj._cells.values()
                                if c.state != CellState.UNFULFILLED and not CELL_INFO[c.type].dx], cancel=cancel)
                self._finish_dp0(ok)
                res[dp.name] = ok
            else:
                res[dp.name] = self.run_design_point(dp, cancel, keep_files)
            prj.emit("design_points")
        return res

    def evaluate(self, values: dict[str, Value], name: str = "eval",
                 cancel: threading.Event | None = None, keep_files: bool | None = False,
                 on_stage: StageFn | None = None) -> tuple[bool, dict]:
        """Tabloya eklemeden geçici DP değerlendir (optimizasyon için). (ok, tüm değerler).

        Dizin: ``<proje>_files/dp_<ad>/``; on_stage: bkz. run_design_point.
        """
        prj = self.project
        with prj.lock:
            base = {pid: v for pid, v in prj.dp0().values.items()}
            for k, v in values.items():
                base[prj.find_parameter(k).id] = v
        dp = DesignPoint(name=name, values=base)
        ok = self.run_design_point(dp, cancel, keep_files, on_stage=on_stage)
        return ok, dict(dp.values)


def _dp_name(prj: "Project", dp: str) -> str:
    d = dp_dirname(dp)
    for x in prj.design_points:
        if dp_dirname(x.name) == d:
            return x.name
    return "DP0"
