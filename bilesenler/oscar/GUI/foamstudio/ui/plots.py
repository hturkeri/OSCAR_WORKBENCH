"""2D plot windows (residuals, report plots, XY plots) based on pyqtgraph."""
from __future__ import annotations

import math

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QWidget, QVBoxLayout, QFileDialog

pg.setConfigOptions(antialias=True, background="w", foreground="k")

RES_COLORS = {
    "continuity": "#d62728", "x-velocity": "#2ca02c", "y-velocity": "#1f77b4",
    "z-velocity": "#17becf", "energy": "#9467bd", "k": "#8c564b", "epsilon": "#e377c2",
    "omega": "#ff7f0e", "nut": "#bcbd22", "p1": "#7f7f7f",
}
EXTRA = ["#393b79", "#637939", "#8c6d31", "#843c39", "#7b4173", "#3182bd", "#e6550d"]


class _PlotBase(QWidget):
    def __init__(self, title: str, xlabel: str, ylabel: str, log_y: bool = False, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.pw = pg.PlotWidget()
        self.pw.setTitle(f"<span style='color:#222;font-size:10pt'>{title}</span>")
        self.pw.setLabel("bottom", xlabel)
        self.pw.setLabel("left", ylabel)
        self.pw.showGrid(x=True, y=True, alpha=0.25)
        self.pw.setLogMode(x=False, y=log_y)
        self.legend = self.pw.addLegend(offset=(-10, 10))
        self.legend.setBrush(pg.mkBrush(255, 255, 255, 220))
        self.legend.setPen(pg.mkPen("#999"))
        v.addWidget(self.pw)
        self.curves: dict[str, pg.PlotDataItem] = {}
        self.data: dict[str, tuple[list, list]] = {}
        self.title = title
        self._dirty = False
        self._timer = QTimer(self)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self._redraw)
        self._timer.start()
        self.pw.getPlotItem().getViewBox().menu.addAction("Export data (CSV)...", self.export_csv)

    def _color(self, name: str) -> str:
        if name in RES_COLORS:
            return RES_COLORS[name]
        return EXTRA[len([n for n in self.curves if n not in RES_COLORS]) % len(EXTRA)]

    def clear(self):
        for c in self.curves.values():
            self.pw.removeItem(c)
        self.legend.clear()
        self.curves.clear()
        self.data.clear()

    def add_point(self, name: str, x: float, y: float):
        if y is None or not math.isfinite(y):
            return
        xs, ys = self.data.setdefault(name, ([], []))
        xs.append(x)
        ys.append(y)
        self._dirty = True

    def set_series(self, name: str, xs, ys, symbol=None):
        self.data[name] = (list(xs), list(ys))
        self._dirty = True
        if symbol:
            self._ensure(name).setSymbol(symbol)

    def _ensure(self, name: str) -> pg.PlotDataItem:
        if name not in self.curves:
            c = self.pw.plot([], [], name=name, pen=pg.mkPen(self._color(name), width=1.6))
            self.curves[name] = c
        return self.curves[name]

    def _redraw(self):
        if not self._dirty:
            return
        self._dirty = False
        for name, (xs, ys) in self.data.items():
            c = self._ensure(name)
            y = np.asarray(ys, dtype=float)
            if self.pw.getPlotItem().ctrl.logYCheck.isChecked():
                y = np.where(y > 0, y, np.nan)
            c.setData(np.asarray(xs, dtype=float), y)

    def export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export plot data", f"{self.title}.csv",
                                              "CSV (*.csv)")
        if not path:
            return
        names = list(self.data)
        with open(path, "w", encoding="utf-8") as fh:
            for n in names:
                xs, ys = self.data[n]
                fh.write(f"# {n}\n")
                for x, y in zip(xs, ys):
                    fh.write(f"{x},{y}\n")


class ResidualPlot(_PlotBase):
    def __init__(self, parent=None):
        super().__init__("Residuals", "Iterations", "Residual (initial, normalised)",
                         log_y=True, parent=parent)
        self.pw.setYRange(-6, 0)

    def _redraw(self):
        if not self._dirty:
            return
        super()._redraw()
        # Resume live tracking after manual zoom/pan when new residuals arrive.
        # Fit both axes so the latest iteration and residual magnitudes stay visible.
        view = self.pw.getPlotItem().getViewBox()
        view.enableAutoRange(x=True, y=True)
        view.updateAutoRange()


class ReportPlot(_PlotBase):
    def __init__(self, title: str, ylabel: str = "", parent=None):
        super().__init__(title, "Iteration", ylabel, log_y=False, parent=parent)


class XYPlot(_PlotBase):
    def __init__(self, title: str, xlabel: str, ylabel: str, parent=None):
        super().__init__(title, xlabel, ylabel, log_y=False, parent=parent)
        self._timer.setInterval(100)

    def _ensure(self, name):
        if name not in self.curves:
            col = self._color(name)
            c = self.pw.plot([], [], name=name, pen=None, symbol="o", symbolSize=5,
                             symbolBrush=pg.mkBrush(col), symbolPen=pg.mkPen(col))
            self.curves[name] = c
        return self.curves[name]
