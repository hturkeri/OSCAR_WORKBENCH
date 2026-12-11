# KULLANIM DIŞI: OSCAR Private artık FoamStudio kopyasını (bilesenler/oscar_private/GUI) kullanır; bu modül yalnız geriye dönük uyumluluk/testler için durur.
"""OSCAR Private sonuç penceresi (İP-7) — Workbench'ten AYRI süreçte açılır:

    python -m workbench.ui.oscar_private_results --results <sonuç dizini> [--paraview <exe>] [--log <dosya>]
        [--tab 0|1|2|3] [--grab <png>]          (başsız: pencereyi PNG'ye kaydedip çık)
        [--report-png <png>]                    (Qt'siz: yalnız rapor PNG'sini yazıp çık)

Sekmeler: Özet (durum, global büyüklükler, yama tablosu, denge uyarıları) · Kalıntılar (log ölçek) · 3B Görünüm
(pyvista/vtk: result.vtu + boundary.vtp; kurulu değilse ParaView / sistem uygulaması düğmeleri) · Günlük.
Araç çubuğu: Yenile, Rapor PNG kaydet, ParaView'de aç, Klasörü aç.

Tüm sayılar `workbench.engines.oscar_private_results_data` (Qt'siz veri katmanı) üzerinden summary.json / residuals.csv'den
birebir gelir; bu dosya yalnızca gösterir.
"""
from __future__ import annotations

import argparse
import os
import sys
import warnings
from pathlib import Path

# Tek süreçte yalnız PySide6: matplotlib / qtpy / pyvistaqt hangi bağlayıcıyı kullanacağını buradan bilsin.
os.environ["QT_API"] = "pyside6"

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QAction, QColor, QDesktopServices, QFont, QKeySequence  # noqa: E402
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QHBoxLayout,  # noqa: E402
                               QHeaderView, QLabel, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QSlider,
                               QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QToolBar, QVBoxLayout, QWidget)
from PySide6.QtCore import QUrl  # noqa: E402

from workbench.engines import oscar_private_results_data as D  # noqa: E402

TAB_SUMMARY, TAB_RESIDUALS, TAB_3D, TAB_LOG = 0, 1, 2, 3
_NOTICE_STYLE = {"error": ("#fdecea", "#b3261e", "Hata"), "warning": ("#fff4e5", "#9a5b00", "Uyarı"),
                 "info": ("#eef3fb", "#2f5597", "Bilgi")}


# ============================================================================================== kalıntı grafiği
class _MplResiduals(QWidget):
    """matplotlib Qt arka ucu (PySide6): log ölçek, alan başına çizgi; gezinme araç çubuğu (yakınlaştır/kaydır)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
        from matplotlib.figure import Figure
        self.fig = Figure(figsize=(7, 4), dpi=100)
        self.ax = self.fig.add_subplot(111)
        self.canvas = FigureCanvasQTAgg(self.fig)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(NavigationToolbar2QT(self.canvas, self))
        lay.addWidget(self.canvas, 1)
        self.setObjectName("residualPlot")

    def set_data(self, res, title="Kalıntılar"):
        self.ax.clear()
        D.draw_residuals(self.ax, res, title)
        self.fig.tight_layout()
        self.canvas.draw_idle()


class _PainterResiduals(QWidget):
    """matplotlib yoksa: dx_charts.ResidualChart (yalnız QPainter, log ölçek)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        from workbench.ui.dx_charts import ResidualChart
        self.chart = ResidualChart()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.chart)
        self.setObjectName("residualPlot")

    def set_data(self, res, title="Kalıntılar"):
        ser = D.log_series(res) if res else {}
        self.chart.set_fields({n: list(zip(xs, ys)) for n, (xs, ys) in ser.items()},
                              iteration=(res.iterations[-1] if res else 0), note="Kalıntı verisi yok")


def make_residual_widget(parent=None) -> QWidget:
    try:
        return _MplResiduals(parent)
    except Exception:       # noqa: BLE001 — matplotlib/Qt arka ucu yoksa QPainter'a düş
        return _PainterResiduals(parent)


