"""OSCAR Private arka ucu (İP-F7/F8) - FoamStudio kopyasının Calculate / Interrupt / yetenek profili bağlantısı.

FoamStudio'nun (bilesenler/oscar/GUI) birebir kopyası olan bu GUI, OpenFOAM yerine OSCAR Private çözücüsünü
(bilesenler/oscar_private/bin/oscar_private[.exe]) çalıştırır. Görünüm ve kullanım aynıdır; farklar yalnız bu
modülde ve `core/capabilities.py`'de toplanmıştır:

* Calculate: FoamStudio modeli (foamstudio.json) İP-F3 çeviricisiyle (`workbench/engines/oscar_private_foamstudio.py`,
  `translate`) OSCAR Private vaka JSON'una çevrilir, çözücü `oscar_private <vaka.json>` ile FoamRunner üzerinden
  başlatılır; stdout satırları (`Iter N  Ux .. p .. cont .. k .. omega .. T ..`) FoamStudio'nun kalıntı grafiğine
  canlı beslenir. Rapor grafikleri İP-F2'nin `postProcessing/<ad>/0/*.dat` dosyalarından beslenir.
* Interrupt: vaka kökünde `oscar_private.stop` dosyası (çözücü iterasyon sonunda durur, sonuçları yazar);
  ikinci basış süreci öldürür.
* OpenFOAM kurulumu gerekmez: açılış uyarısı yok, OpenFOAM aracı isteyen işlevler gri (capabilities).
"""
from __future__ import annotations

import contextlib
import importlib.util
import json
import math
import os
import re
import sys
from pathlib import Path

from .core.logparse import IterationRecord

PRIVATE_APP_NAME = "OSCAR Private CFD"
SOLVER_APP = "oscar_private"
CASE_JSON = "oscar_private_case.json"
STOP_NAME = "oscar_private.stop"
LOG_NAME = "log.oscar_private"
NEW_CASE_HINT = ("Next step: File > Import > Mesh > OSCAR case / polyMesh folder "
                 "(the polyMesh written by the Workbench mesher).")
TRANSLATOR_REL = Path("workbench") / "engines" / "oscar_private_foamstudio.py"

GUI_DIR = Path(__file__).resolve().parents[1]           # .../bilesenler/oscar_private/GUI
OP_DIR = GUI_DIR.parent                                  # .../bilesenler/oscar_private
WORKBENCH_ROOT = OP_DIR.parents[1]                       # ANSYS_WORKBENCH kökü


class BackendError(RuntimeError):
    pass


# --------------------------------------------------------------------------------------------- konumlar
def solver_exe() -> Path:
    """Çözücü: OSCAR_PRIVATE_EXE > MTAGWB_OSCAR_PRIVATE_EXE > <oscar_private>/bin/oscar_private(.exe)."""
    for var in ("OSCAR_PRIVATE_EXE", "MTAGWB_OSCAR_PRIVATE_EXE"):
        v = os.environ.get(var)
        if v:
            return Path(v)
    b = OP_DIR / "bin"
    names = ("oscar_private.exe", "oscar_private") if sys.platform.startswith("win") else \
        ("oscar_private", "oscar_private.exe")
    for n in names:
        if (b / n).is_file():
            return b / n
    return b / names[0]


def translator_path() -> Path:
    v = os.environ.get("OSCAR_PRIVATE_TRANSLATOR")
    return Path(v) if v else WORKBENCH_ROOT / TRANSLATOR_REL


_translator = None


def load_translator(force: bool = False):
    """İP-F3 çeviricisini (saf Python) dosya yolundan yükler; Workbench paketini içe aktarmaz."""
    global _translator
    if _translator is not None and not force:
        return _translator
    p = translator_path()
    if not p.is_file():
        raise BackendError(f"OSCAR Private çeviricisi bulunamadı: {p}\n(Workbench'in workbench/engines/"
                           "oscar_private_foamstudio.py dosyası gerekli; ya da OSCAR_PRIVATE_TRANSLATOR ile yol verin.)")
    spec = importlib.util.spec_from_file_location("oscar_private_foamstudio", p)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception as exc:  # noqa: BLE001
        raise BackendError(f"OSCAR Private çeviricisi yüklenemedi ({p}): {exc}") from exc
    if not hasattr(mod, "translate"):
        raise BackendError(f"OSCAR Private çeviricisinde translate() yok: {p}")
    _translator = mod
    return mod


