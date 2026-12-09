"""Çözüm (Solution) hücresi: OSCAR (OpenFOAM v2106 Windows çalışma zamanı).

FoamStudio'nun `ui/mainwindow.calculate / _parallel_solver_jobs` dizisi taklit edilir:
  seri:      <bin>/<çözücü>.exe -case <vaka>
  paralel:   decomposePar -force -case <vaka>  [renumberMesh (mpiexec, -parallel)]
             <mpi>/mpiexec.exe -n N <bin>/<çözücü>.exe -parallel -case <vaka>   ->   reconstructPar -latestTime
Ortam `foamstudio.core.foamenv.FoamInstallation.environment()` (WM_PROJECT_DIR, PATH vb.).
Günlük `foamstudio.core.logparse.SolverLogParser` ile çözülür (kalıntılar, yakınsama, ölümcül hata).
"""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

from workbench.core.registry import CellType

from .base import (tool_setting, launch_gui, CellEngine, EngineContext, EngineError, EngineResult, check_cancel, guarded, num, run_process,
                   upstream_output)
from .foamtools import latest_time_dir, read_counts, read_boundary
from .oscar_common import foamstudio_command, foamstudio_env, gui_dir, app_cmd, load_foamstudio, native, require_installation, find_installation, sanitize_key

# fgmEWT'li durağan vakada yakınsama sonrası ortalama (designLoop specs/ornek_swirler.json: average_iterations 300).
# fgmEWT ile epsilon residualControl'dan çıkarıldığı için ölçüt artık sağlanabiliyor; ortalamasız durmak swirl_chamber'ı
# 2400 iterasyonluk çözüme göre ~-0.20 % kaydırıyordu (sınır 0.1 %).
EWT_AVERAGE_DEFAULT = 300

_SKIP = re.compile(r"^(processor\d+|postProcessing|log\..*|foamstudio_residuals\.json|foamstudio\.stop)$")


def _copy_case(src: Path, dst: Path) -> None:
    """Kurulum vakasını kopyalar; sonuç zamanları (>0), processor*, postProcessing ve günlükler atlanır."""
    shutil.rmtree(dst, ignore_errors=True)

    def ignore(d, names):
        out = []
        for n in names:
            p = Path(d) / n
            if Path(d) == src:
                if _SKIP.match(n):
                    out.append(n)
                    continue
                try:
                    if p.is_dir() and float(n) > 0:
                        out.append(n)
                except ValueError:
                    pass
        return out

    shutil.copytree(src, dst, ignore=ignore)


class SolutionLog:
    """Çözücü çıktısını izler: kalıntılar, yakınsama, ölümcül hata; günlüğe seyreltilmiş aktarım."""

    def __init__(self, fs, log, every: int = 10, start_iteration: int = 0, transient: bool = False):
        self.parser = fs.logparse.SolverLogParser(start_iteration=start_iteration, transient=transient)
        self.log = log
        self.every = max(1, every)
        self.last = None            # son IterationRecord
        self.converged_at = None
        self.fatal = None
        self.ended = False
        self.reports: dict = {}
        self._emit = True

    def feed(self, line: str) -> None:
        for ev in self.parser.feed(line):
            kind = ev[0]
            if kind == "iteration":
                self.last = ev[1]
            elif kind == "converged":
                self.converged_at = ev[1]
            elif kind == "fatal":
                self.fatal = ev[1]
            elif kind == "end":
                self.ended = True
            elif kind == "report":
                self.reports[ev[1].name] = ev[1]
        if line.startswith("Time = "):
            self._emit = (self.parser.iteration % self.every == 0) or self.parser.time_step <= 1
        if self._emit or self.parser.fatal_lines is not None or "solution converged" in line or "FOAM" in line:
            self.log(line)

    def close(self) -> None:
        for ev in self.parser.close():
            if ev[0] == "iteration":
                self.last = ev[1]
            elif ev[0] == "fatal":
                self.fatal = ev[1]