# ============================================================================================== 3B görünüm
class Viewer3D(QWidget):
    """pyvista/pyvistaqt ile result.vtu (hacim) ve boundary.vtp (sınır). Kurulu değilse yalnız dış görüntüleyici düğmeleri."""

    def __init__(self, data: D.ResultsData, open_external, parent=None):
        super().__init__(parent)
        self.data = data
        self._open_external = open_external
        self.plotter = None
        self._cache: dict = {}
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._built = False
        self.setObjectName("viewer3d")

    # --- yaşam döngüsü
    def ensure_built(self):
        if self._built:
            return
        self._built = True
        f = self.data.files
        if not (f.result_vtu or f.boundary_vtp):
            self._fallback("Bu sonuçta VTK çıktısı yok (output.vtu=false ya da dosyalar silinmiş).")
            return
        try:
            import numpy as np  # noqa: F401
            import pyvista as pv
            from pyvistaqt import QtInteractor
        except Exception as exc:    # noqa: BLE001
            self._fallback(f"3B görünüm için vtk / pyvista / pyvistaqt gerekli ({type(exc).__name__}: {exc}).")
            return
        self._pv = pv
        try:
            self._build_controls(QtInteractor)
        except Exception as exc:    # noqa: BLE001 — GL bağlamı kurulamadı vb.
            self.plotter = None
            for i in reversed(range(self._lay.count())):
                w = self._lay.takeAt(i).widget()
                if w:
                    w.setParent(None)
            self._fallback(f"3B görüntüleyici başlatılamadı ({type(exc).__name__}: {exc}).")

    def _fallback(self, why: str):
        box = QWidget()
        v = QVBoxLayout(box)
        lab = QLabel(why + "\n\nSonuçları ParaView ya da sistemin ilişkili uygulamasıyla açabilirsiniz.")
        lab.setWordWrap(True)
        lab.setAlignment(Qt.AlignCenter)
        v.addStretch(1)
        v.addWidget(lab)
        b = QPushButton("ParaView / sistem uygulamasında aç")
        b.clicked.connect(self._open_external)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        v.addStretch(1)
        self._lay.addWidget(box)
        self.fallback_text = why

    def _build_controls(self, QtInteractor):
        f = self.data.files
        top = QHBoxLayout()
        self.cmb_src = QComboBox()
        self._arrays: dict[str, list] = {}
        if f.result_vtu:
            self.cmb_src.addItem("Hacim (result.vtu)", "volume")
            self._arrays["volume"] = D.list_vtk_arrays(f.result_vtu)
        if f.boundary_vtp:
            self.cmb_src.addItem("Sınır (boundary.vtp)", "boundary")
            self._arrays["boundary"] = D.list_vtk_arrays(f.boundary_vtp)
        self.cmb_field = QComboBox()
        self.cmb_patch = QComboBox()
        self.chk_cell = QCheckBox("Hücre değerleri")
        self.chk_edges = QCheckBox("Kenarlar")
        self.chk_slice = QCheckBox("Kesit")
        self.cmb_axis = QComboBox()
        for n in ("x", "y", "z"):
            self.cmb_axis.addItem(n.upper() + " normali", n)
        self.sld = QSlider(Qt.Horizontal)
        self.sld.setRange(0, 100)
        self.sld.setValue(50)
        self.sld.setFixedWidth(110)
        btn_reset = QPushButton("Görünümü sıfırla")
        for w in (QLabel("Kaynak:"), self.cmb_src, QLabel("Alan:"), self.cmb_field, QLabel("Yama:"), self.cmb_patch,
                  self.chk_cell, self.chk_edges, self.chk_slice, self.cmb_axis, self.sld, btn_reset):
            top.addWidget(w)
        top.addStretch(1)
        self._lay.addLayout(top)
        self.plotter = QtInteractor(self)
        self._lay.addWidget(self.plotter.interactor, 1)
        self.lbl_msg = QLabel("")
        self._lay.addWidget(self.lbl_msg)
        self.plotter.add_axes()
        self.cmb_src.currentIndexChanged.connect(self._on_source)
        self.cmb_field.currentIndexChanged.connect(self.refresh)
        self.cmb_patch.currentIndexChanged.connect(self.refresh)
        for c in (self.chk_cell, self.chk_edges, self.chk_slice):
            c.toggled.connect(self.refresh)
        self.cmb_axis.currentIndexChanged.connect(self.refresh)
        self.sld.sliderReleased.connect(self.refresh)
        btn_reset.clicked.connect(lambda: (self._default_view(), self.plotter.render()))
        self._on_source()
        self._default_view()

    def _default_view(self):
        """İnce (2B) hacimde en ince eksene bakan görünüm (kesit normali de o eksen); sınır ve 3B'de izometrik."""
        try:
            kind = self._kind()
            b = self._mesh("volume" if "volume" in self._arrays else kind).bounds
            ext = [b[1] - b[0], b[3] - b[2], b[5] - b[4]]
            i = min(range(3), key=lambda k: ext[k])
            thin = ext[i] < 0.2 * max(ext)
            if thin:
                self.cmb_axis.blockSignals(True)
                self.cmb_axis.setCurrentIndex(i)
                self.cmb_axis.blockSignals(False)
            if thin and kind == "volume":
                (self.plotter.view_yz, self.plotter.view_xz, self.plotter.view_xy)[i]()
            else:
                self.plotter.view_isometric()
        except Exception:       # noqa: BLE001
            self.plotter.reset_camera()

    # --- olaylar
    def _kind(self) -> str:
        return self.cmb_src.currentData() or "volume"

    def _on_source(self, *_):
        kind = self._kind()
        self.cmb_field.blockSignals(True)
        self.cmb_field.clear()
        for ch in D.field_choices(self._arrays.get(kind, []), kind):
            self.cmb_field.addItem(ch.label, ch)
        self.cmb_field.blockSignals(False)
        self.cmb_patch.blockSignals(True)
        self.cmb_patch.clear()
        self.cmb_patch.addItem("Tüm yamalar", -1)
        if kind == "boundary":
            for i, p in enumerate((self.data.summary or {}).get("patches") or []):
                if str(p.get("type", "")) != "empty":
                    self.cmb_patch.addItem(str(p.get("name", i)), i)
        self.cmb_patch.blockSignals(False)
        self.cmb_patch.setEnabled(kind == "boundary")
        self.chk_slice.setEnabled(kind == "volume")
        self.chk_cell.setEnabled(kind == "volume")
        self.refresh()
        self._default_view()

    def _mesh(self, kind: str):
        if kind not in self._cache:
            path = self.data.files.result_vtu if kind == "volume" else self.data.files.boundary_vtp
            self._cache[kind] = self._pv.read(str(path))
        return self._cache[kind]

    def refresh(self, *_):
        if self.plotter is None:
            return
        import numpy as np
        kind = self._kind()
        ch = self.cmb_field.currentData()
        self.lbl_msg.setText("")
        self.plotter.clear_actors()
        if ch is None:
            self.lbl_msg.setText("Bu kaynakta gösterilecek alan yok.")
            self.plotter.render()
            return
        try:
            mesh = self._mesh(kind)
            pref = ch.location
            if kind == "volume" and self.chk_cell.isChecked() and any(
                    a.name == ch.name and a.location == "cell" for a in self._arrays["volume"]):
                pref = "cell"
            if kind == "volume":
                if self.chk_slice.isChecked():
                    b = mesh.bounds
                    ax = self.cmb_axis.currentData()
                    i = "xyz".index(ax)
                    pos = b[2 * i] + (b[2 * i + 1] - b[2 * i]) * self.sld.value() / 100.0
                    origin = [(b[0] + b[1]) / 2, (b[2] + b[3]) / 2, (b[4] + b[5]) / 2]
                    origin[i] = pos
                    show = mesh.slice(normal=ax, origin=origin)
                    if show.n_cells == 0:
                        self.lbl_msg.setText("Kesit boş (düzlem sınırların dışında).")
                else:
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore")
                        show = mesh.extract_surface()
            else:
                pid = self.cmb_patch.currentData()
                show = mesh
                if pid is not None and pid >= 0 and "patchId" in mesh.cell_data:
                    idx = np.flatnonzero(np.asarray(mesh.cell_data["patchId"]) == pid)
                    show = mesh.extract_cells(idx)
                pref = "cell"
            if show.n_cells == 0:
                self.plotter.render()
                return
            unit = f" [{ch.unit}]" if ch.unit else ""
            self.plotter.add_mesh(show, scalars=ch.name, preference=pref, cmap="turbo", show_edges=self.chk_edges.isChecked(),
                                  scalar_bar_args={"title": f"{ch.label}{unit}", "vertical": True,
                                                   "n_labels": 5, "fmt": "%.4g"}, name="main")
        except Exception as exc:    # noqa: BLE001
            self.lbl_msg.setText(f"Görüntülenemedi: {type(exc).__name__}: {exc}")
        self.plotter.render()

    def close_plotter(self):
        if self.plotter is not None:
            try:
                self.plotter.close()
            except Exception:       # noqa: BLE001
                pass
            self.plotter = None


