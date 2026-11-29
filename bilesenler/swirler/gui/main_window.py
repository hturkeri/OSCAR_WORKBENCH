"""Ana pencere: parametre paneli + 3B görüntüleyici + 2B çizimler + sonuçlar."""
from __future__ import annotations

import hashlib
import json
import os
import time
import traceback
from datetime import datetime
from typing import Optional

from PyQt5.QtCore import QObject, QThread, QTimer, Qt, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QKeySequence
from PyQt5.QtWidgets import (QAction, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                             QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
                             QMessageBox, QProgressBar, QPushButton, QSplitter, QTabWidget, QTextBrowser,
                             QToolBar, QToolButton, QVBoxLayout, QWidget)

from swirler import __version__
from swirler.design import compute, stations
from swirler.export import export_bodies, write_openfoam_package
from swirler.geometry import BODY_LABELS, build_model, half_section, triangulate
from swirler.literature import table_html
from swirler.occ_compat import ocp_version
from swirler.params import load_json, save_json
from swirler.presets import get_preset, preset_description, preset_names

from .drawing_tab import DrawingTab
from .param_panel import ParamPanel
from .plots2d import CascadePlot, ChamberPlot, MeridionalPlot
from .results_panel import ResultsPanel
from .viewer3d import Viewer3D

def replace_with_retry(src: str, dst: str, tries: int = 10, delay: float = 0.1) -> None:
    """os.replace; Windows'ta designLoop hedef dosyayı o an okuyorsa PermissionError verebilir: kısa aralıklarla yeniden
    dener (varsayılan 10 x 100 ms), ancak sonra hatayı yükseltir."""
    for i in range(max(1, tries)):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(delay)


BODIES = ["hardware", "nozzle", "liner", "fluid_internal", "fluid_cfd"]

# designLoop çalışma tezgâhı bağlantısı: yalnız DESIGNLOOP_SAVE_TO tanımlıyken (designLoop açtığında) etkin.
DL_BUTTON_STYLE = ("QToolButton{background:#1e7b34; color:white; font-weight:bold; padding:5px 14px; "
                   "border:1px solid #166029; border-radius:3px;} QToolButton:hover{background:#25953f;}")


# --------------------------------------------------------------------------------------
# Arka plan işçileri
# --------------------------------------------------------------------------------------
def _display_meshes(model, section: bool):
    p = model.params
    st = model.st
    lin = max(0.008, 0.0015 * 2 * st.r_env_max)
    meshes = {}
    for k, shp in model.bodies().items():
        if shp is None:
            continue
        s = half_section(shp) if section else shp
        l = lin * {"fluid_cfd": 3.0, "liner": 2.0}.get(k, 1.0)
        meshes[k] = triangulate(s, l, 10.0)
    return meshes


class BuildWorker(QObject):
    progress = pyqtSignal(str, float)
    finished = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, params=None, model=None, section=False):
        super().__init__()
        self.params, self.model, self.section = params, model, section

    def run(self):
        try:
            model = self.model
            if model is None:
                model = build_model(self.params, with_cfd=True, progress=self.progress.emit)
            self.progress.emit("Görüntü ağı oluşturuluyor", 0.96)
            meshes = _display_meshes(model, self.section)
            self.finished.emit({"model": model, "meshes": meshes, "section": self.section,
                                "rebuilt": self.model is None})
        except Exception:
            self.failed.emit(traceback.format_exc())