def build_case(model, case_dir: Path, patches) -> tuple[dict, list[tuple[str, str, str]]]:
    """FoamStudio CaseModel -> (OSCAR Private vaka sözlüğü, sorunlar). Canlı grafik için her iterasyon yazdırılır."""
    tr = load_translator()
    case, issues = tr.translate(json.loads(model.to_json()), patches, None)
    case.setdefault("control", {})["log_interval"] = 1
    return case, list(issues)


# --------------------------------------------------------------------------------------------- stdout ayrıştırıcı
ITER_RE = re.compile(r"^Iter\s+(\d+)\s+(.*?)(?:\s+t\s+([-+.\deE]+)s)?\s*$")
PAIR_RE = re.compile(r"([A-Za-z]+)\s+([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?|nan|-?inf)")
RESIDUAL_LABELS = {"p": "continuity", "Ux": "x-velocity", "Uy": "y-velocity", "Uz": "z-velocity",
                   "T": "energy", "k": "k", "omega": "omega"}
SKIP_KEYS = {"cont", "pIt"}
INFO_PREFIXES = ("Vaka:", "UYARI:", "Fizik:", "Sayısal:", "Rapor ", "Sonuçlar:", "Bitti:", "DURDURULDU:",
                 "Yalnız ısı", "OSCAR Private")


class PrivateLogParser:
    """OSCAR Private stdout'unu FoamStudio SolverLogParser olaylarına çevirir (aynı arayüz: feed/close/iteration)."""

    def __init__(self, start_iteration: int = 0, transient: bool = False):
        self.start = start_iteration
        self.iteration = start_iteration
        self.transient = False
        self.finished = False
        self.converged_at: int | None = None
        self.fatal_message: str | None = None
        self.stopped = False
        self.status: str | None = None
        self.warnings: list[str] = []
        self.patch_reports: dict[str, dict[str, float]] = {}

    def feed(self, line: str) -> list[tuple]:
        s = line.rstrip("\r\n")
        m = ITER_RE.match(s)
        if m:
            it = self.start + int(m.group(1))
            res = {}
            for key, val in PAIR_RE.findall(m.group(2)):
                lab = RESIDUAL_LABELS.get(key)
                if lab is None or key in SKIP_KEYS:
                    continue
                try:
                    v = float(val)
                except ValueError:
                    continue
                res[lab] = v
            self.iteration = it
            rec = IterationRecord(it, float(it), res)
            if m.group(3):
                rec.clock = float(m.group(3))
            return [("iteration", rec)]
        if s.startswith("YAKINSADI:"):
            self.converged_at = self.iteration
            return [("converged", self.iteration)]
        if s.startswith("HATA:"):
            self.fatal_message = s[5:].strip()
            return [("fatal", self.fatal_message)]
        if s.startswith("UYARI:"):
            self.warnings.append(s[6:].strip())
            return []
        if s.startswith("DURDURULDU:"):
            self.stopped = True
            return []
        if s.startswith("Rapor "):
            parts = s.split()
            if len(parts) > 1:
                vals = {}
                for k, v in re.findall(r"(\w+)=([-+.\deE]+|nan|-?inf)", s):
                    try:
                        vals[k] = float(v)
                    except ValueError:
                        pass
                self.patch_reports[parts[1]] = vals
            return []
        if s.startswith("Bitti:"):
            self.finished = True
            mm = re.search(r"durum (\S+)", s)
            self.status = mm.group(1) if mm else None
            return [("end",)]
        return []

    def close(self) -> list[tuple]:
        return []


def is_info_line(line: str) -> bool:
    return line.startswith(INFO_PREFIXES)


