"""Çözüm (Solution) hücresi: OSCAR Private çözücüsü (`oscar_private <case.json>`) — FoamStudio vakası (İP-F4).

Akış: Kurulum vakası (FoamStudio case/ + foamstudio.json + case.json) kopyalanır (solution_oscar._copy_case kuralları:
sonuç zamanları, postProcessing, günlükler, kalıntı geçmişi atlanır; kopyada kalan postProcessing/ ve >0 zaman dizinleri de
temizlenir — 0/ ve Kurulum vakasına dokunulmaz) -> iterasyon (parametre/ayar) foamstudio.json'a işlenir -> model
`oscar_private_foamstudio.translate` ile YENİDEN çevrilir (FoamStudio'da sonradan yapılan değişiklikler de alınır;
`output.foam` açık, `case_dir` = çözüm vaka kökü) -> eski durdurma dosyaları silinir -> `run_process` ile çalıştırılır
(stdout'taki `Iter` satırları seyreltilerek günlüğe) -> iptalde ÖNCE `oscar_private.stop` yazılır, ≤ 4 s beklenir (toplam
iptal ≤ 5 s), sonra süreç ağacı öldürülür -> `results/summary.json`; `results/residuals.csv` -> `foamstudio_residuals.json`,
foamstudio.json `iteration_count` güncellenir, `<vaka>.foam` yazılır (FoamStudio / ParaView sonuçları <N>/ alanlarından,
raporları postProcessing/<ad>/0/*.dat'tan okur). OpenFOAM gerekmez. Çözücü hatası (çıkış kodu 1 / summary status=error /
`HATA:` satırı) EngineError olarak gösterilir. Düzenle: vakayı OSCAR Private FoamStudio kopyasında açar.
"""
from __future__ import annotations

import os
import shutil
import threading
from pathlib import Path

from workbench.core.registry import CellType

from .base import (RC_START_FAILED, CellEngine, EngineCancelled, EngineError, EngineResult, guarded, launch_gui, num,
                   read_json_atomic, run_process, upstream_output, write_json_atomic)

try:                                    # ayrık iş izleyicisine durum yayını (yoksa sessizce atlanır)
    from .base import publish
except ImportError:                     # pragma: no cover - publish'i olmayan Workbench sürümleri
    def publish(ctx, **kv) -> None:
        fn = getattr(ctx, "publish", None)
        if fn is None:
            return
        try:
            fn({k: (str(v) if isinstance(v, os.PathLike) else v) for k, v in kv.items()})
        except Exception:  # noqa: BLE001
            pass
from .oscar_private_common import (CASE_FILE, RESULTS_SUBDIR, SOLVER_NAME, STOP_WAIT_S, accepts_private, is_private_cell,
                                   last_error_line, metrics_from_summary, parse_iter_line, patches_from_polymesh,
                                   private_foamstudio_command, private_foamstudio_env, private_gui_dir, remove_stop_files,
                                   solver_exe, solver_missing_message, write_stop_file)
from .oscar_private_foamstudio import RES_FILE, residuals_to_foamstudio, translate
from .solution_oscar import _copy_case

MODEL_FILE = "foamstudio.json"