# --------------------------------------------------------------------------------------
# Dışa aktarım iletişim kutusu
# --------------------------------------------------------------------------------------
class ExportDialog(QDialog):
    def __init__(self, parent, has_cfd: bool, last_dir: str, has_liner: bool = False):
        super().__init__(parent)
        self.setWindowTitle("CAD dışa aktarımı")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.fmt = QComboBox()
        for t, d in (("step", "STEP AP214 (.step) — isimli gövdeler"), ("iges", "IGES (.igs)"),
                     ("stl", "STL (.stl, binary)"), ("brep", "OpenCASCADE BREP (.brep)")):
            self.fmt.addItem(d, t)
        form.addRow("Biçim", self.fmt)
        self.checks = {}
        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        for k in BODIES:
            c = QCheckBox(BODY_LABELS[k])
            c.setChecked(k in ("hardware", "nozzle") or (k == "liner" and has_liner))
            if (k == "fluid_cfd" and not has_cfd) or (k == "liner" and not has_liner):
                c.setEnabled(False)
            bl.addWidget(c)
            self.checks[k] = c
        form.addRow("Gövdeler", box)
        row = QHBoxLayout()
        self.folder = QLineEdit(last_dir)
        btn = QPushButton("…")
        btn.setFixedWidth(32)
        btn.clicked.connect(self._pick)
        row.addWidget(self.folder)
        row.addWidget(btn)
        w = QWidget()
        w.setLayout(row)
        form.addRow("Klasör", w)
        self.base = QLineEdit("swirler")
        form.addRow("Dosya adı öneki", self.base)
        lay.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _pick(self):
        d = QFileDialog.getExistingDirectory(self, "Klasör seç", self.folder.text())
        if d:
            self.folder.setText(d)

    def values(self):
        return (self.fmt.currentData(), [k for k, c in self.checks.items() if c.isChecked()],
                self.folder.text(), self.base.text() or "swirler")


# --------------------------------------------------------------------------------------
def write_wb_files(target: str, params, meta: dict) -> dict:
    """Workbench kipi kaydı: parametre JSON'unu hedefe atomik yazar, yanına <ad>.wb_stamp.json damgası
    ({"saved_at", "sha", ...}) yazar. sha = yazılan JSON dosyasının SHA-256 özeti. Damgayı döndürür."""
    target = os.path.abspath(target)
    folder = os.path.dirname(target)
    os.makedirs(folder, exist_ok=True)
    tmp = target + ".tmp"
    try:
        save_json(tmp, params, meta=meta)
        with open(tmp, "rb") as f:
            sha = hashlib.sha256(f.read()).hexdigest()
        replace_with_retry(tmp, target)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    stem = os.path.splitext(os.path.basename(target))[0]
    stamp_path = os.path.join(folder, f"{stem}.wb_stamp.json")
    stamp = {"saved_at": datetime.now().isoformat(timespec="milliseconds"), "sha": sha,
             "file": os.path.basename(target), "app": f"radial-radial-swirler-cad {__version__}"}
    tmp = stamp_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(stamp, f, indent=2, ensure_ascii=False)
    replace_with_retry(tmp, stamp_path)
    return stamp


