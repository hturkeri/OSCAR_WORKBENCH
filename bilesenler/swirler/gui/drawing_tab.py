"""Teknik resim sekmesi: OpenCASCADE modelinden üç sayfalık imalat resmi (önizleme ve dışa aktarım)."""
from __future__ import annotations

import os
import traceback
from typing import List, Optional

from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PyQt5.QtCore import QObject, QSettings, QThread, QTimer, Qt, pyqtSignal
from PyQt5.QtWidgets import (QApplication, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                             QPushButton, QVBoxLayout, QWidget)

from swirler.design import compute
from swirler.drawing import (GENERAL_CLASSES, MATERIALS, METHODS, DrawingOptions, Sheet, export_dxf_all,
                             export_image, export_pdf, make_drawing, render)

SHEET_NAMES = ["1 — Kesit A–A, Detay D", "2 — Kesit B–B, C–C (kanatlar)", "3 — İzometrik, toleranslar, notlar"]


class DrawingWorker(QObject):
    progress = pyqtSignal(str, float)
    finished = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, model, opt: DrawingOptions):
        super().__init__()
        self.model, self.opt = model, opt

    def run(self):
        try:
            rep = compute(self.model.params)
            sheets = make_drawing(self.model, self.opt, rep, progress=self.progress.emit)
            self.finished.emit({"model": self.model, "sheets": sheets})
        except Exception:
            self.failed.emit(traceback.format_exc())