def clean_solution_copy(case_dir: Path) -> None:
    """Çözüm kopyasında eski sonuçları temizler: postProcessing/, results/ ve 0'dan büyük zaman dizinleri (0/ korunur).
    Gerekçe: results_oscar okuyucuları postProcessing/<ad>/ altındaki en büyük zamanı seçer; kalıntı dizinler OSCAR
    Private'ın 0/ dosyasını gölgelerdi. YALNIZ çözüm motorunun kendi kopyasında çağrılır."""
    for sub in ("postProcessing", RESULTS_SUBDIR):
        shutil.rmtree(case_dir / sub, ignore_errors=True)
    for d in list(case_dir.iterdir()) if case_dir.is_dir() else []:
        if d.is_dir():
            try:
                t = float(d.name)
            except ValueError:
                continue
            if t > 0:
                shutil.rmtree(d, ignore_errors=True)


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
    #: update() ayrık hücre işçisinde (CANLI_IZLEME_PLAN §3)
    detached_update = True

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

    # ------------------------------------------------------------------ düzenle = vakayı FoamStudio kopyasında aç
    def edit(self, ctx):
        """Çözüm hücresi: vakayı (çözülmüşse <N>/ alanları ve kalıntı geçmişiyle) OSCAR Private FoamStudio kopyasında açar."""
        case = (ctx.cell.outputs or {}).get("case_dir")
        if not case or not os.path.isdir(case):
            _c, case = upstream_output(ctx, "case_dir", types=(CellType.SETUP,))
        if not case or not os.path.isdir(case):
            raise EngineError("Vaka dizini yok; önce Kurulum hücresini güncelleyin.")
        cmd = private_foamstudio_command(ctx.settings, case)
        ctx.log("> " + " ".join(cmd))
        launch_gui(cmd, env=private_foamstudio_env(ctx.settings), cwd=private_gui_dir(ctx.settings))
        return None                          # ayar geri alınmaz (yalnız izleme)

    def watch(self, ctx, job):
        """Süren çözüm işini OSCAR Private FoamStudio kopyasında izleme kipinde aç (DETJOB_WATCH)."""
        w = dict(getattr(job, "watch", None) or {})
        case = w.get("case_dir") or str(Path(ctx.workdir) / "case")
        if not os.path.isdir(case):
            raise EngineError("Çözüm vakası henüz hazırlanmadı; biraz sonra yeniden deneyin.")
        cmd = private_foamstudio_command(ctx.settings, case)
        env = dict(private_foamstudio_env(ctx.settings))
        env.pop("DESIGNLOOP_SAVE_TO", None)
        env["DETJOB_WATCH"] = str(getattr(job, "job_dir", job))
        ctx.log("> " + " ".join(cmd) + f"   (izleme: DETJOB_WATCH={env['DETJOB_WATCH']})")
        return launch_gui(cmd, env=env, cwd=private_gui_dir(ctx.settings))

    # ------------------------------------------------------------------ vaka hazırlığı
    def _prepare(self, ctx, setup_case: Path, case_dir: Path) -> tuple[Path, dict, dict]:
        """Kopyala + temizle + iterasyon + yeniden çeviri. Döner: (case.json yolu, vaka sözlüğü, model sözlüğü)."""
        st = ctx.cell.settings or {}
        _copy_case(setup_case, case_dir)
        clean_solution_copy(case_dir)
        mf = case_dir / MODEL_FILE
        model = read_json_atomic(mf)
        iters = (ctx.params or {}).get("iterations", st.get("iterations"))
        if not isinstance(model, dict):
            # eski (FoamStudio öncesi) Kurulum çıktısı: yalnız case.json -> olduğu gibi çöz
            case = read_json_atomic(case_dir / CASE_FILE)
            if not isinstance(case, dict):
                raise EngineError(f"Vaka modeli okunamadı: {mf} (Kurulum hücresini yeniden güncelleyin).")
            ctx.log("NOT: Kurulum vakasında foamstudio.json yok (eski sürüm); case.json olduğu gibi çözülüyor. "
                    "MiHAD CFD ile görmek için Kurulum hücresini güncelleyin.")
            if iters is not None and num(iters) is not None:
                case.setdefault("control", {})["iterations"] = max(1, int(round(num(iters))))
            write_json_atomic(case_dir / CASE_FILE, case)
            return case_dir / CASE_FILE, case, {}
        if iters is not None and num(iters) is not None:
            model.setdefault("run", {})["iterations"] = max(1, int(round(num(iters))))
        model["iteration_count"] = 0
        model["last_solver"] = SOLVER_NAME
        write_json_atomic(mf, model)
        tsettings = dict(st)
        # Kurulum hücresinin çeviri ayarları (continuity_tolerance, mesh_scale ...) Kurulum'dan gelir
        sc, _ = upstream_output(ctx, "case_dir", types=(CellType.SETUP,))
        for k, v in ((sc.settings if sc is not None else None) or {}).items():
            if k in ("continuity_tolerance", "mesh_scale", "freestream", "force_coeffs"):
                tsettings.setdefault(k, v)
        case, issues = translate(model, patches_from_polymesh(case_dir), tsettings)
        errors = [i for i in issues if i[0] == "error"]
        if errors:
            raise EngineError("OSCAR Private bu MiHAD CFD ayarlarını desteklemiyor: "
                              + " | ".join(f"{p}: {m}" for _lv, p, m in errors))
        for lv, path, msg in issues:
            if lv == "warning":
                ctx.log(f"[UYARI] {path}: {msg}")
        foam = case.setdefault("output", {}).setdefault("foam", {})
        if isinstance(foam, dict):
            foam["enabled"] = True
            foam["case_dir"] = str(case_dir.resolve())
        write_json_atomic(case_dir / CASE_FILE, case)
        return case_dir / CASE_FILE, case, model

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
        case_file, case, model = self._prepare(ctx, Path(setup_case), case_dir)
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
        publish(ctx, phase="solver", gui_ready=True, log=log_file, solver=SOLVER_NAME, case_dir=case_dir,
                start_iteration=0, transient=False)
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
        n_done = int(summary.get("iterations", 0))
        outputs = {"case_dir": str(case_dir), "case_file": str(case_file), "results_dir": str(results),
                   "summary": str(results / "summary.json"), "log": str(log_file), "solver": SOLVER_NAME,
                   "status": summary.get("status"), "converged": bool(summary.get("converged")),
                   "latest_time": str(n_done), "metrics": metrics}
        for key, fk in (("result_vtu", "volume"), ("boundary_vtp", "boundary"), ("residuals_csv", "history")):
            fn = files.get(fk)
            if fn and (results / fn).is_file():
                outputs[key] = str(results / fn)
        self._foamstudio_outputs(ctx, case_dir, results, model, n_done, outputs)
        msg = f"OSCAR Private: {int(metrics['iterations_done'])} iterasyon, " + (
            "yakınsadı" if outputs["converged"] else {"stopped": "durduruldu"}.get(summary.get("status"),
                                                                                  "yakınsama ölçütü sağlanmadı"))
        return EngineResult(True, outputs=outputs, out_params=dict(metrics), message=msg)

    @staticmethod
    def _foamstudio_outputs(ctx, case_dir: Path, results: Path, model: dict, n_done: int, outputs: dict) -> None:
        """FoamStudio'nun sonuçları görebilmesi için: kalıntı geçmişi, iteration_count, <vaka>.foam."""
        csv_path = Path(outputs.get("residuals_csv") or results / "residuals.csv")
        if csv_path.is_file():
            try:
                n = residuals_to_foamstudio(csv_path, case_dir / RES_FILE)
                outputs["residuals_json"] = str(case_dir / RES_FILE)
                ctx.log(f"Kalıntı geçmişi MiHAD CFD biçiminde yazıldı ({n} kayıt): {case_dir / RES_FILE}")
            except (OSError, ValueError) as exc:
                ctx.log(f"UYARI: residuals.csv MiHAD CFD biçimine çevrilemedi: {exc}")
        if model:
            model["iteration_count"] = n_done
            write_json_atomic(case_dir / MODEL_FILE, model)
            outputs["model"] = str(case_dir / MODEL_FILE)
        if model and not (case_dir / str(n_done)).is_dir():
            ctx.log(f"UYARI: OpenFOAM biçiminde sonuç alanları ({n_done}/) yazılmadı; FoamStudio/ParaView alan göremez.")
        foam = case_dir / f"{case_dir.name}.foam"
        try:
            foam.touch()
            outputs["foam_file"] = str(foam)
        except OSError:
            pass