# --------------------------------------------------------------------------------------------- rapor dosyaları
def read_report_dat(path: Path) -> list[tuple[int, list[float]]]:
    """OpenFOAM işlev nesnesi biçimli .dat (yorum '#', sütunlar: zaman/iterasyon değer...) -> [(iter, [değerler])].

    İP-F2 sözleşmesi: postProcessing/<ad>/0/*.dat, satır başı iterasyon; vektörler '(x y z)' olabilir."""
    out = []
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        toks = ln.replace("(", " ").replace(")", " ").replace(",", " ").split()
        try:
            it = int(round(float(toks[0])))
            vals = [float(t) for t in toks[1:]]
        except (ValueError, IndexError):
            continue
        if vals and all(math.isfinite(v) for v in vals):
            out.append((it, vals))
    return out


def report_dat_files(case_dir: Path, fo: str) -> list[Path]:
    d = Path(case_dir) / "postProcessing" / fo
    if not d.is_dir():
        return []
    files = []
    for t in sorted(d.iterdir()):
        if t.is_dir():
            files += sorted(p for p in t.glob("*.dat"))
    return files


# --------------------------------------------------------------------------------------------- Qt: ayarlar / pencereler
def make_settings():
    """Ayrı QSettings deposu: OSCAR Private kopyası FoamStudio (OpenFOAM) tercihlerini paylaşmaz."""
    from PySide6.QtCore import QSettings
    from .config import Settings
    s = Settings()
    s.q = QSettings("FoamStudio", "OSCARPrivate-CFD")
    return s


def private_launcher_class():
    from .ui.dialogs.misc_dialogs import LauncherDialog
    from .core import capabilities as caps

    class PrivateLauncherDialog(LauncherDialog):
        """FoamStudio başlatıcısı; OpenFOAM kurulum satırı gizli, kurulum gerektirmez."""

        def __init__(self, settings, inst=None, parent=None):
            super().__init__(settings, None, parent)
            self.setWindowTitle(f"{PRIVATE_APP_NAME} Launcher")
            caps.apply_policy(self)

        def _check_foam(self):
            self.inst = None
            if hasattr(self, "foam_info"):
                self.foam_info.setText("")
            if hasattr(self, "processors"):
                self.processors.setEnabled(False)
            if hasattr(self, "par_note"):
                self.par_note.setText("OSCAR Private: serial solver")

        def _start(self):
            self.settings.set("solver_processes", 1)
            self.settings.set("preview_boundary_on_open", self.disp.isChecked())
            self.settings.set("raw_console", self.raw.isChecked())
            if self.wd.text():
                self.settings.set("last_dir", self.wd.text())
            self.accept()

    return PrivateLauncherDialog


