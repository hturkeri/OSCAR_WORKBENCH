"""Çözüm (Solution) hücresi: OSCAR Private çözücüsü (`oscar_private <case.json>`).

Akış: Kurulum vakası kopyalanır -> iterasyon (parametre/ayar) case.json'a işlenir -> eski durdurma dosyaları silinir ->
`run_process` ile çalıştırılır (stdout'taki `Iter` satırları seyreltilerek günlüğe) -> iptalde ÖNCE `oscar_private.stop`
yazılır, ≤ 4 s beklenir (toplam iptal ≤ 5 s), sonra süreç ağacı öldürülür -> koşu sonrası durdurma dosyaları silinir -> `results/summary.json`.
Çözücü hatası (çıkış kodu 1 / summary status=error / `HATA:` satırı) EngineError olarak gösterilir.
"""
from __future__ import annotations

import threading
from pathlib import Path

from workbench.core.registry import CellType

from .base import (RC_CANCELLED, RC_START_FAILED, CellEngine, EngineCancelled, EngineError, EngineResult, guarded, num,
                   read_json_atomic, run_process, upstream_output, write_json_atomic)
from .oscar_private_common import (CASE_FILE, RESULTS_SUBDIR, SOLVER_NAME, STOP_WAIT_S, accepts_private, copy_case, is_private_cell,
                                   last_error_line, metrics_from_summary, parse_iter_line, remove_stop_files,
                                   solver_exe, solver_missing_message, write_stop_file)

import os


class _ThinLog:
    """stdout satırlarını günlüğe seyrelterek aktarır (ilk, her N'inci ve son `Iter`; diğer tüm satırlar aynen)."""

    def __init__(self, log, every: int):
        self.log = log
        self.every = max(1, int(every))
        self.pending: str | None = None
        self.last_iter = 0
        self.last_vals: dict = {}
        self.final_line = ""

    def feed(self, line: str) -> None:
        r = parse_iter_line(line)
        if r is not None:
            n, vals, _t = r
            self.last_iter, self.last_vals = n, vals
            if n <= 1 or n % self.every == 0:
                self.pending = None
                self.log(line)
            else:
                self.pending = line
            return
        if self.pending is not None:       # YAKINSADI / DURDURULDU / Rapor ... öncesi son ilerleme satırı
            self.log(self.pending)
            self.pending = None
        if line.startswith("Bitti:"):
            self.final_line = line
        self.log(line)

    def close(self) -> None:
        if self.pending is not None:
            self.log(self.pending)
            self.pending = None