class MainWindow(QMainWindow):
    def __init__(self, wb_save: Optional[str] = None, wb_cell: Optional[str] = None):
        super().__init__()
        self._dl_target = os.environ.get("DESIGNLOOP_SAVE_TO", "").strip()   # designLoop kayıt dosyası ("" = bağlantı yok)
        # MTAG Workbench düzenleme kipi: --wb-save veya SWIRLER_WB_SAVE ("" = normal kip)
        self._wb_target = (wb_save or os.environ.get("SWIRLER_WB_SAVE", "")).strip()
        self._wb_cell = (wb_cell or os.environ.get("SWIRLER_WB_CELL", "")).strip() or (
            os.path.basename(os.path.dirname(os.path.abspath(self._wb_target))) if self._wb_target else "")
        self._wb_saved = None  # son kaydedilen (veya açılıştaki) parametre seti
        if self._wb_target:
            self.setWindowTitle(f"Radial-Radial Swirler CAD  ·  v{__version__} — Workbench: {self._wb_cell}[*]")
        else:
            self.setWindowTitle(f"Radial-Radial Swirler CAD  ·  v{__version__}" + (" — designLoop" if self._dl_target else ""))
        self.resize(1600, 960)
        self.model = None
        self.report = None
        self._thread: Optional[QThread] = None
        self._worker = None
        self._pending = None
        self._last_dir = os.path.expanduser("~")
        self._model_dirty = True

        # --- merkez ----------------------------------------------------------------
        self.params_panel = ParamPanel()
        self.preset_box = QComboBox()
        self.preset_box.addItems(preset_names())
        self.preset_desc = QLabel()
        self.preset_desc.setWordWrap(True)
        self.preset_desc.setStyleSheet("color:#4a5568; font-size:9pt;")
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(4, 4, 4, 4)
        ll.addWidget(QLabel("<b>Literatür ön ayarı</b>"))
        row = QHBoxLayout()
        row.addWidget(self.preset_box, 1)
        btn_apply = QPushButton("Uygula")
        btn_apply.clicked.connect(self.apply_preset)
        row.addWidget(btn_apply)
        ll.addLayout(row)
        ll.addWidget(self.preset_desc)
        ll.addWidget(self.params_panel, 1)
        self.btn_build = QPushButton("⟳  3B modeli oluştur  (F5)")
        self.btn_build.setStyleSheet("QPushButton{padding:7px; font-weight:bold;}")
        self.btn_build.clicked.connect(self.request_build)
        ll.addWidget(self.btn_build)
        self.chk_auto = QCheckBox("Parametre değişince otomatik güncelle")
        self.chk_auto.setChecked(True)
        ll.addWidget(self.chk_auto)
        left.setMinimumWidth(360)

        self.viewer = Viewer3D()
        self.meridional = MeridionalPlot()
        self.cascade = CascadePlot()
        self.chamber_plot = ChamberPlot()
        self.drawing = DrawingTab()
        self.drawing.status.connect(lambda m: self.statusBar().showMessage(m))
        self.lit = QTextBrowser()
        self.lit.setOpenExternalLinks(True)
        self.lit.setHtml(table_html())
        self.tabs = QTabWidget()
        self.tabs.addTab(self.viewer, "3B model")
        self.tabs.addTab(self.drawing, "Teknik resim")
        self.tabs.addTab(self.meridional, "Meridyen kesit")
        self.tabs.addTab(self.cascade, "Kanat kaskadı")
        self.tabs.addTab(self.chamber_plot, "Yanma odası")
        self.tabs.addTab(self.lit, "Literatür")

        self.results = ResultsPanel()
        self.results.setMinimumWidth(430)

        split = QSplitter(Qt.Horizontal)
        split.addWidget(left)
        split.addWidget(self.tabs)
        split.addWidget(self.results)
        split.setStretchFactor(1, 1)
        split.setSizes([390, 760, 470])
        self.setCentralWidget(split)

        # --- durum çubuğu -------------------------------------------------------------
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(220)
        self.progress.setRange(0, 100)
        self.progress.setVisible(False)
        self.statusBar().addPermanentWidget(self.progress)
        self.statusBar().showMessage(f"OCP {ocp_version()} hazır")

        self._make_toolbar()
        self._make_menus()
        self._make_designloop()
        self._make_workbench()

        # --- zamanlayıcılar ----------------------------------------------------------
        self._t_calc = QTimer(self, singleShot=True, interval=120, timeout=self.update_calcs)
        self._t_build = QTimer(self, singleShot=True, interval=700, timeout=self.request_build)
        self.params_panel.paramsChanged.connect(self._on_params_changed)
        self.preset_box.currentIndexChanged.connect(
            lambda _: self.preset_desc.setText(preset_description(self.preset_box.currentText())))
        self.preset_desc.setText(preset_description(self.preset_box.currentText()))
        self.update_calcs()
        QTimer.singleShot(200, self.request_build)

    # ------------------------------------------------------------------------------
    def _make_toolbar(self):
        tb = QToolBar("Görünüm")
        tb.setMovable(False)
        self.addToolBar(tb)
        self._tb_view = tb
        self.body_checks = {}
        for k, lbl in (("hardware", "Donanım"), ("nozzle", "Nozul"), ("liner", "Liner"),
                       ("fluid_internal", "İç akış"), ("fluid_cfd", "CFD alanı")):
            c = QCheckBox(lbl)
            c.setChecked(k in ("hardware", "nozzle", "liner"))
            c.toggled.connect(lambda on, kk=k: self._toggle_body(kk, on))
            tb.addWidget(c)
            self.body_checks[k] = c
            self.viewer._visible[k] = c.isChecked()
        tb.addSeparator()
        self.chk_section = QCheckBox("Yarım kesit")
        self.chk_section.toggled.connect(self.request_remesh)
        tb.addWidget(self.chk_section)
        self.chk_edges = QCheckBox("Kenarlar")
        self.chk_edges.setChecked(True)
        self.chk_edges.toggled.connect(self.viewer.set_edges)
        tb.addWidget(self.chk_edges)
        tb.addSeparator()
        for name, lbl in (("iso", "İzometrik"), ("front", "Ön (oda)"), ("back", "Arka"), ("side", "Yan"),
                          ("top", "Üst")):
            a = QAction(lbl, self)
            a.triggered.connect(lambda _=False, n=name: self.viewer.view(n))
            tb.addAction(a)
        a = QAction("Sığdır", self)
        a.triggered.connect(self.viewer.fit)
        tb.addAction(a)

    def _toggle_body(self, body, on):
        self.viewer.set_body_visible(body, on)
        if body in ("fluid_cfd", "liner"):  # büyük gövde açılıp kapanınca görünümü yeniden sığdır
            self.viewer.fit()

    def _make_menus(self):
        mb = self.menuBar()
        m = mb.addMenu("&Dosya")
        self._file_menu = m
        self._act(m, "Varsayılana dön", self.reset_defaults, "Ctrl+N")
        self._act(m, "Parametre aç (.json)…", self.open_json, "Ctrl+O")
        # Workbench kipinde Ctrl+S "Workbench'e Kaydet" eylemine aittir
        self._act(m, "Parametre kaydet (.json)…", self.save_json, None if self._wb_target else "Ctrl+S")
        m.addSeparator()
        self._act(m, "CAD dışa aktar (STEP/IGES/STL/BREP)…", self.export_cad, "Ctrl+E")
        self._act(m, "OpenFOAM yüzey paketi (yamalı STL)…", self.export_openfoam, "Ctrl+Shift+E")
        self._act(m, "Tasarım raporu (.txt)…", self.save_report)
        self._act(m, "3B ekran görüntüsü (.png)…", self.save_screenshot)
        self._act(m, "2B çizimleri kaydet (.png/.pdf/.svg)…", self.save_plots)
        self._act(m, "Teknik resmi dışa aktar (PDF/DXF/SVG)…", self.export_drawing, "Ctrl+P")
        m.addSeparator()
        self._act(m, "Çıkış", self.close, "Ctrl+Q")
        m = mb.addMenu("&Model")
        self._act(m, "3B modeli oluştur", self.request_build, "F5")
        m = mb.addMenu("&Yardım")
        self._act(m, "Literatür tablosu", lambda: self.tabs.setCurrentWidget(self.lit))
        self._act(m, "Hakkında", self.about)

    # ------------------------------------------------------------------------------
    # designLoop bağlantısı (DESIGNLOOP_SAVE_TO tanımlıyken)
    def _make_designloop(self):
        self.act_designloop = None
        if not self._dl_target:
            return
        a = QAction("designLoop için kaydet", self)
        a.setShortcut(QKeySequence("Ctrl+Shift+S"))
        a.setToolTip("Arayüzdeki tüm parametreleri designLoop çalışma tezgâhına gönderir "
                     "(taban tasarım olarak alınır).")
        a.triggered.connect(lambda _=False: self.save_for_designloop())
        self.act_designloop = a
        first = self._file_menu.actions()[0]
        self._file_menu.insertAction(first, a)
        self._file_menu.insertSeparator(first)
        tb = QToolBar("designLoop")
        tb.setObjectName("designloop_toolbar")
        tb.setMovable(False)
        btn = QToolButton()
        btn.setDefaultAction(a)
        btn.setStyleSheet(DL_BUTTON_STYLE)
        btn.setToolButtonStyle(Qt.ToolButtonTextOnly)
        tb.addWidget(btn)
        self.btn_designloop = btn
        self.insertToolBar(self._tb_view, tb)      # görünüm çubuğunun önüne: ilk sırada
        self.statusBar().showMessage(f"designLoop bağlantısı açık — kayıt dosyası: {self._dl_target}")

    def _confirm_save_with_errors(self, errors, title: str = "designLoop için kaydet", target: str = "designLoop") -> bool:
        """Tasarım kontrolleri hata veriyorken 'yine de kaydet / vazgeç' sorusu (True = yine de kaydet)."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle(title)
        box.setText(f"Geometri / tasarım kontrolleri hata veriyor; bu değerler {target}'ta geçersiz tasarım olabilir.")
        box.setInformativeText("\n".join("✖  " + e for e in errors))
        b_yes = box.addButton("Yine de kaydet", QMessageBox.AcceptRole)
        b_no = box.addButton("Vazgeç", QMessageBox.RejectRole)
        box.setDefaultButton(b_no)
        box.exec_()
        return box.clickedButton() is b_yes

    def save_for_designloop(self) -> bool:
        """Tam parametre kümesini swirler.params.save_json biçiminde DESIGNLOOP_SAVE_TO dosyasına atomik yazar."""
        target = self._dl_target
        if not target:
            return False
        p = self.params_panel.params()
        rep = compute(p)
        if rep.has_errors:
            errs = [m for lv, m in rep.issues if lv == "error"]
            if not self._confirm_save_with_errors(errs):
                self.statusBar().showMessage("designLoop için kaydedilmedi (hatalı tasarım, vazgeçildi).", 8000)
                return False
        tmp = target + ".tmp"
        try:
            os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
            save_json(tmp, p, meta={"app": f"radial-radial-swirler-cad {__version__}",
                                    "designloop": {"source": "caddesign",
                                                   "saved_at": datetime.now().isoformat(timespec="milliseconds"),
                                                   "design_errors": bool(rep.has_errors)}})
            replace_with_retry(tmp, target)      # atomik: designLoop yarım dosya okumaz (Windows okuma kilidinde yeniden dener)
        except OSError as e:
            try:
                os.remove(tmp)
            except OSError:
                pass
            QMessageBox.critical(self, "designLoop için kaydet", f"Kayıt dosyası yazılamadı:\n{target}\n\n{e}")
            return False
        self.statusBar().showMessage(f"designLoop için kaydedildi ({datetime.now():%H:%M:%S}, {len(p)} parametre): {target}",
                                     15000)
        return True

    # ------------------------------------------------------------------------------
    # MTAG Workbench düzenleme kipi (--wb-save / SWIRLER_WB_SAVE)
    def _make_workbench(self):
        self.act_workbench = None
        if not self._wb_target:
            return
        a = QAction("Workbench'e Kaydet", self)
        a.setShortcut(QKeySequence("Ctrl+S"))
        a.setToolTip("Parametreleri Workbench hücresinin swirler.json dosyasına kaydeder; Workbench değişikliği "
                     "damga dosyasından algılar ve hücreyi 'güncelleme gerekiyor' yapar.")
        a.triggered.connect(lambda _=False: self.save_for_workbench())
        self.act_workbench = a
        first = self._file_menu.actions()[0]
        self._file_menu.insertAction(first, a)
        self._file_menu.insertSeparator(first)
        tb = QToolBar("Workbench")
        tb.setObjectName("workbench_toolbar")
        tb.setMovable(False)
        btn = QToolButton()
        btn.setDefaultAction(a)
        btn.setStyleSheet(DL_BUTTON_STYLE)
        btn.setToolButtonStyle(Qt.ToolButtonTextOnly)
        tb.addWidget(btn)
        self.btn_workbench = btn
        self.insertToolBar(self._tb_view, tb)
        self.params_panel.paramsChanged.connect(self._wb_update_modified)
        self.wb_mark_saved()
        self.statusBar().showMessage(f"Workbench kipi — kayıt dosyası: {self._wb_target}")

    @property
    def wb_mode(self) -> bool:
        return bool(self._wb_target)

    def wb_mark_saved(self) -> None:
        """Geçerli parametreleri 'kaydedilmiş' kabul eder (açılışta dosya yüklendikten sonra çağrılır)."""
        self._wb_saved = self.params_panel.params()
        self.setWindowModified(False)

    def wb_dirty(self) -> bool:
        return self.wb_mode and self._wb_saved is not None and self.params_panel.params() != self._wb_saved

    def _wb_update_modified(self):
        self.setWindowModified(self.wb_dirty())

    def save_for_workbench(self) -> bool:
        target = self._wb_target
        if not target:
            return False
        p = self.params_panel.params()
        rep = compute(p)
        if rep.has_errors:
            errs = [m for lv, m in rep.issues if lv == "error"]
            if not self._confirm_save_with_errors(errs, "Workbench'e Kaydet", "Workbench"):
                self.statusBar().showMessage("Workbench'e kaydedilmedi (hatalı tasarım, vazgeçildi).", 8000)
                return False
        try:
            write_wb_files(target, p, meta={"app": f"radial-radial-swirler-cad {__version__}",
                                            "workbench": {"cell": self._wb_cell,
                                                          "saved_at": datetime.now().isoformat(timespec="milliseconds"),
                                                          "design_errors": bool(rep.has_errors),
                                                          "requirements_ok": bool(rep.requirements_ok),
                                                          **self._wb_lock_meta()},
                                            **self._wb_lock_meta()})
        except OSError as e:
            QMessageBox.critical(self, "Workbench'e Kaydet", f"Kayıt dosyası yazılamadı:\n{target}\n\n{e}")
            return False
        self.wb_mark_saved()
        self.statusBar().showMessage(f"Workbench'e kaydedildi ({datetime.now():%H:%M:%S}): {target}", 15000)
        return True

    def _wb_lock_meta(self) -> dict:
        """İsterler Workbench'ten kilitliyse kayıt meta'sı: req_* değerleri kilit değerleridir, Workbench yok sayar."""
        if not self.params_panel.requirements_locked:
            return {}
        return {"requirements_locked": True, "requirements_source": self.params_panel.requirements_source}

    def lock_requirements(self, values: dict, source: str = "", ids: dict = None) -> None:
        """Workbench İsterler hücresinden gelen isterleri uygular ve İsterler grubunu salt okunur yapar."""
        self.params_panel.lock_requirements(values, source, ids)
        self.results.set_requirement_ids(self.params_panel._lock["by_req"])
        self.update_calcs()

    def _ask_unsaved(self) -> str:
        """Kaydedilmemiş değişiklik sorusu: 'save' | 'discard' | 'cancel'."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle("Kaydedilmemiş değişiklikler")
        box.setText("Parametrelerde Workbench'e kaydedilmemiş değişiklikler var.")
        box.setInformativeText("Kapatmadan önce Workbench'e kaydedilsin mi?")
        b_save = box.addButton("Kaydet", QMessageBox.AcceptRole)
        b_disc = box.addButton("Kaydetme", QMessageBox.DestructiveRole)
        b_cancel = box.addButton("Vazgeç", QMessageBox.RejectRole)
        box.setDefaultButton(b_save)
        box.exec_()
        c = box.clickedButton()
        return "save" if c is b_save else "discard" if c is b_disc else "cancel"

    def _act(self, menu, text, slot, shortcut=None):
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        a.triggered.connect(slot)
        menu.addAction(a)
        return a

    # ------------------------------------------------------------------------------
    def _on_params_changed(self):
        self._model_dirty = True
        self._t_calc.start()
        if self.chk_auto.isChecked():
            self._t_build.start()

    def update_calcs(self):
        p = self.params_panel.params()
        self.report = compute(p)
        self.results.update_report(self.report, self._model_info_rows())
        self.meridional.update_params(p)
        self.cascade.update_params(p)
        self.chamber_plot.update_params(p, self.report)
        self.btn_build.setEnabled(not self.report.has_errors)
        if self.report.has_errors:
            self.statusBar().showMessage("Geometri hataları var — 3B model güncellenmedi (Kontroller paneline bakın).")

    def _model_info_rows(self):
        if self.model is None or self._model_dirty:
            return None
        i = self.model.info
        rows = [("V_hw", "Donanım hacmi", "mm³", f"{i['V_hardware']:.1f}"),
                ("V_fl", "İç akış hacmi", "mm³", f"{i['V_fluid']:.1f}"),
                ("chk", "V_donanım + V_akış − V_zarf", "mm³",
                 f"{i['V_hardware'] + i['V_fluid'] - i['V_envelope']:.4f}"),
                ("val", "Geçerli katı (donanım / akış)", "",
                 f"{'evet' if i['valid_hardware'] else 'HAYIR'} / {'evet' if i['valid_fluid'] else 'HAYIR'}"),
                ("sol", "Katı sayısı (donanım / akış)", "", f"{i['solids_hardware']} / {i['solids_fluid']}")]
        if "V_liner" in i:
            rows.append(("lin", "Liner hacmi / geçerli", "mm³",
                         f"{i['V_liner']:.0f} / {'evet' if i['valid_liner'] else 'HAYIR'}"))
        if "V_cfd" in i:
            rows.append(("cfd", "CFD alanı hacmi", "mm³", f"{i['V_cfd']:.0f}"))
        rows.append(("t", "Oluşturma süresi", "s", f"{self.model.timings.get('total', 0):.2f}"))
        return rows

    # ------------------------------------------------------------------------------
    def request_build(self):
        p = self.params_panel.params()
        if compute(p).has_errors:
            return
        self._start_worker(BuildWorker(params=p, section=self.chk_section.isChecked()))

    def request_remesh(self):
        if self.model is None or self._model_dirty:
            self.request_build()
            return
        self._start_worker(BuildWorker(model=self.model, section=self.chk_section.isChecked()))

    def _start_worker(self, worker):
        if self._thread is not None:
            self._pending = worker
            return
        self._thread = QThread(self)
        self._worker = worker
        worker.moveToThread(self._thread)
        self._thread.started.connect(worker.run)
        worker.progress.connect(self._on_progress)
        worker.finished.connect(self._on_built)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(self._thread.quit)
        worker.failed.connect(self._thread.quit)
        self._thread.finished.connect(self._on_thread_done)
        self.progress.setVisible(True)
        self.progress.setValue(0)
        self._thread.start()

    def _on_thread_done(self):
        self._thread.deleteLater()
        self._thread = None
        self._worker = None
        self.progress.setVisible(False)
        if self._pending is not None:
            w, self._pending = self._pending, None
            if w.model is not None and self._model_dirty:
                w = BuildWorker(params=self.params_panel.params(), section=w.section)
            self._start_worker(w)

    def _on_progress(self, msg, frac):
        self.progress.setValue(int(frac * 100))
        self.statusBar().showMessage(msg)

    def _on_built(self, res):
        if res["rebuilt"] or res["model"] is not self.model:
            self.drawing.set_model(res["model"])
        self.model = res["model"]
        if res["rebuilt"]:
            self._model_dirty = self.model.params != self.params_panel.params()
        self.viewer.set_meshes(res["meshes"])
        for k, c in self.body_checks.items():
            self.viewer.set_body_visible(k, c.isChecked())
        i = self.model.info
        ok = i.get("valid_hardware") and i.get("valid_fluid")
        self.statusBar().showMessage(
            f"Model hazır ({self.model.timings.get('total', 0):.2f} s) — "
            f"donanım {i['V_hardware']:.0f} mm³, akış {i['V_fluid']:.0f} mm³, "
            f"{'geçerli katılar' if ok else 'UYARI: geçersiz katı'}")
        if self.report is not None:
            self.results.update_report(self.report, self._model_info_rows())

    def _on_failed(self, tb):
        self.statusBar().showMessage("Model oluşturulamadı — ayrıntı için iletişim kutusuna bakın.")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Geometri hatası")
        box.setText("OpenCASCADE modeli oluşturulamadı. Parametreleri kontrol edin.")
        box.setDetailedText(tb)
        box.exec_()

    # ------------------------------------------------------------------------------
    def apply_preset(self):
        self.params_panel.set_params(get_preset(self.preset_box.currentText()))

    def reset_defaults(self):
        self.preset_box.setCurrentIndex(0)
        self.apply_preset()

    def open_json(self):
        path, _ = QFileDialog.getOpenFileName(self, "Parametre dosyası aç", self._last_dir, "JSON (*.json)")
        if path:
            self._last_dir = os.path.dirname(path)
            self.params_panel.set_params(load_json(path))

    def save_json(self):
        path, _ = QFileDialog.getSaveFileName(self, "Parametreleri kaydet",
                                              os.path.join(self._last_dir, "swirler.json"), "JSON (*.json)")
        if path:
            self._last_dir = os.path.dirname(path)
            save_json(path, self.params_panel.params(), meta={"app": f"radial-radial-swirler-cad {__version__}"})

    def _ensure_model(self) -> bool:
        if self.model is not None and not self._model_dirty:
            return True
        p = self.params_panel.params()
        if compute(p).has_errors:
            QMessageBox.warning(self, "Dışa aktarım", "Geometri hataları giderilmeden model oluşturulamaz.")
            return False
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.model = build_model(p, with_cfd=True)
            self._model_dirty = False
        finally:
            QApplication.restoreOverrideCursor()
        return True

    def export_cad(self):
        if not self._ensure_model():
            return
        dlg = ExportDialog(self, self.model.fluid_cfd is not None, self._last_dir,
                           has_liner=self.model.liner is not None)
        if dlg.exec_() != QDialog.Accepted:
            return
        fmt, which, folder, base = dlg.values()
        if not which:
            return
        self._last_dir = folder
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            files = export_bodies(folder, self.model, fmt, which, base)
            save_json(os.path.join(folder, f"{base}_parameters.json"), self.model.params)
        except Exception:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Dışa aktarım hatası", traceback.format_exc())
            return
        QApplication.restoreOverrideCursor()
        QMessageBox.information(self, "Dışa aktarım", "Yazılan dosyalar:\n" + "\n".join(files))

    def export_openfoam(self):
        if not self._ensure_model():
            return
        folder = QFileDialog.getExistingDirectory(self, "OpenFOAM paketi için klasör seç", self._last_dir)
        if not folder:
            return
        self._last_dir = folder
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            counts = write_openfoam_package(folder, self.model)
        except Exception:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Dışa aktarım hatası", traceback.format_exc())
            return
        QApplication.restoreOverrideCursor()
        txt = "\n".join(f"  {k}: {v} üçgen" for k, v in sorted(counts.items()))
        QMessageBox.information(self, "OpenFOAM paketi",
                                f"{folder}\n\nYamalar:\n{txt}\n\nAyrıntılar: README_openfoam.txt")
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def save_report(self):
        path, _ = QFileDialog.getSaveFileName(self, "Tasarım raporu", os.path.join(self._last_dir, "swirler_rapor.txt"),
                                              "Metin (*.txt)")
        if not path:
            return
        p = self.params_panel.params()
        rep = compute(p)
        lines = ["Radial-radial swirler tasarım raporu", "=" * 40, "", "[Parametreler]"]
        lines += [f"  {k} = {v}" for k, v in p.items()]
        lines.append(rep.as_text())
        rows = self._model_info_rows()
        if rows:
            lines.append("\n[Katı model]")
            lines += [f"  {lbl:<40s} {val} {unit}" for _, lbl, unit, val in rows]
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    def export_drawing(self):
        if not self._ensure_model():
            return
        if self.drawing.model is not self.model:
            self.drawing.set_model(self.model)
        self.tabs.setCurrentWidget(self.drawing)
        self.drawing.export()

    def save_screenshot(self):
        path, _ = QFileDialog.getSaveFileName(self, "Ekran görüntüsü", os.path.join(self._last_dir, "swirler_3b.png"),
                                              "PNG (*.png)")
        if path:
            self.viewer.screenshot(path)

    def save_plots(self):
        path, _ = QFileDialog.getSaveFileName(self, "2B çizimler", os.path.join(self._last_dir, "swirler_kesit.png"),
                                              "Görüntü (*.png *.pdf *.svg)")
        if path:
            root, ext = os.path.splitext(path)
            self.meridional.save(path)
            self.cascade.save(f"{root}_kaskad{ext or '.png'}")
            self.chamber_plot.save(f"{root}_yanma_odasi{ext or '.png'}")

    def about(self):
        QMessageBox.about(self, "Hakkında", f"""<b>Radial-Radial Swirler CAD</b> v{__version__}<br>
Gaz türbini yanma odası swirl cup (radial-radial swirler) için literatür tabanlı ön boyutlandırma ve
OpenCASCADE parametrik katı modelleme aracı.<br><br>
OCP (cadquery-ocp) {ocp_version()} · PyQt5 · VTK · matplotlib<br>
Birimler: mm, derece. Eksen: +x akış yönü.""")

    def closeEvent(self, ev):
        if self.wb_dirty():
            ans = self._ask_unsaved()
            if ans == "cancel" or (ans == "save" and not self.save_for_workbench()):
                ev.ignore()
                return
        self.drawing.shutdown()
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(3000)
        super().closeEvent(ev)