class OscarSolutionEngine(CellEngine):
    engine_id = "oscar_solution"
    cell_type = CellType.SOLUTION
    title = "OSCAR Çözüm"
    input_types = (CellType.SETUP, CellType.SOLUTION)

    # ------------------------------------------------------------------ sözleşme
    def accepts(self, src) -> bool:
        return src.type in (CellType.SETUP, CellType.SOLUTION)

    def validate(self, ctx) -> list[str]:
        msgs = []
        try:
            fs = load_foamstudio(ctx.settings)
        except EngineError as exc:
            return [str(exc)]
        inst = find_installation(ctx.settings, fs)
        if inst is None:
            msgs.append("OpenFOAM çalışma zamanı bulunamadı (Seçenekler > OSCAR çözücü klasörü).")
        elif self.nprocs(ctx) > 1 and not inst.parallel_available:
            msgs.append("Çok çekirdekli çalıştırma MS-MPI'li OSCAR kurulumu gerektirir.")
        return msgs

    def nprocs(self, ctx) -> int:
        v = (ctx.params or {}).get("nprocs", (ctx.cell.settings or {}).get("nprocs", 1))
        return max(1, int(round(num(v, 1))))

    def available_parameters(self, ctx) -> list[dict]:
        st = ctx.cell.settings or {}
        m = (ctx.cell.outputs or {}).get("metrics", {}) or {}
        out = [{"key": "iterations", "name": "İterasyon sayısı (üst sınır)", "value": st.get("iterations", 200),
                "unit": "", "direction": "input"},
               {"key": "nprocs", "name": "İşlemci sayısı", "value": st.get("nprocs", 1), "unit": "", "direction": "input"},
               {"key": "average_iterations", "name": "Yakınsama sonrası ortalama (iterasyon)",
                "value": st.get("average_iterations", EWT_AVERAGE_DEFAULT), "unit": "", "direction": "input"},
               {"key": "iterations_done", "name": "Yapılan iterasyon", "value": m.get("iterations_done", 0), "unit": "",
                "direction": "output"},
               {"key": "converged", "name": "Yakınsadı (1/0)", "value": m.get("converged", 0), "unit": "",
                "direction": "output"}]
        for k, v in m.items():
            if k.startswith("res_"):
                out.append({"key": k, "name": f"Son kalıntı {k[4:]}", "value": v, "unit": "", "direction": "output"})
        return out

    # ------------------------------------------------------------------ ön hazırlık
    def _map_previous(self, ctx, fs, inst, case: Path, env) -> bool:
        prev_cell, prev_case = upstream_output(ctx, "case_dir", types=(CellType.SOLUTION,))
        if not prev_cell or not (ctx.cell.settings or {}).get("init_from_previous", True):
            return False
        prev_time = (prev_cell.outputs or {}).get("latest_time") or latest_time_dir(prev_case)
        if not prev_time or not (Path(prev_case) / str(prev_time)).is_dir():
            ctx.log("NOT: önceki çözümün zaman dizini yok; başlangıç alanı kullanılacak.")
            return False
        if not inst.has_app("mapFields"):
            ctx.log("UYARI: mapFields bulunamadı; önceki çözümden başlatma atlandı.")
            return False
        (case / "system").mkdir(exist_ok=True)
        (case / "system" / "mapFieldsDict").write_text(
            "FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       dictionary;\n"
            "    object      mapFieldsDict;\n}\n\npatchMap ();\ncuttingPatches ();\n", encoding="utf-8")
        same = (read_counts(prev_case).get("nCells") == read_counts(case).get("nCells")
                and [p["name"] for p in read_boundary(prev_case)] == [p["name"] for p in read_boundary(case)])
        args = [native(prev_case), "-sourceTime", str(prev_time), "-case", native(case)]
        if same:
            args.insert(-2, "-consistent")
        rc = run_process(app_cmd(inst, "mapFields", args), cwd=case, env=env, log=ctx.log, cancel=ctx.cancel,
                         log_file=case / "log.mapFields")
        check_cancel(ctx)
        if rc != 0:
            ctx.log(f"UYARI: mapFields başarısız (kod {rc}); varsayılan başlangıç alanıyla devam.")
            return False
        ctx.log(f"Başlangıç alanı önceki çözümden eşlendi (t={prev_time}, {'tutarlı' if same else 'enterpolasyon'}).")
        return True

    # ------------------------------------------------------------------ güncelle
    # ------------------------------------------------------------------ düzenle = vakayı FoamStudio'da aç
    def edit(self, ctx):
        """Çözüm hücresi: vakayı (çözülmüşse sonuçlarıyla) FoamStudio'da açar — kalıntılar, raporlar, alanlar."""
        case = (ctx.cell.outputs or {}).get("case_dir")
        if not case or not os.path.isdir(case):
            _c, case = upstream_output(ctx, "case_dir", types=(CellType.SETUP,))
        if not case or not os.path.isdir(case):
            raise EngineError("Vaka dizini yok; önce Kurulum hücresini güncelleyin.")
        cmd = foamstudio_command(ctx.settings, case)
        ctx.log("> " + " ".join(cmd))
        launch_gui(cmd, env=foamstudio_env(ctx.settings), cwd=gui_dir(ctx.settings))
        return None                          # ayar geri alınmaz (yalnız izleme)

    @guarded
    def update(self, ctx) -> EngineResult:
        fs = load_foamstudio(ctx.settings)
        inst = require_installation(ctx.settings, fs)
        st = ctx.cell.settings or {}
        setup_cell, setup_case = upstream_output(ctx, "case_dir", types=(CellType.SETUP,))
        if not setup_case or not Path(setup_case).is_dir():
            raise EngineError("Üst hücrede kurulmuş vaka yok (önce Kurulum hücresini güncelleyin).")
        solver = (setup_cell.outputs or {}).get("solver") or ""
        case = ctx.workdir / "case"
        ctx.workdir.mkdir(parents=True, exist_ok=True)
        _copy_case(Path(setup_case), case)
        # modeli çözüm ayarlarıyla yeniden yaz (iterasyon, çekirdek sayısı -> controlDict, decomposeParDict)
        model = fs.model.CaseModel.load(case)
        nprocs = self.nprocs(ctx)
        iters = (ctx.params or {}).get("iterations", st.get("iterations"))
        if iters is not None:
            model.run.iterations = int(round(float(iters)))
        model.run.cores = nprocs
        pick = getattr(inst, "decomposition_method", None)      # Linux: scotch yoksa hierarchical
        if nprocs > 1 and pick is not None:
            m0 = getattr(model.run, "decomposition_method", "scotch")
            m1 = pick(m0)
            if m1 != m0:
                ctx.log(f"NOT: '{m0}' ayrıştırma yöntemi bu OpenFOAM'da yok; '{m1}' kullanılıyor.")
                model.run.decomposition_method = m1
        info = fs.polymesh.read_mesh_info(case)
        w = fs.casewriter.CaseWriter(model, case, mesh=info, version=inst.version, windows=inst.windows_binaries)
        if solver and solver != w.solver:   # Kurulum çıktısı eski kalmış olabilir (model FoamStudio'da değişti)
            ctx.log(f"NOT: vaka modeli {w.solver} gerektiriyor (Kurulum hücresi {solver} demişti); {w.solver} kullanılıyor.")
        solver = w.solver or solver
        flags = list(getattr(inst, "solver_flags", []) or [])
        self._set_average(ctx, model, w, flags)
        w.write_system()
        model.save(case)
        if not inst.has_app(solver):
            raise EngineError(f"Çözücü bulunamadı: {inst.exe(solver)}")
        if nprocs > 1 and not inst.parallel_available:
            raise EngineError("Çok çekirdekli çalıştırma için MS-MPI'li OSCAR kurulumu gerekli.")
        env = inst.environment()
        self._map_previous(ctx, fs, inst, case, env)
        check_cancel(ctx)
        slog = SolutionLog(fs, ctx.log, every=int(st.get("log_every", 10)), transient=not w.steady)
        logfile = case / f"log.{solver}"
        cn = native(case)
        if flags:       # writeFinal fonksiyon objesi kapalı: son iterasyonda yazılması için writeInterval = üst sınır
            cd = case / "system" / "controlDict"
            txt = cd.read_text(encoding="utf-8", errors="replace")
            n_it = int(model.run.iterations)
            cd.write_text(re.sub(r"(?m)^(\s*writeInterval\s+)\S+;", rf"\g<1>{n_it};", txt, count=1), encoding="utf-8")
        if nprocs == 1:
            rc = run_process(app_cmd(inst, solver, [*flags, "-case", cn]), cwd=case, env=env, log=slog.feed, cancel=ctx.cancel,
                             log_file=logfile)
        else:
            rc = self._parallel(ctx, inst, w, solver, nprocs, case, env, slog, logfile)
        if flags and rc == 0 and not slog.fatal:
            from .foam_fallback import write_surface_reports
            write_surface_reports(case, tool_setting(ctx.settings, "mesher_dir"), ctx.log)
        slog.close()
        averaged = False
        if not flags and rc == 0 and not slog.fatal and w.average_iterations() and slog.converged_at is not None:
            from .foam_fallback import write_mean_reports
            try:
                averaged = bool(write_mean_reports(case, tool_setting(ctx.settings, "mesher_dir"), ctx.log))
            except Exception as exc:  # noqa: BLE001  - anlık rapor değerleriyle devam
                ctx.log(f"UYARI: ortalama alanlardan rapor hesaplanamadı ({exc}); anlık değerler kullanılıyor.")
        check_cancel(ctx)
        if slog.fatal:
            raise EngineError("Çözücü ölümcül hata verdi: " + " ".join(
                [l.strip() for l in slog.fatal.splitlines() if l.strip()][:3])[:300])
        if rc != 0:
            raise EngineError(f"{solver} başarısız (çıkış kodu {rc}); bkz. {logfile}")
        t = latest_time_dir(case) or "0"
        converged = slog.converged_at is not None
        metrics: dict = {"iterations_done": float(slog.parser.iteration), "converged": 1.0 if converged else 0.0}
        if slog.last is not None:
            for label, v in slog.last.residuals.items():
                metrics["res_" + sanitize_key(label)] = float(v)
        outputs = {"case_dir": str(case), "log": str(logfile), "latest_time": t, "converged": converged,
                   "averaged_reports": averaged,
                   "solver": solver, "model": str(case / fs.model.PROJECT_FILE), "metrics": metrics}
        msg = (f"{solver}: {int(metrics['iterations_done'])} iterasyon, "
               + ("yakınsadı" if converged else "yakınsama ölçütü sağlanmadı"))
        return EngineResult(True, outputs=outputs, out_params=dict(metrics), message=msg)

    def _set_average(self, ctx, model, w, flags: list) -> None:
        """Yakınsama sonrası ortalama: hücre ayarı/parametresi varsa o; yoksa fgmEWT'li durağan vakada (FoamStudio'da 0
        bırakılmışsa) EWT_AVERAGE_DEFAULT. Diğer vakalarda FoamStudio modelindeki değer korunur."""
        res = model.residuals
        v = (ctx.params or {}).get("average_iterations", (ctx.cell.settings or {}).get("average_iterations"))
        if v not in (None, ""):
            res.average_iterations = max(0, int(round(num(v, 0))))
        elif w.steady and w.ewt and not int(getattr(res, "average_iterations", 0) or 0):
            res.average_iterations = EWT_AVERAGE_DEFAULT
            ctx.log(f"NOT: fgmEWT'li durağan vaka: yakınsama ölçütü sağlanınca {EWT_AVERAGE_DEFAULT} iterasyon daha "
                    "çözülüp ortalama alınacak (Çözüm hücresi > Yakınsama sonrası ortalama).")
        if w.steady and w.ewt and w.residual_control() and not w.average_iterations():
            ctx.log("UYARI: fgmEWT ile epsilon yakınsama ölçütünde değil; ortalama kapalıyken çözüm ölçüt sağlanır "
                    "sağlanmaz ortalamasız durur (metriklerde ~0.2 % sapma görülebilir).")
        if flags and w.average_iterations():
            ctx.log("UYARI: bu OpenFOAM kurulumunda fonksiyon objeleri kapalı; yakınsama sonrası ortalama ve erken "
                    "durdurma çalışmaz, çözüm iterasyon üst sınırına kadar sürer.")

    def _parallel(self, ctx, inst, w, solver: str, n: int, case: Path, env, slog, logfile: Path) -> int:
        cn = native(case)
        for app in ("decomposePar", "reconstructPar"):
            if not inst.has_app(app):
                raise EngineError(f"OpenFOAM aracı bulunamadı: {app}")
        mpi_cmd = getattr(inst, "mpi_command", None)       # Linux: mpirun --allow-run-as-root --oversubscribe -np N
        mpiexec = str(inst.mpi_bin / ("mpiexec.exe" if inst.windows_binaries else "mpiexec"))
        rc = run_process(app_cmd(inst, "decomposePar", ["-force", "-case", cn]), cwd=case, env=env, log=ctx.log,
                         cancel=ctx.cancel, log_file=case / "log.decomposePar")
        check_cancel(ctx)
        if rc != 0:
            raise EngineError(f"decomposePar başarısız (kod {rc})")
        renum = getattr(w, "renumber_after_decompose", None)
        if renum is not None and renum() and inst.has_app("renumberMesh"):
            rargs = ["-parallel", "-overwrite", "-latestTime", "-dict", f"{cn}/system/renumberMeshDict", "-case", cn]
            rc = run_process(mpi_cmd(n, "renumberMesh", rargs) if mpi_cmd else
                             [mpiexec, "-n", str(n), str(inst.exe("renumberMesh")), *rargs], cwd=case, env=env,
                             log=ctx.log, cancel=ctx.cancel, log_file=case / "log.renumberMesh")
            check_cancel(ctx)
            if rc != 0:
                raise EngineError(f"renumberMesh başarısız (kod {rc})")
        sargs = [*(getattr(inst, "solver_flags", []) or []), "-parallel", "-case", cn]
        rc = run_process(mpi_cmd(n, solver, sargs) if mpi_cmd else [mpiexec, "-n", str(n), str(inst.exe(solver)), *sargs],
                         cwd=case, env=env,
                         log=slog.feed, cancel=ctx.cancel, log_file=logfile)
        check_cancel(ctx)
        if rc != 0:
            return rc
        rc2 = run_process(app_cmd(inst, "reconstructPar", ["-latestTime", "-case", cn]), cwd=case, env=env, log=ctx.log,
                          cancel=ctx.cancel, log_file=case / "log.reconstructPar")
        check_cancel(ctx)
        if rc2 != 0:
            raise EngineError(f"reconstructPar başarısız (kod {rc2})")
        return 0