class OscarPrivateSolutionEngine(CellEngine):
    engine_id = "oscar_private_solution"
    cell_type = CellType.SOLUTION
    title = "OSCAR Private Çözüm"
    input_types = (CellType.SETUP,)

    def accepts(self, src) -> bool:
        return accepts_private(CellType.SOLUTION, src)

    def validate(self, ctx) -> list[str]:
        exe = solver_exe(ctx.settings)
        msgs = [] if os.path.isfile(exe) else [solver_missing_message(exe)]
        msgs += self._foreign_inputs(ctx)
        return msgs

    @staticmethod
    def _foreign_inputs(ctx) -> list[str]:
        """Paylaşım (share) bağı motor kuralını atlayabilir: OpenFOAM Kurulum hücresi bu çözücüye bağlanmışsa uyar."""
        return [f"{c.uid}: OpenFOAM Kurulum hücresi OSCAR Private çözücüsüne bağlanamaz (OSCAR Private Kurulum gerekli)."
                for c in (ctx.inputs or []) if c.type == CellType.SETUP and not is_private_cell(c)]

    def log_path(self, ctx):
        return str(Path(ctx.workdir) / "case" / f"log.{SOLVER_NAME}")

    def available_parameters(self, ctx) -> list[dict]:
        st = ctx.cell.settings or {}
        m = (ctx.cell.outputs or {}).get("metrics", {}) or {}
        out = [{"key": "iterations", "name": "İterasyon sayısı (üst sınır)", "value": st.get("iterations", 500),
                "unit": "", "direction": "input"}]
        for k, name, unit in (("iterations_done", "Yapılan iterasyon", ""), ("converged", "Yakınsadı (1/0)", ""),
                              ("inlet_mass_flow", "Giriş debisi", "kg/s"), ("pressure_drop", "Basınç düşümü", "Pa")):
            out.append({"key": k, "name": name, "value": m.get(k, 0.0), "unit": unit, "direction": "output"})
        for k, v in m.items():
            if k.startswith("res_"):
                out.append({"key": k, "name": f"Son kalıntı {k[4:]}", "value": v, "unit": "", "direction": "output"})
            elif "." in k:
                n, f = k.rsplit(".", 1)
                unit = {"mass_flow": "kg/s", "p_avg": "Pa", "T_avg": "K", "heat_rate": "W"}.get(f, "")
                out.append({"key": k, "name": f"{n}: {f}", "value": v, "unit": unit, "direction": "output"})
        return out

    # ------------------------------------------------------------------ güncelle
    @guarded
    def update(self, ctx) -> EngineResult:
        exe = solver_exe(ctx.settings)
        if not os.path.isfile(exe):
            raise EngineError(solver_missing_message(exe))
        st = ctx.cell.settings or {}
        foreign = self._foreign_inputs(ctx)
        if foreign:
            raise EngineError(" ".join(foreign))
        _c, setup_case = upstream_output(ctx, "case_dir", types=(CellType.SETUP,))
        if not setup_case or not (Path(setup_case) / CASE_FILE).is_file():
            raise EngineError("Üst hücrede kurulmuş vaka yok (önce Kurulum hücresini güncelleyin).")
        ctx.workdir.mkdir(parents=True, exist_ok=True)
        case_dir = ctx.workdir / "case"
        copy_case(Path(setup_case), case_dir)
        case_file = case_dir / CASE_FILE
        case = read_json_atomic(case_file)
        if not isinstance(case, dict):
            raise EngineError(f"Vaka dosyası okunamadı: {case_file}")
        iters = (ctx.params or {}).get("iterations", st.get("iterations"))
        if iters is not None and num(iters) is not None:
            case.setdefault("control", {})["iterations"] = max(1, int(round(num(iters))))
        write_json_atomic(case_file, case)
        remove_stop_files(case_dir)              # çözücü silmez: eski dosya yeni koşuyu 1. iterasyonda durdururdu
        results = case_dir / RESULTS_SUBDIR

        thin = _ThinLog(ctx.log, int(st.get("log_every", 10)))
        cap: list[str] = []
        kill = threading.Event()                 # run_process'in gerçek öldürme olayı (iptal ≤5 s zarif durdurmadan sonra)
        done = threading.Event()

        def watcher():
            while not done.is_set():
                if ctx.cancel.wait(0.05):
                    write_stop_file(case_dir)         # zarif durdurma: çözücü her iterasyonda dosyaya bakar
                    if not done.wait(STOP_WAIT_S):
                        kill.set()                    # STOP_WAIT_S (4 s) içinde bitmediyse süreç ağacını öldür
                    return

        def feed(line: str) -> None:
            cap.append(line)
            thin.feed(line)

        w = threading.Thread(target=watcher, daemon=True)
        w.start()
        log_file = case_dir / f"log.{SOLVER_NAME}"
        try:
            rc = run_process([exe, str(case_file)], cwd=case_dir, log=feed, cancel=kill, log_file=log_file)
        finally:
            done.set()
            w.join(timeout=2)
            thin.close()
            remove_stop_files(case_dir)
        if ctx.cancel.is_set():
            raise EngineCancelled()
        if rc == RC_START_FAILED:
            raise EngineError(solver_missing_message(exe))
        summary = read_json_atomic(results / "summary.json")
        if rc != 0 or (isinstance(summary, dict) and summary.get("status") == "error"):
            msg = ""
            if isinstance(summary, dict) and summary.get("status") == "error":
                msg = str(summary.get("message") or "")
            msg = msg or last_error_line(cap) or f"çıkış kodu {rc}"
            raise EngineError(f"OSCAR Private hatası: {msg}")
        if not isinstance(summary, dict):
            raise EngineError(f"Çözücü summary.json üretmedi: {results / 'summary.json'}")
        metrics = metrics_from_summary(summary)
        files = summary.get("files") or {}
        outputs = {"case_dir": str(case_dir), "case_file": str(case_file), "results_dir": str(results),
                   "summary": str(results / "summary.json"), "log": str(log_file), "solver": SOLVER_NAME,
                   "status": summary.get("status"), "converged": bool(summary.get("converged")),
                   "latest_time": str(int(summary.get("iterations", 0))), "metrics": metrics}
        for key, fk in (("result_vtu", "volume"), ("boundary_vtp", "boundary"), ("residuals_csv", "history")):
            fn = files.get(fk)
            if fn and (results / fn).is_file():
                outputs[key] = str(results / fn)
        msg = f"OSCAR Private: {int(metrics['iterations_done'])} iterasyon, " + (
            "yakınsadı" if outputs["converged"] else {"stopped": "durduruldu"}.get(summary.get("status"),
                                                                                  "yakınsama ölçütü sağlanmadı"))
        return EngineResult(True, outputs=outputs, out_params=dict(metrics), message=msg)
