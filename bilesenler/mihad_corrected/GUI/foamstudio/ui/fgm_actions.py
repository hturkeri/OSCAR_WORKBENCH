"""Main-window actions for partially premixed combustion (FGM) and the discrete phase.

Mixed into :class:`MainWindow`.  The FGM table generator (Cantera) runs as an
external process through the same runner/console as the OSCAR jobs:

    Calculate FGM        fgm.py        -> <case>/fgm/manifold   (flamelets)
    Calculate PDF Table  pdf_table.py  -> <case>/fgm/pdf        (Favre PDF integration)
    (automatic)          prepare       -> <case>/constant/fgmTable, table.npz,
                                          tableMetadata.json, fgmCarrierThermo (spray)
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from ..core import fgmlink
from ..core.fgmtable import FGMTable, pressures_match
from ..core.model import IGNITION_SOLVERS, FGM_SOLVERS, FGM_SOLVER_INFO, FGMModel
from ..core.runner import FoamJob
from .dialogs.fgm_dialogs import (SpeciesModelDialog, DiscretePhaseDialog, InjectionsDialog,
                                  SparkIgnitionDialog,
                                  TableViewerDialog)

PYTHON_HELP = ("The FGM table generator needs Python 3.10+ with the packages cantera, numpy "
               "and scipy.\n\nInstall them once, e.g.\n    py -3.12 -m pip install cantera "
               "numpy scipy\nor select the Python of your fgm-studio virtual environment "
               "(.venv\\Scripts\\python.exe) in File > Preferences > FGM Table Generator.")


class FGMActions:
    _fgm_python: list[str] | None = None
    _fgm_info: dict | None = None
    _species_dlg = None
    _table_views: list = []

    # ================================================================== #
    # engine
    # ================================================================== #
    def fgm_engine_dir(self) -> Path:
        return fgmlink.engine_dir(self.settings.get("fgm_engine", "") or None)

    def fgm_engine_info(self, force: bool = False, quiet: bool = False) -> dict | None:
        if self._fgm_python and not force:
            return self._fgm_info
        eng = self.fgm_engine_dir()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            py, info, tried = fgmlink.find_python(self.settings.get("fgm_python", "") or None, eng)
        finally:
            QApplication.restoreOverrideCursor()
        if info:
            self._fgm_python, self._fgm_info = py, info
            self.console.write(f"FGM engine: {eng}  |  Python {' '.join(py)}  |  Cantera "
                               f"{info['cantera']}")
            return info
        self._fgm_python = self._fgm_info = None
        if not quiet:
            QMessageBox.warning(self, "FGM Table Generator",
                                PYTHON_HELP + "\n\nTried: " + "; ".join(tried))
        return None

    def fgm_species(self, mechanism: str) -> dict | None:
        if not self.fgm_engine_info():
            return None
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            return fgmlink.run_helper(self._fgm_python, ["species", "--mechanism", mechanism],
                                      self.fgm_engine_dir())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Mechanism", f"Could not load '{mechanism}':\n{exc}")
            return None
        finally:
            QApplication.restoreOverrideCursor()

    def fgm_table(self) -> FGMTable | None:
        return self.writer().table if self.case_dir else None

    def fgm_paths(self, f: FGMModel | None = None) -> tuple[Path, Path]:
        f = f or self.model.models.fgm
        base = self.case_dir or Path.cwd()
        return fgmlink.resolve(base, f.manifold_dir), fgmlink.resolve(base, f.pdf_dir)

    # ================================================================== #
    # model switches
    # ================================================================== #
    def apply_species_model(self, on: bool, f: FGMModel, solver: str):
        m = self.model
        old = self.writer().solver
        was = m.models.fgm_on
        m.models.fgm = f
        m.models.species = "fgm" if on else "off"
        m.general.fgm_solver = solver if solver in FGM_SOLVERS else "auto"
        if on:
            if not m.models.energy:
                m.models.energy = True
                self.console.write("Energy equation enabled (required by the FGM model).")
            if m.general.solver_type == "density-based":
                m.general.solver_type = "pressure-based"
                self.console.write("Pressure-based solver selected (FGM solvers).")
            if m.general.fgm_solver in FGM_SOLVERS:
                t = FGM_SOLVER_INFO[m.general.fgm_solver][0]
                if m.general.time != t:
                    m.general.time = t
                    self.console.write(f"Time set to {t} for {m.general.fgm_solver}.")
            if not was:
                self.console.write("Species model: Partially Premixed Combustion - Flamelet "
                                   "Generated Manifold (FGM).", "#2f5f8f")
                if not (self.inst and self.inst.fgm_available):
                    self.console.warn("The FGM solvers were not found in the selected MiHAD CFD "
                                      "installation. Select the OSCAR-v2106-FGM package in "
                                      "File > Preferences.")
        elif was:
            m.models.dpm.enabled = False
            m.models.ignition.enabled = False
            self.console.write("Species model off (discrete phase and spark ignition switched "
                               "off).")
        self.solver_family_changed(old)
        self.set_dirty()
        self.refresh_all(keep_page=True)

    def set_fgm_solver(self, solver: str):
        self.apply_species_model(True, self.model.models.fgm, solver)

    # ================================================================== #
    # dialogs
    # ================================================================== #
    def edit_species(self):
        if self._species_dlg is not None and self._species_dlg.isVisible():
            self._species_dlg.raise_()
            self._species_dlg.activateWindow()
            return
        dlg = SpeciesModelDialog(self, self)
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.calculate.connect(self.fgm_calculate)
        dlg.display.connect(self.fgm_display)
        dlg.destroyed.connect(lambda *_: setattr(self, "_species_dlg", None))
        self._species_dlg = dlg
        dlg.show()

    def _dpm_needs_fgm(self) -> bool:
        if self.model.models.fgm_on:
            return False
        QMessageBox.information(self, "Discrete Phase", "The spray (discrete phase) model "
                                "of the FGM solvers needs Species > Partially Premixed "
                                "Combustion (FGM). Enable it first.")
        return True

    def _dpm_applied(self, old_solver: str):
        """Common tail after the discrete phase settings or injections change."""
        m = self.model
        w = self.writer()
        if m.models.dpm.enabled and not w.spray:
            if m.general.fgm_solver == "auto" or m.general.fgm_solver == "reactingFGMFoam":
                new = "simpleSprayFGMFOAM" if m.general.time == "steady" else "sprayFGMFoam"
                if m.general.fgm_solver != "auto":
                    m.general.fgm_solver = new
                self.console.write(f"Discrete phase on: FGM spray solver {new}.")
        self.solver_family_changed(old_solver)
        self.set_dirty()
        self.refresh_all(keep_page=True)

    def edit_dpm(self):
        m = self.model
        if self._dpm_needs_fgm():
            return
        if getattr(self, "_dpm_dlg", None) is not None:
            self._dpm_dlg.raise_()
            return
        if getattr(self, "_injections_dlg", None) is not None:
            self._injections_dlg.close()
        dlg = DiscretePhaseDialog(m.models.dpm, self, self)
        self._dpm_dlg = dlg
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        def apply():
            if self.model is not m:
                return
            old = self.writer().solver
            m.models.dpm = dlg.result()
            self.console.write(f"Discrete phase {'on' if m.models.dpm.enabled else 'off'}: "
                               f"{len(m.models.dpm.injections)} injection(s), breakup "
                               f"{m.models.dpm.breakup}; particle boundary conditions in "
                               "Boundary Conditions > DPM.")
            self._dpm_applied(old)
        dlg.accepted.connect(apply)
        dlg.destroyed.connect(lambda *_: setattr(self, "_dpm_dlg", None))
        dlg.show()
        return dlg

    def edit_injections(self, select: str | None = None, edit: bool = False):
        """MSH Discrete Phase > Injections list (tree item, ribbon Injections...)."""
        m = self.model
        if self._dpm_needs_fgm():
            return None
        dpm_dlg = getattr(self, "_dpm_dlg", None)
        if dpm_dlg is not None:
            # The open Discrete Phase dialog owns a working copy: edit that one.
            dpm_dlg.raise_()
            dlg = dpm_dlg.open_injections(select)
        else:
            dlg = getattr(self, "_injections_dlg", None)
            if dlg is None:
                def changed():
                    if self.model is not m:
                        return
                    old = self.writer().solver
                    d = m.models.dpm
                    if d.injections and not d.enabled:
                        d.enabled = True
                        self.console.write("Discrete phase on (injection created).")
                    self.console.write(f"Injections: {len(d.injections)} "
                                       f"({', '.join(j.name for j in d.injections) or '-'}).")
                    self._dpm_applied(old)
                dlg = InjectionsDialog(m.models.dpm.injections, self, self, on_change=changed)
                dlg.setAttribute(Qt.WA_DeleteOnClose)
                dlg.destroyed.connect(lambda *_: setattr(self, "_injections_dlg", None))
                self._injections_dlg = dlg
                dlg.show()
            dlg.raise_()
            dlg.activateWindow()
            if select:
                dlg.select(select)
        if edit and select and dlg.select(select):
            dlg._edit()
        return dlg

    def display_ignition(self, ignition):
        from ..core import polymesh
        def display():
            self.graphics.show_ignition(ignition)
            self.gtabs.setCurrentWidget(self.graphics)
        if self.graphics.data is None and self.case_dir and polymesh.has_mesh(self.case_dir):
            self.reload_graphics(then=display)
        else:
            display()

    def edit_ignition(self):
        m = self.model
        if not m.models.fgm_on:
            QMessageBox.information(self, "Spark Ignition", "Spark ignition needs the FGM species "
                                    "model.")
            return
        if getattr(self, "_ignition_dlg", None) is not None:
            self._ignition_dlg.raise_()
            return
        dlg = SparkIgnitionDialog(m.models.ignition, self)
        self._ignition_dlg = dlg
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.preview.connect(self.display_ignition)
        def apply():
            if self.model is not m:
                return
            m.models.ignition = dlg.result()
            ig = m.models.ignition
            w = self.writer()
            if ig.enabled and w.solver not in IGNITION_SOLVERS:
                self.console.warn("Spark ignition is not applied by " + w.solver + ". Single-region cases: "
                                  "select Steady time / simpleSprayFGMFOAM. Multi-region (fluid + solid) "
                                  "cases: steady and transient FGM solvers both apply it.")
            if ig.enabled:
                self.console.write(f"Spark ignition: {ig.shape} kernel, t = {ig.start_time:g} "
                                   f"... {ig.start_time + ig.duration:g} s, c = {ig.progress:g}"
                                   + (" (SIMPLE iterations advance the particle time step)."
                                      if w.steady else "."))
            self.set_dirty()
            self.refresh_all(keep_page=True)
        dlg.accepted.connect(apply)
        dlg.destroyed.connect(lambda *_: setattr(self, "_ignition_dlg", None))
        dlg.show()

    # ================================================================== #
    # table generation
    # ================================================================== #
    def _fgm_require(self) -> bool:
        if self.runner.busy:
            QMessageBox.information(self, "FGM", "Another job is running - wait until it ends.")
            return False
        if self.case_dir is None:
            QMessageBox.information(self, "FGM", "Create or open a case first (File > New Case). "
                                    "The manifold and PDF table are stored in its fgm/ folder.")
            return False
        return bool(self.fgm_engine_info())

    def _fgm_job(self, title: str, prog: str, args: list[str], log: str, on_done=None) -> FoamJob:
        return FoamJob(title, args, program=prog, cwd=str(self.fgm_engine_dir()),
                       log_name=log, title=title, on_done=on_done, add_case_arg=False)

    def fgm_prepare_job(self, pdf: Path, on_done=None) -> FoamJob:
        w = self.writer()
        liquid = w.liquid if self.model.models.dpm.enabled else ""
        carrier = w.spray
        prog, args = fgmlink.prepare_cmd(self._fgm_python, self.fgm_engine_dir(), pdf,
                                         self.case_dir / "constant", liquid, carrier)

        def done(code, pdf=pdf, liquid=liquid, carrier=carrier):
            if code == 0:
                fgmlink.write_case_table_stamp(self.case_dir, pdf, liquid, carrier)
                self._fgm_table_ready(pdf)
            else:
                self.console.error("Preparing the FGM table for the solver failed - see "
                                   "fgm/log.prepare.")
            if on_done:
                on_done(code)
        return self._fgm_job("prepare", prog, args, "fgm/log.prepare", done)

    def _fgm_table_ready(self, pdf: Path):
        t = self.fgm_table()
        if t is None:
            return
        s = t.summary()
        self.console.write(f"FGM table ready (constant/fgmTable): {' x '.join(map(str, s.shape))}"
                           f" points, T {s.t_min:.0f} ... {s.t_max:.0f} K, {len(s.species)} "
                           f"species, p = {s.pressure:.12g} Pa", "#2e7d32")
        po = self.model.general.operating_pressure
        if s.pressure and not pressures_match(s.pressure, po):
            r = QMessageBox.question(self, "FGM Table", f"The table was generated at "
                                     f"{s.pressure:.12g} Pa, the operating pressure is {po:.12g} Pa.\n"
                                     "Set the operating pressure to the table pressure?")
            if r == QMessageBox.Yes:
                self.model.general.operating_pressure = s.pressure
                self.set_dirty()
        if self._species_dlg is not None:
            try:
                self._species_dlg.refresh_properties()
            except RuntimeError:
                pass
        self.refresh_all(keep_page=True)

    def fgm_calculate(self, kind: str):
        """kind: fgm | pdf | both | import"""
        if not self._fgm_require():
            return
        m = self.model
        f = m.models.fgm
        p = m.general.operating_pressure
        md, pd = self.fgm_paths()
        py, eng = self._fgm_python, self.fgm_engine_dir()
        errs = fgmlink.validate(f, p)
        if errs and kind != "import":
            QMessageBox.warning(self, "FGM", "\n".join(errs))
            return
        jobs: list[FoamJob] = []
        if kind == "import":
            start = str(pd if pd.exists() else self.case_dir)
            d = QFileDialog.getExistingDirectory(self, "PDF table folder (table.npz + "
                                                 "metadata.json) or manifold folder", start)
            if not d:
                return
            d = Path(d)
            if fgmlink.pdf_ready(d):
                import json
                try:
                    info = json.loads((d / "metadata.json").read_text(encoding="utf-8"))
                    pdf_name = info.get("pdf_model", "beta") if isinstance(info, dict) else None
                    if pdf_name not in ("beta", "three-delta"):
                        raise ValueError("Unknown PDF model")
                except (OSError, ValueError) as exc:
                    QMessageBox.warning(self, "Import", str(exc))
                    return
                f.pdf_model = pdf_name
                if self._species_dlg is not None:
                    selector = self._species_dlg.pdf_model
                    selector.setCurrentIndex(selector.findData(pdf_name))
                f.pdf_dir = str(d)
                pd = d
                tp = fgmlink.table_pressure(d)
                self.console.write(f"Importing PDF table {d}" +
                                   (f" (p = {tp:g} Pa)" if tp else ""))
            elif fgmlink.manifold_ready(d):
                f.manifold_dir = str(d)
                md = d
                self.console.write(f"Importing FGM manifold {d}; computing the PDF table ...")
                prog, args = fgmlink.pdf_cmd(py, eng, f, md, pd)
                jobs.append(self._fgm_job("pdf_table.py", prog, args, "fgm/log.pdf_table"))
            else:
                QMessageBox.warning(self, "Import", "Select a folder containing table.npz and "
                                    "metadata.json (pdf_table.py output) or manifold.npz and "
                                    "metadata.json (fgm.py output).")
                return
            self.set_dirty()
        if kind in ("fgm", "both"):
            cfg = fgmlink.write_config(f, p, md.parent / f"{md.name}_config.json")
            prog, args = fgmlink.manifold_cmd(py, eng, cfg, md)
            self.console.write("")
            self.console.write(f"Calculating the FGM flamelets with Cantera ({f.mechanism}, "
                               f"{f.z_count} mixture fraction points, {f.max_cpu} process(es))"
                               " ... this can take several minutes.", "#2f5f8f")
            jobs.append(self._fgm_job("fgm.py", prog, args, "fgm/log.fgm"))
        if kind in ("pdf", "both"):
            if kind == "pdf" and not fgmlink.manifold_ready(md):
                QMessageBox.information(self, "PDF Table", f"No manifold in {md}.\nCalculate "
                                        "the FGM first (Flamelet tab) or import a manifold.")
                return
            prog, args = fgmlink.pdf_cmd(py, eng, f, md, pd)
            jobs.append(self._fgm_job("pdf_table.py", prog, args, "fgm/log.pdf_table"))
        if kind != "fgm":
            jobs.append(self.fgm_prepare_job(pd))
        else:
            def fgm_done(code):
                if code == 0:
                    self.console.write(f"FGM manifold written to {md}. Next: Table tab > "
                                       "Calculate PDF Table.", "#2e7d32")
            jobs[-1].on_done = fgm_done
        (self.case_dir / "fgm").mkdir(exist_ok=True)
        self.runner.configure(self.inst, self.case_dir)
        self.runner.submit(jobs)

    def fgm_needs_prepare(self) -> bool:
        if not (self.model.models.fgm_on and self.case_dir):
            return False
        _, pd = self.fgm_paths()
        if not fgmlink.pdf_ready(pd):
            return False
        w = self.writer()
        liquid = w.liquid if self.model.models.dpm.enabled else ""
        return fgmlink.needs_prepare(self.case_dir, pd, liquid, w.spray)

    def fgm_prepare_then(self, cont) -> bool:
        """Copy / refresh constant/fgmTable (+ carrier thermo) before *cont*.

        Returns True when a preparation job was started (cont runs afterwards)."""
        if not self.fgm_needs_prepare():
            return False
        if not self.fgm_engine_info():
            return False
        _, pd = self.fgm_paths()
        self.console.write("Preparing the FGM table for the solver (constant/fgmTable) ...")

        def done(code):
            if code == 0:
                QTimer.singleShot(0, cont)
        self.runner.configure(self.inst, self.case_dir)
        self.runner.submit(self.fgm_prepare_job(pd, done))
        return True

    # ================================================================== #
    def fgm_display(self, kind: str):
        md, pd = self.fgm_paths()
        if kind == "fgm":
            path = md / "manifold.npz"
            title = "FGM Manifold (flamelets)"
        else:
            path = pd / "table.npz"
            if not path.is_file() and self.case_dir:
                path = self.case_dir / "constant" / "table.npz"
            title = "FGM PDF Table"
        if not path.is_file():
            QMessageBox.information(self, title, f"{path} does not exist yet - calculate it "
                                    "first.")
            return
        try:
            dlg = TableViewerDialog(path, title, self)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, title, f"Could not read {path}:\n{exc}")
            return
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.show()
