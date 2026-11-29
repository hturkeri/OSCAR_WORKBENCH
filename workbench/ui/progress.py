"""İlerleme paneli: hücre bazında durum ve ilerleme çubuğu, Durdur düğmesi."""
from __future__ import annotations

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QHBoxLayout, QHeaderView, QLabel, QProgressBar, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from . import model
from .icons import STATE_TEXT, action_icon, norm_state, state_icon

_PCT = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")


class ProgressPanel(QWidget):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        top = QHBoxLayout()
        self.overall = QProgressBar()
        self.overall.setObjectName("overallProgress")
        self.overall.setTextVisible(True)
        self.overall.setFormat("Hazır")
        self.overall.setValue(0)
        self.stop_btn = QPushButton(action_icon("stop"), "Durdur")
        self.stop_btn.setObjectName("progressStop")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(controller.stop)
        top.addWidget(QLabel("Genel:"))
        top.addWidget(self.overall, 1)
        top.addWidget(self.stop_btn)
        self.table = QTableWidget(0, 4)
        self.table.setObjectName("progressTable")
        self.table.setHorizontalHeaderLabels(["Hücre", "Durum", "İlerleme", "Ayrıntı"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(22)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.resizeSection(2, 180)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        lay.addLayout(top)
        lay.addWidget(self.table)
        self.rows: dict[str, int] = {}
        self._planned = 0
        self._done = 0
        controller.busyChanged.connect(self._busy)
        controller.projectEvent.connect(self._event)
        controller.logMessage.connect(self._log)
        hub = getattr(controller, "dx_hub", None)
        if hub is not None:
            hub.changed.connect(self._dx)
            hub.runFinished.connect(self._dx)

    def _busy(self, on):
        self.stop_btn.setEnabled(on)
        if on:
            self.table.setRowCount(0)
            self.rows.clear()
            self._done = 0
            self.overall.setRange(0, 0)
            self.overall.setFormat("Çalışıyor…")
        else:
            self.overall.setRange(0, 100)
            self.overall.setValue(100)
            self.overall.setFormat("Bitti")
            for uid, r in self.rows.items():
                bar = self.table.cellWidget(r, 2)
                if isinstance(bar, QProgressBar) and bar.maximum() == 0:
                    bar.setRange(0, 100)
                    bar.setValue(0)

    def _row(self, uid):
        if uid in self.rows:
            return self.rows[uid]
        r = self.table.rowCount()
        self.table.insertRow(r)
        cell = self.controller.project.cells.get(uid)
        self.table.setItem(r, 0, QTableWidgetItem(f"{uid} {model.cell_label(cell) if cell else ''}"))
        self.table.setItem(r, 1, QTableWidgetItem(""))
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(0)
        bar.setMaximumHeight(16)
        self.table.setCellWidget(r, 2, bar)
        self.table.setItem(r, 3, QTableWidgetItem(""))
        self.rows[uid] = r
        return r

    def _event(self, ev, data):
        if ev != "cell_state" or not self.controller.busy or not isinstance(data, dict):
            return
        uid = data.get("cell")
        if not uid:
            return
        st = norm_state(data.get("state", ""))
        r = self._row(uid)
        it = self.table.item(r, 1)
        it.setText(STATE_TEXT.get(st, st))
        it.setIcon(state_icon(st))
        bar: QProgressBar = self.table.cellWidget(r, 2)  # type: ignore[assignment]
        if st == "pending":
            bar.setRange(0, 0)
        elif st in ("uptodate",):
            bar.setRange(0, 100)
            bar.setValue(100)
            self._done += 1
        elif st in ("failed", "interrupted", "attention", "unfulfilled"):
            bar.setRange(0, 100)
            bar.setValue(0)
            self._done += 1

    def _dx(self, uid):
        """Optimizasyon/DOE hücresi: değerlendirme n/en çok, en iyi, kalan süre."""
        st = self.controller.dx_hub.states.get(uid)
        if st is None or (not st.running and uid not in self.rows):
            return
        r = self._row(uid)
        bar: QProgressBar = self.table.cellWidget(r, 2)  # type: ignore[assignment]
        bar.setRange(0, max(1, st.max_evals or 1))
        bar.setValue(min(st.n_done, bar.maximum()))
        bar.setFormat(f"{st.n_done}/{st.max_evals or '?'}")
        it = self.table.item(r, 1)
        stt = "pending" if st.running else ("uptodate" if st.status in ("done", "budget") else "interrupted")
        it.setText(STATE_TEXT.get(stt, stt))
        it.setIcon(state_icon(stt))
        txt = st.summary()
        cur = st.current or {}
        stages = cur.get("stages") or {}
        run = [k for k, v in stages.items() if str((v or {}).get("state")) == "running"]
        if st.running and run:
            from .dx_monitor import STAGE_TITLE
            txt += f" · #{cur.get('eval')}: {STAGE_TITLE.get(run[-1], run[-1])}"
        self.table.item(r, 3).setText(txt)

    def _log(self, source, text):
        hub = getattr(self.controller, "dx_hub", None)
        if source in self.rows and not (hub is not None and source in hub.states):
            r = self.rows[source]
            self.table.item(r, 3).setText(text.strip()[:200])
            m = _PCT.search(text)
            if m:
                bar: QProgressBar = self.table.cellWidget(r, 2)  # type: ignore[assignment]
                bar.setRange(0, 100)
                bar.setValue(int(min(100.0, float(m.group(1)))))