class DrawingTab(QWidget):
    """Model değişince çizim kirli işaretlenir; sekme görünürken arka planda yeniden üretilir."""

    status = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.model = None
        self.sheets: Optional[List[Sheet]] = None
        self._sheets_model = None
        self._thread: Optional[QThread] = None
        self._worker = None
        self._again = False
        self._last_dir = os.path.expanduser("~")
        self._settings = QSettings("RadialRadialSwirler", "CAD")

        # --- seçenekler ---------------------------------------------------------------
        self.cb_sheet = QComboBox()
        self.cb_sheet.addItems(SHEET_NAMES)
        self.cb_mat = QComboBox()
        self.cb_mat.addItems(list(MATERIALS))
        self.cb_method = QComboBox()
        for k, v in METHODS.items():
            self.cb_method.addItem(v, k)
        self.cb_class = QComboBox()
        for c in GENERAL_CLASSES:
            self.cb_class.addItem(f"ISO 2768-{c}K", c)
        self.ed_no = QLineEdit()
        self.ed_no.setMaximumWidth(110)
        self.ed_rev = QLineEdit()
        self.ed_rev.setMaximumWidth(36)
        self.ed_drawn = QLineEdit()
        self.ed_drawn.setMaximumWidth(140)
        self.ed_org = QLineEdit()
        self.ed_org.setMaximumWidth(160)
        self._load_settings()

        self.btn_refresh = QPushButton("Yenile")
        self.btn_refresh.clicked.connect(lambda: self.regenerate(force=True))
        self.btn_export = QPushButton("Dışa aktar…")
        self.btn_export.clicked.connect(self.export)

        r1 = QHBoxLayout()
        r1.addWidget(QLabel("Sayfa"))
        r1.addWidget(self.cb_sheet, 1)
        r1.addSpacing(8)
        r1.addWidget(QLabel("Malzeme"))
        r1.addWidget(self.cb_mat)
        r1.addWidget(QLabel("Yöntem"))
        r1.addWidget(self.cb_method)
        r1.addWidget(QLabel("Genel tol."))
        r1.addWidget(self.cb_class)
        r2 = QHBoxLayout()
        for lab, w in (("Resim no", self.ed_no), ("Rev.", self.ed_rev), ("Çizen", self.ed_drawn),
                       ("Kurum", self.ed_org)):
            r2.addWidget(QLabel(lab))
            r2.addWidget(w)
        r2.addStretch(1)
        r2.addWidget(self.btn_refresh)
        r2.addWidget(self.btn_export)

        self.fig = Figure(figsize=(8, 5.66), dpi=100)
        self.canvas = FigureCanvasQTAgg(self.fig)
        self.toolbar = NavigationToolbar2QT(self.canvas, self)
        self.info = QLabel("3B model oluşturulunca teknik resim burada üretilir.")
        self.info.setStyleSheet("color:#4a5568; padding:2px;")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 0)
        lay.addLayout(r1)
        lay.addLayout(r2)
        lay.addWidget(self.toolbar)
        lay.addWidget(self.canvas, 1)
        lay.addWidget(self.info)

        self._t_regen = QTimer(self, singleShot=True, interval=500, timeout=self.regenerate)
        self.cb_sheet.currentIndexChanged.connect(lambda _: self._show())
        for cb in (self.cb_mat, self.cb_method, self.cb_class):
            cb.currentIndexChanged.connect(self._options_changed)
        for ed in (self.ed_no, self.ed_rev, self.ed_drawn, self.ed_org):
            ed.editingFinished.connect(self._options_changed)

    # --- seçenekler -----------------------------------------------------------------
    def _load_settings(self):
        s = self._settings
        mat = s.value("drawing/material", "Hastelloy X")
        if mat in MATERIALS:
            self.cb_mat.setCurrentText(mat)
        i = self.cb_method.findData(s.value("drawing/method", "machined"))
        self.cb_method.setCurrentIndex(max(0, i))
        i = self.cb_class.findData(s.value("drawing/class", "m"))
        self.cb_class.setCurrentIndex(max(0, i))
        self.ed_no.setText(s.value("drawing/no", "SW-001"))
        self.ed_rev.setText(s.value("drawing/rev", "A"))
        self.ed_drawn.setText(s.value("drawing/drawn_by", ""))
        self.ed_org.setText(s.value("drawing/org", ""))

    def options(self) -> DrawingOptions:
        return DrawingOptions(drawing_no=self.ed_no.text().strip() or "SW-001",
                              revision=self.ed_rev.text().strip() or "A",
                              material=self.cb_mat.currentText(),
                              method=self.cb_method.currentData(),
                              general_class=self.cb_class.currentData(),
                              drawn_by=self.ed_drawn.text().strip(),
                              organisation=self.ed_org.text().strip())

    def _options_changed(self, *_):
        o = self.options()
        s = self._settings
        s.setValue("drawing/material", o.material)
        s.setValue("drawing/method", o.method)
        s.setValue("drawing/class", o.general_class)
        s.setValue("drawing/no", o.drawing_no)
        s.setValue("drawing/rev", o.revision)
        s.setValue("drawing/drawn_by", o.drawn_by)
        s.setValue("drawing/org", o.organisation)
        self.sheets = None
        if self.isVisible():
            self._t_regen.start()

    # --- model ve üretim --------------------------------------------------------------
    def set_model(self, model) -> None:
        """Yeni model geldi: çizim eskidi; sekme açıksa yeniden üret."""
        self.model = model
        if self.sheets is not None:
            self.info.setText("Model değişti — teknik resim güncelleniyor…" if self.isVisible()
                              else "Model değişti — sekme açılınca teknik resim güncellenir.")
        if self.isVisible():
            self._t_regen.start()

    def is_current(self) -> bool:
        return self.sheets is not None and self._sheets_model is self.model

    def showEvent(self, ev):
        super().showEvent(ev)
        if self.model is not None and not self.is_current():
            self._t_regen.start(50)

    def regenerate(self, force: bool = False) -> None:
        if self.model is None:
            self.info.setText("Önce 3B modeli oluşturun (F5).")
            return
        if not force and self.is_current():
            return
        if self._thread is not None:
            self._again = True
            return
        self._thread = QThread(self)
        self._worker = DrawingWorker(self.model, self.options())
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(lambda m, f: self.info.setText(f"{m} … %{int(f * 100)}"))
        self._worker.finished.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._worker.finished.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)
        self._thread.finished.connect(self._on_thread_done)
        self.btn_export.setEnabled(False)
        self.info.setText("Teknik resim üretiliyor…")
        self._thread.start()

    def _on_done(self, res):
        self.sheets = res["sheets"]
        self._sheets_model = res["model"]
        self._show()
        self.info.setText("Teknik resim hazır" + ("" if self._sheets_model is self.model
                                                  else " (model değişti; güncelleniyor)"))
        self.status.emit("Teknik resim hazır")

    def _on_failed(self, tb):
        self.info.setText("Teknik resim üretilemedi — ayrıntı iletişim kutusunda.")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Teknik resim")
        box.setText("Teknik resim üretilemedi.")
        box.setDetailedText(tb)
        box.exec_()

    def _on_thread_done(self):
        self._thread.deleteLater()
        self._thread = None
        self._worker = None
        self.btn_export.setEnabled(True)
        if self._again or (self.model is not None and self._sheets_model is not self.model and self.isVisible()):
            self._again = False
            self.regenerate()

    def _show(self):
        if not self.sheets:
            return
        i = min(self.cb_sheet.currentIndex(), len(self.sheets) - 1)
        render(self.fig, self.sheets[i], resize=False)
        self.toolbar.update()          # yakınlaştırma geçmişini sıfırla
        self.canvas.draw_idle()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self.sheets:
            QTimer.singleShot(0, self._show)   # çizgi kalınlıkları pencere boyuna göre

    # --- dışa aktarım ------------------------------------------------------------------
    def _ensure_current(self) -> bool:
        if self.model is None:
            QMessageBox.information(self, "Teknik resim", "Önce 3B modeli oluşturun (F5).")
            return False
        if self.is_current():
            return True
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(60000)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.sheets = make_drawing(self.model, self.options(), compute(self.model.params))
            self._sheets_model = self.model
        finally:
            QApplication.restoreOverrideCursor()
        self._show()
        return True

    def export(self):
        if not self._ensure_current():
            return
        name = (self.ed_no.text().strip() or "SW-001").replace(" ", "_")
        path, flt = QFileDialog.getSaveFileName(
            self, "Teknik resmi dışa aktar", os.path.join(self._last_dir, f"{name}_rev{self.ed_rev.text() or 'A'}.pdf"),
            "PDF, 3 sayfa (*.pdf);;DXF R12, sayfa başına (*.dxf);;SVG, sayfa başına (*.svg);;PNG 300 dpi (*.png)")
        if not path:
            return
        self._last_dir = os.path.dirname(path)
        root, ext = os.path.splitext(path)
        ext = ext.lower()
        if not ext:
            ext = {"PDF": ".pdf", "DXF": ".dxf", "SVG": ".svg", "PNG": ".png"}.get(flt[:3], ".pdf")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            if ext == ".pdf":
                export_pdf(root + ".pdf", self.sheets)
                out = [root + ".pdf"]
            elif ext == ".dxf":
                out = export_dxf_all(root + ".dxf", self.sheets)
            else:
                out = []
                for i, sh in enumerate(self.sheets, 1):
                    p = f"{root}_{i}{ext}"
                    export_image(p, sh, dpi=300)
                    out.append(p)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Teknik resim", f"Dışa aktarılamadı:\n{e}")
            return
        QApplication.restoreOverrideCursor()
        msg = "Yazıldı: " + ", ".join(os.path.basename(o) for o in out)
        self.info.setText(msg)
        self.status.emit(msg)

    def shutdown(self):
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(5000)