def private_main_window_class():
    """MainWindow alt sınıfı: yalnız çözücü/araç bağlantıları değişir; arayüz FoamStudio ile aynıdır."""
    from PySide6.QtCore import QObject, QEvent, QTimer
    from PySide6.QtWidgets import QMessageBox, QDialog, QApplication
    from .core import capabilities as caps
    from .core import polymesh
    from .core.runner import FoamJob
    from .ui.mainwindow import MainWindow, RES_FILE

    class _PolicyFilter(QObject):
        """Gösterilen her iletişim kutusuna yetenek profilini uygular (dialog kodu değiştirilmeden)."""

        def __init__(self, mw):
            super().__init__(mw)
            self.mw = mw

        def eventFilter(self, obj, ev):
            if ev.type() == QEvent.Show and isinstance(obj, QDialog):
                try:
                    caps.apply_policy(obj, self.mw)
                except Exception:  # noqa: BLE001 - profil uygulanamasa da arayüz çalışmalı
                    pass
            return False

    class PrivateMainWindow(MainWindow):
        backend_name = SOLVER_APP

        def __init__(self, settings, inst=None):
            self._no_foam_ok = False
            self._report_timer = None
            super().__init__(settings, None)
            self.setProperty("oscarPrivate", True)
            # FoamStudio açılış iletisi OpenFOAM kurulumu ister; OSCAR Private'ta kurulum gerekmez
            from . import __version__, APP_TITLE
            self.console.clear()
            self.console.write(f"{APP_TITLE} {__version__}")
            exe = solver_exe()
            if exe.is_file():
                self.console.write(f"OSCAR Private solver: {exe}")
            else:
                self.console.warn(f"OSCAR Private solver not found: {exe}")
            self.console.write("Start with File > New Case / Import Mesh, or File > Open Case.")
            caps.apply_ribbon_policy(self)
            for page in self.pages.values():
                self._wrap_page(page)
            self._policy_filter = _PolicyFilter(self)
            app = QApplication.instance()
            if app is not None:
                app.installEventFilter(self._policy_filter)
            self._report_timer = QTimer(self)
            self._report_timer.setInterval(1000)
            self._report_timer.timeout.connect(self._poll_reports)
            self._update_status()

        # ------------------------------------------------------------ yardımcılar
        def _wrap_page(self, page):
            orig = page.refresh

            def refresh(_orig=orig, _page=page):
                _orig()
                caps.apply_policy(_page, self)
            page.refresh = refresh
            caps.apply_policy(page, self)

        @contextlib.contextmanager
        def _no_foam(self):
            old = self._no_foam_ok
            self._no_foam_ok = True
            try:
                yield
            finally:
                self._no_foam_ok = old

        def require_foam(self) -> bool:
            if self._no_foam_ok:
                return True
            QMessageBox.information(self, PRIVATE_APP_NAME, caps.NEEDS_OPENFOAM_TIP + ".")
            return False

        def _update_status(self):
            if not hasattr(self, "sb_foam"):
                return
            exe = solver_exe()
            self.sb_foam.setText(f"OSCAR Private: {exe.name}" if exe.is_file() else
                                 "OSCAR Private: solver not found")
            self.sb_solver.setText(f"Application: {SOLVER_APP}")
            self.sb_case.setText(str(self.case_dir) if self.case_dir else "No case")

        def _patches(self):
            return [(p.name, p.type) for p in polymesh.read_boundary(self.case_dir)]

        # ------------------------------------------------------------ OpenFOAM'sız izinli işlemler
        def new_case(self, folder: str | None = None):
            """FoamStudio'nun 'Box Mesh' ipucu yerine polyMesh içe aktarmayı önerir (Box Mesh burada kapalı)."""
            con = self.console
            orig = con.write

            def write(text, color=None, _orig=orig):
                if isinstance(text, str) and text.startswith("Next step:") and "Box Mesh" in text:
                    text = NEW_CASE_HINT
                return _orig(text, color)
            con.write = write
            try:
                return super().new_case(folder)
            finally:
                del con.write

        def initialize(self):
            if self.model.init.method == "hybrid":
                self.model.init.method = "standard"
                self.console.write("OSCAR Private: hybrid initialization is not available - standard is used.")
            with self._no_foam():
                return super().initialize()

        def import_mesh(self, kind: str):
            if kind not in caps.SUPPORTED_MESH_IMPORT:
                QMessageBox.information(self, PRIVATE_APP_NAME, caps.NEEDS_OPENFOAM_TIP + ".")
                return
            with self._no_foam():
                return super().import_mesh(kind)

        def edit_model(self, key: str):
            if key in caps.UNSUPPORTED_MODELS:
                QMessageBox.information(self, "Models", caps.UNSUPPORTED_TIP + ".")
                return
            return super().edit_model(key)

        def dlg_patch(self):
            QMessageBox.information(self, "Patch", caps.UNSUPPORTED_TIP + ".")

        def preferences(self):
            from .ui.dialogs.misc_dialogs import PreferencesDialog
            dlg = PreferencesDialog(self.settings, self)
            if dlg.exec():
                dlg.save()
                self.console.raw_toggle.setChecked(self.settings.get("raw_console", False, bool))
                self._update_status()

        def check_case(self):
            if not self.require_mesh():
                return
            try:
                _case, issues = build_case(self.model, self.case_dir, self._patches())
            except BackendError as exc:
                QMessageBox.warning(self, "Case Check", str(exc))
                return
            from PySide6.QtWidgets import QListWidget, QListWidgetItem, QLabel
            from .ui.widgets import FluentDialog
            from .ui.icons import icon
            dlg = FluentDialog("Case Check", self, buttons=("Close",))
            lst = QListWidget()
            if not issues:
                lst.addItem(QListWidgetItem(icon("check"), "No problems found."))
            for lv, path, t in issues:
                ico = {"error": "stop", "warning": "light", "info": "info"}.get(lv, "info")
                lst.addItem(QListWidgetItem(icon(ico), f"{lv.upper()}: {t}  [{path}]"))
            dlg.body.addWidget(QLabel(f"OSCAR Private application: <b>{SOLVER_APP}</b>"))
            dlg.body.addWidget(lst)
            dlg.resize(620, 300)
            dlg.exec()

        # ------------------------------------------------------------ Calculate
        def calculate(self):
            if not self.require_mesh() or self.runner.busy:
                return
            exe = solver_exe()
            if not exe.is_file():
                QMessageBox.warning(self, "Calculate", f"OSCAR Private solver not found:\n{exe}\n"
                                                       "(bilesenler/oscar_private/bin or OSCAR_PRIVATE_EXE)")
                return
            try:
                case, issues = build_case(self.model, self.case_dir, self._patches())
            except BackendError as exc:
                QMessageBox.warning(self, "Calculate", str(exc))
                return
            errs = [(p, t) for lv, p, t in issues if lv == "error"]
            for lv, p, t in issues:
                (self.console.error if lv == "error" else self.console.warn if lv == "warning"
                 else self.console.write)(f"OSCAR Private {lv}: {t}")
            if errs:
                QMessageBox.warning(self, "Calculate", "OSCAR Private cannot solve this case:\n\n" +
                                    "\n".join(f"- {t}" for _p, t in errs))
                return
            try:
                self.graphics.wait()
                if not (self.case_dir / "0").is_dir():
                    # output.foam (İP-F1) alanları 0/ şablonlarından yazar: başlatılmamış vakada standart başlatma
                    w0 = self.writer()
                    w0.initialize_properties_from_inlet()
                    w0.write_all(write_fields=True)
                    self.model.last_solver = w0.solver
                    self.console.write("Standard initialization written to 0/ (OSCAR Private result fields).")
                self.writer().remove_results()            # eski <N>/ ve postProcessing/ (0/ kalır)
                for p in (self.case_dir / STOP_NAME, self.case_dir / "results" / STOP_NAME):
                    p.unlink(missing_ok=True)
                (self.case_dir / CASE_JSON).write_text(json.dumps(case, indent=1), encoding="utf-8")
                self.model.save(self.case_dir)
            except (OSError, ValueError) as exc:
                QMessageBox.critical(self, "Calculate", f"Could not write the case:\n{exc}")
                return
            self.dirty = False
            self.bc_changed_since_run = False
            self._update_title()
            self._start_private(exe, case)

        def _start_private(self, exe: Path, case: dict):
            self._pause_state = "running"
            self._pause_file = None
            self._memory_pause = False
            self._live_snapshot = None
            # OSCAR Private her koşuda başlangıç değerlerinden başlar: geçmiş sıfırlanır
            self.model.iteration_count = 0
            self.residual_plot.clear()
            self.residual_history = []
            for p in self.report_plots.values():
                p.clear()
            self.report_values = {}
            self._report_seen = {}
            self.parser = PrivateLogParser(start_iteration=0)
            self.solver_running = True
            self._stop_requested = False
            self._run_target = int(case.get("control", {}).get("iterations", self.model.run.iterations))
            self._end_time = 0.0
            self._labels = []
            self._rows = 0
            self._t_last = None
            self._t_avg = None
            self._pending_rec = None
            self._last_fatal = None
            w = self.writer()
            self._prepare_report_plots(w)
            self.gtabs.setCurrentWidget(self.residual_plot)
            self.console.write("")
            self.console.write(f"Calculating with OSCAR Private (steady, {self._run_target} iterations) ...")
            self.runner.configure(None, self.case_dir)
            job = FoamJob(SOLVER_APP, [str(self.case_dir / CASE_JSON)], log_name=LOG_NAME, title="OSCAR Private",
                          program=str(exe), cwd=str(self.case_dir), on_done=self._private_done,
                          allow_fail=True, add_case_arg=False)
            self.runner.submit(job)
            self.rb_stop.setEnabled(True)
            self.pages["run-calculation"].set_running(True)
            self._report_timer.start()

        def _on_runner_line(self, line: str):
            super()._on_runner_line(line)
            if (self.solver_running and isinstance(self.parser, PrivateLogParser)
                    and not self.console.raw_toggle.isChecked() and is_info_line(line)):
                if not line.startswith("Bitti:"):
                    self._flush_row(False)          # son iterasyon satırı rapor satırlarından önce
                (self.console.warn if line.startswith(("UYARI", "DURDURULDU")) else self.console.write)(line)

        def stop_calculation(self):
            if not self.runner.busy:
                return
            if not isinstance(self.parser, PrivateLogParser) or not self.solver_running:
                self.runner.kill()
                return
            if self._stop_requested:
                self.console.warn("Killing the solver process ...")
                self.runner.kill()
                return
            self._stop_requested = True
            try:
                (self.case_dir / STOP_NAME).write_text("stop\n")
            except OSError as exc:
                self.console.error(f"Could not request a stop: {exc}")
            self.console.warn("Calculation interrupted - OSCAR Private writes the current data and stops at the "
                              "end of this iteration (press Interrupt again to kill).")

        def _private_done(self, code: int):
            self._report_timer.stop()
            self._poll_reports()
            try:
                (self.case_dir / STOP_NAME).unlink(missing_ok=True)
            except OSError:
                pass
            before = self.__dict__.get("_completion_notice")
            super()._solver_done(code, SOLVER_APP)
            notice = self.__dict__.get("_completion_notice")
            if notice is not None and notice is not before:
                from . import APP_TITLE
                notice.setWindowTitle(APP_TITLE)      # FoamStudio başlığı sabit "OSCAR CFD"
            # Tam geçmiş: çözücünün residuals.csv'si (canlı satırlarla aynı etiketler) foamstudio_residuals.json'a
            csv_path = self.case_dir / "results" / "residuals.csv"
            if csv_path.is_file():
                try:
                    load_translator().residuals_to_foamstudio(csv_path, self.case_dir / RES_FILE)
                except Exception as exc:  # noqa: BLE001
                    self.console.warn(f"residuals.csv could not be converted: {exc}")

        # ------------------------------------------------------------ rapor grafikleri (İP-F2 .dat)
        def _poll_reports(self):
            if self.case_dir is None or not self.fo_map:
                return
            seen = getattr(self, "_report_seen", None)
            if seen is None:
                seen = self._report_seen = {}
            for fo, (rep_name, surf) in self.fo_map.items():
                rep = next((r for r in self.model.reports if r.name == rep_name), None)
                if rep is None:
                    continue
                for f in report_dat_files(self.case_dir, fo):
                    rows = read_report_dat(f)
                    last = seen.get(str(f), -1)
                    for it, vals in rows:
                        if it <= last:
                            continue
                        self._add_report_point(rep, surf, it, vals)
                        last = it
                    seen[str(f)] = last

        def _add_report_point(self, rep, surf, it: int, vals: list[float]):
            val = self._report_display_value(rep, vals)
            per = self.report_values.setdefault(rep.name, {}).setdefault(it, {})
            per[surf or "_"] = val
            surfaces = [s for _, s in self.writer().fo_names(rep)]
            if not all((s or "_") in per for s in surfaces):
                return
            rp = self.report_plots.get(rep.name)
            if rp is None:
                return
            sum_type = rep.operation in ("mass-flow-rate", "integral") or rep.kind == "force"
            if len(per) == 1:
                rp.add_point(rep.name, it, val)
            elif sum_type:
                rp.add_point(rep.name, it, sum(per.values()))
            else:
                for s, v in per.items():
                    rp.add_point(f"{rep.name}:{s}", it, v)

    return PrivateMainWindow