# ============================================================================================== ana pencere
class ResultsWindow(QMainWindow):
    def __init__(self, results, paraview_exe: str | None = None, log_path: str | None = None,
                 title: str | None = None, parent=None):
        super().__init__(parent)
        self._results_arg = results
        self._paraview = paraview_exe or None
        self._log_path = log_path or None
        self._title = title
        self.data: D.ResultsData | None = None
        self.setObjectName("oscarPrivateResults")
        self.resize(1180, 780)
        self.viewer: Viewer3D | None = None

        tb = QToolBar("Araçlar")
        tb.setMovable(False)
        self.addToolBar(tb)
        self.act_reload = QAction("Yenile", self)
        self.act_reload.setShortcut(QKeySequence("F5"))
        self.act_reload.triggered.connect(self.reload)
        self.act_png = QAction("Rapor PNG kaydet", self)
        self.act_png.triggered.connect(self.save_report)
        self.act_pv = QAction("ParaView'de aç", self)
        self.act_pv.triggered.connect(self.open_external)
        self.act_dir = QAction("Klasörü aç", self)
        self.act_dir.triggered.connect(self.open_folder)
        for a in (self.act_reload, self.act_png, self.act_pv, self.act_dir):
            tb.addAction(a)

        central = QWidget()
        v = QVBoxLayout(central)
        v.setContentsMargins(6, 6, 6, 6)
        self.lbl_notice = QLabel()
        self.lbl_notice.setTextFormat(Qt.RichText)
        self.lbl_notice.setWordWrap(True)
        self.lbl_notice.setObjectName("noticeBanner")
        v.addWidget(self.lbl_notice)
        self.tabs = QTabWidget()
        v.addWidget(self.tabs, 1)
        self.setCentralWidget(central)

        # Özet
        self.tbl_over = QTableWidget(0, 2)
        self.tbl_over.setObjectName("overviewTable")
        self.tbl_over.setHorizontalHeaderLabels(["Büyüklük", "Değer"])
        self.tbl_over.verticalHeader().setVisible(False)
        self.tbl_over.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl_over.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tbl_over.horizontalHeader().setStretchLastSection(True)
        self.tbl_patch = QTableWidget(0, 0)
        self.tbl_patch.setObjectName("patchTable")
        self.tbl_patch.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl_patch.verticalHeader().setVisible(False)
        self.tbl_patch.setAlternatingRowColors(True)
        sp = QSplitter(Qt.Vertical)
        sp.addWidget(self.tbl_over)
        sp.addWidget(self.tbl_patch)
        sp.setStretchFactor(0, 3)
        sp.setStretchFactor(1, 2)
        self.tabs.addTab(sp, "Özet")
        # Kalıntılar
        self.residual_widget = make_residual_widget()
        self.tabs.addTab(self.residual_widget, "Kalıntılar")
        # 3B
        self.view_holder = QWidget()
        QVBoxLayout(self.view_holder).setContentsMargins(0, 0, 0, 0)
        self.tabs.addTab(self.view_holder, "3B Görünüm")
        # Günlük
        self.txt_log = QPlainTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setLineWrapMode(QPlainTextEdit.NoWrap)
        f = QFont("Consolas")
        f.setStyleHint(QFont.Monospace)
        self.txt_log.setFont(f)
        self.tabs.addTab(self.txt_log, "Günlük")
        self.tabs.currentChanged.connect(self._on_tab)
        self.statusBar().showMessage("")
        self.reload()

    # --- veri
    def reload(self):
        try:
            self.data = D.load_results(self._results_arg)
        except D.ResultsDataError as exc:
            self.data = None
            self.lbl_notice.setText(self._notice_html([D.Notice("error", str(exc))]))
            self.lbl_notice.setVisible(True)
            self.tbl_over.setRowCount(0)
            self.tbl_patch.setRowCount(0)
            self.setWindowTitle("OSCAR Private Sonuçları")
            return
        d = self.data
        if self._log_path and not d.files.log:
            d.files.log = D._isfile(self._log_path)
        self.setWindowTitle(f"OSCAR Private Sonuçları — {self._title or d.title}")
        self._fill_notices()
        self._fill_overview()
        self._fill_patches()
        self.residual_widget.set_data(d.residuals, "Kalıntılar" + (f" — {d.residuals.iterations[-1]} iterasyon"
                                                                      if d.residuals else ""))
        self._fill_log()
        has_ext = bool(d.files.result_vtu or d.files.boundary_vtp)
        self.act_pv.setEnabled(has_ext)
        self.act_png.setEnabled(True)
        if self.viewer is not None:        # yenilemede 3B'yi baştan kur
            self.viewer.close_plotter()
            self.viewer.setParent(None)
            self.viewer = None
        if self.tabs.currentIndex() == TAB_3D:
            self._on_tab(TAB_3D)

    @staticmethod
    def _notice_html(items) -> str:
        parts = []
        for n in items:
            bg, fg, tag = _NOTICE_STYLE.get(n.level, _NOTICE_STYLE["info"])
            txt = n.text.replace("&", "&amp;").replace("<", "&lt;")
            parts.append(f'<div style="background:{bg};color:{fg};padding:3px 8px;margin:1px 0;">'
                         f'<b>{tag}:</b> {txt}</div>')
        return "".join(parts)

    def _fill_notices(self):
        ns = self.data.notices()
        # bilgi (çözücü uyarıları) çoksa banner'da en çok 4 satır; geri kalanı Özet tablosunda
        shown = ns[:4] + ([D.Notice("info", f"... ve {len(ns) - 4} ileti daha (Günlük sekmesine bakın)")] if len(ns) > 4 else [])
        self.lbl_notice.setText(self._notice_html(shown))
        self.lbl_notice.setVisible(bool(ns))

    def _fill_overview(self):
        t = self.tbl_over
        t.setRowCount(0)
        bold = QFont()
        bold.setBold(True)
        for title, rows in self.data.overview():
            r = t.rowCount()
            t.insertRow(r)
            it = QTableWidgetItem(title)
            it.setFont(bold)
            it.setBackground(QColor("#e8edf5"))
            t.setItem(r, 0, it)
            blank = QTableWidgetItem("")
            blank.setBackground(QColor("#e8edf5"))
            t.setItem(r, 1, blank)
            for row in rows:
                r = t.rowCount()
                t.insertRow(r)
                a = QTableWidgetItem(row.label)
                b = QTableWidgetItem(row.text + (f" {row.unit}" if row.unit and row.text != "—" and row.key != "elapsed_s" else ""))
                b.setData(Qt.UserRole, row.raw)
                b.setToolTip(f"{row.key} = {row.exact}")
                a.setToolTip(row.key)
                if row.key == "status" and row.raw != "converged":
                    b.setForeground(QColor("#9a5b00" if row.raw != "error" else "#b3261e"))
                t.setItem(r, 0, a)
                t.setItem(r, 1, b)
        t.resizeRowsToContents()

    def _fill_patches(self):
        pt = self.data.patches()
        t = self.tbl_patch
        t.clear()
        t.setColumnCount(len(pt.columns))
        t.setRowCount(len(pt.rows))
        t.setHorizontalHeaderLabels([pt.header(i) for i in range(len(pt.columns))])
        for r in range(len(pt.rows)):
            for c in range(len(pt.columns)):
                it = QTableWidgetItem(pt.text(r, c))
                it.setData(Qt.UserRole, pt.raw(r, c))
                if pt.exact(r, c):
                    it.setToolTip(f"{pt.columns[c][0]} = {pt.exact(r, c)}")
                if pt.columns[c][0] not in ("name", "type"):
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                t.setItem(r, c, it)
        t.resizeColumnsToContents()
        t.horizontalHeader().setStretchLastSection(True)

    def _fill_log(self):
        p = self.data.files.log
        if p and Path(p).is_file():
            try:
                txt = Path(p).read_text(encoding="utf-8", errors="replace")
                self.txt_log.setPlainText(txt[-200000:])
                return
            except OSError:
                pass
        self.txt_log.setPlainText("(günlük dosyası bulunamadı)")

    # --- olaylar
    def _on_tab(self, i: int):
        if i == TAB_3D and self.data is not None:
            if self.viewer is None:
                self.viewer = Viewer3D(self.data, self.open_external)
                self.view_holder.layout().addWidget(self.viewer)
            self.viewer.ensure_built()

    def open_external(self):
        """ParaView (varsa) ile result.vtu'yu aç; yoksa sistemin ilişkili uygulamasıyla."""
        if self.data is None:
            return
        f = self.data.files
        target = f.result_vtu or f.boundary_vtp
        if not target:
            QMessageBox.information(self, "ParaView", "Açılacak VTK dosyası yok.")
            return
        pv = self._paraview
        if not (pv and os.path.isfile(pv)):
            try:
                from workbench.engines.oscar_private_common import find_paraview
                pv = find_paraview(None)
            except Exception:       # noqa: BLE001
                pv = None
        if pv:
            try:
                from workbench.engines.base import launch_gui
                launch_gui([pv, str(target)])
                self.statusBar().showMessage(f"ParaView açılıyor: {target}", 6000)
                return
            except Exception as exc:    # noqa: BLE001
                self.statusBar().showMessage(f"ParaView başlatılamadı ({exc}); sistem uygulaması deneniyor.", 8000)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def open_folder(self):
        if self.data is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.data.files.results_dir)))

    def save_report(self, path: str | None = None):
        """Kalıntı grafiği + özet + yama tablosu -> PNG. `path` verilmezse dosya iletişim kutusu açılır."""
        if self.data is None:
            return None
        if not path:
            default = str(self.data.files.results_dir / "rapor.png")
            path, _ = QFileDialog.getSaveFileName(self, "Rapor PNG kaydet", default, "PNG (*.png)")
            if not path:
                return None
        try:
            out = D.save_report_png(self.data, path, f"OSCAR Private — {self._title or self.data.title}")
        except D.ReportUnavailable:
            ok = self.grab().save(str(path), "PNG")       # matplotlib yok: pencere görüntüsü
            out = Path(path) if ok else None
        except OSError as exc:
            QMessageBox.warning(self, "Rapor PNG", f"Kaydedilemedi: {exc}")
            return None
        if out:
            self.statusBar().showMessage(f"Rapor kaydedildi: {out}", 8000)
        return out

    def closeEvent(self, e):
        if self.viewer is not None:
            self.viewer.close_plotter()
        super().closeEvent(e)


