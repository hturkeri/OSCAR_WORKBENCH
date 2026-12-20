"""Launcher, preferences, case preview and about dialogs."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QPixmap
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QFormLayout,
                               QLabel, QLineEdit, QPushButton, QCheckBox, QRadioButton,
                               QButtonGroup, QFileDialog, QSpinBox, QWidget, QGroupBox,
                               QTreeWidget, QTreeWidgetItem, QPlainTextEdit, QSplitter,
                               QMessageBox, QComboBox)

from ... import __version__, APP_TITLE
from ...core.foamenv import FoamInstallation
from ..icons import app_icon, icon
from ..widgets import FluentDialog, group, hline


class FolderEdit(QWidget):
    def __init__(self, path: str = "", caption: str = "Select Folder", parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit(path)
        h.addWidget(self.edit, 1)
        b = QPushButton()
        b.setIcon(icon("folder"))
        b.setToolTip("Browse")
        b.clicked.connect(lambda: self._browse(caption))
        h.addWidget(b)

    def _browse(self, caption):
        d = QFileDialog.getExistingDirectory(self, caption, self.edit.text() or str(Path.home()))
        if d:
            self.edit.setText(d)

    def text(self) -> str:
        return self.edit.text().strip()


class LauncherDialog(QDialog):
    """Start-up dialog in the spirit of the MSH Launcher."""

    def __init__(self, settings, inst: FoamInstallation | None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("MiHAD CFD Launcher")
        self.setWindowIcon(app_icon())
        from ..icons import apply_taskbar
        apply_taskbar(self)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 8)
        head = QWidget()
        head.setObjectName("LauncherHeader")
        hh = QHBoxLayout(head)
        lab_i = QLabel()
        lab_i.setPixmap(app_icon().pixmap(64, 64))
        hh.addWidget(lab_i)
        t = QLabel(f"<span style='font-size:15pt;font-weight:600;color:white'>MiHAD CFD</span>"
                   f"<br><span style='color:#d8dee6'>Flow, combustion and CFD - "
                   f"version {__version__}</span>")
        hh.addWidget(t)
        hh.addStretch(1)
        v.addWidget(head)
        brand = QLabel()
        brand.setAlignment(Qt.AlignCenter)
        brand.setStyleSheet("background:white;")
        brand.setPixmap(QPixmap(str(Path(__file__).resolve().parents[2] / "assets" / "oscar-logo.png")).scaled(
            300, 200, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        v.addWidget(brand)
        body = QVBoxLayout()
        body.setContentsMargins(12, 8, 12, 4)
        v.addLayout(body)

        sim = group("Simulation", QGridLayout())
        g: QGridLayout = sim.layout()
        g.addWidget(QLabel("<b>Dimension</b>"), 0, 0)
        self.d2 = QRadioButton("2D")
        self.d3 = QRadioButton("3D")
        self.d3.setChecked(True)
        dg = QButtonGroup(self)
        dg.addButton(self.d2)
        dg.addButton(self.d3)
        g.addWidget(self.d2, 1, 0)
        g.addWidget(self.d3, 2, 0)
        g.addWidget(QLabel("<b>Options</b>"), 0, 1)
        dp = QCheckBox("Double Precision")
        dp.setChecked(True)
        dp.setEnabled(False)
        dp.setToolTip("The MiHAD CFD build is DP / Int32")
        g.addWidget(dp, 1, 1)
        self.disp = QCheckBox("Preview Boundary Surfaces After Opening")
        self.disp.setChecked(settings.get("preview_boundary_on_open", False, bool))
        g.addWidget(self.disp, 2, 1)
        self.raw = QCheckBox("Show raw solver output in console")
        self.raw.setChecked(settings.get("raw_console", False, bool))
        g.addWidget(self.raw, 3, 1)
        g.addWidget(QLabel("<b>Parallel (Local Machine)</b>"), 0, 2)
        self.processors = QSpinBox()
        self.processors.setRange(1, 1024)
        self.processors.setValue(settings.get("solver_processes", 1, int))
        g.addWidget(QLabel("Solver Processes"), 1, 2)
        g.addWidget(self.processors, 2, 2)
        self.par_note = QLabel()
        self.par_note.setStyleSheet("color:#7a4b00;")
        g.addWidget(self.par_note, 3, 2)
        body.addWidget(sim)

        gen = group("General Options")
        f: QFormLayout = gen.layout()
        self.foam = FolderEdit(str(inst.root) if inst else settings.get("foam_root", ""),
                               "MiHAD CFD installation folder")
        f.addRow("MiHAD CFD Installation", self.foam)
        self.foam_info = QLabel()
        self.foam_info.setWordWrap(True)
        self.foam_info.setStyleSheet("color:#2f5f8f;")
        f.addRow("", self.foam_info)
        self.wd = FolderEdit(settings.get("last_dir", str(Path.home())), "Working directory")
        f.addRow("Working Directory", self.wd)
        self.case_mode = QComboBox()
        self.case_mode.addItem("Start with an empty session", "empty")
        self.case_mode.addItem("Open case in working directory", "open")
        for r in settings.recent[:6]:
            self.case_mode.addItem(f"Recent: {r}", f"recent:{r}")
        f.addRow("Session", self.case_mode)
        body.addWidget(gen)
        self.foam.edit.textChanged.connect(self._check_foam)
        self._check_foam()

        v.addWidget(hline())
        bb = QHBoxLayout()
        bb.addStretch(1)
        start = QPushButton("Start")
        start.setObjectName("Primary")
        start.setDefault(True)
        start.clicked.connect(self._start)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        bb.addWidget(start)
        bb.addWidget(cancel)
        bb.addStretch(1)
        v.addLayout(bb)
        self.resize(640, 470)

    def _check_foam(self):
        try:
            inst = FoamInstallation.detect(self.foam.text())
            self.inst = inst
            self.foam_info.setText(inst.describe())
            self.par_note.setText("MS-MPI available" if inst.parallel_available else
                                  "Serial build (dummy Pstream): MPI is not available")
        except (FileNotFoundError, OSError) as exc:
            self.inst = None
            self.foam_info.setText(f"<span style='color:#b00020'>{str(exc).splitlines()[0]}</span>")

        available = self.inst is not None and self.inst.parallel_available
        self.processors.setEnabled(available)
        if self.inst is None:
            self.par_note.setText("Select a valid MiHAD CFD installation")

    def _start(self):
        if self.inst is None:
            QMessageBox.warning(self, "MiHAD CFD", "Select a valid MiHAD CFD installation folder "
                                                    "(the folder containing etc/ and platforms/).")
            return
        self.settings.set("solver_processes", self.processors.value() if self.inst.parallel_available else 1)
        self.settings.set("foam_root", str(self.inst.root))
        self.settings.set("preview_boundary_on_open", self.disp.isChecked())
        self.settings.set("raw_console", self.raw.isChecked())
        if self.wd.text():
            self.settings.set("last_dir", self.wd.text())
        self.accept()

    def session(self) -> tuple[str, str | None]:
        mode = self.case_mode.currentData()
        if mode == "open":
            return "open", self.wd.text()
        if mode and mode.startswith("recent:"):
            return "open", mode[7:]
        return "empty", self.wd.text()


class PreferencesDialog(FluentDialog):
    def __init__(self, settings, parent=None):
        super().__init__("Preferences", parent)
        self.settings = settings
        g = group("MiHAD CFD")
        self.foam = FolderEdit(settings.get("foam_root", ""), "MiHAD CFD installation folder")
        g.layout().addRow("Installation Folder", self.foam)
        self.info = QLabel()
        self.info.setWordWrap(True)
        g.layout().addRow("", self.info)
        self.body.addWidget(g)
        g2 = group("General")
        self.disp = QCheckBox("Preview Boundary Surfaces After Opening")
        self.disp.setChecked(settings.get("preview_boundary_on_open", False, bool))
        g2.layout().addRow(self.disp)
        self.raw = QCheckBox("Show raw solver output in the console")
        self.raw.setChecked(settings.get("raw_console", False, bool))
        g2.layout().addRow(self.raw)
        self.body.addWidget(g2)
        g3 = group("FGM Table Generator (fgm-studio, Cantera)")
        self.fgm_engine = FolderEdit(settings.get("fgm_engine", "") or "", "fgm-studio folder "
                                     "(contains fgm.py and pdf_table.py)")
        self.fgm_engine.edit.setPlaceholderText("empty = bundled copy")
        g3.layout().addRow("fgm-studio Folder", self.fgm_engine)
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        self.fgm_python = QLineEdit(settings.get("fgm_python", "") or "")
        self.fgm_python.setPlaceholderText("empty = automatic (needs cantera, numpy, scipy)")
        h.addWidget(self.fgm_python, 1)
        bp = QPushButton()
        bp.setIcon(icon("folder"))
        bp.clicked.connect(self._browse_python)
        h.addWidget(bp)
        bt = QPushButton("Test")
        bt.clicked.connect(self._test_fgm)
        h.addWidget(bt)
        g3.layout().addRow("Python Interpreter", row)
        self.fgm_info = QLabel()
        self.fgm_info.setWordWrap(True)
        g3.layout().addRow("", self.fgm_info)
        self.body.addWidget(g3)
        self.foam.edit.textChanged.connect(self._chk)
        self._chk()
        self.fgm_python_changed = False

    def _browse_python(self):
        f, _ = QFileDialog.getOpenFileName(self, "Python interpreter with Cantera",
                                           self.fgm_python.text() or str(Path.home()),
                                           "Python (python*.exe python*);;All files (*)")
        if f:
            self.fgm_python.setText(f)

    def _test_fgm(self):
        from ...core import fgmlink
        from PySide6.QtWidgets import QApplication
        eng = fgmlink.engine_dir(self.fgm_engine.text() or None)
        warn = ""
        if self.fgm_engine.text() and not fgmlink.valid_engine(self.fgm_engine.text()):
            warn = ("<span style='color:#b00020'>fgm.py / pdf_table.py / openfoam/tools/"
                    "prepare_table.py not found in this folder - the bundled copy is used."
                    "</span><br>")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            py, info, tried = fgmlink.find_python(self.fgm_python.text() or None, eng)
        finally:
            QApplication.restoreOverrideCursor()
        if info:
            self.fgm_info.setText(warn + f"OK: Cantera {info['cantera']}, NumPy "
                                  f"{info['numpy']}, SciPy {info['scipy']}<br>{' '.join(py)}"
                                  f"<br>Engine: {eng}")
        else:
            self.fgm_info.setText(warn + "<span style='color:#b00020'>No Python with cantera, "
                                  "numpy and scipy found. Tried: " + "; ".join(tried) +
                                  "<br>Install with: python -m pip install cantera scipy "
                                  "numpy</span>")

    def _chk(self):
        try:
            self.inst = FoamInstallation.detect(self.foam.text())
            self.info.setText(self.inst.describe())
        except (FileNotFoundError, OSError) as exc:
            self.inst = None
            self.info.setText(f"<span style='color:#b00020'>{str(exc).splitlines()[0]}</span>")

    def save(self):
        if self.inst is not None:
            self.settings.set("foam_root", str(self.inst.root))
        self.settings.set("preview_boundary_on_open", self.disp.isChecked())
        self.settings.set("raw_console", self.raw.isChecked())
        old = (self.settings.get("fgm_engine", "") or "", self.settings.get("fgm_python", "") or "")
        new = (self.fgm_engine.text(), self.fgm_python.text().strip())
        self.settings.set("fgm_engine", new[0])
        self.settings.set("fgm_python", new[1])
        self.fgm_python_changed = old != new


class CasePreviewDialog(FluentDialog):
    def __init__(self, files: list[tuple[str, str]], parent=None):
        super().__init__("Preview Case Files (generated MiHAD CFD dictionaries)", parent,
                         buttons=("Close",))
        sp = QSplitter()
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["File"])
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QPlainTextEdit.NoWrap)
        f = QFont("Consolas")
        f.setStyleHint(QFont.Monospace)
        self.text.setFont(f)
        sp.addWidget(self.tree)
        sp.addWidget(self.text)
        sp.setSizes([220, 680])
        self.body.addWidget(sp)
        self.files = dict(files)
        groups: dict[str, QTreeWidgetItem] = {}
        for path, _ in files:
            folder, _, name = path.rpartition("/")
            if folder not in groups:
                gi = QTreeWidgetItem([folder])
                gi.setIcon(0, icon("folder"))
                self.tree.addTopLevelItem(gi)
                groups[folder] = gi
            it = QTreeWidgetItem([name])
            it.setData(0, Qt.UserRole, path)
            it.setIcon(0, icon("report"))
            groups[folder].addChild(it)
        self.tree.expandAll()
        self.tree.currentItemChanged.connect(self._show)
        if files:
            first = groups[files[0][0].rpartition("/")[0]].child(0)
            self.tree.setCurrentItem(first)
        self.resize(960, 640)

    def _show(self, it, _prev):
        if it is None:
            return
        p = it.data(0, Qt.UserRole)
        if p:
            self.text.setPlainText(self.files[p])


ABOUT = f"""<h3>{APP_TITLE} {__version__}</h3>
<p>MiHAD CFD: graphical front end for the OpenFOAM-based MiHAD CFD solver (v2106 Windows build).</p>
<p>Workflow: <b>File &gt; Import Mesh</b> &rarr; <b>Setup</b> (General, Models, Materials,
Cell Zones, Boundary Conditions) &rarr; <b>Solution</b> (Methods, Controls, Reports,
Initialization, Run Calculation) &rarr; <b>Results</b> (Contours, Vectors, Pathlines,
XY Plots, Reports).</p>
<p>Third-party component license notices are supplied with the runtime distribution.</p>
<p>GUI: Python, Qt (PySide6), VTK / PyVista, pyqtgraph.</p>"""


def show_about(parent):
    dialog = FluentDialog("About MiHAD CFD", parent, buttons=("Close",))
    logo = QLabel()
    logo.setPixmap(QPixmap(str(Path(__file__).resolve().parents[2] / "assets" / "oscar-logo.png")).scaled(360, 240, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    logo.setAlignment(Qt.AlignCenter)
    dialog.body.addWidget(logo)
    title = QLabel("<h2>MiHAD CFD</h2><p>Flow · Combustion · CFD</p>")
    title.setAlignment(Qt.AlignCenter)
    dialog.body.addWidget(title)
    text = QLabel(ABOUT)
    text.setWordWrap(True)
    text.setOpenExternalLinks(True)
    dialog.body.addWidget(text)
    dialog.resize(580, 460)
    dialog.exec()