# ============================================================================================== giriş noktası
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="python -m workbench.ui.oscar_private_results",
                                 description="OSCAR Private sonuç penceresi")
    ap.add_argument("--results", required=True, help="sonuç dizini (summary.json burada) ya da vaka dizini")
    ap.add_argument("--paraview", default="", help="paraview.exe yolu (isteğe bağlı)")
    ap.add_argument("--log", default="", help="çözücü günlük dosyası (isteğe bağlı)")
    ap.add_argument("--title", default="", help="pencere başlığı")
    ap.add_argument("--tab", type=int, default=0, help="açılışta sekme: 0 Özet, 1 Kalıntılar, 2 3B, 3 Günlük")
    ap.add_argument("--grab", default="", help="pencereyi bu PNG'ye kaydedip çık (başsız deneme)")
    ap.add_argument("--report-png", default="", help="yalnız rapor PNG'sini yaz ve çık (Qt açılmaz)")
    return ap


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.report_png:
        try:
            d = D.load_results(args.results)
            print(D.save_report_png(d, args.report_png, args.title or None))
            return 0
        except (D.ResultsDataError, D.ReportUnavailable) as exc:
            print(f"HATA: {exc}", file=sys.stderr)
            return 1
    app = QApplication.instance() or QApplication(sys.argv[:1])
    win = ResultsWindow(args.results, args.paraview or None, args.log or None, args.title or None)
    win.tabs.setCurrentIndex(max(0, min(args.tab, win.tabs.count() - 1)))
    win.show()
    if args.grab:
        from PySide6.QtCore import QTimer

        def _grab():
            app.processEvents()
            ok = win.grab().save(args.grab, "PNG")
            print(("kaydedildi: " + args.grab) if ok else "KAYDEDILEMEDI")
            win.close()
            app.quit()
        QTimer.singleShot(2500 if args.tab == TAB_3D else 400, _grab)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
